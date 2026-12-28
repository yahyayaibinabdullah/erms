"""Check grouped Inbox delivery with real commands and current permissions."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pytest

from tools.configure_hold_notifications import configure
from .. import physical_request_notifications as notices
from .test_physical_request_groups import GROUP, items
from .test_physical_requests import (
    ACL,
    BASE,
    _set_aggregation_acl,
    db,
    login,
    ok,
    prepare,
    submit,
)


@pytest.fixture(autouse=True)
def manual_delivery(monkeypatch):
    monkeypatch.setattr(notices, "delivery_tick", lambda: 0)


def activate(c):
    c.execute(
        Path("database/seeds/physical-request-notification-producers.sql").read_text(),
        prepare=False,
    )
    c.execute("SELECT set_config('app.user_id','1',true)")
    configure(c, 1, "Archive", "physical-request")


def messages(c, kind):
    return c.execute(
        """SELECT d.id,d.recipient_user_id AS person,e.source_event_id
           FROM message_deliveries d JOIN message_envelopes e ON e.id=d.envelope_id
           WHERE e.system_producer_code=%s ORDER BY d.mailbox_sequence""",
        ("physical_requests." + kind,),
    ).fetchall()


def read(client, entry):
    return ok(client.get("/api/v1/messages/inbox/" + str(entry["id"])))[
        "physical_request"
    ]


def drain():
    notices._process(notices.prepare_pending)
    return notices._process(notices.deliver_pending)


def test_lock_retry_and_live_access(client, aggregation):
    units = items(client, aggregation)
    me, worker, role, _ = prepare(client, units)
    request = ok(submit(client, units, me))
    ids = request["line_ids"]
    with db() as c:
        c.execute(
            "SELECT 1 FROM physical_request_lines WHERE id=%s FOR UPDATE", (ids[-1],)
        )
        assert drain() == 0
    # The disabled producer must retain one retry for the whole group.
    assert drain()
    with db() as c:
        assert not messages(c, "submitted")
        activate(c)
        c.execute("UPDATE physical_request_notices SET next_attempt=now()")
    assert drain()
    with db() as c:
        (entry,) = messages(c, "submitted")
        assert entry["person"] == worker
        c.execute("UPDATE physical_request_notices SET sent_at=NULL")
    assert drain()
    with db() as c:
        assert messages(c, "submitted") == [entry]
    login(client, "second@test.invalid")
    card = read(client, entry)
    assert card["affected_count"] == 3 and card["purpose"] == "Inspect originals"
    assert card["title"] is None and not card["own"]
    _set_aggregation_acl(units[0], role, set())
    assert read(client, entry)["affected_count"] == 2
    _set_aggregation_acl(units[1], role, set())
    assert read(client, entry)["id"] == ids[-1]
    _set_aggregation_acl(units[2], role, set())
    assert read(client, entry) == {"available": False}


def handover_one_hundred(client, aggregation):
    original = aggregation["id"]
    me, worker, role, _ = prepare(client, [original])
    _set_aggregation_acl(original, role, ACL | {"aggregation.physical_request.fulfil"})
    with db() as c:
        activate(c)
        c.execute(
            """SELECT set_config('app.event_source','seeding',true),
            set_config('app.user_id',%s,true),set_config('app.creator_acl_role_id','',true),
            set_config('app.location_change_authorized','authorized',true),
            set_config('app.change_reason','Prepare the return test',true)""",
            (str(me),),
        )
        shelf = c.execute(
            "SELECT assigned_space_id FROM aggregations WHERE id=%s", (original,)
        ).fetchone()["assigned_space_id"]
        units = [
            r["id"]
            for r in c.execute(
                """INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,
                   medium,security_level_id,current_space_id,assigned_space_id)
               SELECT 'LOAN-'||i,'File '||i,classification_id,owning_org_unit_id,'physical',
                   security_level_id,current_space_id,assigned_space_id
               FROM aggregations CROSS JOIN generate_series(1,99) i WHERE id=%s RETURNING id""",
                (original,),
            )
        ]
        c.execute(
            """INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
            SELECT i,'role',%s,p.id FROM unnest(%s::bigint[]) i CROSS JOIN permissions p
            WHERE p.code=ANY(%s) ON CONFLICT DO NOTHING""",
            (role, units, list(ACL | {"aggregation.physical_request.fulfil"})),
        )
    now = datetime.now(timezone.utc)
    result = ok(
        client.post(
            BASE,
            json=dict(
                command_id=str(uuid4()),
                aggregation_ids=[original, *units],
                recipient_id=me,
                purpose="Inspect originals",
                starts_at=(now - timedelta(hours=1)).isoformat(),
                ends_at=(now + timedelta(hours=1)).isoformat(),
                return_at=(now + timedelta(days=4)).isoformat(),
            ),
        )
    )
    path = f"{GROUP}/{result['id']}"
    ids = result["line_ids"]
    assert len(ids) == 100

    def apply(route, action, version, selection=ids, **extra):
        dest = {"space_id": shelf} if action == "reshelve" else {}
        payload = dict(
            command_id=str(uuid4()),
            action=action,
            lines=[dict(id=i, version=version, **dest) for i in selection],
            **extra,
        )
        assert (
            ok(client.post(path + "/" + route, json=payload))["line_ids"] == selection
        )

    login(client, "second@test.invalid")
    apply("decisions", "review", 1)
    apply("decisions", "approve", 2)
    apply("handling", "dispatch", 3)
    apply("handling", "handover", 4, recipient_id=me)
    return me, role, path, ids, apply


def test_return_of_one_hundred(client, aggregation):
    me, _, _, ids, apply = handover_one_hundred(client, aggregation)
    with db() as c:
        assert (
            c.execute(
                """SELECT count(DISTINCT scheduled_at) AS n FROM physical_loan_alarms
            WHERE kind='ack_reminder'"""
            ).fetchone()["n"]
            == 1
        )
        c.execute(
            "UPDATE physical_loan_alarms SET scheduled_at=now() WHERE kind='ack_reminder'"
        )
    for count in (5, 45, 50):
        with db() as c:
            assert notices._schedule_alarms(c, count) == count
        drain()
        with db() as c:
            assert len(messages(c, "ack_reminder")) == int(count == 50)
    login(client, "phase7@test.invalid")
    apply("recipient", "acknowledge", 5)
    apply("recipient", "return_transit", 6)
    login(client, "second@test.invalid")
    apply("handling", "receive", 7, condition="Good")
    apply("handling", "reshelve", 8, ids[:60])
    apply("handling", "reshelve", 8, ids[60:])
    start = perf_counter()
    assert drain()
    print("Return deliveries in seconds", perf_counter() - start)
    assert not drain()
    with db() as c:
        (receipt,) = messages(c, "receive")
        first, last = messages(c, "reshelve")
        assert all(m["person"] == me for m in (receipt, first, last))
        for kind in (
            "dispatch",
            "ack_required",
            "ack_reminder",
            "submitted",
            "decision",
            "handover",
            "return_transit",
        ):
            assert len(messages(c, kind)) == 1
        assert (
            c.execute(
                """SELECT count(*) AS n FROM event_history WHERE operation='PHYSICAL_REQUEST_RESHELVE'
             AND (after_state->>'physical_request_line_id')::bigint=ANY(%s)""",
                (ids,),
            ).fetchone()["n"]
            == 100
        )
    login(client, "phase7@test.invalid")
    for entry, count in ((receipt, 100), (first, 60), (last, 40)):
        start = perf_counter()
        card = read(client, entry)
        print("Inbox items, seconds", count, perf_counter() - start)
        assert card["affected_count"] == count
        assert card["complete"] == (count != 100)


def test_every_producer_and_distinct_occurrences(client, aggregation):
    from .test_physical_loans import ready
    from .test_physical_request_groups import body
    from .test_physical_requests import detail

    # An extension needs a live proposal. Use separate items for acknowledgement notices.
    units = items(client, aggregation)
    for i in range(4, 7):
        units.append(ok(client.post("/api/v1/aggregations", json=dict(
            aggregation_number=f"PACK-{i}", title=f"Purchase {i}", classification_id=1,
        )))["id"])
    all_ids, me, worker, role, _ = ready(client, units)
    ids, extended = all_ids[:3], all_ids[3:]
    path = GROUP + "/" + str(detail(client, ids[0])["request_id"]) + "/handling"
    ok(client.post(path, json=body(client, all_ids, "dispatch")))
    ok(client.post(path, json=body(client, ids, "handover", recipient_id=me)))
    deadline = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    ok(client.post(path, json=body(client, extended, "extend", deadline=deadline)))
    alarms = {
        "advance",
        "due",
        "overdue",
        "escalation",
        "ack_reminder",
        "ack_admin",
        "ack_escalation",
    }
    assert len(set(notices.KINDS)) == 28
    with db() as c:
        activate(c)
        c.execute("DELETE FROM physical_notice_events")
        c.execute("DELETE FROM physical_request_notices")
        c.execute(
            """WITH manager AS (
                INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id,is_information_governance)
                SELECT r.org_unit_id,'NOTICE-GOV','Records Manager',p.id,r.security_level_id,true FROM roles r
                CROSS JOIN profiles p WHERE r.id=%s AND p.code='INFO_GOV_MGR' RETURNING id)
               INSERT INTO user_role_assignments(user_id,role_id) SELECT %s,id FROM manager""",
            (role, worker),
        )
        # Isolate the delivery contract from the separate command eligibility checks.
        for kind in notices.KINDS:
            person = me if kind in ("ack_required", "ack_reminder") else worker
            actor = None if kind in alarms or kind == "review_required" else me
            c.execute(
                """INSERT INTO physical_request_notices(line_id,version,kind,user_id,actor_id,occurrence)
                SELECT id,version,%s,%s,%s,CASE WHEN %s THEN now() END
                FROM physical_request_lines WHERE id=ANY(%s)""",
                (kind, person, actor, kind in alarms, extended if kind == "extend" else ids),
            )
        c.execute(
            """INSERT INTO physical_request_notices(line_id,version,kind,user_id,occurrence)
            SELECT id,version,'overdue',%s,now()-interval '24 hours'
            FROM physical_request_lines WHERE id=ANY(%s)""",
            (worker, ids),
        )
    assert notices._process(notices.deliver_pending) == 29
    assert not drain()
    with db() as c:
        for kind in notices.KINDS:
            deliveries = messages(c, kind)
            assert len(deliveries) == (2 if kind == "overdue" else 1), kind
            for entry in deliveries:
                assert (
                    c.execute(
                        "SELECT count(*) AS n FROM physical_request_notices WHERE delivery_notice_id=%s",
                        (int(entry["source_event_id"]),),
                    ).fetchone()["n"]
                    == 3
                )
        # The dispatcher and the recipient can be the same person.
        assert messages(c, "ack_required")[0]["person"] == me


def test_upgrade_preserves_old_links_and_pending_work(client, aggregation):
    from tools.initialize_database import transaction_body

    units = items(client, aggregation)
    me, worker, _, _ = prepare(client, units)
    request = ok(submit(client, units, me))
    migration = Path("database/migrations/167_physical_notification_batches.sql")
    with db() as c:
        activate(c)
        while notices.prepare_pending(c):
            pass
        # Restore the old queue layout with one delivered and two pending items.
        original = c.execute("SELECT pg_get_functiondef('set_physical_notice_batch()'::regprocedure) AS sql").fetchone()["sql"]
        c.execute("DROP TRIGGER set_physical_notice_batch ON physical_request_notices")
        c.execute("DROP FUNCTION set_physical_notice_batch()")
        c.execute(
            "ALTER TABLE physical_request_notices DROP COLUMN batch_key, DROP COLUMN delivery_notice_id"
        )
        c.execute("DELETE FROM schema_migrations WHERE version=%s", (migration.stem,))
        old = c.execute(
            """UPDATE physical_request_notices SET sent_at=now()
            WHERE line_id=%s AND user_id=%s RETURNING id""",
            (request["line_ids"][0], worker),
        ).fetchone()["id"]
        c.execute(transaction_body(migration), prepare=False)
        c.execute(original, prepare=False)
        c.execute("SELECT set_config('app.user_id',%s,true)", (str(worker),))
        legacy = notices.request_card(
            c,
            worker,
            dict(
                system_producer_code="physical_requests.submitted",
                source_event_id=str(old),
                delivery_id=1,
            ),
        )
        assert legacy["id"] == request["line_ids"][0] and legacy["affected_count"] == 1
    assert drain()
    with db() as c:
        (entry,) = messages(c, "submitted")
    login(client, "second@test.invalid")
    assert read(client, entry)["affected_count"] == 2


def test_different_deadlines_and_access_before_delivery(client, aggregation):
    from .test_physical_loans import ready
    from .test_physical_request_groups import body
    from .test_physical_requests import detail

    units = items(client, aggregation)
    later = datetime.now(timezone.utc) + timedelta(days=15)
    ids, me, _, role, _ = ready(client, units, deadline=later)
    path = GROUP + "/" + str(detail(client, ids[0])["request_id"]) + "/handling"
    ok(client.post(path, json=body(client, ids, "dispatch")))
    with db() as c:
        activate(c)
    _set_aggregation_acl(units[0], role, set())
    assert drain()
    login(client, "phase7@test.invalid")
    with db() as c:
        (entry,) = messages(c, "dispatch")
        assert entry["person"] == me
    card = read(client, entry)
    assert card["affected_count"] == card["deadline_count"] == 2
    assert datetime.fromisoformat(card["latest_return"]) == later
    _set_aggregation_acl(units[2], role, set())
    card = read(client, entry)
    assert card["affected_count"] == card["deadline_count"] == 1
    assert datetime.fromisoformat(card["latest_return"]) < later
    assert card["earliest_return"] == card["latest_return"]
    _set_aggregation_acl(units[0], role, ACL)
    assert read(client, entry)["affected_count"] == 1


def test_extension_authority_and_live_inbox(client, aggregation):
    """A named reviewer and a current manager have different duties."""
    from .test_physical_loans import accept_delivery, ready
    from .test_physical_request_groups import body
    from .test_physical_requests import detail

    c = client
    ids, me, worker, role, site = ready(c, items(c, aggregation), referred=True)
    target = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    ok(c.post(target + "/handling", json=body(c, ids, "dispatch")))
    ok(c.post(target + "/handling", json=body(c, ids, "handover", recipient_id=me)))
    accept_delivery(c, *ids)
    with db() as conn:
        activate(conn)
    login(c, "phase7@test.invalid")
    line = detail(c, ids[0])
    assert line["referred"] and line["approver_id"] == worker and not line["decide"]
    proposed = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    filters = dict(scope="staff", extension_pending=True, limit=1)
    assert ok(c.get(GROUP, params=filters))["total"] == 0
    ok(c.post(target + "/recipient", json=body(c, ids[1:], "extend", deadline=proposed)))
    assert detail(c, ids[1])["due_at"] != proposed
    assert ok(c.get(GROUP, params=dict(filters, q="PACK-2")))["total"] == 1
    assert ok(c.get(GROUP, params=dict(filters, state="approved")))["total"] == 0
    for scope in ("mine", "staff"):
        row = ok(c.get(GROUP, params=dict(scope=scope)))["items"][0]
        assert row["extension_count"] == 2 and row["item_count"] == 3
        assert row["state"] == "on_loan"
    assert ok(c.get(target, params=dict(scope="staff", limit=1)))["items"][0]["id"] == ids[1]
    drain()
    with db() as conn:
        (entry,) = messages(conn, "extend")
        assert entry["person"] == worker
    login(c, "second@test.invalid")

    def action_visible():
        inbox = ok(c.get("/api/v1/messages/inbox"))["items"]
        message = next(m for m in inbox if m["id"] == str(entry["id"]))
        assert not message["action_required"]
        return message.get("extension_action_required", False)

    assert action_visible()
    card = read(c, entry)
    assert card["extension_count"] == 2 and not card["referral_count"]
    assert datetime.fromisoformat(card["extension_deadline"]) == datetime.fromisoformat(proposed)
    approval = body(c, ids[1:], "approve_extension")
    preview = target + "/extension-items"
    with db() as conn:
        conn.execute(
            "DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code='physical_requests.manage'",
            (site, role),
        )
    assert not action_visible() and not read(c, entry)["extension_count"]
    for action in ("approve_extension", "reject_extension"):
        payload = body(c, ids[1:], action)
        assert c.post(target + "/handling", json=payload).status_code == 403
        assert c.post(preview, json=dict(action=action, lines=payload["lines"])).status_code == 404
    with db() as conn:
        conn.execute(
            "INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES(%s,%s,'physical_requests.manage')",
            (site, role),
        )
        conn.execute(
            "DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code='physical_requests.approve'",
            (site, role),
        )
    login(c, "phase7@test.invalid")
    assert c.post(target + "/handling", json=approval).status_code == 403
    with db() as conn:
        conn.execute("UPDATE roles SET is_information_governance=true WHERE id=%s", (role,))
    ok(c.post(preview, json=dict(lines=approval["lines"])))
    ok(c.post(target + "/handling", json=body(c, ids[1:2], "reject_extension")))
    login(c, "second@test.invalid")
    assert action_visible() and read(c, entry)["extension_count"] == 1
    login(c, "phase7@test.invalid")
    ok(c.post(target + "/handling", json=body(c, ids[2:], "approve_extension")))
    assert ok(c.get(GROUP, params=filters))["total"] == 0
    assert datetime.fromisoformat(detail(c, ids[2])["due_at"]) == datetime.fromisoformat(proposed)
    assert detail(c, ids[2])["approver_id"] == worker
    ok(c.post(target + "/recipient", json=body(c, ids[1:2], "extend", deadline=proposed)))
    login(c, "second@test.invalid")
    assert not action_visible() and not read(c, entry)["extension_count"]
