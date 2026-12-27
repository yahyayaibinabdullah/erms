"""Record physical handling and custody for selected request lines."""

from datetime import timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from psycopg import Connection
from psycopg.errors import ExclusionViolation, UniqueViolation
from pydantic import AwareDatetime, Field

from .continuity_lock import acquire_continuity_shared_lock
from .operation_policy import operation_policy
from .physical_request_transactions import execute_command
from .physical_placement import unit_change
from .physical_requests import (
    APPROVE,
    MANAGE,
    Database,
    NonBlank,
    Positive,
    actor,
    can_read,
    check_people,
    fail,
    pattern,
    staff,
    unavailable,
    update_line,
    line_detail,
)
from .resource_authorization import require_resource_operation
from .schemas import ApiModel
from .space_commands import SpaceCommand

router = APIRouter(prefix="/api/v1/physical-requests", tags=["physical requests"])
FULFIL = "physical_requests.fulfil"
HANDLE = "aggregation.physical_request.fulfil"
MOVE = "aggregation.location.change"
Action = Literal[
    "pick",
    "dispatch",
    "handover",
    "failed_delivery",
    "resend_ack",
    "redeliver",
    "return_transit",
    "receive",
    "reshelve",
    "recall",
    "extend",
    "approve_extension",
    "reject_extension",
]
STATES = {
    "pick": ("approved",),
    "dispatch": ("approved", "preparing"),
    "handover": ("in_transit",),
    "resend_ack": ("delivery_disputed",),
    "redeliver": ("delivery_disputed",),
    "failed_delivery": ("in_transit",),
    "return_transit": ("on_loan", "in_transit"),
    "receive": ("in_transit", "on_loan", "return_in_transit"),
    "reshelve": ("received",),
    "recall": ("on_loan",),
    "extend": ("in_transit", "on_loan"),
    "approve_extension": ("in_transit", "on_loan"),
    "reject_extension": ("in_transit", "on_loan"),
}
RESOLUTIONS = {"resend_ack", "redeliver"}
MANAGEMENT = RESOLUTIONS | {"recall", "extend", "approve_extension", "reject_extension"}
SCANNABLE = {"pick", "dispatch", "handover", "receive", "reshelve"}


class Selected(ApiModel):
    id: Positive
    version: Positive
    space_id: Positive | None = None
    box_id: Positive | None = None
    recipient_id: Positive | None = None


class Handling(ApiModel):
    command_id: UUID
    action: Action
    lines: list[Selected] = Field(min_length=1)
    reason: NonBlank | None = None
    custodian_id: Positive | None = None
    recipient_id: Positive | None = None
    taken_to: NonBlank | None = None
    next_action: NonBlank | None = None
    condition: NonBlank | None = None
    discrepancies: str = ""
    staging_area: str | None = Field(default=None, max_length=180)
    deadline: AwareDatetime | None = None
    scan_session_id: UUID | None = None


def load(c, key, *, lock=False):
    if not can_read(c, key):
        unavailable()
    return c.execute(
        """SELECT l.*,h.requester_id,st.reminder_days_before AS site_reminders,
        st.overdue_reminder_days AS site_overdue,st.escalation_days AS site_escalation,
        u.version AS unit_version,loc.current_id,loc.assigned_id,home.assigned_box_id AS home_box,
        cs.site_id AS current_site,hs.site_id AS home_site
        FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
        JOIN space_sites st ON st.id=l.site_id JOIN aggregations u ON u.id=l.unit_id
        CROSS JOIN LATERAL physical_location_ids(u.id) loc
        LEFT JOIN aggregations home ON home.id=loc.assigned_source
        LEFT JOIN spaces cs ON cs.id=loc.current_id LEFT JOIN spaces hs ON hs.id=loc.assigned_id
        WHERE l.id=%s""" + (" FOR UPDATE OF l,u" if lock else ""),
        (key,),
    ).fetchone()


def authorize(c, line, action):
    if action in MANAGEMENT:
        referred = line["referred"] and action in (
            "approve_extension",
            "reject_extension",
        )
        staff(c, line["site_id"], APPROVE if referred else MANAGE)
        return
    staff(c, line["site_id"], FULFIL)
    for item in sorted({line["aggregation_id"], line["unit_id"]}):
        require_resource_operation(c, "aggregation", item, FULFIL, HANDLE)
    for site in {line["current_site"], line["home_site"]} - {None}:
        staff(c, site, FULFIL)


def surviving(c, line):
    return c.execute(
        """SELECT NOT EXISTS(SELECT FROM unnest(%s::bigint[]) item
        WHERE NOT disposition_private.physical_item_remaining('aggregations',item)) AS ok""",
        ([line["aggregation_id"], line["unit_id"]],),
    ).fetchone()["ok"]


def eligible(c, line):
    check_people(c, line["requester_id"], line["recipient_id"], line["aggregation_id"])
    if not c.execute(
        """SELECT user_can_view_aggregation(%s,%s) AND user_can_view_aggregation(%s,%s) AS ok""",
        (line["recipient_id"], line["unit_id"], line["requester_id"], line["unit_id"]),
    ).fetchone()["ok"]:
        unavailable()


def active_custodian(c, key):
    if not c.execute(
        "SELECT id FROM users WHERE id=%s AND status='active'",
        (key,),
    ).fetchone():
        unavailable()
    return key


def movement(c, line, space, box, action):
    if space and space > 0:
        dest = c.execute("SELECT site_id FROM spaces WHERE id=%s", (space,)).fetchone()
        if not dest:
            unavailable()
        staff(c, dest["site_id"], FULFIL)
    for item in sorted({line["aggregation_id"], line["unit_id"]}):
        require_resource_operation(c, "aggregation", item, MOVE, MOVE)
    c.execute("SELECT set_config('app.physical_custody_change','authorized',true)")
    unit_change(
        c,
        line["unit_id"],
        dict(current_space_id=space, current_box_id=box),
        line["unit_version"],
        # The location history requires a source for each move.
        f"Physical request #{line['request_id']} · {action} · {line['id']}",
    )
    c.execute("SELECT set_config('app.physical_custody_change','',true)")


def handle(c, line, selection, p, worker, now, observed):
    action = p.action
    authorize(c, line, action)
    if (
        action in ("approve_extension", "reject_extension")
        and line["referred"]
        and line["referral"] is not None
        and not any(person["id"] == worker for person in line["referral"]["people"])
    ):
        fail(403, "request_access")
    if line["version"] != selection.version:
        fail(412, "request_changed")
    if line["state"] not in STATES[action]:
        fail(409, "request_step")
    if action in ("recall", "extend") and (
        line["recalled_at"] or line["requested_extension"]
    ):
        fail(409, "request_step")
    if not p.reason and (
        action in RESOLUTIONS or action in ("failed_delivery", "reject_extension")
        or (action == "recall" and now < line["due_at"])
    ):
        fail(422, "value_required")
    if action not in ("recall", "reject_extension") and not surviving(c, line):
        fail(409, "request_item_unavailable")
    if action in ("pick", "dispatch", "handover", "extend", "approve_extension"):
        eligible(c, line)
    c.execute(
        "SELECT set_config('app.physical_loan_line',%s,true),set_config('app.physical_request_action',%s,true)",
        (str(line["id"]), action),
    )
    if action in RESOLUTIONS:
        if action == "redeliver" and not p.next_action:
            fail(422, "loan_next_action")
        update_line(
            c, line, action, p.reason, confirmed_at=now,
            state="in_transit" if action == "redeliver" else "awaiting_acknowledgement",
            next_action=p.next_action if action == "redeliver" else None,
        )
        return
    fields = dict(observed_at=observed)
    if action not in MANAGEMENT:
        fields["worker_id"] = worker
    if action in ("pick", "dispatch"):
        live = c.execute(
            "SELECT * FROM physical_request_binding(%s)", (line["aggregation_id"],)
        ).fetchone()
        if (
            not live
            or (live["unit_id"], live["site_id"]) != (line["unit_id"], line["site_id"])
            or not (line["current_id"] or 0) > 0
        ):
            fail(409, "request_item_unavailable")
        if (
            c.execute(
                """SELECT FROM physical_request_lines WHERE unit_id=%s AND id<>%s
            AND state IN ('in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received')""",
                (line["unit_id"], line["id"]),
            ).fetchone()
            is not None
        ):
            fail(409, "request_overlap")
    if action == "pick":
        fields["state"] = "preparing"
    elif action == "dispatch":
        if line["approved_deadline"] and line["approved_deadline"] <= now:
            fail(409, "req_pick_return_passed")
        if now < line["starts_at"]:
            fail(409, "req_pick_early")
        if now > line["ends_at"]:
            fail(409, "req_pick_missed")
        due = line["approved_deadline"] or now.astimezone(timezone.utc) + timedelta(
            days=line["approved_days"]
        )
        if due <= now:
            fail(409, "req_pick_return_passed")
        custodian = active_custodian(c, p.custodian_id or worker)
        c.execute(
            """INSERT INTO physical_custody(line_id,aggregation_id,custodian_id,last_space_id,taken_to,dispatched_at)
            VALUES(%s,%s,%s,%s,%s,%s)""",
            (
                line["id"],
                line["unit_id"],
                custodian,
                line["current_id"],
                p.taken_to,
                now,
            ),
        )
        movement(c, line, -3, None, "Dispatch")
        fields.update(
            state="in_transit",
            sender_id=worker,
            dispatched_at=now,
            due_at=due,
            allocation_end=due,
            reminder_days=line["site_reminders"],
            overdue_days=line["site_overdue"],
            escalation_days=line["site_escalation"],
        )
    elif action in ("handover", "return_transit"):
        if (
            action == "handover"
            and (selection.recipient_id or p.recipient_id) != line["recipient_id"]
        ):
            fail(409, "loan_recipient")
        if action == "handover":
            # Only a recipient acknowledgement can transfer custody to the borrower.
            c.execute(
                """UPDATE physical_custody SET taken_to=coalesce(%s,taken_to)
                WHERE line_id=%s AND received_at IS NULL""",
                (p.taken_to, line["id"]),
            )
            fields.update(state="awaiting_acknowledgement", next_action=None)
        else:
            custodian = active_custodian(c, p.custodian_id or worker)
            c.execute(
                """UPDATE physical_custody SET custodian_id=%s,taken_to=coalesce(%s,taken_to)
                WHERE line_id=%s AND received_at IS NULL""",
                (custodian, p.taken_to, line["id"]),
            )
            fields.update(state="return_in_transit", next_action=None)
    elif action == "failed_delivery":
        if not p.next_action:
            fail(422, "loan_next_action")
        fields["next_action"] = p.next_action
    elif action in ("receive", "reshelve"):
        if action == "receive" and not p.condition:
            fail(422, "loan_condition_required")
        if action == "reshelve" and (
            not selection.space_id
            or (selection.space_id, selection.box_id)
            != (line["assigned_id"], line["home_box"])
        ):
            fail(409, "loan_home")
        if action == "reshelve":
            movement(c, line, selection.space_id, selection.box_id, "Reshelving")
            c.execute(
                """UPDATE physical_custody SET custodian_id=%s,received_at=coalesce(received_at,%s),
                taken_to=NULL,last_space_id=%s WHERE line_id=%s""",
                (worker, now, selection.space_id, line["id"]),
            )
        else:
            # Keep active custody until the worker confirms the storage location.
            if selection.space_id or selection.box_id:
                fail(409, "request_step")
            if (
                c.execute(
                    """UPDATE physical_custody SET custodian_id=%s,taken_to=%s
                   WHERE line_id=%s AND received_at IS NULL""",
                    (worker, (p.staging_area or "").strip() or None, line["id"]),
                ).rowcount
                != 1
            ):
                fail(409, "request_step")
        fields.update(
            state="received" if action == "receive" else "reshelved",
            next_action=None,
            requested_extension=None,
        )
        if action == "receive":
            fields.update(
                received_at=now,
                received_by_id=worker,
                condition_on_return=p.condition,
                discrepancies=p.discrepancies,
            )
    elif action == "recall":
        fields["recalled_at"] = now
    elif action == "extend":
        if not p.deadline or p.deadline <= max(now, line["due_at"]):
            fail(422, "request_invalid_dates")
        fields["requested_extension"] = p.deadline
    else:
        deadline = line["requested_extension"]
        if not deadline:
            fail(409, "request_step")
        if action == "approve_extension":
            if deadline <= now:
                fail(409, "loan_window")
            if (
                worker == line["requester_id"]
                and not c.execute(
                    """SELECT user_has_governance_clearance(%s,security_level_id)
                AS ok FROM aggregations WHERE id=%s""",
                    (worker, line["aggregation_id"]),
                ).fetchone()["ok"]
            ):
                fail(403, "request_self")
            fields.update(
                due_at=deadline,
                allocation_end=deadline,
                self_approval=worker == line["requester_id"],
            )
        fields["requested_extension"] = None
    # Use one confirmation instant for the acknowledgement schedule of all items.
    update_line(c, line, action, p.reason, confirmed_at=now if action == "handover" else None, **fields)


def delivery_key(line):
    """A recipient check applies to one dispatch in one request."""
    return line["request_id"], line["recipient_id"], line["dispatched_at"]


def handling_time(c):
    return c.execute("SELECT clock_timestamp() AS instant").fetchone()["instant"]


@router.post("/handling")
@operation_policy("relationship_scoped")
def confirm(p: Handling):
    return execute_command(confirm_in_transaction, p)


def confirm_in_transaction(p: Handling, connection: Connection):
    c = connection
    worker = actor(c)["id"]
    acquire_continuity_shared_lock(c)
    ids = sorted(s.id for s in p.lines)
    if len(ids) != len(set(ids)):
        fail(422, "request_duplicate")
    if p.action != "receive" and p.staging_area is not None:
        fail(422, "request_step")
    # Keep the command identity for retries of requests without a staging note.
    body = p.model_dump(
        mode="json", exclude={"staging_area"} if p.staging_area is None else set()
    )
    cmd = SpaceCommand(c, p.command_id, "physical_loan", body)
    if cmd.previous:
        if not all(can_read(c, key) for key in ids):
            unavailable()
        return cmd.previous
    observations = {}
    if p.scan_session_id:
        from .physical_loan_scans import verified

        observations = verified(c, p, worker)
    now = handling_time(c)
    try:
        proposal = None
        delivery = None
        for selection in sorted(p.lines, key=lambda s: s.id):
            line = load(c, selection.id, lock=True)
            handle(c, line, selection, p, worker, now, observations.get(selection.id))
            if p.action in RESOLUTIONS or p.action == "handover":
                if delivery is not None and delivery != delivery_key(line):
                    fail(409, "request_step")
                delivery = delivery_key(line)
            if p.action in ("approve_extension", "reject_extension"):
                if proposal is not None and line["requested_extension"] != proposal:
                    fail(409, "request_step")
                proposal = line["requested_extension"]
    except (ExclusionViolation, UniqueViolation):
        fail(409, "request_overlap")
    if p.scan_session_id:
        c.execute(
            """UPDATE physical_scan_sessions SET step='done',completed_at=clock_timestamp(),confirmation_key=%s,confirmation_digest=%s,
            version=version+1 WHERE id=%s""",
            (p.command_id, cmd.digest, p.scan_session_id),
        )
    result = {"line_ids": ids}
    cmd.finish(result)
    return result


@router.get("/lines/{key}/handling-options/{kind}")
@operation_policy("relationship_scoped")
def options(
    key: int,
    kind: Literal["custodians", "spaces"],
    connection: Database,
    q: str = "",
    selected: Positive | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    c = connection
    line = load(c, key)
    authorize(c, line, "receive")
    if kind == "custodians":
        statement = """SELECT id,name FROM users WHERE status='active' AND name ILIKE %(q)s
            AND (%(id)s::bigint IS NULL OR id=%(id)s) ORDER BY name,id"""
    else:
        statement = """WITH permitted AS MATERIALIZED (SELECT DISTINCT g.site_id FROM space_site_grants g
            JOIN user_role_assignments a ON a.role_id=g.role_id JOIN space_sites st ON st.id=g.site_id
            WHERE a.user_id=current_user_id() AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
            AND role_effectively_active(a.role_id) AND st.publication='published'
            AND g.permission_code IN ('physical_requests.fulfil','aggregation.location.change')
            GROUP BY g.site_id HAVING count(DISTINCT g.permission_code)=2),
            places AS (SELECT s.id,space_full_address(s.id) AS name FROM spaces s JOIN permitted p ON p.site_id=s.site_id
            JOIN space_hierarchies h ON h.id=s.hierarchy_id WHERE s.space_type=h.levels[cardinality(h.levels)]
            AND user_has_global_privilege(current_user_id(),'aggregation.location.change')
            AND (%(id)s::bigint IS NULL OR s.id=%(id)s))
            SELECT * FROM places WHERE name ILIKE %(q)s ORDER BY name,id"""
    rows = c.execute(
        statement + " LIMIT %(limit)s OFFSET %(offset)s",
        dict(q=pattern(q), id=selected, limit=limit + 1, offset=offset),
    ).fetchall()
    return dict(items=rows[:limit], has_more=len(rows) > limit)


class Selection(ApiModel):
    line_ids: list[Positive] = Field(min_length=1)


@router.post("/handling-selection")
@operation_policy("relationship_scoped")
def selection(p: Selection, connection: Database):
    return [line_detail(connection, key) for key in dict.fromkeys(p.line_ids)]


@router.get("/aggregations/{key}/custody")
@operation_policy("relationship_scoped")
def custody(key: int, connection: Database):
    c = connection
    if not c.execute(
        "SELECT user_can_view_aggregation(current_user_id(),%s) AS ok", (key,)
    ).fetchone()["ok"]:
        unavailable()
    row = c.execute(
        """SELECT holder.name AS custodian,cs.taken_to,physical_visible_address(cs.last_space_id) AS last_address
        FROM physical_location_ids(%s) loc JOIN physical_custody cs ON cs.aggregation_id=loc.current_source
        JOIN users holder ON holder.id=cs.custodian_id WHERE loc.current_id=-3 AND cs.received_at IS NULL
        AND user_can_view_aggregation(current_user_id(),loc.current_source)
        AND physical_request_line_visible(current_user_id(),cs.line_id)""",
        (key,),
    ).fetchone()
    return row or {}
