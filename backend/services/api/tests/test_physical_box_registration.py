"""Verify box registration before the first placement."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import psycopg
import pytest

from .test_physical_space_foundation import BASE, site_payload
from .test_space_setup import setup_site


def headers(key=None):
    return {"Idempotency-Key": str(key or uuid4())}


def test_registration_is_scoped_and_is_not_a_placement(client):
    site, role = setup_site(client, ["site", "slot"])
    sid = site["id"]
    path = f"{BASE}/sites/{sid}/boxes"
    node = f"{BASE}/nodes/{sid}"
    assert client.get(path).json() == {"items": [], "has_more": False}
    assert client.post(path).status_code == 422
    confirmation = headers()
    response = client.post(path, headers=confirmation)
    assert response.status_code == 201, response.text
    box = response.json()
    assert box["site_id"] == sid and box["code"] == f"BX{box['id']:06d}"
    assert box["current_space_id"] is None and box["assigned_space_id"] is None
    assert UUID(box["scan_id"]) and box["date_created"]
    assert client.post(path, headers=confirmation).json() == box
    detail = client.get(node).json()
    assert detail["slot_count"] == detail["terminal_count"] == 0 and not detail["has_children"]
    assert client.get(path).json() == {"items": [box], "has_more": False}
    blocked = client.delete(node, headers={"If-Match": str(detail["version"])})
    assert blocked.status_code == 409 and blocked.json()["detail"]["message_key"] == "spaces.ui.site_has_boxes"
    events = [e for e in client.get(node+"/history").json()["items"] if e["entity_type"]=="physical_box"]
    assert len(events) == 1 and events[0]["operation"] == "CREATE"
    assert events[0]["after_state"]["site_address"] == site["full_address"] and events[0]["address"] is None
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
            SELECT r.profile_id,p.id FROM roles r CROSS JOIN privileges p WHERE r.id=%s AND p.code='audit.view'""",(role,))
    audit = "/api/v1/event-history"
    filters = {"entity_type": "physical_box", "entity_id": box["id"]}
    response = client.get(audit, params=filters)
    assert response.status_code == 200, response.text
    assert [e["id"] for e in response.json()] == [events[0]["id"]]
    other = client.post(BASE+"/sites", json=site_payload(role)).json()["id"]
    other_path = f"{BASE}/sites/{other}/boxes"
    assert client.get(other_path).json()["items"] == []
    assert client.post(other_path, headers=confirmation).status_code == 409
    assert client.post(f"{BASE}/sites/-2/boxes", headers=headers()).status_code == 404
    grants = f"{BASE}/sites/{sid}/grants"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1")
    assert client.put(grants+"/1/spaces.administer").status_code == 204
    assert client.delete(grants+f"/{role}/spaces.administer").status_code == 204
    assert client.get(path).status_code == 404
    assert client.post(path, headers=confirmation).status_code == 404
    assert client.get(path+f"/{box['id']}").status_code == 404
    assert client.delete(path+f"/{box['id']}", headers=headers()).status_code == 404
    envelope, = client.get(audit, params=filters).json()
    assert envelope["id"] == events[0]["id"] and envelope["metadata"]["redacted"]
    assert envelope["before_state"] is None and envelope["after_state"] is None
    assert box["code"] not in str(envelope)
    assert client.post(other_path, headers=headers()).status_code == 201


def test_published_site_viewer_can_read_but_cannot_register(client):
    site, role = setup_site(client, ["site","shelf"])
    sid = site["id"]
    path = f"{BASE}/sites/{sid}"
    node = f"{BASE}/nodes/{sid}"
    box = client.post(path+"/boxes",headers=headers()).json()
    assert client.post(node+"/children",json={"code":"SH01","name":"Shelf","security_level_id":1,"storage_order":1},
                       headers={"If-Match":str(site["version"])}).status_code == 201
    version = client.get(node).json()["version"]
    assert client.post(path+"/publish",headers={"If-Match":str(version)}).status_code == 200
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1")
    assert client.put(path+"/grants/1/spaces.administer").status_code == 204
    assert client.delete(path+f"/grants/{role}/spaces.administer").status_code == 204
    assert client.get(path+"/boxes").json()["items"] == [box]
    direct = path+f"/boxes/{box['id']}"
    assert client.get(direct).json()["registration_address"] == site["full_address"]
    assert client.delete(direct, headers=headers()).status_code == 404
    assert client.post(path+"/boxes",headers=headers()).status_code == 404


def test_concurrent_registration_and_code_rollover(client):
    site, _ = setup_site(client, ["site","slot"])
    path = f"{BASE}/sites/{site['id']}/boxes"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT setval(pg_get_serial_sequence('physical_boxes','id'),999998)")
    def register_pair(keys):
        barrier = Barrier(2)
        def register(key):
            barrier.wait(timeout=10)
            result = client.post(path, headers=key)
            assert result.status_code == 201, result.text
            return result.json()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(register, keys))
    key = headers()
    first, retry = register_pair([key, key])
    assert first == retry and first["code"] == "BX999999"
    others = register_pair([headers(), headers()])
    assert {b["code"] for b in others} == {"BX1000000","BX1000001"}
    assert len({b["scan_id"] for b in [*others,first]}) == 3
    assert client.get(path,params={"offset":2,"limit":2}).json() == {"items":[first],"has_more":False}
    assert client.get(path,params={"limit":2}).json()["has_more"]


def test_unguarded_writes_and_failed_history(client):
    site, role = setup_site(client, ["site","slot"])
    sid = site["id"]
    path = f"{BASE}/sites/{sid}/boxes"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
            db.execute("INSERT INTO physical_boxes(site_id) VALUES (%s)", (sid,))
        db.execute("""CREATE FUNCTION test_reject_registration() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'Test audit failure' USING ERRCODE='23514'; END $$""")
        db.execute("""CREATE TRIGGER test_reject_registration BEFORE INSERT ON event_history
            FOR EACH ROW WHEN (NEW.entity_type='physical_box') EXECUTE FUNCTION test_reject_registration()""")
    key = headers()
    try:
        assert client.post(path, headers=key).status_code == 422
        assert client.get(path).json()["items"] == []
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            assert not db.execute("SELECT FROM space_command_receipts WHERE command_id=%s",
                                  (key["Idempotency-Key"],)).fetchall()
    finally:
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            db.execute("DROP TRIGGER test_reject_registration ON event_history")
            db.execute("DROP FUNCTION test_reject_registration()")
    box = client.post(path, headers=key).json()
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT set_config('app.user_id', user_id::text,true) FROM user_role_assignments WHERE role_id=%s",(role,))
        with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
            db.execute("UPDATE physical_boxes SET scan_id=gen_random_uuid() WHERE id=%s",(box["id"],))


def test_remove_only_the_selected_unplaced_box(client):
    site, role = setup_site(client, ["site", "slot"])
    sid = site["id"]
    path = f"{BASE}/sites/{sid}/boxes"
    node = f"{BASE}/nodes/{sid}"
    box = client.post(path, headers=headers()).json()
    direct = path+f"/{box['id']}"
    assert client.get(direct).json() == {**box, "registration_address":site["full_address"]}
    other = client.post(BASE+"/sites", json=site_payload(role)).json()["id"]
    wrong = f"{BASE}/sites/{other}/boxes/{box['id']}"
    assert client.get(wrong).status_code == 404
    assert client.delete(wrong, headers=headers()).status_code == 404
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT set_config('app.user_id',user_id::text,true) FROM user_role_assignments WHERE role_id=%s",(role,))
        for field in ("current_space_id", "assigned_space_id"):
            with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
                db.execute(f"UPDATE physical_boxes SET {field}=%s WHERE id=%s",(sid,box["id"]))
    confirmation = headers()
    assert client.delete(direct, headers=confirmation).status_code == 204
    assert client.delete(direct, headers=confirmation).status_code == 204
    assert client.get(direct).status_code == 404
    events = [e for e in client.get(node+"/history").json()["items"] if e["entity_type"]=="physical_box"]
    assert [e["operation"] for e in events] == ["DELETE","CREATE"]
    assert events[0]["before_state"] == events[1]["after_state"]
    assert client.get(path).json()["items"] == []
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT set_config('app.user_id',user_id::text,true) FROM user_role_assignments WHERE role_id=%s",(role,))
        with pytest.raises(psycopg.errors.UniqueViolation), db.transaction():
            db.execute("INSERT INTO physical_boxes(site_id,scan_id) VALUES (%s,%s)",(sid,box["scan_id"]))
        with pytest.raises(psycopg.errors.UniqueViolation), db.transaction():
            db.execute("INSERT INTO physical_boxes(site_id,id) OVERRIDING SYSTEM VALUE VALUES (%s,%s)",(sid,box["id"]))
    next_box = client.post(path, headers=headers()).json()
    assert next_box["id"] > box["id"] and next_box["scan_id"] != box["scan_id"]
    assert client.delete(path+f"/{next_box['id']}", headers=headers()).status_code == 204
    version = client.get(node).json()["version"]
    assert client.delete(node, headers={"If-Match": str(version)}).status_code == 204
