"""Exercise the scanner through the authenticated API on a disposable database."""
from datetime import datetime, timezone
import os
from uuid import UUID,uuid4

import psycopg

from .test_physical_bulk import ok
from .test_physical_placement import BASE, setup_storage, register, move_box, _set_aggregation_acl


def label(c,kind,key=None):
    return ok(c.post(f"{BASE}/labels/{kind}"+(f"/{key}" if key is not None else "")))


class Work:
    def __init__(self,c,site,action,**options):
        self.c=c
        key=uuid4()
        self.path=f"{BASE}/scan-sessions/{key}"
        self.state=ok(c.put(f"{BASE}/sites/{site['id']}/scan-sessions/{key}",json=dict(action=action,**options)))

    def post(self,name,**values):
        return self.c.post(self.path+"/"+name,json=dict(version=self.state["version"],**values))

    def add(self,code):
        return self.post("input",event_id=str(uuid4()),value=code,observed_at=datetime.now(timezone.utc).isoformat())

    def take(self,code):
        self.state=ok(self.add(code))
        return self.state

    def finish(self,**opts):
        self.state=ok(self.post("step",action="finish",**opts))

    def review(self,reason="Survey"):
        return ok(self.post("review",reason=reason))

    def save(self,token,reason="Survey"):
        body=dict(version=self.state["version"],reason=reason,token=token,command_id=str(uuid4()))
        if self.state["mode"]=="relocate":
            body["physical_confirmed"]=True
        self.state=ok(self.c.post(self.path+"/confirm",json=body))
        assert ok(self.c.post(self.path+"/confirm",json=body))==self.state


def test_inventory_preserves_placement_and_separates_box_evidence(client,aggregation):
    site,role,(a,b)=setup_storage(client)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    box=ok(move_box(client,register(client,site),assigned_space_id=a,current_space_id=a))
    item="/api/v1/aggregations/"+str(aggregation["id"])
    prev=ok(client.get(item))
    saved=ok(client.post(item+"/location",headers={"If-Match":str(prev["version"])},
        json=dict(current_box_id=box["id"],assigned_box_id=box["id"],reason="Pack")))
    dest=label(client,"space",a)
    container=label(client,"box",box["id"])
    badge=label(client,"worker")
    w=Work(client,site,"inventory")
    assert w.add(container["payload"]).status_code==409
    w.take(dest["payload"])
    assert len(w.state["items"])==2
    w.take(container["payload"])
    assert w.add(container["payload"]).status_code==409
    assert w.take("unrecognized")["unresolved"]==1
    assert ok(client.get(w.path))["count"]==1
    page=ok(client.get(w.path,params={"offset":1,"limit":1}))
    assert len(page["items"])==1 and (page["found"],page["unscanned"],page["elsewhere"])==(1,1,0)
    w.finish()
    assert w.add(dest["payload"]).status_code==409
    w.take(badge["payload"])
    assert w.state["step"]=="review"
    w.save(w.review()["token"])
    assert w.state["incomplete"]
    assert {r["kind"]:r["outcome"] for r in w.state["items"]}=={"box":"found","aggregation":"unscanned"}
    assert ok(client.get(item))["version"]==saved["version"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        assert conn.execute("""SELECT count(*) FROM event_history WHERE operation='INVENTORY_OBSERVATION'
            AND metadata->>'scan_session_id'=%s AND (metadata->>'verified_worker_id')::bigint=actor_user_id""",(w.state["id"],)).fetchone()==(2,)


def test_multiple_destinations_and_atomic_failure(client):
    site,_,(a,b)=setup_storage(client)
    boxes=[register(client,site) for _ in range(3)]
    w=Work(client,site,"move")
    assert w.post("step",action="resume").status_code==409
    for i,d in enumerate((a,b)):
        if i:
            w.state=ok(w.post("step",action="destination"))
            w.state=ok(w.post("step",action="resume"))
            assert w.state["step"]=="items" and w.state["count"]==1
            w.state=ok(w.post("step",action="destination"))
        w.take(label(client,"space",d)["payload"])
        w.take(label(client,"box",boxes[i]["id"])["payload"])
    w.finish()
    w.take(label(client,"worker")["payload"])
    token=w.review()["token"]
    occupied=ok(move_box(client,boxes[2],current_space_id=b))
    assert w.post("confirm",reason="Survey",token=token,command_id=str(uuid4())).status_code in (409,422)
    for bx in boxes[:2]:
        assert ok(client.get(f"{BASE}/boxes/{bx['id']}"))["current_space_id"] is None
    ok(move_box(client,occupied,current_space_id=None))
    w.save(w.review(reason="")["token"], reason="")
    assert [ok(client.get(f"{BASE}/boxes/{bx['id']}"))["current_space_id"] for bx in boxes[:2]]==[a,b]


def test_reprint_and_retired_identifiers(client):
    site,_,(a,b)=setup_storage(client)
    first=label(client,"space",a)
    assert first["qr"]!=first["bars"] and all(first[k].startswith("data:image/svg+xml;base64,") for k in ("qr","bars"))
    w=Work(client,site,"reprint")
    w.take(first["payload"])
    w.finish()
    w.save(w.review()["token"])
    assert w.state["label"]==first
    ok(client.post(f"{BASE}/labels/space/{a}/retire",json={"identifier":str(UUID(hex=first["payload"].split("-")[-1]))}))
    assert label(client,"space",a)["payload"]!=first["payload"]
    w=Work(client,site,"inventory")
    assert w.add(first["payload"]).status_code==404
    assert w.state["step"]=="space"


def test_label_symbols_decode_on_an_independent_reader(client):
    import base64
    import io
    import shutil
    import subprocess
    import pytest
    from PIL import Image
    import zxingcpp
    converter=shutil.which("rsvg-convert")
    if not converter:
        pytest.skip("Install librsvg to rasterize the print artwork.")
    site,_,(a,b)=setup_storage(client)
    data=label(client,"space",a)
    for name,fmt in (("qr",zxingcpp.BarcodeFormat.QRCode),("bars",zxingcpp.BarcodeFormat.Code128)):
        svg=base64.b64decode(data[name].partition(",")[2])
        png=subprocess.run([converter,"--zoom=3","--background-color=white"],input=svg,capture_output=True,check=True).stdout
        result=zxingcpp.read_barcode(Image.open(io.BytesIO(png)))
        assert result and result.format==fmt and result.text==data["payload"]


def test_scanned_replacement_and_mixed_selection(client,aggregation):
    site,role,(a,b)=setup_storage(client)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    old=ok(move_box(client,register(client,site),current_space_id=a,assigned_space_id=a))
    new=register(client,site)
    item="/api/v1/aggregations/"+str(aggregation["id"])
    ok(client.post(item+"/location",headers={"If-Match":str(ok(client.get(item))["version"])},
        json=dict(current_box_id=old["id"],assigned_box_id=old["id"],reason="Pack")))
    w=Work(client,site,"move")
    w.take(label(client,"space",b)["payload"])
    container=label(client,"box",old["id"])["payload"]
    body=dict(event_id=str(uuid4()),version=w.state["version"],value=container,observed_at=datetime.now(timezone.utc).isoformat())
    w.state=ok(client.post(w.path+"/input",json=body))
    assert ok(client.post(w.path+"/input",json=body))==w.state
    w.take(label(client,"aggregation",aggregation["id"])["payload"])
    assert w.state["count"]==1
    w.finish()
    badge=label(client,"worker")["payload"]
    w.take(badge)
    review=w.review()
    assert len(review["effects"]["items"])==2
    w.save(review["token"])
    w=Work(client,site,"replace")
    w.take(container)
    w.take(label(client,"box",new["id"])["payload"])
    w.take(badge)
    assert w.post("review", reason="  ").status_code in (409, 422)
    w.save(w.review()["token"])
    row=ok(client.get(item))
    assert (row["current_box_id"],row["assigned_box_id"])==(new["id"],new["id"])
    w=Work(client,site,"reprint")
    assert w.add(container).status_code==404


def test_scoped_session_discrepancies_and_governed_correction(client,aggregation):
    site,role,(a,b)=setup_storage(client,slots=False)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    item="/api/v1/aggregations/"+str(aggregation["id"])
    unit=aggregation["id"]
    ok(client.post(item+"/location",headers={"If-Match":str(ok(client.get(item))["version"])},
        json=dict(current_space_id=a,assigned_space_id=a,reason="File at home")))
    badge=label(client,"worker")["payload"]
    w=Work(client,site,"inventory",subtree=True)
    w.take(label(client,"space",site["id"])["payload"])
    ok(client.post(item+"/location",headers={"If-Match":str(ok(client.get(item))["version"])},
        json=dict(current_space_id=b,reason="Move after the manifest")))
    w.finish()
    w.take(badge)
    result=w.review()
    assert result["manifest_changed"]
    w.save(result["token"])
    evidence=f"{BASE}/nodes/{site['id']}/inventories/{w.state['id']}"
    assert ok(client.get(evidence))["items"][0]["outcome"]=="unscanned"
    patch=dict(current_space_id=-2)
    preview=ok(client.post(item+"/location-preview",json=patch))
    hdr={"If-Match":str(ok(client.get(item))["version"]),"Idempotency-Key":str(uuid4())}
    route=w.path+f"/corrections/{unit}"
    ordinary = dict(current_space_id=a)
    review = ok(client.post(item+"/location-preview", json=ordinary))
    assert review["reason_policy"] == "omit"
    assert client.post(route,headers=hdr,json={**ordinary,"review_token":review["review_token"]}).status_code==422
    assert client.post(route,headers=hdr,json={**patch,"review_token":preview["review_token"]}).status_code==422
    assert ok(client.post(route,headers=hdr,json={**patch,"review_token":preview["review_token"],"reason":"Shelf checked"}))["current_space_id"]==-2
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        other=db.execute("""INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id)
            SELECT org_unit_id,'SECOND-MANAGER','Second manager',profile_id,security_level_id FROM roles WHERE id=%s RETURNING id""",(role,)).fetchone()[0]
        db.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES (1,%s)",(other,))
    assert client.put(f"{BASE}/sites/{site['id']}/grants/{other}/spaces.administer").status_code in (200,204)
    assert client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/spaces.administer").status_code==204
    assert client.get(evidence).status_code==404
    assert client.get(w.path).status_code==404
    assert client.post(route,headers=hdr,json={**patch,"review_token":preview["review_token"],"reason":"Shelf checked"}).status_code==404
    assert client.put(f"{BASE}/sites/{site['id']}/scan-sessions/{uuid4()}",json={"action":"inventory"}).status_code==404


def test_other_worker_badge_and_owner_scope(client):
    # The signed-in account changes when the Site fixture assigns the Site manager.
    different=label(client,"worker")["payload"]
    site,_,(a,b)=setup_storage(client)
    current=label(client,"worker")["payload"]
    assert current!=different
    assert current=="W1-W-"+UUID(current[5:]).hex.upper()
    assert label(client,"worker")["payload"]==current
    w=Work(client,site,"inventory")
    w.take(label(client,"space",a)["payload"])
    w.finish()
    assert w.add(different).status_code==409
    assert ok(client.get(w.path))["worker"] is None
    w.take(current)
    w.save(w.review()["token"])
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token",None)
    assert client.post("/api/v1/auth/login",json={"email":"admin@test.invalid","password":"Temporary-Test-Password-123!"}).status_code==200
    client.headers["X-CSRF-Token"]=client.cookies["erms_csrf"]
    for method,suffix,body in (("get","",None),("post","/step",dict(version=1,action="cancel")),
        ("post","/review",dict(version=1)),("post","/input",dict(version=1,event_id=str(uuid4()),
            observed_at=datetime.now(timezone.utc).isoformat(),value=current)),
        ("post","/confirm",dict(version=1,token="old",command_id=str(uuid4())))):
        resp=getattr(client,method)(w.path+suffix,**({} if body is None else {"json":body}))
        assert resp.status_code==404


def test_restricted_manifest_hides_identity_and_counts(client,aggregation):
    site,role,(a,b)=setup_storage(client,slots=False)
    unit=aggregation["id"]
    _set_aggregation_acl(unit,role,{"aggregation.view","aggregation.location.change"})
    item="/api/v1/aggregations/"+str(unit)
    ok(client.post(item+"/location",headers={"If-Match":str(ok(client.get(item))["version"])},
        json=dict(current_space_id=a,reason="Place on shelf")))
    code=label(client,"aggregation",unit)["payload"]
    _set_aggregation_acl(unit,role,set())
    w=Work(client,site,"inventory")
    w.take(label(client,"space",a)["payload"])
    assert w.state["items"]==[] and w.state["limited"] and w.state["count"]==0
    assert w.state["found"]==w.state["unscanned"]==w.state["elsewhere"]==0
    assert w.take(code)["feedback"]=="scan_unavailable"
    assert w.state["items"]==[]
    w.finish()
    w.take(label(client,"worker")["payload"])
    w.save(w.review()["token"])
    data=ok(client.get(f"{BASE}/nodes/{a}/inventories/{w.state['id']}"))
    assert data["limited"] and data["incomplete"] and not data["items"]
    assert client.post(f"{BASE}/labels/aggregation/{unit}").status_code in (403,404)


def test_scanned_and_manual_confirmation_compete_for_one_slot(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from .test_physical_bulk import payload,reviewed,commit
    site,_,(a,b)=setup_storage(client)
    manual,left,right=[register(client,site) for _ in range(3)]
    p=reviewed(client,payload([manual],[b]))
    w=Work(client,site,"move")
    for i,(target,box) in enumerate(((a,left),(b,right))):
        if i:
            w.state=ok(w.post("step",action="destination"))
        w.take(label(client,"space",target)["payload"])
        w.take(label(client,"box",box["id"])["payload"])
    w.finish()
    w.take(label(client,"worker")["payload"])
    token=w.review()["token"]
    gate=Barrier(2)
    def submit(index):
        gate.wait(timeout=10)
        return commit(client,p) if index else w.post("confirm",reason="Survey",token=token,command_id=str(uuid4()))
    with ThreadPoolExecutor(2) as pool:
        scanned,manual_result=pool.map(submit,range(2))
    assert sorted([scanned.status_code,manual_result.status_code]) in ([200,409],[200,422])
    expected=[None,a,b] if scanned.status_code==200 else [b,None,None]
    assert [ok(client.get(f"{BASE}/boxes/{item['id']}"))["current_space_id"] for item in (manual,left,right)]==expected


def test_clean_survey_is_immutable_and_reports_elsewhere(client):
    import pytest
    site,_,(a,b)=setup_storage(client)
    box=ok(move_box(client,register(client,site),current_space_id=b))
    w=Work(client,site,"inventory")
    w.take(label(client,"space",a)["payload"])
    result=w.take(label(client,"box",box["id"])["payload"])
    assert result["items"][0]["outcome"]=="elsewhere"
    w.finish()
    w.take(label(client,"worker")["payload"])
    w.save(w.review()["token"])
    detail=ok(client.get(f"{BASE}/nodes/{a}"))
    assert detail["last_inventory"]==w.state["completed_at"]
    assert ok(client.get(f"{BASE}/boxes/{box['id']}"))["current_space_id"]==b
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        with pytest.raises(psycopg.errors.CheckViolation),db.transaction():
            db.execute("DELETE FROM physical_scan_items WHERE session_id=%s",(w.state["id"],))
        with pytest.raises(psycopg.errors.CheckViolation),db.transaction():
            db.execute("UPDATE physical_scan_sessions SET step='items' WHERE id=%s",(w.state["id"],))


def test_explicit_scanned_packing_and_slot_mapping(client,aggregation):
    site,role,(a,b)=setup_storage(client)
    unit=aggregation["id"]
    _set_aggregation_acl(unit,role,{"aggregation.view","aggregation.location.change"})
    box=register(client,site)
    w=Work(client,site,"move",mode="relocate")
    w.take(label(client,"space",a)["payload"])
    w.take(label(client,"box",box["id"])["payload"])
    w.take(label(client,"aggregation",unit)["payload"])
    route=w.path+f"/packing/{unit}"
    w.state=ok(client.put(route,json=dict(version=w.state["version"],box_id=box["id"])))
    assert w.state["count"]==1
    w.finish()
    w.take(label(client,"worker")["payload"])
    w.save(w.review()["token"])
    row=ok(client.get(f"/api/v1/aggregations/{unit}"))
    assert (row["assigned_box_id"],row["current_box_id"])==(box["id"],box["id"])
    assert (row["assigned_space_id"],row["current_space_id"])==(a,a)
    assert client.put(route,json=dict(version=w.state["version"],box_id=None)).status_code==409


def test_historical_box_evidence_keeps_code_and_respects_recorded_sites(client):
    local,role,(a,b)=setup_storage(client)
    other,_,(remote,)=setup_storage(client,count=1,role=role)
    box=ok(move_box(client,register(client,other),current_space_id=remote))
    w=Work(client,local,"inventory")
    w.take(label(client,"space",a)["payload"])
    w.take(label(client,"box",box["id"])["payload"])
    w.finish()
    w.take(label(client,"worker")["payload"])
    w.save(w.review()["token"])
    evidence=f"{BASE}/nodes/{a}/inventories/{w.state['id']}"
    assert ok(client.get(evidence))["items"][0]["code"]==box["code"]
    ok(move_box(client,box,current_space_id=None))
    assert client.delete(f"{BASE}/sites/{other['id']}/boxes/{box['id']}",headers={"Idempotency-Key":str(uuid4())}).status_code==204
    assert ok(client.get(evidence))["items"][0]["code"]==box["code"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        other_role=db.execute("""INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id)
            SELECT org_unit_id,'REMOTE-ADMIN','Remote manager',profile_id,security_level_id FROM roles WHERE id=%s RETURNING id""",(role,)).fetchone()[0]
        db.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES (1,%s)",(other_role,))
    assert client.put(f"{BASE}/sites/{other['id']}/grants/{other_role}/spaces.administer").status_code==204
    for priv in ("spaces.view","aggregation.location.change","spaces.administer"):
        assert client.delete(f"{BASE}/sites/{other['id']}/grants/{role}/{priv}").status_code==204
    hidden=ok(client.get(evidence))
    assert hidden["items"]==[] and hidden["count"]==0 and hidden["limited"]


def test_anonymous_badge_and_slot_label_controls(client):
    site,role,(a,b)=setup_storage(client)
    value=label(client,"space",a)["payload"]
    # The view-only account can print the existing identifier. It cannot replace it.
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        other=db.execute("""INSERT INTO roles(org_unit_id,code,name,profile_id,security_level_id)
            SELECT org_unit_id,'ALT-ADMIN','Other manager',profile_id,security_level_id FROM roles WHERE id=%s RETURNING id""",(role,)).fetchone()[0]
        db.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES (1,%s)",(other,))
    assert client.put(f"{BASE}/sites/{site['id']}/grants/{other}/spaces.administer").status_code==204
    assert client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/spaces.administer").status_code==204
    assert label(client,"space",a)["payload"]==value
    assert client.post(f"{BASE}/labels/space/{a}/retire",json={"identifier":str(UUID(hex=value.split("-")[-1]))}).status_code==404
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token",None)
    for route in ("/labels/worker",f"/labels/space/{a}"):
        assert client.post(BASE+route).status_code in (401,403)


def test_scan_arrival_of_packed_transport_box(client,aggregation):
    site, role, (slot,) = setup_storage(client,count=1)
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    box = register(client,site)
    path = f"/api/v1/aggregations/{aggregation['id']}"
    packed = ok(client.post(path+"/location",headers={"If-Match":str(ok(client.get(path))["version"])},
                            json={"current_box_id":box["id"],"reason":"Packed for delivery"}))
    assert packed["current_space_id"] is None
    before = label(client, "aggregation", aggregation["id"])
    assert set(before) == {"code", "payload", "qr", "bars", "kind"}
    assert before["code"] == packed["aggregation_number"] and before["payload"].startswith("W1-A-")
    options = ok(client.get(f"{BASE}/aggregations/{aggregation['id']}/accompanying-options"))
    assert options == {"total": 0, "items": [], "has_more": False, "origin": None}
    session = Work(client,site,"move")
    session.take(label(client,"space",slot)["payload"])
    session.take(label(client,"box",box["id"])["payload"])
    session.finish()
    session.take(label(client,"worker")["payload"])
    session.save(session.review("Received box")["token"],"Received box")
    received = ok(client.get(path))
    assert received["current_space_id"] == slot and received["current_box_id"] == box["id"]
    assert label(client, "aggregation", aggregation["id"]) == before
    assert received["assigned_space_id"] is None and received["assigned_box_id"] is None

    # Make the temporary destination the home without a second physical move.
    session = Work(client,site,"move",mode="relocate")
    session.take(label(client,"space",slot)["payload"])
    session.take(label(client,"box",box["id"])["payload"])
    session.finish()
    session.take(label(client,"worker")["payload"])
    proposal = session.review()
    member = next(r for r in proposal["effects"]["items"] if r["kind"]=="aggregation")
    assert member["after"]["assigned_box_code"]==box["code"]
    refused = session.post("confirm",reason="Survey",token=proposal["token"],command_id=str(uuid4()))
    assert refused.status_code==409 and refused.json()["detail"]["code"]=="confirm_physical"
    assert ok(client.get(path))["assigned_box_id"] is None
    session.save(proposal["token"])
    placed = ok(client.get(path))
    assert placed["assigned_space_id"]==placed["current_space_id"]==slot
    assert placed["assigned_box_id"]==placed["current_box_id"]==box["id"]


def test_relocate_packed_box_directly_from_registration(client,aggregation):
    def before_site(owner):
        response=client.post(BASE+"/boxes",json={"registering_role_id":owner},headers={"Idempotency-Key":str(uuid4())})
        assert response.status_code==201,response.text
        return response.json()

    other=ok(client.get(BASE+"/setup-options/creating-roles"))["items"][0]["id"]
    denied=label(client,"box",before_site(other)["id"])["payload"]
    site, role, (slot,) = setup_storage(client,count=1)
    assert other!=role
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    box = before_site(role)
    assert box["site_id"] is None
    path = f"/api/v1/aggregations/{aggregation['id']}"
    ok(client.post(path+"/location",headers={"If-Match":str(ok(client.get(path))["version"])},
                   json={"current_box_id":box["id"],"reason":"Pack before placement"}))
    session = Work(client,site,"move",mode="relocate")
    session.take(label(client,"space",slot)["payload"])
    assert session.add(denied).status_code==404
    session.take(label(client,"box",box["id"])["payload"])
    assert session.state["count"]==1 and session.state["items"][0]["code"]==box["code"]
    assert [b["id"] for b in session.state["box_choices"]]==[box["id"]]
    session.take(label(client,"aggregation",aggregation["id"])["payload"])
    assert session.state["count"]==1
    session.finish()
    session.take(label(client,"worker")["payload"])
    preview = session.review()
    assert len(preview["effects"]["items"])==2
    assert ok(client.get(path))["assigned_box_id"] is None
    session.save(preview["token"])
    unit = ok(client.get(path))
    assert unit["assigned_box_id"]==unit["current_box_id"]==box["id"]
    assert unit["assigned_space_id"]==unit["current_space_id"]==slot
