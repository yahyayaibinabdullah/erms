"""Check advance approval, restricted links and the physical return boundary."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from tools.initialize_database import transaction_body
from .test_physical_loans import accept_delivery, ready, send
from .test_physical_requests import BASE, act, db, detail, login, ok
from .test_physical_request_groups import body, items


def window(start):
    return dict(
        starts_at=start.isoformat(),
        ends_at=(start + timedelta(hours=1)).isoformat(),
        return_at=(start + timedelta(days=2)).isoformat(),
    )


def book(client, units, recipient, start):
    return ok(
        client.post(
            BASE,
            json=dict(
                command_id=str(uuid4()),
                aggregation_ids=units,
                recipient_id=recipient,
                purpose="Research",
                **window(start),
            ),
        )
    )


def test_accepted_dates_allow_advance_approval_but_not_handling(client, aggregation):
    item = aggregation["id"]
    (old,), me, worker, role, site = ready(client, [item])
    ok(send(client, old, "dispatch"))
    prior = detail(client, old)
    boundary = datetime.fromisoformat(prior["allocation_end"])
    login(client, "phase7@test.invalid")
    request = book(client, [item], me, boundary - timedelta(hours=1))
    key = request["line_ids"][0]
    login(client, "second@test.invalid")
    ok(act(client, key, "review"))
    assert act(client, key, "approve").status_code == 409
    ok(send(client, old, "handover", recipient_id=me))
    accept_delivery(client, old)
    assert not detail(client, key)["can_book_ahead"]
    assert act(client, key, "approve").status_code == 409
    ok(send(client, old, "return_transit"))
    ok(act(client, key, "propose", window=window(boundary)))
    assert act(client, key, "approve").status_code == 409
    login(client, "phase7@test.invalid")
    ok(act(client, key, "accept"))
    row = detail(client, key)
    assert row["action"] == "accept" and row["state"] == "under_review"
    assert (
        row["proposed_start"] is None
        and row["can_book_ahead"]
        and not row["in_storage"]
    )
    assert row["outstanding"] == dict(
        id=old, request_id=prior["request_id"], state="return_in_transit"
    )
    assert act(client, key, "approve").status_code == 403
    with db() as conn:
        conn.execute(
            "UPDATE roles SET is_information_governance=true WHERE id=%s", (role,)
        )
    ok(act(client, key, "approve", reason=None, approved_deadline=row["return_at"]))
    login(client, "second@test.invalid")
    saved = detail(client, key)
    assert (
        saved["state"] == "approved"
        and saved["self_approval"]
        and saved["reason"] is None
        and saved["awaiting_reshelving"]
    )
    assert saved["due_at"] is None
    group = f"{BASE}/groups/{request['id']}"
    assert ok(client.get(group, params={"scope": "staff"}))["awaiting_reshelving"]
    listing = ok(
        client.get(f"{BASE}/groups", params={"scope": "staff", "state": "approved"})
    )
    assert any(
        g["id"] == request["id"] and g["awaiting_reshelving"] for g in listing["items"]
    )
    lines = [dict(id=key, version=saved["version"])]
    path = group + "/picklist"
    for action in ("pick", "dispatch"):
        assert send(client, key, action).status_code == 409
        assert (
            client.put(
                f"{BASE}/handling-scans/{uuid4()}",
                json=dict(action=action, lines=lines),
            ).status_code
            == 409
        )
    assert client.post(path, json=dict(lines=lines)).status_code == 409
    assert (
        client.post(path + "/print", json=dict(lines=lines, zone="UTC")).status_code
        == 409
    )
    ok(send(client, old, "receive", condition="Good"))
    assert detail(client, key)["outstanding"]["state"] == "received"
    assert ok(client.get(group, params={"scope": "staff"}))["awaiting_reshelving"]
    assert send(client, key, "pick").status_code == 409
    assert send(client, key, "dispatch").status_code == 409
    with (
        pytest.raises(psycopg.errors.CheckViolation, match="Invalid loan transition"),
        db() as conn,
    ):
        conn.execute(
            "SELECT set_config('app.user_id',%s,true),set_config('app.physical_request_action','pick',true)",
            (str(worker),),
        )
        conn.execute(
            "UPDATE physical_request_lines SET state='preparing',action='pick',worker_id=%s,version=version+1 WHERE id=%s",
            (worker, key),
        )
    ok(send(client, old, "reshelve"))
    row = detail(client, key)
    assert (
        row["in_storage"]
        and not row["awaiting_reshelving"]
        and row["outstanding"] is None
    )
    assert not ok(client.get(group, params={"scope": "staff"}))["awaiting_reshelving"]
    assert ok(client.post(path, json=dict(lines=lines)))["total"] == 1
    ok(send(client, key, "pick"))
    assert detail(client, key)["state"] == "preparing"
    assert send(client, key, "dispatch").json()["detail"]["code"] == "req_pick_early"


def test_new_approval_after_receipt_waits_for_reshelving(client, aggregation):
    item = aggregation["id"]
    (old,), me, *_ = ready(client, [item])
    ok(send(client, old, "dispatch"))
    ok(send(client, old, "handover", recipient_id=me))
    accept_delivery(client, old)
    ok(send(client, old, "return_transit"))
    start = datetime.fromisoformat(detail(client, old)["allocation_end"])
    login(client, "phase7@test.invalid")
    key = book(client, [item], me, start)["line_ids"][0]
    login(client, "second@test.invalid")
    ok(act(client, key, "review"))
    assert detail(client, key)["can_book_ahead"]
    ok(send(client, old, "receive", condition="Good"))
    assert not detail(client, key)["can_book_ahead"]
    assert act(client, key, "approve").status_code == 409
    assert detail(client, key)["state"] == "under_review"
    ok(send(client, old, "reshelve"))
    ok(act(client, key, "approve"))


def test_group_booking_on_loan_and_conflicting_allocations(client, aggregation):
    units = items(client, aggregation)
    keys, me, *_ = ready(client, units)
    for key in keys:
        ok(send(client, key, "dispatch"))
        ok(send(client, key, "handover", recipient_id=me))
        accept_delivery(client, key)
    start = datetime.now(timezone.utc) + timedelta(days=7)
    login(client, "phase7@test.invalid")
    request = book(client, units, me, start)
    conflict = book(client, [units[1]], me, start)["line_ids"][0]
    login(client, "second@test.invalid")
    path = f"{BASE}/groups/{request['id']}"
    page = ok(client.get(path, params=dict(scope="staff", limit=1, review_offset=0)))
    assert len(page["review_selection"]) == 3 and all(
        r["can_book_ahead"] for r in page["review_selection"]
    )
    assert all("outstanding" not in r for r in page["review_selection"])
    assert page["items"][0]["outstanding"]["state"] == "on_loan"
    ok(
        client.post(
            path + "/decisions",
            json=body(client, request["line_ids"], "approve", begin_review=True),
        )
    )
    ok(act(client, conflict, "review"))
    assert (
        act(client, conflict, "approve").json()["detail"]["code"] == "request_overlap"
    )
    assert detail(client, conflict)["state"] == "under_review"
    ok(
        send(
            client, keys[0], "extend", deadline=(start + timedelta(hours=1)).isoformat()
        )
    )
    assert send(client, keys[0], "approve_extension").status_code == 409


def test_outstanding_link_rechecks_visibility(client, aggregation):
    item = aggregation["id"]
    (old,), me, worker, _, site = ready(client, [item])
    ok(send(client, old, "dispatch"))
    ok(send(client, old, "handover", recipient_id=me))
    accept_delivery(client, old)
    request = book(
        client, [item], worker, datetime.now(timezone.utc) + timedelta(days=7)
    )
    key = request["line_ids"][0]
    assert detail(client, key)["outstanding"]["id"] == old
    with db() as conn:
        conn.execute(
            "DELETE FROM space_site_grants WHERE site_id=%s AND permission_code LIKE 'physical_requests.%%'",
            (site,),
        )
    assert client.get(f"{BASE}/lines/{old}").status_code == 404
    for row in (
        detail(client, key),
        ok(client.get(f"{BASE}/groups/{request['id']}"))["items"][0],
    ):
        assert row["outstanding"] is None and "outstanding_id" not in row
        assert row["awaiting_reshelving"] and not row["manage"]
    assert act(client, key, "approve").status_code == 403


def test_advance_booking_upgrade_preserves_active_custody(client, aggregation):
    (old,), me, *_ = ready(client, [aggregation["id"]])
    ok(send(client, old, "dispatch"))
    ok(send(client, old, "handover", recipient_id=me))
    accept_delivery(client, old)
    folder = Path(__file__).resolve().parents[4] / "database/migrations"
    upgrade = folder / "162_physical_advance_booking.sql"
    with db() as conn, conn.transaction(force_rollback=True):

        def snapshot():
            return (
                conn.execute(
                    "SELECT * FROM physical_request_lines ORDER BY id"
                ).fetchall(),
                conn.execute("SELECT * FROM physical_custody ORDER BY id").fetchall(),
            )

        def functions():
            return conn.execute(
                "SELECT proname,prosrc FROM pg_proc WHERE proname IN ('guard_physical_request_line','record_physical_request_line','guard_physical_loan_change','physical_request_outstanding','notify_physical_loan') ORDER BY proname"
            ).fetchall()

        before = snapshot()
        canonical = functions()
        assert len(canonical) == 5 and before[1]
        for version in ("159", "160"):
            sql = next(folder.glob(version + "_*.sql")).read_text()
            conn.execute(
                sql[sql.index("CREATE OR REPLACE FUNCTION") : sql.index("END $$;") + 7],
                prepare=False,
            )
        conn.execute(
            "DROP FUNCTION public.physical_request_outstanding(bigint,bigint,timestamptz)"
        )
        conn.execute("DELETE FROM schema_migrations WHERE version=%s", (upgrade.stem,))
        conn.execute(transaction_body(upgrade), prepare=False)
        assert snapshot() == before
        upgrade = folder / "165_physical_request_dates_review.sql"
        conn.execute("DELETE FROM schema_migrations WHERE version=%s", (upgrade.stem,))
        conn.execute(transaction_body(upgrade), prepare=False)
        upgrade = folder / "166_physical_delivery_acknowledgement.sql"
        conn.execute("DELETE FROM schema_migrations WHERE version=%s", (upgrade.stem,))
        conn.execute("DROP FUNCTION public.schedule_physical_acknowledgement(public.physical_request_lines)")
        conn.execute("DROP FUNCTION public.physical_working_deadline(timestamptz,integer,integer[],integer,integer,text)")
        conn.execute(transaction_body(upgrade), prepare=False)
        assert snapshot() == before
        assert conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version=%s", (upgrade.stem,)
        ).fetchone()
        upgrade = folder / "168_physical_extension_managers.sql"
        conn.execute("DELETE FROM schema_migrations WHERE version=%s", (upgrade.stem,))
        conn.execute(transaction_body(upgrade), prepare=False)
        assert snapshot() == before
        assert conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version=%s", (upgrade.stem,)
        ).fetchone()
        upgrade = folder / "169_physical_notice_events.sql"
        conn.execute("DROP FUNCTION capture_physical_notice(bigint,text,timestamptz,bigint[])")
        conn.execute("DROP FUNCTION capture_physical_authority(physical_notice_events,bigint[],boolean)")
        conn.execute("DROP TABLE physical_notice_authority, physical_notice_items, physical_notice_events")
        conn.execute("DELETE FROM schema_migrations WHERE version=%s", (upgrade.stem,))
        conn.execute(transaction_body(upgrade), prepare=False)
        assert functions() == canonical and snapshot() == before
        assert conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version=%s", (upgrade.stem,)
        ).fetchone()
        assert conn.execute(
            "SELECT can_book FROM physical_request_outstanding(%s,-3,now()+interval '9 days')",
            (aggregation["id"],),
        ).fetchone()["can_book"]
