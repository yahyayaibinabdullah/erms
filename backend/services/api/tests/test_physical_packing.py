"""Test access, review and atomic confirmation for the packing list."""

import os

import psycopg
import pytest

from .test_physical_placement import BASE, _set_aggregation_acl, move_box, register, request_id, setup_storage
from .test_physical_space_foundation import manager


def ok(response):
    assert response.is_success, response.text
    return response.json()


def create_child(client, parent):
    return ok(
        client.post(
            "/api/v1/aggregations",
            json=dict(
                parent_aggregation_id=parent["id"], aggregation_number="PACK-TWO", title="Transfer list"
            ),
        )
    )


def grant(parent, child, role):
    for unit in (parent, child):
        _set_aggregation_acl(unit["id"], role, {"aggregation.view", "aggregation.location.change"})


def selection(client, path, items):
    return dict(
        box_version=ok(client.get(path))["version"],
        items=[dict(id=item["id"], version=item["version"]) for item in items],
    )


@pytest.mark.parametrize("note", [None, "Prepare for transport", "تجهيز للنقل"])
def test_pack_optional_reason_and_retry(client, aggregation, note):
    child = create_child(client, aggregation)
    role = manager(client)
    assert role in {r["id"] for r in ok(client.get(BASE + "/setup-options/packing-roles"))["items"]}
    grant(aggregation, child, role)
    box = ok(client.post(BASE + "/boxes", json=dict(registering_role_id=role), headers=request_id()))
    path = f"{BASE}/boxes/{box['id']}"
    options = path + "/packing-options"
    rows = [ok(client.get(options, params=dict(offset=i, limit=1)))["items"][0] for i in range(2)]
    ids = sorted([aggregation["id"], child["id"]])
    assert sorted(r["id"] for r in rows) == ids
    assert ok(client.get(options, params={"q": "transFER"}))["items"][0]["id"] == child["id"]
    assert ok(client.get(options, params={"q": "pack-t"}))["total"] == 1
    assert ok(client.get(options, params={"q": "%"}))["total"] == 0
    assert ok(client.get(options, params={"classification_id": 1}))["items"][0]["id"] == aggregation["id"]
    assert ok(client.get(options, params={"parent_id": aggregation["id"]}))["total"] == 1
    for label in ("PACK-TWO", ok(client.post(f"{BASE}/labels/aggregation/{child['id']}"))["payload"]):
        assert ok(client.get(path + "/packing-item", params={"label": label}))["id"] == child["id"]
    payload = selection(client, path, rows)
    for items in ([], [payload["items"][0]] * 2):
        assert client.post(path + "/packing-preview", json={**payload, "items": items}).status_code == 422
    assert client.post(path + "/packing-preview", json={**payload, "mode": "home"}).status_code == 422
    preview = ok(client.post(path + "/packing-preview", json=payload))
    assert preview["count"] == 2 and preview["used"] == 0 and preview["affected_count"] == 0
    assert ok(client.get(path + "/members"))["total"] == 0
    payload["review_token"] = preview["review_token"]
    assert (
        client.post(path + "/pack", json={**payload, "reason": "  "}, headers=request_id()).status_code == 422
    )
    if note:
        payload["reason"] = note
    headers = request_id()
    receipt = ok(client.post(path + "/pack", json=payload, headers=headers))
    assert receipt["count"] == 2
    assert ok(client.post(path + "/pack", json=payload, headers=headers)) == receipt
    assert (
        client.post(path + "/pack", json={**payload, "reason": "Changed"}, headers=headers).status_code == 409
    )
    assert ok(client.get(path + "/members"))["packed_count"] == 2
    order = [r["id"] for r in reversed(rows)]
    for offset, key in enumerate(order):
        page = ok(client.get(path + "/members", params=dict(first=order, offset=offset, limit=1)))
        assert page["total"] == 2 and page["items"][0]["id"] == key
        assert "batch_order" not in page["items"][0]
    assert all(row["present"] for row in ok(client.get(options))["items"])
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert (
            db.execute(
                """SELECT id,current_box_id,current_space_id,assigned_box_id FROM aggregations
            WHERE id=ANY(%s) ORDER BY id""",
                (ids,),
            ).fetchall()
            == [(k, box["id"], None, None) for k in ids]
        )
        assert (
            db.execute(
                """SELECT entity_id,metadata->>'movement_reason' FROM event_history
            WHERE entity_type='aggregation' AND entity_id=ANY(%s) AND metadata ? 'movement_reason'
            ORDER BY entity_id""",
                (ids,),
            ).fetchall()
            == [(k, note) for k in ids]
        )
    _set_aggregation_acl(child["id"], role, set())
    visible = ok(client.get(path + "/members", params={"first": [child["id"]]}))
    assert visible["restricted"] and [r["id"] for r in visible["items"]] == [aggregation["id"]]


def test_pack_denied_stale_and_over_capacity(client, aggregation):
    child = create_child(client, aggregation)
    site, role, _ = setup_storage(client, slots=False, count=1)
    grant(aggregation, child, role)
    path = f"{BASE}/boxes/{register(client,site)['id']}"
    options = path + "/packing-options"
    rows = ok(client.get(options))["items"]
    payload = selection(client, path, rows)
    preview = ok(client.post(path + "/packing-preview", json=payload))
    save = dict(**payload, review_token=preview["review_token"], reason="Store together")
    _set_aggregation_acl(child["id"], role, set())
    assert ok(client.get(options))["total"] == 1
    assert client.get(path + "/packing-item", params={"label": "PACK-TWO"}).status_code == 404
    assert client.post(path + "/packing-preview", json=payload).status_code in (403, 404)
    assert client.post(path + "/pack", json=save, headers=request_id()).status_code in (403, 404)
    _set_aggregation_acl(child["id"], role, {"aggregation.view", "aggregation.location.change"})
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=3 WHERE id=%s", (site["id"],))
    assert client.post(path + "/pack", json=save, headers=request_id()).status_code == 409
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=1 WHERE id=%s", (site["id"],))
    assert client.post(path + "/packing-preview", json=payload).status_code == 409
    assert client.post(path + "/pack", json=save, headers=request_id()).status_code == 409
    assert ok(client.get(path + "/members"))["total"] == 0
    assert (
        client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/aggregation.location.change").status_code
        == 204
    )
    assert client.get(options).status_code == 404
    assert client.get(path + "/packing-item", params={"label": "PACK-TWO"}).status_code == 404
    assert client.post(path + "/packing-preview", json=payload).status_code == 404
    assert client.post(path + "/pack", json=save, headers=request_id()).status_code == 404


def test_pack_reserved_position_once(client, aggregation):
    site, role, (home,) = setup_storage(client, count=1)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    box = register(client, site)
    ok(move_box(client, box, current_space_id=home, assigned_space_id=home))
    path = f"{BASE}/boxes/{box['id']}"
    for mode, used in (("home", 0), ("move", 1)):
        rows = ok(client.get(path + "/packing-options", params=dict(mode=mode)))["items"]
        assert rows[0]["home"] == bool(used) and not rows[0]["present"]
        p = dict(**selection(client, path, rows), mode=mode)
        preview = ok(client.post(path + "/packing-preview", json=p))
        assert preview["used"] == used
        ok(
            client.post(
                path + "/pack",
                headers=request_id(),
                json=dict(**p, review_token=preview["review_token"], reason="Place in archive"),
            )
        )
    members = ok(client.get(path + "/members"))
    assert members["total"] == members["packed_count"] == 1 and members["items"][0]["home"]


def test_packing_rechecks_inherited_contents_and_records_one_move(client, aggregation):
    role = manager(client)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    box = ok(client.post(BASE + "/boxes", json=dict(registering_role_id=role), headers=request_id()))
    path = f"{BASE}/boxes/{box['id']}"
    row = next(item for item in ok(client.get(path + "/packing-options"))["items"]
               if item["id"] == aggregation["id"])
    payload = selection(client, path, [row])
    original = ok(client.post(path + "/packing-preview", json=payload))
    assert original["affected_count"] == 0
    # Another actor adds a child after the movement review.
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        child_id = db.execute("""INSERT INTO aggregations
            (aggregation_number,title,parent_aggregation_id,medium,owning_org_unit_id)
            SELECT 'PACK-NEW','New contents',id,medium,owning_org_unit_id FROM aggregations
            WHERE id=%s RETURNING id""", (aggregation["id"],)).fetchone()[0]
    child = {"id": child_id}
    grant(aggregation, child, role)
    stale = dict(payload, review_token=original["review_token"])
    assert client.post(path + "/pack", json=stale, headers=request_id()).status_code == 409
    assert ok(client.get(path + "/members"))["total"] == 0
    preview = ok(client.post(path + "/packing-preview", json=payload))
    assert preview["affected_count"] == 1 and preview["affected"][0]["entity_id"] == child["id"]
    payload["review_token"] = preview["review_token"]
    _set_aggregation_acl(child["id"], role, set())
    assert client.post(path + "/pack", json=payload, headers=request_id()).status_code == 403
    assert ok(client.get(path + "/members"))["total"] == 0
    grant(aggregation, child, role)
    assert ok(client.post(path + "/pack", json=payload, headers=request_id()))["count"] == 1
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        events = db.execute("""SELECT metadata->>'source_aggregation_id' FROM event_history
            WHERE entity_type='aggregation' AND entity_id=%s AND metadata ? 'source_aggregation_id'""",
            (child["id"],)).fetchall()
        assert events == [(str(aggregation["id"]),)]
