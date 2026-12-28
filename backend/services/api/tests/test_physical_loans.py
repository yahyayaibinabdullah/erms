"""Test dispatch, receipt, and return with real permissions and a reserved home."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .test_physical_requests import prepare_notices
from .test_physical_requests import (
    ACL,
    BASE,
    _set_aggregation_acl,
    act,
    db,
    detail,
    login,
    ok,
    prepare,
)


def ready(client, items, *, days_before=0, deadline=None, referred=False):
    me, worker, role, site = prepare(client, items)
    for item in items:
        _set_aggregation_acl(item, role, ACL | {"aggregation.physical_request.fulfil"})
    now = datetime.now(timezone.utc)
    payload = dict(
        command_id=str(uuid4()),
        aggregation_ids=items,
        recipient_id=me,
        purpose="Inspect originals",
        starts_at=(now - timedelta(hours=1, days=days_before)).isoformat(),
        ends_at=(now + timedelta(hours=1)).isoformat(),
        return_at=(now + timedelta(days=4)).isoformat(),
    )
    keys = ok(client.post(BASE, json=payload))["line_ids"]
    login(client, "second@test.invalid")
    for key in keys:
        ok(act(client, key, "review"))
        if referred:
            ok(act(client, key, "refer", referred_to_id=worker))
        ok(
            act(
                client,
                key,
                "approve",
                **(
                    {"approved_deadline": deadline.isoformat()}
                    if deadline and key == keys[-1]
                    else {}
                ),
            )
        )
    return keys, me, worker, role, site


def command(c, key, action, **values):
    line = detail(c, key)
    selected = dict(id=key, version=line["version"])
    if action == "reshelve":
        selected.update(space_id=line["home_id"], box_id=line["home_box_id"])
    return dict(
        command_id=str(uuid4()),
        lines=[selected],
        action=action,
        **(
            dict(reason="Physical handling")
            if action in ("recall", "failed_delivery", "extend", "reject_extension")
            else {}
        ),
        **values,
    )


def send(c, key, action, **values):
    return c.post(BASE + "/handling", json=command(c, key, action, **values))


def accept_delivery(client, *ids):
    login(client, "phase7@test.invalid")
    rows = [detail(client, key) for key in ids]
    assert all(row["state"] == "awaiting_acknowledgement" for row in rows)
    ok(client.post(
        f"{BASE}/groups/{rows[0]['request_id']}/recipient",
        json=dict(command_id=str(uuid4()), action="acknowledge",
                  lines=[dict(id=row["id"], version=row["version"]) for row in rows]),
    ))
    login(client, "second@test.invalid")


def test_manual_loan(client, aggregation):
    item = aggregation["id"]
    (key,), me, worker, role, site = ready(client, [item])
    from .test_phase7_mutation_authorization import _set_record_acl

    with db() as c:
        c.execute("SELECT set_config('app.user_id',%s,true)", (str(me),))
        c.execute(
            """INSERT INTO profile_privileges(profile_id,privilege_id) SELECT r.profile_id,p.id
            FROM roles r JOIN privileges p ON p.code='record.view' WHERE r.id=%s ON CONFLICT DO NOTHING""",
            (role,),
        )
        child = c.execute(
            """INSERT INTO aggregations(parent_aggregation_id,aggregation_number,title,medium,owning_org_unit_id)
            SELECT id,'CH-LOAN','Child',medium,owning_org_unit_id FROM aggregations WHERE id=%s RETURNING id""",
            (item,),
        ).fetchone()
        record = c.execute(
            """INSERT INTO records(aggregation_id,record_number,title,owning_org_unit_id)
            SELECT id,'REC-LOAN','Contents',owning_org_unit_id FROM aggregations WHERE id=%s RETURNING id""",
            (item,),
        ).fetchone()
    _set_record_acl(record["id"], role, {"record.view"})
    _set_aggregation_acl(
        child["id"], role, ACL | {"aggregation.physical_request.fulfil"}
    )
    with db() as c:
        courier = c.execute(
            """INSERT INTO users(name,email,account_type) VALUES('Courier service','courier@test.invalid','service') RETURNING id"""
        ).fetchone()["id"]
    ok(send(client, key, "pick"))
    payload = command(
        client, key, "dispatch", taken_to="Sharjah Police", custodian_id=courier
    )
    ok(client.post(BASE + "/handling", json=payload))
    ok(client.post(BASE + "/handling", json=payload))
    line = detail(client, key)
    assert line["state"] == "in_transit" and line["taken_to"] == "Sharjah Police"
    assert datetime.fromisoformat(line["due_at"]) - datetime.fromisoformat(
        line["dispatched_at"]
    ) == timedelta(days=4)
    child_custody = ok(client.get(f"{BASE}/aggregations/{child['id']}/custody"))
    assert (
        child_custody["custodian"] == "Courier service"
        and child_custody["taken_to"] == "Sharjah Police"
    )
    assert (
        ok(client.get(f"/api/v1/records/{record['id']}"))["effective_current_location"]
        == "Outside registered spaces"
    )
    import psycopg
    import pytest

    with pytest.raises(psycopg.errors.CheckViolation), db() as conn:
        conn.execute(
            "UPDATE physical_custody SET taken_to='Unrecorded movement' WHERE line_id=%s",
            (key,),
        )
    with db() as conn:
        unit = conn.execute(
            "SELECT current_space_id,assigned_space_id FROM aggregations WHERE id=%s",
            (item,),
        ).fetchone()
        assert unit == dict(current_space_id=-3, assigned_space_id=line["home_id"])
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM physical_loan_alarms WHERE line_id=%s",
                (key,),
            ).fetchone()["n"]
            == 5
        )
    assert send(client, key, "failed_delivery").status_code == 422
    failed = command(client, key, "failed_delivery", next_action="Try again tomorrow")
    assert (
        client.post(BASE + "/handling", json=dict(failed, reason=None)).status_code
        == 422
    )
    ok(client.post(BASE + "/handling", json=failed))
    assert send(client, key, "handover", recipient_id=worker).status_code == 409
    ok(send(client, key, "handover", recipient_id=me))
    accept_delivery(client, key)
    assert detail(client, key)["taken_to"] == "Sharjah Police"
    assert (
        ok(client.get(f"{BASE}/aggregations/{child['id']}/custody"))["taken_to"]
        == "Sharjah Police"
    )
    new_due = (datetime.fromisoformat(line["due_at"]) + timedelta(days=3)).isoformat()
    ok(send(client, key, "extend", deadline=new_due))
    assert detail(client, key)["due_at"] == line["due_at"]
    ok(send(client, key, "approve_extension"))
    extended = ok(client.get(BASE, params=dict(scope="staff", sort="due_at")))["items"][
        0
    ]
    assert datetime.fromisoformat(extended["due_at"]) == datetime.fromisoformat(new_due)
    assert not extended["overdue"]
    ok(send(client, key, "recall"))
    ok(send(client, key, "return_transit"))
    ok(send(client, key, "receive", condition="Good"))
    with db() as conn:
        assert not conn.execute(
            "SELECT 1 FROM physical_loan_alarms WHERE line_id=%s", (key,)
        ).fetchone()
    assert detail(client, key)["taken_to"] is None
    ok(send(client, key, "reshelve"))
    assert detail(client, key)["state"] == "reshelved"
    with db() as conn:
        events = conn.execute(
            """SELECT operation, after_state->>'request_reason' AS explanation
            FROM event_history WHERE after_state->>'physical_request_line_id'=%s
            AND operation LIKE 'PHYSICAL_REQUEST_%%'""",
            (str(key),),
        ).fetchall()
    reasons = {r["operation"]: r["explanation"] for r in events}
    for action in (
        "DISPATCH",
        "HANDOVER",
        "APPROVE_EXTENSION",
        "RETURN_TRANSIT",
        "RECEIVE",
        "RESHELVE",
    ):
        assert reasons["PHYSICAL_REQUEST_" + action] is None
    assert reasons["PHYSICAL_REQUEST_FAILED_DELIVERY"] == "Physical handling"


def test_scanned_round_trip_and_recovery(client, aggregation):
    from .test_physical_scanning import label

    item = aggregation["id"]
    (key,), me, _, role, site = ready(client, [item])
    home = detail(client, key)["home_id"]
    unit, place, worker = [
        label(client, kind, id)["payload"]
        for kind, id in (("aggregation", item), ("space", home), ("worker", None))
    ]
    for action in ("pick", "dispatch", "handover", "receive", "reshelve"):
        values = (
            {"recipient_id": me}
            if action == "handover"
            else {"condition": "Complete"} if action == "receive" else {}
        )
        payload = command(client, key, action, **values)
        selection = dict(action=action, lines=payload["lines"])
        uuid = str(uuid4())
        path = BASE + "/handling-scans/" + uuid
        s = ok(client.put(path, json=selection))
        if action == "pick":
            with db() as c:
                c.execute(
                    "DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code='physical_requests.fulfil'",
                    (site, role),
                )
            assert client.get(path).status_code == 403
            assert (
                client.post(
                    path + "/step", json=dict(version=s["version"], action="finish")
                ).status_code
                == 403
            )
            assert (
                client.post(
                    path + "/input",
                    json=dict(
                        version=s["version"],
                        event_id=str(uuid4()),
                        value=unit,
                        observed_at=datetime.now(timezone.utc).isoformat(),
                    ),
                ).status_code
                == 403
            )
            with db() as c:
                c.execute(
                    "INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES (%s,%s,'physical_requests.fulfil')",
                    (site, role),
                )
        assert (
            ok(client.put(BASE + "/handling-scans/" + str(uuid4()), json=selection))[
                "id"
            ]
            == uuid
        )

        def frame(code):
            return client.post(
                path + "/input",
                json=dict(
                    version=s["version"],
                    event_id=str(uuid4()),
                    value=code,
                    observed_at=datetime.now(timezone.utc).isoformat(),
                ),
            )

        if action == "reshelve":
            s = ok(frame(place))
        if action == "receive":
            assert frame(place).status_code == 404
        assert frame("unregistered").status_code == 404
        s = ok(frame(unit))
        assert frame(unit).status_code == 409
        s = ok(
            client.post(
                path + "/step", json=dict(version=s["version"], action="finish")
            )
        )
        assert frame(unit).status_code == 409
        s = ok(frame(worker))
        assert s["step"] == "review" and ok(client.get(path))["step"] == "review"
        payload["scan_session_id"] = uuid
        ok(client.post(BASE + "/handling", json=payload))
        assert ok(client.get(path))["step"] == "done"
        if action == "handover":
            accept_delivery(client, key)
    assert detail(client, key)["state"] == "reshelved"
    with db() as c:
        assert (
            c.execute(
                """SELECT count(*) AS n FROM event_history WHERE entity_type='aggregation' AND entity_id=%s
            AND operation LIKE 'PHYSICAL_REQUEST_%%' AND metadata ? 'verified_worker_id'""",
                (item,),
            ).fetchone()["n"]
            == 5
        )


def test_alarms_retry_and_access_loss(client, aggregation):
    from pathlib import Path
    from tools.configure_hold_notifications import configure
    from ..physical_request_notifications import _process, deliver_pending
    from ..physical_request_notifications import schedule

    item = aggregation["id"]
    (key,), me, worker, role, site = ready(client, [item])
    ok(send(client, key, "dispatch"))
    with db() as c:
        c.execute(
            (
                Path(__file__).resolve().parents[4]
                / "database/seeds/physical-request-notification-producers.sql"
            ).read_text(),
            prepare=False,
        )
        c.execute("SELECT set_config('app.user_id','1',true)")
        configure(c, 1, "Archive", "physical-request")
        governance = c.execute(
            """INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id,is_information_governance)
            SELECT r.org_unit_id,'LOAN-GOV','Records Manager',p.id,r.security_level_id,true FROM roles r
            CROSS JOIN profiles p WHERE r.id=%s AND p.code='INFO_GOV_MGR' RETURNING id""",
            (role,),
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)",
            (worker, governance),
        )
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        c.execute(
            "UPDATE physical_loan_alarms SET scheduled_at=now()-interval '1 minute' WHERE kind IN ('due','overdue','escalation') AND line_id=%s",
            (key,),
        )
        assert schedule(c) == 3
        assert schedule(c) == 0
        prepare_notices(c)
        assert (
            c.execute(
                "SELECT count(*) AS n FROM physical_request_notices WHERE line_id=%s AND kind='overdue'",
                (key,),
            ).fetchone()["n"]
            == 2
        )
    _process(deliver_pending)
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        delivered = c.execute(
            """SELECT count(*) AS n FROM physical_request_notices n JOIN message_request_receipts r
            ON r.source_event_id=n.id::text AND r.producer_code='physical_requests.overdue'
            WHERE n.kind='overdue' AND n.line_id=%s AND n.sent_at IS NOT NULL""",
            (key,),
        ).fetchone()["n"]
        assert delivered == 2
        escalated = c.execute(
            "SELECT user_id,sent_at FROM physical_request_notices WHERE line_id=%s AND kind='escalation'",
            (key,),
        ).fetchall()
        assert [row["user_id"] for row in escalated] == [worker] and escalated[0][
            "sent_at"
        ]
        c.execute(
            "DELETE FROM user_role_assignments WHERE user_id=%s AND role_id=%s",
            (me, role),
        )
        schedule(c)
        assert (
            c.execute(
                "SELECT FROM physical_loan_reviews WHERE line_id=%s", (key,)
            ).fetchone()
            is not None
        )
    assert send(client, key, "handover", recipient_id=me).status_code in (403, 404)
    ok(send(client, key, "receive", condition="Good"))
    ok(send(client, key, "reshelve"))


def test_partial_dispatch_terms_home_change_and_failed_batch(
    client, aggregation, monkeypatch
):
    from .. import physical_loans

    first = aggregation["id"]
    second = ok(
        client.post(
            "/api/v1/aggregations",
            json=dict(aggregation_number="LOAN-2", title="Second", classification_id=1),
        )
    )["id"]
    fixed = datetime.now(timezone.utc) + timedelta(days=7)
    (a, b), me, worker, role, site = ready(
        client, [first, second], days_before=2, deadline=fixed
    )

    def page(index, reverse=False):
        criteria = dict(
            scope="staff", sort="due_at", descending=reverse, limit=1, offset=index
        )
        return ok(client.get(BASE, params=criteria))["items"][0]

    for reverse in (False, True):
        dated, duration = page(0, reverse), page(1, reverse)
        assert (
            dated["id"] == b
            and datetime.fromisoformat(dated["approved_deadline"]) == fixed
        )
        assert duration["id"] == a and duration["approved_days"] == 4
        assert dated["due_at"] is duration["due_at"] is None
    combined = command(client, a, "dispatch")
    combined["lines"] += command(client, b, "dispatch")["lines"]
    combined["lines"][1]["version"] += 1
    assert client.post(BASE + "/handling", json=combined).status_code == 412
    assert detail(client, a)["state"] == "approved"
    for unit, error in ((a, "req_pick_missed"), (b, "req_pick_return_passed")):
        with monkeypatch.context() as patch:
            patch.setattr(physical_loans, "handling_time", lambda _: fixed)
            response = send(client, unit, "dispatch")
            assert response.status_code == 409
            assert response.json()["detail"]["code"] == error
            assert detail(client, unit)["state"] == "approved"
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    with monkeypatch.context() as patch:
        patch.setattr(physical_loans, "handling_time", lambda _: yesterday)
        ok(send(client, a, "dispatch", taken_to="Reading room"))
    assert detail(client, b)["state"] == "approved"
    ok(send(client, b, "dispatch"))
    assert datetime.fromisoformat(detail(client, a)["due_at"]) == yesterday + timedelta(
        days=4
    )
    assert datetime.fromisoformat(detail(client, b)["due_at"]) == fixed
    assert [page(i)["id"] for i in (0, 1)] == [a, b]
    assert [page(i, True)["id"] for i in (0, 1)] == [b, a]
    assert datetime.fromisoformat(page(0)["due_at"]) == yesterday + timedelta(days=4)
    assert (
        ok(client.get(f"{BASE}/aggregations/{first}/custody"))["taken_to"]
        == "Reading room"
    )
    node = f"/api/v1/physical-spaces/nodes/{site}"
    home = ok(
        client.post(
            node + "/children",
            headers={"If-Match": str(ok(client.get(node))["version"])},
            json=dict(
                code="SH2", name="New home", storage_order=2, security_level_id=1
            ),
        )
    )["id"]
    path = f"/api/v1/aggregations/{first}"
    ok(
        client.post(
            path + "/location",
            headers={"If-Match": str(ok(client.get(path))["version"])},
            json=dict(assigned_space_id=home, reason="Change the reserved home"),
        )
    )
    with db() as c:
        prepare_notices(c)
        assert c.execute(
            "SELECT 1 FROM physical_request_notices WHERE line_id=%s AND kind='home_changed'",
            (a,),
        ).fetchone()
    node = f"/api/v1/physical-spaces/nodes/{home}"
    data = ok(client.get(node))
    ok(
        client.put(
            node,
            headers={"If-Match": str(data["version"])},
            json={
                **{
                    k: data[k]
                    for k in ("name", "code", "storage_order", "security_level_id")
                },
                "deactivated": True,
                "deactivation_reason": "Maintenance",
            },
        )
    )
    ok(send(client, a, "receive", condition="Good"))
    ok(send(client, a, "reshelve"))
    assert (
        ok(client.get(path))["current_space_id"] == home
        and detail(client, b)["state"] == "in_transit"
    )


def test_site_denial_and_audit_rollback(client, aggregation):
    item = aggregation["id"]
    (key,), me, worker, role, site = ready(client, [item])
    payload = command(client, key, "dispatch")
    with db() as c:
        c.execute(
            """CREATE FUNCTION test_reject_dispatch_event() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'Test audit failure' USING ERRCODE='23514'; END $$"""
        )
        c.execute(
            """CREATE TRIGGER test_reject_dispatch BEFORE INSERT ON event_history FOR EACH ROW
            WHEN (NEW.operation='PHYSICAL_REQUEST_DISPATCH') EXECUTE FUNCTION test_reject_dispatch_event()"""
        )
    assert client.post(BASE + "/handling", json=payload).status_code >= 400
    with db() as c:
        assert not c.execute(
            "SELECT 1 FROM physical_custody WHERE line_id=%s", (key,)
        ).fetchone()
        c.execute("DROP TRIGGER test_reject_dispatch ON event_history")
        c.execute("DROP FUNCTION test_reject_dispatch_event()")
        c.execute(
            "DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code='physical_requests.fulfil'",
            (site, role),
        )
    assert client.post(BASE + "/handling", json=payload).status_code == 403
    assert client.get(f"{BASE}/lines/{key}/handling-options/spaces").status_code == 403
    start = BASE + "/handling-scans/" + str(uuid4())
    assert (
        client.put(
            start, json=dict(action="dispatch", lines=payload["lines"])
        ).status_code
        == 403
    )
    assert detail(client, key)["state"] == "approved"
    with db() as c:
        c.execute("DELETE FROM user_role_assignments WHERE user_id=%s", (worker,))
    assert (
        client.post(BASE + "/handling-selection", json={"line_ids": [key]}).status_code
        == 404
    )
    assert client.get(f"{BASE}/aggregations/{item}/custody").status_code == 404


def test_boxed_return_requires_the_assigned_box(client, aggregation):
    from .test_physical_placement import register, move_box
    from .test_physical_scanning import label

    item = aggregation["id"]
    (key,), me, worker, role, site = ready(client, [item])
    home = detail(client, key)["home_id"]
    box = register(client, {"id": site})
    ok(move_box(client, box, current_space_id=home, assigned_space_id=home))
    path = f"/api/v1/aggregations/{item}"
    ok(
        client.post(
            path + "/location",
            headers={"If-Match": str(ok(client.get(path))["version"])},
            json=dict(
                current_box_id=box["id"],
                assigned_box_id=box["id"],
                reason="Pack originals",
            ),
        )
    )
    ok(send(client, key, "dispatch"))
    unit = ok(client.get(path))
    assert unit["current_box_id"] is None and unit["assigned_box_id"] == box["id"]
    payload = command(client, key, "receive", condition="Good")
    payload["lines"][0]["space_id"] = home
    assert client.post(BASE + "/handling", json=payload).status_code == 409
    payload = command(
        client, key, "receive", condition="Good", staging_area="Returns desk"
    )
    ok(client.post(BASE + "/handling", json=payload))
    unit = ok(client.get(path))
    assert unit["current_box_id"] is None and unit["assigned_box_id"] == box["id"]
    assert detail(client, key)["taken_to"] == "Returns desk"
    assert detail(client, key)["state"] == "received"
    with db() as c:
        assert c.execute(
            "SELECT 1 FROM aggregations WHERE id=%s AND current_space_id=-3 AND assigned_space_id=%s",
            (item, home),
        ).fetchone()
    payload = command(client, key, "reshelve")
    sid = str(uuid4())
    scan = BASE + "/handling-scans/" + sid
    s = ok(client.put(scan, json=dict(action="reshelve", lines=payload["lines"])))

    def observe(kind, id=None):
        return ok(
            client.post(
                scan + "/input",
                json=dict(
                    version=s["version"],
                    event_id=str(uuid4()),
                    value=label(client, kind, id)["payload"],
                    observed_at=datetime.now(timezone.utc).isoformat(),
                ),
            )
        )

    s = observe("space", home)
    s = observe("aggregation", item)
    assert (
        client.post(
            scan + "/step", json=dict(action="finish", version=s["version"])
        ).status_code
        == 409
    )
    s = observe("box", box["id"])
    ok(client.post(scan + "/step", json=dict(action="cancel", version=s["version"])))
    sid = str(uuid4())
    scan = BASE + "/handling-scans/" + sid
    s = ok(client.put(scan, json=dict(action="reshelve", lines=payload["lines"])))
    s = observe("space", home)
    s = observe("box", box["id"])
    assert not s["lines"][0]["scanned"]
    s = observe("aggregation", item)
    s = ok(
        client.post(scan + "/step", json=dict(action="finish", version=s["version"]))
    )
    s = observe("worker")
    assert s["step"] == "review"
    payload["scan_session_id"] = sid
    ok(client.post(BASE + "/handling", json=payload))
    assert ok(client.get(path))["current_box_id"] == box["id"]
