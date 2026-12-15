"""Verify Site creation, access, and the fixed space identities."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest

from backend.services.api.tests.test_global_privilege_enforcement import _account
from backend.services.api.tests.test_phase7_mutation_authorization import (
    _grant_principal, _login_as_phase7, _set_aggregation_acl,
)


BASE = "/api/v1/physical-spaces"
PERMISSIONS = {
    "spaces.view", "spaces.administer", "aggregation.location.change",
    "physical_requests.manage", "physical_requests.approve",
    "physical_requests.fulfil", "physical_requests.view_all",
}


def site_payload(role_id):
    return {
        "levels": ["site", "room", "shelf"],
        "code": f"ST{uuid4().hex[:10]}", "name": "Central Archives", "security_level_id": 1,
        "storage_order": 1, "creating_role_id": role_id, "address": "Main Street",
        "telephone": "+971 01 234 5678", "contact_user_id": 1, "box_usage": "optional",
    }


def sign_in_space_viewer(client):
    _, _, role = _account(client, privileges=("spaces.view",))
    client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]
    return role


def manager(client):
    _, role_id = _grant_principal(PERMISSIONS | {"aggregation.view", "physical_requests.create"})
    _login_as_phase7(client)
    return role_id


@pytest.mark.parametrize("use_confirmation", [True, False])
def test_site_creation_event_identifiers_match_global_history(client, use_confirmation):
    _, role = _grant_principal(PERMISSIONS | {"audit.view"})
    _login_as_phase7(client)
    headers = {"X-Request-ID": str(uuid4()), "X-Correlation-ID": str(uuid4())}
    if use_confirmation:
        headers["Idempotency-Key"] = str(uuid4())
    result = client.post(BASE+"/sites", json=site_payload(role), headers=headers)
    assert result.status_code == 201, result.text
    site_id = result.json()["id"]
    history_url = f"{BASE}/nodes/{site_id}/history"
    correlation = headers.get("Idempotency-Key", headers["X-Correlation-ID"])
    events = client.get(history_url).json()["items"]
    assert {e["entity_type"] for e in events} == {"space_hierarchy","space","space_site","space_site_grant"}
    assert sum(e["entity_type"]=="space_site_grant" for e in events) == len(PERMISSIONS)
    assert {e["request_id"] for e in events} == {headers["X-Request-ID"]}
    assert {e["correlation_id"] for e in events} == {correlation}
    transactions = {e["transaction_id"] for e in events}
    assert len(transactions) == 1 and all(transactions)
    global_result = client.get("/api/v1/event-history", params={"correlation_id":correlation})
    assert global_result.status_code == 200, global_result.text
    by_id = {e["id"]: e for e in global_result.json()}
    for event in events:
        assert all(by_id[event["id"]][k] == event[k] for k in ("request_id","correlation_id","transaction_id"))
    first = client.get(history_url,params={"limit":2}).json()
    second = client.get(history_url,params={"limit":2,"offset":2}).json()
    assert first["items"]+second["items"] == events[:4]


def test_fixed_spaces_and_catalogues(client):
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute(
            "SELECT id,space_type,site_id FROM spaces WHERE id<0 ORDER BY id"
        ).fetchall() == [(-3, "outside", None), (-2, "missing", None)]
        assert {r[0] for r in db.execute("SELECT code FROM space_site_permissions")} == PERMISSIONS
        actual = db.execute("""SELECT p.code FROM profiles profile JOIN profile_privileges pp
            ON pp.profile_id=profile.id JOIN privileges p ON p.id=pp.privilege_id
            WHERE profile.code='SPACE_MANAGER'""").fetchall()
        assert {r[0] for r in actual} == PERMISSIONS | {"aggregation.view", "physical_requests.create"}
        for stmt in ("UPDATE spaces SET name='Other' WHERE id=-3", "DELETE FROM spaces WHERE id=-2",
                     "TRUNCATE spaces CASCADE"):
            with pytest.raises(psycopg.IntegrityError), db.transaction():
                db.execute(stmt)
    assert client.get(f"{BASE}/nodes/-2").status_code == 404
    assert client.get(f"{BASE}/nodes/-3").status_code == 404


def test_create_site_grants_and_draft_scope(client):
    assert client.post(BASE + "/sites", json=site_payload(1)).status_code == 201
    viewer_role = sign_in_space_viewer(client)
    assert client.post(BASE + "/sites", json=site_payload(viewer_role)).status_code == 403
    body = site_payload(1)
    role_id = manager(client)
    assert client.post(BASE + "/sites", json=body).status_code == 403
    body["creating_role_id"] = role_id
    headers = {"Idempotency-Key": str(uuid4())}
    reply = client.post(BASE + "/sites", json=body, headers=headers)
    assert reply.status_code == 201, reply.text
    site = reply.json()
    assert client.post(BASE+"/sites", json=body, headers=headers).json()["id"] == site["id"]
    assert client.post(BASE+"/sites", json={**body,"name":"Another Site"}, headers=headers).status_code == 409
    assert site["full_address"] == body["code"]
    assert site["publication"] == "draft"
    assert {k: site["site_settings"][k] for k in ("loan_days", "reminder_days_before",
            "overdue_reminder_days", "escalation_days")} == {
        "loan_days": 4, "reminder_days_before": [3, 1, 0], "overdue_reminder_days": 1, "escalation_days": 7,
    }
    sid = site["id"]
    grants = f"{BASE}/sites/{sid}/grants"
    assert {v["permission_code"] for v in client.get(grants).json()["items"]} == PERMISSIONS
    assert [r["id"] for r in client.get(BASE+"/nodes").json()["items"]] == [sid]
    assert client.get(BASE+f"/nodes/{sid}").status_code == 200
    assert client.delete(grants+f"/{role_id}/spaces.administer").status_code in (409, 422)
    assert client.put(grants+"/1/spaces.view").status_code == 204
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        before = db.execute("SELECT count(*) FROM event_history WHERE entity_type='space_site_grant' AND after_state->>'site_id'=%s", (str(sid),)).fetchone()[0]
    assert client.put(grants+"/1/spaces.view").status_code == 204
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("SELECT count(*) FROM event_history WHERE entity_type='space_site_grant' AND after_state->>'site_id'=%s", (str(sid),)).fetchone()[0] == before
        db.execute("SELECT set_config('app.user_id','1',true)")
        assert db.execute("SELECT current_user_can_view_event_resource('space',%s,NULL, jsonb_build_object('site_id',%s::bigint))", (sid,sid)).fetchone() == (False,)
    assert client.delete(grants+"/1/spaces.view").status_code == 204
    assert client.put(grants+"/1/spaces.administer").status_code == 204
    assert client.delete(grants+f"/{role_id}/spaces.administer").status_code == 204
    assert client.get(BASE+f"/nodes/{sid}").status_code == 404
    assert client.get(grants).status_code == 404
    assert client.put(grants+f"/{role_id}/spaces.administer").status_code == 404
    assert client.delete(grants+"/1/spaces.administer").status_code == 404


def test_site_structure_and_creation_rollback(client):
    role_id = manager(client)
    body = site_payload(role_id)
    body["levels"] = ["site", "shelf", "room"]
    assert client.post(BASE+"/sites", json=body).status_code == 422
    body["levels"] = ["site", "room", "slot"]
    body["box_usage"] = "not_used"
    assert client.post(BASE+"/sites", json=body).status_code == 422
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("SELECT id FROM spaces WHERE code=%s", (body["code"],)).fetchone() is None
    body["box_usage"] = "required"
    site = client.post(BASE+"/sites", json=body).json()
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        add = """INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
                 VALUES (%s,%s,%s,%s,'Space',1,1) RETURNING id"""
        with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
            db.execute(add,(site["hierarchy_id"],site["id"],"slot","SL01"))
        room = db.execute(add,(site["hierarchy_id"],site["id"],"room","RM01")).fetchone()[0]
        slot = db.execute(add,(site["hierarchy_id"],room,"slot","SL01")).fetchone()[0]
        assert db.execute("SELECT space_full_address(%s)",(slot,)).fetchone()[0] == body["code"] + "/RM01/SL01"
        with pytest.raises(psycopg.errors.UniqueViolation), db.transaction():
            db.execute(add, (site["hierarchy_id"],site["id"],"room","rm01"))
        with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
            db.execute("UPDATE space_hierarchies SET levels=ARRAY['site','slot'] WHERE id=%s", (site["hierarchy_id"],))
        db.execute("DELETE FROM spaces WHERE id=%s", (slot,))
        before = db.execute("SELECT before_state->>'full_address' FROM event_history WHERE entity_type='space' AND entity_id=%s AND operation='DELETE'", (slot,)).fetchone()[0]
        assert before == body["code"] + "/RM01/SL01"


def test_location_routes_deny_view_only_access(client, aggregation):
    _, role = _grant_principal({"aggregation.view"})
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view"})
    _login_as_phase7(client)
    path = f"/api/v1/aggregations/{aggregation['id']}"
    assert client.get(path).status_code == 200
    assert client.post(path+"/location-preview", json={"current_space_id":-2}).status_code == 403
    assert client.post(path+"/location", json={"current_space_id":-2,"reason":"Move"},
                       headers={"If-Match":str(aggregation["version"])}).status_code == 403


def test_location_requires_use_of_the_aggregation_type(client, aggregation):
    permissions = {"aggregation.view", "aggregation.location.change"}
    _, role = _grant_principal(permissions)
    path = f"/api/v1/aggregations/{aggregation['id']}"
    kind = client.post("/api/v1/aggregation-types", json={"name": "Archive file"}).json()
    typed = client.patch(path, headers={"If-Match": str(aggregation["version"])},
                         json={"type_id": kind["id"]})
    assert typed.status_code == 200, typed.text
    grant = client.put(f"/api/v1/aggregation-types/{kind['id']}/role-grants",
                       headers={"If-Match": str(kind["version"])},
                       json={"see_role_ids": [role], "use_role_ids": []})
    assert grant.status_code == 200, grant.text
    _set_aggregation_acl(aggregation["id"], role, permissions)
    _login_as_phase7(client)
    assert client.get(path).status_code == 200
    assert client.post(path+"/location-preview", json={"current_space_id":-2}).status_code == 403
    assert client.post(path+"/location", json={"current_space_id":-2,"reason":"File the item"},
                       headers={"If-Match":str(typed.json()["version"])}).status_code == 403


def test_failed_audit_rolls_back_creation(client):
    role_id = manager(client)
    body = site_payload(role_id)
    key = str(uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""CREATE FUNCTION test_reject_space_event() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'Audit unavailable' USING ERRCODE='23514'; END $$""")
        db.execute("""CREATE TRIGGER test_reject_space_event BEFORE INSERT ON event_history
            FOR EACH ROW WHEN (NEW.entity_type='space_site_grant')
            EXECUTE FUNCTION test_reject_space_event()""")
    try:
        result = client.post(BASE + "/sites", json=body, headers={"Idempotency-Key":key})
        assert result.status_code == 422, result.text
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            assert db.execute("SELECT id FROM spaces WHERE code=%s", (body["code"],)).fetchone() is None
            assert db.execute("SELECT id FROM event_history WHERE correlation_id=%s", (key,)).fetchone() is None
            assert db.execute("SELECT command_id FROM space_command_receipts WHERE command_id=%s", (key,)).fetchone() is None
    finally:
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            db.execute("DROP TRIGGER test_reject_space_event ON event_history")
            db.execute("DROP FUNCTION test_reject_space_event()")
    assert client.post(BASE + "/sites", json=body, headers={"Idempotency-Key":key}).status_code == 201


def test_simultaneous_removal_preserves_one_site_administrator(client):
    role_id = manager(client)
    sid = client.post(BASE + "/sites", json=site_payload(role_id)).json()["id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER')
                      WHERE id=1""")
    assert client.put(f"{BASE}/sites/{sid}/grants/1/spaces.administer").status_code == 204
    ready = Barrier(2)

    def revoke(role):
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            ready.wait(timeout=10)
            try:
                db.execute("""DELETE FROM space_site_grants
                    WHERE site_id=%s AND role_id=%s AND permission_code='spaces.administer'""",
                           (sid, role))
                db.commit()
                return True
            except psycopg.errors.CheckViolation:
                db.rollback()
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(revoke, (1, role_id))) == [False, True]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("""SELECT count(*) FROM space_site_grants
            WHERE site_id=%s AND permission_code='spaces.administer'""",(sid,)).fetchone() == (1,)


def test_loan_and_notification_settings_belong_to_each_site(client):
    role_id = manager(client)
    ordinary = client.post(BASE+"/sites", json=site_payload(role_id)).json()
    special = site_payload(role_id)
    special.update(loan_days=10, reminder_days_before=[5, 2, 0],
                   overdue_reminder_days=2, escalation_days=14)
    result = client.post(BASE+"/sites", json=special)
    assert result.status_code == 201, result.text
    for site, expected in ((ordinary, (4, [3, 1, 0], 1, 7)), (result.json(), (10, [5, 2, 0], 2, 14))):
        settings = client.get(f"{BASE}/nodes/{site['id']}").json()["site_settings"]
        assert (settings["loan_days"], settings["reminder_days_before"],
                settings["overdue_reminder_days"], settings["escalation_days"]) == expected
    site = result.json()
    fields = {key: site[key] for key in ("code","name","security_level_id","storage_order")}
    fields["site_settings"] = {key:special[key] for key in ("address","telephone","contact_user_id","box_usage")}
    fields["site_settings"]["loan_days"] = 12
    path = f"{BASE}/nodes/{site['id']}"
    version = {"If-Match":str(site["version"])}
    updated = client.put(path, json=fields, headers=version)
    assert updated.status_code == 200, updated.text
    settings = updated.json()["site_settings"]
    assert (settings["loan_days"],settings["reminder_days_before"],settings["escalation_days"]) == (12,[5,2,0],14)
    assert client.put(path, json=fields, headers=version).status_code == 412
    assert client.get(f"{BASE}/nodes/{ordinary['id']}").json()["site_settings"]["loan_days"] == 4


def test_manual_space_edits_and_scope(client):
    role_id = manager(client)
    site = client.post(BASE+"/sites", json=site_payload(role_id)).json()
    root = f"{BASE}/nodes/{site['id']}"
    fields = {"code":"RM01","name":"East room","security_level_id":1,"storage_order":1}
    version = {"If-Match":"1"}
    child = client.post(root+"/children", json=fields, headers=version)
    assert child.status_code == 201, child.text
    assert child.json()["space_type"] == "room"
    path = f"{BASE}/nodes/{child.json()['id']}"
    assert client.delete(root,headers=version).status_code == 409
    changed = client.put(path, json={**fields,"name":"West room"}, headers=version)
    assert changed.status_code == 200 and changed.json()["name"] == "West room"
    assert client.put(path, json=fields, headers=version).status_code == 412
    assert client.delete(path, headers={"If-Match":str(changed.json()["version"])}).status_code == 204
    for sid in (-2,-3):
        system = f"{BASE}/nodes/{sid}"
        assert client.post(system+"/children", headers=version, json=fields).status_code == 404
        assert client.put(system, headers=version, json=fields).status_code == 404
        assert client.delete(system, headers=version).status_code == 404
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1")
    grants = f"{BASE}/sites/{site['id']}/grants"
    assert client.put(grants+"/1/spaces.administer").status_code == 204
    assert client.delete(grants+f"/{role_id}/spaces.administer").status_code == 204
    assert client.post(root+"/children", json=fields, headers=version).status_code == 404
    assert client.put(root, json=fields, headers=version).status_code == 404
    assert client.delete(root, headers=version).status_code == 404


def test_edit_site_grants_by_role(client):
    other = client.post(BASE+"/sites",json=site_payload(1)).json()
    role = manager(client)
    other_grants = f"{BASE}/sites/{other['id']}/grants"
    assert client.get(other_grants,params={"by_role":True}).status_code==404
    assert client.patch(other_grants,json=[]).status_code==404
    site = client.post(BASE+"/sites",json=site_payload(role)).json()
    path = f"{BASE}/sites/{site['id']}/grants"
    existing = client.get(path,params={"by_role": True}).json()["items"]
    assert len(existing)==1 and existing[0]["role_id"]==role
    assert set(existing[0]["permissions"])==PERMISSIONS
    grant = {"role_id":1,"previous":[],"permissions":["spaces.view"]}
    remove = {"role_id":role,"previous":sorted(PERMISSIONS),"permissions":[]}
    assert client.patch(path,json=[grant,remove]).status_code==409
    assert client.get(path,params={"by_role":True,"role_id":1}).json()["items"]==[]
    assert client.patch(path,json=[grant]).status_code==204
    assert client.patch(path,json=[grant]).status_code==409
    pages = [client.get(path,params={"by_role":True,"limit":1,"offset":i}).json() for i in (0,1)]
    assert [p["items"][0]["role_id"] for p in pages]==sorted([1,role])
    assert [p["has_more"] for p in pages]==[True,False]
    assert client.patch(path,json=[dict(role_id=1,previous=["spaces.view"],permissions=[])]).status_code==204
    history_path = f"{BASE}/nodes/{site['id']}/history"
    history = client.get(history_path).json()["items"]
    first = client.get(history_path,params={"limit":5}).json()
    second = client.get(history_path,params={"limit":5,"offset":5}).json()
    assert first["total"]==second["total"]==len(history)
    assert first["items"]+second["items"]==history[:10]
    event = next(e for e in history if e["operation"]=="DELETE" and e["entity_type"]=="space_site_grant")
    assert event["role_name"] and event["source"] and event["entity_id"]
    # This caller can view spaces but has no administration grant at this Site.
    sign_in_space_viewer(client)
    assert client.get(path,params={"by_role":True}).status_code==404
    assert client.patch(path,json=[grant]).status_code==404
