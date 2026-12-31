"""Place a box or a physical aggregation and record its movement."""
import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import Field, model_validator
from psycopg.types.json import Jsonb

from .concurrency import expected_version
from .continuity_lock import acquire_continuity_shared_lock
from .dashboard_visibility import visibility_ctes
from .entity_localization import localized_projection, preferred_language
from .crud import get_or_404, update_row
from .operation_policy import operation_policy
from .physical_spaces import BOX_FULL, BOX_LIMIT, Database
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
    pending = (effective or {}).get("pending_box") or (snapshot["current_box_id"] if snapshot["current_space_id"] is None else None)
    if pending:
        labels.update(c.execute("""SELECT 'Awaiting box placement' AS current_address,site_id AS current_site_id,
            CASE WHEN site_id IS NULL THEN registering_role_id END AS registering_role_id
            FROM physical_boxes WHERE id=%s""",(pending,)).fetchone())
    return {**snapshot, **labels}


def box_destination(c, box_id, side):
    """Resolve the box on the selected side before changing membership."""
    row = c.execute(f"""SELECT b.{side}_space_id AS destination FROM physical_boxes b
        LEFT JOIN spaces s ON s.id=b.{side}_space_id
        LEFT JOIN space_sites cfg ON cfg.id=coalesce(s.site_id,b.site_id)
        WHERE b.id=%s AND b.replaced_by_id IS NULL AND (
            (cfg.publication='published' AND space_site_access(cfg.id,'aggregation.location.change')
             AND (s.id IS NOT NULL OR (%s='current' AND cfg.box_usage<>'not_used' AND space_active_path(cfg.id))))
            OR (b.site_id IS NULL AND %s='current' AND physical_box_role_access(b.registering_role_id,'aggregation.location.change')))""",
        (box_id,side,side)).fetchone()
    if not row:
        raise HTTPException(404,detail="Box unavailable for this location")
    return row["destination"]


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
            destination = box_destination(c, proposed[box], side)
            if space in proposed and proposed[space]!=destination:
                raise HTTPException(422,detail="The box is in a different space")
            values[space] = destination
        elif space in proposed and (proposed[space]!=values[space] or proposed[space] is None):
            values[box] = None
        values.update({k:proposed[k] for k in (space,box) if k in proposed})
    resolver = """SELECT p.*, CASE WHEN p.current_id IS NULL THEN a.current_box_id END AS pending_box
        FROM physical_location_ids(%s) p LEFT JOIN aggregations a ON a.id=p.current_source"""
    old_eff = c.execute(resolver,(identity,)).fetchone()
    parent = c.execute(resolver,(original["parent_aggregation_id"],)).fetchone()
    effective = {side:values[side+"_space_id"] if values[side+"_space_id"] is not None else parent[side+"_id"]
                 for side in ("current","assigned")}
    if values["current_box_id"] is not None:
        effective["current"] = values["current_space_id"]
    positive = sorted({v for v in (*effective.values(),old_eff["current_id"],old_eff["assigned_id"]) if v and v>0})
    if positive:
        allowed = c.execute("""SELECT count(*) AS n FROM spaces
                       WHERE id=ANY(%s) AND space_site_access(site_id,'aggregation.location.change')""",(positive,)).fetchone()
        if allowed["n"]!=len(positive):
            raise HTTPException(404,detail="Space not found")
    effective["pending_box"] = (values["current_box_id"] or parent["pending_box"]) if effective["current"] is None else None
    pending = {k for k in (old_eff["pending_box"],effective["pending_box"]) if k}
    if pending:
        registrations = c.execute("""SELECT site_id FROM physical_boxes WHERE id=ANY(%s)
            AND (space_site_access(site_id,'aggregation.location.change') OR (site_id IS NULL
                 AND physical_box_role_access(registering_role_id,'aggregation.location.change')))""",(sorted(pending),)).fetchall()
        if len(registrations)!=len(pending):
            raise HTTPException(404,detail="Box unavailable for this location")
        if lock:
            c.execute("SELECT check_placement_sites(%s)",([r["site_id"] for r in registrations],))
    return original,values,old_eff,effective


_IMPACT = """WITH RECURSIVE tree AS (
    SELECT a.id,a.aggregation_number,a.title,0 depth,%(old_current)s::bigint old_current,%(old_assigned)s::bigint old_assigned,
        %(current)s::bigint AS new_current,%(assigned)s::bigint AS new_assigned,%(old_pending)s::bigint old_pending,%(pending_box)s::bigint new_pending
      FROM aggregations a WHERE a.id=%(id)s
    UNION ALL SELECT a.id,a.aggregation_number,a.title,p.depth+1,
        CASE WHEN a.current_box_id IS NULL THEN coalesce(a.current_space_id,p.old_current) ELSE a.current_space_id END,coalesce(a.assigned_space_id,p.old_assigned),
        CASE WHEN a.current_box_id IS NULL THEN coalesce(a.current_space_id,p.new_current) ELSE a.current_space_id END,coalesce(a.assigned_space_id,p.new_assigned),
        CASE WHEN a.current_space_id IS NULL THEN coalesce(a.current_box_id,p.old_pending) END,
        CASE WHEN a.current_space_id IS NULL THEN coalesce(a.current_box_id,p.new_pending) END
      FROM tree p JOIN aggregations a ON a.parent_aggregation_id=p.id
      WHERE (p.old_current,p.old_assigned,p.old_pending) IS DISTINCT FROM (p.new_current,p.new_assigned,p.new_pending)
        AND disposition_private.physical_item_remaining('aggregations',a.id)
), changes AS MATERIALIZED (
 SELECT 'aggregation' AS entity_type,id AS entity_id,aggregation_number AS number,title,depth,
        old_current,old_assigned,new_current,new_assigned,old_pending,new_pending
 FROM tree WHERE depth>0 AND (old_current,old_assigned,old_pending) IS DISTINCT FROM (new_current,new_assigned,new_pending)
 UNION ALL SELECT 'record',r.id,r.record_number,r.title,t.depth,old_current,old_assigned,new_current,new_assigned,old_pending,new_pending
 FROM tree t JOIN records r ON r.aggregation_id=t.id
 WHERE (old_current,old_assigned,old_pending) IS DISTINCT FROM (new_current,new_assigned,new_pending)
), page_aggregation_ids AS (SELECT id FROM tree),
page_record_ids AS (SELECT entity_id AS id FROM changes WHERE entity_type='record'), """+visibility_ctes(page_access=True)+""",
impact AS (SELECT changes.*,CASE entity_type WHEN 'aggregation' THEN entity_id IN (SELECT id FROM authorized_aggregations)
    ELSE entity_id IN (SELECT id FROM authorized_records) END AS visible FROM changes) """


_IMPACT_SUMMARY = """
        SELECT count(*) FILTER (WHERE visible) AS total,
            md5(coalesce(string_agg(concat_ws('/',entity_type,entity_id,old_current,old_assigned,
                new_current,new_assigned,old_pending,new_pending,visible),
                ',' ORDER BY entity_type,entity_id),'')) AS digest,
            coalesce((SELECT jsonb_agg(to_jsonb(p)-'depth' ORDER BY depth,entity_type,entity_id)
                FROM (SELECT depth,entity_type,entity_id,number,title FROM impact
                      WHERE visible ORDER BY depth,entity_type,entity_id LIMIT 50) p),'[]') AS items
        FROM impact"""
_IMPACT_EVENTS = """SELECT append_domain_event('aggregation',entity_id,'RESOURCE_LOCATION_CHANGED',
        jsonb_build_object('old_current',physical_current_address(old_current,old_pending),'old_assigned',physical_location_address(old_assigned),
          'new_current',physical_current_address(new_current,new_pending),'new_assigned',physical_location_address(new_assigned),
          'source_aggregation_id',%(id)s::bigint,'movement_reason',%(reason)s::text,
          'old',jsonb_build_object('effective_current_space_id',old_current,'effective_assigned_space_id',old_assigned,'registering_role_id',(SELECT registering_role_id FROM physical_boxes WHERE id=old_pending AND site_id IS NULL),'current_address',physical_current_address(old_current,old_pending),'assigned_address',physical_location_address(old_assigned),'current_site_id',coalesce((SELECT site_id FROM spaces WHERE id=old_current),(SELECT site_id FROM physical_boxes WHERE id=old_pending)),'assigned_site_id',(SELECT site_id FROM spaces WHERE id=old_assigned)),
          'new',jsonb_build_object('effective_current_space_id',new_current,'effective_assigned_space_id',new_assigned,'registering_role_id',(SELECT registering_role_id FROM physical_boxes WHERE id=new_pending AND site_id IS NULL),'current_address',physical_current_address(new_current,new_pending),'assigned_address',physical_location_address(new_assigned),'current_site_id',coalesce((SELECT site_id FROM spaces WHERE id=new_current),(SELECT site_id FROM physical_boxes WHERE id=new_pending)),'assigned_site_id',(SELECT site_id FROM spaces WHERE id=new_assigned))),NULL) FROM impact WHERE entity_type='aggregation'"""


def packed_impact(c, identity, old, effective, reason):
    """Read the descendants once after the selected children have moved."""
    row = c.execute(_IMPACT + """
        , permitted AS MATERIALIZED (SELECT NOT EXISTS(SELECT FROM impact WHERE NOT visible) AS ok),
          summary AS (""" + _IMPACT_SUMMARY + """),
          events AS MATERIALIZED (""" + _IMPACT_EVENTS + """ AND (SELECT ok FROM permitted))
        SELECT summary.*, permitted.ok, (SELECT count(*) FROM events) AS recorded
        FROM summary CROSS JOIN permitted""", {**impact_args(identity,old,effective),"reason":reason}).fetchone()
    if not row["ok"]:
        raise HTTPException(403,detail="The movement affects protected contents")
    return row


def movement_token(hashes):
    return hashlib.sha256(json.dumps(hashes,sort_keys=True,default=str).encode()).hexdigest()


def impact_args(identity,old,effective):
    return dict(id=identity,old_pending=old["pending_box"],old_current=old["current_id"],old_assigned=old["assigned_id"],**effective)


def _separate(repacking):
    """Use the same child and source checks for selection, review and save."""
    scope = ""
    source = "a.current_space_id=%(origin)s"
    if repacking:
        scope = "JOIN physical_boxes b ON b.id=a.current_box_id"
        source = f"""a.current_space_id IS NULL AND b.current_space_id IS NULL
            AND b.replaced_by_id IS NULL AND b.id<>%(target_box)s
            AND (b.site_id IN ({_MOVABLE_SITES}) OR (b.site_id IS NULL AND
                b.registering_role_id IN (SELECT physical_box_roles('aggregation.location.change'))))"""
    return f"""WITH RECURSIVE children(id) AS (
    SELECT id FROM aggregations WHERE parent_aggregation_id=%(root)s
    UNION ALL SELECT a.id FROM children c JOIN aggregations a ON a.parent_aggregation_id=c.id
), candidate_ids AS MATERIALIZED (
    SELECT a.id FROM children c JOIN aggregations a USING(id) {scope} WHERE {source}
    AND a.medium IN ('physical','mixed') AND disposition_private.physical_item_remaining('aggregations',a.id)
) """


@router.get("/aggregations/{aggregation_id}/accompanying-options")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def accompanying_options(aggregation_id: int, connection: Database, request: Request,
                         destination_box_id: int | None = Query(None, gt=0),
                         offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
    """Show movable children in the source space or in unplaced boxes."""
    proposed = {"current_box_id": destination_box_id} if destination_box_id else {}
    _, _, old, effective = prepare_unit(connection, aggregation_id, proposed, lock=False)
    origin = old["current_id"]
    repacking = destination_box_id is not None
    if repacking:
        if not old["pending_box"] or not effective["pending_box"] or old["pending_box"] == destination_box_id:
            return {"items": [], "total": 0, "has_more": False, "origin": None}
    elif not origin or origin < 0:
        return {"items": [], "total": 0, "has_more": False, "origin": None}
    access = visibility_ctes(candidate_resource="aggregations", ordinary_access=True, movement_items=True)
    source = ("""SELECT NULL::bigint AS id,code AS name,NULL::jsonb AS translations,'box' AS space_type,
                        'Awaiting box placement' AS address,id AS box_id
                 FROM physical_boxes WHERE id=%(source_box)s""" if repacking else
              """SELECT id,name,translations,space_type,space_full_address(id) AS address
                 FROM spaces WHERE id=%(origin)s""")
    result = connection.execute(_separate(repacking) + ", " + access + f""",
        eligible AS MATERIALIZED (SELECT id FROM authorized_aggregations WHERE can_move),
        page AS (SELECT a.id,a.version,a.aggregation_number AS code,a.title,a.current_box_id
                 FROM eligible JOIN aggregations a USING(id)
                 ORDER BY a.aggregation_number,a.id LIMIT %(limit)s OFFSET %(offset)s)
        SELECT s.*,
               (SELECT count(*) FROM eligible) AS total,
               (SELECT jsonb_agg(item ORDER BY code,id) FROM (
                    SELECT p.id,p.version,p.code,p.title,b.code AS current_box_code
                    FROM page p LEFT JOIN physical_boxes b ON b.id=p.current_box_id
               ) item) AS items
        FROM ({source}) s""",
        {"root": aggregation_id, "origin": origin, "limit": limit, "offset": offset,
         "source_box": old["pending_box"], "target_box": destination_box_id}).fetchone()
    total, items = result.pop("total"), result.pop("items") or []
    if not repacking:
        result["name"] = localized_projection(result, preferred_language(connection, request), "name")["name"]
    result.pop("translations")
    for item in items:
        item["current_address"] = result["address"]
    return {"items": items, "total": total, "has_more": offset + limit < total, "origin": result}


def accompanying_moves(c,identity,items,old,destination,box,*,lock):
    if not items:
        return []
    origin = old["current_id"]
    repacking = bool(old["pending_box"] and box and box != old["pending_box"] and destination is None)
    if not repacking and (not origin or origin<=0 or not destination or destination<=0 or destination==origin):
        raise HTTPException(422,detail="Select a new physical location for the accompanying items")
    choices={r["id"]:r["version"] for r in items}
    rows=c.execute(_separate(repacking)+"SELECT id FROM candidate_ids WHERE id=ANY(%(ids)s) ORDER BY id",
                   {"root":identity,"origin":origin,"target_box":box,"ids":sorted(choices)}).fetchall()
    if len(rows)!=len(choices) or len(items)!=len(choices):
        raise HTTPException(409,detail="Review the accompanying items again")
    for row in rows:
        unit=authorize_unit(c,row["id"],lock=lock)
        if unit["version"]!=choices[row["id"]]:
            raise HTTPException(412,detail="An accompanying item has changed")
    return [(r["id"],{"current_space_id":destination,"current_box_id":box},choices[r["id"]]) for r in rows]


def movement_reason_policy(original, values, old, effective):
    """Check explicit Missing declarations and the effective home after inheritance."""
    if any(values[key] == -2 and original[key] != -2 for key in ("current_space_id", "assigned_space_id")):
        return "required"
    if (original["assigned_space_id"] or 0) > 0 and values["assigned_space_id"] is None:
        return "required" if effective["assigned"] is None else "omit"
    if (old["assigned_id"] or 0) > 0 and (
        effective["assigned"] != old["assigned_id"] or values["assigned_box_id"] != original["assigned_box_id"]
    ):
        return "optional"
    return "omit"


def unit_preview(c,identity,proposed):
    proposed=dict(proposed)
    accompanying=proposed.pop("accompanying",[])
    original,values,old,effective = prepare_unit(c,identity,proposed,lock=False)
    selected=accompanying_moves(c,identity,accompanying,old,effective["current"],values["current_box_id"],lock=False)
    # The token covers all changes. Only the count and the page use the view permission.
    preview = c.execute(_IMPACT+_IMPACT_SUMMARY,impact_args(identity,old,effective)).fetchone()
    count = preview["total"]
    hashes=[original["version"],values,old,effective,preview["digest"]]
    summary=preview["items"]
    for child,changes,_ in selected:
        detail=unit_preview(c,child,changes)
        hashes.append([child,detail["review_token"]])
        count+=detail["affected_descendant_count"]+1
        unit=c.execute("SELECT aggregation_number AS number,title FROM aggregations WHERE id=%s",(child,)).fetchone()
        summary.extend([dict(entity_type="aggregation",entity_id=child,**unit),*detail["affected_descendants"]])
    addresses=c.execute("SELECT physical_current_address(%s,%s) AS current_address,physical_location_address(%s) AS assigned_address",
                        (effective["current"],effective["pending_box"],effective["assigned"])).fetchone()
    codes = c.execute("""SELECT (SELECT code FROM physical_boxes WHERE id=%s) AS current_box_code,
                          (SELECT code FROM physical_boxes WHERE id=%s) AS assigned_box_code""",
                      (values["current_box_id"],values["assigned_box_id"])).fetchone()
    return dict(**addresses,**codes,reason_policy=movement_reason_policy(original,values,old,effective),
                affected_descendant_count=count,affected_descendants=summary[:50],preview_truncated=count>50,
                review_token=movement_token(hashes))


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
    if not reason and movement_reason_policy(original,values,old,effective) == "required":
        raise HTTPException(422, detail="Give a reason for this location change")
    selected=accompanying_moves(c,identity,accompanying,old,effective["current"],values["current_box_id"],lock=True)
    args = impact_args(identity,old,effective)
    before = location_snapshot(c,original,dict(current=old["current_id"],assigned=old["assigned_id"],pending_box=old["pending_box"]))
    c.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason',%s,true)",(reason or "",))
    if c.execute(_IMPACT+"SELECT 1 FROM impact WHERE NOT visible LIMIT 1",args).fetchone():
        raise HTTPException(403,detail="The movement affects protected contents")
    c.execute(_IMPACT+_IMPACT_EVENTS,{**args,"reason":reason})
    updated = store_movement(c,identity,values,version,before,effective,reason)
    for child,changes,child_version in selected:
        unit_change(c,child,changes,child_version,reason)
    command.finish({"id":identity})
    return updated


def store_movement(c,identity,values,version,before,effective,reason,*,packing=False):
    c.execute("SELECT set_config('app.suppress_ordinary_history','authorized',true)")
    if packing:
        # The packing receipt contains only a count. Do not fetch a display row.
        updated = c.execute("""UPDATE aggregations SET current_space_id=%s, assigned_space_id=%s,
                current_box_id=%s, assigned_box_id=%s WHERE id=%s AND version=%s RETURNING id""",
                (*(values[key] for key in FIELDS), identity, version)).fetchone()
        if updated is None:
            raise HTTPException(412,detail="The aggregation has changed")
    else:
        updated = update_row(c,"aggregations",identity,values,version)
    c.execute("SELECT set_config('app.suppress_ordinary_history','',true)")
    c.execute("SELECT append_domain_event('aggregation',%s,'RESOURCE_LOCATION_CHANGED',%s,%s)",
              (identity,Jsonb({"old":before,"new":location_snapshot(c,values,effective),"authorization_basis":"governed","movement_reason":reason}),None))
    return updated


class BoxPlacement(ApiModel):
    placement_mode: Literal["temporary", "permanent"] | None = None
    physical_confirmed: bool = False
    review_token: str | None = None
    current_space_id: int | None = Field(None,gt=0)
    assigned_space_id: int | None = Field(None,gt=0)
    reason: NonBlankString | None = None

    @model_validator(mode="after")
    def has_location(self):
        if not self.model_fields_set.intersection(("current_space_id","assigned_space_id")):
            raise ValueError("Select a location to change.")
        if self.placement_mode and self.current_space_id is None:
            raise ValueError("Select a destination for the box.")
        if self.placement_mode == "temporary" and "assigned_space_id" in self.model_fields_set:
            raise ValueError("Temporary placement keeps the assigned home.")
        if self.placement_mode == "permanent" and self.current_space_id != self.assigned_space_id:
            raise ValueError("Permanent placement requires the same destination for both locations.")
        return self


def box_scope(c,box_id,requested,*,lock):
    if lock:
        acquire_continuity_shared_lock(c)
    box = c.execute("SELECT * FROM physical_boxes WHERE id=%s",(box_id,)).fetchone()
    if box is None or box["replaced_by_id"] is not None:
        raise HTTPException(404,detail="Box not found")
    new = {side:requested.get(side,box[side]) for side in ("current_space_id","assigned_space_id")}
    ids = {k for k in (box["current_space_id"],box["assigned_space_id"],*new.values()) if k is not None}
    if box["site_id"] is None:
        if not c.execute("SELECT physical_box_role_access(%s,'aggregation.location.change') AS allowed",
                         (box["registering_role_id"],)).fetchone()["allowed"]:
            raise HTTPException(404,detail="Box not found")
    elif box["current_space_id"] is None or new["current_space_id"] is None:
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


def box_members(c,box,new,mode):
    """A permanent placement includes packed units even when the box is already there."""
    current = box["current_space_id"]!=new["current_space_id"]
    home = box["assigned_space_id"]!=new["assigned_space_id"]
    return c.execute("""SELECT a.id,a.version,a.current_box_id,a.assigned_box_id,
                a.assigned_space_id,l.assigned_id AS old_home
            FROM aggregations a CROSS JOIN LATERAL physical_location_ids(a.id) l
            WHERE (%s AND a.current_box_id=%s) OR (%s AND a.assigned_box_id=%s) ORDER BY a.id""",
            (current or mode=="permanent",box["id"],home,box["id"])).fetchall()


def box_review_token(c,box,new,members,mode=None):
    state=c.execute("""WITH RECURSIVE paths AS (
          SELECT id,parent_id,version,site_id,hierarchy_id FROM spaces WHERE id=ANY(%s)
          UNION SELECT s.id,s.parent_id,s.version,s.site_id,s.hierarchy_id FROM paths p JOIN spaces s ON s.id=p.parent_id)
          SELECT p.id,p.version,h.version AS template_version,c.box_limit,c.terminal_limit,c.publication,c.box_usage
          FROM paths p JOIN space_hierarchies h ON h.id=p.hierarchy_id JOIN space_sites c ON c.id=p.site_id ORDER BY p.id""",
          ([v for v in [box["current_space_id"],box["assigned_space_id"],*new.values()] if v],)).fetchall()
    return hashlib.sha256(json.dumps([box["id"],box["version"],new,members,state,mode],sort_keys=True,default=str).encode()).hexdigest()


def write_box_locations(c,box,new,*,replacement=False):
    fields=("id","code","version","current_space_id","assigned_space_id")
    if not replacement and all(box[key]==value for key,value in new.items()):
        return {key:box[key] for key in fields}
    return c.execute("""UPDATE physical_boxes SET current_space_id=%s,assigned_space_id=%s
        WHERE id=%s RETURNING id,code,version,current_space_id,assigned_space_id""",
        (new["current_space_id"],new["assigned_space_id"],box["id"])).fetchone()


@router.post("/boxes/{box_id}/placement-preview")
@operation_policy("resource_scoped","aggregation.location.change")
def preview_box(box_id:int,payload:BoxPlacement,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=50)):
    box,new=box_scope(connection,box_id,payload.model_dump(exclude_unset=True),lock=False)
    members=box_members(connection,box,new,payload.placement_mode)
    for member in members:
        authorize_unit(connection,member["id"],lock=False)
    # Use the effective home. A child can inherit it from a parent outside this box.
    rows=connection.execute("""WITH allowed AS MATERIALIZED (
            SELECT id FROM space_sites WHERE space_site_access(id,'aggregation.location.change'))
        SELECT a.id,a.aggregation_number AS code,a.current_box_id IS NOT DISTINCT FROM %(box)s AS present,
            CASE WHEN l.assigned_id<0 OR s.site_id IN (SELECT id FROM allowed)
                 THEN physical_location_address(l.assigned_id) END AS old_address,
            coalesce(s.site_id NOT IN (SELECT id FROM allowed),false) AS restricted
        FROM aggregations a CROSS JOIN LATERAL physical_location_ids(a.id) l
        LEFT JOIN spaces s ON s.id=l.assigned_id AND s.id>0
        WHERE a.id=ANY(%(ids)s) ORDER BY a.id LIMIT %(limit)s OFFSET %(offset)s""",
        dict(box=box_id,ids=[m["id"] for m in members],offset=offset,limit=limit)).fetchall()
    return dict(version=box["version"],affected_members=len(members),members=rows,
        packed=sum(m["current_box_id"]==box_id for m in members),
        prior_homes=sum((m["old_home"] or 0)>0 for m in members),
        replaced_homes=sum((m["old_home"] or 0)>0 and m["old_home"]!=new["assigned_space_id"]
            and (m["assigned_box_id"]==box_id or payload.placement_mode=="permanent") for m in members),
        review_token=box_review_token(connection,box,new,members,payload.placement_mode),
        **location_snapshot(connection,new))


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
    if box["assigned_space_id"] and new["assigned_space_id"] is None and not payload.reason:
        raise HTTPException(422, detail="Give a reason for removing the assigned location")
    if payload.placement_mode and not payload.physical_confirmed:
        raise HTTPException(422,detail="Confirm the physical placement of the box")
    members=box_members(connection,box,new,payload.placement_mode)
    if not payload.review_token or payload.review_token!=box_review_token(connection,box,new,members,payload.placement_mode):
        raise HTTPException(409,detail="Review the current placement and contents")
    for member in members:
        authorize_unit(connection,member["id"],lock=True)
    connection.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason',%s,true)",(payload.reason or "",))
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
        if payload.placement_mode=="permanent" and member["current_box_id"]==box_id:
            if member["assigned_box_id"]!=box_id or member["assigned_space_id"]!=new["assigned_space_id"]:
                changes.update(assigned_box_id=box_id,assigned_space_id=new["assigned_space_id"])
        if changes:
            unit_change(connection,member["id"],changes,member["version"],payload.reason)
    command.finish(result)
    return result


_PICKER_ROLES = """SELECT DISTINCT a.role_id FROM user_role_assignments a WHERE a.user_id=current_user_id()
        AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
        AND role_effectively_active(a.role_id)"""

_MOVABLE_SITES = f"""SELECT DISTINCT cfg.id FROM space_sites cfg
    JOIN space_site_grants g ON g.site_id=cfg.id AND g.permission_code='aggregation.location.change'
    JOIN ({_PICKER_ROLES}) roles USING(role_id)
    WHERE cfg.publication='published'
      AND (SELECT user_has_global_privilege(current_user_id(),'aggregation.location.change'))"""


def _escape_like(value):
    return "%"+value.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"


def picker_context(c, aggregation_id, side, security_level_id):
    """Find the highest security level that will use the selected location."""
    unit = authorize_unit(c,aggregation_id,lock=False) if aggregation_id else {}
    rank = c.execute(f"""WITH RECURSIVE contents(id,security_level_id) AS (
            SELECT id,security_level_id FROM aggregations WHERE id=%s
            UNION ALL SELECT a.id,a.security_level_id FROM contents p JOIN aggregations a ON a.parent_aggregation_id=p.id
              WHERE a.{side}_space_id IS NULL AND a.{side}_box_id IS NULL AND a.medium<>'digital'
                AND disposition_private.physical_item_remaining('aggregations',a.id)
        ), levels AS (SELECT security_level_id AS id FROM contents UNION SELECT r.security_level_id FROM contents p
            JOIN records r ON r.aggregation_id=p.id WHERE r.medium<>'digital'
            AND disposition_private.physical_item_remaining('records',r.id)
            UNION SELECT %s::bigint)
        SELECT max(sl.level_number) AS rank FROM levels JOIN security_levels sl USING(id)""",
        (aggregation_id,security_level_id)).fetchone()["rank"]
    return dict(rank=rank,unit=aggregation_id,old_space=unit.get(side+"_space_id"),
                old_box=unit.get(side+"_box_id"),home_space=unit.get("assigned_space_id"),home_box=unit.get("assigned_box_id"))


@router.get("/placement-options")
@operation_policy("relationship_scoped")
def placement_options(connection:Database,request:Request,q:str=Query("",max_length=200),kind:str|None=None,
                      site_id:int|None=None,site_code:str=Query("",max_length=100),parent_id:int|None=None,browse:bool=False,selected_id:int|None=None,include_branches:bool=False,
                      offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100),
                      side:Annotated[str,Query(pattern="^(current|assigned)$")]="current",
                      aggregation_id:int|None=None,security_level_id:int|None=None):
    params={"q":_escape_like(q.strip()),"empty":not q.strip(),"site":site_id,"site_code":site_code.strip(),"parent":parent_id,
            "id":selected_id,"kind":kind,"browse":browse,"branches":include_branches,"side":side,"limit":limit+1,"offset":offset}
    params["language"] = preferred_language(connection, request)
    params.update(picker_context(connection,aggregation_id,side,security_level_id) if aggregation_id or security_level_id else {"rank":None,"unit":None})
    # Select one page before computing availability and the access to its contents.
    rows=connection.execute("""WITH RECURSIVE permitted AS MATERIALIZED (
        """+_MOVABLE_SITES+"""
    ), roots AS MATERIALIZED (
        SELECT root.id,root.name,root.translations,cfg.box_usage,cfg.terminal_limit,h.levels
        FROM permitted p JOIN spaces root ON root.id=p.id JOIN space_sites cfg ON cfg.id=p.id
        JOIN space_hierarchies h ON h.id=root.hierarchy_id
        WHERE root.space_type='site' AND (%(site)s::bigint IS NULL OR root.id=%(site)s)
          AND (%(site_code)s='' OR lower(root.code)=lower(%(site_code)s))
    ), page AS MATERIALIZED (
        SELECT s.id,s.parent_id,s.code,coalesce(labels.node->>'name',s.name) AS name,s.storage_order,s.space_type,s.site_id,
            root.levels[cardinality(root.levels)] AS terminal,s.security_level_id,root.box_usage,
            root.levels[array_position(root.levels,s.space_type)+1] AS child_type,
            coalesce(labels.site->>'name',root.name) AS site_name,
            CASE WHEN %(browse)s THEN ARRAY[s.storage_order::bigint,s.id] ELSE (
            WITH RECURSIVE ancestors(id,parent_id,ordering) AS (
                SELECT s.id,s.parent_id,ARRAY[s.storage_order::bigint,s.id]
                UNION ALL SELECT a.id,a.parent_id,ARRAY[a.storage_order::bigint,a.id]||p.ordering
                FROM ancestors p JOIN spaces a ON a.id=p.parent_id)
            SELECT ordering FROM ancestors WHERE parent_id IS NULL) END AS sort_path
        FROM spaces s JOIN roots root ON root.id=s.site_id
        CROSS JOIN LATERAL (SELECT
            coalesce(s.translations->%(language)s,s.translations->split_part(%(language)s,'-',1)) AS node,
            coalesce(root.translations->%(language)s,root.translations->split_part(%(language)s,'-',1)) AS site) labels
        WHERE (%(id)s::bigint IS NULL OR s.id=%(id)s)
          AND (CASE WHEN %(browse)s THEN s.parent_id IS NOT DISTINCT FROM %(parent)s::bigint ELSE %(branches)s OR s.space_type=root.levels[cardinality(root.levels)] END)
          AND (%(kind)s::text IS NULL OR s.space_type=%(kind)s)
          AND (%(empty)s OR s.code ILIKE %(q)s OR s.name ILIKE %(q)s OR labels.node->>'name' ILIKE %(q)s
               OR root.name ILIKE %(q)s OR labels.site->>'name' ILIKE %(q)s OR space_full_address(s.id) ILIKE %(q)s)
        ORDER BY sort_path LIMIT %(limit)s OFFSET %(offset)s
    ), ancestor(id,node_id,parent_id,deactivated) AS (
        SELECT p.id,s.id,s.parent_id,s.deactivated FROM page p JOIN spaces s USING(id)
        UNION ALL SELECT a.id,s.id,s.parent_id,s.deactivated FROM ancestor a JOIN spaces s ON s.id=a.parent_id
    ), subtree AS MATERIALIZED (
        SELECT id,space_type FROM page WHERE space_type=terminal
    ), """ + _LOCATION_CLAIMS + """,
    incoming_members AS MATERIALIZED (SELECT h.destination,h.item_id FROM physical_move_holds h
        JOIN subtree s ON s.id=h.destination WHERE h.kind='aggregation'),
    candidate_ids AS MATERIALIZED (SELECT aggregation_id AS id FROM by_space UNION SELECT item_id FROM incoming_members), """+visibility_ctes(
        candidate_resource="aggregations",ordinary_access=True)+""",
    usage AS (
        SELECT c.space_id,count(*) AS claimed,bool_or(c.home) AS reserved,
               bool_or(c.aggregation_id=%(unit)s::bigint) AS has_claim,bool_or(v.id IS NULL) AS restricted
        FROM by_space c LEFT JOIN authorized_aggregations v ON v.id=c.aggregation_id GROUP BY c.space_id
    ), slot_boxes AS (
        SELECT space_id,max(code) FILTER (WHERE side=%(side)s AND replaced_by_id IS NULL) AS code FROM (
            SELECT s.id AS space_id,b.code,b.replaced_by_id,'current' AS side
            FROM subtree s JOIN physical_boxes b ON b.current_space_id=s.id WHERE s.space_type='slot'
            UNION ALL
            SELECT s.id,b.code,b.replaced_by_id,'assigned'
            FROM subtree s JOIN physical_boxes b ON b.assigned_space_id=s.id WHERE s.space_type='slot'
        ) positions GROUP BY space_id
    )
    SELECT p.*,
        CASE WHEN p.space_type<>p.terminal THEN (SELECT count(*) FROM spaces child WHERE child.parent_id=p.id) END AS child_count,
        b.code AS slot_box,
        sl.name AS ceiling,coalesce(sl.level_number<%(rank)s::integer,false) AS security_blocked,p.space_type=p.terminal AS is_terminal,space_full_address(p.id) AS address,
        coalesce(u.has_claim,false) AS has_claim,
        NOT (EXISTS(SELECT FROM ancestor a WHERE a.id=p.id AND a.deactivated)) AS active,
        CASE WHEN p.space_type<>p.terminal OR u.restricted OR EXISTS(
            SELECT 1 FROM incoming_members h LEFT JOIN authorized_aggregations a ON a.id=h.item_id
            WHERE h.destination=p.id AND a.id IS NULL) THEN NULL
             WHEN incoming.exclusive THEN 0
             WHEN p.space_type='slot' THEN (b.space_id IS NULL AND NOT coalesce(u.reserved,false))::int
             ELSE root.terminal_limit-coalesce(u.claimed,0)-coalesce(incoming.demand,0) END AS available
    FROM page p JOIN security_levels sl ON sl.id=p.security_level_id JOIN roots root ON root.id=p.site_id
    LEFT JOIN LATERAL (SELECT * FROM physical_incoming WHERE id=p.id OFFSET 0) incoming ON true LEFT JOIN usage u ON u.space_id=p.id LEFT JOIN slot_boxes b ON b.space_id=p.id
    ORDER BY p.sort_path""",params).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


@router.get("/box-registration-options")
@operation_policy("relationship_scoped")
def box_registration_options(connection: Database, request: Request, q: str = Query("", max_length=200),
                             offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
                             side: str = Query("current", pattern="^(current|assigned)$"),
                             aggregation_id: int | None = None, security_level_id: int | None = None):
    rank = picker_context(connection, aggregation_id, side, security_level_id)["rank"]
    rows = connection.execute(f"""WITH eligible AS MATERIALIZED (
        SELECT g.site_id FROM space_site_grants g JOIN ({_PICKER_ROLES}) roles USING (role_id)
        WHERE g.permission_code IN ('spaces.administer','aggregation.location.change')
          AND (SELECT user_has_global_privilege(current_user_id(),'spaces.administer'))
          AND (SELECT user_has_global_privilege(current_user_id(),'aggregation.location.change'))
        GROUP BY g.site_id HAVING count(DISTINCT g.permission_code)=2
    )
    SELECT root.id,root.code,coalesce(label.name,root.name) AS name FROM eligible e JOIN spaces root ON root.id=e.site_id
    CROSS JOIN LATERAL (SELECT coalesce(root.translations->%(language)s,
        root.translations->split_part(%(language)s,'-',1))->>'name' AS name) label
    JOIN space_sites cfg ON cfg.id=root.id JOIN security_levels sl ON sl.id=root.security_level_id
    WHERE cfg.publication='published' AND NOT root.deactivated AND cfg.box_usage<>'not_used'
      AND (%(rank)s::integer IS NULL OR sl.level_number >= %(rank)s)
      AND (%(empty)s OR root.code ILIKE %(q)s OR root.name ILIKE %(q)s OR label.name ILIKE %(q)s)
    ORDER BY root.storage_order,root.code,root.id LIMIT %(limit)s OFFSET %(offset)s""",
        {"rank": rank, "language": preferred_language(connection, request), "empty": not q.strip(), "q": _escape_like(q.strip()),
         "limit": limit + 1, "offset": offset}).fetchall()
    before_site = connection.execute("""SELECT EXISTS (SELECT physical_box_roles('spaces.administer')
        INTERSECT SELECT physical_box_roles('aggregation.location.change')) AS allowed""").fetchone()["allowed"]
    return {"items":rows[:limit],"has_more":len(rows)>limit,"before_site":before_site}


@router.get("/box-options")
@operation_policy("relationship_scoped")
def box_options(connection:Database,request:Request,side:str=Query(pattern="^(current|assigned)$"),q:str=Query("",max_length=200),
                selected_id:int|None=None,space_id:int|None=None,without_home:bool=False,aggregation_id:int|None=None,security_level_id:int|None=None,
                offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    params = picker_context(connection,aggregation_id,side,security_level_id)
    params.update(side=side,q=_escape_like(q.strip()),empty=not q.strip(),language=preferred_language(connection,request),without_home=without_home,selected=selected_id,
                  space=space_id,limit=limit+1,offset=offset)
    params["scan"] = None
    if q.strip().upper().startswith("W1-B-"):
        try:
            params["scan"] = UUID(hex=q.strip()[5:])
        except ValueError:
            pass
    rows=connection.execute(f"""WITH RECURSIVE allowed AS MATERIALIZED ({_MOVABLE_SITES}),
        packing_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id),
        page AS MATERIALIZED (
            SELECT b.id,b.code,b.external_reference,b.{side}_space_id AS space_id,b.site_id AS registration_site,
                CASE WHEN b.site_id=p.id THEN coalesce(registration.translations->%(language)s->>'name',
                    registration.translations->split_part(%(language)s,'-',1)->>'name',registration.name) END AS site_name,
                (b.current_space_id IS NULL OR EXISTS(SELECT FROM spaces cur JOIN allowed a ON a.id=cur.site_id
                    WHERE cur.id=b.current_space_id)) AS can_place,
                b.current_space_id,b.assigned_space_id,cfg.box_usage,coalesce(s.security_level_id,registration.security_level_id) AS security_level_id,s.space_type,
                space_full_address(s.id) AS address
            FROM physical_boxes b LEFT JOIN spaces registration ON registration.id=b.site_id LEFT JOIN spaces s ON s.id=b.{side}_space_id
            LEFT JOIN allowed p ON p.id=coalesce(s.site_id,b.site_id) LEFT JOIN space_sites cfg ON cfg.id=p.id
            WHERE (p.id IS NOT NULL OR (b.site_id IS NULL AND b.registering_role_id IN (SELECT id FROM packing_roles)))
              AND b.replaced_by_id IS NULL AND (%(selected)s::bigint IS NULL OR b.id=%(selected)s)
              AND (%(space)s::bigint IS NULL OR s.id=%(space)s)
              AND (NOT %(without_home)s OR b.assigned_space_id IS NULL)
              AND (%(empty)s OR b.code ILIKE %(q)s OR b.external_reference ILIKE %(q)s OR space_full_address(s.id) ILIKE %(q)s OR
                   b.id IN (SELECT entity_id FROM physical_scan_labels WHERE kind='box' AND retired_at IS NULL
                     AND identifier=%(scan)s::uuid))
            ORDER BY b.code,b.id LIMIT %(limit)s OFFSET %(offset)s
        ), members AS MATERIALIZED (
            SELECT p.id AS box_id,a.id,a.current_box_id=p.id AS packed FROM page p JOIN aggregations a ON a.current_box_id=p.id OR a.assigned_box_id=p.id
        ), candidate_ids AS MATERIALIZED (SELECT DISTINCT id FROM members),
        {visibility_ctes(candidate_resource="aggregations",ordinary_access=True)},
        capacities AS (
            SELECT p.id,(SELECT min(cfg.box_limit) FROM spaces s JOIN space_sites cfg ON cfg.id=s.site_id
                WHERE s.id IN (coalesce(p.current_space_id,p.registration_site),p.assigned_space_id))
                - (SELECT count(*) FROM members m WHERE m.box_id=p.id AND m.id IS DISTINCT FROM %(unit)s::bigint) AS remaining,
                EXISTS(SELECT FROM members m WHERE m.box_id=p.id AND m.id=%(unit)s::bigint) AS has_claim,
                NOT EXISTS(SELECT FROM members m WHERE m.box_id=p.id AND NOT EXISTS(
                    SELECT FROM authorized_aggregations v WHERE v.id=m.id)) AS readable
            FROM page p
        )
        SELECT p.id,p.code,p.space_id,p.address,p.external_reference,p.site_name,p.can_place,
            CASE WHEN p.can_place THEN p.current_space_id END AS current_space_id,
            c.remaining<=0 AS blocked_full,
            EXISTS(SELECT FROM members m WHERE m.box_id=p.id AND m.packed AND m.id=%(unit)s::bigint) AS already_packed,
            CASE WHEN c.readable THEN (SELECT count(*) FROM members m WHERE m.box_id=p.id AND m.packed) END AS packed,
            CASE WHEN c.readable THEN c.remaining+(SELECT count(*) FROM members m WHERE m.box_id=p.id AND m.id IS DISTINCT FROM %(unit)s::bigint) END AS box_limit,
            CASE WHEN c.readable AND c.remaining IS NOT NULL THEN greatest(0,c.remaining - c.has_claim::integer) END AS remaining,
            CASE WHEN p.space_id IS NULL AND %(side)s='assigned' THEN 'no_box_home'
                 WHEN p.box_usage='not_used' THEN 'boxes_prohibited'
                 WHEN sl.level_number<%(rank)s::integer THEN 'security_blocked'
                 WHEN p.registration_site IS NOT NULL AND NOT space_active_path(coalesce(p.space_id,p.registration_site))
                    AND p.id IS DISTINCT FROM %(old_box)s::bigint AND NOT
                    (%(side)s='current' AND p.id IS NOT DISTINCT FROM %(home_box)s::bigint
                     AND p.space_id IS NOT NULL AND p.space_id IS NOT DISTINCT FROM %(home_space)s::bigint) THEN 'inactive'
                 WHEN c.remaining<=0 THEN 'no_capacity'
                 WHEN p.space_id IS NOT NULL AND p.space_type<>'slot' AND
                    NOT EXISTS(SELECT FROM physical_space_claims(p.space_id) WHERE aggregation_id=%(unit)s)
                    AND (SELECT available FROM physical_space_measures(p.space_id))=0 THEN 'no_capacity'
            END AS restriction
        FROM page p JOIN capacities c USING(id) LEFT JOIN security_levels sl ON sl.id=p.security_level_id
        ORDER BY p.code,p.id""",params).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


# Each inherited claim starts at an explicit current or assigned space.
# Check each such space once. An empty slot needs no inheritance walk.
_LOCATION_CLAIMS = """
    locations AS MATERIALIZED (
        SELECT a.current_space_id AS id FROM aggregations a JOIN subtree s ON s.id=a.current_space_id
        UNION SELECT a.assigned_space_id FROM aggregations a JOIN subtree s ON s.id=a.assigned_space_id
    ), by_space AS MATERIALIZED (
        SELECT l.id AS space_id,c.* FROM locations l CROSS JOIN LATERAL physical_space_claims(l.id) c
    )"""


def storage_candidates(node, *, slot_page=False):
    if slot_page:
        scope = "SELECT id,space_type FROM spaces WHERE id=ANY(%(slots)s) AND parent_id=%(space)s AND space_type='slot'"
    elif node["space_type"] == "site":
        scope = "SELECT id,space_type FROM spaces WHERE site_id=%(space)s"
    else:
        scope = """
            SELECT id,space_type FROM spaces WHERE id=%(space)s
            UNION ALL SELECT s.id,s.space_type FROM spaces s JOIN subtree p ON s.parent_id=p.id"""
    return f"""WITH RECURSIVE subtree(id,space_type) AS ({scope}),
        {_LOCATION_CLAIMS}, claims AS MATERIALIZED (
            SELECT aggregation_id AS id,bool_or(present) AS present,bool_or(home) AS home
            FROM by_space GROUP BY aggregation_id
        ), scoped_holds AS MATERIALIZED (
            SELECT destination,kind,item_id,order_id,line FROM physical_move_holds
            WHERE destination=ANY(ARRAY(SELECT id FROM subtree))
        ), incoming_claims AS MATERIALIZED (
            SELECT destination AS space_id,item_id AS aggregation_id FROM scoped_holds WHERE kind='aggregation'
        ), candidate_ids AS MATERIALIZED (SELECT id FROM claims UNION SELECT aggregation_id FROM incoming_claims), """ + visibility_ctes(
            candidate_resource="aggregations", ordinary_access=True)


# Count actual box positions and aggregation homes. A slot can be in both
# counts, but it reduces the available count only once.
_SLOT_POSITIONS = """
    positions AS (
        SELECT current_space_id AS space_id,true AS here FROM physical_boxes WHERE current_space_id IS NOT NULL
        UNION ALL
        SELECT assigned_space_id,false FROM physical_boxes WHERE assigned_space_id IS NOT NULL
        UNION ALL
        SELECT space_id,false FROM by_space WHERE home
    )"""


def add_slot_states(connection, parent, page):
    """Check all claims on the authorized page together. Hide both flags for a restricted slot."""
    rows = connection.execute(storage_candidates(parent, slot_page=True) + ", " + _SLOT_POSITIONS + """,
        restricted AS (
            SELECT DISTINCT b.space_id FROM (SELECT space_id,aggregation_id FROM by_space
                UNION ALL SELECT * FROM incoming_claims) b LEFT JOIN authorized_aggregations a
                ON a.id=b.aggregation_id WHERE a.id IS NULL
        )
        SELECT s.id,coalesce(bool_or(p.here),false) AS occupied,
               coalesce(bool_or(NOT p.here),false) AS reserved
        FROM subtree s LEFT JOIN positions p ON p.space_id=s.id
        LEFT JOIN restricted r ON r.space_id=s.id
        WHERE r.space_id IS NULL GROUP BY s.id""",
        {"space": parent["id"], "slots": [item["id"] for item in page]}).fetchall()
    visible = {r["id"]: r for r in rows}
    for item in page:
        flags = visible.get(item["id"], {})
        item.update(occupied=flags.get("occupied"), reserved=flags.get("reserved"))


_SLOT_TOTALS = _SLOT_POSITIONS + """, used AS (
        SELECT count(DISTINCT p.space_id) FILTER (WHERE p.here) AS occupied,
               count(DISTINCT p.space_id) FILTER (WHERE NOT p.here) AS reserved,
               count(DISTINCT p.space_id) AS taken
        FROM positions p JOIN subtree s ON s.id=p.space_id WHERE s.space_type='slot'
    ), slots AS (
        SELECT count(*) AS terminal_count FROM subtree WHERE space_type='slot'
    )
    SELECT terminal_count,terminal_count AS slot_count,occupied,reserved,
           CASE WHEN terminal_count>0 THEN terminal_count-taken-(SELECT count(DISTINCT destination) FROM scoped_holds i
              WHERE NOT EXISTS(SELECT FROM positions p WHERE p.space_id=i.destination)) END AS available,
           CASE WHEN terminal_count>0 THEN terminal_count=occupied END AS full
    FROM slots CROSS JOIN used"""


_DIRECT_TOTALS = """
    units AS (
        SELECT space_id,count(*) FILTER (WHERE present) AS here,
               count(*) FILTER (WHERE home) AS homes,count(*) AS claimed
        FROM by_space GROUP BY space_id
    ), demand AS (
        SELECT space_id,count(*) AS claimed FROM (
            SELECT space_id,aggregation_id FROM by_space UNION SELECT * FROM incoming_claims
        ) x GROUP BY space_id
    )
    SELECT count(*) AS terminal_count,0 AS slot_count,
           coalesce(sum(u.here),0)::bigint AS occupied,coalesce(sum(u.homes),0)::bigint AS reserved,
           sum(%(capacity)s::bigint-coalesce(i.claimed,0))::bigint AS available,
           bool_and(coalesce(u.here,0)>=%(capacity)s::bigint) AS full
    FROM subtree s LEFT JOIN demand i ON i.space_id=s.id LEFT JOIN units u ON u.space_id=s.id WHERE s.space_type=%(terminal)s"""


def visible_measures(connection, node, terminal_limit):
    terminal = node["levels"][-1]
    totals = _SLOT_TOTALS if terminal == "slot" else _DIRECT_TOTALS
    row = connection.execute(storage_candidates(node) + f""",
        measures AS (WITH {totals})
        SELECT measures.*,(SELECT count(DISTINCT (order_id,line)) FROM scoped_holds) AS move_holds,NOT EXISTS (
            SELECT id FROM candidate_ids EXCEPT SELECT id FROM authorized_aggregations
        ) AS visible FROM measures""",
        {"space": node["id"], "terminal": terminal, "capacity": terminal_limit}).fetchone()
    if not row.pop("visible"):
        row.update(dict.fromkeys(("occupied", "reserved", "available", "full", "move_holds")))
    if not row.get("move_holds"):
        row.pop("move_holds",None)
    return row


@router.get("/nodes/{space_id}/holdings")
@operation_policy("relationship_scoped")
def holdings(space_id: int, connection: Database, request: Request,
             view: Literal["combined", "boxes", "aggregations", "counts"] = "combined",
             sort: Literal["code", "current", "assigned"] = "code", descending: bool = False,
             offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    from .physical_spaces import _detail, _tab_header
    node = _detail(connection, space_id)
    language = preferred_language(connection, request)
    header = _tab_header(connection, node, request, language)
    if view != "combined":
        from .physical_holdings import holdings_page
        return holdings_page(connection, storage_candidates(node), header, language, view,
                             sort, descending, offset, limit)
    rows=connection.execute(storage_candidates(node)+""", items AS (
        SELECT 'box' AS kind,b.id,b.code,b.current_space_id IN (SELECT id FROM subtree) AS present,
           b.assigned_space_id IN (SELECT id FROM subtree) AS home FROM physical_boxes b
           WHERE (b.current_space_id IN (SELECT id FROM subtree) OR b.assigned_space_id IN (SELECT id FROM subtree))
             AND (b.current_space_id IS NULL OR physical_readable_space(b.current_space_id) IS NOT NULL)
             AND (b.assigned_space_id IS NULL OR physical_readable_space(b.assigned_space_id) IS NOT NULL)
        UNION ALL SELECT 'aggregation',a.id,a.aggregation_number,claim.present,claim.home
           FROM claims claim JOIN authorized_aggregations access USING(id) JOIN aggregations a USING(id)
        ), page AS (SELECT * FROM items ORDER BY kind,code,id LIMIT %(limit)s OFFSET %(offset)s)
        """+f"""SELECT p.*,CASE WHEN p.kind='box' THEN {BOX_FULL} END AS full
        FROM page p LEFT JOIN physical_boxes b ON p.kind='box' AND b.id=p.id
        ORDER BY p.kind,p.code,p.id""",
        {"space":space_id,"limit":limit+1,"offset":offset}).fetchall()
    return {"space": header, "items":rows[:limit],"has_more":len(rows)>limit}


@router.get("/boxes/{box_id}")
@operation_policy("relationship_scoped")
def box_detail(box_id:int,connection:Database,request:Request=None):
    row=connection.execute(f"""WITH allowed AS MATERIALIZED (
        SELECT id,space_site_access(id,'spaces.administer') AS admin,space_site_access(id,'aggregation.location.change') AS mover,
          publication='published' AND space_site_access(id,'spaces.view') AS viewer FROM space_sites WHERE id IN (
            SELECT b.site_id FROM physical_boxes b WHERE b.id=%(id)s
            UNION SELECT s.site_id FROM physical_boxes b JOIN spaces s ON s.id IN (b.current_space_id,b.assigned_space_id)
              WHERE b.id=%(id)s)
    ) SELECT b.*,{BOX_FULL} AS full,{BOX_LIMIT} AS box_limit,physical_box_reference_editable(b) AS can_edit_reference,
        (SELECT name FROM roles WHERE id=b.registering_role_id AND b.site_id IS NULL) AS registering_role_name,
        CASE WHEN reg.admin OR reg.viewer THEN space_full_address(b.site_id) END AS registration_address,
        physical_location_address(CASE WHEN EXISTS(SELECT FROM physical_move_holds h
            WHERE h.kind='box' AND h.item_id=b.id AND h.transit) THEN -4 ELSE b.current_space_id END) AS current_address,physical_location_address(b.assigned_space_id) AS assigned_address,
        (CASE WHEN b.site_id IS NULL THEN initial.mover ELSE rights.can_move END)
            AND b.replaced_by_id IS NULL AS can_move,
        ((b.site_id IS NULL AND initial.mover) OR b.current_space_id IS NOT NULL OR (reg.mover AND space_active_path(reg.id) AND EXISTS(
            SELECT FROM space_sites st WHERE st.id=reg.id AND st.publication='published' AND st.box_usage<>'not_used'))) AS can_pack_current,
        (CASE WHEN b.site_id IS NULL THEN initial.admin ELSE reg.admin END) AND b.replaced_by_id IS NULL AND b.current_space_id IS NULL AND b.assigned_space_id IS NULL
           AND NOT EXISTS(SELECT FROM physical_boxes old WHERE old.replaced_by_id=b.id)
           AND NOT EXISTS(SELECT FROM aggregations a WHERE a.current_box_id=b.id OR a.assigned_box_id=b.id) AS can_delete
    FROM physical_boxes b LEFT JOIN allowed reg ON reg.id=b.site_id
    CROSS JOIN LATERAL (SELECT physical_box_role_access(b.registering_role_id,'spaces.administer') AS admin,
        physical_box_role_access(b.registering_role_id,'aggregation.location.change') AS mover,
        physical_box_role_access(b.registering_role_id,'spaces.view') AS viewer) initial
    CROSS JOIN LATERAL (
        SELECT bool_and(a.admin OR a.viewer) AS readable,bool_and(a.mover) AS can_move FROM allowed a WHERE a.id IN (
            SELECT s.site_id FROM spaces s WHERE s.id IN (b.current_space_id,b.assigned_space_id)
            UNION SELECT b.site_id WHERE b.current_space_id IS NULL)
    ) rights WHERE b.id=%(id)s AND (rights.readable OR (b.site_id IS NULL AND (initial.admin OR initial.mover OR initial.viewer)))""",{"id":box_id}).fetchone()
    if not row:
        raise HTTPException(404,detail="Box not found")
    if row["registration_address"] is None:
        row["site_id"]=None
    if request is not None:
        language = preferred_language(connection,request)
        places = {"registration_name":row["site_id"],"current_name":row["current_space_id"],
                  "assigned_name":row["assigned_space_id"]}
        names = {s["id"]:localized_projection(s,language,"name")["name"] for s in connection.execute(
            "SELECT id,name,translations FROM spaces WHERE id=ANY(%s)",(list(places.values()),))}
        row.update({key:names.get(identity) for key,identity in places.items()})
    links=connection.execute("""WITH linked AS (
        SELECT b.id,b.code,b.site_id,b.registering_role_id,curr.site_id AS current_site,home.site_id AS home_site
        FROM physical_boxes b LEFT JOIN spaces curr ON curr.id=b.current_space_id
        LEFT JOIN spaces home ON home.id=b.assigned_space_id WHERE b.id=%s OR b.replaced_by_id=%s
    ), readable AS MATERIALIZED (
        SELECT cfg.id FROM space_sites cfg WHERE cfg.id IN (
            SELECT site_id FROM linked UNION SELECT current_site FROM linked UNION SELECT home_site FROM linked)
        AND (space_site_access(cfg.id,'spaces.administer') OR (cfg.publication='published' AND space_site_access(cfg.id,'spaces.view')))
    ) SELECT b.id,b.code,b.id=%s AS replacement FROM linked b
        WHERE (current_site IS NULL OR current_site IN (SELECT id FROM readable))
          AND (home_site IS NULL OR home_site IN (SELECT id FROM readable))
          AND (current_site IS NOT NULL OR home_site IS NOT NULL OR site_id IN (SELECT id FROM readable)
               OR (site_id IS NULL AND (physical_box_role_access(registering_role_id,'spaces.administer')
                    OR physical_box_role_access(registering_role_id,'aggregation.location.change')
                    OR physical_box_role_access(registering_role_id,'spaces.view'))))""",
        (row["replaced_by_id"],box_id,row["replaced_by_id"])).fetchall()
    row["replacement"]=next((link for link in links if link["replacement"]),None)
    row["previous_box"]=next((link for link in links if not link["replacement"]),None)
    row["replaced_by_id"]=row["replacement"]["id"] if row["replacement"] else None
    return row


@router.get("/boxes/{box_id}/members")
@operation_policy("relationship_scoped")
def box_contents(box_id:int,connection:Database,request:Request,offset:int=Query(0,ge=0),
                 limit:int=Query(50,ge=1,le=100), locations:bool=False,
                 first: Annotated[list[int] | None, Query(max_length=100)] = None):
    box_detail(box_id,connection)
    rows=connection.execute("""WITH RECURSIVE candidate_ids AS MATERIALIZED (
        SELECT id FROM aggregations WHERE current_box_id=%(box)s OR assigned_box_id=%(box)s), """+
        visibility_ctes(candidate_resource="aggregations",ordinary_access=True)+"""
        , page AS (
        SELECT a.id,a.aggregation_number AS code,a.title,a.current_box_id=%(box)s AS present,
            array_position(%(first)s::bigint[],a.id) AS batch_order,
            a.assigned_box_id=%(box)s AS home FROM authorized_aggregations v JOIN aggregations a USING(id)
        ORDER BY batch_order,a.aggregation_number,a.id LIMIT %(limit)s OFFSET %(offset)s)
        SELECT page.*,summary.* FROM (
            SELECT count(*) AS total,
                count(*) FILTER(WHERE m.current_box_id=%(box)s) AS packed_count,
                count(*) FILTER(WHERE m.current_box_id=%(box)s AND loc.assigned_id>0) AS reserved_count, EXISTS(
                SELECT id FROM candidate_ids EXCEPT SELECT id FROM authorized_aggregations
            ) AS restricted FROM authorized_aggregations v JOIN aggregations m ON m.id=v.id
            CROSS JOIN LATERAL physical_location_ids(m.id) loc
        ) summary LEFT JOIN page ON true ORDER BY page.batch_order,page.code,page.id""",
        {"box":box_id,"limit":limit,"offset":offset,"first":first}).fetchall()
    total, restricted = rows[0]["total"], rows[0]["restricted"]
    counts = {k:None if restricted else rows[0][k] for k in ("packed_count","reserved_count")}
    rows = [row for row in rows if row["id"] is not None]
    for row in rows:
        row.pop("batch_order")
        row.pop("total")
        row.pop("restricted")
        for key in counts:
            row.pop(key)
    if locations:
        from .physical_holdings import _locations
        for item in rows:
            item["kind"] = "aggregation"
        _locations(connection, rows, preferred_language(connection,request))
    return {"items":rows,**counts,"total":total,"restricted":restricted,"has_more":offset+limit<total}
