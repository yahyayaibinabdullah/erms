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


def move_box(client,box,**changes):
    payload={"reason":"Move in archive",**changes}
    review=client.post(f"{BASE}/boxes/{box['id']}/placement-preview",json=payload)
    if review.status_code!=200:
        return review
    payload["review_token"]=review.json()["review_token"]
    return client.post(f"{BASE}/boxes/{box['id']}/placement",json=payload,
        headers={"If-Match":str(box["version"]),**request_id()})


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
    assert any(e["operation"]=="UPDATE" and e["entity_type"]=="physical_box" for e in client.get(f"{BASE}/nodes/{b}/history").json()["items"])
    _set_aggregation_acl(aggregation["id"],role,set())
    assert not client.get(members).json()["items"]
    assert client.get(f"{BASE}/nodes/{b}").json()["occupied"] is None
    assert all(r["kind"]=="box" for r in client.get(f"{BASE}/nodes/{b}/holdings").json()["items"])
    assert client.post(f"{BASE}/boxes/{box['id']}/placement-preview",json={"current_space_id":a,"reason":"Return"}).status_code in (403,404)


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
    selected={k:options[0][k] for k in ("id","version")}
    preview=client.post(item+"/location-preview",json={"current_space_id":b,"accompanying":[selected]})
    assert preview.status_code==200 and preview.json()["affected_descendant_count"]==1,preview.text
    assert change(item,current_space_id=b,accompanying=[{**selected,"version":99999}]).status_code==412
    assert client.get(item).json()["current_space_id"]==a
    r=change(item,current_space_id=b,accompanying=[selected])
    assert r.status_code==200,r.text
    assert [client.get(p).json()["current_space_id"] for p in (item,*paths)]==[b,b,a]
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
    assert move(aggregation,current_space_id=-2).status_code==200
    assert move(extra,current_space_id=shelf).status_code in (409,422)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        with pytest.raises(psycopg.IntegrityError),c.transaction():
            c.execute("UPDATE space_sites SET box_usage='required' WHERE id=%s",(site["id"],))
        with pytest.raises(psycopg.IntegrityError),c.transaction():
            c.execute("UPDATE aggregations SET security_level_id=(SELECT id FROM security_levels ORDER BY level_number DESC LIMIT 1) WHERE id=%s",(aggregation["id"],))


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
