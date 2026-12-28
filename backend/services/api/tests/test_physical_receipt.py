"""Verify separate delivery and receipt with the disposable PostgreSQL fixture."""

from datetime import datetime, timezone

from .test_application_settings import items as settings, save
from .test_physical_request_groups import GROUP, body, items
from .test_physical_requests import prepare_notices
from .test_physical_requests import db, detail, login, ok
from .test_physical_loans import ready
from ..physical_request_notifications import schedule


def test_partial_receipt_and_investigation(client, aggregation):
    c = client
    ids, me, worker, role, site = ready(c, items(c, aggregation))
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])

    def handling(keys, op, **values):
        return c.post(path + "/handling", json=body(c, keys, op, **values))

    def preview(keys, op):
        return c.post(path + "/handover-items", json=dict(
            action=op, lines=body(c, keys, op)["lines"], offset=0))

    ok(handling(ids, "dispatch", taken_to="Reading room"))
    due = detail(c, ids[0])["due_at"]
    ok(handling(ids, "handover", recipient_id=me))
    assert preview(ids, "non_receipt").status_code == 404
    assert c.post(path + "/recipient", json=body(c, ids, "acknowledge")).status_code == 403
    assert handling(ids, "extend").status_code == 409
    assert handling(ids, "receive", condition="Intact").status_code == 409
    with db() as conn:
        prepare_notices(conn)
        assert {row["custodian_id"] for row in conn.execute(
            "SELECT custodian_id FROM physical_custody WHERE line_id=ANY(%s)", (ids,)
        )} == {worker}
        assert {row["user_id"] for row in conn.execute(
            "SELECT user_id FROM physical_request_notices WHERE line_id=ANY(%s) AND kind='ack_required'", (ids,)
        )} == {me}
    login(c, "phase7@test.invalid")
    selection = ok(c.get(path, params=dict(scope="mine", limit=1, review_offset=0)))
    assert [r["id"] for r in selection["receipt_selection"]] == sorted(ids)
    assert ok(preview(ids, "acknowledge"))["total"] == 3
    assert ok(preview(ids, "non_receipt"))["total"] == 3
    assert c.post(path + "/recipient", json=body(c, ids, "non_receipt")).status_code == 422
    old = body(c, ids, "acknowledge")
    receipt = body(c, ids[:1], "acknowledge")
    assert ok(c.post(path + "/recipient", json=receipt)) == ok(c.post(path + "/recipient", json=receipt))
    assert c.post(path + "/recipient", json=old).status_code == 412
    report = body(c, ids[1:], "non_receipt", reason="Only one folder arrived")
    ok(c.post(path + "/recipient", json=report))
    assert c.post(path + "/recipient", json=body(c, ids[1:], "acknowledge")).status_code == 409
    assert [detail(c, i)["state"] for i in ids] == ["on_loan", "delivery_disputed", "delivery_disputed"]
    with db() as conn:
        prepare_notices(conn)
        assert conn.execute("SELECT 1 FROM physical_loan_alarms WHERE line_id=ANY(%s) AND kind LIKE 'ack_%%'", (ids,)).fetchone() is None
        assert conn.execute("SELECT 1 FROM physical_request_notices WHERE line_id=%s AND kind='non_receipt' AND user_id=%s", (ids[1], worker)).fetchone()
        conn.execute("SELECT notify_physical_loan(%s,'overdue',now())", (ids[1],))
        prepare_notices(conn)
        assert conn.execute("SELECT 1 FROM physical_request_notices WHERE line_id=%s AND kind='overdue' AND user_id=%s", (ids[1], me)).fetchone() is None
    login(c, "second@test.invalid")
    assert ok(preview(ids[1:], "resend_ack"))["total"] == 2
    assert ok(preview(ids[1:], "redeliver"))["total"] == 2
    assert handling(ids[1:], "resend_ack").status_code == 422
    assert handling(ids[1:], "redeliver", reason="In van").status_code == 422
    ok(handling(ids[1:2], "resend_ack", reason="Located at the desk"))
    with db() as conn:
        conn.execute("DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code='physical_requests.manage'", (site, role))
    assert preview(ids[2:], "redeliver").status_code == 404
    assert handling(ids[2:], "redeliver", reason="In van", next_action="Retry").status_code == 403
    with db() as conn:
        conn.execute("INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES (%s,%s,'physical_requests.manage')", (site, role))
    ok(handling(ids[2:], "redeliver", reason="In van", next_action="Retry"))
    assert [detail(c, i)["state"] for i in ids] == ["on_loan", "awaiting_acknowledgement", "in_transit"]
    assert all(detail(c, i)["due_at"] == due for i in ids)
    history = ok(c.get(path + "/history", params={"scope": "staff"}))["items"]
    assert {e.get("findings") for e in history if e["action"] == "non_receipt"} == {"Only one folder arrived"}
    login(c, "phase7@test.invalid")
    ok(c.post(path + "/recipient", json=body(c, ids[1:], "acknowledge")))
    assert all(detail(c, i)["state"] == "on_loan" for i in ids)


def test_receipt_calendar_and_notices(client, aggregation):
    before = settings(client)
    assert [before[k]["value"] for k in ("WORKING_DAYS", "WORKING_START_HOUR", "WORKING_END_HOUR",
            "ACK_REMINDER_HOURS", "ACK_ADMIN_DAYS", "ACK_MANAGER_DAYS")] == [[1, 2, 3, 4], 8, 15, 4, 1, 2]
    for key, value in [("WORKING_DAYS", []), ("WORKING_DAYS", [1, 1]),
                       ("WORKING_START_HOUR", 15), ("ACK_ADMIN_DAYS", 2)]:
        assert save(client, {key: value}).status_code == 422
    ok(save(client, dict(WORKING_DAYS=[1, 5], WORKING_END_HOUR=16, ACK_REMINDER_HOURS=3)))
    (key,), me, worker, role, site = ready(client, [aggregation["id"]])
    from .test_physical_loans import send

    ok(send(client, key, "dispatch"))
    ok(send(client, key, "handover", recipient_id=me))
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        rows = c.execute("""SELECT a.kind,a.scheduled_at=physical_working_deadline(l.updated_at,
            CASE a.kind WHEN 'ack_reminder' THEN 3 WHEN 'ack_admin' THEN 8 ELSE 16 END,
            ARRAY[1,5],8,16,(SELECT value#>>'{}' FROM application_settings WHERE key='DEFAULT_WORKING_TIMEZONE')) AS valid
            FROM physical_loan_alarms a JOIN physical_request_lines l ON l.id=a.line_id
            WHERE a.line_id=%s AND a.kind LIKE 'ack_%%'""", (key,)).fetchall()
        assert len(rows) == 3 and all(r["valid"] for r in rows)
        for start, zone, expected in [
            ("2026-12-24T14:00+04:00", "Asia/Dubai", "2026-12-28T07:00Z"),
            ("2026-03-05T14:00-05:00", "America/New_York", "2026-03-09T15:00Z"),
            ("2026-10-29T14:00-04:00", "America/New_York", "2026-11-02T16:00Z"),
        ]:
            due = c.execute("SELECT physical_working_deadline(%s,4,ARRAY[1,2,3,4],8,15,%s) AS due", (start, zone)).fetchone()["due"]
            assert due.astimezone(timezone.utc) == datetime.fromisoformat(expected)
        c.execute("""UPDATE physical_loan_alarms SET scheduled_at=now()-interval '1 minute'
                  WHERE kind LIKE 'ack_%%' AND line_id=%s""", (key,))
        assert schedule(c) == 3 and schedule(c) == 0
        prepare_notices(c)
        recipients = {(r["kind"], r["user_id"]) for r in c.execute(
            "SELECT kind,user_id FROM physical_request_notices WHERE line_id=%s", (key,))}
        assert {("ack_reminder", me), ("ack_admin", worker)} <= recipients
    assert detail(client, key)["state"] == "awaiting_acknowledgement"


def test_recipient_who_dispatched_can_acknowledge(client, aggregation):
    ids, me, _, _, _ = ready(client, items(client, aggregation))
    login(client, "phase7@test.invalid")
    path = GROUP + "/" + str(detail(client, ids[0])["request_id"])
    chosen = ids[:2]
    for action in ("pick", "dispatch"):
        ok(client.post(path + "/handling", json=body(client, chosen, action)))
    response = body(client, chosen, "acknowledge")
    ok(client.post(path + "/recipient", json=response))
    assert [detail(client, i)["state"] for i in ids] == ["on_loan", "on_loan", "approved"]
    assert all(detail(client, i)["handed_to_id"] == me for i in chosen)
