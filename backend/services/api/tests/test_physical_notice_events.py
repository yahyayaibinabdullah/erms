"""Check durable capture, selection at the event, and delivery after a restart."""

from pathlib import Path

import pytest

from tools.initialize_database import transaction_body
from .. import physical_request_notifications as notices
from .test_physical_notice_batches import activate, drain, manual_delivery, messages
from .test_physical_request_groups import items
from .test_physical_requests import _set_aggregation_acl, db, ok, prepare, prepare_notices, submit

pytestmark = pytest.mark.usefixtures("manual_delivery")


def test_authority_at_event_and_delivery(client, aggregation):
    units = items(client, aggregation)
    me, worker, role, site = prepare(client, units)
    with db() as c:
        activate(c)
        other = c.execute(
            """INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id)
               SELECT org_unit_id,'NOTICE-OTHER','Other staff',profile_id,security_level_id
               FROM roles WHERE id=%s RETURNING id""", (role,),
        ).fetchone()["id"]
        c.execute("INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES(%s,%s,'physical_requests.manage')", (site, other))
        first, late = [r["id"] for r in c.execute(
            """INSERT INTO users(name,email) VALUES ('First','first@test.invalid'),
               ('Late','late@test.invalid') RETURNING id"""
        )]
        c.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)", (first, other))
    def grant(item):
        with db() as c:
            c.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
                SELECT %s,'role',%s,id FROM permissions WHERE code='aggregation.view'""", (item, other))

    grant(units[0])
    result = ok(submit(client, units, me))
    ids = result["line_ids"]
    with db() as c:
        assert not c.execute("SELECT 1 FROM physical_request_notices").fetchone()
        assert c.execute("SELECT count(*) AS n FROM physical_notice_events").fetchone()["n"] == 1
        assert c.execute("SELECT count(*) AS n FROM physical_notice_items").fetchone()["n"] == 3
        c.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)", (late, role))
    grant(units[1])
    _set_aggregation_acl(units[2], role, set())
    with db() as c:
        with c.transaction(force_rollback=True):
            assert notices.prepare_pending(c) == 1
            assert c.execute("SELECT 1 FROM physical_request_notices").fetchone()
    with db() as busy:
        busy.execute("SELECT id FROM physical_request_lines WHERE id=%s FOR UPDATE", (ids[2],))
        assert notices._process(notices.prepare_pending) == 1
        assert notices._process(notices.deliver_pending) == 0
        assert busy.execute("SELECT count(*) n FROM physical_notice_items").fetchone()["n"] == 1
        assert busy.execute("SELECT count(*) n FROM physical_request_notices").fetchone()["n"] == 3
    with db() as c:
        prepare_notices(c)
        assert not c.execute("SELECT 1 FROM physical_notice_events").fetchone()
        assert not c.execute("SELECT 1 FROM physical_notice_authority").fetchone()
        rows = c.execute("SELECT user_id,line_id FROM physical_request_notices").fetchall()
        assert {(r["user_id"], r["line_id"]) for r in rows} == {
            (worker, ids[0]), (worker, ids[1]), (worker, ids[2]), (first, ids[0])
        }
    assert drain() == 2 and not drain()
    with db() as c:
        assert {r["person"] for r in messages(c, "submitted")} == {worker, first}
        assert not c.execute("SELECT 1 FROM physical_request_notices WHERE line_id=%s", (ids[2],)).fetchone()


def test_all_types_use_the_event_queue(client, aggregation):
    units = items(client, aggregation)
    me, worker, role, _ = prepare(client, units)
    ids = ok(submit(client, units, me))["line_ids"]
    with db() as c:
        c.execute("DELETE FROM physical_notice_events")
        c.execute("SELECT set_config('app.user_id',%s,true)", (str(me),))
        c.execute(
            """WITH manager AS (
                INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id,is_information_governance)
                SELECT r.org_unit_id,'NOTICE-GOV','Records Manager',p.id,r.security_level_id,true FROM roles r
                CROSS JOIN profiles p WHERE r.id=%s AND p.code='INFO_GOV_MGR' RETURNING id)
               INSERT INTO user_role_assignments(user_id,role_id) SELECT %s,id FROM manager""",
            (role, worker),
        )
        c.execute(
            """SELECT capture_physical_notice(line,kind,CASE WHEN kind IN
               ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation')
               THEN now() END) FROM unnest(%s::bigint[]) line CROSS JOIN unnest(%s::text[]) kind""",
            (ids, list(notices.KINDS)),
        )
        assert not c.execute("SELECT 1 FROM physical_request_notices").fetchone()
        assert c.execute("SELECT count(*) n FROM physical_notice_events").fetchone()["n"] == 28
        assert c.execute("SELECT count(*) n FROM physical_notice_items").fetchone()["n"] == 84
        prepare_notices(c)
        rows = c.execute(
            """SELECT kind,user_id,array_agg(line_id ORDER BY line_id) ids,
               count(DISTINCT batch_key) batches FROM physical_request_notices GROUP BY kind,user_id"""
        ).fetchall()
        assert {r["kind"] for r in rows} == set(notices.KINDS)
        assert all(r["ids"] == sorted(ids) and r["batches"] == 1 for r in rows)
        assert {r["kind"] for r in rows if r["user_id"] == me} == {
            "conflict", "ack_required", "ack_reminder", "ack_admin", "non_receipt", "recall",
            "advance", "due", "overdue", "review_required",
        }


def test_upgrade_keeps_pending_and_delivered_groups(client, aggregation):
    units = items(client, aggregation)
    me, worker, _, _ = prepare(client, units)
    with db() as c:
        activate(c)
    ok(submit(client, units[:1], me))
    assert drain() == 1
    ok(submit(client, units[1:], me))
    migration = Path("database/migrations/169_physical_notice_events.sql")
    with db() as c:
        prepare_notices(c)
        previous = c.execute("SELECT * FROM physical_request_notices ORDER BY id").fetchall()
        assert len(previous) == 3 and sum(bool(r["sent_at"]) for r in previous) == 1
        c.execute("DROP FUNCTION capture_physical_notice(bigint,text,timestamptz,bigint[])")
        c.execute("DROP FUNCTION capture_physical_authority(physical_notice_events,bigint[],boolean)")
        c.execute("DROP TABLE physical_notice_authority, physical_notice_items, physical_notice_events")
        c.execute("DELETE FROM schema_migrations WHERE version=%s", (migration.stem,))
        c.execute(transaction_body(migration), prepare=False)
        assert c.execute("SELECT * FROM physical_request_notices ORDER BY id").fetchall() == previous
    assert drain() == 1 and not drain()
    with db() as c:
        deliveries = messages(c, "submitted")
        assert len(deliveries) == 2 and all(d["person"] == worker for d in deliveries)
