"""Check the three group placement methods with real Site permissions."""

from .test_physical_area import make_branch, placed, states, manager
from .test_physical_bulk import BASE, ok, reviewed, move_box, register, setup_storage, _set_aggregation_acl
from .test_physical_moves import submit

ALLOCATE = BASE + "/bulk/branch-allocations"


def rule(source, target):
    return dict(source_id=source, destination_id=target)


def mapping(row):
    return {k: row[k] for k in ("kind", "id", "destination_id")}


def test_plan_overlapping_branches_and_release_race(client):
    role = manager(client)
    site, _, a = make_branch(client, role, "A")
    dest, path, b = make_branch(client, role, "B")
    boxes = [placed(client, site, slot) for slot in a]
    selection = dict(source_id=site["id"], mode="move")
    data = ok(client.post(BASE + "/bulk/selection", json=selection))
    assert [r["branch"][-1]["id"] for r in data["items"]] == a
    assert all(r["branch"][0]["id"] == site["id"] for r in data["items"])
    url = f"{BASE}/nodes/{path[-1]}/recommendations?layout=true&limit=5"
    runs = ok(client.post(url, json=selection))
    assert [r["id"] for r in runs["layout"]] == b
    assert [r["ordered"] for r in runs["items"]] == [b]
    rules = [rule(a[0], dest["id"]), rule(a[1], path[-1]), rule(a[2], b[0])]
    group = dict(selection, branches=rules)
    rows = ok(client.post(ALLOCATE, json=group))["mappings"]
    assert sorted(r["destination_id"] for r in rows) == b
    assert rows[2]["destination_id"] == b[0]
    fixed = dict(mapping(rows[0]), destination_id=b[2])
    edits = ok(client.post(ALLOCATE, json=dict(group, mappings=[fixed])))["mappings"]
    assert [r["destination_id"] for r in edits] == [b[2], b[1], b[0]]
    assert states(client, boxes) == list(zip(a, a))
    request = dict(group, mappings=list(map(mapping, edits)), mapped_only=True)
    checked = reviewed(client, request)
    for invalid in [rules[:2], rules + [rule(site["id"], path[-1])]]:
        assert client.post(ALLOCATE, json=dict(group, branches=invalid)).status_code == 409
        assert client.post(BASE + "/bulk/preview", json=dict(request, branches=invalid)).status_code == 409
    tampered = dict(
        request, mappings=[fixed, mapping(edits[1]), dict(mapping(edits[2]), destination_id=b[2])]
    )
    assert client.post(BASE + "/bulk/preview", json=tampered).status_code == 409
    ok(move_box(client, register(client, dest), assigned_space_id=b[2]))
    assert client.post(ALLOCATE, json=dict(group, mappings=[fixed])).status_code == 409
    assert client.post(ALLOCATE, json=group).status_code == 409
    assert submit(client, checked).status_code == 409
    assert states(client, boxes) == list(zip(a, a))
    assert not ok(client.post(url, json=selection))["items"]
    assert (
        client.delete(f"{BASE}/sites/{dest['id']}/grants/{role}/aggregation.location.change").status_code
        == 204
    )
    assert client.post(ALLOCATE, json=group).status_code == 404
    assert client.post(url, json=selection).status_code == 404


def test_different_branches_never_spill_or_reuse_held_slots(client):
    role = manager(client)
    site, _, a = make_branch(client, role, "A")
    _, left, b = make_branch(client, role, "B", orders=(1,))
    _, right, other = make_branch(client, role, "C")
    boxes = [placed(client, site, k) for k in a]
    rules = [rule(a[0], left[-1]), rule(a[1], right[-1]), rule(a[2], right[-1])]
    group = dict(source_id=site["id"], mode="relocate", branches=rules)
    assert (
        client.post(
            ALLOCATE, json=dict(group, branches=[rules[0], rule(a[1], left[-1]), rules[2]])
        ).status_code
        == 409
    )
    rows = ok(client.post(ALLOCATE, json=group))["mappings"]
    assert [r["destination_id"] for r in rows] == [b[0], *other[:2]]
    checked = reviewed(client, dict(group, mapped_only=True, mappings=list(map(mapping, rows))))
    ok(submit(client, checked))
    assert states(client, boxes) == list(zip(a, a))
    assert client.post(ALLOCATE, json=group).status_code == 409
    alternative = dict(source_id=a[0], mode="move", branches=[rule(a[0], right[-1])])
    assert client.post(ALLOCATE, json=alternative).status_code == 409
    assert (
        client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/aggregation.location.change").status_code
        == 204
    )
    assert client.post(ALLOCATE, json=group).status_code == 404
    assert (
        client.post(BASE + "/bulk/selection", json=dict(source_id=site["id"], mode="move")).status_code == 404
    )


def test_range_layout_reservation_and_paging(client):
    role = manager(client)
    site, path, slots = make_branch(client, role, "A", orders=range(1, 54))
    placed(client, site, slots[0])
    ok(move_box(client, register(client, site), assigned_space_id=slots[2]))
    box = register(client, site)
    group = dict(mode="move", items=[dict(kind="box", id=box["id"])])
    url = f"{BASE}/nodes/{path[-1]}/recommendations?layout=true&limit=5"
    page = ok(client.post(url, json=group))
    assert [s["state"] for s in page["layout"][:3]] == ["occupied", "available", "reserved"]
    assert len(page["layout"]) == 40 and page["has_more"]
    assert [r["ordered"][0] for r in page["items"]] == [slots[1], *slots[3:7]]
    last = ok(client.post(url + "&offset=50", json=group))
    assert not last["has_more"] and last["items"][0]["ordered"] == [slots[-1]]


def test_hide_restricted_slot_contents(client, aggregation):
    site, role, slots = setup_storage(client, count=3)
    old = ok(move_box(client, register(client, site), current_space_id=slots[0]))
    key = aggregation["id"]
    _set_aggregation_acl(key, role, {"aggregation.view", "aggregation.location.change"})
    url = f"/api/v1/aggregations/{key}"
    ok(
        client.post(
            url + "/location",
            json={"current_box_id": old["id"], "reason": "Pack"},
            headers={"If-Match": str(ok(client.get(url))["version"])},
        )
    )
    _set_aggregation_acl(key, role, set())
    box = register(client, site)
    group = dict(mode="move", items=[dict(kind="box", id=box["id"])])
    page = ok(client.post(f"{BASE}/nodes/{site['id']}/recommendations?layout=true", json=group))
    assert [r["state"] for r in page["layout"]] == ["unknown", "available", "available"]
    assert [r["targets"] for r in page["items"]] == [[slots[1]], [slots[2]]]
