"""Test physical placement, return claims, and packing through the API."""
import os
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg

from .test_space_setup import setup_site
from .test_physical_space_foundation import BASE, _set_aggregation_acl


def request_id():
    return {"Idempotency-Key":str(uuid4())}


def setup_storage(client, slots=True, count=2, role=None):
    kind="slot" if slots else "shelf"
    if role is None:
        site,role=setup_site(client,["site",kind])
    else:
        from .test_physical_space_foundation import site_payload
        body=site_payload(role)
        body["levels"]=["site",kind]
        response=client.post(BASE+"/sites",json=body)
        assert response.status_code==201,response.text
        site=response.json()
    path=f"{BASE}/nodes/{site['id']}"
    children=[]
    for i in range(count):
        node=client.get(path).json()
        response=client.post(path+"/children",headers={"If-Match":str(node["version"])},
              json={"code":kind[:2].upper()+str(i+1),"name":kind,"storage_order":i+1,"security_level_id":1})
        assert response.status_code==201,response.text
        children.append(response.json()["id"])
    pub=client.post(f"{BASE}/sites/{site['id']}/publish",headers={"If-Match":str(client.get(path).json()["version"])})
    assert pub.status_code==200,pub.text
    return site,role,children


def register(client,site):
    return client.post(f"{BASE}/sites/{site['id']}/boxes",headers=request_id()).json()


def test_external_box_reference_at_registration_and_after_placement(client):
    site, role, (slot, _) = setup_storage(client)
    url = f"{BASE}/sites/{site['id']}/boxes"
    key = request_id()
    ref = {"external_reference": "  EXT-12/ب  "}
    first = client.post(url, headers=key, json=ref)
    assert first.status_code == 201, first.text
    box = first.json()
    assert box["external_reference"] == "EXT-12/ب"
    assert client.post(url, headers=key, json=ref).json()["id"] == box["id"]
    assert client.post(url, headers=key, json={"external_reference":"OTHER"}).status_code == 409
    assert register(client,site)["external_reference"] is None
    pre = client.post(BASE+"/boxes", headers=request_id(), json={"registering_role_id":role, **ref})
    assert pre.status_code == 201 and pre.json()["external_reference"] == box["external_reference"]
    assert move_box(client,box,current_space_id=slot).status_code == 200
    detail = f"{BASE}/boxes/{box['id']}"
    placed = client.get(detail).json()
    assert placed["can_edit_reference"] and placed["external_reference"] == box["external_reference"]
    entry, = client.get(BASE+"/boxes",params={"q":box["code"]}).json()["items"]
    assert entry["external_reference"] == "EXT-12/ب"
    edit = detail + "/external-reference"
    assert client.put(edit, headers={"If-Match":str(box["version"])}, json=ref).status_code == 412
    assert client.put(edit, headers={"If-Match":str(placed["version"])}, json={"external_reference":" "}).status_code == 204
    updated = client.get(detail).json()
    assert updated["external_reference"] is None and updated["current_space_id"] == slot and updated["code"] == box["code"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("SELECT before_state->>'external_reference',after_state->>'external_reference' FROM event_history WHERE entity_type='physical_box' AND entity_id=%s ORDER BY id DESC LIMIT 1",
                          (box["id"],)).fetchone() == ("EXT-12/ب", None)


def move_box(client,box,**changes):
    payload={"reason":"Move in archive",**changes}
    review=client.post(f"{BASE}/boxes/{box['id']}/placement-preview",json=payload)
    if review.status_code!=200:
        return review
    payload["review_token"]=review.json()["review_token"]
    return client.post(f"{BASE}/boxes/{box['id']}/placement",json=payload,
        headers={"If-Match":str(box["version"]),**request_id()})


def check_capacity(client, *ids):
    from psycopg.rows import dict_row

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as c:
        for key in ids:
            expected = c.execute("SELECT * FROM physical_space_measures(%s)", (key,)).fetchone()
            actual = client.get(f"{BASE}/nodes/{key}").json()
            assert {k: actual[k] for k in expected} == expected
            capacity = client.get(f"{BASE}/nodes/{key}", params={"part": "capacity"}).json()
            assert capacity == {k: actual[k] for k in (*expected, "slot_count", "terminal_count")}


def test_movement_exceptions_and_immutable_history(client, aggregation):
    from .test_physical_requests import ok

    root = aggregation["id"]
    child = ok(client.post("/api/v1/aggregations", json={
        "parent_aggregation_id": root, "aggregation_number": "CH", "title": "Child",
    }))["id"]
    site, role, (a, b) = setup_storage(client, slots=False)
    for key in (root, child):
        _set_aggregation_acl(key, role, {"aggregation.view", "aggregation.location.change"})

    def move(key, policy, status=200, reason=None, **fields):
        path = f"/api/v1/aggregations/{key}"
        row = ok(client.get(path))
        review = ok(client.post(path + "/location-preview", json=fields))
        assert review["reason_policy"] == policy
        fields["review_token"] = review["review_token"]
        if reason:
            fields["reason"] = reason
        headers = {"If-Match": str(row["version"]), **request_id()}
        result = client.post(path + "/location", json=fields, headers=headers)
        assert result.status_code == status, result.text
        if status == 200:
            assert ok(client.post(path + "/location", json=fields, headers=headers)) == result.json()
        else:
            assert ok(client.get(path))["version"] == row["version"]

    box = register(client, site)
    move(root, "omit", current_box_id=box["id"])
    move(root, "omit", current_box_id=None, current_space_id=a, assigned_space_id=a)
    move(child, "optional", assigned_space_id=b)
    move(child, "omit", assigned_space_id=None)
    move(root, "optional", assigned_space_id=b)
    move(root, "required", 422, assigned_space_id=None)
    move(root, "required", 422, current_space_id=-2)
    move(root, "required", 422, assigned_space_id=-2)
    move(root, "required", reason="إلغاء الموقع", assigned_space_id=None)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        events = db.execute("""
            SELECT entity_id,actor_user_id,metadata FROM event_history
            WHERE operation='RESOURCE_LOCATION_CHANGED' AND entity_id IN (%s,%s)
            AND entity_type='aggregation' ORDER BY id""", (root, child)).fetchall()
        direct = [m for k, _, m in events if k == root]
        assert len(direct) == 4 and all(actor for _, actor, _ in events)
        assert direct[0]["new"]["current_box_code"] == box["code"]
        assert direct[1]["old"]["current_box_id"] == box["id"]
        assert direct[1]["new"]["current_space_id"] == a
        assert direct[2]["old"]["assigned_space_id"] == a
        assert direct[2]["new"]["assigned_space_id"] == b
        assert [m.get("movement_reason") for m in direct] == [None, None, None, "إلغاء الموقع"]
        inherited = [m for k, _, m in events if k == child and m.get("source_aggregation_id") == root]
        assert len(inherited) == 4
        assert inherited[-1]["movement_reason"] == "إلغاء الموقع"


def test_box_home_removal_requires_reason(client):
    from .test_physical_requests import ok

    site, _, (a, b) = setup_storage(client)
    box = register(client, site)
    path = f"{BASE}/boxes/{box['id']}/placement"

    def place(expected=200, **data):
        token = ok(client.post(path + "-preview", json=data))["review_token"]
        response = client.post(path, json=dict(data, review_token=token),
                               headers={"If-Match": str(box["version"]), **request_id()})
        assert response.status_code == expected, response.text
        if expected == 200:
            box.update(response.json())

    place(current_space_id=a, assigned_space_id=a)
    place(current_space_id=b)
    place(assigned_space_id=b)
    place(422, assigned_space_id=None)
    place(assigned_space_id=None, reason="Release reservation")


def test_movement_upgrade_preserves_events_and_guards(client, aggregation):
    """Run on the canonical schema or on a populated database at migration 163."""
    from pathlib import Path
    import pytest
    from tools.initialize_database import transaction_body
    from .test_physical_requests import ok

    site, role, (a, b) = setup_storage(client, slots=False)
    key = aggregation["id"]
    _set_aggregation_acl(key, role, {"aggregation.view", "aggregation.location.change"})
    item = f"/api/v1/aggregations/{key}"
    box = ok(move_box(client, register(client, site), current_space_id=a, assigned_space_id=a))
    row = ok(client.post(item + "/location", headers={"If-Match": str(ok(client.get(item))["version"])},
                         json=dict(current_space_id=a, assigned_space_id=a, reason="Original placement")))
    migration = Path(__file__).resolve().parents[4] / "database/migrations/164_physical_movement_reasons.sql"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        def events():
            return db.execute("""SELECT * FROM event_history WHERE
                (entity_type='aggregation' AND entity_id=%s) OR
                (entity_type='physical_box' AND entity_id=%s) ORDER BY id""", (key, box["id"])).fetchall()

        before = events()
        assert before
        db.execute("DELETE FROM schema_migrations WHERE version=%s", (migration.stem,))
        db.execute(transaction_body(migration), prepare=False)
        assert events() == before
        worker = db.execute("SELECT user_id FROM user_role_assignments WHERE role_id=%s LIMIT 1", (role,)).fetchone()[0]
        db.execute("SELECT set_config('app.user_id',%s,true),set_config('app.change_reason',%s,true)",
                   (str(worker), " \t "))
        with pytest.raises(psycopg.errors.CheckViolation, match="location command"), db.transaction():
            db.execute("UPDATE aggregations SET current_space_id=%s WHERE id=%s", (b, key))
        db.execute("SELECT set_config('app.location_change_authorized','authorized',true)")
        with pytest.raises(psycopg.errors.CheckViolation, match="assigned location"), db.transaction():
            db.execute("UPDATE aggregations SET assigned_space_id=NULL WHERE id=%s", (key,))
        with pytest.raises(psycopg.errors.CheckViolation, match="Missing"), db.transaction():
            db.execute("UPDATE aggregations SET current_space_id=-2 WHERE id=%s", (key,))
        with pytest.raises(psycopg.errors.CheckViolation, match="box placement"), db.transaction():
            db.execute("UPDATE physical_boxes SET assigned_space_id=NULL WHERE id=%s", (box["id"],))
        with pytest.raises(psycopg.errors.CheckViolation, match="correction"), db.transaction():
            db.execute("SELECT set_config('app.scan_action','correction',true)")
            db.execute("UPDATE aggregations SET current_space_id=%s WHERE id=%s", (b, key))
        assert events() == before
    assert ok(client.post(item + "/location", headers={"If-Match": str(row["version"])},
                          json=dict(current_space_id=b)))["assigned_space_id"] == a
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert events()[:-1] == before


def test_slot_counts_distinguish_overlapping_current_and_home_locations(client):
    site, _, (a, b, c, d) = setup_storage(client, count=4)
    path = f"{BASE}/nodes/{site['id']}"
    assert client.get(path, params={"part": "capacity"}).json()["available"] == 4
    assert move_box(client, register(client, site), current_space_id=a, assigned_space_id=a).status_code == 200
    assert move_box(client, register(client, site), current_space_id=b, assigned_space_id=c).status_code == 200
    assert client.get(path, params={"part": "capacity"}).json() == dict(
        terminal_count=4, slot_count=4, occupied=2, reserved=2, available=1, full=False)
    check_capacity(client, site["id"], a, b, c)

    for offset, wanted in ((0, [(a, True, True), (b, True, False)]),
                           (2, [(c, False, True), (d, False, False)])):
        result = client.get(BASE + "/nodes", params={"parent_id": site["id"], "offset": offset, "limit": 2})
        assert result.status_code == 200
        data = result.json()
        assert data["has_more"] == (offset == 0)
        assert data["total"] == 4
        assert [(r["id"], r["occupied"], r["reserved"]) for r in data["items"]] == wanted
    from .test_physical_space_foundation import sign_in_space_viewer
    sign_in_space_viewer(client)
    assert client.get(BASE + "/nodes", params={"parent_id": site["id"]}).status_code == 404


def test_holdings_groups_and_registration_pages(client):
    from .test_physical_space_foundation import sign_in_space_viewer
    site, _, (a,b,c,d) = setup_storage(client, count=4)
    path = f"{BASE}/nodes/{site['id']}/holdings"
    waiting = f"{BASE}/sites/{site['id']}/boxes"
    boxes = [register(client,site) for _ in range(9)]
    for item, here, home in ((boxes[0],b,a), (boxes[1],c,d)):
        assert move_box(client,item,current_space_id=here,assigned_space_id=home).status_code == 200
    for sort, desc, expected in (("code", False, 0), ("current", True, 1), ("assigned", True, 1)):
        result = client.get(path,params=dict(view="boxes",sort=sort,descending=desc,limit=1)).json()
        assert result["totals"] == {"boxes":2,"aggregations":0} and result["has_more"]
        row, = result["items"]
        assert row["id"] == boxes[expected]["id"]
        assert row["current"]["address"] != row["assigned"]["address"]
        assert row["current"]["name"] == "slot"
    assert client.get(path,params=dict(view="counts")).json()["items"] == []
    summary = client.get(waiting,params=dict(view="counts",limit=5)).json()
    assert summary == dict(total=7, items=[], has_more=False)
    for sort in ("code","contents","registered"):
        pages = [client.get(waiting,params=dict(view="waiting",sort=sort,limit=5,offset=n)).json()
                 for n in (0,5,10)]
        assert [p["total"] for p in pages] == [7]*3
        assert [p["has_more"] for p in pages] == [True,False,False]
        assert [b["id"] for p in pages for b in p["items"]] == [b["id"] for b in boxes[2:]]
    sign_in_space_viewer(client)
    for url,view in ((path,"boxes"),(path,"aggregations"),(path,"counts"),(waiting,"waiting"),(waiting,"counts")):
        assert client.get(url,params=dict(view=view)).status_code == 404


def test_pack_rehome_and_retain_slot_during_absence(client,aggregation):
    site,role,(a,b)=setup_storage(client)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    box=register(client,site)
    result=move_box(client,box,current_space_id=a,assigned_space_id=a)
    assert result.status_code==200,result.text
    box=result.json()
    item="/api/v1/aggregations/"+str(aggregation["id"])
    row=client.get(item).json()
    result=client.post(item+"/location",json={"current_box_id":box["id"],"assigned_box_id":box["id"],"reason":"Pack original"},
                       headers={"If-Match":str(row['version'])})
    assert result.status_code==200,result.text
    row=result.json()
    assert row["current_space_id"]==row["assigned_space_id"]==a
    assert row["current_box_id"]==row["assigned_box_id"]==box["id"]
    moved=move_box(client,box,current_space_id=b)
    assert moved.status_code==200,moved.text
    row=client.get(item).json()
    assert row["current_space_id"]==b and row["assigned_space_id"]==a
    assert row["effective_current_location"].endswith("/SL2")
    check_capacity(client, site["id"], a, b)
    other=register(client,site)
    assert move_box(client,other,current_space_id=a).status_code in (409,422)
    result=client.post(item+"/location",headers={"If-Match":str(row["version"])},
                 json={"current_space_id":-2,"reason":"Not found in box"})
    assert result.status_code==200,result.text
    row=result.json()
    assert row["current_box_id"] is None and row["assigned_box_id"]==box["id"]
    assert row["effective_current_location"]=="Missing"
    moved=move_box(client,moved.json(),assigned_space_id=b)
    assert moved.status_code==200,moved.text
    row=client.get(item).json()
    assert row["current_space_id"]==-2 and row["assigned_space_id"]==b
    assert move_box(client,other,current_space_id=a).status_code==200


def test_concurrent_empty_boxes_cannot_share_slot(client):
    site,_,(slot,)=setup_storage(client,count=1)
    pair=[register(client,site) for _ in range(2)]
    gate=Barrier(2)
    def move(box):
        gate.wait(timeout=10)
        return move_box(client,box,current_space_id=slot)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(move,pair))
    assert len([r for r in results if r.status_code==200])==1,[r.text for r in results]
    assert len([r for r in results if r.status_code in (409,422)])==1


def test_missing_and_inheritance_remain_independent(client,aggregation):
    item=f"/api/v1/aggregations/{aggregation['id']}"
    child=client.post("/api/v1/aggregations",json={"parent_aggregation_id":aggregation["id"],"aggregation_number":"CH","title":"Child"}).json()
    path=f"/api/v1/aggregations/{child['id']}"
    site,role,(shelf,)=setup_storage(client,slots=False,count=1)
    rights={"aggregation.view","aggregation.location.change"}
    _set_aggregation_acl(aggregation["id"],role,rights)
    _set_aggregation_acl(child["id"],role,rights)
    def change(url,**locations):
        return client.post(url+"/location",json={"reason":"Confirm actual storage",**locations},
                           headers={"If-Match":str(client.get(url).json()["version"])})
    assert change(item,current_space_id=shelf,assigned_space_id=-2).status_code==200
    assert client.get(path).json()["effective_assigned_location"]=="Missing"
    assert change(path,current_space_id=-2,assigned_space_id=shelf).status_code==200
    row=change(path,current_space_id=None).json()
    assert row["current_space_id"] is None and row["assigned_space_id"]==shelf
    assert row["effective_current_location"].endswith("/SH1")
    for invalid in (-3,0,-1,-4,site["id"],2**52):
        for side in ("current_space_id","assigned_space_id"):
            assert change(path,**{side:invalid}).status_code in (404,422)
    assert client.post(path+"/location",json={"current_space_id":-2,"reason":" "},headers={"If-Match":"1"}).status_code==422
    measures=client.get(f"{BASE}/nodes/{shelf}").json()
    assert measures["occupied"]==2 and measures["reserved"]==1 and measures["full"] is None
    check_capacity(client, site["id"], shelf)
    assert change(path,assigned_space_id=None).status_code==200
    assert client.get(f"{BASE}/nodes/{shelf}").json()["occupied"]==1


def test_capacity_packing_and_deactivated_return(client,aggregation):
    extra=client.post("/api/v1/aggregations",json={"aggregation_number":"P2","title":"Second","classification_id":1}).json()
    site,role,(slot,away)=setup_storage(client)
    for item in (aggregation,extra):
        _set_aggregation_acl(item["id"],role,{"aggregation.view","aggregation.location.change"})
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("UPDATE space_sites SET box_limit=1 WHERE id=%s",(site["id"],))
    box=move_box(client,register(client,site),current_space_id=slot,assigned_space_id=slot).json()
    def pack(item,**values):
        path=f"/api/v1/aggregations/{item['id']}"
        return client.post(path+"/location",json={"reason":"Packing test",**values},
                           headers={"If-Match":str(client.get(path).json()["version"])})
    assert pack(aggregation,current_box_id=box["id"],assigned_box_id=box["id"]).status_code==200
    assert pack(aggregation,current_space_id=-2).status_code==200
    assert pack(extra,current_box_id=box["id"]).status_code in (409,422)
    node=client.get(f"{BASE}/nodes/{slot}").json()
    assert node["occupied"]==node["reserved"]==1 and node["full"]
    check_capacity(client, site["id"], slot, away)
    assert move_box(client,box,current_space_id=away).status_code==200
    node=client.get(f"{BASE}/nodes/{slot}").json()
    assert node["reserved"]==1 and node["occupied"]==node["available"]==0 and not node["full"]
    resp=client.put(f"{BASE}/nodes/{slot}",headers={"If-Match":str(node["version"])},json={
        **{k:node[k] for k in ("name","code","storage_order","security_level_id")},"deactivated":True,"deactivation_reason":"Maintenance"})
    assert resp.status_code==200,resp.text
    latest=client.get(f"{BASE}/boxes/{box['id']}").json()
    assert move_box(client,latest,current_space_id=slot).status_code==200
    assert pack(aggregation,current_box_id=box["id"]).status_code==200


def test_stale_box_preview_and_site_revocation(client,aggregation):
    site,role,(a,b)=setup_storage(client)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    box=move_box(client,register(client,site),current_space_id=a,assigned_space_id=a).json()
    path=f"{BASE}/boxes/{box['id']}"
    proposal={"current_space_id":b,"reason":"Move to the second slot"}
    preview=client.post(path+"/placement-preview",json=proposal).json()
    item=f"/api/v1/aggregations/{aggregation['id']}"
    result=client.post(item+"/location",headers={"If-Match":str(client.get(item).json()["version"])},
                       json={"current_box_id":box["id"],"reason":"Later packing"})
    assert result.status_code==200,result.text
    response=client.post(path+"/placement",headers={"If-Match":str(box["version"]),**request_id()},
                         json={**proposal,"review_token":preview["review_token"]})
    assert response.status_code==409,response.text
    assert client.get(item).json()["current_space_id"]==a
    for endpoint in ("/placement-options","/box-options"):
        opts=client.get(BASE+endpoint,params={"side":"current","limit":1})
        assert opts.status_code==200 and opts.json()["items"]
    grants=f"{BASE}/sites/{site['id']}/grants"
    assert client.delete(grants+f"/{role}/aggregation.location.change").status_code==204
    assert client.post(path+"/placement-preview",json=proposal).status_code==404
    assert not client.get(BASE+"/box-options",params={"side":"current"}).json()["items"]
    assert not client.get(BASE+"/placement-options").json()["items"]


def test_custody_outside_stops_inheritance_and_requires_live_evidence(client,aggregation):
    import pytest
    item=f"/api/v1/aggregations/{aggregation['id']}"
    child=client.post("/api/v1/aggregations",json={"parent_aggregation_id":aggregation["id"],"aggregation_number":"C","title":"Contents"}).json()
    site,role,(shelf,)=setup_storage(client,slots=False,count=1)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    _set_aggregation_acl(child["id"],role,{"aggregation.view","aggregation.location.change"})
    response=client.post(item+"/location",headers={"If-Match":str(client.get(item).json()["version"])},
                         json={"current_space_id":shelf,"assigned_space_id":shelf,"reason":"Initial placement"})
    assert response.status_code==200,response.text
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        worker=c.execute("SELECT user_id FROM user_role_assignments WHERE role_id=%s LIMIT 1",(role,)).fetchone()[0]
        c.execute("SELECT set_config('app.user_id',%s,true),set_config('app.physical_custody_change','authorized',true),set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Dispatched',true)",(str(worker),))
        custody=c.execute("INSERT INTO physical_custody(aggregation_id,custodian_id,last_space_id,taken_to) VALUES(%s,%s,%s,'Court') RETURNING id",
                      (aggregation["id"],worker,shelf)).fetchone()[0]
        c.execute("UPDATE aggregations SET current_space_id=-3 WHERE id=%s",(aggregation["id"],))
        c.commit()
        with pytest.raises(psycopg.IntegrityError),c.transaction():
            c.execute("UPDATE physical_custody SET received_at=now() WHERE id=%s",(custody,))
    current=client.get(f"/api/v1/aggregations/{child['id']}").json()
    assert current["effective_current_location"]=="Outside registered spaces"
    assert current["effective_assigned_location"].endswith("/SH1")


def test_box_contents_and_history_do_not_reveal_protected_items(client,aggregation):
    site,role,(a,b)=setup_storage(client)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    box=move_box(client,register(client,site),current_space_id=a,assigned_space_id=a).json()
    path=f"/api/v1/aggregations/{aggregation['id']}"
    body={"current_box_id":box["id"],"assigned_box_id":box["id"],"reason":"Pack"}
    header={"If-Match":str(client.get(path).json()["version"]),**request_id()}
    assert client.post(path+"/location",headers=header,json=body).status_code==200
    assert client.post(path+"/location",headers=header,json=body).status_code==200
    result=move_box(client,box,current_space_id=b)
    assert result.status_code==200,result.text
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        reasons=db.execute("SELECT reason,metadata->>'movement_reason' FROM event_history WHERE entity_type='physical_box' AND entity_id=%s AND operation='UPDATE' ORDER BY id",(box["id"],)).fetchall()
        assert reasons==[(None,"Move in archive"),(None,None)]
    members=f"{BASE}/boxes/{box['id']}/members"
    assert [v["id"] for v in client.get(members).json()["items"]]==[aggregation["id"]]
    route = f"{BASE}/nodes/{b}/holdings"
    data = client.get(route, params={"view":"aggregations","sort":"assigned"}).json()
    assert data["totals"] == {"boxes":1,"aggregations":1}
    row, = data["items"]
    assert row["current"]["box_code"] == box["code"] and row["title"] == aggregation["title"]
    assert row["current"]["address"] != row["assigned"]["address"]
    member, = client.get(members, params={"locations":True}).json()["items"]
    assert member["current"] == row["current"]
    assert any(e["operation"]=="UPDATE" and e["entity_type"]=="physical_box" for e in client.get(f"{BASE}/nodes/{b}/history").json()["items"])
    _set_aggregation_acl(aggregation["id"],role,set())
    assert not client.get(members).json()["items"]
    assert not client.get(members,params={"locations":True}).json()["items"]
    hidden = client.get(route, params={"view":"aggregations"}).json()
    assert hidden["items"] == [] and hidden["totals"] == {"boxes":1,"aggregations":0}
    assert client.get(f"{BASE}/nodes/{b}").json()["occupied"] is None
    capacity = client.get(f"{BASE}/nodes/{b}", params={"part": "capacity"}).json()
    assert capacity == dict(terminal_count=1, slot_count=1, occupied=None, reserved=None, available=None, full=None)
    slots = client.get(BASE + "/nodes", params={"parent_id": site["id"]}).json()["items"]
    assert [(r["id"], r["occupied"], r["reserved"]) for r in slots] == [(a, None, None), (b, None, None)]
    assert all(r["kind"]=="box" for r in client.get(f"{BASE}/nodes/{b}/holdings").json()["items"])
    assert client.post(f"{BASE}/boxes/{box['id']}/placement-preview",json={"current_space_id":a,"reason":"Return"}).status_code in (403,404)


def test_repack_selected_children_from_unplaced_boxes(client, aggregation):
    base = "/api/v1/aggregations"
    def child(name, parent=aggregation, medium="mixed"):
        response = client.post(base, json=dict(parent_aggregation_id=parent["id"], title=name,
                                               aggregation_number=name, medium=medium))
        assert response.status_code == 201, response.text
        return response.json()

    same, other, there, inherited, placed = [child(f"RP-{n}") for n in range(5)]
    nested = child("RP-nested", other)
    site, role, (shelf, _) = setup_storage(client, slots=False)
    access = {"aggregation.view", "aggregation.location.change"}
    for unit in (aggregation, same, other, there, inherited, placed, nested):
        _set_aggregation_acl(unit["id"], role, access)
    def box():
        r = client.post(BASE+"/boxes", json={"registering_role_id":role}, headers=request_id())
        assert r.status_code == 201, r.text
        return r.json()
    source, different, target = box(), register(client, site), box()
    def path(unit):
        return f"{base}/{unit['id']}"
    def get(unit):
        return client.get(path(unit)).json()
    def change(unit, **fields):
        return client.post(path(unit)+"/location", headers={"If-Match":str(get(unit)["version"])},
                           json={"reason":"Repack files", **fields})
    for unit, container in ((aggregation, source), (same, source), (other, different), (there, target)):
        r = change(unit, current_box_id=container["id"])
        assert r.status_code == 200, r.text
    assert change(placed, current_space_id=shelf).status_code == 200
    assert change(other, assigned_space_id=shelf).status_code == 200
    choices = f"{BASE}/aggregations/{aggregation['id']}/accompanying-options"
    params = {"destination_box_id":target["id"]}
    assert client.get(choices).json()["total"] == 0
    assert client.get(choices,params={"destination_box_id":source["id"]}).json()["total"] == 0
    def options(**paging):
        r = client.get(choices, params={**params, **paging})
        assert r.status_code == 200, r.text
        return r.json()
    for index, (unit, container) in enumerate(((same, source), (other, different))):
        data = options(limit=1, offset=index)
        assert data["total"] == 2 and data["has_more"] == (index == 0)
        assert data["origin"]["name"] == source["code"]
        row, = data["items"]
        assert row["id"] == unit["id"] and row["current_box_code"] == container["code"]
        assert row["current_address"] == "Awaiting box placement"
    selected = {k:row[k] for k in ("id","version")}
    move = dict(current_box_id=target["id"], accompanying=[selected])
    def preview(**overrides):
        return client.post(path(aggregation)+"/location-preview", json={**move, **overrides})
    assert preview(current_box_id=source["id"]).status_code == 422
    for invalid in (inherited, there, placed):
        assert preview(accompanying=[dict(id=invalid["id"],version=get(invalid)["version"])]).status_code == 409
    assert preview(accompanying=[selected,selected]).status_code == 409
    _set_aggregation_acl(other["id"], role, {"aggregation.view"})
    assert options()["total"] == 1 and preview().status_code in (403,404)
    _set_aggregation_acl(other["id"], role, access)
    assert change(aggregation, **move).status_code == 412
    selected["version"] = options()["items"][1]["version"]
    review = preview()
    assert review.status_code == 200, review.text
    assert {r["entity_id"] for r in review.json()["affected_descendants"]} == {
        other["id"], nested["id"], inherited["id"]}
    assert get(aggregation)["current_box_id"] == source["id"]
    assert get(other)["current_box_id"] == different["id"]
    result = change(aggregation, **move, review_token=review.json()["review_token"])
    assert result.status_code == 200, result.text
    for unit in (aggregation, other, there):
        assert get(unit)["current_box_id"] == target["id"]
    for unit in (inherited, nested):
        assert get(unit)["current_box_id"] is None
        assert get(unit)["effective_current_location"] == "Awaiting box placement"
    assert get(other)["assigned_space_id"] == shelf
    assert get(same)["current_box_id"] == source["id"]
    assert get(placed)["current_space_id"] == shelf


def test_repack_rechecks_box_access_and_rolls_back_full_destination(client, aggregation):
    unit = client.post("/api/v1/aggregations", json=dict(parent_aggregation_id=aggregation["id"],
                       aggregation_number="CH-PACK", title="Child")).json()
    site, role, _ = setup_storage(client, slots=False, count=1)
    second, _, _ = setup_storage(client, slots=False, count=1, role=role)
    parent, child = [f"/api/v1/aggregations/{u['id']}" for u in (aggregation, unit)]
    source, other, target = register(client,site), register(client,second), register(client,site)
    def move(path, box, **kwargs):
        return client.post(path+"/location", json=dict(current_box_id=box["id"],reason="Repack",**kwargs),
                           headers={"If-Match":str(client.get(path).json()["version"])})
    for item, path, box in ((aggregation,parent,source), (unit,child,other)):
        _set_aggregation_acl(item["id"],role,{"aggregation.view","aggregation.location.change"})
        r = move(path,box)
        assert r.status_code == 200, r.text
    choices = f"{BASE}/aggregations/{aggregation['id']}/accompanying-options"
    params = {"destination_box_id":target["id"]}
    row, = client.get(choices,params=params).json()["items"]
    selected = [{"id":row["id"], "version":row["version"]}]
    review = client.post(parent+"/location-preview", json=dict(current_box_id=target["id"],accompanying=selected))
    assert review.status_code == 200, review.text
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=1 WHERE id=%s",(site["id"],))
    failed = move(parent,target,accompanying=selected,review_token=review.json()["review_token"])
    assert failed.status_code in (409,422), failed.text
    assert client.get(parent).json()["current_box_id"] == source["id"]
    assert client.get(child).json()["current_box_id"] == other["id"]
    assert client.delete(f"{BASE}/sites/{second['id']}/grants/{role}/aggregation.location.change").status_code == 204
    hidden = client.get(choices,params=params)
    assert hidden.json()["total"] == 0 and other["code"] not in hidden.text
    assert client.get(choices,params={"destination_box_id":other["id"]}).status_code == 404
    assert move(parent,target,accompanying=selected).status_code == 409
    assert client.get(parent).json()["current_box_id"] == source["id"]


def test_separately_located_children_only_move_when_selected(client,aggregation):
    item=f"/api/v1/aggregations/{aggregation['id']}"
    kids=[client.post("/api/v1/aggregations",json={"parent_aggregation_id":aggregation["id"],"aggregation_number":"CH"+str(i),"title":"Child"}).json() for i in (1,2)]
    site,role,(a,b)=setup_storage(client,slots=False)
    paths=[f"/api/v1/aggregations/{v['id']}" for v in kids]
    def change(path,**fields):
        return client.post(path+"/location",headers={"If-Match":str(client.get(path).json()["version"])},
                           json={"reason":"Move selected cartons",**fields})
    for v,path in zip([aggregation,*kids],[item,*paths]):
        _set_aggregation_acl(v['id'],role,{"aggregation.view","aggregation.location.change"})
        r=change(path,current_space_id=a)
        assert r.status_code==200,r.text
    choices=f"{BASE}/aggregations/{aggregation['id']}/accompanying-options"
    options=client.get(choices).json()["items"]
    assert [r["id"] for r in options]==[v["id"] for v in kids]
    for offset in range(3):
        page = client.get(choices, params={"limit": 1, "offset": offset}).json()
        assert page["total"] == 2 and page["items"] == options[offset:offset+1]
        assert page["has_more"] == (offset == 0)
        assert page["origin"]["id"] == a and page["origin"]["name"] == "shelf"
    for permissions in ({"aggregation.view"}, set()):
        _set_aggregation_acl(kids[1]["id"], role, permissions)
        restricted = client.get(choices).json()
        assert restricted["total"] == 1 and restricted["items"] == options[:1]
        denied = {k:options[1][k] for k in ("id","version")}
        assert client.post(item+"/location-preview",json={"current_space_id":b,"accompanying":[denied]}).status_code in (403,404)
    _set_aggregation_acl(kids[1]["id"], role, {"aggregation.view","aggregation.location.change"})
    selected={k:options[0][k] for k in ("id","version")}
    preview=client.post(item+"/location-preview",json={"current_space_id":b,"accompanying":[selected]})
    assert preview.status_code==200 and preview.json()["affected_descendant_count"]==1,preview.text
    assert change(item,current_space_id=b,accompanying=[{**selected,"version":99999}]).status_code==412
    assert client.get(item).json()["current_space_id"]==a
    r=change(item,current_space_id=b,accompanying=[selected])
    assert r.status_code==200,r.text
    assert [client.get(p).json()["current_space_id"] for p in (item,*paths)]==[b,b,a]
    assert [r["id"] for r in client.get(choices).json()["items"]] == [selected["id"]]
    _set_aggregation_acl(aggregation['id'],role,{"aggregation.view"})
    assert client.get(choices).status_code in (403,404)


def test_cross_site_move_requires_both_sites_and_freezes_addresses(client,aggregation):
    from psycopg.rows import dict_row
    from .physical_storage_fixture import shelves
    site,role,(origin,)=setup_storage(client,slots=False,count=1)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    with psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row) as c:
        worker=c.execute("SELECT user_id FROM user_role_assignments WHERE role_id=%s",(role,)).fetchone()["user_id"]
        c.execute("SELECT set_config('app.user_id',%s,true)",(str(worker),))
        (dest,address),=shelves(c,"REMOTE",role=role)
        target_site=c.execute("SELECT site_id FROM spaces WHERE id=%s",(dest,)).fetchone()["site_id"]
    box=move_box(client,register(client,site),current_space_id=origin,assigned_space_id=origin).json()
    url=f"/api/v1/aggregations/{aggregation['id']}"
    r=client.post(url+"/location",headers={"If-Match":str(client.get(url).json()["version"])},
                  json={"current_box_id":box["id"],"assigned_box_id":box["id"],"reason":"Packing"})
    assert r.status_code==200,r.text
    move=move_box(client,box,current_space_id=dest)
    assert move.status_code==200,move.text
    moved=client.get(url).json()
    assert moved["current_location"]==address and moved["assigned_space_id"]==origin
    assert client.delete(f"{BASE}/sites/{target_site}/grants/{role}/aggregation.location.change").status_code==204
    assert move_box(client,move.json(),current_space_id=origin).status_code==404
    with psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row) as c:
        c.execute("SELECT set_config('app.user_id',%s,true)",(str(worker),))
        event=c.execute("""SELECT id FROM event_history WHERE entity_type='physical_box' AND entity_id=%s
            AND operation='UPDATE' ORDER BY id DESC LIMIT 1""",(box["id"],)).fetchone()["id"]
        def read():
            return c.execute("SELECT after_state,metadata FROM authorized_event_history WHERE id=%s",(event,)).fetchone()
        assert read()["after_state"]["current_address"]==address
        c.execute("SELECT set_config('app.user_id','0',true)")
        denied=read()
        assert denied is None or (not denied["after_state"] and denied["metadata"].get("redacted"))
        assert not c.execute("SELECT current_user_can_view_event_resource('physical_box',%s,NULL,NULL) AS allowed",(box["id"],)).fetchone()["allowed"]


def test_loose_storage_capacity_and_site_box_policy(client,aggregation):
    import pytest
    from psycopg.rows import dict_row
    extra=client.post("/api/v1/aggregations",json={"aggregation_number":"P2","title":"Second","classification_id":1}).json()
    site,role,(shelf,)=setup_storage(client,slots=False,count=1)
    for item in (aggregation,extra):
        _set_aggregation_acl(item["id"],role,{"aggregation.view","aggregation.location.change"})
    with psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row) as c:
        c.execute("UPDATE space_sites SET terminal_limit=1,box_usage='not_used' WHERE id=%s",(site["id"],))
    def move(row,**changes):
        url=f"/api/v1/aggregations/{row['id']}"
        return client.post(url+"/location",headers={"If-Match":str(client.get(url).json()["version"])},json={"reason":"Store separately",**changes})
    box=register(client,site)
    assert move_box(client,box,current_space_id=shelf).status_code in (409,422)
    assert move(aggregation,current_space_id=shelf,assigned_space_id=shelf).status_code==200
    assert client.get(f"{BASE}/nodes/{shelf}").json()["full"] is True
    check_capacity(client, site["id"], shelf)
    assert move(aggregation,current_space_id=-2).status_code==200
    assert move(extra,current_space_id=shelf).status_code in (409,422)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        with pytest.raises(psycopg.IntegrityError),c.transaction():
            c.execute("UPDATE space_sites SET box_usage='required' WHERE id=%s",(site["id"],))
        with pytest.raises(psycopg.IntegrityError),c.transaction():
            c.execute("UPDATE aggregations SET security_level_id=(SELECT id FROM security_levels ORDER BY level_number DESC LIMIT 1) WHERE id=%s",(aggregation["id"],))


def test_inherited_security_checks_cover_current_and_reserved_shelves(client, aggregation):
    import pytest

    _, role, (current, home, empty) = setup_storage(client, slots=False, count=3)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    path = f"/api/v1/aggregations/{aggregation['id']}"
    move = client.post(
        path + "/location",
        headers={"If-Match": str(client.get(path).json()["version"])},
        json={"current_space_id": current, "assigned_space_id": home, "reason": "Reserve a different shelf"},
    )
    assert move.status_code == 200, move.text
    with psycopg.connect(os.environ["DATABASE_URL"]) as db, db.transaction(force_rollback=True):
        child = db.execute("""
            INSERT INTO aggregations(aggregation_number,title,parent_aggregation_id,medium,owning_org_unit_id)
            SELECT 'INH','Inherited location',id,medium,owning_org_unit_id
            FROM aggregations WHERE id=%s RETURNING id""", (aggregation["id"],)).fetchone()[0]
        db.execute("""
            INSERT INTO records(record_number,title,aggregation_id,medium,owning_org_unit_id)
            SELECT 'INH-1','Enclosed record',id,'physical',owning_org_unit_id
            FROM aggregations WHERE id=%s""", (child,))
        assert db.execute(
            "SELECT current_id,assigned_id FROM physical_location_ids(%s)", (child,)
        ).fetchone() == (current, home)
        db.execute("SET CONSTRAINTS ALL IMMEDIATE")
        db.execute("SET CONSTRAINTS ALL DEFERRED")
        # Raise the parent first. The security level of a child cannot exceed that of its parent.
        high = db.execute("SELECT id FROM security_levels ORDER BY level_number DESC LIMIT 1").fetchone()[0]
        for unit in (aggregation["id"], child):
            db.execute("UPDATE aggregations SET security_level_id=%s WHERE id=%s", (high, unit))
        db.execute("UPDATE records SET security_level_id=%s WHERE aggregation_id=%s", (high, child))
        db.execute("SELECT physical_check_space_load(%s)", (empty,))
        for shelf in (current, home):
            with pytest.raises(psycopg.errors.CheckViolation, match="Stored material exceeds"), db.transaction():
                db.execute("SELECT physical_check_space_load(%s)", (shelf,))
        with pytest.raises(psycopg.errors.CheckViolation, match="Stored material exceeds"), db.transaction():
            db.execute("SET CONSTRAINTS physical_record_ceiling IMMEDIATE")


def test_new_inheriting_child_invalidates_review_and_hold_survives_move(client,aggregation):
    site,role,(first,second)=setup_storage(client,slots=False)
    path=f"/api/v1/aggregations/{aggregation['id']}"
    rights={"aggregation.view","aggregation.location.change"}
    _set_aggregation_acl(aggregation["id"],role,rights)
    def change(fields):
        return client.post(path+"/location",headers={"If-Match":str(client.get(path).json()["version"])},
                           json={**fields,"reason":"Verified shelf"})
    assert change({"current_space_id":first}).status_code==200
    fields={"current_space_id":second}
    review=client.post(path+"/location-preview",json=fields).json()["review_token"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        child=db.execute("""INSERT INTO aggregations(aggregation_number,title,parent_aggregation_id,medium,owning_org_unit_id)
            SELECT 'NEW-CH','New contents',id,medium,owning_org_unit_id FROM aggregations WHERE id=%s RETURNING id""",(aggregation["id"],)).fetchone()[0]
        db.execute("SELECT set_config('app.change_reason','Preserve the test file',true),set_config('app.user_id','1',true)")
        hold=db.execute("""INSERT INTO holds(code,name,valid_from,owner_user_id,preserve_resource_state)
            VALUES('P3','Preserve the file',now(),1,true) RETURNING id""").fetchone()[0]
        db.execute("INSERT INTO hold_aggregation_assignments(aggregation_id,hold_id) VALUES(%s,%s)",(aggregation["id"],hold))
    _set_aggregation_acl(child,role,rights)
    stale=change({**fields,"review_token":review})
    assert stale.status_code==409,stale.text
    assert client.get(path).json()["current_space_id"]==first
    latest=client.post(path+"/location-preview",json=fields).json()["review_token"]
    saved=change({**fields,"review_token":latest})
    assert saved.status_code==200,saved.text
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("SELECT resource_has_effective_hold('aggregation',%s)",(aggregation["id"],)).fetchone()[0]


def test_unpack_on_shelf_changes_membership_without_changing_home(client,aggregation):
    site,role,(here,)=setup_storage(client,slots=False,count=1)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    box=move_box(client,register(client,site),current_space_id=here,assigned_space_id=here).json()
    path=f"/api/v1/aggregations/{aggregation['id']}"
    def move(fields):
        return client.post(path+"/location",headers={"If-Match":str(client.get(path).json()["version"])},
                           json={**fields,"reason":"Check shelf contents"})
    assert move({"current_box_id":box["id"],"assigned_box_id":box["id"]}).status_code==200
    unpacked=move({"current_box_id":None}).json()
    assert unpacked["current_box_id"] is None and unpacked["assigned_box_id"]==box["id"]
    assert unpacked["current_space_id"]==unpacked["assigned_space_id"]==here
    member=client.get(f"{BASE}/boxes/{box['id']}/members").json()["items"][0]
    assert member["home"] and not member["present"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        before,after=db.execute("""SELECT metadata->'old',metadata->'new' FROM event_history WHERE entity_type='aggregation'
            AND entity_id=%s AND operation='RESOURCE_LOCATION_CHANGED' ORDER BY id DESC LIMIT 1""",(aggregation["id"],)).fetchone()
        assert before["current_box_code"]==box["code"] and after["current_box_code"] is None
        assert before["current_address"]==after["current_address"]


def test_filter_by_site_with_identical_shelf_codes(client):
    first, role, (a,) = setup_storage(client, slots=False, count=1)
    second, _, (b,) = setup_storage(client, slots=False, count=1, role=role)
    options = BASE+"/placement-options"
    for site, shelf in ((first, a), (second, b)):
        result = client.get(options, params={"site_code":site["code"].lower(),"kind":"shelf"})
        assert result.status_code == 200, result.text
        assert [(r["id"],r["address"]) for r in result.json()["items"]] == [(shelf,site["code"]+"/SH1")]
    assert client.get(options, params={"site_code":"NO-SUCH-SITE"}).json()["items"] == []


def test_metadata_box_access_is_independent_for_each_location(client, aggregation):
    current_site, role, _ = setup_storage(client, slots=False, count=1)
    home_site, _, (shelf,) = setup_storage(client, slots=False, count=1, role=role)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    current = register(client, current_site)
    home = register(client, home_site)
    assert move_box(client, home, assigned_space_id=shelf).status_code == 200
    unit = f"/api/v1/aggregations/{aggregation['id']}"
    change = client.post(unit+"/location", json={
        "current_box_id": current["id"], "assigned_box_id": home["id"], "reason": "Prepare shipment",
    }, headers={"If-Match": str(client.get(unit).json()["version"])})
    assert change.status_code == 200, change.text
    row = client.get(unit).json()
    assert row["can_view_current_box"] and row["can_view_assigned_box"]
    assert row["current_box_code"] == current["code"] and row["assigned_box_code"] == home["code"]
    path = f"{BASE}/boxes/{current['id']}"
    assert client.get(path).status_code == 200

    # Give a second user location access at one Site and view access at the other.
    from .test_global_privilege_enforcement import _account
    _, _, reader = _account(client, privileges=("aggregation.view", "spaces.view", "aggregation.location.change"))
    _set_aggregation_acl(aggregation["id"], reader, {"aggregation.view"})
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""INSERT INTO space_site_grants(site_id,role_id,permission_code)
            VALUES (%s,%s,'aggregation.location.change'), (%s,%s,'spaces.view')""",
                   (current_site["id"], reader, home_site["id"], reader))
    row = client.get(unit).json()
    assert row["current_box_code"] == current["code"] and not row["can_view_current_box"]
    assert row["can_view_assigned_box"] and client.get(f"{BASE}/boxes/{home['id']}").status_code == 200
    assert client.get(path).status_code == client.get(path+"/members").status_code == 404
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s
            AND permission_code='aggregation.location.change'""", (current_site["id"], reader))
    row = client.get(unit).json()
    assert row["current_box_code"] is None and row["current_box_id"] is None and not row["can_view_current_box"]
    assert row["can_view_assigned_box"]
    _set_aggregation_acl(aggregation["id"], reader, set())
    assert client.get(unit).status_code == 404


def test_pack_before_placement_then_receive_box(client, aggregation):
    child = client.post("/api/v1/aggregations", json={"parent_aggregation_id": aggregation["id"],
                        "aggregation_number": "SHIP", "title": "Transport documents"}).json()
    nested = client.post("/api/v1/aggregations",json={"parent_aggregation_id":child["id"],
                         "aggregation_number":"NESTED","title":"Box contents"}).json()
    enclosed = client.post("/api/v1/records",json={"aggregation_id":nested["id"],"record_number":"R-SHIP",
                           "medium":"physical","title":"Enclosed record"}).json()
    site, role, (home, arrival) = setup_storage(client, slots=False)
    from .test_phase7_mutation_authorization import _set_record_acl
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""INSERT INTO profile_privileges(profile_id,privilege_id) SELECT r.profile_id,p.id
            FROM roles r CROSS JOIN privileges p WHERE r.id=%s AND p.code='record.view'""",(role,))
    _set_record_acl(enclosed["id"],role,{"record.view"})
    for unit in (aggregation, child, nested):
        _set_aggregation_acl(unit["id"], role, {"aggregation.view", "aggregation.location.change"})
    path = f"/api/v1/aggregations/{child['id']}"
    parent = f"/api/v1/aggregations/{aggregation['id']}"
    def change(url, **values):
        return client.post(url+"/location", json={"reason":"Pack for transport", **values},
                           headers={"If-Match":str(client.get(url).json()["version"])})
    assert change(parent,current_space_id=home,assigned_space_id=home).status_code == 200
    box = register(client, site)
    def search(side, **params):
        result = client.get(BASE+"/box-options", params=dict(side=side, aggregation_id=child["id"], **params))
        assert result.status_code == 200, result.text
        return result.json()["items"]
    box_label = client.post(f"{BASE}/labels/box/{box['id']}").json()["payload"]
    item_label = client.post(f"{BASE}/labels/aggregation/{child['id']}").json()["payload"]
    scan_path = f"{BASE}/boxes/{box['id']}/packing-item"
    assert client.get(scan_path,params={"label":item_label}).json()["id"] == child["id"]
    assert client.get(scan_path,params={"label":box_label}).status_code == 404
    assert search("current",q=box_label)[0]["id"] == box["id"]
    option, = search("current", q=box["code"])
    assert option["id"] == box["id"] and option["space_id"] is None and option["restriction"] is None
    option, = search("assigned", q=box["code"])
    assert option["restriction"] == "no_box_home"
    assert search("assigned", q=box["code"][:-1].lower())[0]["id"] == box["id"]
    assert search("assigned", without_home=True)[0]["id"] == box["id"]
    assert search("assigned", q=box_label)[0]["id"] == box["id"]
    assert change(path,assigned_box_id=box["id"]).status_code in (404,422)
    assert change(path,current_box_id=box["id"],current_space_id=home).status_code == 422
    preview = client.post(path+"/location-preview", json={"current_box_id":box["id"]})
    assert preview.status_code == 200, preview.text
    assert preview.json()["current_address"] == "Awaiting box placement"
    assert {r["number"] for r in preview.json()["affected_descendants"]} == {"NESTED","R-SHIP"}
    saved = change(path,current_box_id=box["id"],review_token=preview.json()["review_token"])
    assert saved.status_code == 200, saved.text
    row = client.get(path).json()
    assert row["current_space_id"] is None and row["current_box_code"] == box["code"]
    assert row["can_view_current_box"] and not row["can_view_assigned_box"]
    assert row["effective_current_location"] == "Awaiting box placement"
    record_path = f"/api/v1/records/{enclosed['id']}"
    for target in (record_path, f"/api/v1/aggregations/{nested['id']}"):
        inherited = client.get(target).json()
        assert inherited["effective_current_location"] == "Awaiting box placement"
        assert inherited["effective_current_location_source_aggregation_id"] == child["id"]
        assert inherited["effective_assigned_location_source_aggregation_id"] == aggregation["id"]
    _set_aggregation_acl(child["id"], role, set())
    assert client.get(path).status_code == 404
    for target in (record_path, f"/api/v1/aggregations/{nested['id']}"):
        protected = client.get(target)
        assert protected.status_code == 200 and box["code"] not in protected.text
        assert protected.json()["effective_current_location_source_aggregation_id"] is None
        assert protected.json()["effective_assigned_location_source_aggregation_id"] == aggregation["id"]
    _set_aggregation_acl(child["id"], role, {"aggregation.view", "aggregation.location.change"})
    lookup = client.post("/api/v1/aggregations/search",json={"where":{"field":"effective_current_location",
                         "operator":"eq","value":"Awaiting box placement"},"offset":0,"limit":25})
    assert lookup.status_code == 200,lookup.text
    assert {r["id"] for r in lookup.json()["items"]} == {child["id"],nested["id"]}
    assert row["effective_assigned_location"].endswith("/SH1")
    assert client.get(f"{BASE}/boxes/{box['id']}").json()["can_delete"] is False
    assert client.get(f"{BASE}/boxes/{box['id']}/members").json()["items"][0]["id"] == child["id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=1 WHERE id=%s",(site["id"],))
    assert change(parent,current_box_id=box["id"]).status_code in (409,422)
    received = move_box(client,box,current_space_id=arrival)
    assert received.status_code == 200, received.text
    row = client.get(path).json()
    assert row["current_box_id"] == box["id"] and row["current_space_id"] == arrival
    assert row["can_view_current_box"] and row["current_box_code"] == box["code"]
    assert row["effective_assigned_location"].endswith("/SH1")
    assert row["effective_current_location"].endswith("/SH2")
    assert client.get(record_path).json()["effective_current_location"].endswith("/SH2")
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        events = db.execute("""SELECT metadata->'new'->>'current_address' FROM event_history
            WHERE entity_type='aggregation' AND entity_id=%s AND operation='RESOURCE_LOCATION_CHANGED' ORDER BY id""",
            (child["id"],)).fetchall()
        assert ("Awaiting box placement",) in events
    assert change(path,current_space_id=None).json()["effective_current_location"].endswith("/SH1")
    _set_aggregation_acl(child["id"],role,set())
    assert client.get(scan_path,params={"label":item_label}).status_code in (403,404)
    _set_aggregation_acl(child["id"],role,{"aggregation.view","aggregation.location.change"})
    assert client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/aggregation.location.change").status_code == 204
    assert client.get(scan_path,params={"label":item_label}).status_code == 404


def test_create_in_transport_box_and_revoke_site_access(client):
    site, role, _ = setup_storage(client,slots=False,count=1)
    box = register(client,site)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
            SELECT r.profile_id,p.id FROM roles r CROSS JOIN privileges p
            WHERE r.id=%s AND p.code='aggregation.create_root'""",(role,))
    payload = {"creator_acl_role_id":role,"classification_id":1,"aggregation_number":"TRANSPORT","title":"Transport",
               "location_reason":"Packed on creation","medium":"physical","current_box_id":box["id"]}
    response = client.post("/api/v1/aggregations",json=payload)
    assert response.status_code == 201,response.text
    assert response.json()["current_box_id"] == box["id"] and response.json()["current_space_id"] is None
    assert client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/aggregation.location.change").status_code == 204
    assert not client.get(BASE+"/box-options",params={"side":"current","q":box["code"]}).json()["items"]
    payload["aggregation_number"] += "-2"
    assert client.post("/api/v1/aggregations",json=payload).status_code == 404

def test_registration_sites_for_picker(client, aggregation):
    from .test_physical_space_foundation import site_payload, sign_in_space_viewer

    site, role, _ = setup_storage(client, slots=False, count=1)
    other, _, _ = setup_storage(client, slots=False, count=1, role=role)
    draft = client.post(BASE+"/sites", json=site_payload(role)).json()
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    path = BASE+"/box-registration-options"

    def options(**params):
        response = client.get(path, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    query = {"side":"current", "aggregation_id":aggregation["id"], "limit":1}
    first = options(**query)
    assert first["has_more"]
    second = options(**query, offset=1)
    assert not second["has_more"]
    assert {first["items"][0]["id"], second["items"][0]["id"]} == {site["id"], other["id"]}
    assert not options(q=draft["code"])["items"]
    assert options(q=site["code"].lower(), side="assigned")["items"][0]["id"] == site["id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        high = db.execute("SELECT id FROM security_levels ORDER BY level_number DESC LIMIT 1").fetchone()[0]
        db.execute("UPDATE space_sites SET box_usage='not_used' WHERE id=%s", (other["id"],))
    assert not options(security_level_id=high)["items"]
    assert not options(q=other["code"])["items"]
    assert client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/aggregation.location.change").status_code == 204
    assert not options(q=site["code"])["items"]
    sign_in_space_viewer(client)
    assert not options()["items"]
    assert client.post(f"{BASE}/sites/{site['id']}/boxes", headers=request_id()).status_code == 404
    assert client.get(path, params={"aggregation_id":aggregation["id"]}).status_code in (403,404)


def test_directory_orders_before_paging_and_returns_both_locations(client):
    site, _, (one, two) = setup_storage(client)
    boxes = [register(client, site) for _ in range(6)]
    assert move_box(client, boxes[-1], current_space_id=one, assigned_space_id=two).status_code == 200
    url = BASE + "/boxes"
    for sort in ("code", "assigned", "current", "capacity"):
        for desc in (False, True):
            params = dict(sort=sort, descending=desc, limit=5)
            first = client.get(url, params=params).json()
            last = client.get(url, params={**params, "offset":5}).json()
            assert first["total"] == last["total"] == 6
            assert first["has_more"] and not last["has_more"]
            rows = first["items"] + last["items"]
            expected = list(reversed(boxes)) if desc else boxes
            if not desc and sort in ("current", "assigned"):
                expected = [boxes[-1], *boxes[:-1]]
            assert [r["id"] for r in rows] == [b["id"] for b in expected]
            placed = next(r for r in rows if r["id"] == boxes[-1]["id"])
            assert placed["current_address"].endswith("/SL1") and placed["assigned_address"].endswith("/SL2")
            assert placed["current_name"] == placed["assigned_name"] == "slot"
    assert client.get(url, params={"sort":"other"}).status_code == 422
    assert client.get(url, params={"offset":10}).json() == {"items":[], "total":6, "has_more":False}


def test_box_full_status_does_not_depend_on_content_access(client, aggregation):
    other = client.post("/api/v1/aggregations", json={"classification_id":1,
        "aggregation_number":"PRIVATE-BOX-ITEM","title":"Confidential minutes"}).json()
    site, role, (shelf,) = setup_storage(client, slots=False, count=1)
    box = register(client, site)
    url = f"{BASE}/boxes/{box['id']}"
    awaiting = f"{BASE}/sites/{site['id']}/boxes"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=2 WHERE id=%s",(site["id"],))

    def check(visible, restricted, full, *, placed=False):
        details = client.get(url).json()
        assert details["full"] is full
        assert details["registration_name"] == (site.get("localized") or site)["name"]
        members = client.get(url+"/members",params=dict(locations=True,limit=1)).json()
        assert members["total"] == visible and members["restricted"] is restricted
        assert members["has_more"] == (visible > 1)
        if restricted:
            assert "PRIVATE-BOX-ITEM" not in str(members) and "Confidential minutes" not in str(members)
        if placed:
            path = f"{BASE}/nodes/{site['id']}/holdings"
            row, = client.get(path,params={"view":"boxes"}).json()["items"]
            preview = client.get(path).json()["items"]
            assert next(r for r in preview if r["kind"]=="box")["full"] is full
            assert details["current_name"] == row["current"]["name"]
        else:
            row, = client.get(awaiting,params={"view":"waiting","sort":"contents"}).json()["items"]
            assert row["member_count"] == visible and row["restricted"] is restricted
        assert row["full"] is full
        for order in ("code", "capacity"):
            entry, = client.get(BASE+"/boxes",params={"q":box["code"], "sort":order}).json()["items"]
            assert entry["full"] is full and entry["restricted"] is restricted
            assert entry["has_visible"] is bool(visible)
            if restricted:
                assert entry["occupied"] is entry["reserved"] is entry["box_limit"] is None
            else:
                assert entry["occupied"] + entry["reserved"] == visible and entry["box_limit"] == 2

    check(0, False, False)
    for item in (aggregation,other):
        _set_aggregation_acl(item["id"],role,{"aggregation.view","aggregation.location.change"})
        path = f"/api/v1/aggregations/{item['id']}"
        result = client.post(path+"/location",headers={"If-Match":str(client.get(path).json()["version"])},
                             json={"current_box_id":box["id"],"reason":"Pack for storage"})
        assert result.status_code == 200, result.text
    check(2, False, True)
    _set_aggregation_acl(other["id"],role,set())
    check(1, True, True)
    _set_aggregation_acl(aggregation["id"],role,set())
    check(0, True, True)
    for item in (aggregation,other):
        _set_aggregation_acl(item["id"],role,{"aggregation.view","aggregation.location.change"})
    result = move_box(client,box,current_space_id=shelf,assigned_space_id=shelf)
    assert result.status_code == 200, result.text
    _set_aggregation_acl(other["id"],role,set())
    check(1, True, True, placed=True)
    _set_aggregation_acl(other["id"],role,{"aggregation.view","aggregation.location.change"})
    for item, current in ((aggregation,box["id"]), (other,None)):
        path = f"/api/v1/aggregations/{item['id']}"
        changed = client.post(path+"/location",headers={"If-Match":str(client.get(path).json()["version"])},
                              json={"current_box_id":current,"assigned_box_id":box["id"],"reason":"Reserve home"})
        assert changed.status_code == 200, changed.text
    entry, = client.get(BASE+"/boxes",params={"q":box["code"]}).json()["items"]
    assert (entry["occupied"], entry["reserved"]) == (1, 1)
    _set_aggregation_acl(other["id"],role,set())
    check(1, True, True, placed=True)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=3 WHERE id=%s",(site["id"],))
    check(1, True, False, placed=True)


def test_concurrent_packing_before_placement_respects_site_limit(client,aggregation):
    second = client.post("/api/v1/aggregations",json={"classification_id":1,"aggregation_number":"LAST-PLACE","title":"Other unit"}).json()
    site, role, _ = setup_storage(client,slots=False,count=1)
    box = register(client,site)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=1 WHERE id=%s",(site["id"],))
    barrier = Barrier(2)
    for unit in (aggregation,second):
        _set_aggregation_acl(unit["id"],role,{"aggregation.view","aggregation.location.change"})
    def pack(unit):
        url = f"/api/v1/aggregations/{unit['id']}"
        version = client.get(url).json()["version"]
        barrier.wait(timeout=10)
        return client.post(url+"/location",headers={"If-Match":str(version)},
                           json={"current_box_id":box["id"],"reason":"Pack the last place"})
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(pack,(aggregation,second)))
    assert sorted(r.status_code for r in responses) in ([200,409],[200,422]),[r.text for r in responses]
    members = client.get(f"{BASE}/boxes/{box['id']}/members").json()["items"]
    assert len(members) == 1 and members[0]["present"]


def test_register_pack_and_receive_before_site_exists(client, aggregation):
    roles = client.get(BASE+"/setup-options/packing-roles").json()["items"]
    role = roles[0]["id"]
    assert client.get(BASE+"/nodes").json()["items"] == []
    assert client.get(BASE+"/box-registration-options").json()["before_site"]
    registration = {"registering_role_id":role}
    headers = request_id()
    response = client.post(BASE+"/boxes", json=registration, headers=headers)
    assert response.status_code == 201, response.text
    box = response.json()
    assert box["site_id"] is None and box["current_space_id"] is None and box["assigned_space_id"] is None
    assert client.post(BASE+"/boxes", json=registration, headers=headers).json()["id"] == box["id"]
    path = BASE+"/boxes/"+str(box["id"])
    label_path = BASE+"/labels/box/"+str(box["id"])
    label = client.post(label_path).json()
    assert label["payload"].startswith("W1-B-") and label["code"] == box["code"]
    assert client.get(BASE+"/boxes", params={"q":box["code"].lower()}).json()["items"][0]["id"] == box["id"]
    options = client.get(BASE+"/box-options",params={"side":"current","q":label["payload"]}).json()["items"]
    assert options[0]["restriction"] is None and options[0]["space_id"] is None
    assert client.get(BASE+"/box-options",params={"side":"assigned","q":box["code"]}).json()["items"][0]["restriction"] == "no_box_home"
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    unit = "/api/v1/aggregations/"+str(aggregation["id"])
    packed = client.post(unit+"/location", json={"current_box_id":box["id"],"reason":"Packed at the sending office"},
                         headers={"If-Match":str(client.get(unit).json()["version"])})
    assert packed.status_code == 200, packed.text
    assert packed.json()["effective_current_location"] == "Awaiting box placement"
    assert client.get(unit).json()["can_view_current_box"]
    assert client.get(path).json()["full"] is None
    entry, = client.get(BASE+"/boxes", params={"q":box["code"]}).json()["items"]
    assert entry["box_limit"] is entry["full"] is None
    assert (entry["occupied"], entry["reserved"]) == (1, 0)
    assert client.get(path+"/members").json()["items"][0]["id"] == aggregation["id"]
    assert client.delete(path,headers=request_id()).status_code != 204
    site,_,(shelf,) = setup_storage(client, slots=False, count=1,role=role)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_usage='not_used' WHERE id=%s",(site["id"],))
    assert move_box(client,box,current_space_id=shelf).status_code >= 400
    assert client.get(path).json()["site_id"] is None and client.get(unit).json()["current_space_id"] is None
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_usage='optional' WHERE id=%s",(site["id"],))
    placed = move_box(client,box,current_space_id=shelf)
    assert placed.status_code == 200, placed.text
    assert client.get(path).json()["site_id"] == site["id"]
    assert client.get(path).json()["full"] is False
    assert client.get(unit).json()["current_space_id"] == shelf
    assert client.post(label_path).json()["payload"] == label["payload"]


def test_first_home_checks_packed_contents_and_transfers_control(client, aggregation):
    from .test_phase7_mutation_authorization import _grant_principal, _login_as_phase7

    role = client.get(BASE+"/setup-options/packing-roles").json()["items"][0]["id"]
    box = client.post(BASE+"/boxes",json={"registering_role_id":role},headers=request_id()).json()
    path = BASE+"/boxes/"+str(box["id"])
    second = client.post("/api/v1/aggregations", json={"classification_id":1,"aggregation_number":"PACK-SECOND","title":"Second unit"}).json()
    for unit in (aggregation, second):
        _set_aggregation_acl(unit["id"],role,{"aggregation.view","aggregation.location.change"})
        url = "/api/v1/aggregations/"+str(unit["id"])
        result = client.post(url+"/location",json={"current_box_id":box["id"],"reason":"Pack for dispatch"},
                             headers={"If-Match":str(client.get(url).json()["version"])})
        assert result.status_code == 200, result.text
    site,_,(shelf,) = setup_storage(client, slots=False,count=1,role=role)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=1 WHERE id=%s",(site["id"],))
    assert move_box(client,box,assigned_space_id=shelf).status_code >= 400
    assert client.get(path).json()["site_id"] is None
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE space_sites SET box_limit=2 WHERE id=%s",(site["id"],))
    assert move_box(client,box,assigned_space_id=shelf).status_code == 200
    received = client.get(path).json()
    assert received["site_id"] == site["id"] and received["current_space_id"] is None
    _, receiver_role = _grant_principal({"spaces.view","aggregation.location.change"})
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("""INSERT INTO space_site_grants(site_id,role_id,permission_code)
            VALUES(%s,%s,'spaces.view'),(%s,%s,'aggregation.location.change')""",
            (site["id"],receiver_role,site["id"],receiver_role))
    _login_as_phase7(client)
    assert client.get(path).status_code == 200
    assert client.get(BASE+"/boxes",params={"q":box["code"]}).json()["items"][0]["id"] == box["id"]


def test_other_role_cannot_open_or_register_box(client):
    from .test_physical_space_foundation import manager

    role = client.get(BASE+"/setup-options/creating-roles").json()["items"][0]["id"]
    box = client.post(BASE+"/boxes",json={"registering_role_id":role},headers=request_id()).json()
    other = manager(client)
    assert other != role
    for order in ("code", "capacity", "current", "assigned"):
        assert client.get(BASE+"/boxes",params={"sort":order}).json() == {"items":[], "total":0, "has_more":False}
    assert not client.get(BASE+"/box-options",params={"side":"current","selected_id":box["id"]}).json()["items"]
    path = BASE+"/boxes/"+str(box["id"])
    assert client.get(path).status_code == 404
    assert client.put(path+"/external-reference",json={"external_reference":"X"},headers={"If-Match":str(box["version"])}).status_code == 404
    assert client.get(path+"/members").status_code == 404
    assert client.post(BASE+"/labels/box/"+str(box["id"])).status_code == 404
    assert client.post(BASE+"/boxes",json={"registering_role_id":role},headers=request_id()).status_code == 403
    assert client.delete(path,headers=request_id()).status_code == 404
    own = client.post(BASE+"/boxes",json={"registering_role_id":other},headers=request_id()).json()
    assert client.delete(BASE+"/boxes/"+str(own["id"]),headers=request_id()).status_code == 204


def test_manual_receipt_and_permanent_home(client, aggregation):
    site, role, (old, arrival) = setup_storage(client, slots=False)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    unit = f"/api/v1/aggregations/{aggregation['id']}"
    box = client.post(
        f"{BASE}/sites/{site['id']}/boxes", json={"external_reference": "Old-File/07"}, headers=request_id()
    ).json()
    other = register(client, site)
    path = f"{BASE}/boxes/{box['id']}"

    def options(**query):
        response = client.get(BASE + "/box-options", params=dict(side="assigned", **query))
        assert response.status_code == 200, response.text
        return response.json()["items"]

    assert options(q="file/0")[0]["id"] == box["id"]
    assert not options(q="%")
    for i, item in enumerate((box, other)):
        assert options(q="bx", offset=i, limit=1)[0]["id"] == item["id"]
    for change in ({"assigned_space_id": old}, {"current_box_id": box["id"]}):
        result = client.post(
            unit + "/location",
            json={**change, "reason": "Prepare shipment"},
            headers={"If-Match": str(client.get(unit).json()["version"])},
        )
        assert result.status_code == 200, result.text
    assert client.get(unit).json()["assigned_space_id"] == old
    temporary = dict(placement_mode="temporary", current_space_id=arrival)
    assert move_box(client, box, **temporary).status_code == 422
    assert (
        move_box(client, box, **temporary, assigned_space_id=arrival, physical_confirmed=True).status_code == 422
    )
    received = move_box(client, box, **temporary, physical_confirmed=True)
    assert received.status_code == 200, received.text
    assert options(selected_id=box["id"])[0]["current_space_id"] == arrival
    row = client.get(unit).json()
    assert (row["current_space_id"], row["assigned_space_id"], row["assigned_box_id"]) == (arrival, old, None)
    permanent = dict(placement_mode="permanent", current_space_id=arrival, assigned_space_id=arrival)
    impact = client.post(path + "/placement-preview", json={**permanent, "reason": "Keep here"}).json()
    assert impact["replaced_homes"] == impact["packed"] == 1
    assert impact["members"][0]["old_address"].endswith("/SH1")
    assert move_box(client, received.json(), **permanent).status_code == 422
    placed = move_box(client, received.json(), **permanent, physical_confirmed=True)
    assert placed.status_code == 200, placed.text
    row = client.get(unit).json()
    assert row["current_box_id"] == row["assigned_box_id"] == box["id"]
    assert row["current_space_id"] == row["assigned_space_id"] == arrival
    assert options(q="/sh2")[0]["id"] == box["id"]
    assert not options(without_home=True, selected_id=box["id"])


def test_permanent_placement_preserves_absent_current_location(client, aggregation):
    site, role, (old, target) = setup_storage(client)
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view", "aggregation.location.change"})
    box = move_box(client, register(client, site), current_space_id=old, assigned_space_id=old).json()
    path = f"{BASE}/boxes/{box['id']}"
    url = f"/api/v1/aggregations/{aggregation['id']}"
    result = client.post(
        url + "/location",
        headers={"If-Match": str(client.get(url).json()["version"])},
        json={"current_space_id": -2, "assigned_box_id": box["id"], "reason": "Keep the assigned box"},
    )
    assert result.status_code == 200, result.text
    payload = dict(
        current_space_id=target, assigned_space_id=target, placement_mode="permanent", reason="Move box"
    )
    review = client.post(path + "/placement-preview", json=payload).json()
    assert review["affected_members"] == 1 and review["packed"] == 0 and not review["members"][0]["present"]
    placed = move_box(client, box, **payload, physical_confirmed=True)
    assert placed.status_code == 200, placed.text
    row = client.get(url).json()
    assert row["current_space_id"] == -2 and row["current_box_id"] is None
    assert row["assigned_box_id"] == box["id"] and row["assigned_space_id"] == target
