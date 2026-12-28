"""Check grouped requests with database permissions and real HTTP sessions."""

import pytest
from psycopg.errors import CheckViolation
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from .test_physical_requests import prepare_notices
from .test_physical_requests import (
    BASE,
    db,
    prepare,
    ok,
    login,
    submit,
    detail,
    _set_aggregation_acl,
)
from .test_physical_loans import accept_delivery, ready

GROUP = BASE + "/groups"


def items(client, aggregation):
    return [aggregation["id"]] + [
        ok(
            client.post(
                "/api/v1/aggregations",
                json=dict(
                    aggregation_number=f"PACK-{i}",
                    title=f"Purchase {i}",
                    classification_id=1,
                ),
            )
        )["id"]
        for i in (2, 3)
    ]


def body(c, ids, action, **fields):
    return dict(
        command_id=str(uuid4()),
        lines=[dict(id=i, version=detail(c, i)["version"]) for i in ids],
        action=action,
        **(
            dict(reason="Check all selected originals")
            if action
            in (
                "reject",
                "cancel",
                "refer",
                "extend",
                "reject_extension",
                "recall",
                "request_dates",
            )
            else {}
        ),
        **fields,
    )


def test_members_recheck_access_before_paging_and_review_selection(client, aggregation):
    units = items(client, aggregation)
    me, _, role, _ = prepare(client, units)
    request = ok(submit(client, units, me))
    path = f"{GROUP}/{request['id']}"
    ids = request["line_ids"]
    login(client, "second@test.invalid")
    assert client.get(path, params=dict(scope="mine", limit=1, offset=1)).status_code == 404
    params = dict(scope="staff", limit=1)
    initial = ok(client.get(path, params=dict(params, review_offset=0)))
    assert [row["id"] for row in initial["review_selection"]] == ids
    _set_aggregation_acl(units[1], role, set())
    later = ok(client.get(path, params=dict(params, offset=1)))
    assert later["total"] == later["review_count"] == 2
    assert [row["id"] for row in later["items"]] == ids[2:]
    assert later["review_selection"] == []
    assert ok(client.get(path, params=dict(params, offset=2)))["items"] == []
    fresh = ok(client.get(path, params=dict(params, review_offset=0)))
    assert [row["id"] for row in fresh["review_selection"]] == [ids[0], ids[2]]
    assert fresh["revision"] != initial["revision"]
    for unit in (units[0], units[2]):
        _set_aggregation_acl(unit, role, set())
    assert client.get(path, params=params).status_code == 404


def test_group_decisions(client, aggregation):
    c = client
    units = items(c, aggregation)
    me, person, role, site = prepare(c, units)
    result = ok(submit(c, units, me))
    ids = result["line_ids"]
    path = GROUP + "/" + str(result["id"])
    for q in ("PACK-2", "Purchase 3", "Inspect originals", "#" + str(result["id"])):
        data = ok(c.get(GROUP, params=dict(q=q)))
        assert (
            data["mine_count"] == data["total"] == 1
            and data["items"][0]["item_count"] == 3
        )
    assert ok(c.get(GROUP, params={"q": "not-a-match"}))["total"] == 0
    login(c, "second@test.invalid")
    assert c.get(path).status_code == 404
    assert c.get(path + "/history").status_code == 404
    assert ok(c.get(GROUP))["total"] == 0
    page = ok(c.get(path, params={"scope": "staff", "limit": 2, "offset": 1}))
    assert page["total"] == 3 and [r["id"] for r in page["items"]] == ids[1:]
    review = body(c, ids, "review")
    do = path + "/decisions"
    assert c.post(GROUP + "/999999/decisions", json=review).status_code == 404
    assert (
        ok(c.post(do, json=review)) == ok(c.post(do, json=review)) == dict(line_ids=ids)
    )
    history = ok(c.get(path + "/history", params=dict(scope="staff", limit=3)))
    assert history["total"] == 6 and all(
        i["action"] == "review" for i in history["items"]
    )
    approve = body(c, ids, "approve")
    approve["lines"][-1]["version"] = 1
    assert c.post(do, json=approve).status_code == 412
    assert all(detail(c, i)["state"] == "under_review" for i in ids)
    selected = body(c, ids[:2], "approve")
    ok(c.post(do, json=selected))
    data = ok(c.get(GROUP, params=dict(scope="staff", state="under_review")))
    assert data["items"][0]["states"] == dict(approved=2, under_review=1)
    assert (
        ok(c.get(GROUP, params=dict(scope="staff", state="under_review", q="PACK-2")))[
            "total"
        ]
        == 0
    )
    ok(c.post(do, json=body(c, ids[2:], "reject")))
    assert detail(c, ids[2])["state"] == "rejected"
    _set_aggregation_acl(units[1], role, set())
    assert c.post(do, json=selected).status_code == 404
    assert ok(c.get(GROUP, params=dict(scope="staff", q="PACK-2")))["total"] == 0
    assert ok(c.get(path, params=dict(scope="staff")))["total"] == 2


@pytest.mark.parametrize("specific", [False, True])
def test_group_referral(client, aggregation, specific):
    c = client
    units = items(c, aggregation)
    me, other, role, site = prepare(c, units)
    created = ok(submit(c, units, me))
    ids = created["line_ids"]
    path = GROUP + "/" + str(created["id"])
    ok(c.post(path + "/decisions", json=body(c, ids, "review")))
    data = body(
        c,
        ids,
        "refer",
        referred_to_id=other if specific else None,
        referral_site_id=site,
    )
    if not specific:
        data.pop("reason", None)
    route = dict(lines=data["lines"])
    people = ok(c.post(path + "/approvers", json=route))
    assert other in [r["id"] for r in people["items"]]
    ok(c.post(path + "/decisions", json=data))
    for i in ids:
        referral = detail(c, i)["referral"]
        assert [p["id"] for p in referral["people"]] == [other]
        assert referral["reason"] == data.get("reason")
    assert c.post(path + "/approvers", json=route).status_code == 412
    assert c.post(path + "/decisions", json=body(c, ids, "approve")).status_code == 403
    login(c, "second@test.invalid")
    ok(c.post(path + "/decisions", json=body(c, ids, "approve")))


def test_group_fulfilment(client, aggregation):
    c = client
    units = items(c, aggregation)
    ids, me, worker, role, site = ready(c, units)
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    do = path + "/handling"
    selected = body(c, ids, "pick")
    assert c.post(GROUP + "/999999/handling", json=selected).status_code == 404
    selection = dict(lines=selected["lines"])
    assert c.post(GROUP + "/999999/picklist", json=selection).status_code == 404
    assert {
        x["id"] for x in ok(c.post(path + "/picklist", json=selection))["items"]
    } == set(ids)
    ok(c.post(do, json=selected))
    assert c.post(path + "/picklist", json=selection).status_code == 412
    ok(c.post(do, json=body(c, ids, "dispatch")))
    page = ok(c.get(path, params=dict(scope="staff", limit=1)))
    assert not page["different_dispatches"] and page["items"][0]["dispatched_at"]
    assert c.get(path, params=dict(scope="mine")).status_code == 404
    ack = body(c, ids, "acknowledge")
    assert c.post(path + "/recipient", json=ack).status_code == 403
    login(c, "phase7@test.invalid")
    assert ok(c.post(path + "/recipient", json=ack)) == ok(
        c.post(path + "/recipient", json=ack)
    )
    assert all(
        detail(c, i)["handed_to_id"] == me and detail(c, i)["worker_id"] == worker
        for i in ids
    )
    ok(
        c.post(
            path + "/recipient",
            json=body(
                c,
                ids,
                "extend",
                deadline=(datetime.now(timezone.utc) + timedelta(days=12)).isoformat(),
            ),
        )
    )
    login(c, "second@test.invalid")
    ok(c.post(do, json=body(c, ids, "approve_extension")))
    login(c, "phase7@test.invalid")
    ok(c.post(path + "/recipient", json=body(c, ids, "return_transit")))
    inspect = path + "/return-items"
    incoming = dict(action="receive", lines=body(c, ids, "receive")["lines"])
    with db() as conn:
        conn.execute(
            "DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code='physical_requests.fulfil'",
            (site, role),
        )
    assert c.post(inspect, json=incoming).status_code == 404
    with db() as conn:
        conn.execute(
            "INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES (%s,%s,'physical_requests.fulfil')",
            (site, role),
        )
    login(c, "second@test.invalid")
    page = ok(c.get(path, params=dict(scope="staff", limit=1, review_offset=0)))
    assert [i["id"] for i in page["return_selection"]] == sorted(ids)
    assert ok(c.post(inspect, json=dict(incoming, q="PACK-2")))["total"] == 1
    assert c.post(inspect, json=dict(incoming, action="reshelve")).status_code == 409
    ok(
        c.post(
            do,
            json=body(c, ids[:1], "receive", condition="Good", staging_area=" Desk "),
        )
    )
    assert detail(c, ids[0])["taken_to"] == "Desk"
    assert detail(c, ids[1])["state"] == "return_in_transit"
    assert c.post(inspect, json=incoming).status_code == 412
    ok(c.post(do, json=body(c, ids[1:], "receive", condition="Good")))
    shelve = body(c, ids, "reshelve")
    preview = ok(c.post(inspect, json=dict(action="reshelve", lines=shelve["lines"])))
    assert preview["different_areas"] and preview["received_by"]
    assert sorted(i for g in preview["groups"] for i in g["ids"]) == sorted(ids)
    assert preview["total"] == 3
    assert c.post(do, json=shelve).status_code == 409
    for item in shelve["lines"]:
        item.update(space_id=detail(c, item["id"])["home_id"])
    ok(c.post(do, json=shelve))
    assert all(detail(c, i)["state"] == "reshelved" for i in ids)


def test_partial_receipt_and_home_verification(client, aggregation):
    from .test_physical_scanning import label

    c = client
    units = items(c, aggregation)
    ids, _, _, _, site = ready(c, units)
    group = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    do = group + "/handling"
    ok(c.post(do, json=body(c, ids, "dispatch")))
    key = str(uuid4())
    path = BASE + "/handling-scans/" + key
    lines = body(c, ids, "receive")["lines"]
    session = ok(c.put(path, json=dict(action="receive", lines=lines)))

    def scan(kind, item=None):
        return ok(
            c.post(
                path + "/input",
                json=dict(
                    event_id=str(uuid4()),
                    version=session["version"],
                    value=label(c, kind, item)["payload"],
                    observed_at=datetime.now(timezone.utc).isoformat(),
                ),
            )
        )

    assert (
        c.post(
            path + "/step", json=dict(action="finish", version=session["version"])
        ).status_code
        == 409
    )
    session = scan("aggregation", units[0])
    session = ok(
        c.post(path + "/step", json=dict(action="finish", version=session["version"]))
    )
    session = scan("worker")
    bad = body(c, ids, "receive", condition="Complete", scan_session_id=key)
    assert c.post(do, json=bad).status_code == 409
    received = body(
        c,
        ids[:1],
        "receive",
        condition="Complete",
        scan_session_id=key,
        staging_area="Desk 2",
    )
    assert ok(c.post(do, json=received)) == ok(c.post(do, json=received))
    assert detail(c, ids[1])["state"] == "in_transit"
    ok(c.post(do, json=body(c, ids[1:], "receive", condition="Good")))
    shelf = body(c, ids, "reshelve")
    preview = group + "/return-items"
    data = dict(action="reshelve", lines=shelf["lines"])
    first = ok(c.post(preview, json=data))
    assert first["group_total"] == 1
    node = f"/api/v1/physical-spaces/nodes/{site}"
    second = ok(
        c.post(
            node + "/children",
            headers={"If-Match": str(ok(c.get(node))["version"])},
            json=dict(
                code="SH2", name="Second shelf", storage_order=2, security_level_id=1
            ),
        )
    )["id"]
    unit = f"/api/v1/aggregations/{units[-1]}"
    ok(
        c.post(
            unit + "/location",
            headers={"If-Match": str(ok(c.get(unit))["version"])},
            json=dict(assigned_space_id=second, reason="Change the reserved home"),
        )
    )
    for row in shelf["lines"]:
        row.update(space_id=first["groups"][0]["space_id"])
    assert c.post(do, json=shelf).status_code == 409
    assert all(detail(c, i)["state"] == "received" for i in ids)
    fresh = body(c, ids, "reshelve")
    homes = ok(c.post(preview, json=dict(action="reshelve", lines=fresh["lines"])))
    assert homes["group_total"] == 2
    for row in fresh["lines"]:
        row["space_id"] = next(
            g["space_id"] for g in homes["groups"] if row["id"] in g["ids"]
        )
    ok(c.post(do, json=fresh))
    assert ok(c.get(unit))["current_space_id"] == second


def test_extension_pages_check_the_complete_selection(client, aggregation):
    c = client
    units = items(c, aggregation)
    now = datetime.now(timezone.utc)
    ids, _, _, role, _ = ready(c, units, deadline=now + timedelta(days=6))
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    url = path + "/extension-items"
    ok(c.post(path + "/handling", json=body(c, ids, "dispatch")))
    lines = body(c, ids, "extend", deadline=(now + timedelta(days=9)).isoformat())
    assert c.post(url, json=dict(lines=lines["lines"])).status_code == 409
    ok(c.post(path + "/handling", json=lines))
    selected = body(c, ids, "approve_extension")["lines"]
    assert c.post(url, json=dict(lines=lines["lines"])).status_code == 412
    assert (
        c.post(GROUP + "/999999/extension-items", json=dict(lines=selected)).status_code
        == 404
    )
    assert c.post(url, json=dict(lines=selected * 2)).status_code == 422
    summary = ok(c.post(url, json=dict(lines=selected)))
    assert not summary["items"] and summary["group_total"] == 2
    assert [g["n"] for g in summary["groups"]] == [2, 1]

    def read(**values):
        return c.post(url, json=dict(lines=selected, offset=0, **values))

    match = ok(read(due_at=summary["groups"][1]["due_at"]))
    assert match["total"] == 1 and match["items"][0]["id"] == ids[2]
    assert match["groups"] == summary["groups"]
    assert ok(read(q="%"))["total"] == 0
    assert ok(read(q="pack-2"))["items"][0]["id"] == ids[1]
    assert [
        r["id"] for r in ok(read(q="purchase", sort="title", descending=True))["items"]
    ] == ids[:0:-1]
    # A filter cannot hide a revoked item from the access check.
    _set_aggregation_acl(units[2], role, set())
    for action in ("approve_extension", "reject_extension", "recall"):
        assert read(action=action, q="PACK-2").status_code == 404
    assert ok(c.post(url, json=dict(lines=selected[:2], offset=0)))["total"] == 2


def test_return_request_and_extension_rejection(client, aggregation):
    c = client
    now = datetime.now(timezone.utc)
    ids, recipient, worker, _, _ = ready(
        c, items(c, aggregation), deadline=now + timedelta(days=6)
    )
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    do = path + "/handling"
    url = path + "/extension-items"
    later = (now + timedelta(days=9)).isoformat()

    def check_database_denial(key):
        with (
            pytest.raises(CheckViolation, match="Invalid loan transition"),
            db() as conn,
        ):
            conn.execute(
                """SELECT set_config('app.user_id',%s,true),
                set_config('app.physical_request_action','recall',true)""",
                (str(worker),),
            )
            conn.execute(
                """SELECT guard_physical_loan_change(l, jsonb_populate_record(l,
                jsonb_build_object('action','recall','version',l.version+1,'recalled_at',clock_timestamp())))
                FROM physical_request_lines l WHERE l.id=%s""",
                (key,),
            )

    def preview(action, keys=ids):
        lines = body(c, keys, action)["lines"]
        return c.post(url, json=dict(action=action, lines=lines, offset=0))

    ok(c.post(do, json=body(c, ids, "dispatch")))
    check_database_denial(ids[0])
    assert preview("recall").status_code == 409
    assert (
        c.post(BASE + "/handling", json=body(c, ids[:1], "recall")).status_code == 409
    )
    ok(c.post(do, json=body(c, ids, "handover", recipient_id=recipient)))
    accept_delivery(c, *ids)
    initial = [detail(c, i) for i in ids]
    assert preview("reject_extension").status_code == 409
    ok(c.post(do, json=body(c, ids, "extend", deadline=later)))
    check_database_denial(ids[0])
    assert preview("recall").status_code == 409
    assert c.post(do, json=body(c, ids, "recall")).status_code == 409
    assert c.post(do, json=body(c, ids, "extend", deadline=later)).status_code == 409
    summary = ok(preview("reject_extension"))
    assert [g["n"] for g in summary["groups"]] == [2, 1]
    decline = body(c, ids, "reject_extension")
    assert c.post(do, json=dict(decline, reason=None)).status_code == 422
    assert c.post(do, json=dict(decline, reason=" ")).status_code == 422
    ok(c.post(do, json=decline))
    assert (
        c.post(
            url, json=dict(action="reject_extension", lines=decline["lines"])
        ).status_code
        == 412
    )
    summary = ok(preview("recall"))
    assert [g["n"] for g in summary["groups"]] == [2, 1]
    assert all(g["requested_extension"] is None for g in summary["groups"])
    recall = body(c, ids[:2], "recall")
    assert c.post(do, json=dict(recall, reason=None)).status_code == 422
    assert ok(c.post(do, json=recall)) == ok(c.post(do, json=recall))
    check_database_denial(ids[0])
    assert preview("recall").status_code == 409
    assert c.post(do, json=body(c, ids[:2], "recall")).status_code == 409
    assert (
        c.post(do, json=body(c, ids[:2], "extend", deadline=later)).status_code == 409
    )
    for before in initial:
        row = detail(c, before["id"])
        assert row["state"] == "on_loan" and not row["requested_extension"]
        assert (
            row["due_at"] == before["due_at"]
            and row["custodian"] == before["custodian"]
        )
        assert bool(row["recalled_at"]) == (row["id"] in ids[:2])
    login(c, "phase7@test.invalid")
    ok(c.post(path + "/recipient", json=body(c, ids, "return_transit")))
    login(c, "second@test.invalid")
    check_database_denial(ids[2])
    assert preview("recall", ids[2:]).status_code == 409
    assert c.post(do, json=body(c, ids[2:], "recall")).status_code == 409
    ok(c.post(do, json=body(c, ids, "receive", condition="Good")))


def test_mixed_loan_selection_rolls_back(client, aggregation):
    c = client
    ids, recipient, _, role, site = ready(c, items(c, aggregation))
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    do = path + "/handling"
    ok(c.post(do, json=body(c, ids, "dispatch")))
    ok(c.post(do, json=body(c, ids[:2], "handover", recipient_id=recipient)))
    accept_delivery(c, *ids[:2])
    assert c.post(do, json=body(c, ids, "recall")).status_code == 409
    assert not detail(c, ids[0])["recalled_at"]
    for i, key in enumerate(ids[:2]):
        deadline = (datetime.now(timezone.utc) + timedelta(days=10 + i)).isoformat()
        ok(c.post(do, json=body(c, [key], "extend", deadline=deadline)))
    reject = body(c, ids[:2], "reject_extension")
    assert (
        c.post(
            path + "/extension-items",
            json=dict(action="reject_extension", lines=reject["lines"]),
        ).status_code
        == 409
    )
    assert c.post(do, json=reject).status_code == 409
    assert all(detail(c, k)["requested_extension"] for k in ids[:2])
    ok(c.post(do, json=body(c, ids[2:], "handover", recipient_id=recipient)))
    accept_delivery(c, *ids[2:])
    decisions = [body(c, ids[:1], "reject_extension"), body(c, ids[2:], "recall")]
    with db() as conn:
        conn.execute(
            """DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s
            AND permission_code='physical_requests.manage'""",
            (site, role),
        )
    for decision in decisions:
        page = dict(action=decision["action"], lines=decision["lines"])
        assert c.post(path + "/extension-items", json=page).status_code == 404
        assert c.post(do, json=decision).status_code == 403


def test_review_snapshot_and_atomic_decision(client, aggregation):
    c = client
    units = items(c, aggregation)
    me, other, role, site = prepare(c, units)
    request = ok(submit(c, units, me))
    ids = request["line_ids"]
    path = f'{GROUP}/{request["id"]}'
    params = dict(scope="staff", limit=1, review_offset=0)
    first = ok(c.get(path, params=params))
    assert first["review_count"] == 3 and first["states"] == ["submitted"]
    assert [r["id"] for r in first["review_selection"]] == ids
    assert all("title" not in r for r in first["review_selection"])
    more = ok(c.get(path, params=dict(params, offset=1, review_offset=2)))
    assert more["revision"] == first["revision"] and more["items"][0]["id"] == ids[1]
    assert [r["id"] for r in more["review_selection"]] == ids[2:]
    assert not ok(c.get(path, params=dict(params, scope="mine")))["review_selection"]
    assert not ok(c.get(path, params=dict(scope="staff", limit=1)))["review_selection"]
    ref = body(c, ids, "refer", begin_review=True, referral_site_id=site)
    dest = ok(c.post(path + "/approvers", json=dict(lines=ref["lines"])))
    assert other in [r["id"] for r in dest["items"]]
    do = path + "/decisions"
    assert c.post(do, json=dict(ref, reason=" ")).status_code == 422
    assert c.post(do, json=dict(ref, action="queue")).status_code == 422
    assert c.post(do, json=dict(ref, action="cancel")).status_code == 409
    assert (
        c.post(do, json=body(c, ids, "approve", begin_review=True)).status_code == 403
    )
    login(c, "second@test.invalid")
    assert (
        c.post(
            do,
            json=body(
                c,
                ids,
                "approve",
                begin_review=True,
                approved_deadline=first["items"][0]["ends_at"],
            ),
        ).status_code
        == 422
    )
    login(c, "phase7@test.invalid")
    assert ok(c.get(path + "/history"))["total"] == 3
    assert ok(c.get(path, params=params))["revision"] == first["revision"]
    ok(c.post(do, json=body(c, ids[:1], "review")))
    assert c.post(do, json=ref).status_code == 412
    ref = body(c, ids[:2], "refer", begin_review=True, referral_site_id=site)
    assert (
        ok(c.post(do, json=ref)) == ok(c.post(do, json=ref)) == dict(line_ids=ids[:2])
    )
    assert [detail(c, i)["state"] for i in ids] == ["awaiting_approval"] * 2 + [
        "submitted"
    ]
    assert ok(c.get(path + "/history"))["total"] == 7
    assert ok(c.get(path, params=params))["review_count"] == 1
    denied = body(c, ids[2:], "reject", begin_review=True)
    login(c, "second@test.invalid")
    _set_aggregation_acl(units[-1], role, set())
    filtered = ok(c.get(path, params=params))
    assert filtered["total"] == 2 and not filtered["review_selection"]
    assert c.post(do, json=denied).status_code == 404
    assert (
        c.post(path + "/approvers", json=dict(lines=denied["lines"])).status_code == 404
    )


@pytest.mark.parametrize("action", ["approve", "reject", "propose"])
def test_start_and_decide_only_the_selected_items(client, aggregation, action):
    c = client
    units = items(c, aggregation)
    me, _, _, _ = prepare(c, units)
    created = ok(submit(c, units, me))
    ids = created["line_ids"]
    login(c, "second@test.invalid")
    path = f'{GROUP}/{created["id"]}'
    payload = body(c, ids[1:], action, begin_review=True)
    if action == "propose":
        row = detail(c, ids[1])
        payload["window"] = {
            k: (datetime.fromisoformat(row[k]) + timedelta(days=1)).isoformat()
            for k in ("starts_at", "ends_at", "return_at")
        }
    ok(c.post(path + "/decisions", json=payload))
    assert detail(c, ids[0])["state"] == "submitted"
    for item in ids[1:]:
        row = detail(c, item)
        assert (
            row["state"]
            == {"approve": "approved", "reject": "rejected", "propose": "under_review"}[
                action
            ]
        )
        assert row["reason"] == payload.get("reason")
    assert ok(c.get(path + "/history", params={"scope": "staff"}))["total"] == 7
    with db() as conn:
        prepare_notices(conn)
        assert conn.execute(
            """SELECT count(*) AS n FROM physical_request_notices
               WHERE line_id=ANY(%s) AND version=2 AND kind='changed'""", (ids[1:],)
        ).fetchone()["n"] == 0


def test_known_schedule_causes_and_mixed_selection(client, aggregation, monkeypatch):
    from .. import physical_loans

    deadline = datetime.now(timezone.utc) + timedelta(days=2)
    ids, *_ = ready(client, items(client, aggregation), deadline=deadline)
    request_id = detail(client, ids[0])["request_id"]
    url = f"{GROUP}/{request_id}/decisions"
    monkeypatch.setattr(physical_loans, "handling_time", lambda _: deadline)
    proposal = dict(starts_at=(deadline + timedelta(days=1)).isoformat(),
                    ends_at=(deadline + timedelta(days=2)).isoformat(),
                    return_at=(deadline + timedelta(days=4)).isoformat())

    def command(selection):
        data = body(client, selection, "request_dates", window=proposal)
        data.pop("reason")
        return data

    assert client.post(url, json=command(ids)).status_code == 422
    assert all(detail(client, i)["state"] == "approved" for i in ids)
    for selection, cause in (
        (ids[:2], "The delivery window ended before dispatch."),
        (ids[2:], "The return deadline passed before dispatch."),
    ):
        payload = command(selection)
        assert ok(client.post(url, json=payload)) == ok(client.post(url, json=payload))
        for i in selection:
            row = detail(client, i)
            assert row["state"] == "under_review" and row["action"] == "propose"
            with db() as conn:
                history = conn.execute("""
                    SELECT after_state->>'request_reason' AS reason FROM event_history
                    WHERE after_state->>'physical_request_line_id'=%s AND operation='PHYSICAL_REQUEST_REQUEST_DATES'
                """, (str(i),)).fetchall()
                assert history == [{"reason": cause}]


def test_worker_dates_require_review_agreement_and_reapproval(client, aggregation):
    from .test_physical_requests import act, db

    c = client
    ids, me, worker, role, site = ready(c, items(c, aggregation))
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    ok(c.post(path + "/handling", json=body(c, ids[:1], "pick")))
    now = datetime.now(timezone.utc)
    proposal = dict(
        starts_at=(now + timedelta(days=2)).isoformat(),
        ends_at=(now + timedelta(days=3)).isoformat(),
        return_at=(now + timedelta(days=6)).isoformat(),
    )
    before = detail(c, ids[0])
    command = body(c, ids[:2], "request_dates", window=proposal)
    endpoint = path + "/decisions"
    bad = {
        **command,
        "command_id": str(uuid4()),
        "lines": [dict(command["lines"][0]), dict(command["lines"][1], version=99)],
    }
    assert c.post(endpoint, json=bad).status_code == 412
    assert (
        act(
            c, ids[0], "request_dates", window=dict(proposal, starts_at=now.isoformat())
        ).status_code
        == 422
    )
    assert detail(c, ids[0])["state"] == "preparing"
    assert c.post(endpoint, json=dict(command, reason=None)).status_code == 422
    assert ok(c.post(endpoint, json=command)) == ok(c.post(endpoint, json=command))
    row = detail(c, ids[0])
    assert row["starts_at"] == before["starts_at"] and row["state"] == "under_review"
    assert row["allocation_end"] is row["approved_days"] is row["approver_id"] is None
    assert row["worker_id"] == worker and row["manager_id"] == before["manager_id"]
    assert detail(c, ids[2])["state"] == "approved"
    assert (
        c.post(path + "/handling", json=body(c, ids[:1], "dispatch")).status_code == 409
    )
    assert act(c, ids[0], "approve").status_code == 409
    assert row["action"] == "propose" and row["manager_id"] == worker
    assert row["version"] == before["version"] + 2
    with db() as conn:
        prepare_notices(conn)
        notices = conn.execute(
            """SELECT version FROM physical_request_notices
               WHERE line_id=%s AND version>%s AND user_id=%s AND kind='changed'""",
            (ids[0], before["version"], me),
        ).fetchall()
        assert notices == [{"version": row["version"]}]
    login(c, "phase7@test.invalid")
    ok(c.post(endpoint, json=body(c, ids[:2], "accept")))
    assert detail(c, ids[0])["state"] == "under_review"
    login(c, "second@test.invalid")
    ok(
        c.post(
            endpoint,
            json=body(c, ids[:2], "approve", approved_deadline=proposal["return_at"]),
        )
    )
    for key in ids[:2]:
        row = detail(c, key)
        assert row["state"] == "approved" and row["approved_deadline"]
        assert datetime.fromisoformat(row["starts_at"]) == datetime.fromisoformat(
            proposal["starts_at"]
        )
    too_early = c.post(path + "/handling", json=body(c, ids[:2], "dispatch"))
    assert (
        too_early.status_code == 409
        and too_early.json()["detail"]["code"] == "req_pick_early"
    )
    with db() as conn:
        assert (
            conn.execute(
                """SELECT count(*) n FROM event_history
            WHERE after_state->>'action'='request_dates' AND
            (after_state->>'physical_request_line_id')::bigint=ANY(%s)""",
                (ids,),
            ).fetchone()["n"]
            == 2
        )


@pytest.fixture
def picklist_pool(monkeypatch):
    from .. import office_pool, picklist_pool as processing
    from ..disposition import template_engine as engine
    from ..document_conversion import _libreoffice_binary

    def no_fallback(*args):
        pytest.fail("A pooled preview started a separate converter")

    monkeypatch.setattr(engine, "_standalone_export", no_fallback)
    with office_pool.launcher_pool(1, _libreoffice_binary()), processing.launcher_pool(2):
        yield


def test_picklist_document_scan_and_scope(client, aggregation, tmp_path, monkeypatch, picklist_pool):
    from io import BytesIO
    from pypdf import PdfReader
    from .test_physical_requests import ACL, act

    c = client
    units = items(c, aggregation)
    ids, me, worker, role, site = ready(c, units)
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"]) + "/picklist"
    pick = dict(lines=body(c, ids, "pick")["lines"])
    doc = dict(**pick, zone="Asia/Dubai")
    assert ok(c.post(path, json=dict(**pick, code="pack-2")))["matched"] == ids[1]
    assert c.post(path, json=dict(**pick, code="no-match")).status_code == 422
    printed = c.post(path + "/print", json=doc)
    assert printed.status_code == 200, printed.text[:260]
    assert "no-store" in printed.headers["cache-control"]
    pdf = PdfReader(BytesIO(printed.content))
    assert len(pdf.pages) == 1 and 594 < float(pdf.pages[0].mediabox.width) < 596
    assert "PACK-2" in pdf.pages[0].extract_text()
    # Keep all 160 pixel rows of each barcode in the A4 export.
    barcodes = [
        obj.get_object() for obj in pdf.pages[0]["/Resources"]["/XObject"].values()
        if obj.get_object().get("/Height") == 160
    ]
    assert len(barcodes) == len(pick["lines"])
    assert detail(c, ids[1])["version"] == pick["lines"][1]["version"]
    assert (
        c.post(path + "/print", json=dict(doc, lines=pick["lines"][:1] * 2)).status_code
        == 422
    )
    from .. import physical_picklist as template
    from .. import office_pool
    from docx import Document

    jobs = []

    def unavailable(address, source, output, timeout, *, writer_pdf):
        assert address == office_pool.endpoint() and writer_pdf and timeout > 0
        jobs.append(source)
        raise TimeoutError

    with monkeypatch.context() as patch:
        patch.setattr(office_pool, "request_export", unavailable)
        failed = c.post(path + "/print", json=doc)
        assert failed.status_code == 503 and failed.json()["detail"]["code"] == "req_pick_convert"
        assert len(jobs) == 1 and not jobs[0].parent.exists()

    default = template.DIRECTORY / "picklist.default.docx"
    layout = Document(default)
    assert "وثق" in [
        p.text for cell in layout.tables[0].rows[0].cells for p in cell.paragraphs
    ]
    layout.add_paragraph("Local edition")
    override = tmp_path / "picklist.custom.docx"
    layout.save(override)
    with monkeypatch.context() as patch:
        patch.setattr(template, "DIRECTORY", tmp_path)
        local = c.post(path + "/print", json=doc)
        assert local.status_code == 200
        assert (
            "Local edition" in PdfReader(BytesIO(local.content)).pages[0].extract_text()
        )
        layout.add_paragraph("{{unknown}}")
        layout.save(override)
        invalid = c.post(path + "/print", json=doc)
        assert (
            invalid.status_code == 422
            and invalid.json()["detail"]["code"] == "req_pick_template"
        )
    export = office_pool.request_export

    def revoke_during_export(*args, **kwargs):
        export(*args, **kwargs)
        _set_aggregation_acl(units[1], role, ACL)

    with monkeypatch.context() as patch:
        patch.setattr(office_pool, "request_export", revoke_during_export)
        assert c.post(path + "/print", json=doc).status_code == 403
    assert c.post(path + "/print", json=doc).status_code == 403
    assert c.post(path, json=pick).status_code == 403
    assert act(c, ids[1], "request_dates").status_code == 403
    assert (
        c.post(
            path.removesuffix("picklist") + "decisions",
            json=body(c, ids[1:2], "request_dates"),
        ).status_code
        == 403
    )
    _set_aggregation_acl(units[1], role, ACL | {"aggregation.physical_request.fulfil"})
    ok(
        c.post(
            path.removesuffix("picklist") + "handling", json=body(c, ids[:1], "pick")
        )
    )
    assert c.post(path + "/print", json=doc).status_code == 412


def test_dispatch_summary_uses_all_visible_pages(client, aggregation):
    c = client
    units = items(c, aggregation)
    ids, _, _, role, _ = ready(c, units)
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    for batch in (ids[:2], ids[2:]):
        ok(c.post(path + "/handling", json=body(c, batch, "dispatch")))
    params = dict(scope="staff", limit=1)
    first = ok(c.get(path, params=params))
    assert first["different_dispatches"] and len(first["items"]) == 1
    _set_aggregation_acl(units[2], role, set())
    visible = ok(c.get(path, params=params))
    assert visible["total"] == 2 and not visible["different_dispatches"]
    for item in units[:2]:
        _set_aggregation_acl(item, role, set())
    assert c.get(path, params=params).status_code == 404


def check_self_approval_history(keys, actor, action):
    with db() as conn:
        events = conn.execute(
            """SELECT actor_user_id, after_state AS item FROM event_history
            WHERE entity_type='aggregation' AND operation=%s
            AND (after_state->>'physical_request_line_id')::bigint=ANY(%s)
            ORDER BY id""",
            ("PHYSICAL_REQUEST_" + action.upper(), keys),
        ).fetchall()
    assert sorted(e["item"]["physical_request_line_id"] for e in events) == sorted(keys)
    for event in events:
        item = event["item"]
        assert event["actor_user_id"] == item["requester_id"] == actor
        assert item["self_approval"] is True and item["request_reason"] is None


def test_explanations_follow_the_actor_and_the_approval(client, aggregation):
    from .test_physical_requests import act

    c = client
    units = items(c, aggregation)
    me, other, role, _ = prepare(c, units)
    created = ok(submit(c, units, me))
    a, b, d = created["line_ids"]
    url = f'{GROUP}/{created["id"]}/decisions'
    payload = body(c, [a, b], "approve", begin_review=True)
    assert c.post(url, json=payload).status_code == 403
    assert detail(c, a)["state"] == "submitted"
    with db() as conn:
        conn.execute(
            "UPDATE roles SET is_information_governance=true WHERE id=%s", (role,)
        )
    result = ok(c.post(url, json=payload))
    assert ok(c.post(url, json=payload)) == result
    check_self_approval_history([a, b], me, "approve")
    assert all(detail(c, i)["self_approval"] for i in (a, b))
    assert act(c, a, "amend", aggregation_id=units[2], reason=None).status_code == 422
    ok(act(c, b, "cancel", reason=None))
    login(c, "second@test.invalid")
    p = dict(body(c, [d], "reject", begin_review=True), reason=None)
    assert c.post(url, json=p).status_code == 422
    assert detail(c, d)["state"] == "submitted"
    assert act(c, d, "cancel", reason=None).status_code == 422
    with (
        pytest.raises(CheckViolation, match="An explanation is required"),
        db() as conn,
    ):
        conn.execute(
            "SELECT set_config('app.user_id',%s,true),set_config('app.physical_request_action','cancel',true)",
            (str(other),),
        )
        conn.execute(
            "UPDATE physical_request_lines SET action='cancel',state='cancelled',reason=NULL,version=version+1 WHERE id=%s",
            (d,),
        )
    ok(act(c, d, "cancel", reason="Original unavailable"))


def test_extension_and_return_explanations(client, aggregation, monkeypatch):
    from .. import physical_loans
    from .test_physical_loans import send

    c = client
    (a, b, d), me, _, role, _ = ready(c, items(c, aggregation), days_before=7)
    now = datetime.now(timezone.utc)
    with monkeypatch.context() as clock:
        clock.setattr(
            physical_loans, "handling_time", lambda _: now - timedelta(days=6)
        )
        ok(send(c, a, "dispatch"))
    for key in (b, d):
        ok(send(c, key, "dispatch"))
    for key in (a, b, d):
        ok(send(c, key, "handover", recipient_id=me))
        accept_delivery(c, key)
    path = GROUP + "/" + str(detail(c, a)["request_id"])
    mixed = body(c, [a, b], "recall")
    mixed.pop("reason")
    assert c.post(path + "/handling", json=mixed).status_code == 422
    assert detail(c, a)["recalled_at"] is None
    ok(c.post(path + "/handling", json=dict(mixed, lines=mixed["lines"][:1])))
    assert detail(c, a)["reason"] is None
    login(c, "phase7@test.invalid")
    extension = body(
        c, [b, d], "extend", deadline=(now + timedelta(days=9)).isoformat()
    )
    extension.pop("reason", None)
    ok(c.post(path + "/recipient", json=extension))
    assert all(detail(c, i)["reason"] is None for i in (b, d))
    approval = body(c, [b, d], "approve_extension")
    assert c.post(path + "/handling", json=approval).status_code == 403
    assert detail(c, b)["requested_extension"]
    with db() as conn:
        conn.execute(
            "UPDATE roles SET is_information_governance=true WHERE id=%s", (role,)
        )
    result = ok(c.post(path + "/handling", json=approval))
    assert ok(c.post(path + "/handling", json=approval)) == result
    check_self_approval_history([b, d], me, "approve_extension")
    for key in (b, d):
        saved = detail(c, key)
        assert saved["self_approval"] and saved["reason"] is None
        assert saved["requested_extension"] is None
        assert datetime.fromisoformat(saved["due_at"]) == now + timedelta(days=9)


def test_upgrade_keeps_explanations_and_installs_action_check(client, aggregation):
    from pathlib import Path
    from tools.initialize_database import transaction_body

    units = items(client, aggregation)
    me, *_ = prepare(client, units)
    ok(submit(client, units, me))
    migration = (
        Path(__file__).resolve().parents[4]
        / "database/migrations/161_physical_request_explanations.sql"
    )
    with db() as conn, conn.transaction(force_rollback=True):

        def explanation_check():
            return conn.execute(
                "SELECT prosrc FROM pg_proc WHERE oid='public.require_physical_request_explanation()'::regprocedure"
            ).fetchone()["prosrc"]

        canonical = explanation_check()

        def snapshot():
            return conn.execute(
                "SELECT * FROM physical_request_lines ORDER BY id"
            ).fetchall()

        before = snapshot()
        assert len(before) == 3 and all(
            row["reason"] == row["purpose"] for row in before
        )
        conn.execute(
            "DROP TRIGGER require_physical_request_explanation ON physical_request_lines"
        )
        conn.execute("DROP FUNCTION require_physical_request_explanation()")
        conn.execute(
            "ALTER TABLE physical_request_lines ALTER COLUMN reason SET NOT NULL"
        )
        conn.execute(
            "DELETE FROM schema_migrations WHERE version=%s", (migration.stem,)
        )
        conn.execute(transaction_body(migration), prepare=False)
        assert snapshot() == before
        assert conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version=%s", (migration.stem,)
        ).fetchone()
        assert conn.execute(
            "SELECT NOT attnotnull AS optional FROM pg_attribute WHERE attrelid='physical_request_lines'::regclass AND attname='reason'"
        ).fetchone()["optional"]
        assert conn.execute(
            "SELECT 1 FROM pg_trigger WHERE tgrelid='physical_request_lines'::regclass AND tgname='require_physical_request_explanation' AND tgenabled='O'"
        ).fetchone()
        assert explanation_check() != canonical
        upgrade = migration.with_name("163_physical_self_approval.sql")
        conn.execute("DELETE FROM schema_migrations WHERE version=%s", (upgrade.stem,))
        conn.execute(transaction_body(upgrade), prepare=False)
        assert snapshot() == before and explanation_check() != canonical
        upgrade = migration.with_name("164_physical_movement_reasons.sql")
        conn.execute("DELETE FROM schema_migrations WHERE version=%s", (upgrade.stem,))
        conn.execute(transaction_body(upgrade), prepare=False)
        assert snapshot() == before and explanation_check() != canonical
        assert conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version=%s", (upgrade.stem,)
        ).fetchone()
        # The release test runs the full upgrade. Restore only this function here.
        delivery = migration.with_name("166_physical_delivery_acknowledgement.sql").read_text()
        start = delivery.index("CREATE OR REPLACE FUNCTION public.require_physical_request_explanation()")
        conn.execute(delivery[start:delivery.index("$$;", start) + 3], prepare=False)
        assert snapshot() == before and explanation_check() == canonical


def test_worker_without_site_review_cannot_send_proposal(client, aggregation):
    from .test_physical_requests import act

    c = client
    (key,), _, _, role, site = ready(c, [aggregation["id"]])
    with db() as conn:
        conn.execute(
            """DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s
               AND permission_code='physical_requests.manage'""",
            (site, role),
        )
    now = datetime.now(timezone.utc)
    window = dict(
        starts_at=(now + timedelta(days=1)).isoformat(),
        ends_at=(now + timedelta(days=2)).isoformat(),
        return_at=(now + timedelta(days=3)).isoformat(),
    )
    ok(act(c, key, "request_dates", window=window))
    row = detail(c, key)
    assert not row["manage"] and row["action"] == "request_dates"
    assert act(c, key, "propose", window=window).status_code == 403
    login(c, "phase7@test.invalid")
    assert act(c, key, "accept").status_code == 409
    with db() as conn:
        conn.execute(
            """INSERT INTO space_site_grants(site_id,role_id,permission_code)
               VALUES (%s,%s,'physical_requests.manage')""",
            (site, role),
        )
    login(c, "second@test.invalid")
    ok(act(c, key, "propose", window=window))
    assert act(c, key, "approve").status_code == 409
    login(c, "phase7@test.invalid")
    ok(act(c, key, "accept"))
    assert detail(c, key)["state"] == "under_review"


def test_submission_requires_positive_unexpired_window(client, aggregation):
    unit = aggregation["id"]
    me, *_ = prepare(client, [unit])
    payload = dict(
        command_id=str(uuid4()), aggregation_ids=[unit], recipient_id=me,
        purpose="Review", return_at="2030-06-12T10:00:00+04:00",
        starts_at="2030-06-10T00:05:01.123456+04:00",
        ends_at="2030-06-09T20:05:01.123456Z",
    )
    for data in (
        payload,
        dict(payload, starts_at="2020-06-10T09:00:00Z", ends_at="2020-06-10T10:00:00Z"),
    ):
        response = client.post(BASE, json=data)
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "req_submission_window"
    payload["ends_at"] = "2030-06-09T20:06:01.123456Z"
    result = ok(client.post(BASE, json=payload))
    assert ok(client.post(BASE, json=payload)) == result
    row = detail(client, result["line_ids"][0])
    assert row["starts_at"] == "2030-06-09T20:05:01.123456Z"
    for path in (BASE, GROUP, f"{GROUP}/{result['id']}"):
        item = ok(client.get(path, params={"scope": "mine"}))["items"][0]
        assert all(item[field] == row[field] for field in ("starts_at", "ends_at", "return_at"))
    with db() as conn:
        stored = conn.execute(
            "SELECT starts_at,ends_at FROM physical_request_lines WHERE id=%s",
            (row["id"],),
        ).fetchone()
    for field, value in stored.items():
        assert datetime.fromisoformat(row[field]) == value == datetime.fromisoformat(payload[field])


def test_handover_inspection_and_dispatch_boundaries(client, aggregation):
    c = client
    units = items(c, aggregation)
    ids, recipient, worker, role, _ = ready(c, units)
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"])
    url = path + "/handover-items"
    do = path + "/handling"
    before = body(c, ids, "dispatch")
    assert c.post(url, json=dict(lines=before["lines"])).status_code == 409
    for batch in (ids[:2], ids[2:]):
        ok(c.post(do, json=body(c, batch, "dispatch")))
    all_items = body(c, ids, "handover", recipient_id=recipient)
    assert c.post(url, json=dict(lines=before["lines"])).status_code == 412
    assert (
        c.post(url, json=dict(lines=all_items["lines"], q="PACK-2")).status_code == 409
    )
    assert c.post(do, json=all_items).status_code == 409
    assert c.post(BASE + "/handling", json=all_items).status_code == 409
    session = BASE + "/handling-scans/" + str(uuid4())
    assert (
        c.put(
            session, json=dict(action="handover", lines=all_items["lines"])
        ).status_code
        == 409
    )
    assert all(detail(c, i)["state"] == "in_transit" for i in ids)

    selected = dict(all_items, lines=all_items["lines"][:2])
    lines = selected["lines"]
    assert c.post(do, json=dict(selected, recipient_id=worker)).status_code == 409
    assert c.post(url, json=dict(lines=lines * 2)).status_code == 422
    assert (
        c.post(GROUP + "/999999/handover-items", json=dict(lines=lines)).status_code
        == 404
    )
    assert ok(c.post(url, json=dict(lines=lines)))["items"] == []
    assert ok(c.post(url, json=dict(lines=lines, offset=0, q="%")))["total"] == 0
    page = ok(c.post(url, json=dict(lines=lines, offset=0, q="pack-2")))
    assert [r["id"] for r in page["items"]] == ids[1:2]
    # The filter must not hide a loss of access to another selected item.
    _set_aggregation_acl(units[0], role, set())
    assert c.post(url, json=dict(lines=lines, offset=0, q="PACK-2")).status_code == 404
    assert c.post(do, json=selected).status_code in (403, 404)
    assert c.put(session, json=dict(action="handover", lines=lines)).status_code in (
        403,
        404,
    )
    ok(c.post(do, json=dict(selected, lines=lines[1:])))
    assert detail(c, ids[2])["state"] == "in_transit"


def test_one_recipient_badge_for_two_items(client, aggregation):
    from .test_physical_scanning import label

    c = client
    units = items(c, aggregation)[:2]
    ids, recipient, worker, _, _ = ready(c, units)
    path = GROUP + "/" + str(detail(c, ids[0])["request_id"]) + "/handling"
    ok(c.post(path, json=body(c, ids, "dispatch", taken_to="Office 1")))
    worker_badge = label(c, "worker")["payload"]
    login(c, "phase7@test.invalid")
    badge = label(c, "worker")["payload"]
    login(c, "second@test.invalid")
    key = str(uuid4())
    session = BASE + "/handling-scans/" + key
    delivery = body(
        c,
        ids,
        "handover",
        recipient_id=recipient,
        scan_session_id=key,
        taken_to="مكتب الاستقبال",
    )
    scope = dict(action="handover", lines=delivery["lines"])
    state = ok(c.put(session, json=scope))

    def scan(code):
        return c.post(
            session + "/input",
            json=dict(
                event_id=str(uuid4()),
                version=state["version"],
                value=code,
                observed_at=datetime.now(timezone.utc).isoformat(),
            ),
        )

    def finish():
        return c.post(
            session + "/step", json=dict(version=state["version"], action="finish")
        )

    assert not state["recipient_verified"]
    assert scan(worker_badge).status_code == 409
    state = ok(scan(badge))
    assert state["recipient_verified"]
    assert ok(c.put(BASE + "/handling-scans/" + str(uuid4()), json=scope))[
        "recipient_verified"
    ]
    first_label = label(c, "aggregation", units[0])["payload"]
    state = ok(scan(first_label))
    assert finish().status_code == 409
    assert scan(first_label).status_code == 409
    state = ok(scan(label(c, "aggregation", units[1])["payload"]))
    state = ok(finish())
    assert state["step"] == "badge" and state["recipient_verified"]
    assert scan(badge).status_code == 409
    state = ok(scan(worker_badge))
    assert state["step"] == "review"
    for i in ids:
        line = detail(c, i)
        assert line["state"] == "in_transit" and line["taken_to"] == "Office 1"
    assert ok(c.post(path, json=delivery))["line_ids"] == sorted(ids)
    assert ok(c.post(path, json=delivery))["line_ids"] == sorted(ids)
    accept_delivery(c, *ids)
    with db() as conn:
        rows = conn.execute(
            """SELECT l.id,l.state,l.worker_id,l.handed_to_id,c.custodian_id,c.taken_to
               FROM physical_request_lines l JOIN physical_custody c ON c.line_id=l.id
               WHERE l.id=ANY(%s) ORDER BY l.id""",
            (ids,),
        ).fetchall()
    assert rows == [
        dict(
            id=i,
            state="on_loan",
            worker_id=worker,
            handed_to_id=recipient,
            custodian_id=recipient,
            taken_to="مكتب الاستقبال",
        )
        for i in sorted(ids)
    ]


def test_page_permissions_match_individual_decisions(client, aggregation):
    from .test_physical_requests import ACL

    units = items(client, aggregation)
    requester, recipient, role, _ = prepare(client, units)
    request = ok(submit(client, units, recipient))
    path = f"{GROUP}/{request['id']}"
    _set_aggregation_acl(units[1], role, {"aggregation.view"})
    _set_aggregation_acl(units[2], role, ACL | {"aggregation.physical_request.fulfil"})
    for actor, email in ((requester, "phase7@test.invalid"), (recipient, "second@test.invalid")):
        login(client, email)
        page = ok(client.get(path, params=dict(scope="mine", limit=5)))
        with db() as c:
            c.execute("SELECT set_config('app.user_id',%s,true)", (str(actor),))
            expected = c.execute("""
                SELECT l.id,
                    physical_request_people_allowed(h.requester_id,l.recipient_id,l.aggregation_id) AS participants_eligible,
                    physical_loan_worker(current_user_id(),l.site_id,l.aggregation_id) AND
                    physical_loan_worker(current_user_id(),l.site_id,l.unit_id) AS can_fulfil,
                    space_site_access(l.site_id,'physical_requests.manage') AS manage,
                    space_site_access(l.site_id,'physical_requests.approve') AS decide,
                    user_has_governance_clearance(current_user_id(),a.security_level_id) AS governance,
                    physical_visible_address(loc.assigned_id) AS home_address,
                    physical_visible_address(loc.current_id) AS pick_address,
                    physical_readable_space(loc.assigned_id) AS home_id,
                    CASE WHEN user_can_view_aggregation(current_user_id(),u.id)
                         THEN u.aggregation_number END AS unit_code
                FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
                JOIN aggregations a ON a.id=l.aggregation_id JOIN aggregations u ON u.id=l.unit_id
                CROSS JOIN LATERAL physical_location_ids(l.unit_id) loc
                WHERE l.request_id=%s ORDER BY l.id""", (request["id"],)).fetchall()
        assert len(expected) == len(page["items"]) == 3
        for row, reference in zip(page["items"], expected):
            assert {k: row[k] for k in reference} == reference
        assert [r["participants_eligible"] for r in page["items"]] == [True, False, True]
