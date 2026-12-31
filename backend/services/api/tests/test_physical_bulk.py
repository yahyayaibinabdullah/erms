"""Check the group through the same API that the storage workbench uses."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import os

import psycopg

from .test_physical_placement import BASE, register, move_box, setup_storage, _set_aggregation_acl


def key():
    return {"Idempotency-Key":str(uuid4())}


def payload(boxes, destinations, mode="relocate"):
    items = [{"kind":"box","id":b["id"]} for b in boxes]
    return dict(items=items,mode=mode,reason="Archive relocation",physical_confirmed=True,
                mappings=[{**i,"destination_id":d} for i,d in zip(items,destinations)])


def ok(reply):
    assert reply.status_code==200,reply.text
    return reply.json()


def reviewed(client,p):
    return {**p,"review_token":ok(client.post(BASE+"/bulk/preview",json=p))["review_token"]}


def commit(client,p,headers=None):
    if p["mode"]=="home" or p.get("physical_confirmed") is False:
        return client.post(BASE+"/bulk/confirm",json=p,headers=headers or key())
    from uuid import UUID, uuid5
    headers=headers or key()
    reply=client.post(BASE+"/moves",json={"proposal":p},headers=headers)
    for action in ("pick","place"):
        if reply.status_code!=200:
            return reply
        order=reply.json()
        token=uuid5(UUID(headers["Idempotency-Key"]),action)
        reply=client.post(f"{BASE}/moves/{order['id']}/actions",headers={"Idempotency-Key":str(token)},
            json=dict(action=action,confirmed=True,revision=order["revision"],version=order["version"],
                      numbers=list(range(1,order["count"]+1))))
    return reply


def test_modes_cross_site_and_retry(client):
    site,role,(a,b)=setup_storage(client)
    other,_,(d,)=setup_storage(client,count=1,role=role)
    box=ok(move_box(client,register(client,site),current_space_id=a,assigned_space_id=a))
    for mode,dest,expected in [("move",b,(b,a)),("home",d,(b,d)),("relocate",d,(d,d))]:
        assignment = payload([box], [dest], mode)
        assignment.pop("reason")
        p = reviewed(client, assignment)
        if mode=="relocate":
            assert commit(client,{**p,"physical_confirmed":False}).status_code==409
        headers=key()
        assert ok(commit(client,p,headers))==ok(commit(client,p,headers))
        row=ok(client.get(f"{BASE}/boxes/{box['id']}"))
        assert (row["current_space_id"],row["assigned_space_id"])==expected


def test_packed_box_takes_priority_over_old_home_and_absent_item_stays_away(client,aggregation):
    site,role,(a,b,d,e)=setup_storage(client,count=4)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    old,packed=[ok(move_box(client,register(client,site),current_space_id=s,assigned_space_id=s)) for s in (a,b)]
    path=f"/api/v1/aggregations/{aggregation['id']}"
    ok(client.post(path+"/location",headers={"If-Match":str(ok(client.get(path))["version"])},
                   json=dict(current_box_id=packed["id"],assigned_box_id=old["id"],reason="Pack for storage")))
    ok(commit(client,reviewed(client,payload([old,packed],[d,e]))))
    unit=ok(client.get(path))
    assert unit["current_box_id"]==unit["assigned_box_id"]==packed["id"]
    assert unit["current_space_id"]==unit["assigned_space_id"]==e
    ok(client.post(path+"/location",headers={"If-Match":str(unit["version"])},
                   json=dict(current_space_id=-2,reason="Missing at inventory")))
    ok(commit(client,reviewed(client,payload([packed],[a]))))
    unit=ok(client.get(path))
    assert unit["current_space_id"]==-2 and unit["current_box_id"] is None
    assert unit["assigned_space_id"]==a and unit["assigned_box_id"]==packed["id"]


def test_race_rolls_back_every_item_and_event(client):
    site,_,places=setup_storage(client,count=3)
    groups=[[register(client,site) for _ in range(2)] for _ in range(2)]
    staged=[reviewed(client,payload(group,[places[i],places[2]])) for i,group in enumerate(groups)]
    gate=Barrier(2)
    headers=[key(),key()]
    def run(i):
        gate.wait(timeout=10)
        return commit(client,staged[i],headers[i])
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(run,range(2)))
    assert sum(r.status_code==200 for r in results)==1,[r.text for r in results]
    loser=next(i for i,r in enumerate(results) if r.status_code!=200)
    assert results[loser].status_code in (409,422)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        assert c.execute("SELECT count(*) FROM event_history WHERE correlation_id=%s",(headers[loser]["Idempotency-Key"],)).fetchone()==(0,)
        assert c.execute("SELECT count(*) FROM physical_boxes WHERE id=ANY(%s) AND current_space_id IS NOT NULL",([b["id"] for b in groups[loser]],)).fetchone()==(0,)


def test_recommendations_gap_reservations_and_changed_order(client):
    site,_,places=setup_storage(client,count=5)
    boxes=[register(client,site) for _ in range(3)]
    ok(move_box(client,boxes[2],assigned_space_id=places[2]))
    group=payload(boxes[:2],places[:2])
    selection={k:group[k] for k in ("mode","items")}
    path=f"{BASE}/nodes/{site['id']}/recommendations"
    runs=ok(client.post(path,json=selection))
    assert [r["targets"] for r in runs["items"]]==[places[:2],places[3:]]
    assert ok(client.post(path+"?limit=1&offset=1",json=selection))["items"][0]["targets"]==places[3:]
    group["recommendation_scope"]=site["id"]
    p=reviewed(client,group)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("UPDATE spaces SET storage_order=7 WHERE id=%s",(places[1],))
    assert commit(client,p).status_code==409
    assert all(r["targets"]!=places[:2] for r in ok(client.post(path,json=selection))["items"])


def test_no_fit_without_capacity_or_grouping(client,aggregation):
    site,role,_=setup_storage(client,slots=False)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    p={"items":[{"kind":"aggregation","id":aggregation["id"]}],"mode":"relocate"}
    assert ok(client.post(f"{BASE}/nodes/{site['id']}/recommendations",json=p))["items"]==[]
    slots,_,places=setup_storage(client,role=role)
    path=f"{BASE}/nodes/{slots['id']}/recommendations"
    assert ok(client.post(path,json=p))["items"]==[]
    box=register(client,slots)
    p["items"].append({"kind":"box","id":box["id"]})
    p["grouping"]={str(aggregation["id"]):box["id"]}
    run=ok(client.post(path,json=p))["items"][0]
    assert run["targets"]==places[:1]
    op={**p,"mappings":[{k:row[k] for k in ("kind","id","destination_id")} for row in run["mappings"]],
        "recommendation_scope":slots["id"],"reason":"Pack and assign","physical_confirmed":True}
    ok(commit(client,reviewed(client,op)))


def test_same_slot_replacement_and_absent_membership(client,aggregation):
    site,role,(slot,)=setup_storage(client,count=1)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    old=ok(move_box(client,register(client,site),current_space_id=slot,assigned_space_id=slot))
    item=f"/api/v1/aggregations/{aggregation['id']}"
    for fields in [dict(current_box_id=old["id"],assigned_box_id=old["id"]),dict(current_space_id=-2)]:
        ok(client.post(item+"/location",json={**fields,"reason":"Confirm physical state"},headers={"If-Match":str(ok(client.get(item))["version"])}))
    new=register(client,site)
    base=f"{BASE}/boxes/{old['id']}"
    assert client.post(base+"/replacement-preview", json={"replacement_id":new["id"]}).status_code == 422
    p={"replacement_id":new["id"],"reason":"Torn container"}
    review=ok(client.post(base+"/replacement-preview",json=p))
    assert ok(client.get(base))["replaced_by_id"] is None
    p["review_token"]=review["review_token"]
    headers=key()
    assert ok(client.post(base+"/replace",json=p,headers=headers))==ok(client.post(base+"/replace",json=p,headers=headers))
    assert ok(client.get(base))["replacement"]["code"]==new["code"]
    assert ok(client.get(f"{BASE}/boxes/{new['id']}"))["previous_box"]["code"]==old["code"]
    unit=ok(client.get(item))
    assert unit["current_space_id"]==-2 and unit["current_box_id"] is None
    assert unit["assigned_box_id"]==new["id"] and unit["assigned_space_id"]==slot
    assert ok(client.get(f"{BASE}/nodes/{slot}"))["occupied"]==1
    assert move_box(client,old,current_space_id=slot).status_code==404
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        events=c.execute("""SELECT entity_id,after_state FROM event_history
            WHERE correlation_id=%s AND entity_type='physical_box'""",(headers["Idempotency-Key"],)).fetchall()
        snapshots=dict(events)
        assert snapshots[old["id"]]["replacement_code"]==new["code"]
        assert snapshots[new["id"]]["previous_box_code"]==old["code"]


def test_review_rechecks_source_membership_settings_and_permissions(client):
    source,role,(a,b)=setup_storage(client)
    target,_,(c,d)=setup_storage(client,role=role)
    original=ok(move_box(client,register(client,source),current_space_id=a,assigned_space_id=a))
    group={"source_id":source["id"],"subtree":True,"match":"both","mode":"home",
        "branches":[{"source_id":a,"destination_id":target["id"]}],
        "mappings":[{"kind":"box","id":original["id"],"destination_id":c}],"reason":"New return address"}
    assert ok(client.post(BASE+"/bulk/selection",json={**{k:group[k] for k in ("source_id","subtree","match","mode")}}))["count"]==1
    offered=reviewed(client,group)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("UPDATE space_sites SET box_limit=box_limit+1 WHERE id=%s",(target["id"],))
    assert commit(client,offered).status_code==409
    second=ok(move_box(client,register(client,source),current_space_id=b,assigned_space_id=b))
    assert commit(client,offered).status_code==409
    group["mappings"].append({"kind":"box","id":second["id"],"destination_id":d})
    offered=reviewed(client,group)
    # The two current and assigned locations must both match the direct source.
    direct={"source_id":source["id"],"subtree":False,"match":"both","mode":"home"}
    assert client.post(BASE+"/bulk/selection",json=direct).status_code==409
    grants=f"{BASE}/sites/{target['id']}/grants/{role}/aggregation.location.change"
    assert client.delete(grants).status_code==204
    assert commit(client,offered).status_code==404
    assert client.post(BASE+"/bulk/preview",json=group).status_code==404
    group_only={"items":[{"kind":"box","id":original["id"]}],"mode":"home"}
    assert client.post(f"{BASE}/nodes/{target['id']}/recommendations",json=group_only).status_code==404
    assert ok(client.get(f"{BASE}/boxes/{original['id']}"))["assigned_space_id"]==a


def test_duplicate_members_and_occupied_slot_exchange(client,aggregation):
    site,role,(a,b)=setup_storage(client)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    boxes=[ok(move_box(client,register(client,site),current_space_id=d,assigned_space_id=d)) for d in (a,b)]
    path=f"/api/v1/aggregations/{aggregation['id']}"
    ok(client.post(path+"/location",json={"assigned_box_id":boxes[0]["id"],"current_box_id":boxes[0]["id"],"reason":"Pack for exchange"},
                   headers={"If-Match":str(ok(client.get(path))["version"])}))
    p=payload(boxes,[b,a])
    p["items"].append({"kind":"aggregation","id":aggregation["id"]})
    r=ok(client.post(BASE+"/bulk/preview",json=p))
    assert r["count"]==3
    headers=key()
    ok(commit(client,{**p,"review_token":r["review_token"]},headers))
    row=ok(client.get(path))
    assert row["assigned_space_id"]==row["current_space_id"]==b
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        from uuid import UUID, uuid5
        release=UUID(headers["Idempotency-Key"])
        for correlation, count in ((release,0),(uuid5(release,"pick"),1),(uuid5(release,"place"),1)):
            assert c.execute("SELECT count(*) FROM event_history WHERE correlation_id=%s AND entity_type='aggregation'",
                             (correlation,)).fetchone()==(count,)


def test_denied_box_selection_replacement_and_retry(client):
    site,role,(a,b)=setup_storage(client)
    old,new=[register(client,site) for _ in range(2)]
    group=reviewed(client,payload([old],[a]))
    proof=key()
    ok(commit(client,group,proof))
    p={"replacement_id":new["id"],"reason":"Replace worn box"}
    path=f"{BASE}/boxes/{old['id']}"
    p["review_token"]=ok(client.post(path+"/replacement-preview",json=p))["review_token"]
    assert client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/aggregation.location.change").status_code==204
    assert commit(client,group,proof).status_code==404
    assert client.post(path+"/replace",json=p,headers=key()).status_code==404
    assert client.post(path+"/replacement-preview",json=p).status_code==404
    assert ok(client.get(BASE+"/bulk/box-options"))["items"]==[]
    assert client.post(BASE+"/bulk/selection",json={"source_id":site["id"],"mode":"home"}).status_code==404


def test_outside_custody_is_preserved_when_home_moves(client,aggregation):
    site,role,(a,b)=setup_storage(client,slots=False)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    path=f"/api/v1/aggregations/{aggregation['id']}"
    ok(client.post(path+"/location",json={"current_space_id":a,"assigned_space_id":a,"reason":"Archive"},
                   headers={"If-Match":str(ok(client.get(path))["version"])}))
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        user=c.execute("SELECT user_id FROM user_role_assignments WHERE role_id=%s LIMIT 1",(role,)).fetchone()[0]
        c.execute("SELECT set_config('app.user_id',%s,true),set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Test dispatch',true),set_config('app.physical_custody_change','authorized',true)",(str(user),))
        c.execute("INSERT INTO physical_custody(aggregation_id,custodian_id,last_space_id,taken_to) VALUES (%s,%s,%s,'Court')",(aggregation["id"],user,a))
        c.execute("UPDATE aggregations SET current_space_id=-3 WHERE id=%s",(aggregation["id"],))
    unit={"kind":"aggregation","id":aggregation["id"]}
    p={"mode":"move","items":[unit],"mappings":[{**unit,"destination_id":b}],"reason":"Change return destination"}
    assert client.post(BASE+"/bulk/preview",json=p).status_code==409
    ok(commit(client,reviewed(client,{**p,"mode":"home"})))
    row=ok(client.get(path))
    assert row["current_space_id"]==-3 and row["assigned_space_id"]==b
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        assert c.execute("SELECT custodian_id,taken_to,received_at FROM physical_custody WHERE aggregation_id=%s",(aggregation["id"],)).fetchone()==(user,"Court",None)


def test_shelf_allocation_checks_the_whole_group(client):
    site,role,places=setup_storage(client,slots=False,count=2)
    from psycopg.rows import dict_row
    from backend.services.api.physical_runs import runs
    with psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row) as c:
        c.execute("SELECT set_config('app.user_id',(SELECT user_id::text FROM user_role_assignments WHERE role_id=%s LIMIT 1),true)",(role,))
        c.execute("UPDATE space_sites SET terminal_limit=4 WHERE id=%s",(site["id"],))
        demand=[dict(ord=i,id=i+1,code="BX"+str(i+1),kind="box",members=size,load=size,ceiling=0)
                for i,size in enumerate((3,3,1,1))]
        found=runs(c,site["id"],demand,None,10,0)
        assert len(found)==1
        assert found[0]["targets"]==[places[0],places[1],places[0],places[1]]
        demand[-1].update(members=2,load=2)
        assert runs(c,site["id"],demand,None,10,0)==[]
        assert c.execute("SELECT physical_pack_run(ARRAY[3,3,2,2,2,2],ARRAY[2,1,1,1,1,1],ARRAY[2,1],7) AS bins").fetchone()["bins"] is not None


def test_recommendations_include_box_members_but_do_not_repack_absent_items(client,aggregation):
    site,role,places=setup_storage(client,count=3)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    old=ok(move_box(client,register(client,site),current_space_id=places[0],assigned_space_id=places[0]))
    path=f"/api/v1/aggregations/{aggregation['id']}"
    ok(client.post(path+"/location",json={"assigned_box_id":old["id"],"current_box_id":old["id"],"reason":"Pack"},
                   headers={"If-Match":str(ok(client.get(path))["version"])}))
    p={"items":[{"kind":"box","id":old["id"]},{"kind":"aggregation","id":aggregation["id"]}],"mode":"relocate"}
    result=ok(client.post(f"{BASE}/nodes/{site['id']}/recommendations",json=p))
    assert [r["targets"] for r in result["items"]]==[[places[1]],[places[2]]]
    assert all(r["mappings"][0]["required"]==1 for r in result["items"])


def test_recommendations_check_all_selected_boxes_and_members(client, aggregation):
    """A hidden member must prevent a partial recommendation."""
    created = client.post("/api/v1/aggregations", json=dict(
        title="Second member", classification_id=1, aggregation_number="MOVE-2"))
    assert created.status_code == 201, created.text
    child = created.json()
    site, role, places = setup_storage(client, count=4)
    path = f"{BASE}/nodes/{site['id']}/recommendations"
    boxes = [register(client, site) for _ in range(2)]
    for unit, box in zip((aggregation, child), boxes):
        k = unit["id"]
        _set_aggregation_acl(k, role, {"aggregation.view", "aggregation.location.change"})
        url = f"/api/v1/aggregations/{k}"
        ok(client.post(url + "/location", json={"current_box_id": box["id"], "reason": "Pack"},
                       headers={"If-Match": str(ok(client.get(url))["version"])}))
    request = {"mode": "relocate", "items": [{"kind": "box", "id": b["id"]} for b in boxes]}
    page = ok(client.post(path, params={"limit": 1}, json=request))
    assert page["has_more"] and page["items"][0]["targets"] == places[:2]
    assert [r["id"] for r in page["items"][0]["mappings"]] == [b["id"] for b in boxes]
    # The child inherits its parent's movement. It has its own access rules.
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        nested = db.execute("""INSERT INTO aggregations
            (aggregation_number,title,parent_aggregation_id,medium,owning_org_unit_id)
            SELECT 'MOVE-3','Nested member',id,medium,owning_org_unit_id FROM aggregations
            WHERE id=%s RETURNING id""", (child["id"],)).fetchone()[0]
    _set_aggregation_acl(nested, role, set())
    assert client.post(path, json=request).status_code == 403
    _set_aggregation_acl(nested, role, {"aggregation.view"})
    assert ok(client.post(path, json=request))["items"][0]["targets"] == places[:2]
    _set_aggregation_acl(child["id"], role, {"aggregation.view"})
    assert client.post(path, json=request).status_code == 403
    _set_aggregation_acl(child["id"], role, set())
    assert client.post(path, json=request).status_code == 404
