"""Check direct lookup, paged results, and access to physical storage."""
import os
from uuid import UUID, uuid4

import psycopg

from .test_physical_placement import setup_storage, move_box, request_id
from .test_physical_space_foundation import BASE, sign_in_space_viewer


def find(client, text, **params):
    return client.get(BASE + "/find", params={"q": text, **params})


def test_find_spaces_and_boxes(client):
    one, role, (a,) = setup_storage(client, slots=False, count=1)
    two, _, (b,) = setup_storage(client, slots=False, count=1, role=role)
    path = f"{one['code']}/SH1"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""UPDATE spaces SET translations='{"ar":{"name":"رف الرسائل"}}' WHERE id=%s""", (a,))
    box = client.post(BASE + "/boxes", headers=request_id(),
                      json={"registering_role_id": role, "external_reference": "OUT%_19"}).json()
    assert find(client, box["code"].lower()).json()["direct"] == {"kind":"box", "id":box["id"]}
    assert find(client, "%_").json()["items"][0]["address"] is None
    assert move_box(client, box, current_space_id=a).status_code == 200
    matches = find(client, "sh1").json()
    assert matches["direct"] is None and matches["total"] == 3
    assert sorted(row["id"] for row in matches["items"] if row["kind"] == "space") == sorted([a,b])
    assert {row["address"] for row in matches["items"]} == {path, two["code"]+"/SH1"}
    assert find(client, "رف الرسائل").json()["items"][0]["id"] == a
    assert find(client, path.lower()).json()["direct"] == {"kind":"space", "id":a}
    for index, match in enumerate(matches["items"]):
        page = find(client, "sh1", limit=1, offset=index).json()
        assert page["items"] == [match] and page["has_more"] == (index < 2) and page["total"] == 3
    assert find(client, "sh1", offset=9).json()["total"] == 3
    # Exclude the box at the same address before the count and page limit.
    spaces = [item for item in matches["items"] if item["kind"] == "space"]
    for index, space in enumerate(spaces):
        page = find(client, "sh1", spaces_only=True, limit=1, offset=index).json()
        assert page["items"] == [{**space, "is_terminal": True}]
        assert page["total"] == 2 and page["has_more"] == (index == 0)
    assert find(client, "رف الرسائل", spaces_only=True).json()["items"][0]["address"] == path
    assert not find(client, one["code"], spaces_only=True).json()["items"][0]["is_terminal"]
    assert find(client, box["code"], spaces_only=True).json()["items"] == []
    assert find(client, "missing").json()["items"] == []
    space_label = client.post(f"{BASE}/labels/space/{a}").json()["payload"]
    box_label = client.post(f"{BASE}/labels/box/{box['id']}").json()["payload"]
    for label, kind, key in [(box_label, "box", box["id"]), (space_label, "space", a)]:
        assert find(client, label.lower()).json()["direct"] == {"kind":kind, "id":key}
    assert find(client, space_label, spaces_only=True).json()["items"][0]["address"] == path
    assert find(client, box_label, spaces_only=True).status_code == 404
    retire = client.post(f"{BASE}/labels/space/{a}/retire", json={"identifier":str(UUID(space_label.split("-")[2]))})
    assert retire.status_code == 200
    for label in (space_label, "W1-S-"+uuid4().hex, "W1-S-invalid",
                  client.post(BASE+"/labels/worker").json()["payload"]):
        reply = find(client, label)
        assert reply.status_code == 404 and reply.json()["detail"]["code"] == "scan_unavailable"
    assert find(client, client.post(f"{BASE}/labels/space/{a}").json()["payload"]).json()["direct"]["id"] == a


def test_finder_checks_scope_before_paging_or_opening_details(client):
    site, role, (shelf,) = setup_storage(client, slots=False, count=1)
    other, _, (hidden,) = setup_storage(client, slots=False, count=1, role=role)
    staged = client.post(BASE+"/boxes", headers=request_id(), json={"registering_role_id":role}).json()
    labels = [client.post(f"{BASE}/labels/{kind}/{key}").json()["payload"]
              for kind, key in [("space", hidden), ("box", staged["id"])]]
    viewer = sign_in_space_viewer(client)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES (%s,%s,'spaces.view')",
                   (site["id"],viewer))
    rows = find(client, "sh1", limit=1).json()
    assert rows["total"] == 1 and rows["items"][0]["id"] == shelf
    visible = find(client, "sh1", spaces_only=True, limit=1).json()
    assert visible["total"] == 1 and visible["items"][0]["id"] == shelf
    assert not visible["has_more"]
    assert find(client, other["code"], spaces_only=True).json()["total"] == 0
    for term in [staged["code"], other["code"]]:
        assert find(client, term).json()["items"] == []
    for label in labels:
        assert find(client, label).status_code == 404
        assert find(client, label, spaces_only=True).status_code == 404

    def addresses(ids):
        return client.get(BASE + "/addresses", params={"space_id": ids})

    assert addresses([shelf, hidden]).json()["items"] == [{"id": shelf, "address": site["code"] + "/SH1"}]
    assert addresses([hidden]).json()["items"] == []
    assert addresses([shelf] * 101).status_code == 422
    for invalid in (0, -2, 2**63):
        assert addresses([shelf, invalid]).status_code == 422
