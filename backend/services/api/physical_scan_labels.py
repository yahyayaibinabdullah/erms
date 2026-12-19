"""Print and resolve stable labels after the caller signs in."""
from base64 import b64encode
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from reportlab.graphics.barcode import createBarcodeDrawing

from .entity_localization import localized_projection, preferred_language_for_user
from .operation_policy import operation_policy
from .physical_placement import authorize_unit, box_destination, box_detail
from .physical_spaces import Database, _detail, _require_admin
from .resource_authorization import require_resource_operation
from .schemas import ApiModel

router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])
Kind = Literal["space", "box", "aggregation"]
TYPES = {"space": "S", "box": "B", "aggregation": "A", "worker": "W"}


def unavailable():
    raise HTTPException(404, detail={"code": "scan_unavailable"})


def actor(c):
    row = c.execute("""SELECT id,name FROM users WHERE id=current_user_id()
        AND status='active' AND account_type='person'""").fetchone()
    if not row:
        unavailable()
    return row


def identity(c, kind, key):
    if kind == "worker":
        user = actor(c)
        if user["id"] != key:
            unavailable()
        return dict(code=user["name"], address=None)
    if kind == "space":
        node = _detail(c, key)
        user_id = c.execute("SELECT current_user_id() AS id").fetchone()["id"]
        localized = localized_projection(node, preferred_language_for_user(c, user_id), "name")
        return dict(code=node["code"], name=localized["name"], space_type=node["space_type"],
                    address=node["full_address"], site_id=node["site_id"])
    if kind == "box":
        box = box_detail(key, c)
        if not c.execute("SELECT id FROM physical_boxes WHERE id=%s AND replaced_by_id IS NULL",(key,)).fetchone():
            unavailable()
        return dict(code=box["code"], address=box["current_address"], home=box["assigned_address"])
    require_resource_operation(c,"aggregation",key,"aggregation.view","aggregation.view",lock=False)
    row = c.execute("""SELECT a.aggregation_number AS code,aggregation_effective_current_location(a.id) AS address,
        physical_visible_address(l.assigned_id) AS home FROM aggregations a CROSS JOIN LATERAL physical_location_ids(a.id) l
        WHERE a.id=%s AND a.medium IN ('physical','mixed') AND a.disposition_status<>10
        AND disposition_private.physical_item_remaining('aggregations',a.id)""",(key,)).fetchone()
    if not row:
        unavailable()
    return row


def lock_label(c, kind, key):
    """Serialize first printing and replacement for this entity."""
    c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,93150))",(f"{kind}/{key}",))


def lock_worker(c, user_id):
    row = c.execute(
        """SELECT name FROM users WHERE id=%s AND status='active'
           AND account_type='person' FOR SHARE""", (user_id,),
    ).fetchone()
    if not row:
        unavailable()
    return row["name"]


def issue_badge(c, user_id, reason=None):
    """Record the issue and its actor. Keep the code out of the event."""
    uid = c.execute(
        "INSERT INTO physical_scan_labels(kind,entity_id) VALUES ('worker',%s) RETURNING identifier",
        (user_id,),
    ).fetchone()["identifier"]
    operation = "WORKER_BADGE_REPLACED" if reason else "WORKER_BADGE_ISSUED"
    c.execute("SELECT append_domain_event('user',%s,%s,'{}'::jsonb,%s)", (user_id, operation, reason))
    return uid


def active_id(c, kind, key):
    lock_label(c, kind, key)
    row = c.execute("SELECT identifier FROM physical_scan_labels WHERE kind=%s AND entity_id=%s AND retired_at IS NULL",
                    (kind,key)).fetchone()
    if row:
        return row["identifier"]
    if kind == "worker":
        return issue_badge(c, key)
    first = None
    if kind in ("box","space"):
        table = "physical_boxes" if kind == "box" else "spaces"
        first = c.execute(f"""SELECT scan_id FROM {table} WHERE id=%s AND NOT EXISTS
            (SELECT FROM physical_scan_labels WHERE kind=%s AND entity_id=%s)""",(key,kind,key)).fetchone()
    return c.execute("""INSERT INTO physical_scan_labels(kind,entity_id,identifier)
        VALUES(%s,%s,coalesce(%s,gen_random_uuid())) RETURNING identifier""",
        (kind,key,first["scan_id"] if first else None)).fetchone()["identifier"]


def resolve(c, value):
    parts = value.strip().split("-")
    if len(parts)!=3 or parts[0]!="W1" or parts[1] not in TYPES.values() or len(parts[2])!=32:
        unavailable()
    try:
        uid=UUID(hex=parts[2])
    except ValueError:
        unavailable()
    row=c.execute("""SELECT kind,entity_id AS id,identifier FROM physical_scan_labels WHERE identifier=%s
        AND retired_at IS NULL FOR SHARE""",(uid,)).fetchone()
    if not row or TYPES[row["kind"]]!=parts[1]:
        unavailable()
    return row


@router.get("/boxes/{box_id}/packing-item")
@operation_policy("resource_scoped", "aggregation.location.change")
def packing_item(box_id:int, connection:Database, label:str=Query(min_length=1,max_length=100)):
    """Find the physical aggregation from its label before the worker confirms packing."""
    box_destination(connection, box_id, "current")
    entry = resolve(connection, label)
    if entry["kind"] != "aggregation":
        unavailable()
    unit = authorize_unit(connection, entry["id"], lock=False)
    if unit["medium"] == "digital" or not connection.execute(
        "SELECT disposition_private.physical_item_remaining('aggregations',%s) AS remaining", (unit["id"],)
    ).fetchone()["remaining"]:
        unavailable()
    return {"id":unit["id"], "code":unit["aggregation_number"], "title":unit["title"]}


def printable(c, kind, key):
    fields=identity(c,kind,key)
    if kind == "aggregation":
        fields = {"code": fields["code"]}
    uid=active_id(c,kind,key)
    return label_symbols(kind, uid, fields)


def label_symbols(kind, uid, fields):
    """Make both symbols from the same active identifier."""
    payload=f"W1-{TYPES[kind]}-{uid.hex.upper()}"
    def symbol(name, **opts):
        drawing=createBarcodeDrawing(name,value=payload,**opts)
        return "data:image/svg+xml;base64,"+b64encode(drawing.asString("svg").encode("utf-8")).decode()
    return dict(**fields,kind=kind,payload=payload,
                qr=symbol("QR",barLevel="M",width=120,height=120),
                bars=symbol("Code128",barWidth=1,barHeight=42,quiet=True))


@router.post("/labels/worker")
@operation_policy("authenticated_only")
def own_badge(connection:Database, response: Response):
    response.headers["Cache-Control"] = "no-store"
    user = actor(connection)
    name = lock_worker(connection, user["id"])
    uid = active_id(connection, "worker", user["id"])
    return label_symbols("worker", uid, dict(code=name, address=None))


@router.post("/labels/{kind}/{entity_id}")
@operation_policy("relationship_scoped")
def label(kind:Kind,entity_id:int,connection:Database):
    return printable(connection,kind,entity_id)


class Retire(ApiModel):
    identifier: UUID


@router.post("/labels/{kind}/{entity_id}/retire")
@operation_policy("resource_scoped")
def retire(kind:Literal["space","aggregation"],entity_id:int,p:Retire,connection:Database):
    data=identity(connection,kind,entity_id)
    if kind=="space":
        _require_admin(connection,data["site_id"])
    else:
        require_resource_operation(connection,kind,entity_id,"aggregation.modify","aggregation.modify_metadata")
    if not connection.execute("""UPDATE physical_scan_labels SET retired_at=now() WHERE identifier=%s
        AND kind=%s AND entity_id=%s AND retired_at IS NULL RETURNING identifier""",(p.identifier,kind,entity_id)).fetchone():
        unavailable()
    active_id(connection,kind,entity_id)
    connection.execute("""INSERT INTO event_history(entity_type,entity_id,operation,actor_type,actor_user_id,source,
        request_id,correlation_id,after_state) SELECT %s,%s,'SCAN_LABEL_RETIRED','user',current_user_id(),
        coalesce(nullif(current_setting('app.event_source',true),''),'api'),
        nullif(current_setting('app.request_id',true),'')::uuid,nullif(current_setting('app.correlation_id',true),'')::uuid,
        jsonb_strip_nulls(jsonb_build_object('site_id',%s::bigint,'full_address',%s::text))""",
        (kind,entity_id,data.get("site_id"),data.get("address") if kind=="space" else None))
    return {"retired":True}
