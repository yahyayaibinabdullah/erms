"""Select physical aggregations and pack a reviewed list into one box."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, model_validator

from .dashboard_visibility import visibility_ctes
from .operation_policy import operation_policy
from .physical_bulk import (
    LIMIT,
    SIDES,
    CommandKey,
    Positive,
    confirm,
    conflict,
    digest,
    lock_group,
    movement_order,
    set_reason,
    review,
)
from .physical_placement import (
    FIELDS,
    LOCATION,
    _MOVABLE_SITES,
    _escape_like,
    box_contents,
    box_destination,
    box_review_token,
    box_scope,
    location_snapshot,
    movement_reason_policy,
    movement_token,
    packed_impact,
    store_movement,
)
from .physical_scan_labels import resolve, unavailable
from .physical_spaces import BOX_LIMIT, Database
from .resource_authorization import audit_resource_bypass
from .schemas import ApiModel, NonBlankString

router = APIRouter(prefix="/api/v1/physical-spaces/boxes", tags=["physical spaces"])
Mode = Literal["move", "home", "relocate"]


class Member(ApiModel):
    id: Positive
    version: Positive


class Packing(ApiModel):
    box_version: Positive
    mode: Mode = "move"
    items: list[Member] = Field(min_length=1, max_length=LIMIT)

    @model_validator(mode="after")
    def distinct_items(self):
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Select each aggregation once.")
        return self


class SavePacking(Packing):
    review_token: NonBlankString
    reason: NonBlankString | None = None


def destination(c, box_id, mode):
    box, _ = box_scope(c, box_id, {}, lock=False)
    for side in SIDES[mode]:
        if side == "assigned" and not box["assigned_space_id"]:
            raise HTTPException(422, detail="The box has no assigned home")
        box_destination(c, box_id, side)
    return box


def options(c, box_id, *, q="", classification=None, parent=None, label=None, offset=0, limit=4):
    """Check access before paging. Resolve source box codes only for the page."""
    filters = [
        "a.medium IN ('physical','mixed')",
        "a.disposition_status<>10",
        "disposition_private.physical_item_remaining('aggregations',a.id)",
    ]
    params = dict(box=box_id, offset=offset, limit=limit)
    if label is not None:
        if label.startswith("W1-"):
            entry = resolve(c, label)
            if entry["kind"] != "aggregation":
                unavailable()
            filters.append("a.id=%(id)s")
            params["id"] = entry["id"]
        else:
            filters.append("a.aggregation_number=%(number)s")
            params["number"] = label
    if q:
        filters.append("(a.aggregation_number ILIKE %(term)s OR a.title ILIKE %(term)s)")
        params["term"] = _escape_like(q)
    if parent is not None:
        if not c.execute("SELECT current_user_can_view_aggregation(%s) AS ok", (parent,)).fetchone()["ok"]:
            unavailable()
        filters.append("a.parent_aggregation_id=%(parent)s")
        params["parent"] = parent
    elif classification is not None:
        filters.append("""a.parent_aggregation_id IS NULL AND a.classification_id=%(branch)s AND EXISTS (
            SELECT FROM classifications cl JOIN classification_schemes cs ON cs.id=cl.classification_scheme_id
            WHERE cl.id=a.classification_id AND cl.is_terminal AND cs.date_published<=now())""")
        params["branch"] = classification
    access = visibility_ctes(candidate_resource="aggregations", ordinary_access=True, movement_items=True)
    row = c.execute(
        f"""WITH RECURSIVE candidate_ids AS (
            SELECT a.id FROM aggregations a WHERE {' AND '.join(filters)}
        ), {access},
        eligible AS MATERIALIZED (SELECT id FROM authorized_aggregations WHERE can_move),
        page AS MATERIALIZED (
            SELECT a.id,a.version,a.aggregation_number AS code,a.title,a.current_box_id,a.assigned_box_id
            FROM eligible JOIN aggregations a USING(id)
            ORDER BY a.aggregation_number,a.id LIMIT %(limit)s OFFSET %(offset)s
        ), allowed AS MATERIALIZED ({_MOVABLE_SITES}),
        packing_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id),
        items AS (
            SELECT p.id,p.version,p.code,p.title,p.current_box_id IS NOT NULL AS boxed,
                coalesce(p.current_box_id=%(box)s,false) AS present,
                coalesce(p.assigned_box_id=%(box)s,false) AS home,
                CASE WHEN coalesce(s.site_id,b.site_id) IN (SELECT id FROM allowed) OR
                    (b.site_id IS NULL AND b.registering_role_id IN (SELECT id FROM packing_roles))
                    THEN b.code END AS current_box_code
            FROM page p LEFT JOIN physical_boxes b ON b.id=p.current_box_id
            LEFT JOIN spaces s ON s.id=b.current_space_id
        ) SELECT (SELECT count(*) FROM eligible) AS total,
                 (SELECT jsonb_agg(items ORDER BY code,id) FROM items) AS items""",
        params,
    ).fetchone()
    return dict(items=row["items"] or [], total=row["total"], has_more=row["total"] > offset + limit)


@router.get("/{box_id}/packing-options")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def packing_options(
    box_id: int,
    connection: Database,
    mode: Mode = "move",
    q: str = Query("", max_length=200),
    classification_id: Positive | None = None,
    parent_id: Positive | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(4, ge=1, le=50),
):
    destination(connection, box_id, mode)
    return options(
        connection,
        box_id,
        q=q.strip(),
        classification=classification_id,
        parent=parent_id,
        offset=offset,
        limit=limit,
    )


@router.get("/{box_id}/packing-item")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def packing_item(
    box_id: int, connection: Database, label: str = Query(min_length=1, max_length=200), mode: Mode = "move"
):
    destination(connection, box_id, mode)
    result = options(connection, box_id, label=label.strip(), limit=2)
    if result["total"] != 1:
        unavailable()
    return result["items"][0]


def packing_inventory(c, items):
    """Load the selected movement fields. Resolve permissions for the full set."""
    ids = sorted(item.id for item in items)
    access = visibility_ctes(
        candidate_resource="aggregations", ordinary_access=True, movement_items=True,
        restrict_grant_sources=True,
    )
    rows = c.execute(f"""WITH RECURSIVE candidate_ids AS MATERIALIZED (
            SELECT unnest(%s::bigint[]) AS id
        ), {access}
        SELECT a.id, a.version, a.medium, a.security_level_id, a.type_id, v.can_move,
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
        allowed = c.execute("""SELECT count(*) AS n FROM spaces
            WHERE id=ANY(%s) AND space_site_access(site_id,'aggregation.location.change')""",
            (sorted(spaces),)).fetchone()
        if allowed["n"] != len(spaces):
            raise HTTPException(404, detail="Space not found")
    if pending:
        rows = c.execute("""SELECT site_id FROM physical_boxes WHERE id=ANY(%s)
            AND (space_site_access(site_id,'aggregation.location.change') OR (site_id IS NULL
                 AND physical_box_role_access(registering_role_id,'aggregation.location.change')))""",
            (sorted(pending),)).fetchall()
        if len(rows) != len(pending):
            raise HTTPException(404, detail="Box unavailable for this location")
        if locked:
            c.execute("SELECT check_placement_sites(%s)", ([r["site_id"] for r in rows],))


def move_packed_units(c, units, box, fields, reason, evidence):
    """Use only the locked snapshot. A selected parent must move after its children."""
    rows = []
    set_reason(c, reason)
    for item in movement_order(c, units):
        key = item["id"]
        unit = units[key]
        audit_resource_bypass(c, "aggregation", unit, LOCATION, LOCATION)
        old = unit["effective"]
        previous = dict(current=old["current_id"], assigned=old["assigned_id"], pending_box=old["pending_box"])
        values = {name: unit[name] for name in FIELDS}
        effective = dict(previous)
        for side in ("current", "assigned"):
            if side + "_box_id" in fields:
                values[side + "_box_id"] = box["id"]
                values[side + "_space_id"] = effective[side] = box[side + "_space_id"]
        if "current_box_id" in fields:
            effective["pending_box"] = box["id"] if effective["current"] is None else None
        if not reason and movement_reason_policy(unit, values, old, effective) == "required":
            raise HTTPException(422, detail="Give a reason for this location change")
        before = location_snapshot(c, unit, previous)
        # The locked inventory proves when there is no child or record to inspect.
        impact = (packed_impact(c, key, old, effective, reason) if unit["has_contents"]
                  else dict(total=0, items=[], digest=unit["empty_digest"]))
        token = movement_token([unit["version"], values, old, effective, impact["digest"]])
        evidence.append([key, unit["version"], token])
        store_movement(c, key, values, unit["version"], before, effective, reason, packing=True)
        rows.append(dict(inherited_count=impact["total"], inherited=impact["items"]))
    return rows


def pack(c, box_id, p):
    box = destination(c, box_id, p.mode)
    units = packing_inventory(c, p.items)
    check_sources(c, units, locked=False)
    locations = [box["current_space_id"] or box["site_id"], box["assigned_space_id"]]
    boxes = {box_id}
    for unit in units.values():
        for side in ("current", "assigned"):
            locations.append(unit["effective"][side + "_id"])
            if unit[side + "_box_id"]:
                boxes.add(unit[side + "_box_id"])
    lock_group(c, locations, boxes, units)
    locked = packing_inventory(c, p.items)
    if locked != units:
        conflict("The group has changed. Review it again.")
    check_sources(c, locked, locked=True)
    if destination(c, box_id, p.mode)["version"] != p.box_version or box["version"] != p.box_version:
        conflict("The boxes or their contents have changed")
    fields = {side + "_box_id": box_id for side in SIDES[p.mode]}
    for item in p.items:
        unit = units[item.id]
        if item.version != unit["version"] or all(unit[k] == v for k, v in fields.items()):
            conflict("The group has changed. Review it again.")
        if "current_box_id" in fields and (
            unit["effective"]["current_id"] == -3 or unit["custody"]
        ):
            conflict("An item in custody can only have its home reassigned")

    # Bind the review to all claims, including reservations and restricted members.
    state = c.execute(
        f"""SELECT {BOX_LIMIT} AS box_limit,
            (SELECT md5(string_agg(concat_ws('/',id,version,current_box_id,assigned_box_id),',' ORDER BY id))
             FROM aggregations WHERE current_box_id=b.id OR assigned_box_id=b.id) AS claims
            FROM physical_boxes b WHERE b.id=%s""",
        (box_id,),
    ).fetchone()
    evidence = [box_review_token(c, box, {"registration": box["site_id"]}, state, p.mode)]
    used = None
    if not isinstance(p, SavePacking):
        members = box_contents(box_id, c, None, offset=0, limit=1)
        used = None if members["restricted"] else members["total"]
    # The review runs inside a savepoint that always rolls back.
    reason = p.reason if isinstance(p, SavePacking) else None
    rows = move_packed_units(c, locked, box, fields, reason, evidence)
    c.execute("SET CONSTRAINTS ALL IMMEDIATE")
    affected = [entry for row in rows for entry in row["inherited"]]
    return dict(
        count=len(rows),
        offer_reason="assigned_box_id" in fields and any(
            (u["effective"]["assigned_id"] or 0) > 0 and u["assigned_box_id"] != box_id
            for u in units.values()
        ),
        used=used,
        box_limit=state["box_limit"],
        review_token=digest(evidence),
        affected_count=sum(row["inherited_count"] for row in rows),
        affected=affected[:50],
        access=dict(units=sorted(units), spaces=sorted({k for k in locations if k and k > 0})),
    )


@router.post("/{box_id}/packing-preview")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def preview_packing(box_id: int, p: Packing, connection: Database):
    return review(connection, pack, box_id, p)


@router.post("/{box_id}/pack")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def save_packing(box_id: int, p: SavePacking, connection: Database, command_id: CommandKey):
    destination(connection, box_id, p.mode)
    return confirm(connection, p, command_id, "pack_aggregations", pack, box_id, p)
