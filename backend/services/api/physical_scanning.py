"""Stage scans and commit a reviewed group in one transaction."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, Field

from . import physical_bulk as bulk, physical_inventory as inventory
from .continuity_lock import acquire_continuity_shared_lock
from .operation_policy import operation_policy
from .physical_placement import authorize_unit, box_scope, unit_change
from .concurrency import expected_version
from .physical_scan_labels import actor, identity, printable, resolve, unavailable
from .physical_spaces import Database, _require_admin
from .schemas import ApiModel, AggregationLocationChange, AggregationRead, NonBlankString
from .space_commands import SpaceCommand

router=APIRouter(prefix="/api/v1/physical-spaces",tags=["physical spaces"])


class Start(ApiModel):
    action: Literal["inventory","move","replace","reprint"]
    mode: Literal["move","home","relocate"]="move"
    subtree: bool=False


class Version(ApiModel):
    version: int=Field(gt=0)


class Input(Version):
    event_id: UUID
    value: str=Field(min_length=1,max_length=100)
    observed_at: AwareDatetime


class Transition(Version):
    action: Literal["finish","destination","resume","cancel"]
    incomplete: bool=False


class Review(Version):
    reason: str=Field(default="",max_length=2000)


class Confirm(Review):
    token: str=Field(min_length=1,max_length=128)
    command_id: UUID
    physical_confirmed: bool=False


def conflict(code="scan_step"):
    raise HTTPException(409,detail={"code":code})


def access(c,site,action):
    privilege={"inventory":"spaces.administer","move":"aggregation.location.change","replace":"aggregation.location.change","reprint":"spaces.view"}[action]
    if not c.execute("""SELECT id FROM space_sites WHERE id=%s AND publication='published'
        AND (space_site_access(id,%s) OR (%s='spaces.view' AND space_site_access(id,'spaces.administer')))""",
                     (site,privilege,privilege)).fetchone():
        unavailable()


def session(c,key):
    s=c.execute("SELECT * FROM physical_scan_sessions WHERE id=%s AND actor_id=current_user_id() FOR UPDATE",(key,)).fetchone()
    if not s or s["action"] not in ("inventory","move","replace","reprint"):
        unavailable()
    actor(c)
    access(c,s["site_id"],s["action"])
    return s


def change(c,s,**fields):
    assignments=",".join(k+"=%("+k+")s" for k in fields)
    return c.execute(f"UPDATE physical_scan_sessions SET version=version+1,{assignments} WHERE id=%(id)s RETURNING *",
                     {**fields,"id":s["id"]}).fetchone()


def check(s,p,*steps):
    if s["version"]!=p.version:
        conflict("scan_changed")
    if s["step"] not in steps:
        conflict()


def summary(c,s,offset=0,limit=25):
    page=inventory.page(c,s,offset,limit)
    hidden=page.pop("hidden")
    extra=c.execute("""SELECT physical_visible_address(%s) AS space_address,
        (SELECT name FROM users WHERE id=%s) AS worker""",(s["space_id"],s["verified_worker_id"])).fetchone()
    choices=[]
    if s["action"]=="move" and s["step"]=="items":
        choices=c.execute("""WITH candidate_boxes AS MATERIALIZED (
            SELECT b.* FROM physical_boxes b WHERE b.id=ANY(ARRAY("""+inventory.SESSION_BOXES+"""))
            AND b.replaced_by_id IS NULL), """+inventory.BOX_ACCESS+"""
            SELECT id,code FROM checked_boxes WHERE readable ORDER BY code,id LIMIT 100""",{"id":s["id"]}).fetchall()
    return {"box_choices":choices,**{k:s[k] for k in ("id","site_id","action","mode","subtree","step","version","unresolved",
                                 "incomplete","manifest_changed","completed_at")},**extra,**page,"limited":s["limited"] or hidden}


@router.put("/sites/{site}/scan-sessions/{key}")
@operation_policy("relationship_scoped")
def start(site:int,key:UUID,p:Start,connection:Database):
    actor(connection)
    access(connection,site,p.action)
    first={"inventory":"space","move":"space","replace":"old_box","reprint":"items"}[p.action]
    connection.execute("""INSERT INTO physical_scan_sessions(id,actor_id,site_id,action,mode,subtree,step)
        VALUES(%s,current_user_id(),%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",(key,site,p.action,p.mode,p.subtree,first))
    s=session(connection,key)
    if (s["site_id"],s["action"],s["mode"],s["subtree"])!=(site,p.action,p.mode,p.subtree):
        conflict()
    return summary(connection,s)


@router.get("/sites/{site}/scan-sessions")
@operation_policy("relationship_scoped")
def recent(site:int,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    actor(connection)
    if not connection.execute("SELECT id FROM space_sites WHERE id=%s AND physical_site_readable(id)",(site,)).fetchone():
        unavailable()
    rows=connection.execute("""SELECT id,action,step,created_at FROM physical_scan_sessions
        WHERE actor_id=current_user_id() AND site_id=%s AND step<>'cancelled' AND action IN ('inventory','move','replace','reprint')
        AND EXISTS(SELECT FROM space_sites st WHERE st.id=site_id AND publication='published')
        AND CASE action WHEN 'inventory' THEN space_site_access(site_id,'spaces.administer')
        WHEN 'reprint' THEN space_site_access(site_id,'spaces.view') OR space_site_access(site_id,'spaces.administer')
        ELSE space_site_access(site_id,'aggregation.location.change') END
        ORDER BY created_at DESC,id LIMIT %s OFFSET %s""",(site,limit+1,offset)).fetchall()
    return dict(items=rows[:limit],has_more=len(rows)>limit)


@router.get("/scan-sessions/{key}")
@operation_policy("relationship_scoped")
def read(key:UUID,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    return summary(connection,session(connection,key),offset,limit)


def allowed_item(c,s,kind,key):
    if s["action"] in ("move","replace"):
        if kind=="box":
            box_scope(c,key,{},lock=False)
        elif kind=="aggregation":
            authorize_unit(c,key,lock=False)
    try:
        return identity(c,kind,key)
    except HTTPException:
        unavailable()


def accept(c,s,p,label):
    step,action=s["step"],s["action"]
    kind,key,uid=label["kind"],label["id"],label["identifier"]
    if step=="badge":
        if kind!="worker" or key!=actor(c)["id"]:
            conflict("scan_own_badge")
        return change(c,s,step="review",verified_worker_id=key,badge_label=uid)
    if step=="space":
        if kind!="space":
            conflict("scan_wrong_type")
        node=identity(c,kind,key)
        if action=="inventory":
            if node["site_id"]!=s["site_id"]:
                unavailable()
            snap=inventory.manifest(c,dict(s,space_id=key),True)
            return change(c,s,space_id=key,space_label=uid,step="items",manifest_version=snap["token"],limited=snap["limited"])
        dest=bulk.scope(c,key)
        if dest["space_type"]!=dest["levels"][-1]:
            conflict("terminal_mapping")
        return change(c,s,space_id=key,space_label=uid,step="items")
    if (step in ("old_box","new_box") and kind!="box" or kind=="worker" or kind=="space" and action!="reprint"):
        conflict("scan_wrong_type")
    allowed_item(c,s,kind,key)
    if c.execute("""SELECT 1 FROM physical_scan_items WHERE session_id=%s AND kind=%s AND entity_id=%s
        AND observed_at IS NOT NULL""",(s["id"],kind,key)).fetchone():
        conflict("scan_duplicate")
    if action!="inventory":
        n=c.execute("SELECT count(*) AS n FROM physical_scan_items WHERE session_id=%s",(s["id"],)).fetchone()["n"]
        if n >= (1 if action=="reprint" else bulk.LIMIT):
            conflict("transaction_limit")
    c.execute("""INSERT INTO physical_scan_items(session_id,kind,entity_id,identifier,observed_at,recorded_at,
        destination_id,destination_label,outcome,observed_space_id,observed_address)
        VALUES(%s,%s,%s,%s,%s,clock_timestamp(),%s,%s,%s,%s,space_full_address(%s))
        ON CONFLICT(session_id,kind,entity_id) DO UPDATE SET identifier=excluded.identifier,
        observed_at=excluded.observed_at,recorded_at=excluded.recorded_at,observed_space_id=excluded.observed_space_id,
        observed_address=excluded.observed_address,outcome='found'""",
        (s["id"],kind,key,uid,p.observed_at,s["space_id"] if action=="move" else None,
         s["space_label"] if action=="move" else None,"elsewhere" if action=="inventory" else None,s["space_id"],s["space_id"]))
    if step=="old_box":
        return change(c,s,old_box_id=key,step="new_box")
    if step=="new_box":
        return change(c,s,new_box_id=key,step="badge")
    return change(c,s,step="items")


@router.post("/scan-sessions/{key}/input")
@operation_policy("relationship_scoped")
def scan(key:UUID,p:Input,connection:Database):
    c=connection
    s=session(c,key)
    cmd=SpaceCommand(c,p.event_id,"physical_scan_input",dict(session=str(key),**p.model_dump(mode="json")))
    if cmd.previous is not None:
        return {**summary(c,s),**cmd.previous}
    check(s,p,"space","items","old_box","new_box","badge")
    feedback="scan_accepted"
    try:
        label=resolve(c,p.value)
        s=accept(c,s,p,label)
    except HTTPException as exc:
        if exc.status_code not in (403,404):
            raise
        if s["action"]!="inventory" or s["step"]!="items":
            unavailable()
        # Do not retain the input or identify an inaccessible item.
        s=change(c,s,unresolved=s["unresolved"]+1,incomplete=True)
        feedback="scan_unavailable"
    cmd.finish({"feedback":feedback})
    return {**summary(c,s),"feedback":feedback}


@router.post("/scan-sessions/{key}/step")
@operation_policy("relationship_scoped")
def step(key:UUID,p:Transition,connection:Database):
    c=connection
    s=session(c,key)
    check(s,p,"space","items","old_box","new_box","badge","review")
    if p.action=="destination" and s["action"]=="move" and s["step"]=="items":
        s=change(c,s,step="space")
    elif p.action=="resume" and s["action"]=="move" and s["step"]=="space" and s["space_id"]:
        # Keep the last destination until the worker scans the next one.
        s=change(c,s,step="items")
    elif p.action=="cancel":
        s=change(c,s,step="cancelled")
    elif p.action=="resume" and s["step"] in ("review","badge") and s["action"]!="replace":
        s=change(c,s,step="items",verified_worker_id=None,badge_label=None)
    elif p.action=="finish" and s["step"]=="items":
        if s["action"]!="inventory" and not c.execute("SELECT 1 FROM physical_scan_items WHERE session_id=%s LIMIT 1",(key,)).fetchone():
            conflict("empty_selection")
        s=change(c,s,step="review" if s["action"]=="reprint" else "badge",incomplete=p.incomplete or bool(s["unresolved"]))
    else:
        conflict()
    return summary(c,s)


def require_active(c,uid):
    if not c.execute("SELECT 1 FROM physical_scan_labels WHERE identifier=%s AND retired_at IS NULL FOR SHARE",(uid,)).fetchone():
        unavailable()


def reviewed(c,s,p,*,commit=False):
    acquire_continuity_shared_lock(c)
    if s["action"]!="reprint":
        if s["verified_worker_id"]!=actor(c)["id"]:
            conflict("scan_own_badge")
        require_active(c,s["badge_label"])
    if s["space_label"]:
        require_active(c,s["space_label"])
    if s["action"]=="inventory":
        _require_admin(c,s["site_id"])
        identity(c,"space",s["space_id"])
        snap=inventory.manifest(c,s)
        changed=snap["token"]!=s["manifest_version"]
        page=inventory.page(c,s,0,1)
        limited=s["limited"] or snap["limited"] or page["hidden"]
        invalid=c.execute("""SELECT EXISTS(SELECT FROM physical_scan_items i
            JOIN physical_scan_labels l ON l.identifier=i.identifier WHERE i.session_id=%s AND l.retired_at IS NOT NULL) AS yes""",
            (s["id"],)).fetchone()["yes"]
        incomplete=s["incomplete"] or invalid
        token=bulk.digest([str(s["id"]),s["version"],snap["token"],limited,incomplete])
        return dict(token=token,manifest_changed=changed,limited=limited,incomplete=incomplete)
    stages=c.execute("""SELECT kind,entity_id AS id,identifier,destination_id,destination_label,group_box_id FROM physical_scan_items
        WHERE session_id=%s ORDER BY kind,entity_id""",(s["id"],)).fetchall()
    for r in stages:
        require_active(c,r["identifier"])
        if r["destination_label"]:
            require_active(c,r["destination_label"])
        allowed_item(c,s,r["kind"],r["id"])
    if s["action"]=="reprint":
        r=stages[0]
        token=bulk.digest([str(s["id"]),s["version"],str(r["identifier"])])
        if commit and token!=p.token:
            conflict("scan_changed")
        return dict(token=token,label=printable(c,r["kind"],r["id"]) if commit else None)
    if s["action"]=="replace" and not p.reason.strip():
        conflict("scan_reason")
    if s["action"]=="move":
        if commit and s["mode"]=="relocate" and not p.physical_confirmed:
            conflict("confirm_physical")
        group=bulk.Assignment(mode=s["mode"],items=[dict(kind=r["kind"],id=r["id"]) for r in stages],
            grouping={r["id"]:r["group_box_id"] for r in stages if r["kind"]=="aggregation" and r["group_box_id"]},
            mappings=[dict(kind=r["kind"],id=r["id"],destination_id=r["destination_id"]) for r in stages],
            reason=p.reason.strip() or None,physical_confirmed=commit and p.physical_confirmed)
        operation,args=bulk.run_assignment,(group,)
    else:
        group=bulk.Replacement(replacement_id=s["new_box_id"],reason=p.reason)
        operation,args=bulk.replace,(s["old_box_id"],group)
    if commit:
        group.review_token=p.token
        return bulk.confirm(c,group,p.command_id,"scan_"+str(s["id"]),operation,*args)
    result=bulk.review(c,operation,*args)
    return dict(token=result["review_token"],effects=result)


@router.post("/scan-sessions/{key}/review")
@operation_policy("relationship_scoped")
def review(key:UUID,p:Review,connection:Database):
    s=session(connection,key)
    check(s,p,"review")
    return reviewed(connection,s,p)


@router.post("/scan-sessions/{key}/confirm")
@operation_policy("relationship_scoped")
def confirm(key:UUID,p:Confirm,connection:Database):
    c=connection
    s=session(c,key)
    fingerprint=bulk.digest(p.model_dump(mode="json",exclude=set() if p.physical_confirmed else {"physical_confirmed"}))
    if s["step"]=="done" and s["confirmation_key"]==p.command_id:
        if s["confirmation_digest"]!=fingerprint:
            conflict("scan_changed")
        # A retry returns the current, authorized receipt without repeating a movement.
        result=summary(c,s)
        if s["action"]=="reprint" and result["items"]:
            r=result["items"][0]
            original=c.execute("SELECT identifier FROM physical_scan_items WHERE session_id=%s",(key,)).fetchone()
            require_active(c,original["identifier"])
            result["label"]=printable(c,r["kind"],r["id"])
        return result
    check(s,p,"review")
    c.execute("SELECT set_config('app.physical_scan_session',%s,true),set_config('app.correlation_id',%s,true)",
              (str(key),str(p.command_id)))
    result=reviewed(c,s,p,commit=True)
    flags={}
    if s["action"]=="inventory":
        if result["token"]!=p.token:
            conflict("scan_changed")
        flags={k:result[k] for k in ("limited","incomplete","manifest_changed")}
        inventory.save_evidence(c,{**s,**flags})
    done=change(c,s,step="done",confirmation_key=p.command_id,confirmation_digest=fingerprint,
        completed_at=c.execute("SELECT clock_timestamp() AS now").fetchone()["now"],**flags)
    receipt=summary(c,done)
    if result.get("label"):
        receipt["label"]=result["label"]
    return receipt


@router.get("/nodes/{space_id}/inventories/{key}")
@operation_policy("resource_scoped","spaces.administer")
def evidence(space_id:int,key:UUID,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    s=connection.execute("""SELECT * FROM physical_scan_sessions WHERE id=%s AND space_id=%s AND action='inventory'
        AND step='done' AND space_site_access(site_id,'spaces.administer')""",(key,space_id)).fetchone()
    if not s:
        unavailable()
    return summary(connection,s,offset,limit)



class InventoryCorrection(AggregationLocationChange):
    reason: NonBlankString


@router.post("/scan-sessions/{key}/corrections/{unit}",response_model=AggregationRead)
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def correction(key:UUID,unit:int,p:InventoryCorrection,connection:Database,command_id:bulk.CommandKey,
               version:int=Depends(expected_version)):
    s=session(connection,key)
    if (s["action"]!="inventory" or s["step"]!="done" or not p.review_token or not connection.execute(
        """SELECT 1 FROM physical_scan_items WHERE session_id=%s AND kind='aggregation' AND entity_id=%s
        AND outcome IN ('unscanned','elsewhere')""",(key,unit)).fetchone()):
        unavailable()
    connection.execute("SELECT set_config('app.scan_action','correction',true),set_config('app.physical_scan_session',%s,true)",(str(key),))
    return unit_change(connection,unit,p.model_dump(exclude={"reason"},exclude_unset=True),version,p.reason,command_id)

class Packing(Version):
    box_id: int | None=Field(default=None,gt=0)


@router.put("/scan-sessions/{key}/packing/{unit}")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def packing(key:UUID,unit:int,p:Packing,connection:Database):
    c=connection
    s=session(c,key)
    check(s,p,"items")
    if s["action"]!="move":
        conflict()
    allowed_item(c,s,"aggregation",unit)
    if p.box_id:
        allowed_item(c,s,"box",p.box_id)
    row=c.execute("""UPDATE physical_scan_items i SET group_box_id=%s WHERE session_id=%s
        AND kind='aggregation' AND entity_id=%s AND (%s::bigint IS NULL OR EXISTS(
        SELECT FROM physical_scan_items b WHERE b.session_id=i.session_id AND b.kind='box' AND b.entity_id=%s
        AND b.destination_id=i.destination_id)) RETURNING entity_id""",(p.box_id,key,unit,p.box_id,p.box_id)).fetchone()
    if not row:
        conflict("invalid_mapping")
    return summary(c,change(c,s,step="items"))
