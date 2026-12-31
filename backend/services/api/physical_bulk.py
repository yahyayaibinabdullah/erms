"""Review and confirm a group of physical storage changes in one transaction."""
import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import Field, model_validator
from psycopg.types.json import Jsonb

from .continuity_lock import acquire_continuity_shared_lock
from .dashboard_visibility import visibility_ctes
from .operation_policy import operation_policy
from .physical_placement import (
    _LOCATION_CLAIMS, _MOVABLE_SITES, authorize_unit, box_review_token, box_scope, location_snapshot,
    prepare_unit, unit_change, unit_preview, write_box_locations,
)
from .physical_spaces import Database
from .physical_bulk_options import SelectorDatabase
from .physical_branches import allocate, branch_paths, matches, paths
from .resource_authorization import audit_resource_bypass
from .schemas import ApiModel, NonBlankString
from .space_commands import SpaceCommand

router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])
LIMIT = 100
SIDES = {"move": ("current",), "home": ("assigned",), "relocate": ("current", "assigned")}
Positive = Annotated[int, Field(gt=0)]
CommandKey = Annotated[UUID, Header(alias="Idempotency-Key")]


class Item(ApiModel):
    kind: Literal["box", "aggregation"]
    id: Positive


class Mapping(Item):
    destination_id: Positive
    box_id: Positive | None = None


class Branch(ApiModel):
    source_id: Positive
    destination_id: Positive


class Group(ApiModel):
    items: list[Item] = Field(default_factory=list, max_length=LIMIT)
    source_id: Positive | None = None
    subtree: bool = True
    match: Literal["current", "assigned", "both"] = "current"
    mode: Literal["move", "home", "relocate"]
    # Each entry groups a selected aggregation with an explicitly selected box.
    grouping: dict[Positive, Positive] = Field(default_factory=dict, max_length=LIMIT)

    @model_validator(mode="after")
    def selection(self):
        if not (self.items or self.source_id):
            raise ValueError("Select a source space or at least one item.")
        return self


class Placement(ApiModel):
    destination_id: Positive
    strategy: Literal["relative", "available"]


class Assignment(Group):
    placement: Placement | None = None
    mappings: list[Mapping] = Field(default_factory=list, max_length=LIMIT)
    branches: list[Branch] = Field(default_factory=list, max_length=LIMIT)
    recommendation_scope: Positive | None = None
    mapped_only: bool = Field(False, exclude_if=lambda value: not value)
    reason: NonBlankString | None = None
    physical_confirmed: bool = False
    review_token: str | None = None

    @model_validator(mode="after")
    def one_plan(self):
        if self.mapped_only and (not self.branches or self.recommendation_scope):
            raise ValueError("Select the mapped branches.")
        if self.placement:
            if self.mappings or self.branches or self.recommendation_scope:
                raise ValueError("Use one placement method.")
            if self.placement.strategy == "relative" and (not self.source_id or self.items):
                raise ValueError("Select one source for relative placement.")
        return self


class Replacement(ApiModel):
    replacement_id: Positive
    reason: NonBlankString
    review_token: str | None = None


CONFLICT_KEYS = {
 'An active move order protects this item or destination': 'mo_conflict',
 'The relative position is missing or ambiguous': 'bulk_position_conflict',
 'Select compatible source and destination areas': 'bulk_area_conflict',
 'Area placement took too long': 'bulk_plan_timeout',
 'No complete placement is available': 'bulk_no_plan',
 'A box cannot be packed in another box': 'invalid_mapping',
 'An item in custody can only have its home reassigned': 'loan_move',
 'Confirm the location of the missing item before moving it': 'missing_move',
 'Confirm the physical relocation': 'confirm_physical',
 'Map each selected item to one terminal space': 'terminal_mapping',
 'Review the group before confirmation': 'changed_review',
 'Review the selected items and their mappings': 'invalid_mapping',
 'Select a different box': 'choose_new_box',
 'Select a published terminal space': 'inactive_destination',
 'Select a terminal space within the destination branch': 'terminal_mapping',
 'Select an empty replacement box': 'choose_new_box',
 'Select an empty replacement box without a location': 'choose_new_box',
 'Select the aggregation and its box before grouping them': 'invalid_mapping',
 'Stored material exceeds the space security level': 'security_conflict',
 'The Site box setting prevents this placement': 'usage_conflict',
 'The aggregation and its selected box have different mappings': 'invalid_mapping',
 'The box has insufficient capacity': 'capacity_conflict',
 'The boxes or their contents have changed': 'changed_review',
 'The group has changed. Review it again.': 'changed_review',
 'The reviewed group or destination has changed. Review it again.': 'changed_review',
 'The selected run is no longer available. Request recommendations again.': 'run_changed',
 'The selection is empty': 'empty_selection',
 'The slot is occupied or reserved': 'capacity_conflict',
 'The space has insufficient capacity': 'capacity_conflict',
 'The terminal space is outside the mapped destination branch': 'invalid_mapping',
 'This space is deactivated': 'inactive_destination'}


def conflict(message):
    key = CONFLICT_KEYS.get(message)
    raise HTTPException(409, detail={"message":message,"message_key":"spaces.ui."+key} if key else message)


def bounded(count):
    if count > LIMIT:
        raise HTTPException(422,detail={"message_key":"spaces.ui.transaction_limit","limit":LIMIT})


def digest(value):
    return hashlib.sha256(json.dumps(value, default=str, sort_keys=True).encode()).hexdigest()


def scope(c, space):
    row = c.execute("""SELECT s.id,s.site_id,s.space_type,s.version,h.levels,space_full_address(s.id) AS address
        FROM spaces s JOIN space_hierarchies h ON h.id=s.hierarchy_id JOIN space_sites cfg ON cfg.id=s.site_id
        WHERE s.id=%s AND cfg.publication='published' AND space_site_access(s.site_id,'aggregation.location.change')""",
                    (space,)).fetchone()
    if not row:
        raise HTTPException(404, detail="Space not found")
    return row


def selection(c, group):
    keys = {(item.kind, item.id) for item in group.items}
    if group.source_id:
        source = scope(c, group.source_id)
        sides = {"current": "present", "assigned": "home", "both": "present AND home"}[group.match]
        rows = c.execute(f"""WITH RECURSIVE subtree(id,space_type) AS (
            SELECT %s::bigint,%s::text UNION ALL
            SELECT s.id,s.space_type FROM spaces s JOIN subtree t ON s.parent_id=t.id
            WHERE %s AND t.space_type<>%s AND s.id>0
        ), {_LOCATION_CLAIMS}, claims AS (SELECT x.aggregation_id AS id,bool_or(x.present) AS present,bool_or(x.home) AS home
            FROM by_space x GROUP BY x.aggregation_id),
        items AS (SELECT 'aggregation' AS kind,* FROM claims UNION ALL
            SELECT 'box',b.id,b.current_space_id IN (SELECT id FROM subtree),b.assigned_space_id IN (SELECT id FROM subtree)
            FROM physical_boxes b WHERE b.current_space_id IN (SELECT id FROM subtree)
               OR b.assigned_space_id IN (SELECT id FROM subtree))
            , selected AS MATERIALIZED (SELECT kind,id FROM items WHERE {sides}),
            candidate_ids AS MATERIALIZED (SELECT id FROM selected WHERE kind='aggregation'),
            allowed_sites AS MATERIALIZED ({_MOVABLE_SITES}), """+visibility_ctes(candidate_resource="aggregations",ordinary_access=True)+""",
            denied AS MATERIALIZED (
                SELECT id FROM candidate_ids EXCEPT SELECT id FROM authorized_aggregations
            ), protected AS MATERIALIZED (
                SELECT EXISTS(SELECT FROM denied) OR EXISTS(
                    SELECT FROM selected x JOIN physical_boxes b ON x.kind='box' AND b.id=x.id JOIN spaces s
                      ON s.id IN (b.current_space_id,b.assigned_space_id)
                    WHERE s.site_id NOT IN (SELECT id FROM allowed_sites)) AS restricted
            ) SELECT kind,id FROM selected WHERE NOT (SELECT restricted FROM protected)
              UNION ALL SELECT 'denied',NULL WHERE (SELECT restricted FROM protected)
              ORDER BY kind,id LIMIT %s""",
                         (group.source_id, source["space_type"], group.subtree, source["levels"][-1], LIMIT+1)).fetchall()
        if rows and rows[0]["kind"]=="denied":
            raise HTTPException(403,detail="The movement affects protected contents")
        keys.update((r["kind"], r["id"]) for r in rows)
    bounded(len(keys))
    if not keys:
        conflict("The selection is empty")
    return keys


def members(c, box):
    return c.execute("""SELECT id,version,current_box_id,assigned_box_id FROM aggregations
        WHERE current_box_id=%s OR assigned_box_id=%s ORDER BY id LIMIT %s""", (box,box,LIMIT+1)).fetchall()


def movement_inventory(c, ids, *, audit=False):
    """Load the selected movement fields. Resolve permissions for the full set."""
    access = visibility_ctes(
        candidate_resource="aggregations", ordinary_access=True, movement_items=True,
        restrict_grant_sources=True,
    )
    rows = c.execute(f"""WITH RECURSIVE candidate_ids AS MATERIALIZED (
            SELECT unnest(%s::bigint[]) AS id
        ), {access}
        SELECT a.id, a.aggregation_number, a.version, a.medium, a.security_level_id, a.type_id, v.can_move,
            EXISTS (SELECT FROM authority JOIN security_levels required
                ON required.level_number <= authority.governance_clearance
                WHERE required.id=a.security_level_id) AS governance,
            a.current_space_id, a.current_box_id, a.assigned_space_id, a.assigned_box_id,
            disposition_private.physical_item_remaining('aggregations',a.id) AS live,
            EXISTS (SELECT FROM physical_custody WHERE aggregation_id=a.id AND received_at IS NULL) AS custody,
            EXISTS (SELECT FROM aggregations WHERE parent_aggregation_id=a.id)
                OR EXISTS (SELECT FROM records WHERE aggregation_id=a.id) AS has_contents,
            md5('') AS empty_digest,
            to_jsonb(loc) || jsonb_build_object('pending_box',
                CASE WHEN loc.current_id IS NULL THEN source.current_box_id END) AS effective
        FROM authorized_aggregations v JOIN aggregations a ON a.id=v.id
        CROSS JOIN LATERAL physical_location_ids(a.id) loc
        LEFT JOIN aggregations source ON source.id=loc.current_source
        ORDER BY a.id""", (ids,)).fetchall()
    if len(rows) != len(ids):
        raise HTTPException(404, detail="aggregation not found")
    if not all(row["can_move"] for row in rows):
        raise HTTPException(403, detail={"code": "insufficient_resource_permission"})
    if any(row["medium"] == "digital" or not row["live"] for row in rows):
        conflict("An aggregation has no physical unit")
    if audit:
        # Preserve the individual governance events from authorize_unit.
        for row in rows:
            if row["governance"]:
                audit_resource_bypass(c, "aggregation", row, "aggregation.location.change", "aggregation.location.change")
    return {row["id"]: row for row in rows}


def check_sources(c, units, *, locked):
    """Check each distinct source space and each box that awaits placement."""
    spaces = set()
    pending = set()
    for unit in units.values():
        old = unit["effective"]
        spaces.update(n for n in (old["current_id"], old["assigned_id"]) if n and n > 0)
        if old["pending_box"]:
            pending.add(old["pending_box"])
    if spaces:
        allowed = c.execute(f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES})
            SELECT count(*) AS n FROM spaces WHERE id=ANY(%s) AND site_id IN (SELECT id FROM allowed)""",
            (sorted(spaces),)).fetchone()
        if allowed["n"] != len(spaces):
            raise HTTPException(404, detail="Space not found")
    if pending:
        rows = c.execute(f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES}),
            box_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id)
            SELECT site_id FROM physical_boxes WHERE id=ANY(%s)
            AND (site_id IN (SELECT id FROM allowed) OR (site_id IS NULL
                 AND registering_role_id IN (SELECT id FROM box_roles)))""",
            (sorted(pending),)).fetchall()
        if len(rows) != len(pending):
            raise HTTPException(404, detail="Box unavailable for this location")
        if locked:
            c.execute("SELECT check_placement_sites(%s)", ([r["site_id"] for r in rows],))


def inventory(c, group):
    keys = selection(c, group)
    carriers=sorted(k for kind,k in keys if kind=="box")
    boxes={r["id"]:r for r in c.execute(f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES}),
        box_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id)
        SELECT b.* FROM physical_boxes b LEFT JOIN spaces cur ON cur.id=b.current_space_id
            LEFT JOIN spaces home ON home.id=b.assigned_space_id
        WHERE b.id=ANY(%s) AND b.replaced_by_id IS NULL
            AND (b.site_id IS NOT NULL OR b.registering_role_id IN (SELECT id FROM box_roles))
            AND (cur.site_id IN (SELECT id FROM allowed) OR (cur.id IS NULL AND
                 (b.site_id IS NULL OR b.site_id IN (SELECT id FROM allowed))))
            AND (home.id IS NULL OR home.site_id IN (SELECT id FROM allowed)) ORDER BY b.id""",(carriers,)).fetchall()} if carriers else {}
    if len(boxes)!=len(carriers):
        raise HTTPException(404,detail="Box not found")
    ids={k for kind,k in keys if kind=="aggregation"}
    if carriers:
        ids.update(row["id"] for row in c.execute("""SELECT id FROM aggregations
            WHERE current_box_id=ANY(%s) OR assigned_box_id=ANY(%s) ORDER BY id LIMIT %s""",
            (carriers,carriers,LIMIT+1)).fetchall())
    bounded(len(boxes)+len(ids))
    units=movement_inventory(c,sorted(ids)) if ids else {}
    check_sources(c,units,locked=False)
    check_grouping(group, keys, boxes)
    return keys,boxes,units


def check_grouping(group, keys, boxes):
    for unit,box in group.grouping.items():
        if ("aggregation",unit) not in keys or box not in boxes:
            conflict("Select the aggregation and its box before grouping them")


def owners(group, keys, boxes, units):
    """Return the selected carrier for each side of each aggregation."""
    result = {}
    for k,a in units.items():
        membership = any(a[s+"_box_id"] in boxes for s in ("current","assigned"))
        for side in SIDES[group.mode]:
            container = a[side+"_box_id"]
            if k in group.grouping:
                result[k,side] = ("box",group.grouping[k])
            elif group.mode=="relocate" and a["current_box_id"] in boxes:
                # The packed box sets both locations, even if another box held the reservation.
                result[k,side] = ("box",a["current_box_id"])
            elif container in boxes:
                result[k,side] = ("box",container)
            elif ("aggregation",k) in keys and not membership:
                result[k,side] = ("aggregation",k)
    return result


def origins(key, boxes, units, group):
    kind,k = key
    sides = ("current","assigned") if group.match=="both" else (group.match,)
    if kind=="box":
        return [boxes[k][s+"_space_id"] for s in sides]
    return [units[k]["effective"][s+"_id"] for s in sides]


def target_map(c, group, keys, boxes, units, carriers):
    direct = {(m.kind,m.id):m for m in group.mappings}
    if len(direct)!=len(group.mappings) or direct.keys()-keys:
        conflict("Review the selected items and their mappings")
    sources = {k: origins(k, boxes, units, group) for k in carriers} if group.branches else {}
    tree = branch_paths(c, group, sources)
    targets = {}
    for key in sorted(carriers):
        rules = matches(sources[key], group.branches, tree) if group.branches else []
        if group.mapped_only and (len(rules) != 1 or key not in direct):
            conflict("Map each selected item to one terminal space")
        mapping = direct.get(key)
        if mapping:
            if set(rules) - {node["id"] for node in tree[mapping.destination_id]}:
                conflict("The terminal space is outside the mapped destination branch")
            target = mapping.destination_id
        elif len(set(rules))==1:
            target = rules[0]
        else:
            conflict("Map each selected item to one terminal space")
        if not tree[target][-1]["is_terminal"]:
            conflict("Select a terminal space within the destination branch")
        targets[key] = target
    return targets


def lock_group(c, locations, boxes, units):
    acquire_continuity_shared_lock(c)
    c.execute("SELECT check_placement_sites(%s::bigint[])", (sorted({n for n in locations if n and n>0}),))
    c.execute("""SELECT pg_advisory_xact_lock(hashtextextended('physical-storage-root/'||root::text,0))
        FROM (SELECT DISTINCT disposition_private.root_id(id) AS root FROM aggregations WHERE id=ANY(%s)
            ORDER BY root) roots""",(sorted(units),))
    c.execute("SELECT id FROM physical_boxes WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(sorted(boxes),)).fetchall()
    c.execute("SELECT id FROM aggregations WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(sorted(units),)).fetchall()


def set_reason(c,reason):
    c.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason',%s,true)",(reason or "",))


def protected_custody(c,k):
    return c.execute("SELECT id,custodian_id FROM physical_custody WHERE aggregation_id=%s AND received_at IS NULL",(k,)).fetchone()


def movement_order(c, changes):
    # Update explicit children first so a parent cannot record a temporary inherited move for them.
    return c.execute("""WITH RECURSIVE path(id,parent,depth) AS (
        SELECT id,parent_aggregation_id,0 FROM aggregations WHERE id=ANY(%s) UNION ALL
        SELECT p.id,a.parent_aggregation_id,p.depth+1 FROM path p JOIN aggregations a ON a.id=p.parent)
        SELECT id FROM path GROUP BY id ORDER BY max(depth) DESC,id""",(list(changes),)).fetchall()


def change_units(c, units, changes, reason, evidence):
    rows = []
    order = movement_order(c, changes)
    for item in order:
        k = item["id"]
        old = units[k]
        proposed = changes[k]
        before = location_snapshot(c,old,{s:old["effective"][s+"_id"] for s in ("current","assigned")})
        impact = unit_preview(c,k,proposed)
        evidence.append([k,old["version"],impact["review_token"]])
        after = dict(old)
        if any(old[f]!=v for f,v in proposed.items()):
            after = unit_change(c,k,proposed,old["version"],reason)
        effective = c.execute("SELECT * FROM physical_location_ids(%s)",(k,)).fetchone()
        rows.append(dict(kind="aggregation",id=k,code=old["aggregation_number"],before=before,
                         after=location_snapshot(c,after,{s:effective[s+"_id"] for s in ("current","assigned")}),
                         inherited_count=impact["affected_descendant_count"],inherited=impact["affected_descendants"]))
    return rows


def claim_summary(c,space_ids):
    rows=c.execute("""WITH RECURSIVE terminals AS (
        SELECT s.id FROM spaces s JOIN space_hierarchies h ON h.id=s.hierarchy_id
        WHERE s.id=ANY(%s) AND s.space_type=h.levels[cardinality(h.levels)]
    ), claims AS MATERIALIZED (
        SELECT t.id AS space_id,a.aggregation_id AS id FROM terminals t CROSS JOIN LATERAL physical_space_claims(t.id) a
        UNION ALL SELECT t.id,h.item_id FROM terminals t JOIN physical_move_holds h ON h.destination=t.id
        WHERE h.kind='aggregation'
    ), candidate_ids AS MATERIALIZED (SELECT DISTINCT id FROM claims), """+visibility_ctes(
        candidate_resource="aggregations",ordinary_access=True)+"""
        SELECT t.id,space_full_address(t.id) AS address,m.occupied,m.reserved,m.available
        FROM terminals t LEFT JOIN LATERAL (
            SELECT * FROM physical_space_measures(t.id) WHERE NOT EXISTS (
                SELECT a.id FROM claims a WHERE a.space_id=t.id EXCEPT SELECT id FROM authorized_aggregations)
        ) m ON true ORDER BY t.id""",(sorted(space_ids),)).fetchall()
    return {row["id"]:row for row in rows}


def check_affected_limit(c,boxes,units,changes):
    seeds = [{"id":k,"side":side} for (k,side),dest in changes.items() if units[k]["effective"][side+"_id"]!=dest]
    if not seeds:
        return []
    # Track an inherited place on the carrier. Do not create a second pickup.
    extra = c.execute("""WITH RECURSIVE seeds AS MATERIALIZED (
            SELECT id,side FROM jsonb_to_recordset(%s) AS data(id bigint,side text)
        ), moving(id,side,root) AS (
            SELECT id,side,id FROM seeds
            UNION ALL SELECT a.id,p.side,p.root FROM moving p
            CROSS JOIN LATERAL (
                SELECT id,current_space_id,current_box_id,assigned_space_id
                FROM aggregations WHERE parent_aggregation_id=p.id OFFSET 0
            ) a
            WHERE CASE p.side WHEN 'current' THEN a.current_space_id IS NULL AND a.current_box_id IS NULL
                    ELSE a.assigned_space_id IS NULL END
              AND NOT EXISTS (SELECT FROM seeds s WHERE s.id=a.id AND s.side=p.side)
        )
        SELECT DISTINCT ON (m.id) m.id,m.root,m.side,
            (a.current_space_id IS NOT NULL OR a.assigned_space_id IS NOT NULL OR a.current_box_id IS NOT NULL) AS tracked
        FROM moving m JOIN aggregations a ON a.id=m.id
        WHERE NOT (m.id=ANY(%s)) AND a.medium IN ('physical','mixed') AND a.disposition_status<>10
            AND disposition_private.physical_item_remaining('aggregations',m.id)
        ORDER BY m.id,m.side DESC,m.root LIMIT %s""",
        (Jsonb(seeds),list(units),LIMIT+1)).fetchall()
    bounded(len(boxes)+len(units)+len(extra))
    return extra


def run_assignment(c,p,*,order=False):
    keys,boxes,units = inventory(c,p)
    owner = owners(p,keys,boxes,units)
    carriers = set(owner.values()) | {("box",k) for k in boxes}
    area = p.placement and scope(c, p.placement.destination_id)
    targets = {} if area else target_map(c,p,keys,boxes,units,carriers)
    for m in p.mappings:
        key=(m.kind,m.id)
        if key not in carriers:
            selected_targets={targets[v] for (unit,side),v in owner.items() if unit==m.id}
            if selected_targets!={m.destination_id} or m.box_id:
                conflict("The aggregation and its selected box have different mappings")
        if m.kind=="box" and m.box_id is not None:
            conflict("A box cannot be packed in another box")
    locations = [p.source_id,p.recommendation_scope,*targets.values(),*(v for r in p.branches for v in (r.source_id,r.destination_id))]
    if area:
        locations.append(area["id"])
    for b in boxes.values():
        locations.extend((b["site_id"] if not (b["current_space_id"] or b["assigned_space_id"]) else None,b["current_space_id"],b["assigned_space_id"]))
    for a in units.values():
        locations.extend((a["effective"]["current_id"],a["effective"]["assigned_id"]))
    lock_group(c,locations,boxes,units)
    # Read the source again after the Site and contents locks are held.
    locked = inventory(c,p)
    if locked!=(keys,boxes,units) or (not area and target_map(c,p,keys,boxes,units,carriers)!=targets):
        conflict("The group has changed. Review it again.")
    payload = p.model_dump(exclude={"review_token", "physical_confirmed"})
    if not area:
        payload.pop("placement")
    evidence = [payload, sorted(keys)]
    if area:
        from .physical_area import plan_area
        if area != scope(c, area["id"]):
            conflict("The group has changed. Review it again.")
        targets, positions = plan_area(c, p, area, boxes, units, owner)
        locations.extend(targets.values())
        evidence.extend([area, positions, sorted(targets.items())])
    if p.recommendation_scope:
        from .physical_runs import check_run
        evidence.append(check_run(c,p,boxes,units,owner,targets))
    if order:
        evidence.append(c.execute("""SELECT s.id,
            ARRAY(SELECT x.aggregation_id FROM physical_space_claims(s.id) x ORDER BY 1) AS claims,
            ARRAY(SELECT b.id FROM physical_boxes b WHERE b.current_space_id=s.id OR b.assigned_space_id=s.id ORDER BY 1) AS boxes
            FROM spaces s JOIN space_sites cfg ON cfg.id=s.site_id
            WHERE s.id=ANY(%s) AND s.space_type<>'slot' AND cfg.terminal_limit IS NULL ORDER BY s.id""",
            (sorted(set(targets.values())),)).fetchall())
    target_checks = c.execute("""WITH RECURSIVE paths AS (
        SELECT id,parent_id,id AS leaf FROM spaces WHERE id=ANY(%s)
        UNION ALL SELECT s.id,s.parent_id,p.leaf FROM spaces s JOIN paths p ON s.id=p.parent_id
    ), measures AS MATERIALIZED (
        SELECT t.id,m.occupied,m.reserved,m.available FROM (SELECT DISTINCT leaf AS id FROM paths) t
        CROSS JOIN LATERAL physical_space_measures(t.id) m
    ) SELECT a.leaf,p.id,p.version,h.version AS template_version,c.box_limit,c.terminal_limit,c.box_usage,
        m.occupied,m.reserved,m.available FROM paths a JOIN spaces p USING(id)
        JOIN space_sites c ON c.id=p.site_id JOIN space_hierarchies h ON h.id=p.hierarchy_id
        JOIN measures m ON m.id=a.leaf ORDER BY a.leaf,p.id""",(sorted(set(targets.values())),)).fetchall()
    inherited=check_affected_limit(c,boxes,units,{k:targets[carrier] for k,carrier in owner.items()})
    places=set(targets.values())
    for b in boxes.values():
        places.update(b[s+"_space_id"] for s in SIDES[p.mode] if b[s+"_space_id"])
    for (k,side) in owner:
        old=units[k]["effective"][side+"_id"]
        if old and old>0:
            places.add(old)
    initial_claims=claim_summary(c,places)
    manifest = {}
    if order:
        from .physical_moves import movement_lines
        if any(m.box_id for m in p.mappings):
            conflict("Select the aggregation and its box before grouping them")
        manifest = movement_lines(c,p,boxes,units,targets,owner,inherited)
        # Other orders can share a shelf with a limit. Keep the exact
        # mapping and physical counts. Check remaining capacity under lock.
        shared = {line["destination"] for line in manifest["lines"]
                  if line["level"] != "slot" and line["limit"] is not None}
        for check in target_checks:
            if check["leaf"] in shared:
                check.pop("available")
    evidence.append(target_checks)
    if order:
        evidence.extend((manifest,inherited))
    set_reason(c,p.reason)
    c.execute("SELECT set_config('app.bulk_storage','authorized',true)")
    rows = []
    for k,b in boxes.items():
        new = {s+"_space_id":(targets["box",k] if s in SIDES[p.mode] else b[s+"_space_id"]) for s in ("current","assigned")}
        box_scope(c,k,new,lock=True)
        evidence.append(box_review_token(c,b,new,members(c,k)))
        rows.append(dict(kind="box",id=k,code=b["code"],before=location_snapshot(c,b),after=location_snapshot(c,new)))
        write_box_locations(c,b,new)
    changes = {}
    assigned_boxes = {(m.kind,m.id):m.box_id for m in p.mappings if m.box_id}
    for (k,side),key in owner.items():
        dest = targets[key]
        a = units[k]
        if side=="current" and (a["effective"]["current_id"]==-3 or a["custody"]):
            conflict("An item in custody can only have its home reassigned")
        if side=="current" and a["effective"]["current_id"]==-2:
            conflict("Confirm the location of the missing item before moving it")
        box_id = key[1] if key[0]=="box" else assigned_boxes.get(key)
        changes.setdefault(k,{}).update({side+"_space_id":dest,side+"_box_id":box_id})
    rows.extend(change_units(c,units,changes,p.reason,evidence))
    c.execute("SET CONSTRAINTS ALL IMMEDIATE")
    final_claims=claim_summary(c,places)
    reservations=[dict(address=before["address"],before=before,after=final_claims[k]) for k,before in initial_claims.items()]
    return dict(**manifest,items=rows,spaces=reservations,review_token=digest(evidence),count=len(rows),mode=p.mode,
                access={"spaces":sorted({v for v in locations if v and v>0}),"units":sorted(set(units).union(r["id"] for r in inherited))})


def replace(c,old_id,p):
    if old_id==p.replacement_id:
        conflict("Select a different box")
    old,_ = box_scope(c,old_id,{},lock=False)
    new,_ = box_scope(c,p.replacement_id,{},lock=False)
    group = Group(items=[Item(kind="box",id=old_id),Item(kind="box",id=new["id"])],mode="relocate")
    keys,boxes,units = inventory(c,group)
    locations = {k:old[k] for k in ("current_space_id","assigned_space_id")}
    lock_group(c,[*locations.values(),new["site_id"],old["site_id"] if not any(locations.values()) else None],boxes,units)
    if inventory(c,group)!=(keys,boxes,units):
        conflict("The boxes or their contents have changed")
    if (new["current_space_id"] or new["assigned_space_id"] or members(c,new["id"])
            or c.execute("SELECT id FROM physical_boxes WHERE replaced_by_id=%s",(new["id"],)).fetchone()):
        conflict("Select an empty replacement box without a location")
    evidence = [box_review_token(c,b,locations,members(c,b["id"])) for b in (old,new)]
    set_reason(c,p.reason)
    c.execute("SELECT set_config('app.replacement_box',%s,true)",(str(new["id"]),))
    c.execute("UPDATE physical_boxes SET current_space_id=NULL,assigned_space_id=NULL,replaced_by_id=%s WHERE id=%s",(new["id"],old_id))
    write_box_locations(c,new,locations,replacement=True)
    changes = {k:{s+"_box_id":new["id"] for s in ("current","assigned") if a[s+"_box_id"]==old_id} for k,a in units.items()}
    rows = change_units(c,units,changes,p.reason,evidence)
    c.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return dict(old_code=old["code"],replacement_code=new["code"],items=rows,count=len(rows),review_token=digest(evidence),
                access={"spaces":sorted({v for v in [*locations.values(),new["site_id"],old["site_id"] if not any(locations.values()) else None] if v}),
                        "units":sorted(units)})


def review(c,operation,*args):
    # Use the same constraints and movement code as confirmation. Release every preview lock on exit.
    try:
        with c.transaction(force_rollback=True):
            result = operation(c,*args)
            result.pop("access")
    except psycopg.errors.CheckViolation as exc:
        conflict(exc.diag.message_primary)
    return result


def confirm(c,p,command_id,name,operation,*args):
    if not p.review_token:
        conflict("Review the group before confirmation")
    request = p.model_dump(mode="json")
    if request.get("placement") is None:
        request.pop("placement", None)
    command = SpaceCommand(c,command_id,name,{"request":request,"identity":list(args[:-1])})
    if command.previous is not None:
        spaces=command.previous["access"]["spaces"]
        visible=c.execute("""SELECT count(*) AS n FROM spaces WHERE id=ANY(%s)
            AND space_site_access(site_id,'aggregation.location.change')""",(spaces,)).fetchone()
        if visible["n"]!=len(spaces):
            raise HTTPException(404,detail="Space not found")
        for unit in command.previous["access"]["units"]:
            authorize_unit(c,unit,lock=False)
        return command.previous["receipt"]
    try:
        result = operation(c,*args)
    except psycopg.errors.CheckViolation as exc:
        conflict(exc.diag.message_primary)
    except (psycopg.errors.SerializationFailure,psycopg.errors.DeadlockDetected):
        conflict("The group has changed. Review it again.")
    if result["review_token"]!=p.review_token:
        conflict("The reviewed group or destination has changed. Review it again.")
    receipt = {"count":result["count"],"command_id":str(command_id)}
    command.finish({"receipt":receipt,"access":result["access"]})
    return receipt


@router.post("/bulk/preview")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def preview(p:Assignment,connection:Database):
    return review(connection,lambda c,p: run_assignment(c,p,order=p.mode!="home"),p)


@router.post("/bulk/confirm")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def commit_group(p:Assignment,connection:Database,command_id:CommandKey):
    if p.mode!="home":
        raise HTTPException(409,detail={"message_key":"spaces.ui.mo_required"})
    return confirm(connection,p,command_id,"bulk_assignment",run_assignment,p)


@router.post("/boxes/{box_id}/replacement-preview")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def preview_replacement(box_id:int,p:Replacement,connection:Database):
    return review(connection,replace,box_id,p)


@router.post("/boxes/{box_id}/replace")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def confirm_replacement(box_id:int,p:Replacement,connection:Database,command_id:CommandKey):
    return confirm(connection,p,command_id,"replace_box",replace,box_id,p)


@router.post("/bulk/selection")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def describe_selection(p:Group,connection:Database):
    keys,boxes,units = inventory(connection,p)
    owner = owners(p,keys,boxes,units)
    carriers = set(owner.values()) | {("box",k) for k in boxes}
    items = []
    positions = {k: origins(k, boxes, units, p) for k in carriers}
    tree = paths(connection, {v for places in positions.values() for v in places})
    for kind,k in sorted(carriers):
        data = boxes[k] if kind=="box" else units[k]
        effective = None if kind=="box" else {s:data["effective"][s+"_id"] for s in ("current","assigned")}
        places = positions[kind, k]
        common = set.intersection(*({r["id"] for r in tree.get(v, [])} for v in places))
        branch = [r for r in tree.get(places[0], []) if r["id"] in common]
        items.append(dict(kind=kind,id=k,branch=branch,code=data["code"] if kind=="box" else data["aggregation_number"],
                          **location_snapshot(connection,data,effective)))
    return {"items":items,"count":len(keys)}


class BranchRequest(Group):
    branches: list[Branch] = Field(min_length=1, max_length=LIMIT)
    mappings: list[Mapping] = Field(default_factory=list, max_length=LIMIT)


@router.post("/bulk/branch-allocations")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def branch_allocations(p: BranchRequest, connection: SelectorDatabase):
    return allocate(connection, p)


@router.get("/bulk/box-options")
@operation_policy("relationship_scoped")
def box_choices(connection:Database,q:str=Query("",max_length=100),unplaced:bool=False,
                offset:int=Query(0,ge=0),limit:int=Query(25,ge=1,le=100)):
    from .physical_placement import _MOVABLE_SITES, _escape_like
    rows = connection.execute(f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES})
        SELECT b.id,b.code FROM physical_boxes b
        LEFT JOIN spaces curr ON curr.id=b.current_space_id LEFT JOIN spaces home ON home.id=b.assigned_space_id
        WHERE b.replaced_by_id IS NULL AND b.code ILIKE %s
          AND (NOT %s OR (curr.id IS NULL AND home.id IS NULL AND NOT EXISTS (SELECT FROM aggregations a WHERE a.current_box_id=b.id OR a.assigned_box_id=b.id) AND NOT EXISTS (SELECT FROM physical_boxes old WHERE old.replaced_by_id=b.id)))
          AND (curr.id IS NULL OR curr.site_id IN (SELECT id FROM allowed))
          AND (home.id IS NULL OR home.site_id IN (SELECT id FROM allowed))
          AND (curr.id IS NOT NULL OR home.id IS NOT NULL OR b.site_id IN (SELECT id FROM allowed)
               OR (b.site_id IS NULL AND b.registering_role_id IN (SELECT physical_box_roles('aggregation.location.change'))))
        ORDER BY b.code,b.id LIMIT %s OFFSET %s""",(_escape_like(q.strip()),unplaced,limit+1,offset)).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}
