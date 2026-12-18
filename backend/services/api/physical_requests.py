"""Submit physical requests and decide each item before dispatch."""

from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection
from psycopg.errors import ExclusionViolation
from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from .continuity_lock import acquire_continuity_shared_lock
from .dashboard_visibility import RECIPIENT_AUTHORITY_CTES, visibility_ctes
from .database import get_consistent_connection
from .operation_policy import operation_policy
from .physical_scan_labels import actor
from .physical_spaces import Database
from .resource_authorization import require_resource_operation
from .schemas import ApiModel
from .space_commands import SpaceCommand

router = APIRouter(prefix="/api/v1/physical-requests", tags=["physical requests"])
Transaction = Annotated[
    Connection, Depends(get_consistent_connection, scope="function")
]
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Positive = Annotated[int, Field(gt=0)]
Action = Literal[
    "review",
    "queue",
    "propose",
    "accept",
    "refer",
    "approve",
    "reject",
    "cancel",
    "amend",
]
State = Literal[
    "submitted",
    "under_review",
    "awaiting_approval",
    "approved",
    "preparing",
    "in_transit",
    "on_loan",
    "return_in_transit",
    "received",
    "reshelved",
    "rejected",
    "cancelled",
]
MANAGE = "physical_requests.manage"
APPROVE = "physical_requests.approve"
CREATE = "physical_requests.create"
REQUEST_ACL = "aggregation.physical_request.create"


def fail(status, code):
    raise HTTPException(status, detail={"code": code})


def unavailable():
    fail(404, "request_unavailable")


class Window(ApiModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    return_at: AwareDatetime

    @model_validator(mode="after")
    def check_order(self):
        if not self.starts_at <= self.ends_at < self.return_at:
            fail(422, "request_invalid_dates")
        return self


class Submit(Window):
    command_id: UUID
    aggregation_ids: list[Positive] = Field(min_length=1)
    recipient_id: Positive
    purpose: NonBlank
    instructions: str = ""


class Decision(ApiModel):
    command_id: UUID
    version: Positive
    action: Action
    reason: NonBlank
    window: Window | None = None
    recipient_id: Positive | None = None
    aggregation_id: Positive | None = None
    approved_deadline: AwareDatetime | None = None


def set_action(c, action):
    c.execute("SELECT set_config('app.physical_request_action',%s,true)", (action,))


def check_people(c, requester, recipient, item):
    ok = c.execute(
        "SELECT physical_request_people_allowed(%s,%s,%s) AS ok",
        (requester, recipient, item),
    ).fetchone()
    if not ok["ok"]:
        unavailable()


def binding(c, item):
    row = c.execute("SELECT * FROM physical_request_binding(%s)", (item,)).fetchone()
    if not row:
        fail(409, "request_item_unavailable")
    return row


def add_line(
    c,
    header,
    requester,
    item,
    recipient,
    window,
    purpose,
    instructions,
    reason,
    referred=False,
):
    require_resource_operation(c, "aggregation", item, CREATE, REQUEST_ACL)
    check_people(c, requester, recipient, item)
    unit = binding(c, item)
    set_action(c, "submit")
    return c.execute(
        """INSERT INTO physical_request_lines(request_id,aggregation_id,unit_id,site_id,recipient_id,
        starts_at,ends_at,return_at,purpose,instructions,reason,referred)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            header,
            item,
            unit["unit_id"],
            unit["site_id"],
            recipient,
            window.starts_at,
            window.ends_at,
            window.return_at,
            purpose,
            instructions,
            reason,
            referred,
        ),
    ).fetchone()["id"]


@router.post("", status_code=201)
@operation_policy("relationship_scoped")
def submit(p: Submit, connection: Transaction):
    c = connection
    me = actor(c)["id"]
    require_creator(c)
    acquire_continuity_shared_lock(c)
    command = SpaceCommand(
        c, p.command_id, "physical_request_submit", p.model_dump(mode="json")
    )
    if command.previous:
        if not all(can_read(c, line) for line in command.previous["line_ids"]):
            unavailable()
        return command.previous
    if len(set(p.aggregation_ids)) != len(p.aggregation_ids):
        fail(422, "request_duplicate")
    header = c.execute(
        "INSERT INTO physical_requests(requester_id) VALUES(%s) RETURNING id", (me,)
    ).fetchone()["id"]
    lines = [
        add_line(
            c, header, me, item, p.recipient_id, p, p.purpose, p.instructions, p.purpose
        )
        for item in sorted(p.aggregation_ids)
    ]
    result = dict(id=header, line_ids=lines)
    command.finish(result)
    return result


def can_read(c, line):
    return c.execute(
        "SELECT physical_request_line_visible(current_user_id(),%s) AS ok", (line,)
    ).fetchone()["ok"]


def pattern(q):
    return (
        "%"
        + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        + "%"
    )


def require_creator(c):
    if not c.execute(
        "SELECT user_has_global_privilege(current_user_id(),'physical_requests.create') AS ok"
    ).fetchone()["ok"]:
        fail(403, "request_access")


def item_options(c, args, include_unavailable, classification_id, parent_id):
    branch = classification_id is not None or parent_id is not None
    if parent_id is not None:
        if not c.execute(
            "SELECT current_user_can_view_aggregation(%s) AS ok", (parent_id,)
        ).fetchone()["ok"]:
            unavailable()
        source = "a.parent_aggregation_id=%(parent)s"
        args["parent"] = parent_id
    elif classification_id is not None:
        source = """a.parent_aggregation_id IS NULL AND a.classification_id=%(classification)s
            AND EXISTS (SELECT FROM classifications cl JOIN classification_schemes cs
                ON cs.id=cl.classification_scheme_id WHERE cl.id=a.classification_id
                AND cl.is_terminal AND cs.date_published<=now())"""
        args["classification"] = classification_id
    else:
        source = "TRUE"
    scope = visibility_ctes(
        candidate_resource="aggregations", ordinary_access=True, request_items=True
    )
    # A visible parent can lead to a requestable child. Only the tree needs these parents.
    access = "TRUE" if branch and include_unavailable else "v.can_request"
    if not include_unavailable:
        access += " AND EXISTS (SELECT FROM physical_request_binding(v.id))"
    args["show_blocked"] = include_unavailable
    query = (
        "WITH RECURSIVE candidate_ids AS (SELECT a.id FROM aggregations a WHERE "
        + source
        + """ AND a.medium IN ('physical','mixed') AND a.disposition_status<>10
            AND (%(selected)s::bigint IS NULL OR a.id=%(selected)s)
            AND (%(medium)s::text IS NULL OR a.medium=%(medium)s)
            AND (a.aggregation_number ILIKE %(q)s OR a.title ILIKE %(q)s OR a.description ILIKE %(q)s)
            AND disposition_private.physical_item_remaining('aggregations',a.id)), """
        + scope
        + """, page AS MATERIALIZED (
            SELECT a.id,a.aggregation_number,a.title,a.medium,v.can_request,count(*) OVER () AS total,
                   CASE WHEN a.title NOT ILIKE %(q)s AND a.aggregation_number NOT ILIKE %(q)s
                        THEN left(a.description,180) END AS description
            FROM authorized_aggregations v JOIN aggregations a ON a.id=v.id WHERE """
        + access
        + """ ORDER BY a.aggregation_number,a.id LIMIT %(limit)s OFFSET %(offset)s)
        SELECT p.id,p.aggregation_number,p.title,p.medium,p.description,p.total,
               concat_ws(' · ',p.aggregation_number,p.title) AS name,
               CASE WHEN NOT %(show_blocked)s THEN NULL
                    WHEN NOT coalesce(p.can_request,false)
                    THEN 'not_requestable'
                    WHEN NOT EXISTS (SELECT FROM physical_request_binding(p.id))
                    THEN 'location_required' END AS blocked
        FROM page p ORDER BY p.aggregation_number,p.id"""
    )
    return c.execute(query, args).fetchall()


def recipient_options(c, args, aggregation_ids, eligible_only):
    people = """SELECT id,name,email FROM users WHERE status='active' AND account_type='person' AND
            (%(selected)s::bigint IS NULL OR id=%(selected)s) AND
            (name ILIKE %(q)s OR email ILIKE %(q)s)"""
    order = " ORDER BY name,id LIMIT %(limit)s OFFSET %(offset)s"
    if not aggregation_ids:
        return c.execute(
            "SELECT *,count(*) OVER () AS total FROM (" + people + ") p" + order, args
        ).fetchall()

    # Check the caller before evaluating a recipient. Do not disclose which item failed.
    args.update(items=aggregation_ids, eligible_only=eligible_only)
    requester = visibility_ctes(
        candidate_resource="aggregations", ordinary_access=True, request_items=True
    )
    recipient = visibility_ctes(
        candidate_resource="aggregations", ordinary_access=True, shared_authority=True
    )
    # All active people with the same current roles have the same view grants.
    # Use one member per role set to check the complete selection.
    query = f"""WITH RECURSIVE candidate_ids AS MATERIALIZED (
        SELECT DISTINCT unnest(%(items)s::bigint[]) AS id
    ), {requester}, permitted AS MATERIALIZED (
        SELECT count(*)=(SELECT count(*) FROM candidate_ids) AS ok
        FROM authorized_aggregations v JOIN aggregations a USING(id)
        WHERE v.can_request AND a.medium IN ('physical','mixed')
          AND disposition_private.physical_item_remaining('aggregations',a.id)
    ), people AS MATERIALIZED (
        SELECT p.*,coalesce(array_agg(DISTINCT r.role_id ORDER BY r.role_id)
            FILTER (WHERE r.role_id IS NOT NULL),'{{}}') AS roles
        FROM ({people}) p LEFT JOIN user_role_assignments r ON r.user_id=p.id
            AND r.valid_from<=CURRENT_TIMESTAMP
            AND (r.valid_until IS NULL OR r.valid_until>CURRENT_TIMESTAMP)
        WHERE (SELECT ok FROM permitted) GROUP BY p.id,p.name,p.email
    ), access_groups AS MATERIALIZED (
        SELECT roles, (WITH RECURSIVE {RECIPIENT_AUTHORITY_CTES}, {recipient}
           SELECT count(*)=(SELECT count(*) FROM candidate_ids)
           FROM authorized_aggregations) AS eligible
        FROM (SELECT roles,min(id) AS member_id FROM people GROUP BY roles) role_group
    )
    SELECT id,name,email,count(*) OVER () AS total,
        CASE WHEN NOT eligible THEN 'recipient_blocked' END AS blocked
    FROM people JOIN access_groups USING(roles)
    WHERE eligible OR NOT %(eligible_only)s
    ORDER BY eligible DESC,name,id LIMIT %(limit)s OFFSET %(offset)s"""
    return c.execute(query, args).fetchall()


@router.get("/selectors/{kind}")
@operation_policy("relationship_scoped")
def options(
    kind: Literal["items", "recipients"],
    connection: Database,
    q: str = "",
    selected: Positive | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    include_unavailable: bool = False,
    classification_id: Positive | None = None,
    parent_id: Positive | None = None,
    medium: Literal["physical", "mixed"] | None = None,
    aggregation_ids: list[Positive] | None = Query(None),
    eligible_only: bool = False,
):
    c = connection
    require_creator(c)
    args = dict(q=pattern(q), selected=selected, limit=limit + 1, offset=offset)
    if (
        classification_id
        and parent_id
        or kind == "recipients"
        and (classification_id or parent_id or medium)
        or kind == "items"
        and (aggregation_ids or eligible_only)
    ):
        fail(422, "request_step")
    if kind == "recipients":
        rows = recipient_options(c, args, aggregation_ids, eligible_only)
    else:
        args["medium"] = medium
        rows = item_options(c, args, include_unavailable, classification_id, parent_id)
    total = rows[0]["total"] if rows else 0
    for row in rows:
        del row["total"]
    return dict(items=rows[:limit], total=total, has_more=len(rows) > limit)


class Selection(ApiModel):
    aggregation_ids: list[Positive] = Field(min_length=1)
    recipient_id: Positive


@router.post("/check-selection")
@operation_policy("relationship_scoped")
def check_selection(p: Selection, connection: Database):
    require_creator(connection)
    # Give one result for the selection. Do not identify a restricted item.
    ok = connection.execute(
        """SELECT bool_and(physical_request_people_allowed(current_user_id(),%s,item)
                    AND EXISTS (SELECT FROM physical_request_binding(item))) AS ok
           FROM unnest(%s::bigint[]) AS ids(item)""",
        (p.recipient_id, p.aggregation_ids),
    ).fetchone()["ok"]
    if not ok:
        unavailable()
    return {"eligible": True}


STAFF_SCOPE = """staff_sites AS MATERIALIZED (
    SELECT DISTINCT site_id,permission_code FROM space_site_grants g
    JOIN effective_roles r ON r.id=g.role_id JOIN effective_privileges p ON p.code=g.permission_code
    WHERE g.permission_code IN ('physical_requests.manage','physical_requests.view_all','physical_requests.approve','physical_requests.fulfil'))"""
STAFF = """EXISTS (SELECT FROM staff_sites s WHERE s.site_id=l.site_id AND
             (s.permission_code<>'physical_requests.approve' OR l.referred) AND (s.permission_code<>'physical_requests.fulfil' OR (v.can_fulfil AND l.state IN ('approved','preparing','in_transit','on_loan','return_in_transit','received','reshelved'))))"""
OVERLAP = """EXISTS (SELECT FROM physical_request_lines other WHERE other.id<>l.id
    AND other.unit_id=l.unit_id AND other.state NOT IN ('cancelled','rejected','reshelved')
    AND other.starts_at<coalesce(l.allocation_end,l.return_at)
    AND coalesce(other.allocation_end,other.return_at)>l.starts_at)"""


@router.get("")
@operation_policy("relationship_scoped")
def queue(
    connection: Database,
    scope: Literal["mine", "staff"] = "mine",
    state: State | None = None,
    q: str = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    sort: Literal["id", "request_id", "title", "state", "starts_at", "due_at"] = "id",
    descending: bool = True,
):
    c = connection
    actor(c)
    if (
        scope == "staff"
        and not c.execute("""SELECT EXISTS (SELECT FROM space_site_grants g WHERE
        g.permission_code IN ('physical_requests.manage','physical_requests.approve','physical_requests.view_all','physical_requests.fulfil')
        AND space_site_access(g.site_id,g.permission_code)) AS ok""").fetchone()["ok"]
    ):
        fail(403, "request_access")
    own = "mine" if scope == "mine" else "staff"
    acl = visibility_ctes(
        candidate_resource="aggregations",
        ordinary_access=True,
        fulfil_items=True,
    )
    order = (
        ("a.title" if sort == "title" else "l." + sort)
        + (" DESC" if descending else " ASC")
        + ",l.id"
    )
    query = (
        """WITH RECURSIVE candidate_ids AS (SELECT DISTINCT l.aggregation_id AS id FROM physical_request_lines l
        JOIN aggregations a ON a.id=l.aggregation_id WHERE (%(state)s::text IS NULL OR l.state=%(state)s)
        AND (a.title ILIKE %(q)s OR a.aggregation_number ILIKE %(q)s)), """
        + acl
        + ", "
        + STAFF_SCOPE
        + """
        , scoped AS MATERIALIZED (SELECT l.id,current_user_id() IN (h.requester_id,l.recipient_id) AS mine, """
        + STAFF
        + """ AS staff FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
         JOIN authorized_aggregations v ON v.id=l.aggregation_id
         WHERE (%(state)s::text IS NULL OR l.state=%(state)s)),
         visible AS MATERIALIZED (SELECT id FROM scoped WHERE """
        + own
        + """)
        SELECT EXISTS (SELECT FROM space_sites WHERE publication='published') AS has_published_site,
            (SELECT count(*) FROM scoped WHERE mine) AS mine_count,
            (SELECT count(*) FROM scoped WHERE staff) AS staff_count,
            (SELECT count(*) FROM visible) AS total,coalesce((SELECT jsonb_agg(to_jsonb(page)) FROM (
            SELECT l.id,l.request_id,l.state,l.starts_at,l.ends_at,l.due_at,(l.due_at<now() AND l.received_at IS NULL) AS overdue,a.aggregation_number,a.title FROM visible v
            JOIN physical_request_lines l USING(id) JOIN aggregations a ON a.id=l.aggregation_id
            ORDER BY """
        + order
        + """ LIMIT %(limit)s OFFSET %(offset)s) page),'[]') AS items"""
    )
    return c.execute(
        query, dict(state=state, q=pattern(q), limit=limit, offset=offset)
    ).fetchone()


def line_detail(c, key):
    if not can_read(c, key):
        unavailable()
    row = c.execute(
        """SELECT l.*,h.requester_id,a.aggregation_number,a.title,
        requester.name AS requester,recipient.name AS recipient,manager.name AS manager,approver.name AS approver,
        physical_request_people_allowed(h.requester_id,l.recipient_id,l.aggregation_id) AS participants_eligible,
        st.loan_days,live.unit_id IS NOT NULL AS eligible,live.current_id>0 AS in_storage,
        live.site_id IS DISTINCT FROM l.site_id AS site_changed,"""
        + OVERLAP
        + """ AS competing,
        current_user_id()=h.requester_id AS own,space_site_access(l.site_id,'physical_requests.manage') AS manage,
        space_site_access(l.site_id,'physical_requests.approve') AS decide,
        user_has_governance_clearance(current_user_id(),a.security_level_id) AS governance
        FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
        JOIN aggregations a ON a.id=l.aggregation_id JOIN space_sites st ON st.id=l.site_id
        JOIN users requester ON requester.id=h.requester_id JOIN users recipient ON recipient.id=l.recipient_id
        LEFT JOIN users manager ON manager.id=l.manager_id LEFT JOIN users approver ON approver.id=l.approver_id
        LEFT JOIN LATERAL physical_request_binding(l.aggregation_id) live ON true WHERE l.id=%s""",
        (key,),
    ).fetchone()
    extra = c.execute(
        """SELECT physical_loan_worker(current_user_id(),l.site_id,l.aggregation_id)
            AND physical_loan_worker(current_user_id(),l.site_id,l.unit_id) AS can_fulfil,
            l.due_at<now() AND l.received_at IS NULL AS overdue, CASE WHEN cs.received_at IS NULL THEN cust.name END AS custodian,
            CASE WHEN cs.received_at IS NULL THEN cs.taken_to END AS taken_to,
            physical_visible_address(cs.last_space_id) AS last_address,
            physical_visible_address(loc.assigned_id) AS home_address,
            CASE WHEN physical_readable_space(loc.assigned_id) IS NOT NULL THEN loc.assigned_id END AS home_id,
            CASE WHEN physical_readable_space(loc.assigned_id) IS NOT NULL THEN b.id END AS home_box_id,
            CASE WHEN physical_readable_space(loc.assigned_id) IS NOT NULL THEN b.code END AS home_box,
            CASE WHEN user_can_view_aggregation(current_user_id(),unit.id) THEN unit.aggregation_number END AS unit_code
            FROM physical_request_lines l JOIN aggregations unit ON unit.id=l.unit_id
            LEFT JOIN physical_custody cs ON cs.line_id=l.id LEFT JOIN users cust ON cust.id=cs.custodian_id
            CROSS JOIN LATERAL physical_location_ids(l.unit_id) loc LEFT JOIN aggregations src ON src.id=loc.assigned_source
            LEFT JOIN physical_boxes b ON b.id=src.assigned_box_id WHERE l.id=%s""",
        (key,),
    ).fetchone()
    row.update(extra)
    row.pop("unit_id")
    return row


@router.get("/lines/{key}")
@operation_policy("relationship_scoped")
def detail(key: int, connection: Database):
    return line_detail(connection, key)


def staff(c, site, priv):
    if not c.execute("SELECT space_site_access(%s,%s) AS ok", (site, priv)).fetchone()[
        "ok"
    ]:
        fail(403, "request_access")


def update_line(c, line, action, reason, **fields):
    set_action(c, action)
    fields.update(action=action, reason=reason)
    setters = ",".join(f"{name}=%({name})s" for name in fields)
    c.execute(
        f"UPDATE physical_request_lines SET {setters},version=version+1,updated_at=clock_timestamp() WHERE id=%(id)s",
        {**fields, "id": line["id"]},
    )


@router.post("/lines/{key}/decisions")
@operation_policy("relationship_scoped")
def decide(key: int, p: Decision, connection: Transaction):
    c = connection
    me = actor(c)["id"]
    acquire_continuity_shared_lock(c)
    if not can_read(c, key):
        unavailable()
    cmd = SpaceCommand(
        c,
        p.command_id,
        "physical_request_decision",
        dict(line=key, **p.model_dump(mode="json")),
    )
    if cmd.previous:
        if not can_read(c, cmd.previous["id"]):
            unavailable()
        return cmd.previous
    c.execute("SELECT id FROM physical_request_lines WHERE id=%s FOR UPDATE", (key,))
    line = line_detail(c, key)
    action, state = p.action, line["state"]
    if line["version"] != p.version:
        fail(412, "request_changed")
    if (
        state
        in (
            "cancelled",
            "rejected",
            "in_transit",
            "on_loan",
            "return_in_transit",
            "received",
            "reshelved",
        )
        or state == "preparing"
        and action not in ("amend", "cancel")
    ):
        fail(409, "request_step")
    if action in ("accept", "amend") or (action == "cancel" and line["own"]):
        if not line["own"]:
            fail(403, "request_access")
    else:
        staff(
            c,
            line["site_id"],
            (
                APPROVE
                if state == "awaiting_approval" and action in ("approve", "reject")
                else MANAGE
            ),
        )
    allowed = {
        "review": ["submitted"],
        "queue": ["under_review"],
        "propose": ["under_review"],
        "accept": ["under_review"],
        "refer": ["under_review"],
        "approve": ["under_review", "awaiting_approval"],
        "reject": ["under_review", "awaiting_approval"],
    }
    if action in allowed and state not in allowed[action]:
        fail(409, "request_step")
    if (
        p.window
        and action not in ("propose", "amend")
        or p.approved_deadline
        and action != "approve"
        or (p.aggregation_id or p.recipient_id)
        and action != "amend"
    ):
        fail(422, "request_step")
    fields = {}
    if action not in ("cancel", "reject"):
        item = p.aggregation_id or line["aggregation_id"]
        recipient = p.recipient_id or line["recipient_id"]
        check_people(c, line["requester_id"], recipient, item)
        live = binding(c, item)
        if action != "amend" and live["site_id"] != line["site_id"]:
            # Staff must have authority at both Sites before they take over review.
            staff(
                c, live["site_id"], APPROVE if state == "awaiting_approval" else MANAGE
            )
        fields.update(unit_id=live["unit_id"], site_id=live["site_id"])
    clear_offer = dict(proposed_start=None, proposed_end=None, proposed_return=None)
    clear_approval = dict(
        approved_deadline=None,
        approved_days=None,
        allocation_end=None,
        approver_id=None,
        self_approval=False,
    )
    result_id = key
    if action == "review":
        fields.update(state="under_review", manager_id=me)
    elif action == "queue":
        fields.update(manager_id=me)
    elif action == "propose":
        if not p.window:
            fail(422, "request_invalid_dates")
        fields.update(
            proposed_start=p.window.starts_at,
            proposed_end=p.window.ends_at,
            proposed_return=p.window.return_at,
            manager_id=me,
        )
    elif action == "accept":
        if not line["proposed_start"]:
            fail(409, "request_step")
        fields.update(
            starts_at=line["proposed_start"],
            ends_at=line["proposed_end"],
            return_at=line["proposed_return"],
            **clear_offer,
        )
    elif action == "refer":
        if line["proposed_start"]:
            fail(409, "request_accept_first")
        fields.update(state="awaiting_approval", referred=True, manager_id=me)
    elif action == "approve":
        if line["proposed_start"] or (
            line["referred"] and state != "awaiting_approval"
        ):
            fail(
                409,
                (
                    "request_accept_first"
                    if line["proposed_start"]
                    else "request_refer_first"
                ),
            )
        if line["own"] and not line["governance"]:
            fail(403, "request_self")
        if not live["current_id"] or live["current_id"] < 0:
            fail(409, "request_item_unavailable")
        if p.approved_deadline and p.approved_deadline <= line["ends_at"]:
            fail(422, "request_invalid_dates")
        end = p.approved_deadline or line["ends_at"] + timedelta(days=live["loan_days"])
        fields.update(
            state="approved",
            approver_id=me,
            self_approval=line["own"],
            approved_deadline=p.approved_deadline,
            approved_days=None if p.approved_deadline else live["loan_days"],
            allocation_end=end,
        )
    elif action in ("reject", "cancel"):
        fields.update(
            state="rejected" if action == "reject" else "cancelled",
            **clear_offer,
            **clear_approval,
        )
        if action == "reject":
            fields["approver_id"] = me
    elif action == "amend":
        if not any((p.window, p.recipient_id, p.aggregation_id)):
            fail(422, "request_step")
        window = p.window or Window.model_validate(
            {k: line[k] for k in ("starts_at", "ends_at", "return_at")}
        )
        if item != line["aggregation_id"]:
            if (
                c.execute(
                    """SELECT FROM physical_request_lines WHERE request_id=%s
                AND aggregation_id=%s AND state NOT IN ('cancelled','rejected')""",
                    (line["request_id"], item),
                ).fetchone()
                is not None
            ):
                fail(409, "request_duplicate")
            update_line(
                c,
                line,
                "cancel",
                p.reason,
                state="cancelled",
                **clear_offer,
                **clear_approval,
            )
            result_id = add_line(
                c,
                line["request_id"],
                me,
                item,
                recipient,
                window,
                line["purpose"],
                line["instructions"],
                p.reason,
                line["referred"],
            )
        else:
            fields.update(
                state="submitted",
                manager_id=None,
                recipient_id=recipient,
                **window.model_dump(),
                **clear_offer,
                **clear_approval,
            )
    if result_id == key:
        try:
            update_line(c, line, action, p.reason, **fields)
        except ExclusionViolation:
            fail(409, "request_overlap")
    result = dict(id=result_id)
    cmd.finish(result)
    return result
