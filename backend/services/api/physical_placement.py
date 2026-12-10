"""Place a box or a physical aggregation and record its movement."""
import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import Field, model_validator
from psycopg.types.json import Jsonb

from .concurrency import expected_version
from .continuity_lock import acquire_continuity_shared_lock
from .dashboard_visibility import visibility_ctes
from .crud import get_or_404, update_row
from .operation_policy import operation_policy
from .physical_spaces import Database
from .resource_authorization import require_resource_operation
from .schemas import ApiModel, NonBlankString
from .space_commands import SpaceCommand

router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])
LOCATION = "aggregation.location.change"
FIELDS = ("current_space_id","assigned_space_id","current_box_id","assigned_box_id")


def authorize_unit(c, identity, *, lock):
    return require_resource_operation(c,"aggregation",identity,LOCATION,LOCATION,lock=lock)


def location_snapshot(c, values, effective=None):
    snapshot = {k:values.get(k) for k in FIELDS}
    labels = c.execute("""SELECT physical_location_address(%s) AS current_address,
                           physical_location_address(%s) AS assigned_address,
                           (SELECT code FROM physical_boxes WHERE id=%s) AS current_box_code,
                           (SELECT code FROM physical_boxes WHERE id=%s) AS assigned_box_code,
                           (SELECT site_id FROM spaces WHERE id=%s) AS current_site_id,
                           (SELECT site_id FROM spaces WHERE id=%s) AS assigned_site_id""",
                       tuple(snapshot[k] for k in (*FIELDS,"current_space_id","assigned_space_id"))).fetchone()
    if effective is not None:
        for side in ("current","assigned"):
            key=effective[side]
            label=c.execute("SELECT physical_location_address(%s) AS address,(SELECT site_id FROM spaces WHERE id=%s) AS site",
                            (key,key)).fetchone()
            labels["effective_"+side+"_space_id"]=key
            labels[side+"_address"]=label["address"]
            labels[side+"_site_id"]=label["site"]
    return {**snapshot, **labels}


def prepare_unit(c, identity, proposed, *, lock):
    if lock:
        acquire_continuity_shared_lock(c)
        first,_,old,new=prepare_unit(c,identity,proposed,lock=False)
        c.execute("SELECT check_placement_sites(%s)",([old["current_id"],old["assigned_id"],new["current"],new["assigned"]],))
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended('physical-storage-root/'||disposition_private.root_id(%s)::text,0))",(identity,))
    original = authorize_unit(c,identity,lock=lock)
    if lock and first["version"]!=original["version"]:
        raise HTTPException(412,detail="The aggregation has changed")
    values = {k:original.get(k) for k in FIELDS}
    for side in ("current","assigned"):
        space,box = side+"_space_id",side+"_box_id"
        if box in proposed and proposed[box] is not None:
            b = c.execute(f"""SELECT b.{space} AS destination FROM physical_boxes b JOIN spaces s ON s.id=b.{space}
                            WHERE b.id=%s AND space_site_access(s.site_id,'aggregation.location.change')""",
                          (proposed[box],)).fetchone()
            if not b:
                raise HTTPException(404,detail="Placed box not found")
            if space in proposed and proposed[space]!=b["destination"]:
                raise HTTPException(422,detail="The box is in a different space")
            values[space] = b["destination"]
        elif space in proposed and proposed[space]!=values[space]:
            values[box] = None
        values.update({k:proposed[k] for k in (space,box) if k in proposed})
    old_eff = c.execute("SELECT * FROM physical_location_ids(%s)",(identity,)).fetchone()
    parent = c.execute("SELECT * FROM physical_location_ids(%s)",(original["parent_aggregation_id"],)).fetchone()
    effective = {side:values[side+"_space_id"] if values[side+"_space_id"] is not None else parent[side+"_id"]
                 for side in ("current","assigned")}
    positive = sorted({v for v in (*effective.values(),old_eff["current_id"],old_eff["assigned_id"]) if v and v>0})
    if positive:
        allowed = c.execute("""SELECT count(*) AS n FROM spaces
                       WHERE id=ANY(%s) AND space_site_access(site_id,'aggregation.location.change')""",(positive,)).fetchone()
        if allowed["n"]!=len(positive):
            raise HTTPException(404,detail="Space not found")
    return original,values,old_eff,effective


_IMPACT = """WITH RECURSIVE tree AS (
    SELECT a.id,a.aggregation_number,a.title,0 depth,%(old_current)s::bigint old_current,%(old_assigned)s::bigint old_assigned,
        %(current)s::bigint AS new_current,%(assigned)s::bigint AS new_assigned
      FROM aggregations a WHERE a.id=%(id)s
    UNION ALL SELECT a.id,a.aggregation_number,a.title,p.depth+1,
        coalesce(a.current_space_id,p.old_current),coalesce(a.assigned_space_id,p.old_assigned),
        coalesce(a.current_space_id,p.new_current),coalesce(a.assigned_space_id,p.new_assigned)
      FROM tree p JOIN aggregations a ON a.parent_aggregation_id=p.id
      WHERE (p.old_current,p.old_assigned) IS DISTINCT FROM (p.new_current,p.new_assigned)
        AND disposition_private.physical_item_remaining('aggregations',a.id)
), changes AS MATERIALIZED (
 SELECT 'aggregation' AS entity_type,id AS entity_id,aggregation_number AS number,title,depth,
        old_current,old_assigned,new_current,new_assigned
 FROM tree WHERE depth>0 AND (old_current,old_assigned) IS DISTINCT FROM (new_current,new_assigned)
 UNION ALL SELECT 'record',r.id,r.record_number,r.title,t.depth,old_current,old_assigned,new_current,new_assigned
 FROM tree t JOIN records r ON r.aggregation_id=t.id
 WHERE (old_current,old_assigned) IS DISTINCT FROM (new_current,new_assigned)
), page_aggregation_ids AS (SELECT id FROM tree),
page_record_ids AS (SELECT entity_id AS id FROM changes WHERE entity_type='record'), """+visibility_ctes(page_access=True)+""",
impact AS (SELECT changes.*,CASE entity_type WHEN 'aggregation' THEN entity_id IN (SELECT id FROM authorized_aggregations)
    ELSE entity_id IN (SELECT id FROM authorized_records) END AS visible FROM changes) """


def impact_args(identity,old,effective):
    return dict(id=identity,old_current=old["current_id"],old_assigned=old["assigned_id"],**effective)


_SEPARATE = """WITH RECURSIVE children(id) AS (
    SELECT id FROM aggregations WHERE parent_aggregation_id=%(root)s
    UNION ALL SELECT a.id FROM children c JOIN aggregations a ON a.parent_aggregation_id=c.id
), candidate_ids AS MATERIALIZED (
    SELECT a.id FROM children c JOIN aggregations a USING(id) WHERE a.current_space_id=%(origin)s
    AND a.medium IN ('physical','mixed') AND disposition_private.physical_item_remaining('aggregations',a.id)
) """


@router.get("/aggregations/{aggregation_id}/accompanying-options")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def accompanying_options(aggregation_id:int,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    prepare_unit(connection,aggregation_id,{},lock=False)
    origin=connection.execute("SELECT current_id FROM physical_location_ids(%s)",(aggregation_id,)).fetchone()["current_id"]
    if not origin or origin<0:
        return {"items":[],"has_more":False}
    rows=connection.execute(_SEPARATE+", "+visibility_ctes(candidate_resource="aggregations",ordinary_access=True)+"""
        SELECT a.id,a.version,a.aggregation_number AS code,a.title FROM authorized_aggregations v JOIN aggregations a USING(id)
        ORDER BY a.aggregation_number,a.id LIMIT %(limit)s OFFSET %(offset)s""",
        {"root":aggregation_id,"origin":origin,"limit":limit+1,"offset":offset}).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


def accompanying_moves(c,identity,items,origin,destination,box,*,lock):
    if not items:
        return []
    if not origin or origin<=0 or not destination or destination<=0 or destination==origin:
        raise HTTPException(422,detail="Select a new physical location for the accompanying items")
    choices={r["id"]:r["version"] for r in items}
    rows=c.execute(_SEPARATE+"SELECT id FROM candidate_ids WHERE id=ANY(%(ids)s) ORDER BY id",
                   {"root":identity,"origin":origin,"ids":sorted(choices)}).fetchall()
    if len(rows)!=len(choices) or len(items)!=len(choices):
        raise HTTPException(409,detail="Review the accompanying items again")
    for row in rows:
        unit=authorize_unit(c,row["id"],lock=lock)
        if unit["version"]!=choices[row["id"]]:
            raise HTTPException(412,detail="An accompanying item has changed")
    return [(r["id"],{"current_space_id":destination,"current_box_id":box},choices[r["id"]]) for r in rows]


def unit_preview(c,identity,proposed):
    proposed=dict(proposed)
    accompanying=proposed.pop("accompanying",[])
    original,values,old,effective = prepare_unit(c,identity,proposed,lock=False)
    selected=accompanying_moves(c,identity,accompanying,old["current_id"],effective["current"],values["current_box_id"],lock=False)
    rows = c.execute(_IMPACT+"""SELECT entity_type,entity_id,number,title,count(*) OVER() AS total
        FROM impact WHERE visible ORDER BY depth,entity_type,entity_id LIMIT 50""",impact_args(identity,old,effective)).fetchall()
    count = rows[0]["total"] if rows else 0
    args=impact_args(identity,old,effective)
    digest=c.execute(_IMPACT+"""SELECT md5(coalesce(string_agg(
        concat_ws('/',entity_type,entity_id,old_current,old_assigned,new_current,new_assigned,visible),
        ',' ORDER BY entity_type,entity_id),'')) AS value FROM impact""",args).fetchone()["value"]
    hashes=[original["version"],values,old,effective,digest]
    summary=[{k:v for k,v in r.items() if k!="total"} for r in rows]
    for child,changes,_ in selected:
        detail=unit_preview(c,child,changes)
        hashes.append([child,detail["review_token"]])
        count+=detail["affected_descendant_count"]+1
        unit=c.execute("SELECT aggregation_number AS number,title FROM aggregations WHERE id=%s",(child,)).fetchone()
        summary.extend([dict(entity_type="aggregation",entity_id=child,**unit),*detail["affected_descendants"]])
    addresses=c.execute("SELECT physical_location_address(%s) AS current_address,physical_location_address(%s) AS assigned_address",
                        (effective["current"],effective["assigned"])).fetchone()
    return dict(**addresses,affected_descendant_count=count,affected_descendants=summary[:50],preview_truncated=count>50,
                review_token=hashlib.sha256(json.dumps(hashes,sort_keys=True,default=str).encode()).hexdigest())


def unit_change(c,identity,proposed,version,reason,command_id=None):
    proposed=dict(proposed)
    review_token=proposed.pop("review_token",None)
    accompanying=proposed.pop("accompanying",[])
    original,values,old,effective = prepare_unit(c,identity,proposed,lock=True)
    command=SpaceCommand(c,command_id,"aggregation_location",dict(id=identity,version=version,reason=reason,fields=proposed,accompanying=accompanying))
    if command.previous is not None:
        return get_or_404(c,"aggregations",identity)
    if original["version"]!=version:
        raise HTTPException(412,detail="The aggregation has changed")
    if review_token and unit_preview(c,identity,{**proposed,"accompanying":accompanying})["review_token"]!=review_token:
        raise HTTPException(409,detail="The affected contents have changed. Review the movement again.")
    selected=accompanying_moves(c,identity,accompanying,old["current_id"],effective["current"],values["current_box_id"],lock=True)
    args = impact_args(identity,old,effective)
    before = location_snapshot(c,original,{side:old[side+"_id"] for side in ("current","assigned")})
    c.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason',%s,true)",(reason,))
    if c.execute(_IMPACT+"SELECT 1 FROM impact WHERE NOT visible LIMIT 1",args).fetchone():
        raise HTTPException(403,detail="The movement affects protected contents")
    c.execute(_IMPACT+"""SELECT append_domain_event('aggregation',entity_id,'RESOURCE_LOCATION_CHANGED',
        jsonb_build_object('old_current',physical_location_address(old_current),'old_assigned',physical_location_address(old_assigned),
          'new_current',physical_location_address(new_current),'new_assigned',physical_location_address(new_assigned),
          'source_aggregation_id',%(id)s::bigint,'movement_reason',%(reason)s::text,
          'old',jsonb_build_object('effective_current_space_id',old_current,'effective_assigned_space_id',old_assigned,'current_address',physical_location_address(old_current),'assigned_address',physical_location_address(old_assigned),'current_site_id',(SELECT site_id FROM spaces WHERE id=old_current),'assigned_site_id',(SELECT site_id FROM spaces WHERE id=old_assigned)),
          'new',jsonb_build_object('effective_current_space_id',new_current,'effective_assigned_space_id',new_assigned,'current_address',physical_location_address(new_current),'assigned_address',physical_location_address(new_assigned),'current_site_id',(SELECT site_id FROM spaces WHERE id=new_current),'assigned_site_id',(SELECT site_id FROM spaces WHERE id=new_assigned))),NULL) FROM impact WHERE entity_type='aggregation'""",{**args,"reason":reason})
    c.execute("SELECT set_config('app.suppress_ordinary_history','authorized',true)")
    updated = update_row(c,"aggregations",identity,values,version)
    c.execute("SELECT set_config('app.suppress_ordinary_history','',true)")
    c.execute("SELECT append_domain_event('aggregation',%s,'RESOURCE_LOCATION_CHANGED',%s,%s)",
              (identity,Jsonb({"old":before,"new":location_snapshot(c,values,effective),"authorization_basis":"governed","movement_reason":reason}),None))
    for child,changes,child_version in selected:
        unit_change(c,child,changes,child_version,reason)
    command.finish({"id":identity})
    return updated


class BoxPlacement(ApiModel):
    review_token: str | None = None
    current_space_id: int | None = Field(None,gt=0)
    assigned_space_id: int | None = Field(None,gt=0)
    reason: NonBlankString

    @model_validator(mode="after")
    def has_location(self):
        if not self.model_fields_set.intersection(("current_space_id","assigned_space_id")):
            raise ValueError("Select a location to change.")
        return self


def box_scope(c,box_id,requested,*,lock):
    if lock:
        acquire_continuity_shared_lock(c)
    box = c.execute("SELECT * FROM physical_boxes WHERE id=%s",(box_id,)).fetchone()
    if box is None or box["replaced_by_id"] is not None:
        raise HTTPException(404,detail="Box not found")
    new = {side:requested.get(side,box[side]) for side in ("current_space_id","assigned_space_id")}
    ids = {k for k in (box["current_space_id"],box["assigned_space_id"],*new.values()) if k is not None}
    if box["current_space_id"] is None and box["assigned_space_id"] is None:
        ids.add(box["site_id"])
    if not any(new.values()):
        ids.add(box["site_id"])
    accessible = c.execute("""SELECT count(*) AS n FROM spaces WHERE id=ANY(%s)
                  AND space_site_access(site_id,'aggregation.location.change')""",(sorted(ids),)).fetchone()
    if accessible["n"]!=len(ids):
        raise HTTPException(404,detail="Box or space not found")
    if lock:
        c.execute("SELECT check_placement_sites(%s)",(sorted(ids),))
        actual=c.execute("SELECT version FROM physical_boxes WHERE id=%s FOR UPDATE",(box_id,)).fetchone()
        if not actual or actual["version"]!=box["version"]:
            raise HTTPException(412,detail="The box has changed")
    return box,new


def box_members(c,box,new):
    current = box["current_space_id"]!=new["current_space_id"]
    home = box["assigned_space_id"]!=new["assigned_space_id"]
    return c.execute("""SELECT a.id,a.version,a.current_box_id,a.assigned_box_id FROM aggregations a
            WHERE (%s AND a.current_box_id=%s) OR (%s AND a.assigned_box_id=%s) ORDER BY a.id""",
            (current,box["id"],home,box["id"])).fetchall()


def box_review_token(c,box,new,members):
    state=c.execute("""WITH RECURSIVE paths AS (
          SELECT id,parent_id,version,site_id,hierarchy_id FROM spaces WHERE id=ANY(%s)
          UNION SELECT s.id,s.parent_id,s.version,s.site_id,s.hierarchy_id FROM paths p JOIN spaces s ON s.id=p.parent_id)
          SELECT p.id,p.version,h.version AS template_version,c.box_limit,c.terminal_limit,c.publication,c.box_usage
          FROM paths p JOIN space_hierarchies h ON h.id=p.hierarchy_id JOIN space_sites c ON c.id=p.site_id ORDER BY p.id""",
          ([v for v in [box["current_space_id"],box["assigned_space_id"],*new.values()] if v],)).fetchall()
    return hashlib.sha256(json.dumps([box["id"],box["version"],new,members,state],sort_keys=True,default=str).encode()).hexdigest()


def write_box_locations(c,box,new,*,replacement=False):
    fields=("id","code","version","current_space_id","assigned_space_id")
    if not replacement and all(box[key]==value for key,value in new.items()):
        return {key:box[key] for key in fields}
    return c.execute("""UPDATE physical_boxes SET current_space_id=%s,assigned_space_id=%s
        WHERE id=%s RETURNING id,code,version,current_space_id,assigned_space_id""",
        (new["current_space_id"],new["assigned_space_id"],box["id"])).fetchone()


@router.post("/boxes/{box_id}/placement-preview")
@operation_policy("resource_scoped","aggregation.location.change")
def preview_box(box_id:int,payload:BoxPlacement,connection:Database):
    box,new=box_scope(connection,box_id,payload.model_dump(exclude_unset=True),lock=False)
    members=box_members(connection,box,new)
    for member in members:
        authorize_unit(connection,member["id"],lock=False)
    return dict(version=box["version"],affected_members=len(members),members=connection.execute(
        "SELECT id,aggregation_number AS code FROM aggregations WHERE id=ANY(%s) ORDER BY id LIMIT 50",
        ([m["id"] for m in members],)).fetchall(),review_token=box_review_token(connection,box,new,members),**location_snapshot(connection,new))


@router.post("/boxes/{box_id}/placement")
@operation_policy("resource_scoped","aggregation.location.change")
def place_box(box_id:int,payload:BoxPlacement,connection:Database,
              command_id:Annotated[UUID,Header(alias="Idempotency-Key")],version:int=Depends(expected_version)):
    requested=payload.model_dump(exclude_unset=True)
    box,new=box_scope(connection,box_id,requested,lock=True)
    command=SpaceCommand(connection,command_id,"place_box",{"box_id":box_id,"version":version,**requested})
    if command.previous is not None:
        return command.previous
    if box["version"]!=version:
        raise HTTPException(412,detail="The box has changed")
    members=box_members(connection,box,new)
    if not payload.review_token or payload.review_token!=box_review_token(connection,box,new,members):
        raise HTTPException(409,detail="Review the current placement and contents")
    for member in members:
        authorize_unit(connection,member["id"],lock=True)
    connection.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason',%s,true)",(payload.reason,))
    result=write_box_locations(connection,box,new)
    for member in members:
        changes={}
        for side in ("current","assigned"):
            k=side+"_space_id"
            if member[side+"_box_id"]==box_id and box[k]!=new[k]:
                if new[k] is None:
                    raise HTTPException(409,detail="Unpack the box before removing its location")
                changes[k]=new[k]
                changes[side+"_box_id"]=box_id
        unit_change(connection,member["id"],changes,member["version"],payload.reason)
    command.finish(result)
    return result


_MOVABLE_SITES = """SELECT DISTINCT cfg.id FROM space_sites cfg
    JOIN space_site_grants g ON g.site_id=cfg.id AND g.permission_code='aggregation.location.change'
    JOIN (SELECT DISTINCT a.role_id FROM user_role_assignments a WHERE a.user_id=current_user_id()
        AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
        AND role_effectively_active(a.role_id)) roles USING(role_id)
    WHERE cfg.publication='published'
      AND (SELECT user_has_global_privilege(current_user_id(),'aggregation.location.change'))"""


def _escape_like(value):
    return "%"+value.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"


@router.get("/placement-options")
@operation_policy("relationship_scoped")
def placement_options(connection:Database,q:str=Query("",max_length=200),kind:str|None=None,
                      hierarchy_id:int|None=None,hierarchy_code:str=Query("",max_length=100),parent_id:int|None=None,browse:bool=False,selected_id:int|None=None,
                      offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    params={"q":_escape_like(q.strip()),"empty":not q.strip(),"hierarchy":hierarchy_id,"hierarchy_code":hierarchy_code.strip(),"parent":parent_id,
            "id":selected_id,"kind":kind,"browse":browse,"limit":limit+1,"offset":offset}
    # Select one page before computing availability and the access to its contents.
    rows=connection.execute("""WITH RECURSIVE permitted AS MATERIALIZED (
        """+_MOVABLE_SITES+"""
    ), page AS MATERIALIZED (
        SELECT s.id,s.parent_id,s.code,s.name,s.storage_order,s.space_type,h.id AS hierarchy_id,
            h.levels[cardinality(h.levels)] AS terminal,h.deactivated AS template_inactive,s.security_level_id,cfg.box_usage
        FROM spaces s JOIN permitted p ON p.id=s.site_id JOIN space_sites cfg ON cfg.id=p.id JOIN space_hierarchies h ON h.id=s.hierarchy_id
        WHERE (%(hierarchy)s::bigint IS NULL OR h.id=%(hierarchy)s)
          AND (%(hierarchy_code)s='' OR lower(h.code)=lower(%(hierarchy_code)s))
          AND (%(id)s::bigint IS NULL OR s.id=%(id)s)
          AND (CASE WHEN %(browse)s THEN s.parent_id IS NOT DISTINCT FROM %(parent)s::bigint ELSE s.space_type=h.levels[cardinality(h.levels)] END)
          AND (%(kind)s::text IS NULL OR s.space_type=%(kind)s)
          AND (%(empty)s OR s.code ILIKE %(q)s OR s.name ILIKE %(q)s OR space_full_address(s.id) ILIKE %(q)s)
        ORDER BY h.id,s.storage_order,s.id LIMIT %(limit)s OFFSET %(offset)s
    ), ancestor(id,node_id,parent_id,deactivated) AS (
        SELECT p.id,s.id,s.parent_id,s.deactivated FROM page p JOIN spaces s USING(id)
        UNION ALL SELECT a.id,s.id,s.parent_id,s.deactivated FROM ancestor a JOIN spaces s ON s.id=a.parent_id
    ), claims AS MATERIALIZED (
        SELECT p.id AS space_id,c.aggregation_id AS id FROM page p CROSS JOIN LATERAL physical_space_claims(p.id) c
        WHERE p.space_type=p.terminal
    ), candidate_ids AS MATERIALIZED (SELECT DISTINCT id FROM claims), """+visibility_ctes(
        candidate_resource="aggregations",ordinary_access=True)+"""
    SELECT p.*,sl.name AS ceiling,p.space_type=p.terminal AS is_terminal,space_full_address(p.id) AS address,
        NOT (p.template_inactive OR EXISTS(SELECT FROM ancestor a WHERE a.id=p.id AND a.deactivated)) AS active,
        CASE WHEN p.space_type=p.terminal AND NOT EXISTS(SELECT FROM claims c WHERE c.space_id=p.id
            AND NOT EXISTS(SELECT FROM authorized_aggregations access WHERE access.id=c.id))
             THEN (SELECT available FROM physical_space_measures(p.id)) END AS available
    FROM page p JOIN security_levels sl ON sl.id=p.security_level_id ORDER BY p.hierarchy_id,p.storage_order,p.id""",params).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


@router.get("/box-options")
@operation_policy("relationship_scoped")
def box_options(connection:Database,side:str=Query(pattern="^(current|assigned)$"),q:str=Query("",max_length=100),
                selected_id:int|None=None,offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    rows=connection.execute(f"""WITH allowed AS MATERIALIZED (
            {_MOVABLE_SITES}
        ) SELECT b.id,b.code,b.{side}_space_id AS space_id,space_full_address(s.id) AS address
        FROM physical_boxes b JOIN spaces s ON s.id=b.{side}_space_id JOIN allowed p ON p.id=s.site_id
        WHERE (%s::bigint IS NULL OR b.id=%s) AND b.code ILIKE %s
        ORDER BY b.id LIMIT %s OFFSET %s""",(selected_id,selected_id,_escape_like(q.strip()),limit+1,offset)).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


def storage_candidates():
    return """WITH RECURSIVE subtree(id) AS (SELECT %(space)s::bigint UNION ALL
        SELECT s.id FROM spaces s JOIN subtree p ON s.parent_id=p.id),
        claims AS MATERIALIZED (
            SELECT c.aggregation_id AS id,bool_or(c.present) AS present,bool_or(c.home) AS home
            FROM subtree t CROSS JOIN LATERAL physical_space_claims(t.id) c GROUP BY c.aggregation_id
        ), candidate_ids AS MATERIALIZED (SELECT id FROM claims), """ + visibility_ctes(
            candidate_resource="aggregations", ordinary_access=True)


def visible_measures(connection,space_id):
    return connection.execute(storage_candidates()+"""
        SELECT m.* FROM physical_space_measures(%(space)s) m WHERE NOT EXISTS (
            SELECT id FROM candidate_ids EXCEPT SELECT id FROM authorized_aggregations)
        """,{"space":space_id}).fetchone() or dict.fromkeys(("occupied","reserved","available","full"))


@router.get("/nodes/{space_id}/holdings")
@operation_policy("relationship_scoped")
def holdings(space_id:int,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
    from .physical_spaces import _detail
    _detail(connection,space_id)
    rows=connection.execute(storage_candidates()+""", items AS (
        SELECT 'box' AS kind,b.id,b.code,b.current_space_id IN (SELECT id FROM subtree) AS present,
           b.assigned_space_id IN (SELECT id FROM subtree) AS home FROM physical_boxes b
           WHERE (b.current_space_id IN (SELECT id FROM subtree) OR b.assigned_space_id IN (SELECT id FROM subtree))
             AND (b.current_space_id IS NULL OR physical_readable_space(b.current_space_id) IS NOT NULL)
             AND (b.assigned_space_id IS NULL OR physical_readable_space(b.assigned_space_id) IS NOT NULL)
        UNION ALL SELECT 'aggregation',a.id,a.aggregation_number,claim.present,claim.home
           FROM claims claim JOIN authorized_aggregations access USING(id) JOIN aggregations a USING(id)
        ) SELECT * FROM items ORDER BY kind,code,id LIMIT %(limit)s OFFSET %(offset)s""",
        {"space":space_id,"limit":limit+1,"offset":offset}).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


@router.get("/boxes/{box_id}")
@operation_policy("relationship_scoped")
def box_detail(box_id:int,connection:Database):
    row=connection.execute("""WITH allowed AS MATERIALIZED (
        SELECT id,space_site_access(id,'spaces.administer') AS admin,space_site_access(id,'aggregation.location.change') AS mover,
          publication='published' AND space_site_access(id,'spaces.view') AS viewer FROM space_sites WHERE id IN (
            SELECT b.site_id FROM physical_boxes b WHERE b.id=%(id)s
            UNION SELECT s.site_id FROM physical_boxes b JOIN spaces s ON s.id IN (b.current_space_id,b.assigned_space_id)
              WHERE b.id=%(id)s)
    ) SELECT b.*,CASE WHEN reg.admin OR reg.viewer THEN space_full_address(b.site_id) END AS registration_address,
        physical_location_address(b.current_space_id) AS current_address,physical_location_address(b.assigned_space_id) AS assigned_address,
        rights.can_move AND b.replaced_by_id IS NULL AS can_move,reg.admin AND b.replaced_by_id IS NULL AND b.current_space_id IS NULL AND b.assigned_space_id IS NULL
           AND NOT EXISTS(SELECT FROM physical_boxes old WHERE old.replaced_by_id=b.id) AS can_delete
    FROM physical_boxes b JOIN allowed reg ON reg.id=b.site_id CROSS JOIN LATERAL (
        SELECT bool_and(a.admin OR a.viewer) AS readable,bool_and(a.mover) AS can_move FROM allowed a WHERE a.id IN (
            SELECT s.site_id FROM spaces s WHERE s.id IN (b.current_space_id,b.assigned_space_id)
            UNION SELECT b.site_id WHERE b.current_space_id IS NULL AND b.assigned_space_id IS NULL)
    ) rights WHERE b.id=%(id)s AND rights.readable""",{"id":box_id}).fetchone()
    if not row:
        raise HTTPException(404,detail="Box not found")
    if row["registration_address"] is None:
        row["site_id"]=None
    links=connection.execute("""WITH linked AS (
        SELECT b.id,b.code,b.site_id,curr.site_id AS current_site,home.site_id AS home_site
        FROM physical_boxes b LEFT JOIN spaces curr ON curr.id=b.current_space_id
        LEFT JOIN spaces home ON home.id=b.assigned_space_id WHERE b.id=%s OR b.replaced_by_id=%s
    ), readable AS MATERIALIZED (
        SELECT cfg.id FROM space_sites cfg WHERE cfg.id IN (
            SELECT site_id FROM linked UNION SELECT current_site FROM linked UNION SELECT home_site FROM linked)
        AND (space_site_access(cfg.id,'spaces.administer') OR (cfg.publication='published' AND space_site_access(cfg.id,'spaces.view')))
    ) SELECT b.id,b.code,b.id=%s AS replacement FROM linked b
        WHERE (current_site IS NULL OR current_site IN (SELECT id FROM readable))
          AND (home_site IS NULL OR home_site IN (SELECT id FROM readable))
          AND (current_site IS NOT NULL OR home_site IS NOT NULL OR site_id IN (SELECT id FROM readable))""",
        (row["replaced_by_id"],box_id,row["replaced_by_id"])).fetchall()
    row["replacement"]=next((link for link in links if link["replacement"]),None)
    row["previous_box"]=next((link for link in links if not link["replacement"]),None)
    row["replaced_by_id"]=row["replacement"]["id"] if row["replacement"] else None
    return row


@router.get("/boxes/{box_id}/members")
@operation_policy("relationship_scoped")
def box_contents(box_id:int,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
    box_detail(box_id,connection)
    rows=connection.execute("""WITH RECURSIVE candidate_ids AS MATERIALIZED (
        SELECT id FROM aggregations WHERE current_box_id=%(box)s OR assigned_box_id=%(box)s), """+
        visibility_ctes(candidate_resource="aggregations",ordinary_access=True)+"""
        SELECT a.id,a.aggregation_number AS code,a.title,a.current_box_id=%(box)s AS present,
            a.assigned_box_id=%(box)s AS home FROM authorized_aggregations v JOIN aggregations a USING(id)
        ORDER BY a.aggregation_number,a.id LIMIT %(limit)s OFFSET %(offset)s""",
        {"box":box_id,"limit":limit+1,"offset":offset}).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}
