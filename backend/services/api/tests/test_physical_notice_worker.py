"""Exercise the physical request queue on the disposable API database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from threading import Barrier
from time import perf_counter

from fastapi.testclient import TestClient as ApiClient
from psycopg.errors import SerializationFailure
import pytest

from .. import physical_request_notifications as notices
from .. import physical_requests
from .test_physical_notice_batches import activate, drain, manual_delivery, messages
from .test_physical_request_groups import items
from .test_physical_requests import ACL, BASE, db, login, ok, prepare, submit

pytestmark = pytest.mark.usefixtures("manual_delivery")


@pytest.mark.parametrize("reason", ["line", "notice", "delayed"])
def test_busy_member_defers_only_its_group(client, aggregation, reason):
    units = items(client, aggregation)
    me, worker, _, _ = prepare(client, units)
    first = ok(submit(client, units[:2], me))
    second = ok(submit(client, units[2:], me))
    line = first["line_ids"][-1]
    assert notices._process(notices.prepare_pending) == 2
    with db() as c:
        activate(c)
        if reason == "delayed":
            c.execute(
                "UPDATE physical_request_notices SET next_attempt=now()+interval '1 hour' WHERE line_id=%s",
                (line,),
            )
    with db() as busy:
        if reason == "line":
            busy.execute("SELECT FROM physical_request_lines WHERE id=%s FOR UPDATE", (line,))
        elif reason == "notice":
            busy.execute(
                "SELECT FROM physical_request_notices WHERE line_id=%s FOR UPDATE", (line,)
            )
        assert drain() > 0
        sent = messages(busy, "submitted")
        assert len(sent) == 1 and sent[0]["person"] == worker
        assert busy.execute(
            "SELECT line_id FROM physical_request_notices WHERE sent_at IS NOT NULL"
        ).fetchall() == [{"line_id": second["line_ids"][0]}]
        if reason == "delayed":
            busy.execute(
                "UPDATE physical_request_notices SET next_attempt=now() WHERE line_id=%s", (line,)
            )
    assert drain() > 0
    with db() as c:
        assert len(messages(c, "submitted")) == 2
    assert drain() == 0


@pytest.mark.parametrize("timeout", ["statement", "transaction"])
def test_worker_timeout_leaves_no_partial_delivery(client, aggregation, monkeypatch, timeout):
    me, worker, _, _ = prepare(client, [aggregation["id"]])
    with db() as c:
        activate(c)
    ok(submit(client, [aggregation["id"]], me))
    send = notices._deliver_group
    attempts = []

    def interrupt(c, head, ids):
        send(c, head, ids)
        if not messages(c, "submitted"):
            return
        attempts.append(head["batch_key"])
        settings = c.execute(
            """SELECT current_setting('transaction_timeout') AS total,
            current_setting('statement_timeout') AS sql, current_setting('lock_timeout') AS wait"""
        ).fetchone()
        assert settings == {"total": "5s", "sql": "2s", "wait": "250ms"}
        if timeout == "statement":
            c.execute("SELECT pg_sleep(3)")
        else:
            for _ in range(4):
                c.execute("SELECT pg_sleep(1.4)")
        pytest.fail("The worker did not stop at its deadline.")

    with monkeypatch.context() as patch:
        patch.setattr(notices, "_deliver_group", interrupt)
        drain()
    assert len(attempts) == 1
    with db() as c:
        assert not messages(c, "submitted")
        assert c.execute(
            "SELECT 1 FROM physical_request_notices WHERE user_id=%s AND sent_at IS NULL", (worker,)
        ).fetchone()
    assert drain() and not drain()
    with db() as c:
        assert len(messages(c, "submitted")) == 1


def test_busy_submission_replay_sends_one_message(client, aggregation, monkeypatch):
    units = items(client, aggregation)
    me, worker, _, _ = prepare(client, units)
    with db() as c:
        activate(c)
    create = physical_requests.submit_in_transaction
    attempts = []

    def interrupt(payload, connection):
        attempts.append(create(payload, connection))
        raise SerializationFailure("Simulate a conflict before commit")

    with monkeypatch.context() as patch:
        patch.setattr(physical_requests, "submit_in_transaction", interrupt)
        busy = submit(client, units, me)
    assert busy.status_code == 409 and busy.json()["detail"]["code"] == "request_busy"
    assert len(attempts) == 4 and not drain()
    with db() as c:
        assert not c.execute("SELECT 1 FROM physical_notice_events").fetchone()
        assert not c.execute("SELECT 1 FROM physical_requests").fetchone()
        assert not c.execute("SELECT 1 FROM physical_request_notices").fetchone()
    payload = json.loads(busy.request.content)
    result = ok(client.post(BASE, json=payload))
    assert drain()
    assert ok(client.post(BASE, json=payload)) == result
    assert not drain()
    with db() as c:
        (message,) = messages(c, "submitted")
        assert message["person"] == worker


def _units(c, actor, original, count, roles):
    c.execute(
        """SELECT set_config('app.event_source','seeding',true),
               set_config('app.user_id',%s,true),set_config('app.creator_acl_role_id','',true),
               set_config('app.location_change_authorized','authorized',true),
               set_config('app.change_reason','Prepare the notification test',true)""",
        (str(actor),),
    )
    rows = c.execute(
        """INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,
               medium,security_level_id,current_space_id,assigned_space_id)
           SELECT 'QUEUE-'||i,'Folder '||i,classification_id,owning_org_unit_id,'physical',
               security_level_id,current_space_id,assigned_space_id
           FROM aggregations CROSS JOIN generate_series(1,%s) i WHERE id=%s RETURNING id""",
        (count, original),
    ).fetchall()
    units = [row["id"] for row in rows]
    c.execute(
        """INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
        SELECT i,'role',r,p.id FROM unnest(%s::bigint[]) i CROSS JOIN unnest(%s::bigint[]) r
        CROSS JOIN permissions p WHERE p.code=ANY(%s) ON CONFLICT DO NOTHING""",
        (units, roles, list(ACL)),
    )
    return units


def test_concurrent_requesters_and_delivery(client, aggregation, tmp_path):
    """Use separate accounts, sessions, commands and items at the same Site."""
    users, waves = 4, 3
    me, worker, role, _ = prepare(client, [aggregation["id"]])
    with db() as c:
        activate(c)
        requester = c.execute(
            """INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id)
            SELECT org_unit_id,'REQUESTERS','Requesters',profile_id,security_level_id
            FROM roles WHERE id=%s RETURNING id""",
            (role,),
        ).fetchone()["id"]
        people = c.execute(
            """INSERT INTO users(name,email)
            SELECT 'Reader '||i,'reader'||i||'@test.invalid' FROM generate_series(1,%s) i
            RETURNING id,email""",
            (users,),
        ).fetchall()
        for person in people:
            c.execute(
                "INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)",
                (person["id"], requester),
            )
            c.execute(
                """INSERT INTO user_credentials(user_id,password_hash,must_change_password)
                SELECT %s,password_hash,false FROM user_credentials WHERE user_id=%s""",
                (person["id"], me),
            )
        units = _units(c, me, aggregation["id"], users * waves * 2, [role, requester])
    # Give the worker a pending group before the first wave.
    ok(submit(client, [aggregation["id"]], me))
    gate = Barrier(users + 1, timeout=15)

    def create(session, person, offset):
        gate.wait()
        start = perf_counter()
        response = submit(session, units[offset : offset + 2], person["id"])
        return response, round((perf_counter() - start) * 1000, 2)

    def deliver():
        gate.wait()
        return drain()

    headers, measurements = [], []
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=users + 1) as pool:
        sessions = []
        for person in people:
            session = ApiClient(client.app)
            stack.callback(session.close)
            login(session, person["email"])
            sessions.append(session)
        for wave in range(waves):
            jobs = [
                pool.submit(create, session, person, 2 * (wave * users + i))
                for i, (session, person) in enumerate(zip(sessions, people))
            ]
            task = pool.submit(deliver)
            results = [job.result() for job in jobs]
            samples = [(r.status_code, ms) for r, ms in results]
            groups = task.result()
            print("Concurrent submissions (status, ms)", samples, "worker groups", groups)
            measurements.append(
                dict(wave=wave, samples=samples, groups=groups, load=os.getloadavg()[0])
            )
            (tmp_path / "submissions.json").write_text(json.dumps(measurements, indent=2))
            assert any(response.status_code == 201 for response, _ in results)
            for session, (response, _) in zip(sessions, results):
                if response.status_code == 409:
                    # A busy response must have no receipt. Test a separate user retry.
                    assert response.json()["detail"]["code"] == "request_busy"
                    payload = json.loads(response.request.content)
                    with db() as c:
                        assert not c.execute(
                            "SELECT 1 FROM space_command_receipts WHERE command_id=%s",
                            (payload["command_id"],),
                        ).fetchone()
                    start = perf_counter()
                    response = session.post(BASE, json=payload)
                    print(
                        "Separate retry (status, ms)",
                        response.status_code,
                        round((perf_counter() - start) * 1000, 2),
                    )
                headers.append(ok(response)["id"])
    assert len(set(headers)) == users * waves
    drain()
    assert not drain()
    with db() as c:
        assert (
            c.execute("SELECT count(*) AS n FROM physical_requests").fetchone()["n"]
            == users * waves + 1
        )
        rows = c.execute(
            """SELECT l.request_id,n.user_id,count(*) AS members,
            count(DISTINCT n.delivery_notice_id) AS deliveries
            FROM physical_request_notices n JOIN physical_request_lines l ON l.id=n.line_id
            WHERE l.request_id=ANY(%s) AND n.kind='submitted' GROUP BY l.request_id,n.user_id""",
            (headers,),
        ).fetchall()
        assert {(r["request_id"], r["user_id"]) for r in rows} == {
            (request, manager) for request in headers for manager in (me, worker)
        }
        assert all(r["members"] == 2 and r["deliveries"] == 1 for r in rows)
        assert len(messages(c, "submitted")) == users * waves * 2 + 1


def test_empty_queue_then_large_burst(client, aggregation, tmp_path):
    """Keep the empty plan from the old queue out of a large delivery."""
    me, worker, role, _ = prepare(client, [aggregation["id"]])
    with db() as c:
        activate(c)
        units = _units(c, me, aggregation["id"], 100, [role])
    request = ok(submit(client, units, me))
    assert drain()
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        # Use one connection and its normal preparation threshold throughout the test.
        c.execute("TRUNCATE physical_request_notices")
        c.execute("ANALYZE physical_request_notices")
        for _ in range(15):
            assert notices.deliver_pending(c) == 0
        people = c.execute("""INSERT INTO users(name,email)
            SELECT 'Staff '||i,'staff'||i||'@test.invalid' FROM generate_series(1,110) i
            RETURNING id""").fetchall()
        staff = [p["id"] for p in people]
        c.execute(
            """INSERT INTO user_role_assignments(user_id,role_id)
            SELECT id,%s FROM unnest(%s::bigint[]) id""",
            (role, staff),
        )
        # Reproduce the queue shape. These reminders do not represent normal Site use.
        c.execute(
            """INSERT INTO physical_request_notices(line_id,version,kind,user_id,occurrence)
            SELECT l.id,l.version,'overdue',person,now()-day_no*interval '24 hours'
            FROM physical_request_lines l CROSS JOIN unnest(%s::bigint[]) person
            CROSS JOIN generate_series(1,9) day_no WHERE l.request_id=%s
            ORDER BY day_no,person,l.id""",
            ([worker, *staff], request["id"]),
        )
        counts = c.execute("""SELECT count(*) AS rows,count(DISTINCT batch_key) AS groups
                              FROM physical_request_notices""").fetchone()
        assert counts == {"rows": 99900, "groups": 999}
        c.execute("SET LOCAL statement_timeout='2s'")
        for phase in ("before", "after"):
            if phase == "after":
                c.execute("ANALYZE physical_request_notices")
            samples = []
            for _ in range(10):
                start = perf_counter()
                row = c.execute(notices.NEXT_NOTICE, ([],), prepare=False).fetchone()
                samples.append(round((perf_counter() - start) * 1000, 3))
                assert row["request_id"] == request["id"]
            plan = c.execute(
                "EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + notices.NEXT_NOTICE, ([],), prepare=False
            ).fetchone()["QUERY PLAN"]
            (tmp_path / f"{phase}.json").write_text(
                json.dumps(dict(ms=samples, plan=plan), indent=2)
            )
            print(phase, "queue selection ms", samples)
            assert plan[0]["Plan"]["Actual Rows"] == 1
            assert "physical_request_notice_pending" in json.dumps(plan)
            assert not c.execute("""SELECT 1 FROM pg_prepared_statements
                WHERE statement LIKE 'SELECT n.batch_key,n.actor_id,%%'""").fetchone()
            start = perf_counter()
            assert notices.deliver_pending(c) == 1
            print(phase, "one group ms", round((perf_counter() - start) * 1000, 3))
        deliveries = messages(c, "overdue")
        assert len(deliveries) == 2 and len({entry["person"] for entry in deliveries}) == 2
        assert c.execute("""SELECT count(*) AS n FROM physical_request_notices
             WHERE delivery_notice_id IS NOT NULL""").fetchone()["n"] == 200
