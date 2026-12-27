"""Stage physical loan scans and verify the labels again at confirmation."""

import hashlib
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from psycopg import Connection
from pydantic import Field

from .operation_policy import operation_policy
from .physical_request_transactions import execute_command
from .physical_loans import SCANNABLE, STATES, Selected, authorize, delivery_key, load
from .physical_requests import Transaction, actor, fail, staff, unavailable
from .physical_scan_labels import resolve
from .physical_scanning import Input, Transition, change, check, require_active
from .schemas import ApiModel
from .space_commands import SpaceCommand

router = APIRouter(
    prefix="/api/v1/physical-requests/handling-scans", tags=["physical requests"]
)


class Start(ApiModel):
    action: Literal["pick", "dispatch", "handover", "receive", "reshelve"]
    lines: list[Selected] = Field(min_length=1)


def read(c, key):
    session = c.execute(
        """SELECT * FROM physical_scan_sessions WHERE id=%s AND actor_id=current_user_id()
        FOR UPDATE""",
        (key,),
    ).fetchone()
    if not session or session["action"] not in SCANNABLE:
        unavailable()
    items = c.execute(
        """SELECT i.*,l.recipient_id,physical_visible_address(i.destination_id) AS destination_address,
            CASE WHEN physical_readable_space(i.destination_id) IS NOT NULL THEN b.code END AS box_code
            FROM physical_scan_items i LEFT JOIN physical_boxes b ON b.id=i.group_box_id JOIN physical_request_lines l
        ON l.id=i.request_line_id WHERE session_id=%s ORDER BY request_line_id""",
        (key,),
    ).fetchall()
    if not items:
        unavailable()
    for item in items:
        authorize(c, load(c, item["request_line_id"]), session["action"])
    return session, items


def result(c, key):
    s, items = read(c, key)
    return dict(
        id=s["id"],
        action=s["action"],
        version=s["version"],
        step=s["step"],
        recipient_verified=s["recipient_badge"] is not None,
        lines=[
            dict(
                id=i["request_line_id"],
                version=i["expected_version"],
                scanned=i["identifier"] is not None,
                space_id=i["destination_id"],
                box_id=i["group_box_id"],
                destination_address=i["destination_address"],
                box_code=i["box_code"],
            )
            for i in items
        ],
    )


@router.put("/{key}")
@operation_policy("relationship_scoped")
def start(key: UUID, p: Start):
    return execute_command(start_in_transaction, key, p)


def start_in_transaction(key: UUID, p: Start, connection: Connection):
    c = connection
    actor(c)
    selected = sorted(p.lines, key=lambda x: x.id)
    if len({i.id for i in selected}) != len(selected):
        fail(422, "request_duplicate")
    lines = [load(c, i.id) for i in selected]
    for line in lines:
        authorize(c, line, p.action)
        if p.action in ("pick", "dispatch") and (line["current_id"] or 0) < 1:
            fail(409, "request_item_unavailable")
    if p.action == "handover" and len({delivery_key(line) for line in lines}) != 1:
        fail(409, "request_step")
    fingerprint = hashlib.sha256(
        (p.action + str([(i.id, i.version) for i in selected])).encode()
    ).hexdigest()
    c.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,current_user_id()))",
        (fingerprint,),
    )
    prior = c.execute(
        """SELECT id FROM physical_scan_sessions WHERE actor_id=current_user_id()
        AND action=%s AND manifest_version=%s AND step NOT IN ('done','cancelled') ORDER BY created_at LIMIT 1""",
        (p.action, fingerprint),
    ).fetchone()
    if prior:
        return result(c, prior["id"])
    existing = c.execute(
        "SELECT id FROM physical_scan_sessions WHERE id=%s", (key,)
    ).fetchone()
    if existing:
        view = result(c, key)
        if view["action"] != p.action or [
            (i["id"], i["version"]) for i in view["lines"]
        ] != [(i.id, i.version) for i in selected]:
            fail(409, "scan_changed")
        return view
    if len({line["unit_id"] for line in lines}) != len(lines):
        fail(409, "request_overlap")
    c.execute(
        """INSERT INTO physical_scan_sessions(id,actor_id,site_id,action,step,mode,subtree,manifest_version)
        VALUES(%s,current_user_id(),%s,%s,%s,'move',false,%s)""",
        (
            key,
            lines[0]["site_id"],
            p.action,
            "space" if p.action == "reshelve" else "items",
            fingerprint,
        ),
    )
    for i, line in zip(selected, lines):
        if i.version != line["version"] or line["state"] not in STATES[p.action]:
            fail(409, "request_changed")
        c.execute(
            """INSERT INTO physical_scan_items(session_id,kind,entity_id,request_line_id,expected_version,expected_unit_version,expected)
            VALUES(%s,'aggregation',%s,%s,%s,%s,true)""",
            (key, line["unit_id"], i.id, i.version, line["unit_version"]),
        )
    return result(c, key)


@router.get("/{key}")
@operation_policy("relationship_scoped")
def resume(key: UUID, connection: Transaction):
    return result(connection, key)


@router.post("/{key}/input")
@operation_policy("relationship_scoped")
def scan(key: UUID, p: Input):
    return execute_command(scan_in_transaction, key, p)


def scan_in_transaction(key: UUID, p: Input, connection: Connection):
    c = connection
    s, items = read(c, key)
    cmd = SpaceCommand(
        c, p.event_id, "loan_scan", dict(session=str(key), **p.model_dump(mode="json"))
    )
    if cmd.previous:
        return result(c, key)
    check(s, p, "space", "items", "badge")
    label = resolve(c, p.value)
    kind, identity, uid = label["kind"], label["id"], label["identifier"]
    fields = {"step": s["step"]}
    if s["step"] == "badge":
        if kind != "worker" or identity != s["actor_id"]:
            fail(409, "scan_badge_mismatch")
        fields.update(step="review", badge_label=uid, verified_worker_id=identity)
    elif kind == "worker" and s["step"] == "items" and s["action"] == "handover":
        if any(i["recipient_id"] != identity for i in items):
            fail(409, "loan_recipient")
        fields["recipient_badge"] = uid
    elif kind == "space" and s["action"] == "reshelve":
        place = c.execute(
            """SELECT sp.site_id FROM spaces sp JOIN space_hierarchies h ON h.id=sp.hierarchy_id
            WHERE sp.id=%s AND sp.space_type=h.levels[cardinality(h.levels)]""",
            (identity,),
        ).fetchone()
        if not place:
            unavailable()
        for privilege in ("physical_requests.fulfil", "aggregation.location.change"):
            staff(c, place["site_id"], privilege)
        if not c.execute(
            """SELECT 1 FROM physical_scan_items i CROSS JOIN LATERAL physical_location_ids(i.entity_id) loc
               WHERE i.session_id=%s AND i.identifier IS NULL AND loc.assigned_id=%s""",
            (key, identity),
        ).fetchone():
            fail(409, "loan_home")
        fields.update(step="items", space_id=identity, space_label=uid)
        c.execute(
            """UPDATE physical_scan_items SET group_box_id=NULL,box_label=NULL
               WHERE session_id=%s AND identifier IS NULL AND group_box_id IS NOT NULL""",
            (key,),
        )
    elif kind == "aggregation" and s["step"] == "items":
        item = next((i for i in items if i["entity_id"] == identity), None)
        if not item:
            unavailable()
        if item["identifier"]:
            fail(409, "request_duplicate")
        if (
            s["action"] == "reshelve"
            and load(c, item["request_line_id"])["assigned_id"] != s["space_id"]
        ):
            fail(409, "loan_home")
        c.execute(
            """UPDATE physical_scan_items SET identifier=%s,observed_at=%s,recorded_at=clock_timestamp(),
            destination_id=%s,destination_label=%s WHERE session_id=%s AND entity_id=%s""",
            (uid, p.observed_at, s["space_id"], s["space_label"], key, identity),
        )
    elif kind == "box" and s["action"] == "reshelve" and s["step"] == "items":
        # Accept the box before or after its items. Never count an unseen item.
        if not c.execute(
            """UPDATE physical_scan_items SET group_box_id=%s,box_label=%s
               WHERE session_id=%s AND request_line_id IN (
                 SELECT i.request_line_id FROM physical_scan_items i
                 CROSS JOIN LATERAL physical_location_ids(i.entity_id) loc
                 JOIN aggregations src ON src.id=loc.assigned_source
                 WHERE i.session_id=%s AND loc.assigned_id=%s AND src.assigned_box_id=%s
                   AND i.box_label IS NULL AND (i.identifier IS NULL OR i.destination_id=loc.assigned_id)
               )""",
            (identity, uid, key, key, s["space_id"], identity),
        ).rowcount:
            fail(409, "loan_home")
    else:
        unavailable()
    change(c, s, **fields)
    cmd.finish({"accepted": True})
    return result(c, key)


@router.post("/{key}/step")
@operation_policy("relationship_scoped")
def step(key: UUID, p: Transition):
    return execute_command(step_in_transaction, key, p)


def step_in_transaction(key: UUID, p: Transition, connection: Connection):
    c = connection
    s, items = read(c, key)
    check(s, p, "space", "items", "badge", "review")
    if p.action == "cancel":
        change(c, s, step="cancelled")
    elif p.action == "finish" and s["step"] == "items":
        if s["action"] in ("receive", "reshelve"):
            items = [i for i in items if i["identifier"]]
            if not items:
                fail(409, "loan_scan_incomplete")
        for i in items:
            if not i["identifier"]:
                fail(409, "loan_scan_incomplete")
            if (
                s["action"] == "reshelve"
                and load(c, i["request_line_id"])["home_box"] != i["group_box_id"]
            ):
                fail(409, "loan_home")
        change(c, s, step="badge")
    else:
        fail(409, "scan_step")
    return result(c, key)


def verified(c, p, worker):
    s, items = read(c, p.scan_session_id)
    if (s["step"], s["action"], s["verified_worker_id"]) != (
        "review",
        p.action,
        worker,
    ):
        fail(409, "scan_step")
    selected = {i.id: (i.version, i.space_id, i.box_id) for i in p.lines}
    if p.action in ("receive", "reshelve"):
        items = [i for i in items if i["identifier"]]
    scanned = {
        i["request_line_id"]: (
            i["expected_version"],
            i["destination_id"],
            i["group_box_id"],
        )
        for i in items
    }
    if selected != scanned:
        fail(409, "scan_changed")
    labels = {s["badge_label"], s["recipient_badge"]}
    for item in items:
        if (
            load(c, item["request_line_id"])["unit_version"]
            != item["expected_unit_version"]
        ):
            fail(409, "scan_changed")
        labels.update(
            (item["identifier"], item["destination_label"], item["box_label"])
        )
    for uid in labels - {None}:
        require_active(c, uid)
    c.execute("SELECT set_config('app.physical_scan_session',%s,true)", (str(s["id"]),))
    return {i["request_line_id"]: i["observed_at"] for i in items}
