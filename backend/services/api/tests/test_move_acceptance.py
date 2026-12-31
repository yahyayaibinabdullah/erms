"""Check the move order acceptance cases through the authenticated API."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, ExitStack
from functools import partial
from threading import Barrier

import psycopg
import pytest
from fastapi.testclient import TestClient

from .test_global_privilege_enforcement import _account
from .test_physical_area import LEVELS, PREVIEW, make_branch, placed, proposal
from .test_physical_bulk import BASE, key, ok, payload, reviewed
from .test_physical_moves import MOVES, act, submit
from .test_physical_placement import _set_aggregation_acl, move_box, register, setup_storage
from .test_physical_space_foundation import manager, site_payload

MOVE = "aggregation.location.change"
ACL = {"aggregation.view", MOVE}


def session(client):
    return dict(client.cookies)


def use(client, cookies):
    client.cookies.clear()
    client.cookies.update(cookies)
    client.headers["X-CSRF-Token"] = cookies["erms_csrf"]


def grant(client, site, role, *names):
    for name in names:
        assert client.put(f"{BASE}/sites/{site['id']}/grants/{role}/{name}").status_code == 204


def pages(client, **filters):
    rows = []
    while True:
        page = ok(client.get(MOVES, params=dict(filters, offset=len(rows), limit=5)))
        assert len(page["items"]) <= 5
        rows.extend(page["items"])
        if not page["has_more"]:
            assert len({r["id"] for r in rows}) == len(rows)
            return rows
        assert len(page["items"]) == 5 and len(rows) <= 200


def test_order_directory_with_one_to_fifty_workers(client):
    """T01. Grow the same directory and check each page against the receipts."""
    _, _, other_role = _account(client, privileges=("spaces.view", MOVE))
    other = session(client)
    site, role, (source, target) = setup_storage(client)
    owner = session(client)
    grant(client, site, other_role, "spaces.view", MOVE)
    box = placed(client, site, source)
    p = reviewed(client, payload([box], [target], "move"))
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        workers = db.execute(
            """
            WITH staff AS (
              INSERT INTO users(name,email)
              SELECT 'Mover '||lpad(i::text,2,'0'),'mover-'||i||'@test.invalid'
              FROM generate_series(1,50) i RETURNING id,name
            ), assigned AS (
              INSERT INTO user_role_assignments(user_id,role_id) SELECT id,%s FROM staff RETURNING user_id
            )
            SELECT id,name FROM staff JOIN assigned ON user_id=id ORDER BY name""",
            (role,),
        ).fetchall()
    assert len(workers) == 50
    receipts = {}
    for n, (worker, name) in enumerate(workers, 1):
        for _ in range(6 if n == 1 else 2):
            rec = ok(submit(client, p, worker_id=worker, release=False))
            receipts[rec["id"]] = name
        if n not in (1, 2, 12, 50):
            continue
        rows = pages(client, sort="worker", descending=False, site=site["code"], state="draft")
        expected = sorted(receipts, key=lambda k: (receipts[k], -k))
        assert [(r["id"], r["worker"], r["total"], r["placed"]) for r in rows] == [
            (k, receipts[k], 1, 0) for k in expected
        ]
        assert [r["id"] for r in pages(client, worker=name, sort="id")] == [
            k for k in reversed(receipts) if receipts[k] == name
        ]
        for sort in ("placed", "route", "state", "updated_at"):
            first = ok(client.get(MOVES, params=dict(sort=sort)))
            assert first["counts"] == {"all": len(rows), "mine": 0}
            assert [item["id"] for item in first["items"]] == list(reversed(receipts))[:5]
        assert not pages(client, site="NonexistentSite")
        summary = ok(client.get(MOVES, params=dict(mine=True)))
        assert summary["items"] == [] and summary["counts"] == dict(all=len(rows), mine=0)
        assert len(ok(client.get(MOVES, params=dict(worker_id=worker)))["items"]) == min(
            5, list(receipts.values()).count(name)
        )
        choices = pages(client, worker_options=True)
        assert [(r["id"], r["name"]) for r in choices] == workers[:n]
        assert ok(client.get(MOVES, params=dict(q="no-such-item")))["counts"] == dict(all=0, mine=0)
        row = rows[5]
        assert ok(client.get(f"{MOVES}/{row['id']}"))["worker"] == row["worker"]
        assert (
            ok(client.get(MOVES, params=dict(offset=5, limit=5, sort="worker", descending=False)))["items"]
            == rows[5:10]
        )
        use(client, other)
        assert [r["id"] for r in pages(client, q=box["code"], sort="id")] == list(reversed(receipts))
        use(client, owner)
        assert client.delete(f"{BASE}/sites/{site['id']}/grants/{other_role}/{MOVE}").status_code == 204
        use(client, other)
        assert ok(client.get(MOVES, params=dict(offset=5, limit=5))) == dict(
            items=[], has_more=False, counts=dict(all=0, mine=0)
        )
        assert not pages(client, worker_options=True)
        assert not pages(client, worker=name)
        assert client.get(f"{MOVES}/{row['id']}").status_code in (403, 404)
        use(client, owner)
        if n != len(workers):
            grant(client, site, other_role, MOVE)
    assert not pages(client, mine=True)
    assert not pages(client, q="does not exist")


@pytest.mark.parametrize("count", [1, 2, 20, 100])
def test_three_operations_at_each_size(client, count):
    """T02. Check all stored addresses after each action, including a release with no pickup."""
    site, _, leaves = make_branch(
        client, manager(client), "SL", levels=["site", "slot"], orders=range(1, 3 * count + 1)
    )
    source, target, final = leaves[:count], leaves[count : 2 * count], leaves[2 * count :]
    boxes = [placed(client, site, s) for s in source]
    keys = [b["id"] for b in boxes]

    def check(current, assigned):
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            stored = db.execute(
                """SELECT id,current_space_id,assigned_space_id FROM physical_boxes
                WHERE id=ANY(%s) ORDER BY id""",
                (keys,),
            ).fetchall()
        assert stored == sorted(zip(keys, current, assigned))

    check(source, source)
    for mode, dest, start, home in [
        ("move", target, source, source),
        ("home", final, target, source),
        ("relocate", source, target, final),
    ]:
        p = reviewed(client, payload(boxes, dest, mode))
        check(start, home)
        if mode == "home":
            before = pages(client)
            ok(client.post(BASE + "/bulk/confirm", json=p, headers=key()))
            assert pages(client) == before
            check(start, dest)
            continue
        order = ok(submit(client, p, trip_size=count))
        check(start, home)
        assert order["count"] == count
        numbers = list(range(1, count + 1))
        picked = ok(act(client, order, "pick", numbers))
        check([None] * count, home)
        done = ok(act(client, picked, "place", numbers))
        assert done["state"] == "complete"
        check(dest, dest if mode == "relocate" else home)
        assert ok(client.get(f"{MOVES}/{order['id']}"))["held"] == 0


def unit_path(identity):
    return f"/api/v1/aggregations/{identity}"


def store(client, identity, **locations):
    url = unit_path(identity)
    version = ok(client.get(url))["version"]
    return ok(
        client.post(
            url + "/location",
            headers={"If-Match": str(version)},
            json=dict(reason="Initial storage", **locations),
        )
    )


def plan(ids, destination, *, boxes=(), mode="move"):
    items = [dict(kind="box", id=b["id"]) for b in boxes]
    items.extend(dict(kind="aggregation", id=k) for k in ids)
    return dict(mode=mode, items=items, mappings=[dict(i, destination_id=destination) for i in items])


def new_site(client, role, levels, usage="optional", limit=None, count=1):
    from .test_site_transfer import ok as created

    body = dict(site_payload(role), levels=levels, box_usage=usage, terminal_limit=limit)
    site = created(client.post(BASE + "/sites", json=body))
    path = f"{BASE}/nodes/{site['id']}"
    leaves = []
    for i in range(count if len(levels) > 1 else 0):
        version = ok(client.get(path))["version"]
        leaf = created(
            client.post(
                path + "/children",
                headers={"If-Match": str(version)},
                json=dict(name=levels[-1], code=f"S{i}", storage_order=i + 1, security_level_id=1),
            )
        )
        leaves.append(leaf["id"])
    version = ok(client.get(path))["version"]
    ok(client.post(f"{BASE}/sites/{site['id']}/publish", headers={"If-Match": str(version)}))
    return site, leaves or [site["id"]]


@pytest.mark.parametrize("usage", ["required", "optional", "not_used"])
def test_terminal_destinations_and_box_policy(client, aggregation, usage):
    """T03. Test Site alone and a direct path from Site to each lower level."""
    source, role, (a, b) = setup_storage(client, slots=False)
    box = placed(client, source, a)
    k = aggregation["id"]
    _set_aggregation_acl(k, role, ACL)
    store(client, k, current_space_id=b, assigned_space_id=b)
    for level in LEVELS:
        levels = ["site"] if level == "site" else ["site", level]
        if level == "slot" and usage == "not_used":
            body = dict(site_payload(role), levels=levels, box_usage=usage)
            assert client.post(BASE + "/sites", json=body).status_code == 422
            continue
        site, (dest,) = new_site(client, role, levels, usage, limit=None if level == "slot" else 5)
        for group, allowed in [
            (plan([], dest, boxes=[box]), usage != "not_used"),
            (plan([k], dest), usage != "required" and level != "slot"),
        ]:
            reply = client.post(PREVIEW, json=group)
            if not allowed:
                assert reply.status_code in (409, 422), (usage, level, reply.text)
                continue
            result = ok(reply)
            (line,) = result["lines"]
            assert (line["destination"], line["level"], line["usage"]) == (dest, level, usage)
            assert line["address"] == site["code"] + ("/S0" if level != "site" else "")
            order = ok(submit(client, dict(group, review_token=result["review_token"])))
            ok(act(client, order, "cancel", reason="Verify another terminal level"))


def test_unfinished_branch_does_not_become_a_destination(client):
    """T03 and T04. A room without its configured shelves cannot take the box."""
    source, role, (a, _) = setup_storage(client)
    box = placed(client, source, a)
    from .test_site_transfer import ok as created

    site = created(client.post(BASE + "/sites", json=site_payload(role)))
    root = f"{BASE}/nodes/{site['id']}"
    room = created(
        client.post(
            root + "/children",
            headers={"If-Match": str(ok(client.get(root))["version"])},
            json=dict(code="R1", name="Room", storage_order=1, security_level_id=1),
        )
    )
    refused = client.post(
        f"{BASE}/sites/{site['id']}/publish", headers={"If-Match": str(ok(client.get(root))["version"])}
    )
    assert refused.status_code == 422
    assert refused.json()["detail"]["message_key"] == "spaces.ui.publication_requires_terminal"
    assert client.post(PREVIEW, json=plan([], room["id"], boxes=[box])).status_code in (404, 409, 422)
    for method in ("available", "relative"):
        assert client.post(PREVIEW, json=proposal(source["id"], site["id"], method)).status_code in (
            404,
            409,
            422,
        )
    assert not pages(client)


def measurements(dest):
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        return db.execute(
            "SELECT occupied,reserved,available FROM physical_space_measures(%s)", (dest,)
        ).fetchone()


def create_units(client, count):
    from .test_site_transfer import ok as created

    return [
        created(
            client.post(
                "/api/v1/aggregations",
                json=dict(aggregation_number=f"UNIT-{i}", title=f"Archive {i}", classification_id=1),
            )
        )["id"]
        for i in range(count)
    ]


def compete(*commands):
    gate = Barrier(len(commands))

    def start(command):
        gate.wait(timeout=15)
        return command()

    with ThreadPoolExecutor(len(commands)) as pool:
        return list(pool.map(start, commands))


def second_session(client):
    from .test_phase7_mutation_authorization import _login_as_phase7

    peer = TestClient(client.app, raise_server_exceptions=False)
    _login_as_phase7(peer)
    assert peer.cookies["erms_csrf"] != client.cookies["erms_csrf"]
    return closing(peer)


def add_worker(stack, client, site):
    """Give another account its own session and Site grants."""
    worker = stack.enter_context(closing(TestClient(client.app)))
    _, _, role = _account(worker, privileges=("spaces.view", MOVE, "aggregation.view"))
    worker.headers["X-CSRF-Token"] = worker.cookies["erms_csrf"]
    grant(client, site, role, "spaces.view", MOVE)
    return worker, role


def test_forty_place_shelf_and_two_workers(client):
    """T05 and T06. Hold only new places. Check the example in section 4."""
    ids = create_units(client, 41)
    role = manager(client)
    site, (source, dest) = new_site(client, role, ["site", "shelf"], limit=40, count=2)
    full = placed(client, site, source)
    empty = placed(client, site, source)
    for i, k in enumerate(ids):
        _set_aggregation_acl(k, role, ACL)
        if i < 30:
            store(
                client,
                k,
                current_space_id=dest if i < 28 else source,
                assigned_space_id=dest if i < 24 or i >= 28 else source,
            )
        elif 33 <= i < 37:
            store(client, k, current_box_id=full["id"], assigned_box_id=full["id"])
        else:
            store(client, k, current_space_id=source, assigned_space_id=source)
    assert measurements(dest) == (28, 26, 10)

    def release(group):
        return ok(submit(client, reviewed(client, group)))

    def cancel(order):
        ok(act(client, order, "cancel", reason="Withdraw the unstarted order"))

    # Two returning units have an existing claim. The empty box uses no aggregation place.
    returning = release(plan(ids[28:30], dest, boxes=[empty]))
    assert returning["count"] == 3 and measurements(dest) == (28, 26, 10)
    cancel(returning)
    earlier = release(plan(ids[30:33], dest))
    assert measurements(dest) == (28, 26, 7)
    group = plan(ids[37:40], dest, boxes=[full])
    group["items"] += [dict(kind="aggregation", id=ids[33]), group["items"][0]]
    preview = ok(client.post(PREVIEW, json=group))
    assert len(preview["lines"]) == 4
    assert sorted(len(l["members"]) for l in preview["lines"]) == [1, 1, 1, 4]
    checked = dict(group, review_token=preview["review_token"])
    draft = ok(submit(client, checked, release=False))
    rival = release(plan([ids[40]], dest))
    assert measurements(dest) == (28, 26, 6)
    assert submit(client, checked, order_id=draft["id"], version=draft["version"]).status_code == 409
    assert measurements(dest) == (28, 26, 6)
    unchanged = ok(client.get(f"{MOVES}/{draft['id']}"))
    assert unchanged["state"] == "draft" and unchanged["held"] == 0
    cancel(rival)
    exact = ok(submit(client, reviewed(client, group), order_id=draft["id"], version=draft["version"]))
    assert exact["count"] == 4 and measurements(dest) == (28, 26, 0)
    assert client.post(PREVIEW, json=plan([ids[40]], dest)).status_code == 409
    cancel(exact)
    assert measurements(dest) == (28, 26, 7)
    with ExitStack() as stack:
        peer, peer_role = add_worker(stack, client, site)
        for unit in ids[37:40]:
            _set_aggregation_acl(unit, peer_role, ACL)
        a = reviewed(client, plan([], dest, boxes=[full]))
        b = reviewed(peer, plan(ids[37:40], dest))
        left, right = compete(lambda: submit(client, a), lambda: submit(peer, b))
        box_order, loose_order = ok(left), ok(right)
        assert measurements(dest) == (28, 26, 0)
        picked = ok(act(client, box_order, "pick", [1]))
        assert measurements(dest) == (28, 26, 0)
        ok(act(client, picked, "place", [1]))
        assert measurements(dest) == (32, 26, 0)
        ok(act(peer, loose_order, "cancel", reason="Withdraw the unstarted order"))
    cancel(earlier)
    assert measurements(dest) == (32, 26, 6)
    for k in ids[33:37]:
        member = ok(client.get(unit_path(k)))
        assert (member["current_space_id"], member["assigned_space_id"]) == (dest, source)


def test_one_incoming_order_per_unmeasured_room(client):
    """T07. A changed room requires a new review and another physical check."""
    role = manager(client)
    site, (a, b, d) = new_site(client, role, ["site", "room"], count=3)
    first, other, spare = [placed(client, site, a) for _ in range(3)]
    assert measurements(b)[-1] is None
    assert client.post(PREVIEW, json=proposal(a, site["id"], "available")).status_code == 409
    first_plan = reviewed(client, payload([first], [b], "move"))
    old = reviewed(client, payload([other], [b], "move"))
    assert submit(client, first_plan).status_code == 409
    with second_session(client) as peer:
        results = compete(lambda: submit(client, first_plan, fit=[b]), lambda: submit(peer, old, fit=[b]))
    assert sorted(r.status_code for r in results) == [200, 409]
    won = next(ok(r) for r in results if r.status_code == 200)
    stale = old if results[0].status_code == 200 else first_plan
    assert move_box(client, spare, assigned_space_id=b).status_code in (409, 422)
    alternative = ok(submit(client, reviewed(client, payload([spare], [d], "move")), fit=[d]))
    assert ok(client.get(f"{MOVES}/{alternative['id']}"))["held"] == 1
    ok(act(client, ok(act(client, won, "pick", [1])), "place", [1]))
    assert submit(client, stale, fit=[b]).status_code == 409
    fresh = reviewed(client, stale)
    assert submit(client, fresh).status_code == 409
    assert ok(submit(client, fresh, fit=[b]))["state"] == "released"


def assert_contested(client, release, other):
    """Exactly one transaction can commit the incompatible change."""
    assert sorted([release.status_code, other.status_code]) in ([200, 409], [200, 412], [200, 422]), (
        release.text,
        other.text,
    )
    if release.status_code == 200:
        receipt = ok(release)
        assert ok(client.get(f"{MOVES}/{receipt['id']}"))["held"] == receipt["count"]
        return True
    assert not pages(client)
    return False


@pytest.mark.parametrize(
    "writer", ["manual", "assignment", "packing", "inventory", "scan", "hierarchy", "capacity"]
)
def test_release_against_incompatible_writer(client, writer):
    """T09. Race a reviewed order with a different authenticated session."""
    from uuid import uuid4
    from .test_physical_scanning import Work, label

    ids = create_units(client, 2)
    site, role, (a, b, c) = setup_storage(client, count=3)
    box = placed(client, site, a)
    other = register(client, site)
    for k in ids:
        _set_aggregation_acl(k, role, ACL)
    target = b
    group = payload([box], [b])
    with second_session(client) as peer:
        if writer in ("manual", "assignment"):
            field = "current_space_id" if writer == "manual" else "assigned_space_id"
            body = {field: b, "reason": "Store another box"}
            url = f"{BASE}/boxes/{other['id']}/placement"
            body["review_token"] = ok(peer.post(url + "-preview", json=body))["review_token"]
            headers = {"If-Match": str(other["version"]), **key()}
        elif writer == "scan":
            work = Work(peer, site, "move")
            work.take(label(peer, "space", b)["payload"])
            work.take(label(peer, "box", other["id"])["payload"])
            work.finish()
            work.take(label(peer, "worker")["payload"])
            token = work.review()["token"]
            attempt = partial(work.post, "confirm", reason="Storage", token=token, command_id=str(uuid4()))
        elif writer in ("hierarchy", "capacity"):
            if writer == "capacity":
                _, (source,) = new_site(client, role, ["site", "shelf"], limit=4)
                dest, (target,) = new_site(client, role, ["site", "shelf"], limit=3)
                for k in ids:
                    store(client, k, current_space_id=source, assigned_space_id=source)
                group = plan(ids, target)
                node_id = dest["id"]
            else:
                node_id = b
            url = f"{BASE}/nodes/{node_id}"
            node = ok(peer.get(url))
            headers = {"If-Match": str(node["version"])}
            body = {k: node[k] for k in ("code", "name", "storage_order", "security_level_id")}
            if writer == "capacity":
                settings = node["site_settings"]
                body["site_settings"] = {
                    name: settings[name] for name in ("address", "telephone", "contact_user_id", "box_usage")
                }
                body["site_settings"]["terminal_limit"] = 1
            else:
                body.update(code="RENUMBERED")
            attempt = partial(peer.put, url, json=body, headers=headers)
        else:
            k = ids[0]
            path = unit_path(k)
            if writer == "inventory":
                store(client, k, current_box_id=box["id"], assigned_box_id=box["id"])
                work = Work(peer, site, "inventory", subtree=True)
                work.take(label(peer, "space", site["id"])["payload"])
                work.finish()
                work.take(label(peer, "worker")["payload"])
                work.save(work.review()["token"])
                url = work.path + f"/corrections/{k}"
                body = dict(current_space_id=-2)
            else:
                url = path + "/location"
                body = dict(current_box_id=box["id"])
            preview = ok(peer.post(path + "/location-preview", json=body))
            body.update(
                review_token=preview["review_token"],
                reason="Inventory check" if writer == "inventory" else "Pack",
            )
            headers = {"If-Match": str(ok(peer.get(path))["version"]), **key()}
        if writer not in ("hierarchy", "capacity", "scan"):
            attempt = partial(peer.post, url, json=body, headers=headers)
        p = reviewed(client, group)
        release, change = compete(lambda: submit(client, p), attempt)
        held = assert_contested(client, release, change)
        if held:
            order = ok(release)
            details = ok(client.get(f"{MOVES}/{order['id']}"))
            assert {l["destination"] for l in details["items"]} == {target}
            assert attempt().status_code in (409, 412, 422)
        if writer == "capacity":
            assert measurements(target) == (0, 0, 1)
            assert ok(client.get(url))["site_settings"]["terminal_limit"] == (3 if held else 1)
        else:
            assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] == a
            if writer in ("manual", "assignment", "scan"):
                after = ok(client.get(f"{BASE}/boxes/{other['id']}"))
                field = "assigned_space_id" if writer == "assignment" else "current_space_id"
                assert after[field] == (None if held else b)
            elif writer == "hierarchy":
                assert (ok(client.get(url))["code"] == "RENUMBERED") != held
            elif writer == "packing":
                assert ok(client.get(path))["current_box_id"] == (None if held else box["id"])
            else:
                assert ok(client.get(path))["current_space_id"] == (a if held else -2)


def test_loan_dispatch_competes_with_release(client, aggregation):
    """T09. A worker cannot dispatch a unit that another worker has claimed."""
    from .test_physical_loans import ready, send, command, detail, BASE as REQUESTS

    k = aggregation["id"]
    (line,), _, _, role, _ = ready(client, [k])
    ok(send(client, line, "pick"))
    _, (dest,) = new_site(client, role, ["site", "room"], limit=2)
    handoff = command(client, line, "dispatch", taken_to="Reading room")
    with second_session(client) as peer:
        p = reviewed(peer, plan([k], dest))
        release, dispatch = compete(
            lambda: submit(peer, p), lambda: client.post(REQUESTS + "/handling", json=handoff)
        )
        held = assert_contested(peer, release, dispatch)
        if held:
            assert send(client, line, "dispatch", taken_to="Reading room").status_code in (409, 422)
            assert detail(client, line)["state"] != "in_transit"
        else:
            assert detail(client, line)["state"] == "in_transit"
            assert ok(client.get(unit_path(k)))["current_space_id"] == -3


def test_return_keeps_home_when_an_unmeasured_room_has_a_hold(client, aggregation):
    """T07. Preserve the loan claim until staff can safely reshelve the return."""
    from .test_physical_loans import ready, send, accept_delivery, detail

    k = aggregation["id"]
    (line,), me, _, role, _ = ready(client, [k])
    for action, values in (
        ("pick", {}),
        ("dispatch", dict(taken_to="Reading room")),
        ("handover", dict(recipient_id=me)),
    ):
        ok(send(client, line, action, **values))
    accept_delivery(client, line)
    for action, values in (("recall", {}), ("return_transit", {}), ("receive", dict(condition="Good"))):
        ok(send(client, line, action, **values))
    home = detail(client, line)["home_id"]
    assert measurements(home) == (0, 1, None)
    source, (room,) = new_site(client, role, ["site", "room"])
    box = placed(client, source, room)
    order = ok(submit(client, reviewed(client, plan([], home, boxes=[box])), fit=[home]))
    assert send(client, line, "reshelve").status_code in (409, 422)
    assert measurements(home) == (0, 1, None)
    assert ok(client.get(unit_path(k)))["assigned_space_id"] == home
    ok(act(client, order, "cancel", reason="Give priority to the return"))
    ok(send(client, line, "reshelve"))
    assert measurements(home) == (1, 1, None)


def test_partial_work_waits_for_every_copy(client):
    """T11. Exercise a missing sheet in software, partial cancellation and withdrawal."""
    site, _, (a, b, c, d, e, f) = setup_storage(client, count=6)
    boxes = [placed(client, site, k) for k in (a, b, c)]
    group = payload(boxes, [d, e, f])
    order = ok(submit(client, reviewed(client, group), trip_size=2))
    path = f"{MOVES}/{order['id']}"
    first = ok(act(client, order, "paper", trip=1))
    duplicate = ok(act(client, first, "paper", trip=1))
    second = ok(act(client, duplicate, "paper", trip=2))
    assert ok(client.get(path))["issued"] == [1, 2]
    assert act(client, second, "reconcile", sheets_returned=False).status_code == 409
    assert act(client, second, "expire").status_code == 409
    assert ok(client.get(path))["held"] == 3
    picked = ok(act(client, second, "pick", [1]))
    placed_one = ok(act(client, picked, "place", [1]))
    assert act(client, placed_one, "cancel", reason="Trip cancelled").status_code == 409
    accounted = ok(act(client, placed_one, "reconcile", sheets_returned=True))
    assert ok(client.get(path))["issued"] == []
    assert act(client, accounted, "expire").status_code == 409
    cancelled = ok(act(client, accounted, "cancel", reason="Close the remaining work"))
    result = ok(client.get(path))
    assert cancelled["state"] == "cancelled" and result["held"] == 0
    assert result["counts"] == dict(pending=2, transit=0, placed=1)
    assert [ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] for box in boxes] == [d, b, c]
    unstarted = ok(submit(client, reviewed(client, payload(boxes[1:], [e, f]))))
    assert (
        client.post(
            f"{MOVES}/{unstarted['id']}/actions",
            headers=key(),
            json=dict(version=unstarted["version"], revision=1, action="expire", confirmed=False),
        ).status_code
        == 409
    )
    assert ok(act(client, unstarted, "expire"))["state"] == "expired"
    assert ok(client.get(f"{MOVES}/{unstarted['id']}"))["held"] == 0


def test_digital_label_sequence_and_badge(client):
    """T12. Use stored label values with no physical device."""
    from .test_physical_scanning import label

    wrong = label(client, "worker")["payload"]
    site, _, (a, b, c, d) = setup_storage(client, count=4)
    boxes = [placed(client, site, k) for k in (a, b)]
    badge = label(client, "worker")["payload"]
    codes = [label(client, "box", box["id"])["payload"] for box in boxes]
    dest = [label(client, "space", k)["payload"] for k in (c, d)]
    order = ok(submit(client, reviewed(client, payload(boxes, [c, d]))))
    path = f"{MOVES}/{order['id']}"
    for scans in ([*codes, wrong], [codes[0], codes[0], badge], [codes[0], badge]):
        assert act(client, order, "pick", [1, 2], scans=scans).status_code == 409
    assert ok(client.get(path))["counts"]["pending"] == 2
    picked = ok(act(client, order, "pick", [1, 2], scans=[*codes, badge]))
    for scans in (
        [dest[0], codes[1], dest[1], codes[0], badge],
        [dest[0], codes[0], dest[1], codes[1], wrong],
    ):
        assert act(client, picked, "place", [1, 2], scans=scans).status_code == 409
    assert ok(client.get(path))["counts"]["transit"] == 2
    assert (
        ok(act(client, picked, "place", [1, 2], scans=[dest[1], codes[1], dest[0], codes[0], badge]))["state"]
        == "complete"
    )


def test_cross_site_access_is_rechecked_after_release(client, aggregation):
    """T13. Neither an earlier grant nor authority on one side covers the other side."""
    _, _, role = _account(client, privileges=("spaces.view", MOVE, "spaces.administer", "aggregation.view"))
    manager_session = session(client)
    site, owner, (a, b) = setup_storage(client)
    dest, _, (target, second) = setup_storage(client, role=owner)
    worker = session(client)
    box = placed(client, site, a)
    p = reviewed(client, payload([box], [target]))
    order = ok(submit(client, p))
    path = f"{MOVES}/{order['id']}"
    grant(client, site, role, "spaces.view", MOVE, "spaces.administer")
    use(client, manager_session)
    assert not pages(client, q=box["code"])
    assert client.get(path).status_code in (403, 404)
    assert act(client, order, "report", [1], reason="Check the label").status_code in (403, 404)
    use(client, worker)
    grant(client, dest, role, "spaces.view", MOVE)
    use(client, manager_session)
    assert not ok(client.get(path))["manage"]
    assert act(client, order, "report", [1], reason="Check the label").status_code == 403
    use(client, worker)
    grant(client, dest, role, "spaces.administer")
    use(client, manager_session)
    problem = ok(act(client, order, "report", [1], reason="Check the label"))
    fresh = ok(act(client, problem, "resolve", [1], reason="Label verified"))
    assert act(client, fresh, "pick", [1]).status_code == 403
    use(client, worker)
    picked = ok(act(client, fresh, "pick", [1]))
    use(client, manager_session)
    assert client.delete(f"{BASE}/sites/{dest['id']}/grants/{owner}/{MOVE}").status_code == 204
    use(client, worker)
    assert not pages(client, q=box["code"])
    assert client.get(path).status_code in (403, 404)
    assert act(client, picked, "place", [1]).status_code in (403, 404)
    assert client.post(
        path + "/picklist",
        headers=key(),
        json=dict(version=picked["version"], revision=1, trip=1, zone="Asia/Dubai"),
    ).status_code in (403, 404)
    use(client, manager_session)
    assert ok(client.get(path))["held"] == 1
    grant(client, dest, owner, MOVE)
    use(client, worker)
    assert ok(act(client, picked, "place", [1]))["state"] == "complete"

    k = aggregation["id"]
    _set_aggregation_acl(k, owner, ACL)
    packed = placed(client, site, b)
    store(client, k, current_box_id=packed["id"], assigned_box_id=packed["id"])
    restricted = ok(submit(client, reviewed(client, payload([packed], [second]))))
    url = f"{MOVES}/{restricted['id']}"
    _set_aggregation_acl(k, owner, set())
    assert not pages(client, box_id=packed["id"])
    assert client.get(url).status_code in (403, 404)
    assert act(client, restricted, "pick", [1]).status_code in (403, 404)
    assert client.post(
        url + "/picklist",
        headers=key(),
        json=dict(version=restricted["version"], revision=1, trip=1, zone="Asia/Dubai"),
    ).status_code in (403, 404)
    _set_aggregation_acl(k, owner, ACL)
    assert ok(client.get(url))["held"] == 1


def test_bilingual_pdf_across_pages_and_calendar_boundary(client, monkeypatch):
    """T12. Check actual A4 output with short and long routes and no physical devices."""
    from datetime import datetime, timezone
    from io import BytesIO
    import re

    import zxingcpp
    from pypdf import PdfReader
    from .. import physical_move_sheets as sheets

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return datetime(2026, 12, 31, 21, 15, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(sheets, "datetime", Clock)
    fields = dict(order="MV-247", trip="3", revision="2", worker="عمر إبراهيم")
    origin = "AW-SZ/RM01/BY01/RW01/SH01"
    target = "MAIN-ARCHIVE/BUILDING-03/FLOOR-04/ROOM-05/BAY-06/ROW-07/SHELF-08"
    lines = [
        dict(
            code=f"BX{i:06d}",
            barcode="W1-B-" + str(i).zfill(32),
            origin=f"{origin}/SL{i:02}",
            address=f"{target}/SL{32-i:02}",
            level="slot",
            source_level="slot",
            state="pending",
            members=[],
            target_path=[32 - i],
            id=i,
        )
        for i in range(1, 32)
    ]
    settings = dict(MAX_RENDITION_SIZE_BYTES=50000000, DOCUMENT_CONVERSION_TIMEOUT_SECONDS=60)
    doc = PdfReader(BytesIO(sheets.render((fields, lines), settings, "Asia/Dubai")))
    assert len(doc.pages) > 2
    order = []
    decoded = set()
    for index, page in enumerate(doc.pages, 1):
        assert 594 < float(page.mediabox.width) < 596 and 841 < float(page.mediabox.height) < 843
        text = page.extract_text()
        flat = "".join(text.split())
        assert "وثق" in text and "Wathiq" in text and "MV-247" in text
        assert "2027-01-0101:15" in flat and "Asia/Dubai" in flat
        assert f"{index}/{len(doc.pages)}" in flat
        if "BX" in text:
            assert "Pickfrom" in flat or "Placeat" in flat
            if "Pickfrom" in flat:
                assert origin in flat
            if "Placeat" in flat:
                assert target in flat
        order.extend(re.findall(r"BX[0-9]{6}", text))
        for image in page.images:
            result = zxingcpp.read_barcode(image.image.convert("L"))
            if result:
                decoded.add(result.text)
    codes = [line["code"] for line in lines]
    assert order == codes + codes[::-1]
    assert decoded == {line["barcode"] for line in lines}


@pytest.mark.parametrize("same_box", [False, True])
def test_three_workers_six_slots_and_original_retry(client, same_box):
    """T08. Race for the same slot, then for the same box in different slots."""
    site, _, slots = setup_storage(client, count=6)
    boxes = [register(client, site) for _ in range(6)]
    with ExitStack() as stack:
        workers = [client]
        for _ in range(2):
            worker, _ = add_worker(stack, client, site)
            workers.append(worker)
        paths = [slots[:2], slots[1:3], slots[3:5]]
        loads = [boxes[2 * i : 2 * i + 2] for i in range(3)]
        if same_box:
            loads = [[boxes[0]]] * 3
            paths = [[place] for place in slots[:3]]
        requests = [reviewed(w, payload(loads[i], paths[i])) for i, w in enumerate(workers)]
        headers = [key() for _ in workers]

        def release(i):
            return submit(workers[i], requests[i], headers[i])

        responses = compete(*(lambda i=i: release(i) for i in range(3)))
        if same_box:
            assert sorted(r.status_code for r in responses) == [200, 409, 409]
        else:
            assert sorted(r.status_code for r in responses[:2]) == [200, 409]
            assert responses[2].status_code == 200
        success = {i for i, r in enumerate(responses) if r.status_code == 200}
        assert len(pages(client)) == len(success)
        for i in success:
            assert ok(release(i)) == ok(responses[i])
        held = {s for i in success for s in paths[i]}
        assert [s for s in slots if measurements(s)[2] == 0] == sorted(held)
        assert len(held) == (1 if same_box else 4) and slots[-1] not in held


def test_replacement_and_interrupted_placement(client, monkeypatch):
    """T10. Fail after the location change, before the database commit."""
    from fastapi import HTTPException
    from .. import physical_moves

    site, _, (a, b, taken, alternate) = setup_storage(client, count=4)
    box = placed(client, site, a)
    placed(client, site, taken)
    order = ok(submit(client, reviewed(client, payload([box], [b]))))
    path = f"{MOVES}/{order['id']}"
    picked = ok(act(client, order, "pick", [1]))
    issue = ok(act(client, picked, "report", [1], reason="Water damage"))
    assert act(client, issue, "replace", [1], destination=taken, reason="Occupied").status_code == 409
    assert measurements(b)[2] == 0
    changed = ok(act(client, issue, "replace", [1], destination=alternate, reason="Use dry shelf"))
    assert measurements(b)[2] == 1 and measurements(alternate)[2] == 0
    assert changed["revision"] == 2
    assert act(client, picked, "place", [1]).status_code == 409
    token = key()

    def interrupt(*args, **kwargs):
        raise HTTPException(503, detail="Interrupted confirmation")

    with monkeypatch.context() as patch:
        patch.setattr(physical_moves, "evidence", interrupt)
        assert act(client, changed, "place", [1], token).status_code == 503
    snapshot = ok(client.get(path))
    assert snapshot["counts"]["transit"] == 1 and snapshot["held"] == 1
    assert snapshot["version"] == changed["version"]
    assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] is None
    done = ok(act(client, changed, "place", [1], token))
    assert ok(act(client, changed, "place", [1], token)) == done
    assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] == alternate
    history = ok(client.get(path, params=dict(view="history")))["items"]
    assert [r["action"] for r in history].count("place") == 1


def test_separate_child_and_absent_member(client, aggregation):
    """T05. One box and a loose parent. Exclude the separate child from pickup."""
    from .test_site_transfer import ok as created

    root = aggregation["id"]
    children = [
        created(
            client.post(
                "/api/v1/aggregations",
                json=dict(parent_aggregation_id=root, aggregation_number=code, title=code),
            )
        )["id"]
        for code in ("INHERITS", "SEPARATE")
    ]
    present, absent = create_units(client, 2)
    role = manager(client)
    site, (a, b, d) = new_site(client, role, ["site", "shelf"], limit=10, count=3)
    box = placed(client, site, a)
    for k in [root, present, absent, *children]:
        _set_aggregation_acl(k, role, ACL)
    store(client, root, current_space_id=a, assigned_space_id=a)
    store(client, children[1], current_space_id=d, assigned_space_id=d)
    store(client, present, current_box_id=box["id"], assigned_box_id=box["id"])
    store(client, absent, current_space_id=d, assigned_box_id=box["id"])
    group = plan([root], b, boxes=[box], mode="relocate")
    group["items"].append(dict(kind="aggregation", id=present))
    order = ok(submit(client, reviewed(client, group)))
    assert order["count"] == 2
    path = f"{MOVES}/{order['id']}"
    lines = ok(client.get(path))["items"]
    assert {m["id"] for l in lines for m in l["members"] if m["carry"]} == {root, present}
    assert measurements(b) == (0, 0, 7)
    picked = ok(act(client, order, "pick", [1, 2]))
    assert ok(client.get(unit_path(absent)))["current_space_id"] == d
    ok(act(client, picked, "place", [1, 2]))
    assert measurements(b) == (2, 3, 7)
    for k, actual, home in [(absent, d, b), (children[1], d, d), (root, b, b), (present, b, b)]:
        item = ok(client.get(unit_path(k)))
        assert (item["current_space_id"], item["assigned_space_id"]) == (actual, home)


def test_distinct_site_templates_require_an_explicit_method(client):
    """T04. Never substitute an available slot for an incompatible relative path."""
    role = manager(client)
    source, src, (s,) = make_branch(client, role, "A", levels=["site", "room", "row", "slot"], orders=[1])
    dest, dst, (t,) = make_branch(client, role, "B", levels=["site", "room", "shelf", "slot"], orders=[1])
    box = placed(client, source, s)
    wrong = client.post(PREVIEW, json=proposal(src[1], dst[1], "relative"))
    assert wrong.status_code == 409 and "bulk_area_conflict" in wrong.text
    assert not pages(client)
    assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"] == s
    chosen = proposal(src[1], dst[1], "available")
    order = ok(submit(client, reviewed(client, chosen)))
    (line,) = ok(client.get(f"{MOVES}/{order['id']}"))["items"]
    assert (line["source"], line["destination"]) == (s, t)
    assert line["address"] == dest["code"] + "/Bro/Bsh/B1"
    picked = ok(act(client, order, "pick", [1]))
    ok(act(client, picked, "place", [1]))
    saved = ok(client.get(f"{BASE}/boxes/{box['id']}"))
    assert (saved["current_space_id"], saved["assigned_space_id"]) == (t, t)


def test_filters_and_printing_follow_the_current_revision(client, monkeypatch):
    """T11 to T13. A stale print must not issue the old instructions."""
    from datetime import datetime, timedelta, timezone
    from .. import physical_move_sheets as sheets

    site, _, (a, b) = setup_storage(client)
    box = placed(client, site, a)
    group = reviewed(client, payload([box], [b]))
    draft = ok(submit(client, group, release=False))
    path = f"{MOVES}/{draft['id']}"

    def print_trip(order):
        return client.post(
            path + "/picklist",
            headers=key(),
            json=dict(version=order["version"], revision=order["revision"], trip=1, zone="Asia/Dubai"),
        )

    assert print_trip(draft).status_code == 409
    released = ok(submit(client, group, order_id=draft["id"], version=draft["version"]))
    (row,) = pages(client)
    instant = datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))
    local = instant.astimezone(timezone(timedelta(hours=4))).isoformat()
    assert pages(client, start=local) == [row]
    assert not pages(client, end=local)
    assert not pages(client, start=(instant + timedelta(microseconds=1)).isoformat())
    assert client.get(MOVES, params={"start": "2027-01-01T00:00:00"}).status_code == 422

    def interrupt(data, settings, zone):
        ok(act(client, released, "pause"))
        return b"%PDF-1.7"

    monkeypatch.setattr(sheets, "render", interrupt)
    assert print_trip(released).status_code == 409
    paused = ok(client.get(path))
    assert paused["state"] == "paused" and not paused["issued"] and paused["held"] == 1
    assert print_trip(paused).status_code == 409
