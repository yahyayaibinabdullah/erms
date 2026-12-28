"""Submit physical requests and decide each item before dispatch."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection
from psycopg.errors import CheckViolation, ExclusionViolation
from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from .continuity_lock import acquire_continuity_shared_lock
from .dashboard_visibility import RECIPIENT_AUTHORITY_CTES, visibility_ctes
from .database import get_consistent_connection
from .operation_policy import operation_policy
from .physical_request_transactions import execute_command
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
    "request_dates",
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
    "awaiting_acknowledgement",
    "delivery_disputed",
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


def serialize_window(row):
    """Use the same UTC precision for database rows and JSON page entries."""
    for name in (
        "starts_at", "ends_at", "return_at", "dispatched_at",
        "proposed_start", "proposed_end", "proposed_return",
    ):
        value = row.get(name)
        if value is not None:
            if isinstance(value, str):
                value = datetime.fromisoformat(value)
            row[name] = value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return row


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
    reason: NonBlank | None = None
    window: Window | None = None
    recipient_id: Positive | None = None
    aggregation_id: Positive | None = None
    approved_deadline: AwareDatetime | None = None
    referred_to_id: Positive | None = None
    referral_site_id: Positive | None = None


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
    try:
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
    except CheckViolation as exc:
        if exc.diag.constraint_name == "physical_request_submit_window":
            fail(422, "req_submission_window")
        raise


@router.post("", status_code=201)
@operation_policy("relationship_scoped")
def submit(p: Submit):
    return execute_command(submit_in_transaction, p)


def submit_in_transaction(p: Submit, connection: Connection):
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


# A proposal can remain in the history after a return starts.
EXTENSION_PENDING = "l.requested_extension IS NOT NULL AND l.state IN ('on_loan','in_transit')"
STAFF_SCOPE = """staff_sites AS MATERIALIZED (
    SELECT DISTINCT site_id,permission_code FROM space_site_grants g
    JOIN effective_roles r ON r.id=g.role_id JOIN effective_privileges p ON p.code=g.permission_code
    WHERE g.permission_code IN ('physical_requests.manage','physical_requests.view_all','physical_requests.approve','physical_requests.fulfil'))"""
STAFF = """EXISTS (SELECT FROM staff_sites s WHERE s.site_id=l.site_id AND
             (s.permission_code<>'physical_requests.approve' OR (l.referred AND
                 (l.referral IS NULL OR l.referral->'people' @> jsonb_build_array(jsonb_build_object('id',current_user_id()))))) AND (s.permission_code<>'physical_requests.fulfil' OR (v.can_fulfil AND l.state IN ('approved','preparing','in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received','reshelved'))))"""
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
    sort_value = "a.title" if sort == "title" else "l." + sort
    if sort == "due_at":
        # Sort the visible return dates. A duration has no date until dispatch.
        sort_value = """COALESCE(l.due_at, l.approved_deadline,
            CASE WHEN l.state IN ('submitted','under_review','awaiting_approval')
                 THEN l.return_at END)"""
    order = sort_value + (" DESC" if descending else " ASC") + " NULLS LAST,l.id"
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
            SELECT l.id,l.request_id,l.state,l.starts_at,l.ends_at,l.return_at,
                   l.approved_deadline,l.approved_days,l.due_at,
                   (l.due_at<now() AND l.received_at IS NULL) AS overdue,
                   a.aggregation_number,a.title FROM visible v
            JOIN physical_request_lines l USING(id) JOIN aggregations a ON a.id=l.aggregation_id
            ORDER BY """
        + order
        + """ LIMIT %(limit)s OFFSET %(offset)s) page),'[]') AS items"""
    )
    page = c.execute(
        query, dict(state=state, q=pattern(q), limit=limit, offset=offset)
    ).fetchone()
    for row in page["items"]:
        serialize_window(row)
    return page


@router.get("/lines/{key}/approvers")
@operation_policy("relationship_scoped")
def approvers(
    key: int,
    connection: Database,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=50),
):
    c = connection
    actor(c)
    if not can_read(c, key):
        unavailable()
    line = c.execute(
        """SELECT l.site_id,l.state,l.proposed_start,l.aggregation_id,h.requester_id,
        live.site_id AS destination,l.version FROM physical_request_lines l
        JOIN physical_requests h ON h.id=l.request_id
        LEFT JOIN LATERAL physical_request_binding(l.aggregation_id) live ON true
        WHERE l.id=%s""",
        (key,),
    ).fetchone()
    if not line:
        unavailable()
    staff(c, line["site_id"], MANAGE)
    if line["state"] != "under_review" or line["proposed_start"]:
        fail(409, "request_step")
    if not line["destination"]:
        fail(409, "request_item_unavailable")
    if line["site_id"] != line["destination"]:
        staff(c, line["destination"], MANAGE)
    return c.execute(
        """WITH candidates AS MATERIALIZED (
        SELECT * FROM physical_request_approvers(%(destination)s,%(aggregation_id)s,%(requester_id)s)
    )
    SELECT s.name AS site_name,s.id AS site_id,%(version)s::int AS version,
        (SELECT count(*) FROM candidates) AS total,
        coalesce((SELECT jsonb_agg(page) FROM (
            SELECT p.id,u.name,r.name AS role FROM candidates p
            JOIN users u ON u.id=p.id JOIN roles r ON r.id=p.role_id
            ORDER BY u.name,p.id LIMIT %(limit)s OFFSET %(offset)s
        ) page),'[]') AS items
    FROM spaces s WHERE s.id=%(destination)s""",
        dict(**line, limit=limit, offset=offset),
    ).fetchone()


def line_detail(c, key, referral_offset=0):
    if not can_read(c, key):
        unavailable()
    return detail_rows(c, [key], referral_offset)[0]


def outstanding_links(c, ids):
    """Read only the earlier lines that the caller can open."""
    if not ids:
        return {}
    from .physical_request_groups import visible

    scope = visible(
        c,
        "mine",
        "SELECT id,aggregation_id FROM physical_request_lines WHERE id=ANY(%(ids)s::bigint[])",
    )
    return {
        r["id"]: r
        for r in c.execute(
            scope + """SELECT s.id,s.request_id,l.state
            FROM scoped s JOIN physical_request_lines l ON l.id=s.id
            WHERE s.mine OR s.staff""",
            dict(ids=sorted(ids)),
        ).fetchall()
    }


# The database supplies each account ID. Check each person only against the
# items on this page. Keep the caller, requester and recipient independent.
_PAGE_ACCESS = visibility_ctes(
    candidate_resource="aggregations", ordinary_access=True, shared_authority=True,
    request_items=True, fulfil_items=True, restrict_grant_sources=True,
).replace("current_user_id()", "role_group.member_id")

# Filter the lines before the lateral lookup. A state test on the outer
# join alone can leave a scan of all active loans for each delivered item.
_DETAIL_SCOPE = f"""WITH request_page AS MATERIALIZED (
    SELECT l.id,l.aggregation_id,l.unit_id,l.site_id,l.state,l.starts_at,
           h.requester_id,l.recipient_id,cs.last_space_id
    FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
    LEFT JOIN physical_custody cs ON cs.line_id=l.id
    WHERE l.id=ANY(%(keys)s::bigint[])
), bindings AS MATERIALIZED (
    SELECT k.aggregation_id,b.unit_id,b.current_id,b.site_id
    FROM (SELECT DISTINCT aggregation_id FROM request_page) k
    CROSS JOIN LATERAL physical_request_binding(k.aggregation_id) b
), booking_lines AS MATERIALIZED (
    SELECT p.id,b.unit_id,b.current_id,p.starts_at
    FROM request_page p JOIN bindings b USING(aggregation_id)
    WHERE p.state IN ('submitted','under_review','awaiting_approval','approved','preparing')
      AND b.current_id=-3
), earlier_loans AS MATERIALIZED (
    SELECT p.id,loan.line_id,loan.can_book
    FROM booking_lines p CROSS JOIN LATERAL (
        SELECT * FROM physical_request_outstanding(p.unit_id,p.current_id,p.starts_at) OFFSET 0
    ) loan
), page_people AS MATERIALIZED (
    SELECT requester_id AS member_id,aggregation_id AS id FROM request_page
    UNION SELECT recipient_id,aggregation_id FROM request_page
    UNION SELECT current_user_id(),aggregation_id FROM request_page
    UNION SELECT current_user_id(),unit_id FROM request_page
), page_grants AS MATERIALIZED (
    SELECT role_group.member_id,v.*
    FROM (SELECT DISTINCT member_id FROM page_people) role_group
    CROSS JOIN LATERAL (
        WITH RECURSIVE candidate_ids AS MATERIALIZED (
            SELECT id FROM page_people WHERE member_id=role_group.member_id
        ), {RECIPIENT_AUTHORITY_CTES}, {_PAGE_ACCESS}
        SELECT id,can_request,can_fulfil FROM authorized_aggregations
    ) v
), page_sites AS MATERIALIZED (
    SELECT site_id,space_site_access(site_id,'physical_requests.manage') AS manage,
           space_site_access(site_id,'physical_requests.approve') AS approve,
           space_site_access(site_id,'physical_requests.fulfil') AS fulfil
    FROM (SELECT DISTINCT site_id FROM request_page) s
), page_levels AS MATERIALIZED (
    SELECT security_level_id,user_has_governance_clearance(current_user_id(),security_level_id) AS governance
    FROM (SELECT DISTINCT a.security_level_id FROM request_page p JOIN aggregations a ON a.id=p.aggregation_id) levels
), unit_locations AS MATERIALIZED (
    SELECT k.unit_id,loc.* FROM (SELECT DISTINCT unit_id FROM request_page) k
    CROSS JOIN LATERAL physical_location_ids(k.unit_id) loc
), page_places AS MATERIALIZED (
    SELECT assigned_id AS id FROM unit_locations UNION SELECT current_id FROM unit_locations
    UNION SELECT last_space_id FROM request_page
), readable_sites AS MATERIALIZED (
    SELECT id FROM space_sites WHERE id IN (
        SELECT site_id FROM spaces WHERE id IN (SELECT id FROM page_places)
    ) AND physical_site_readable(id)
), page_addresses AS MATERIALIZED (
    SELECT s.id,physical_location_address(s.id) AS address FROM spaces s
    JOIN page_places p ON p.id=s.id
    WHERE s.id IN (-2,-3) OR s.site_id IN (SELECT id FROM readable_sites)
)
"""


def detail_rows(c, keys, referral_offset=0):
    """Read one page. The caller must first check access to all these lines."""
    rows = c.execute(
        _DETAIL_SCOPE + """SELECT l.id,l.request_id,l.aggregation_id,l.unit_id,l.site_id,l.recipient_id,
        l.manager_id,l.approver_id,l.worker_id,l.purpose,l.instructions,l.starts_at,l.ends_at,l.return_at,
        l.proposed_start,l.proposed_end,l.proposed_return,l.approved_days,l.approved_deadline,l.allocation_end,
        l.referred,l.referred_to_id,l.referral-'people' AS referral,l.decision_by_id,l.self_approval,
        l.state,l.version,l.action,l.reason,l.updated_at,l.dispatched_at,l.due_at,l.received_at,
        l.sender_id,l.handed_to_id,l.received_by_id,l.condition_on_return,l.discrepancies,l.next_action,
        l.recalled_at,l.requested_extension,l.reminder_days,l.overdue_days,l.escalation_days,l.observed_at,
        h.requester_id,a.aggregation_number,a.title,site.name AS site_name,
        decision.name AS decided_by,referrer.name AS referred_by,
        jsonb_array_length(l.referral->'people') AS referral_count,
        coalesce((SELECT jsonb_agg(page.person) FROM (
            SELECT person FROM jsonb_array_elements(l.referral->'people') WITH ORDINALITY AS members(person,n)
            ORDER BY n LIMIT 25 OFFSET %(referral_offset)s) page),'[]') AS referral_page,
        requester.name AS requester,recipient.name AS recipient,manager.name AS manager,approver.name AS approver,
        requester.status='active' AND requester.account_type='person'
            AND recipient.status='active' AND recipient.account_type='person'
            AND coalesce(origin.can_request,false) AND destination.id IS NOT NULL AS participants_eligible,
        st.loan_days,live.unit_id IS NOT NULL AS eligible,live.current_id>0 AS in_storage,
        coalesce(prior.can_book,false) AS can_book_ahead,prior.line_id AS outstanding_id,
        live.site_id IS DISTINCT FROM l.site_id AS site_changed,"""
        + OVERLAP
        + """ AS competing,
        current_user_id()=h.requester_id AS own,rights.manage,
        rights.approve AND
            (l.referral IS NULL OR l.referral->'people' @> jsonb_build_array(jsonb_build_object('id',current_user_id()))) AS decide,
        levels.governance,current_user_id()=l.recipient_id AS is_recipient,
        rights.fulfil AND coalesce(item_access.can_fulfil AND unit_access.can_fulfil,false) AS can_fulfil,
        l.due_at<now() AND l.received_at IS NULL AS overdue, CASE WHEN cs.received_at IS NULL THEN cust.name END AS custodian,
        CASE WHEN cs.received_at IS NULL THEN cs.taken_to END AS taken_to,
        last_place.address AS last_address,home.address AS home_address,home.id AS home_id,
        CASE WHEN home.id IS NOT NULL THEN b.id END AS home_box_id,
        CASE WHEN home.id IS NOT NULL THEN b.code END AS home_box,
        CASE WHEN unit_access.id IS NOT NULL THEN unit.aggregation_number END AS unit_code,
        pick.address AS pick_address,CASE WHEN pick.id IS NOT NULL THEN pack.code END AS pick_box
        FROM request_page h JOIN physical_request_lines l ON l.id=h.id
        JOIN page_sites rights ON rights.site_id=l.site_id
        LEFT JOIN page_grants origin ON origin.member_id=h.requester_id AND origin.id=l.aggregation_id
        LEFT JOIN page_grants destination ON destination.member_id=l.recipient_id AND destination.id=l.aggregation_id
        LEFT JOIN page_grants item_access ON item_access.member_id=current_user_id() AND item_access.id=l.aggregation_id
        LEFT JOIN page_grants unit_access ON unit_access.member_id=current_user_id() AND unit_access.id=l.unit_id
        JOIN aggregations a ON a.id=l.aggregation_id JOIN space_sites st ON st.id=l.site_id
        JOIN spaces site ON site.id=l.site_id
        LEFT JOIN users decision ON decision.id=l.decision_by_id
        LEFT JOIN users referrer ON referrer.id=(l.referral->>'by_id')::bigint
        JOIN users requester ON requester.id=h.requester_id JOIN users recipient ON recipient.id=l.recipient_id
        LEFT JOIN users manager ON manager.id=l.manager_id LEFT JOIN users approver ON approver.id=l.approver_id
        JOIN page_levels levels ON levels.security_level_id=a.security_level_id
        LEFT JOIN bindings live ON live.aggregation_id=l.aggregation_id
        LEFT JOIN earlier_loans prior ON prior.id=l.id
        JOIN aggregations unit ON unit.id=l.unit_id
        LEFT JOIN physical_custody cs ON cs.line_id=l.id LEFT JOIN users cust ON cust.id=cs.custodian_id
        JOIN unit_locations loc ON loc.unit_id=l.unit_id
        LEFT JOIN page_addresses last_place ON last_place.id=cs.last_space_id
        LEFT JOIN page_addresses home ON home.id=loc.assigned_id
        LEFT JOIN page_addresses pick ON pick.id=loc.current_id
        LEFT JOIN aggregations src ON src.id=loc.assigned_source
        LEFT JOIN physical_boxes b ON b.id=src.assigned_box_id
        LEFT JOIN aggregations current_unit ON current_unit.id=loc.current_source
        LEFT JOIN physical_boxes pack ON pack.id=current_unit.current_box_id
        ORDER BY array_position(%(keys)s::bigint[],l.id)""",
        dict(referral_offset=referral_offset, keys=keys),
    ).fetchall()
    links = outstanding_links(
        c, {r["outstanding_id"] for r in rows if r["outstanding_id"]}
    )
    for row in rows:
        earlier = row.pop("outstanding_id")
        row["awaiting_reshelving"] = earlier is not None
        row["outstanding"] = links.get(earlier)
        if row["referral"]:
            row["referral"]["people"] = row.pop("referral_page")
        else:
            row.pop("referral_page")
            if row["state"] == "awaiting_approval":
                # Old items have no list of addressees. Keep their original decision rules.
                row["referred_by"] = row["manager"]
                row["referral"] = dict(
                    at=row["updated_at"], reason=row["reason"], people=[]
                )
        row.pop("unit_id")
    return rows


@router.get("/lines/{key}")
@operation_policy("relationship_scoped")
def detail(key: int, connection: Database, referral_offset: int = Query(0, ge=0)):
    return serialize_window(line_detail(connection, key, referral_offset))


def staff(c, site, priv):
    if not c.execute("SELECT space_site_access(%s,%s) AS ok", (site, priv)).fetchone()[
        "ok"
    ]:
        fail(403, "request_access")


def update_line(c, line, action, reason, *, confirmed_at=None, **fields):
    set_action(c, action)
    fields.update(action=action, reason=reason)
    setters = ",".join(f"{name}=%({name})s" for name in fields)
    c.execute(
        f"UPDATE physical_request_lines SET {setters},version=version+1,updated_at=coalesce(%(confirmed_at)s,clock_timestamp()) WHERE id=%(id)s",
        {**fields, "id": line["id"], "confirmed_at": confirmed_at},
    )


@router.post("/lines/{key}/decisions")
@operation_policy("relationship_scoped")
def decide(key: int, p: Decision):
    return execute_command(decide_in_transaction, key, p)


def decide_in_transaction(key: int, p: Decision, connection: Connection):
    c = connection
    me = actor(c)["id"]
    acquire_continuity_shared_lock(c)
    if not can_read(c, key):
        unavailable()
    cmd = SpaceCommand(
        c,
        p.command_id,
        "physical_request_decision",
        dict(
            line=key,
            **p.model_dump(
                mode="json",
                exclude={
                    name
                    for name in ("referred_to_id", "referral_site_id")
                    if getattr(p, name) is None
                },
            ),
        ),
    )
    if cmd.previous:
        if not can_read(c, cmd.previous["id"]):
            unavailable()
        return cmd.previous
    c.execute("SELECT id FROM physical_request_lines WHERE id=%s FOR UPDATE", (key,))
    result = dict(id=apply_decision(c, line_detail(c, key), p, me))
    cmd.finish(result)
    return result


def schedule_reason(c, rows):
    """Use a single cause only when it applies to every selected line."""
    from .physical_loans import handling_time

    if any(not row["can_fulfil"] for row in rows):
        fail(403, "request_access")
    if any(row["site_changed"] for row in rows):
        fail(409, "request_item_unavailable")
    now = handling_time(c)
    causes = set()
    for row in rows:
        if row["approved_deadline"] and row["approved_deadline"] <= now:
            causes.add("The return deadline passed before dispatch.")
        elif row["ends_at"] < now:
            causes.add("The delivery window ended before dispatch.")
        else:
            fail(422, "value_required")
    if len(causes) != 1:
        fail(422, "value_required")
    return causes.pop()


def apply_decision(c, line, p, me):
    key = line["id"]
    action, state = p.action, line["state"]
    if line["version"] != p.version:
        fail(412, "request_changed")
    if (
        state
        in (
            "cancelled",
            "rejected",
            "in_transit",
            "awaiting_acknowledgement",
            "delivery_disputed",
            "on_loan",
            "return_in_transit",
            "received",
            "reshelved",
        )
        or state == "preparing"
        and action not in ("amend", "cancel", "request_dates")
    ):
        fail(409, "request_step")
    if action in ("accept", "amend") or (action == "cancel" and line["own"]):
        if not line["own"]:
            fail(403, "request_access")
    elif action == "request_dates":
        if not line["can_fulfil"]:
            fail(403, "request_access")
        if line["site_changed"]:
            fail(409, "request_item_unavailable")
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
    if (
        state == "awaiting_approval"
        and action in ("approve", "reject")
        and not line["decide"]
    ):
        fail(403, "request_access")
    if (p.referred_to_id or p.referral_site_id) and action != "refer":
        fail(422, "request_step")
    allowed = {
        "review": ["submitted"],
        "request_dates": ["approved", "preparing"],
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
        and action not in ("propose", "amend", "request_dates")
        or p.approved_deadline
        and action != "approve"
        or (p.aggregation_id or p.recipient_id)
        and action != "amend"
    ):
        fail(422, "request_step")
    if not p.reason and (
        action == "reject"
        or (action == "cancel" and not line["own"])
        or (action == "amend" and state in ("approved", "preparing"))
    ):
        fail(422, "value_required")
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
    elif action == "request_dates":
        if not p.reason:
            p = p.model_copy(update={"reason": schedule_reason(c, [line])})
        now = c.execute("SELECT clock_timestamp() AS moment").fetchone()["moment"]
        if not p.window or not now < p.window.starts_at < p.window.ends_at:
            fail(422, "req_pick_future")
        if (
            not line["in_storage"]
            or not c.execute(
                "SELECT unit_id=%s AS same FROM physical_request_lines WHERE id=%s",
                (live["unit_id"], key),
            ).fetchone()["same"]
        ):
            fail(409, "request_item_unavailable")
        fields.update(
            state="under_review",
            worker_id=me,
            proposed_start=p.window.starts_at,
            proposed_end=p.window.ends_at,
            proposed_return=p.window.return_at,
            **clear_approval,
        )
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
        if line["action"] == "request_dates" or not line["proposed_start"]:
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
        if p.referral_site_id and p.referral_site_id != live["site_id"]:
            fail(412, "request_changed")
        fields.update(
            state="awaiting_approval",
            referred=True,
            manager_id=me,
            referred_to_id=p.referred_to_id,
        )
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
        if (live["current_id"] or 0) < 1 and not line["can_book_ahead"]:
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
                p.reason or line["purpose"],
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
            direct = action == "request_dates" and line["manage"]
            if action == "request_dates":
                # Only the final step sends a notice for a combined proposal.
                c.execute(
                    "SELECT set_config('app.physical_request_direct_proposal',%s,true)",
                    ("on" if direct else "off",),
                )
            update_line(c, line, action, p.reason, **fields)
            if direct:
                update_line(c, line, "propose", None, manager_id=me)
        except CheckViolation as exc:
            if exc.diag.message_primary == "Item unavailable for approval":
                fail(409, "request_item_unavailable")
            if exc.diag.message_primary == "Invalid date request":
                fail(422, "request_invalid_dates")
            if (
                action == "refer"
                and exc.diag.message_primary == "No eligible approval destination"
            ):
                fail(409, "req_route_changed")
            raise
        except ExclusionViolation:
            fail(409, "request_overlap")
    return result_id
