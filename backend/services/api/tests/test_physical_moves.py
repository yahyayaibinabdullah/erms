"""Confirm movement at the time of physical work. Exercise the real storage guards."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from .test_physical_bulk import BASE, key, ok, payload, reviewed
from .test_physical_placement import register, move_box, setup_storage, _set_aggregation_acl
from .test_physical_space_foundation import sign_in_space_viewer

MOVES = BASE + "/moves"


def submit(c, p, headers=None, **kwargs):
    return c.post(MOVES, headers=headers or key(), json={"proposal": p, **kwargs})


def act(c, o, action, nums=(), headers=None, **kwargs):
    return c.post(
        f"{MOVES}/{o['id']}/actions",
        headers=headers or key(),
        json={
            "version": o["version"],
            "revision": o["revision"],
            "action": action,
            "numbers": list(nums),
            "confirmed": True,
            **kwargs,
        },
    )


def test_work_and_partial_placement(client, aggregation):
    site, role, (a, b, d, e) = setup_storage(client, count=4)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    boxes = [
        ok(move_box(client, register(client, site), current_space_id=k, assigned_space_id=k)) for k in (a, b)
    ]
    item = f"/api/v1/aggregations/{aggregation['id']}"
    ok(
        client.post(
            item + "/location",
            headers={"If-Match": str(ok(client.get(item))["version"])},
            json=dict(current_box_id=boxes[0]["id"], reason="Pack for storage"),
        )
    )

    def box():
        return ok(client.get(f"{BASE}/boxes/{boxes[0]['id']}"))

    body = reviewed(client, payload(boxes, [d, e]))
    assert client.post(BASE + "/bulk/confirm", headers=key(), json=body).status_code == 409
    draft = ok(submit(client, body, release=False))
    editable = ok(client.get(f"{MOVES}/{draft['id']}"))
    assert [i["id"] for i in editable["edit_lines"][0]["selection"]] == [b["id"] for b in boxes]
    headers = key()
    options = dict(version=draft["version"], order_id=draft["id"])
    o = ok(submit(client, body, headers, **options))
    assert o == ok(submit(client, body, headers, **options))
    assert box()["current_space_id"] == a
    path = f"{MOVES}/{o['id']}"
    assert ok(client.get(path))["held"] == 2
    assert ok(client.get(MOVES, params={"box_id": boxes[0]["id"]}))["items"][0]["state"] == "released"
    assert act(client, o, "place", [1]).status_code == 409
    assert move_box(client, register(client, site), current_space_id=d).status_code in (409, 422)
    headers = key()
    picked = ok(act(client, o, "pick", [1], headers))
    assert picked == ok(act(client, o, "pick", [1], headers))
    board = ok(client.get(MOVES, params=dict(mine=True, sort="placed")))
    assert board["counts"] == {"all": 1, "mine": 1}
    row = board["items"][0]
    assert (row["placed"], row["transit"], row["box_count"], row["total"]) == (0, 1, 2, 2)
    assert box()["current_space_id"] is None
    assert ok(client.get(item))["current_space_id"] is None
    assert act(client, picked, "cancel", reason="Return to source").status_code == 409
    paused = ok(act(client, picked, "pause"))
    assert act(client, paused, "place", [1]).status_code == 409
    resumed = ok(act(client, paused, "resume"))
    placed = ok(act(client, resumed, "place", [1]))
    assert (box()["current_space_id"], box()["assigned_space_id"]) == (d, d)
    assert ok(client.get(item))["current_space_id"] == d
    assert ok(client.get(path))["held"] == 1
    done = ok(act(client, ok(act(client, placed, "pick", [2])), "place", [2]))
    assert done["state"] == "complete"
    assert ok(client.get(path, params={"view": "history"}))["has_more"]
    sign_in_space_viewer(client)
    assert client.get(path).status_code in (403, 404)
    assert not ok(client.get(MOVES))["items"]
    assert act(client, done, "pause").status_code in (403, 404)


def test_race(client):
    site, _, places = setup_storage(client, count=5)
    boxes = [register(client, site) for _ in range(6)]
    proposals = [
        reviewed(client, payload(boxes[2 * i : 2 * i + 2], [places[i], places[-1]], "move")) for i in range(3)
    ]
    gate = Barrier(3)

    def start(p):
        gate.wait(timeout=10)
        return submit(client, p)

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(start, proposals))
    assert sorted(r.status_code for r in results) == [200, 409, 409], [r.text for r in results]
    winner = next(i for i, r in enumerate(results) if r.status_code == 200)
    assert len(ok(client.get(MOVES))["items"]) == 1
    for i in range(3):
        if i != winner:
            conflicts = results[i].json()["detail"]["conflicts"]
            assert conflicts == [
                dict(kind="box", id=boxes[2 * i + 1]["id"], order_id=ok(results[winner])["id"])
            ]
            ok(move_box(client, boxes[2 * i], current_space_id=places[i]))
    o = ok(results[winner])
    o = ok(act(client, o, "paper", trip=1))
    assert act(client, o, "cancel", reason="Cancel trip").status_code == 409
    ok(act(client, o, "cancel", reason="Cancel trip", sheets_returned=True))
    ok(move_box(client, boxes[-1], current_space_id=places[-1]))


def test_limit_unknown(client, aggregation):
    site, role, (a, b) = setup_storage(client, slots=False)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    item = dict(kind="aggregation", id=aggregation["id"])
    path = f"/api/v1/aggregations/{aggregation['id']}"
    ok(
        client.post(
            path + "/location",
            headers={"If-Match": str(ok(client.get(path))["version"])},
            json=dict(current_space_id=a, assigned_space_id=a, reason="Initial placement"),
        )
    )
    p = reviewed(client, dict(mode="move", items=[item], mappings=[dict(**item, destination_id=b)]))
    assert submit(client, p).status_code == 409
    o = ok(submit(client, p, fit=[b]))
    assert move_box(client, register(client, site), current_space_id=b).status_code in (409, 422)
    o = ok(act(client, o, "pick", [1]))
    o = ok(act(client, o, "report", [1], reason="Shelf damaged"))
    detail = ok(client.get(f"{MOVES}/{o['id']}"))
    assert detail["first_issue"] == dict(
        trip=1, page=1, code=detail["items"][0]["code"], reason="Shelf damaged"
    )
    assert act(client, o, "place", [1]).status_code == 409
    o = ok(act(client, o, "resolve", [1], reason="Shelf repaired"))
    assert "first_issue" not in ok(client.get(f"{MOVES}/{o['id']}"))
    ok(act(client, o, "place", [1]))
    record = ok(client.get(path))
    assert (record["current_space_id"], record["assigned_space_id"]) == (b, a)


def test_idle_flag_and_print(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from .test_application_settings import items, save

    assert items(client)["MOVE_REVIEW_HOURS"]["value"] == 48
    assert save(client, {"MOVE_REVIEW_HOURS": 0}).status_code in (400, 422)
    ok(save(client, {"MOVE_REVIEW_HOURS": 24}))
    from backend.services.api import physical_moves, physical_move_sheets

    site, role, (a, b) = setup_storage(client)
    box = ok(move_box(client, register(client, site), current_space_id=a))
    p = reviewed(client, payload([box], [b], "move"))
    order = ok(submit(client, p))
    path = f"{MOVES}/{order['id']}"
    now = datetime.now(timezone.utc)
    event = dict(state="released", updated_at=now - timedelta(hours=48))
    assert physical_moves.due(event, 48, now)
    assert not physical_moves.due(event, 49, now)
    assert not physical_moves.due(dict(event, state="complete"), 24, now)

    class Clock(datetime):
        @classmethod
        def now(cls, zone):
            return now + timedelta(hours=elapsed)

    elapsed = 12
    monkeypatch.setattr(physical_moves, "datetime", Clock)
    assert not ok(client.get(path))["review_due"]
    elapsed = 36
    assert ok(client.get(path))["review_due"]
    assert ok(client.get(MOVES))["items"][0]["review_due"]
    assert ok(client.get(path))["held"] == 1

    def render(data, settings, zone):
        assert data[1][0]["barcode"].startswith("W1-B-")
        return b"%PDF-1.7"

    monkeypatch.setattr(physical_move_sheets, "render", render)
    headers = key()
    args = dict(version=order["version"], revision=1, trip=1, zone="Asia/Dubai")
    for _ in range(2):
        result = client.post(path + "/picklist", headers=headers, json=args)
        assert result.status_code == 200, result.text
    after = ok(client.get(path))
    assert after["issued"] == [1] and after["version"] == 2 and after["counts"]["pending"] == 1
    assert act(client, after, "expire").status_code == 409
    assert client.post(path + "/picklist", headers=key(), json=args).status_code == 409
    assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] == a


def test_inherited_capacity_moves_with_one_carrier(client, aggregation):
    """Only the child with its own assigned place adds a capacity claim."""
    tracked, inherited = [
        client.post(
            "/api/v1/aggregations",
            json={"parent_aggregation_id": aggregation["id"], "aggregation_number": code, "title": code},
        ).json()
        for code in ("HOME", "INHERIT")
    ]
    site, role, (a, b, home) = setup_storage(client, slots=False, count=3)
    for unit in (aggregation, tracked, inherited):
        _set_aggregation_acl(unit["id"], role, {"aggregation.view", "aggregation.location.change"})

    def change(unit, **target):
        path = f"/api/v1/aggregations/{unit['id']}"
        return ok(
            client.post(
                path + "/location",
                headers={"If-Match": str(ok(client.get(path))["version"])},
                json=dict(reason="Initial placement", **target),
            )
        )

    change(aggregation, current_space_id=a, assigned_space_id=a)
    change(tracked, assigned_space_id=home)
    item = dict(kind="aggregation", id=aggregation["id"])
    proposal = reviewed(client, dict(mode="move", items=[item], mappings=[dict(**item, destination_id=b)]))
    order = ok(submit(client, proposal, fit=[b]))
    details = ok(client.get(f"{MOVES}/{order['id']}"))
    assert details["total"] == 1
    assert details["items"][0]["dependents"] == [tracked["id"]]
    picked = ok(act(client, order, "pick", [1]))
    assert ok(act(client, picked, "place", [1]))["state"] == "complete"
    assert ok(client.get(f"/api/v1/aggregations/{tracked['id']}"))["assigned_space_id"] == home


def test_worker_and_site_manager_handover(client):
    from .test_global_privilege_enforcement import _account
    from .test_phase7_mutation_authorization import _login_as_phase7

    _, worker, role = _account(client, privileges=("spaces.view", "aggregation.location.change"))
    worker_cookies = dict(client.cookies)
    site, _, (source, target, alternate) = setup_storage(client, count=3)
    box = ok(move_box(client, register(client, site), current_space_id=source))
    p = reviewed(client, payload([box], [target], "move"))
    o = ok(submit(client, p))
    path = f"{MOVES}/{o['id']}"
    assert act(client, o, "handover", reason="Shift change", worker_id=worker).status_code == 403
    for code in ("spaces.view", "aggregation.location.change"):
        assert client.put(f"{BASE}/sites/{site['id']}/grants/{role}/{code}").status_code == 204
    people = ok(client.get(path + "/workers", params={"q": "Person"}))
    assert worker in [person["id"] for person in people["items"]]
    issued = ok(act(client, o, "paper", trip=1))
    assert act(client, issued, "handover", worker_id=worker, reason="Shift change").status_code == 409
    handed = ok(
        act(client, issued, "handover", worker_id=worker, reason="Shift change", sheets_returned=True)
    )
    assert handed["state"] == "paused" and handed["revision"] == 2
    assert act(client, handed, "pick", [1]).status_code == 403
    reported = ok(act(client, handed, "report", [1], reason="Damaged slot"))
    updated = ok(act(client, reported, "replace", [1], reason="Use spare slot", destination=alternate))
    assert updated["revision"] == 3
    client.cookies.clear()
    client.cookies.update(worker_cookies)
    client.headers["X-CSRF-Token"] = worker_cookies["erms_csrf"]
    assert act(client, handed, "resume").status_code == 409
    fresh = ok(act(client, updated, "resume"))
    picked = ok(act(client, fresh, "pick", [1]))
    ok(act(client, picked, "place", [1]))
    _login_as_phase7(client)
    assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] == alternate


def test_competing_orders_for_one_box_at_different_destinations(client):
    site, _, places = setup_storage(client, count=4)
    box = ok(move_box(client, register(client, site), current_space_id=places[0]))
    proposals = [reviewed(client, payload([box], [d], "move")) for d in places[1:]]
    gate = Barrier(3)

    def start(p):
        gate.wait(timeout=10)
        return submit(client, p)

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(start, proposals))
    assert sorted(r.status_code for r in results) == [200, 409, 409], [r.text for r in results]
    winner = next(ok(r) for r in results if r.status_code == 200)
    for destination, response in zip(places[1:], results):
        if response.status_code == 409:
            assert response.json()["detail"]["conflicts"] == [
                dict(kind="box", id=box["id"], order_id=winner["id"])
            ]
            ok(move_box(client, register(client, site), current_space_id=destination))
    assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] == places[0]
    assert ok(client.get(f"{MOVES}/{winner['id']}"))["held"] == 1


def _resume_in_new_process(cookies, identity):
    """Start a fresh API process with no state from the previous requests."""
    from fastapi.testclient import TestClient
    from backend.services.api.main import app
    from .conftest import _require_disposable_database

    _require_disposable_database()
    with TestClient(app) as worker:
        worker.cookies.update(cookies)
        worker.headers["X-CSRF-Token"] = cookies["erms_csrf"]
        paused = ok(worker.get(f"{MOVES}/{identity}"))
        assert paused["state"] == "paused"
        assert paused["counts"] == dict(placed=8, transit=2, pending=10)
        assert paused["held"] == 12
        resumed = ok(act(worker, paused, "resume"))
        headers = key()
        receipt = ok(act(worker, resumed, "place", [9, 10], headers))
        assert ok(act(worker, resumed, "place", [9, 10], headers)) == receipt
        return receipt


def test_resume_twenty_boxes_from_another_api_process(client):
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing

    site, _, slots = setup_storage(client, count=20)
    boxes = [register(client, site) for _ in slots]
    order = ok(submit(client, reviewed(client, payload(boxes, slots))))
    path = f"{MOVES}/{order['id']}"
    picked = ok(act(client, order, "pick", range(1, 11)))
    partial = ok(act(client, picked, "place", range(1, 9)))
    paused = ok(act(client, partial, "pause"))
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
        future = pool.submit(_resume_in_new_process, dict(client.cookies), order["id"])
        receipt = future.result(timeout=90)
    assert receipt["version"] == paused["version"] + 2
    after = ok(client.get(path))
    assert after["counts"] == dict(placed=10, transit=0, pending=10)
    assert after["held"] == 10
    assert act(client, paused, "resume").status_code == 409
    picked = ok(act(client, after, "pick", range(11, 21)))
    assert ok(act(client, picked, "place", range(11, 21)))["state"] == "complete"
    assert ok(client.get(path))["held"] == 0
    for box, destination in zip(boxes, slots):
        stored = ok(client.get(f"{BASE}/boxes/{box['id']}"))
        assert stored["current_space_id"] == stored["assigned_space_id"] == destination
