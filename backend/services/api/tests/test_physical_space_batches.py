"""Check page capacity, inventory access and inherited changes on a disposable database."""
import hashlib
import json
import os
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row

from .. import physical_placement as placement
from .test_physical_bulk import ok
from .test_physical_placement import BASE, _set_aggregation_acl, move_box, register, setup_storage
from .test_physical_scanning import Work, label


def test_picker_counts_both_box_locations_and_each_claim_once(client, aggregation):
    site, role, (a, b, c) = setup_storage(client, count=3)
    box = ok(move_box(client, register(client, site), current_space_id=a, assigned_space_id=b))
    unit = aggregation["id"]
    _set_aggregation_acl(unit, role, {"aggregation.view", "aggregation.location.change"})
    path = f"/api/v1/aggregations/{unit}"
    ok(client.post(path + "/location", headers={"If-Match": str(ok(client.get(path))["version"])},
                   json=dict(current_box_id=box["id"], assigned_box_id=box["id"], reason="Pack")))

    def options(**params):
        return ok(client.get(BASE + "/placement-options", params=params))["items"]

    for side, selected in (("current", a), ("assigned", b)):
        rows = options(site_id=site["id"], side=side, aggregation_id=unit)
        assert [r["id"] for r in rows] == [a, b, c]
        assert [r["has_claim"] for r in rows] == [True, True, False]
        assert [r["available"] for r in rows] == [0, 0, 1]
        assert [r["slot_box"] for r in rows] == [box["code"] if i == selected else None for i in (a, b, c)]
    _set_aggregation_acl(unit, role, set())
    assert [r["available"] for r in options(site_code=site["code"])] == [None, None, 1]


def test_picker_agrees_with_storage_measures_for_loose_items(client, aggregation):
    site, role, (first, second) = setup_storage(client, slots=False)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    path = f"/api/v1/aggregations/{aggregation['id']}"
    ok(client.post(path + "/location", headers={"If-Match": str(ok(client.get(path))["version"])},
                   json=dict(current_space_id=first, assigned_space_id=first, reason="Store")))
    for limit in (None, 3):
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            db.execute("UPDATE space_sites SET terminal_limit=%s WHERE id=%s", (limit, site["id"]))
            expected = [db.execute("SELECT available FROM physical_space_measures(%s)", (i,)).fetchone()[0]
                        for i in (first, second)]
        assert expected == ([None, None] if limit is None else [2, 3])
        for offset in (0, 1):
            rows = ok(client.get(BASE + "/placement-options",
                                 params=dict(site_code=site["code"].lower(), limit=1, offset=offset)))
            assert rows["has_more"] == (offset == 0)
            assert rows["items"][0]["available"] == expected[offset]


def test_inventory_follows_each_location_path_through_nested_groups(client, aggregation):
    """Check both paths when a child overrides only one location."""
    base = "/api/v1/aggregations"
    root = aggregation["id"]
    members = [root]

    def child(parent, number):
        response = client.post(base, json=dict(parent_aggregation_id=parent, medium="mixed",
                                               aggregation_number=number, title=number))
        assert response.status_code == 201, response.text
        key = response.json()["id"]
        members.append(key)
        return key

    def place(key, **locations):
        path = f"{base}/{key}"
        version = ok(client.get(path))["version"]
        ok(client.post(path + "/location", headers={"If-Match": str(version)},
                       json=dict(reason="Confirm storage", **locations)))

    leaf = root
    for depth in range(5):
        leaf = child(leaf, f"DEPTH-{depth}")
    siblings = [child(root, f"SIDE-{index}") for index in range(5)]
    site, role, (first, second) = setup_storage(client, slots=False)
    for member in members:
        _set_aggregation_acl(member, role, {"aggregation.view", "aggregation.location.change"})
    place(root, current_space_id=first, assigned_space_id=first)
    place(leaf, assigned_space_id=second)
    for key in siblings:
        place(key, current_space_id=second)

    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        def claims(space):
            return set(db.execute(
                "SELECT aggregation_id, present, home FROM physical_space_claims(%s)", (space,)
            ).fetchall())

        assert claims(first) == {(root, True, True), (leaf, True, False)} | {
            (key, False, True) for key in siblings
        }
        assert claims(second) == {(leaf, False, True)} | {(key, True, False) for key in siblings}
    work = Work(client, site, "inventory", subtree=True)
    result = work.take(label(client, "space", site["id"])["payload"])
    assert result["unscanned"] == len(siblings) + 2


def test_inventory_rechecks_the_home_site_after_freeze(client):
    local, role, (here,) = setup_storage(client, count=1)
    other, _, (home,) = setup_storage(client, count=1, role=role)
    box = ok(move_box(client, register(client, other), assigned_space_id=home, current_space_id=here))
    space = label(client, "space", here)["payload"]
    work = Work(client, local, "inventory")
    assert work.take(space)["items"][0]["code"] == box["code"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        alternate = db.execute("""INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id)
            SELECT org_unit_id,'REMOTE-ADMIN','Remote manager',profile_id,security_level_id
            FROM roles WHERE id=%s RETURNING id""", (role,)).fetchone()[0]
        db.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES (1,%s)", (alternate,))
    grants = f"{BASE}/sites/{other['id']}/grants"
    assert client.put(f"{grants}/{alternate}/spaces.administer").status_code == 204
    for privilege in ("spaces.view", "spaces.administer"):
        assert client.delete(f"{grants}/{role}/{privilege}").status_code == 204
    # The user still has permission to move items at the published Site.
    assert ok(client.get(work.path))["items"][0]["code"] == box["code"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s
                      AND permission_code='aggregation.location.change'""", (other["id"], role))
    for result in (ok(client.get(work.path)), Work(client, local, "inventory").take(space)):
        assert result["limited"] and result["items"] == [] and result["unscanned"] == 0


def test_one_preview_query_keeps_the_complete_digest(client, aggregation):
    unit = aggregation["id"]
    path = f"/api/v1/aggregations/{unit}"
    child = client.post("/api/v1/aggregations", json=dict(
        parent_aggregation_id=unit, aggregation_number="REVIEW-CH", title="Child")).json()
    _, role, (destination,) = setup_storage(client, slots=False, count=1)
    _set_aggregation_acl(unit, role, {"aggregation.view", "aggregation.location.change"})
    proposal = {"current_space_id": destination}
    execute = psycopg.Connection.execute
    queries = []

    def capture(connection, statement, *args, **kwargs):
        if isinstance(statement, str) and statement.startswith(placement._IMPACT):
            queries.append(statement)
        return execute(connection, statement, *args, **kwargs)

    for allowed in (False, True):
        _set_aggregation_acl(child["id"], role, {"aggregation.view"} if allowed else set())
        queries.clear()
        with patch.object(psycopg.Connection, "execute", capture):
            result = ok(client.post(path + "/location-preview", json=proposal))
        assert len(queries) == 1
        assert result["affected_descendant_count"] == int(allowed)
        assert [r["entity_id"] for r in result["affected_descendants"]] == ([child["id"]] if allowed else [])
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as db:
            db.execute("SELECT set_config('app.user_id',user_id::text,true) FROM user_role_assignments WHERE role_id=%s", (role,))
            original, values, old, effective = placement.prepare_unit(db, unit, proposal, lock=False)
            digest = db.execute(placement._IMPACT + """SELECT md5(coalesce(string_agg(
                concat_ws('/',entity_type,entity_id,old_current,old_assigned,new_current,new_assigned,old_pending,new_pending,visible),
                ',' ORDER BY entity_type,entity_id),'')) AS value FROM impact""",
                placement.impact_args(unit, old, effective)).fetchone()["value"]
            data = [original["version"], values, old, effective, digest]
            assert result["review_token"] == hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
