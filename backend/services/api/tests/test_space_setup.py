"""Test the Site wizard and publication through the application API."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest

from .test_physical_space_foundation import BASE, manager, sign_in_space_viewer, site_payload


def test_site_names_follow_the_viewer_language(client):
    from .test_global_privilege_enforcement import _account
    from .test_site_transfer import export, ok, transfer

    role = manager(client)
    body = site_payload(role)
    body.update(levels=["site","shelf"], translations={"ar":{"name":"أرشيف الشارقة"}})
    site = ok(client.post(BASE+"/sites", json=body))
    path = f"{BASE}/nodes/{site['id']}"
    edit = {k:body[k] for k in ("name","code","storage_order","security_level_id")}
    assert ok(client.get(path))["localized"]["name"] == body["name"]
    shelf_translations = {"ar":{"name":"الرف الأول","description":"رف للملفات"}}
    child_fields = {**edit, "code":"SH01","name":"Shelf", "description":"File shelf"}
    shelf = ok(client.post(path+"/children", headers={"If-Match":str(site["version"])},
                           json={**child_fields,"translations":shelf_translations}))
    shelf_path = f"{BASE}/nodes/{shelf['id']}"
    assert ok(client.get(shelf_path))["localized"]["description"] == "File shelf"
    assert ok(client.get(shelf_path, params={"part": "properties"}))["parent_name"] == site["name"]
    ok(client.post(f"{BASE}/sites/{site['id']}/publish", headers={"If-Match":str(ok(client.get(path))["version"])}))
    preferences = ok(client.get("/api/v1/preferences"))
    ok(client.put("/api/v1/preferences", headers={"If-Match":str(preferences["version"])},
                  json={"language_tag":"ar","working_timezone":"Asia/Dubai"}))
    arabic = body["translations"]["ar"]["name"]
    detail = ok(client.get(path))
    assert detail["name"] == body["name"] and detail["localized"]["name"] == arabic
    for tab in ("/history", "/holdings"):
        header = ok(client.get(path + tab))["space"]
        assert header["localized"]["name"] == arabic
        assert header["can_administer"] and header["can_move"]
        assert not {"slot_count", "occupied", "reserved", "available", "site_settings"} & header.keys()
        assert ok(client.get(shelf_path + tab))["space"]["localized"]["name"] == shelf_translations["ar"]["name"]
    assert ok(client.get(BASE+"/nodes"))["items"][0]["localized"]["name"] == arabic
    for projection in (ok(client.get(shelf_path)),ok(client.get(BASE+"/nodes",params={"parent_id":site["id"]}))["items"][0]):
        assert projection["localized"]["name"] == shelf_translations["ar"]["name"]
        assert projection["localized"]["description"] == shelf_translations["ar"]["description"]
    assert ok(client.get(BASE+"/placement-options",params={"q":"الرف الأول"}))["items"][0]["name"] == "الرف الأول"
    for term in (arabic, body["name"], body["code"]):
        options = ok(client.get(BASE+"/box-registration-options", params={"q":term}))
        assert [(r["id"],r["name"]) for r in options["items"]] == [(site["id"],arabic)]
        options = ok(client.get(BASE+"/placement-options",params={"q":term,"browse":True}))
        assert [(r["id"],r["name"]) for r in options["items"]] == [(site["id"],arabic)]
        assert [r["id"] for r in ok(client.get(BASE+"/placement-options",params={"q":term}))["items"]] == [shelf["id"]]
    package = ok(export(client, site["id"]))
    assert package["spaces"][0]["name"] == body["name"] and package["spaces"][0]["translations"] == body["translations"]
    assert package["spaces"][1]["translations"] == shelf_translations
    preview = ok(transfer(client, package, {"creating_role_id":role, "site_code":"COPY"}))
    assert preview["site_name"] == preview["spaces"][0]["name"] == arabic
    assert preview["spaces"][1]["name"] == "الرف الأول"
    shelf_headers = {"If-Match":str(shelf["version"])}
    assert ok(client.put(shelf_path,headers=shelf_headers,json=child_fields))["translations"] == shelf_translations
    edited = ok(client.put(shelf_path,headers=shelf_headers,json={**child_fields,"translations":{"ar":{"name":"رف جديد"}}}))
    assert ok(client.get(shelf_path))["localized"]["description"] == "File shelf"
    assert ok(client.get(shelf_path, params={"part": "properties"}))["parent_name"] == arabic
    assert client.put(shelf_path,headers=shelf_headers,json={**child_fields,"translations":{}}).status_code == 412
    assert not ok(client.put(shelf_path,headers={"If-Match":str(edited["version"])},json={**child_fields,"translations":{}}))["translations"]
    headers = {"If-Match":str(detail["version"])}
    assert ok(client.put(path,headers=headers,json=edit))["translations"] == body["translations"]
    saved = ok(client.put(path,headers=headers,json={**edit,"translations":{"ar":{"description":"وصف"}}}))
    assert ok(client.get(path))["localized"]["name"] == body["name"]
    assert client.put(path,headers=headers,json={**edit,"translations":{}}).status_code == 412
    assert not ok(client.put(path,headers={"If-Match":str(saved["version"])},json={**edit,"translations":{}}))["translations"]
    _account(client,privileges=("spaces.administer","spaces.view","aggregation.location.change"))
    client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]
    assert client.put(path,headers=headers,json={**edit,"translations":body["translations"]}).status_code == 404
    assert client.get(path).status_code == 404
    for part in ("properties", "capacity"):
        assert client.get(path, params={"part": part}).status_code == 404
        assert client.get(shelf_path, params={"part": part}).status_code == 404
    for tab in ("/history", "/holdings"):
        assert client.get(path + tab).status_code == 404
        assert client.get(shelf_path + tab).status_code == 404
    assert client.put(shelf_path,headers=shelf_headers,json={**child_fields,"translations":shelf_translations}).status_code == 404
    assert client.post(path+"/children",headers=headers,json={**child_fields,"translations":shelf_translations}).status_code == 404
    assert not ok(client.get(BASE+"/box-registration-options",params={"q":body["name"]}))["items"]


def test_space_properties_and_secondary_tabs_do_not_load_capacity(client, monkeypatch):
    from .. import physical_placement
    from .test_site_transfer import ok
    site, _ = setup_site(client, ["site", "room"])
    path = f"{BASE}/nodes/{site['id']}"

    def unexpected(*args, **kwargs):
        pytest.fail("The request must not calculate capacity")

    complete = ok(client.get(path))
    counts = ok(client.get(path, params={"part": "capacity"}))
    assert counts == dict(terminal_count=0, slot_count=0, occupied=0, reserved=0, available=None, full=None)
    monkeypatch.setattr(physical_placement, "visible_measures", unexpected)
    properties = ok(client.get(path, params={"part": "properties"}))
    assert not properties.keys() & counts.keys()
    assert properties | counts == complete
    for tab in ("holdings", "history"):
        response = client.get(f"{path}/{tab}", params={"limit": 5})
        assert response.status_code == 200
        assert response.json()["space"]["id"] == site["id"]


def test_setup_selectors_history_capacity_and_site_levels(client):
    sign_in_space_viewer(client)
    assert client.get(BASE+"/setup-options/contacts").status_code == 403
    site, role = setup_site(client, ["site","room","shelf"])
    sid = site["id"]
    path = f"{BASE}/sites/{sid}"
    for kind in ("security","contacts","creating-roles","roles"):
        options = client.get(BASE+"/setup-options/"+kind,params={"site_id":sid,"limit":1})
        assert options.status_code == 200, options.text
        row = options.json()["items"][0]
        lookup = client.get(BASE+"/setup-options/"+kind,params={"site_id":sid,"selected_id":row["id"]})
        assert lookup.json()["items"] == [row]
    assert client.get(BASE+"/setup-options/roles").status_code == 422
    assert client.get(BASE+"/setup-options/hierarchies",params={"q":"no such hierarchy"}).status_code==422
    node_path = f"{BASE}/nodes/{sid}"
    detail = client.get(node_path).json()
    assert detail["can_administer"] and detail["slot_count"]==0 and not detail["has_children"]
    history = client.get(node_path+"/history",params={"limit":1}).json()
    assert history["has_more"] and len(history["items"])==1
    assert client.get(node_path+"/history",params={"limit":1,"offset":1}).json()["items"][0]["id"]!=history["items"][0]["id"]
    edit = {"levels":["site","slot"]}
    headers = {"If-Match":str(detail["hierarchy_version"])}
    reviewed = client.post(path+"/hierarchy/preview",headers=headers,json=edit)
    assert reviewed.status_code==200,reviewed.text
    assert reviewed.json()["can_save"]
    assert client.get(node_path).json()["levels"]==["site","room","shelf"]
    saved = client.put(path+"/hierarchy",headers=headers,json=edit)
    assert saved.status_code==200,saved.text
    assert client.put(path+"/hierarchy",headers=headers,json=edit).status_code==412
    child = client.post(node_path+"/children",headers={"If-Match":str(saved.json()["version"])},json={
        "code":"SL01","name":"Slot 1","security_level_id":1,"storage_order":1})
    assert child.status_code==201,child.text
    detail = client.get(node_path).json()
    assert detail["slot_count"]==detail["terminal_count"]==1
    headers = {"If-Match":str(detail["hierarchy_version"])}
    edit["levels"]=["site","shelf"]
    assert not client.post(path+"/hierarchy/preview",headers=headers,json=edit).json()["can_save"]
    assert client.put(path+"/hierarchy",headers=headers,json=edit).status_code==409
    body = site_payload(role)
    body.update(levels=["site","slot"],code="OTHER")
    assert client.post(BASE+"/sites",json={**body,"hierarchy_id":site["hierarchy_id"]}).status_code==422
    assert client.post(BASE+"/sites",json={**body,"code":site["code"].lower()}).status_code==409
    other_site = client.post(BASE+"/sites",json=body).json()
    other = other_site["id"]
    assert other_site["hierarchy_id"] != site["hierarchy_id"]
    change = {"levels":["site","room"]}
    assert client.put(f"{BASE}/sites/{other}/hierarchy",headers={"If-Match":"1"},json=change).status_code==200
    assert client.get(path+"/wizard").status_code==409
    assert client.get(node_path).json()["levels"]==["site","slot"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1")
    grants = f"{BASE}/sites/{other}/grants"
    assert client.put(grants+"/1/spaces.administer").status_code==204
    assert client.delete(grants+f"/{role}/spaces.administer").status_code==204
    assert client.get(f"{BASE}/nodes/{other}/history").status_code==404
    assert client.get(BASE+"/setup-options/roles",params={"site_id":other}).status_code==404
    for verb,suffix in ((client.post,"/preview"),(client.put,"")):
        assert verb(f"{BASE}/sites/{other}/hierarchy"+suffix,headers=headers,json=change).status_code==404
        assert verb(path+"/hierarchy"+suffix,headers=headers,json={"levels":["site","slot"]}).status_code==200


@pytest.mark.parametrize("initial,limit,changed", [("shelf", 20, "room"), ("room", 100, "shelf")])
def test_changing_the_lowest_level_clears_the_site_limit(client, initial, limit, changed):
    from .test_site_transfer import ok

    body = {**site_payload(manager(client)), "levels": ["site", initial], "terminal_limit": limit}
    site = ok(client.post(BASE + "/sites", json=body))
    levels_path = f"{BASE}/sites/{site['id']}/hierarchy"
    node_path = f"{BASE}/nodes/{site['id']}"
    settings = {k: body[k] for k in ("address", "telephone", "contact_user_id", "box_usage", "terminal_limit")}
    edit = {k: body[k] for k in ("name", "code", "storage_order", "security_level_id")}
    edit["site_settings"] = settings

    site = ok(client.get(node_path))
    ok(client.put(levels_path, headers={"If-Match": str(site["hierarchy_version"])},
                  json={"levels": ["site", "building", initial]}))
    site = ok(client.get(node_path))
    assert site["site_settings"]["terminal_limit"] == limit
    headers = {"If-Match": str(site["hierarchy_version"])}
    changed_levels = {"levels": ["site", "building", changed]}
    assert ok(client.post(levels_path + "/preview", headers=headers, json=changed_levels))["can_save"]
    assert ok(client.get(node_path))["site_settings"]["terminal_limit"] == limit
    ok(client.put(levels_path, headers=headers, json=changed_levels))
    assert ok(client.get(node_path))["site_settings"]["terminal_limit"] is None
    assert client.put(node_path, headers={"If-Match": str(site["version"])}, json=edit).status_code == 412


def test_create_edit_and_reload_every_type_with_address_history(client):
    levels = ["site","building","floor","room","bay","row","shelf","slot"]
    site, _ = setup_site(client,levels)
    current = site
    for kind in levels:
        path = f"{BASE}/nodes/{current['id']}"
        if kind!="site":
            child = client.post(path+"/children",headers={"If-Match":str(current["version"])},
                                json={"name":kind,"code":kind[:2].upper()+"01","security_level_id":1,"storage_order":1})
            assert child.status_code==201,child.text
            current = child.json()
            path = f"{BASE}/nodes/{current['id']}"
        assert current["space_type"]==kind
        old_address = current["full_address"]
        edit = {key:current[key] for key in ("code","name","storage_order","security_level_id")}
        edit.update(name=kind+" West",code=current["code"]+"W")
        response = client.put(path,json=edit,headers={"If-Match":str(current["version"])})
        assert response.status_code==200,response.text
        current=client.get(path).json()
        assert current["name"]==edit["name"] and current["full_address"]==old_address+"W"
        event = next(e for e in client.get(path+"/history").json()["items"] if e["entity_type"]=="space" and e["operation"]=="UPDATE")
        assert event["before_state"]["full_address"]==old_address
        assert event["after_state"]["full_address"]==current["full_address"]


def setup_site(client, levels):
    role = manager(client)
    body = site_payload(role)
    body["levels"] = levels
    response = client.post(BASE+"/sites", json=body)
    assert response.status_code == 201, response.text
    return response.json(), role


def test_inactive_parent_blocks_publication_until_reactivated(client):
    site, _ = setup_site(client, ["site", "room", "shelf"])
    root = f"{BASE}/nodes/{site['id']}"
    settings_path = f"{BASE}/sites/{site['id']}"
    headers = {"If-Match":"1"}
    room_fields = {"name":"East room","code":"RM01","security_level_id":1,"storage_order":1,
                   "deactivated":True,"deactivation_reason":"Roof repair"}
    room = client.post(root+"/children", headers=headers, json=room_fields).json()
    room_path = f"{BASE}/nodes/{room['id']}"
    shelf = client.post(room_path+"/children", headers=headers,
                        json={"name":"Shelf","code":"SH01","security_level_id":1,"storage_order":1}).json()
    shelf_path = f"{BASE}/nodes/{shelf['id']}"
    detail = client.get(shelf_path).json()
    assert not detail["deactivated"] and detail["inactive_reason"] == "Roof repair"
    assert client.post(settings_path+"/publish",headers=headers).status_code == 422
    assert client.get(root).json()["publication"] == "draft"
    assert client.put(room_path,headers=headers,json={**room_fields,"deactivated":False,
                                                     "deactivation_reason":None}).status_code == 200
    assert client.post(settings_path+"/publish",headers=headers).status_code == 200
    detail = client.get(shelf_path).json()
    assert detail["publication"] == "published" and detail["inactive_reason"] is None


def test_catalogue_reorder_keeps_child_within_parent_ceiling(client):
    site, _ = setup_site(client, ["site", "room"])
    path = f"{BASE}/nodes/{site['id']}"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        levels = db.execute("""INSERT INTO security_levels(code,name,level_number) VALUES
            ('ARC110','Archive room',110), ('ARC120','Archive Site',120) RETURNING id""").fetchall()
    room_level, site_level = (row[0] for row in levels)
    updated = client.put(path,headers={"If-Match":"1"},json={
        "name":site["name"],"code":site["code"],"storage_order":1,"security_level_id":site_level})
    assert updated.status_code == 200, updated.text
    created = client.post(path+"/children",headers={"If-Match":str(updated.json()["version"])},json={
        "name":"Room","code":"RM01","storage_order":1,"security_level_id":room_level})
    assert created.status_code == 201, created.text
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        for level,rank in ((room_level,130),(site_level,105)):
            with pytest.raises(psycopg.errors.CheckViolation,match="space ceiling"), db.transaction():
                db.execute("UPDATE security_levels SET level_number=%s WHERE id=%s",(rank,level))
        db.execute("UPDATE security_levels SET level_number=115 WHERE id=%s",(room_level,))


def test_wizard_handles_skipped_levels_retries_and_publication(client):
    site, role = setup_site(client, ["site", "floor", "room", "shelf", "slot"])
    sid = site["id"]
    path = f"{BASE}/sites/{sid}"
    version = {"If-Match":"1"}
    refused = client.post(path+"/publish", headers=version)
    assert refused.status_code == 422
    assert refused.json()["detail"]["message_key"] == "spaces.ui.publication_requires_terminal"
    assert client.get(f"{BASE}/nodes/{sid}").json()["publication"] == "draft"
    start = client.get(path+"/wizard").json()
    assert start["levels"] == ["floor","room","shelf","slot"]
    payload = {"children_per_parent":{"floor":2,"room":3,"shelf":5,"slot":4},
               "security_level_id":1, "hierarchy_version":start["hierarchy_version"]}
    large_counts = {"floor":10, "room":100, "shelf":1000, "slot":1000}
    last_page = client.post(path+"/wizard/preview", json={**payload,"children_per_parent":large_counts},
                            params={"offset":1_001_001_009,"limit":1}, headers=version)
    assert last_page.status_code == 200, last_page.text
    assert last_page.json()["addresses"] == [site["full_address"]+"/F10/RM100/SH1000/SL1000"]
    assert not last_page.json()["has_more"]
    review = client.post(path+"/wizard/preview", json=payload, headers=version)
    assert review.status_code == 200, review.text
    assert review.json()["totals"] == {"floor":2,"room":6,"shelf":30,"slot":120}
    assert review.json()["aggregation_capacity"] == 480
    addresses = []
    for offset in range(0, 158, 50):
        page = client.post(path+"/wizard/preview", params={"offset":offset}, json=payload, headers=version).json()
        assert len(page["addresses"]) == min(50, 158-offset)
        assert page["has_more"] == (offset+50 < 158)
        addresses.extend(page["addresses"])
    assert len(set(addresses)) == 158
    assert addresses[2].endswith("/F01/RM01")
    assert addresses[-1] == review.json()["example_addresses"][-1]
    assert client.get(BASE+"/nodes", params={"parent_id":sid}).json()["items"] == []
    headers = {**version, "Idempotency-Key":str(uuid4())}
    built = client.post(path+"/wizard/confirm", json=payload, headers=headers)
    assert built.status_code == 202, built.text
    assert built.json()["state"] == "queued" and built.json()["total"] == 158
    status = wait_for_wizard(client, path+"/wizard")
    assert status["processed"] == 158
    assert client.post(path+"/wizard/confirm", json=payload, headers=headers).json() == status
    assert client.get(path+"/wizard").status_code == 409
    assert client.post(path+"/wizard/preview", json=payload, headers=version).status_code == 409
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("SELECT count(*) FROM event_history WHERE entity_type='space' AND correlation_id=%s",
                          (headers["Idempotency-Key"],)).fetchone() == (158,)
    assert client.get(f"{BASE}/nodes/{sid}").json()["publication"] == "draft"
    publication = client.post(path+"/publish", headers=version)
    assert publication.status_code == 200, publication.text
    assert publication.json()["site_settings"]["published_by"]
    assert publication.json()["publication"] == "published"
    items = client.get(BASE+"/nodes", params={"parent_id":sid}).json()["items"]
    assert [i["code"] for i in items] == ["F01","F02"]
    assert all(i["publication"] == "published" for i in items)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1")
    assert client.put(path+"/grants/1/spaces.administer").status_code == 204
    assert client.delete(path+f"/grants/{role}/spaces.administer").status_code == 204
    assert client.get(path+"/wizard/status").status_code == 404
    assert client.get(path+"/wizard").status_code == 404
    assert client.post(path+"/wizard/preview", json=payload, headers=version).status_code == 404
    assert client.post(path+"/wizard/confirm", json=payload, headers=headers).status_code == 404
    assert client.post(path+"/publish", headers=version).status_code == 404


def test_wizard_rechecks_manual_creation(client):
    site, _ = setup_site(client, ["site","shelf"])
    sid = site["id"]
    path = f"{BASE}/sites/{sid}/wizard"
    version = {"If-Match":"1"}
    payload = {"children_per_parent":{"shelf":100},"security_level_id":1,"hierarchy_version":1}
    preview = client.post(path+"/preview", json=payload, headers=version)
    assert preview.json()["example_addresses"][-1].endswith("/SH100")
    db = psycopg.connect(os.environ["DATABASE_URL"])
    try:
        db.execute("""INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
                      VALUES (%s,%s,'shelf','CUSTOM','Custom',1,1)""",(site["hierarchy_id"],sid))
        ready = Barrier(2)

        def confirm():
            ready.wait(timeout=10)
            return client.post(path+"/confirm", json=payload,
                               headers={**version,"Idempotency-Key":str(uuid4())})

        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(confirm)
            ready.wait(timeout=10)
            db.commit()
            assert result.result(timeout=20).status_code == 409
        assert db.execute("SELECT code FROM spaces WHERE parent_id=%s",(sid,)).fetchall() == [("CUSTOM",)]
    finally:
        db.close()

def test_site_only_has_no_wizard_and_removes_its_levels_on_deletion(client):
    site, _ = setup_site(client, ["site"])
    path = f"{BASE}/sites/{site['id']}"
    assert client.get(path+"/wizard").json()["levels"] == []
    assert client.delete(f"{BASE}/nodes/{site['id']}",headers={"If-Match":"1"}).status_code == 204
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("SELECT id FROM space_hierarchies WHERE id=%s",(site["hierarchy_id"],)).fetchone() is None


def wait_for_wizard(client, path, timeout=20):
    deadline = time.monotonic() + timeout
    while True:
        reply = client.get(path+"/status")
        assert reply.status_code == 200, reply.text
        status = reply.json()
        if status["state"] == "succeeded":
            return status
        assert status["state"] != "failed" and time.monotonic() < deadline, status
        time.sleep(0.2)
