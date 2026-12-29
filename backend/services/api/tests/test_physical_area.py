"""Check the terminal locations for area placement through the bulk API."""

import os

import psycopg
import pytest

from .test_physical_bulk import BASE, commit, key, move_box, ok, register, reviewed, setup_storage
from .test_physical_space_foundation import manager, site_payload

LEVELS = ["site", "building", "floor", "room", "bay", "row", "shelf", "slot"]
PREVIEW = BASE + "/bulk/preview"


def make_branch(client, role, prefix, *, orders=(1, 2, 3), levels=LEVELS, limit=None):
    body = dict(site_payload(role), levels=levels)
    site = client.post(BASE + "/sites", json=body).json()
    path = [site["id"]]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:

        def add(kind, code, order):
            return db.execute(
                """INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
                VALUES (%s,%s,%s,%s,%s,%s,1) RETURNING id""",
                (site["hierarchy_id"], path[-1], kind, prefix + code, kind, order),
            ).fetchone()[0]

        for level in levels[1:-1]:
            path.append(add(level, level[:2], 1))
        leaves = [add(levels[-1], str(i), n) for i, n in enumerate(orders, 1)]
        if limit:
            db.execute("UPDATE space_sites SET terminal_limit=%s WHERE id=%s", (limit, site["id"]))
    version = ok(client.get(f"{BASE}/nodes/{site['id']}"))["version"]
    ok(client.post(f"{BASE}/sites/{site['id']}/publish", headers={"If-Match": str(version)}))
    return site, path, leaves


def proposal(source, destination, strategy="relative", mode="relocate"):
    return dict(
        source_id=source,
        mode=mode,
        physical_confirmed=True,
        placement=dict(strategy=strategy, destination_id=destination),
    )


def placed(client, site, slot):
    return ok(move_box(client, register(client, site), current_space_id=slot, assigned_space_id=slot))


def states(client, boxes):
    return [
        (row["current_space_id"], row["assigned_space_id"])
        for row in (ok(client.get(f"{BASE}/boxes/{box['id']}")) for box in boxes)
    ]


def test_all_levels_preserve_order_or_use_gaps(client):
    role = manager(client)
    site, source, a = make_branch(client, role, "A")
    dest, target, b = make_branch(client, role, "Z", orders=(3, 2, 1, 4))
    boxes = [placed(client, site, a[i]) for i in (1, 2)]
    blocked = ok(move_box(client, register(client, dest), assigned_space_id=b[3]))
    assert blocked["assigned_space_id"] == b[3]
    for start, end in zip(source, target, strict=True):
        for strategy, expected in [("relative", [b[1], b[0]]), ("available", [b[2], b[1]])]:
            data = proposal(start, end, strategy)
            result = ok(client.post(PREVIEW, json=data))
            assert [r["after"]["current_space_id"] for r in result["items"]] == expected
            assert [r["after"]["assigned_space_id"] for r in result["items"]] == expected
            assert states(client, boxes) == [(a[1], a[1]), (a[2], a[2])]
    data = reviewed(client, proposal(source[4], target[4]))
    assert commit(client, {**data, "physical_confirmed": False}).status_code == 409
    headers = key()
    assert ok(commit(client, data, headers)) == ok(commit(client, data, headers))
    assert states(client, boxes) == [(b[1], b[1]), (b[0], b[0])]
    ok(commit(client, reviewed(client, proposal(target[5], source[5], "available", "move"))))
    assert states(client, boxes) == [(a[0], b[1]), (a[1], b[0])]


def test_reserved_gap_shortage_and_stale_review(client):
    site, role, a = setup_storage(client)
    dest, _, b = setup_storage(client, role=role, count=4)
    boxes = [placed(client, site, slot) for slot in a]
    ok(move_box(client, register(client, dest), assigned_space_id=b[1]))
    data = proposal(site["id"], dest["id"])
    assert client.post(PREVIEW, json=data).status_code == 409
    data["placement"]["strategy"] = "available"
    plan = ok(client.post(PREVIEW, json=data))
    assert [r["after"]["current_space_id"] for r in plan["items"]] == [b[0], b[2]]
    placed(client, dest, b[0])
    assert commit(client, dict(data, review_token=plan["review_token"])).status_code == 409
    assert states(client, boxes) == [(s, s) for s in a]
    placed(client, dest, b[3])
    response = client.post(PREVIEW, json=data)
    assert response.status_code == 409 and "bulk_no_plan" in response.text
    assert states(client, boxes) == [(s, s) for s in a]


@pytest.mark.parametrize("orders", [(2,), (1, 1)])
def test_missing_or_ambiguous_positions_do_not_substitute(client, orders):
    role = manager(client)
    site, source, a = make_branch(client, role, "A")
    _, target, _ = make_branch(client, role, "Z", orders=orders)
    placed(client, site, a[0])
    response = client.post(PREVIEW, json=proposal(source[4], target[4]))
    assert response.status_code == 409 and "bulk_position_conflict" in response.text
    response = client.post(PREVIEW, json=proposal(source[4], target[5]))
    assert response.status_code == 409 and "bulk_area_conflict" in response.text
    ok(client.post(PREVIEW, json=proposal(source[4], target[5], "available")))


def test_area_permissions_and_no_mixed_plan(client):
    site, role, a = setup_storage(client)
    dest, _, b = setup_storage(client, role=role)
    box = placed(client, site, a[0])
    data = proposal(site["id"], dest["id"], mode="home")
    explicit = dict(kind="box", id=box["id"], destination_id=b[1])
    for extra in (
        dict(mappings=[explicit]),
        dict(branches=[dict(source_id=a[0], destination_id=b[0])]),
        dict(recommendation_scope=dest["id"]),
        dict(items=[dict(kind="box", id=box["id"])]),
    ):
        assert client.post(PREVIEW, json=dict(data, **extra)).status_code == 422
    relative = reviewed(client, data)
    available = reviewed(client, proposal(site["id"], dest["id"], "available"))
    assert (
        client.delete(f"{BASE}/sites/{dest['id']}/grants/{role}/aggregation.location.change").status_code
        == 204
    )
    for plan in (relative, available):
        assert commit(client, plan).status_code == 404
        assert client.post(PREVIEW, json=plan).status_code == 404
    assert states(client, [box]) == [(a[0], a[0])]


def test_loose_items_on_terminal_shelves(client, aggregation):
    from .test_physical_placement import _set_aggregation_acl

    role = manager(client)
    _, branch, shelves = make_branch(client, role, "A", levels=["site", "room", "shelf"], limit=1)
    unit = aggregation["id"]
    _set_aggregation_acl(unit, role, {"aggregation.view", "aggregation.location.change"})
    data = dict(
        mode="move",
        items=[dict(kind="aggregation", id=unit)],
        placement=dict(strategy="available", destination_id=branch[-1]),
    )
    ok(commit(client, reviewed(client, data)))
    assert ok(client.get(f"/api/v1/aggregations/{unit}"))["current_space_id"] == shelves[0]
    target, _, _ = setup_storage(client, role=role)
    data["placement"]["destination_id"] = target["id"]
    response = client.post(PREVIEW, json=data)
    assert response.status_code == 409 and "usage_conflict" in response.text


def test_two_shelves_need_an_alternate_arrangement(client):
    from psycopg.rows import dict_row

    from backend.services.api.physical_area import available

    role = manager(client)
    _, branch, shelves = make_branch(
        client, role, "S", levels=["site", "room", "shelf"], orders=(1, 2), limit=7
    )
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as c:
        c.execute(
            "SELECT set_config('app.user_id',(SELECT user_id::text FROM user_role_assignments WHERE role_id=%s LIMIT 1),true)",
            (role,),
        )
        c.execute("SET LOCAL statement_timeout = '4s'")
        demand = [dict(ord=i, load=n, ceiling=0) for i, n in enumerate((3, 3, 2, 2, 2, 2))]
        rows = available(c, branch[-1], "shelf", demand)
        assert len(rows) == len(demand)
        for shelf in shelves:
            assert sum(demand[r["ord"]]["load"] for r in rows if r["id"] == shelf) == 7
        fragmented = [dict(ord=i, load=4, ceiling=0) for i in range(3)]
        assert not available(c, branch[-1], "shelf", fragmented)
        assert c.execute("SHOW statement_timeout").fetchone()["statement_timeout"] == "4s"


def test_competing_area_confirmations_do_not_split_the_group(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    origin, role, a = setup_storage(client, count=4)
    dest, _, b = setup_storage(client, role=role, count=2)
    groups = [[placed(client, origin, slot) for slot in a[start : start + 2]] for start in (0, 2)]
    plans = [
        reviewed(
            client,
            dict(
                mode="move",
                items=[dict(kind="box", id=box["id"]) for box in group],
                placement=dict(strategy="available", destination_id=dest["id"]),
            ),
        )
        for group in groups
    ]
    gate = Barrier(2)

    def submit(index):
        gate.wait(timeout=10)
        return commit(client, plans[index])

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit, range(2)))
    assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
    for index, result in enumerate(results):
        before = a[2 * index : 2 * index + 2]
        assert states(client, groups[index]) == list(zip(b if result.status_code == 200 else before, before))


def test_both_origins_and_unknown_capacity(client):
    site, role, a = setup_storage(client)
    dest, _, _ = setup_storage(client, role=role)
    box = ok(move_box(client, register(client, site), current_space_id=a[0], assigned_space_id=a[1]))
    data = proposal(site["id"], dest["id"])
    response = client.post(PREVIEW, json=dict(data, match="both"))
    assert response.status_code == 409 and "bulk_position_conflict" in response.text
    unknown, _, _ = setup_storage(client, role=role, slots=False)
    response = client.post(PREVIEW, json=proposal(site["id"], unknown["id"], "available"))
    assert response.status_code == 409 and "bulk_no_plan" in response.text
    assert states(client, [box]) == [(a[0], a[1])]
