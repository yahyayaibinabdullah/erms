"""Group visible physical request items. Keep each decision and custody record separate."""

from contextlib import contextmanager
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from psycopg import Connection
from pydantic import AwareDatetime, Field

from . import physical_requests as req
from . import physical_picklist
from . import physical_loans as loans
from .operation_policy import operation_policy
from .physical_request_transactions import execute_command
from .schemas import ApiModel

router = APIRouter(
    prefix="/api/v1/physical-requests/groups", tags=["physical requests"]
)
Scope = Literal["mine", "staff"]


def visible(c, scope, candidates, match=None, *, include_units=False, restrict_grant_sources=False):
    req.actor(c)
    if (
        scope == "staff"
        and not c.execute("""SELECT EXISTS (SELECT FROM space_site_grants g WHERE
        g.permission_code IN ('physical_requests.manage','physical_requests.approve','physical_requests.view_all','physical_requests.fulfil')
        AND space_site_access(g.site_id,g.permission_code)) AS ok""").fetchone()["ok"]
    ):
        req.fail(403, "request_access")
    acl = req.visibility_ctes(
        candidate_resource="aggregations", ordinary_access=True, fulfil_items=True,
        restrict_grant_sources=restrict_grant_sources,
    )
    hits = f"hits AS MATERIALIZED ({match})," if match else ""
    units = " UNION SELECT unit_id FROM candidates" if include_units else ""
    return f"""WITH RECURSIVE {hits} candidates AS MATERIALIZED ({candidates}),
      candidate_ids AS (SELECT DISTINCT aggregation_id AS id FROM candidates{units}),
      {acl}, {req.STAFF_SCOPE},
      scoped AS MATERIALIZED (
        SELECT l.id,l.request_id,current_user_id() IN (h.requester_id,l.recipient_id) AS mine,
               {req.STAFF} AS staff
        FROM candidates k JOIN physical_request_lines l ON l.id=k.id
        JOIN physical_requests h ON h.id=l.request_id
        JOIN authorized_aggregations v ON v.id=l.aggregation_id
      )"""


@router.get("")
@operation_policy("relationship_scoped")
def groups(
    connection: req.Database,
    scope: Scope = "mine",
    state: req.State | None = None,
    extension_pending: bool = False,
    q: str = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    sort: Literal["id", "request_id", "title", "state", "starts_at", "due_at"] = "id",
    descending: bool = True,
):
    """Match visible lines. Use all visible siblings to describe each matching request."""
    c = connection
    order = {
        "title": "purpose",
        "state": "state",
        "starts_at": "starts_at",
        "due_at": "return_sort",
    }.get(sort, "request_id")
    order += (" DESC" if descending else " ASC") + " NULLS LAST,request_id"
    # A matching line must pass the same scope test as each sibling in its summary.
    match = f"""SELECT l.id,l.request_id FROM physical_request_lines l
        JOIN aggregations a ON a.id=l.aggregation_id JOIN users u ON u.id=l.recipient_id
        WHERE (%(state)s::text IS NULL OR l.state=%(state)s)
        AND (NOT %(extension_pending)s OR ({req.EXTENSION_PENDING}))
        AND (a.title ILIKE %(q)s OR a.aggregation_number ILIKE %(q)s OR u.name ILIKE %(q)s
             OR l.purpose ILIKE %(q)s OR l.request_id::text=%(number)s)"""
    if not q.strip() and not state:
        match = "SELECT l.id,l.request_id FROM physical_request_lines l"
        if extension_pending:
            match += " WHERE " + req.EXTENSION_PENDING
    sql = visible(
        c,
        scope,
        "SELECT l.id,l.aggregation_id FROM physical_request_lines l WHERE l.request_id IN (SELECT request_id FROM hits)",
        match,
    )
    sql += f""", matches AS MATERIALIZED (
       SELECT s.request_id,bool_or(s.mine) AS mine,bool_or(s.staff) AS staff
       FROM scoped s JOIN hits USING(id)
       GROUP BY s.request_id
    ), page AS MATERIALIZED (
       SELECT l.request_id,min(l.purpose) AS purpose,min(l.state) AS state,min(l.starts_at) AS starts_at,
          min(coalesce(l.due_at,l.approved_deadline,CASE WHEN l.state IN
          ('submitted','under_review','awaiting_approval') THEN l.return_at END)) AS return_sort
       FROM matches m JOIN scoped s USING(request_id) JOIN physical_request_lines l ON l.id=s.id
       WHERE m.{scope} AND s.{scope} GROUP BY l.request_id ORDER BY {order}
       LIMIT %(limit)s OFFSET %(offset)s
    ), members AS MATERIALIZED (
       SELECT l.*,u.name AS recipient FROM page p JOIN scoped s USING(request_id)
       JOIN physical_request_lines l ON l.id=s.id JOIN users u ON u.id=l.recipient_id WHERE s.{scope}
    ), summary AS (
       SELECT l.request_id AS id,l.request_id,min(l.purpose) AS purpose,min(l.state) AS state,
            count(*) FILTER (WHERE {req.EXTENSION_PENDING}) AS extension_count,
            count(*) AS item_count,count(DISTINCT l.purpose)>1 AS multiple_purposes,min(l.recipient) AS recipient,
            bool_or(l.state='approved' AND EXISTS (
                SELECT FROM physical_custody c WHERE c.aggregation_id=l.unit_id AND c.received_at IS NULL
            )) AS awaiting_reshelving,
            count(DISTINCT l.recipient_id)>1 AS multiple_recipients,
            count(DISTINCT (l.starts_at,l.ends_at))>1 AS multiple_windows,
            min(l.starts_at) AS starts_at,max(l.ends_at) AS ends_at,
            count(DISTINCT (CASE WHEN l.state IN ('rejected','cancelled') THEN 'closed'
                 WHEN l.received_at IS NOT NULL THEN 'received' WHEN l.due_at IS NOT NULL THEN 'due'
                 WHEN l.approved_days IS NOT NULL OR l.approved_deadline IS NOT NULL THEN 'approved'
                 ELSE 'proposed' END,coalesce(l.due_at,l.approved_deadline,
                 CASE WHEN l.state IN ('submitted','under_review','awaiting_approval') THEN l.return_at END),
                 l.approved_days))>1 AS multiple_returns,
            min(l.return_at) AS return_at,min(l.due_at) AS due_at,min(l.approved_deadline) AS approved_deadline,
            min(l.approved_days) AS approved_days,bool_or(l.due_at<now() AND l.received_at IS NULL) AS overdue,
            (SELECT jsonb_object_agg(state,n) FROM (SELECT x.state,count(*) n FROM members x
             WHERE x.request_id=l.request_id GROUP BY x.state) counts) AS states,
            min(p.return_sort) AS return_sort
       FROM members l JOIN page p USING(request_id) GROUP BY l.request_id
    )
    SELECT EXISTS (SELECT FROM space_sites WHERE publication='published') AS has_published_site,
      count(*) FILTER(WHERE mine) AS mine_count,count(*) FILTER(WHERE staff) AS staff_count,
      count(*) FILTER(WHERE {scope}) AS total,
      coalesce((SELECT jsonb_agg(summary ORDER BY {order}) FROM summary),'[]') AS items FROM matches"""
    page = c.execute(
        sql,
        dict(
            q=req.pattern(q),
            number=q.strip().removeprefix("#"),
            state=state,
            extension_pending=extension_pending,
            offset=offset,
            limit=limit,
        ),
    ).fetchone()
    for row in page["items"]:
        req.serialize_window(row)
    return page


@router.get("/{key}")
@operation_policy("relationship_scoped")
def members(
    key: int,
    connection: req.Transaction,
    scope: Scope = "mine",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    review_offset: int | None = Query(None, ge=0),
):
    """Page the rows in SQL. Scope the header and the review selection to this user."""
    include_returns = scope == "staff" and review_offset is not None
    sql = visible(
        connection,
        scope,
        "SELECT id,aggregation_id,unit_id FROM physical_request_lines WHERE request_id=%(key)s",
        include_units=review_offset is not None,
        # A new request can have many more items than the statistics show.
        # Limit grant lookups to the resolved sources for this request.
        restrict_grant_sources=True,
    )
    # A return selection needs identity and version only. Read custody on inspection.
    returns = (
        """SELECT coalesce(jsonb_agg(t ORDER BY t.id),'[]') FROM (
           SELECT l.id,l.version,l.state,l.site_id,a.aggregation_number,count(*) OVER () AS selection_total
           FROM visible_lines l JOIN aggregations a ON a.id=l.aggregation_id
           JOIN authorized_aggregations v ON v.id=l.aggregation_id AND v.can_fulfil
           JOIN authorized_aggregations u ON u.id=l.unit_id AND u.can_fulfil
           WHERE l.state IN ('return_in_transit','received')
             AND l.site_id IN (SELECT site_id FROM staff_sites WHERE permission_code='physical_requests.fulfil')
           ORDER BY l.id LIMIT 100 OFFSET %(review_offset)s
        ) t"""
        if include_returns
        else "SELECT '[]'::jsonb"
    )
    # Get bounded selection references. Fetch the titles on the inspection page.
    receipt_access = (
        "l.recipient_id=current_user_id() AND l.state IN ('in_transit','awaiting_acknowledgement')"
        if scope == "mine"
        else """l.state='delivery_disputed' AND l.site_id IN
              (SELECT site_id FROM staff_sites WHERE permission_code='physical_requests.manage')"""
    )
    receipts = (
        f"""SELECT coalesce(jsonb_agg(t ORDER BY t.id),'[]') FROM (
           SELECT l.id,l.version,l.state,l.recipient_id,l.dispatched_at,l.starts_at,l.ends_at,
                  a.aggregation_number,u.aggregation_number AS unit_code,person.name AS recipient,
                  count(*) OVER () AS selection_total
           FROM visible_lines l JOIN aggregations a ON a.id=l.aggregation_id
           JOIN authorized_aggregations v ON v.id=l.unit_id
           JOIN aggregations u ON u.id=l.unit_id JOIN users person ON person.id=l.recipient_id
           WHERE {receipt_access}
           ORDER BY l.id LIMIT 100 OFFSET %(review_offset)s
        ) t"""
        if review_offset is not None
        else "SELECT '[]'::jsonb"
    )
    # The review selection has no titles, locations, custody data or event payloads.
    # Return it only for the initial staff selection or an explicit Select all.
    targets = (
        """SELECT coalesce(jsonb_agg(t ORDER BY t.id),'[]') FROM (
        SELECT l.id,l.version,l.state,l.site_id,l.starts_at,l.ends_at,l.return_at,
            l.action,l.proposed_start,l.proposed_end,l.proposed_return,l.referred,st.loan_days,a.aggregation_number,
            l.requester_id=current_user_id() AS own,
            user_has_governance_clearance(current_user_id(),a.security_level_id) AS governance,
            physical_request_people_allowed(l.requester_id,l.recipient_id,l.aggregation_id) AS participants_eligible,
            live.unit_id IS NOT NULL AS eligible, live.current_id>0 AS in_storage,
            coalesce(prior.can_book,false) AS can_book_ahead
        FROM (SELECT * FROM visible_lines WHERE reviewable ORDER BY id
              LIMIT 100 OFFSET %(review_offset)s) l
        JOIN space_sites st ON st.id=l.site_id JOIN aggregations a ON a.id=l.aggregation_id
        LEFT JOIN LATERAL physical_request_binding(l.aggregation_id) live ON true
        LEFT JOIN LATERAL physical_request_outstanding(live.unit_id,live.current_id,l.starts_at) prior ON true
    ) t"""
        if scope == "staff" and review_offset is not None
        else "SELECT '[]'::jsonb"
    )
    page = connection.execute(
        sql + f""", visible_lines AS MATERIALIZED (
        SELECT l.id,l.aggregation_id,l.unit_id,l.version,l.site_id,l.state,h.requester_id,l.recipient_id,
            l.purpose,l.instructions,l.starts_at,l.ends_at,l.return_at,l.action,l.proposed_start,l.proposed_end,l.proposed_return,l.referred,
            l.approved_days,l.approved_deadline,l.due_at,l.dispatched_at,
            CASE WHEN {req.EXTENSION_PENDING} THEN l.requested_extension END AS extension_deadline,
            l.state IN ('submitted','under_review') AND EXISTS (
              SELECT FROM staff_sites g WHERE g.site_id=l.site_id AND g.permission_code='physical_requests.manage'
            ) AS reviewable
        FROM scoped s JOIN physical_request_lines l ON l.id=s.id
        JOIN physical_requests h ON h.id=l.request_id WHERE s.{scope})
        SELECT count(*) AS total,
          count(extension_deadline) AS extension_count,
          CASE WHEN min(extension_deadline)=max(extension_deadline) THEN min(extension_deadline) END AS extension_deadline,
          ARRAY(SELECT id FROM visible_lines ORDER BY (extension_deadline IS NOT NULL) DESC,id
                LIMIT %(limit)s OFFSET %(offset)s) AS ids,
          array_agg(DISTINCT state) AS states,
          count(DISTINCT purpose)>1 AS different_purposes,
          count(DISTINCT site_id)>1 AS different_sites,
          count(DISTINCT recipient_id)>1 AS different_recipients,
          count(DISTINCT instructions)>1 AS different_instructions,
          count(DISTINCT (starts_at,ends_at))>1 AS different_windows,
          count(DISTINCT dispatched_at)>1 AS different_dispatches,
          count(DISTINCT (state,return_at,approved_days,approved_deadline,due_at))>1 AS different_returns,
          count(*) FILTER (WHERE reviewable) AS review_count,
          EXISTS (SELECT FROM visible_lines l JOIN physical_custody c ON c.aggregation_id=l.unit_id
                  WHERE l.state='approved' AND c.received_at IS NULL) AS awaiting_reshelving,
          md5(string_agg(id::text || '/' || version::text, ',' ORDER BY id)) AS revision,
          CASE WHEN count(*) > %(limit)s THEN ({targets}) ELSE '[]'::jsonb END AS review_selection,
          CASE WHEN count(*) > %(limit)s THEN ({receipts}) ELSE '[]'::jsonb END AS receipt_selection,
          CASE WHEN count(*) > %(limit)s THEN ({returns}) ELSE '[]'::jsonb END AS return_selection
        FROM visible_lines""",
        dict(key=key, offset=offset, limit=limit, review_offset=review_offset),
    ).fetchone()
    if not page["total"]:
        req.unavailable()
    ids = page.pop("ids")
    page["items"] = req.detail_rows(connection, ids) if ids else []
    for row in page["items"] + page["review_selection"] + page["receipt_selection"]:
        req.serialize_window(row)
    return page


class Item(ApiModel):
    id: req.Positive
    version: req.Positive


class Selection(ApiModel):
    lines: list[Item] = Field(min_length=1)


class GroupDecision(Selection):
    begin_review: bool = False
    command_id: UUID
    action: Literal[
        "review",
        "approve",
        "reject",
        "cancel",
        "propose",
        "accept",
        "refer",
        "request_dates",
    ]
    reason: req.NonBlank | None = None
    window: req.Window | None = None
    approved_deadline: AwareDatetime | None = None
    referred_to_id: req.Positive | None = None
    referral_site_id: req.Positive | None = None


def selection(c, key, lines, lock=False):
    ids = sorted(x.id for x in lines)
    if len(set(ids)) != len(ids):
        req.fail(422, "request_duplicate")
    rows = c.execute(
        """SELECT l.id FROM physical_request_lines l WHERE l.request_id=%s
        AND l.id=ANY(%s::bigint[]) ORDER BY l.id"""
        + (" FOR UPDATE OF l" if lock else ""),
        (key, ids),
    ).fetchall()
    if len(rows) != len(ids):
        req.unavailable()
    return ids


def checked(c, key, lines, lock=False):
    ids = selection(c, key, lines, lock)
    sql = visible(
        c,
        "mine",
        "SELECT id,aggregation_id FROM physical_request_lines WHERE id=ANY(%s::bigint[])",
    )
    n = c.execute(
        sql + " SELECT count(*) AS n FROM scoped WHERE mine OR staff", (ids,)
    ).fetchone()["n"]
    if n != len(ids):
        req.unavailable()
    return ids


def versions(c, ids, lines):
    expected = {x.id: x.version for x in lines}
    rows = req.detail_rows(c, ids)
    if len(rows) != len(ids) or any(r["version"] != expected[r["id"]] for r in rows):
        req.fail(412, "request_changed")
    return rows


COMMON_APPROVERS = """WITH eligible AS MATERIALIZED (
        SELECT a.id,min(a.role_id) role_id FROM physical_request_lines l
        JOIN physical_requests h ON h.id=l.request_id
        CROSS JOIN LATERAL physical_request_approvers(l.site_id,l.aggregation_id,h.requester_id) a
        WHERE l.id=ANY(%(ids)s::bigint[]) GROUP BY a.id HAVING count(*)=%(n)s)
"""


@router.post("/{key}/decisions")
@operation_policy("relationship_scoped")
def decide(key: int, p: GroupDecision):
    return execute_command(decide_in_transaction, key, p)


def decide_in_transaction(key: int, p: GroupDecision, connection: Connection):
    c = connection
    me = req.actor(c)["id"]
    req.acquire_continuity_shared_lock(c)
    cmd = req.SpaceCommand(
        c,
        p.command_id,
        "physical_request_group",
        dict(
            request=key,
            **p.model_dump(
                mode="json", exclude=set() if p.begin_review else {"begin_review"}
            ),
        ),
    )
    ids = checked(c, key, p.lines, lock=True)
    if cmd.previous:
        return cmd.previous
    rows = versions(c, ids, p.lines)
    if p.action == "refer":
        if not p.referral_site_id or any(
            r["site_id"] != p.referral_site_id for r in rows
        ):
            req.fail(422, "request_step")
        if not all(r["manage"] for r in rows):
            req.fail(403, "request_access")
        if not p.referred_to_id:
            # Use the same intersection for the list, the decision and the notices.
            c.execute(
                COMMON_APPROVERS + """
              SELECT set_config('app.request_approver_ids',
              coalesce(array_agg(id),'{}'::bigint[])::text,true) FROM eligible""",
                dict(ids=ids, n=len(ids)),
            )
    if (
        p.action == "accept"
        and len(
            {
                (r["proposed_start"], r["proposed_end"], r["proposed_return"])
                for r in rows
            }
        )
        != 1
    ):
        req.fail(409, "request_step")
    if p.begin_review:
        if p.action not in ("approve", "refer", "reject", "propose") or any(
            row["state"] not in ("submitted", "under_review") for row in rows
        ):
            req.fail(409, "request_step")
        # Keep both events. Send only the result of this confirmation.
        c.execute("SELECT set_config('app.combined_request_review','on',true)")
        for row in rows:
            if row["state"] == "submitted":
                req.apply_decision(
                    c,
                    row,
                    req.Decision(
                        action="review",
                        command_id=p.command_id,
                        version=row["version"],
                    ),
                    me,
                )
        c.execute("SELECT set_config('app.combined_request_review','off',true)")
        rows = req.detail_rows(c, ids)
    fields = p.model_dump(exclude={"lines", "begin_review"})
    if p.action == "request_dates" and not p.reason:
        fields["reason"] = req.schedule_reason(c, rows)
    for row in rows:
        req.apply_decision(c, row, req.Decision(version=row["version"], **fields), me)
    result = {"line_ids": ids}
    cmd.finish(result)
    return result


@router.post("/{key}/approvers")
@operation_policy("relationship_scoped")
def approvers(
    key: int,
    p: Selection,
    connection: req.Transaction,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=50),
):
    c = connection
    ids = checked(c, key, p.lines)
    rows = versions(c, ids, p.lines)
    if not all(r["manage"] for r in rows):
        req.fail(403, "request_access")
    if any(
        r["state"] not in ("submitted", "under_review")
        or r["proposed_start"]
        or r["site_changed"]
        for r in rows
    ):
        req.fail(409, "request_step")
    if len({r["site_id"] for r in rows}) != 1:
        req.fail(409, "request_step")
    return c.execute(
        COMMON_APPROVERS + """
        SELECT %(site)s::bigint AS site_id,%(name)s::text AS site_name,
        (SELECT count(*) FROM eligible) AS total,
        coalesce((SELECT jsonb_agg(page) FROM (
          SELECT e.id,u.name,r.name AS role FROM eligible e JOIN users u USING(id)
          JOIN roles r ON r.id=e.role_id ORDER BY u.name,e.id LIMIT %(limit)s OFFSET %(offset)s
        ) page),'[]') AS items""",
        dict(
            ids=ids,
            n=len(ids),
            site=rows[0]["site_id"],
            name=rows[0]["site_name"],
            limit=limit,
            offset=offset,
        ),
    ).fetchone()


@router.post("/{key}/handling")
@operation_policy("relationship_scoped")
def handle(key: int, p: loans.Handling):
    return execute_command(handle_in_transaction, key, p)


def handle_in_transaction(key: int, p: loans.Handling, connection: Connection):
    ids = checked(connection, key, p.lines)
    if p.action in loans.RESOLUTIONS or p.action in ("dispatch", "handover", "failed_delivery"):
        fields = (
            "recipient_id,starts_at,ends_at,instructions"
            if p.action == "dispatch"
            else "recipient_id,dispatched_at"
        )
        if (
            connection.execute(
                f"""SELECT count(DISTINCT ({fields})) AS n
            FROM physical_request_lines WHERE id=ANY(%s::bigint[])""",
                (ids,),
            ).fetchone()["n"]
            != 1
        ):
            req.fail(409, "request_step")
    return loans.confirm_in_transaction(p, connection)


class Recipient(Selection):
    command_id: UUID
    action: Literal["acknowledge", "non_receipt", "return_transit", "extend"]
    reason: req.NonBlank | None = None
    deadline: AwareDatetime | None = None


@router.post("/{key}/recipient")
@operation_policy("relationship_scoped")
def recipient(key: int, p: Recipient):
    return execute_command(recipient_in_transaction, key, p)


def recipient_in_transaction(key: int, p: Recipient, connection: Connection):
    c = connection
    me = req.actor(c)["id"]
    req.acquire_continuity_shared_lock(c)
    cmd = req.SpaceCommand(
        c,
        p.command_id,
        "physical_recipient",
        dict(request=key, **p.model_dump(mode="json")),
    )
    ids = checked(c, key, p.lines, lock=True)
    if not c.execute(
        """SELECT bool_and(recipient_id=current_user_id()) ok FROM physical_request_lines
                        WHERE id=ANY(%s::bigint[])""",
        (ids,),
    ).fetchone()["ok"]:
        req.fail(403, "request_access")
    if cmd.previous:
        return cmd.previous
    rows = versions(c, ids, p.lines)
    response = p.action in ("acknowledge", "non_receipt")
    if p.action == "non_receipt" and not p.reason:
        req.fail(422, "value_required")
    if response and len({r["dispatched_at"] for r in rows}) != 1:
        req.fail(409, "request_step")
    action = p.action
    now = loans.handling_time(c)
    c.execute("SELECT set_config('app.physical_recipient','yes',true)")
    states = ("in_transit", "awaiting_acknowledgement") if response else ("on_loan",)
    for row in rows:
        if row["state"] not in states:
            req.fail(409, "request_step")
        if not row["unit_code"]:
            req.unavailable()
        fields = {}
        if action == "extend":
            if row["requested_extension"] or row["recalled_at"]:
                req.fail(409, "request_step")
            if not p.deadline or p.deadline <= max(now, row["due_at"]):
                req.fail(422, "request_invalid_dates")
            fields.update(requested_extension=p.deadline)
        elif action == "return_transit":
            fields.update(state="return_in_transit", next_action=None)
        elif action == "non_receipt":
            fields.update(state="delivery_disputed", next_action=None)
        else:
            line = loans.load(c, row["id"])
            loans.eligible(c, line)
            if not loans.surviving(c, line):
                req.fail(409, "request_item_unavailable")
            req.set_action(c, action)
            c.execute(
                "SELECT set_config('app.physical_loan_line',%s,true)", (str(row["id"]),)
            )
            if (
                c.execute(
                    """UPDATE physical_custody SET custodian_id=%s
                WHERE line_id=%s AND received_at IS NULL""",
                    (me, row["id"]),
                ).rowcount
                != 1
            ):
                req.fail(409, "request_step")
            fields.update(state="on_loan", handed_to_id=me, next_action=None)
        req.update_line(c, row, action, p.reason, **fields)
    result = {"line_ids": ids}
    cmd.finish(result)
    return result


@router.get("/{key}/history")
@operation_policy("relationship_scoped")
def history(
    key: int,
    connection: req.Transaction,
    scope: Scope = "mine",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=50),
):
    """Show the actions on visible items. Do not expose the event payload."""
    sql = visible(
        connection,
        scope,
        "SELECT id,aggregation_id FROM physical_request_lines WHERE request_id=%(key)s",
    )
    result = connection.execute(
        sql + f"""
        , events AS (
          SELECT e.id,e.occurred_at,e.after_state->>'action' AS action,
                 CASE WHEN e.after_state->>'action' IN ('non_receipt','resend_ack','redeliver')
                   AND EXISTS (SELECT FROM staff_sites g WHERE g.site_id=l.site_id
                               AND g.permission_code='physical_requests.manage')
                   THEN e.after_state->>'request_reason' END AS findings,
                 e.after_state->>'state' AS state,a.aggregation_number
          FROM scoped s JOIN physical_request_lines l ON l.id=s.id
          JOIN aggregations a ON a.id=l.aggregation_id
          JOIN event_history e ON e.entity_type='aggregation' AND e.entity_id=l.aggregation_id
          AND e.after_state->>'physical_request_line_id'=l.id::text
          WHERE s.{scope} AND current_user_can_view_event_resource(e.entity_type,e.entity_id,e.before_state,e.after_state)
        )
        SELECT EXISTS(SELECT FROM scoped WHERE {scope}) AS allowed,count(*) AS total,
          coalesce((SELECT jsonb_agg(p ORDER BY p.id DESC) FROM
             (SELECT * FROM events ORDER BY id DESC LIMIT %(limit)s OFFSET %(offset)s) p),'[]') AS items
          FROM events""",
        dict(key=key, offset=offset, limit=limit),
    ).fetchone()
    if not result.pop("allowed"):
        req.unavailable()
    return result


class ReturnPage(Selection):
    action: Literal["receive", "reshelve"]
    group_offset: int = Field(default=0, ge=0, multiple_of=4)
    group_id: req.Positive | None = None
    offset: int = Field(default=0, ge=0, multiple_of=5)
    q: str = ""
    sort: Literal["id", "title", "aggregation_number"] = "id"
    descending: bool = False


@router.post("/{key}/return-items")
@operation_policy("relationship_scoped")
def return_items(key: int, p: ReturnPage, connection: req.Transaction):
    """Check the selection before filtering. Keep all members of a matching destination together."""
    ids = selection(connection, key, p.lines)
    scope = visible(
        connection,
        "mine",
        "SELECT id,aggregation_id,unit_id FROM physical_request_lines WHERE id=ANY(%(ids)s::bigint[])",
        include_units=True,
    )
    order = p.sort + (" DESC" if p.descending else " ASC")
    if p.sort != "id":
        order += ",id"
    # Do not expose a hidden home through its group count or a search match.
    result = connection.execute(
        scope + f""", return_lines AS MATERIALIZED (
        SELECT l.id,l.version,l.state,a.title,a.aggregation_number,
               receiver.name AS received_by,c.taken_to AS staging_area,
               place.id AS space_id,place.name AS space_name,physical_location_address(place.id) AS address,
               box.id AS box_id,box.code AS box
          FROM scoped s JOIN physical_request_lines l USING(id)
          JOIN authorized_aggregations v ON v.id=l.aggregation_id AND v.can_fulfil
          JOIN authorized_aggregations u ON u.id=l.unit_id AND u.can_fulfil
          JOIN aggregations a ON a.id=l.aggregation_id
          LEFT JOIN users receiver ON receiver.id=l.received_by_id
          LEFT JOIN physical_custody c ON c.line_id=l.id AND l.state='received'
          LEFT JOIN LATERAL physical_location_ids(l.unit_id) loc ON %(shelf)s
          LEFT JOIN aggregations src ON src.id=loc.assigned_source
          LEFT JOIN spaces place ON place.id=physical_readable_space(loc.assigned_id)
             AND place.id>0 AND place.site_id IN
                 (SELECT site_id FROM staff_sites WHERE permission_code='physical_requests.fulfil')
          LEFT JOIN physical_boxes box ON box.id=src.assigned_box_id AND place.id IS NOT NULL
          WHERE s.staff AND l.site_id IN
               (SELECT site_id FROM staff_sites WHERE permission_code='physical_requests.fulfil')
    ), destinations AS (
        SELECT min(id) AS group_id,space_id,box_id,min(address) AS address,min(space_name) AS space_name,
               min(box) AS box,array_agg(id ORDER BY id) AS ids
        FROM return_lines WHERE %(shelf)s
        GROUP BY space_id,box_id HAVING bool_or(title ILIKE %(q)s OR aggregation_number ILIKE %(q)s
            OR address ILIKE %(q)s OR box ILIKE %(q)s OR space_name ILIKE %(q)s)
    ), stops AS MATERIALIZED (
        SELECT * FROM destinations ORDER BY address,box,group_id LIMIT 4 OFFSET %(group_offset)s
    ), entries AS (
        SELECT id,title,aggregation_number,staging_area,received_by FROM return_lines
        WHERE CASE WHEN %(shelf)s THEN id IN (
            SELECT unnest(ids) FROM stops WHERE group_id=%(group_id)s OR %(small)s)
            ELSE title ILIKE %(q)s OR aggregation_number ILIKE %(q)s END
    )
    SELECT array_agg(version ORDER BY id) AS versions,
        bool_and(state=ANY(%(states)s::text[])) AS ready,
        min(received_by) AS received_by,count(DISTINCT received_by)>1 AS different_workers,
        min(staging_area) AS staging_area,count(DISTINCT coalesce(staging_area,''))>1 AS different_areas,
        (SELECT count(*) FROM destinations) AS group_total,
        coalesce((SELECT jsonb_agg(d ORDER BY address,box,group_id) FROM stops d),'[]') AS groups,
        (SELECT count(*) FROM entries) AS total,
        coalesce((SELECT jsonb_agg(e ORDER BY {order}) FROM (
            SELECT * FROM entries ORDER BY {order} LIMIT 5 OFFSET %(offset)s
        ) e),'[]') AS items
    FROM return_lines""",
        dict(
            ids=ids,
            q=req.pattern(p.q),
            states=list(loans.STATES[p.action]),
            shelf=p.action == "reshelve",
            small=len(ids) <= 3,
            group_id=p.group_id,
            group_offset=p.group_offset,
            offset=p.offset,
        ),
    ).fetchone()
    actual = result.pop("versions") or []
    if len(actual) != len(ids):
        req.unavailable()
    if actual != [r.version for r in sorted(p.lines, key=lambda x: x.id)]:
        req.fail(412, "request_changed")
    if not result.pop("ready"):
        req.fail(409, "request_step")
    return result


class HandoverPage(Selection):
    action: Literal["handover", "acknowledge", "non_receipt", "resend_ack", "redeliver"] = "handover"
    offset: int | None = Field(default=None, ge=0, multiple_of=5)
    q: str = ""
    sort: Literal["id", "title", "aggregation_number"] = "id"
    descending: bool = False


@router.post("/{key}/handover-items")
@operation_policy("relationship_scoped")
def handover_items(key: int, p: HandoverPage, connection: req.Transaction):
    """Check the full delivery before a search or a page can show its items."""
    ids = selection(connection, key, p.lines)
    scope = visible(
        connection,
        "mine",
        "SELECT id,aggregation_id,unit_id FROM physical_request_lines WHERE id=ANY(%(ids)s::bigint[])",
        include_units=True,
    )
    order = p.sort + (" DESC" if p.descending else " ASC")
    if p.sort != "id":
        order += ",id"
    item_access = unit_access = ""
    if p.action in ("acknowledge", "non_receipt"):
        access = "s.mine AND l.recipient_id=current_user_id()"
        states = ["in_transit", "awaiting_acknowledgement"]
    else:
        permission = "physical_requests.manage"
        if p.action == "handover":
            permission = "physical_requests.fulfil"
            item_access, unit_access = "AND v.can_fulfil", "AND u.can_fulfil"
        access = f"s.staff AND l.site_id IN (SELECT site_id FROM staff_sites WHERE permission_code='{permission}')"
        states = list(loans.STATES[p.action])
    result = connection.execute(
        scope + f""", handover_lines AS MATERIALIZED (
          SELECT l.id,l.version,l.state,l.recipient_id,l.dispatched_at,a.title,a.aggregation_number
          FROM scoped s JOIN physical_request_lines l USING(id)
          JOIN authorized_aggregations v ON v.id=l.aggregation_id {item_access}
          JOIN authorized_aggregations u ON u.id=l.unit_id {unit_access}
          JOIN aggregations a ON a.id=l.aggregation_id
          WHERE {access}
        ), matches AS (
          SELECT id,title,aggregation_number FROM handover_lines
          WHERE %(expanded)s AND (title ILIKE %(q)s OR aggregation_number ILIKE %(q)s)
        )
        SELECT array_agg(version ORDER BY id) AS versions,
          bool_and(state=ANY(%(states)s::text[]) AND dispatched_at IS NOT NULL)
            AND count(DISTINCT (recipient_id,dispatched_at))=1 AS ready,
          (SELECT count(*) FROM matches) AS total,
          (SELECT coalesce(jsonb_agg(page ORDER BY {order}),'[]') FROM (
            SELECT * FROM matches ORDER BY {order} LIMIT 5 OFFSET %(offset)s
          ) page) AS items
        FROM handover_lines""",
        dict(
            ids=ids,
            states=states,
            expanded=p.offset is not None,
            offset=p.offset or 0,
            q=req.pattern(p.q),
        ),
    ).fetchone()
    versions = result.pop("versions") or []
    if len(versions) != len(ids):
        req.unavailable()
    expected = {r.id: r.version for r in p.lines}
    if versions != [expected[i] for i in ids]:
        req.fail(412, "request_changed")
    if not result.pop("ready"):
        req.fail(409, "request_step")
    return result


class ExtensionPage(Selection):
    action: Literal["approve_extension", "reject_extension", "recall"] = (
        "approve_extension"
    )
    group_offset: int = Field(default=0, ge=0, multiple_of=3)
    offset: int | None = Field(default=None, ge=0, multiple_of=5)
    due_at: AwareDatetime | None = None
    q: str = ""
    sort: Literal["id", "title", "aggregation_number", "due_at"] = "id"
    descending: bool = False


@router.post("/{key}/extension-items")
@operation_policy("relationship_scoped")
def extension_items(key: int, p: ExtensionPage, connection: req.Transaction):
    """Check all selected items before the deadline groups or the item page."""
    ids = selection(connection, key, p.lines)
    expected = {r.id: r.version for r in p.lines}
    scope = visible(
        connection,
        "mine",
        "SELECT id,aggregation_id FROM physical_request_lines WHERE id=ANY(%(ids)s::bigint[])",
    )
    order = p.sort + (" DESC" if p.descending else " ASC")
    if p.sort != "id":
        order += ",id"
    # Apply the filter to the item page only. Keep the whole decision in the summary.
    result = connection.execute(
        scope + f""", extension_lines AS MATERIALIZED (
          SELECT l.id,l.version,l.state,l.due_at,l.requested_extension,l.recalled_at,a.title,a.aggregation_number
          FROM scoped s JOIN physical_request_lines l USING(id)
          JOIN physical_requests h ON h.id=l.request_id
          JOIN aggregations a ON a.id=l.aggregation_id
          JOIN security_levels sl ON sl.id=a.security_level_id CROSS JOIN authority
          WHERE s.staff AND (%(action)s <> 'approve_extension' OR h.requester_id<>current_user_id()
                   OR sl.level_number<=authority.governance_clearance)
          AND EXISTS (SELECT FROM staff_sites g WHERE g.site_id=l.site_id
            AND g.permission_code='physical_requests.manage')
        ), deadlines AS (
          SELECT due_at,requested_extension,count(*) AS n FROM extension_lines
          GROUP BY due_at,requested_extension
        ), matches AS (
          SELECT id,title,aggregation_number,due_at FROM extension_lines
          WHERE %(expanded)s AND (%(due)s::timestamptz IS NULL OR due_at=%(due)s)
          AND (title ILIKE %(q)s OR aggregation_number ILIKE %(q)s)
        )
        SELECT array_agg(version ORDER BY id) AS versions,
          bool_and(due_at IS NOT NULL) AND CASE WHEN %(action)s='recall'
            THEN bool_and(state='on_loan' AND recalled_at IS NULL AND requested_extension IS NULL)
            ELSE bool_and(state IN ('on_loan','in_transit') AND requested_extension IS NOT NULL)
                 AND count(DISTINCT requested_extension)=1
          END AS ready,
          (SELECT count(*) FROM deadlines) AS group_total,
          coalesce((SELECT jsonb_agg(d ORDER BY due_at) FROM (
            SELECT * FROM deadlines ORDER BY due_at LIMIT 3 OFFSET %(group_offset)s
          ) d),'[]') AS groups,
          (SELECT count(*) FROM matches) AS total,
          coalesce((SELECT jsonb_agg(m ORDER BY {order}) FROM (
            SELECT * FROM matches ORDER BY {order} LIMIT 5 OFFSET %(offset)s
          ) m),'[]') AS items
        FROM extension_lines""",
        dict(
            ids=ids,
            action=p.action,
            group_offset=p.group_offset,
            expanded=p.offset is not None,
            offset=p.offset or 0,
            due=p.due_at,
            q=req.pattern(p.q),
        ),
    ).fetchone()
    versions = result.pop("versions") or []
    if len(versions) != len(ids):
        req.unavailable()
    if versions != [expected[i] for i in ids]:
        req.fail(412, "request_changed")
    if not result.pop("ready"):
        req.fail(409, "request_step")
    return result


class PickPage(Selection):
    offset: int = Field(default=0, ge=0, multiple_of=5)
    code: str | None = None


class PrintSelection(Selection):
    zone: req.NonBlank


def pick_rows(c, key, p, *, printing=False):
    """Check the whole selection before the page or document is available."""
    ids = selection(c, key, p.lines)
    expected = {r.id: r.version for r in p.lines}
    scope = visible(
        c,
        "mine",
        "SELECT id,aggregation_id,unit_id FROM physical_request_lines WHERE id=ANY(%(ids)s::bigint[])",
        include_units=True,
    )
    result = c.execute(
        scope + """, pick_units AS MATERIALIZED (
          SELECT l.id,l.version,l.state,
            (v.can_fulfil AND u.can_fulfil AND l.site_id IN
              (SELECT site_id FROM staff_sites WHERE permission_code='physical_requests.fulfil')) AS allowed,
            live.current_id>0 AND live.site_id=l.site_id AND live.unit_id=l.unit_id AS available,
            physical_visible_address(loc.current_id) AS address,
            CASE WHEN physical_readable_space(loc.current_id) IS NOT NULL THEN box.code END AS box,
            unit.aggregation_number AS code,a.aggregation_number AS requested
          FROM scoped s JOIN physical_request_lines l USING(id)
          JOIN authorized_aggregations v ON v.id=l.aggregation_id
          LEFT JOIN authorized_aggregations u ON u.id=l.unit_id
          JOIN aggregations unit ON unit.id=l.unit_id
          JOIN aggregations a ON a.id=l.aggregation_id
          CROSS JOIN LATERAL physical_location_ids(l.unit_id) loc
          LEFT JOIN LATERAL physical_request_binding(l.aggregation_id) live ON true
          LEFT JOIN aggregations src ON src.id=loc.current_source
          LEFT JOIN physical_boxes box ON box.id=src.current_box_id
          WHERE s.mine OR s.staff
        ), ordered AS MATERIALIZED (
          SELECT id,version,allowed,available,state,address,box,
            dense_rank() OVER (ORDER BY address,box) AS stop,
            row_number() OVER (ORDER BY address,box,code,id)-1 AS pos,
            lower(%(code)s::text) IN (lower(code),lower(requested)) AS matched
          FROM pick_units
        ), target AS (
          SELECT CASE WHEN %(code)s::text IS NULL THEN %(offset)s ELSE min(pos)/5*5 END AS first,
            CASE WHEN count(*) FILTER (WHERE matched)=1 THEN min(id) FILTER (WHERE matched) END AS hit
          FROM ordered WHERE %(code)s::text IS NULL OR matched
        )
        SELECT bool_and(allowed IS TRUE) AS permitted,
          bool_and(available IS TRUE AND state='approved') AS ready,
          array_agg(version ORDER BY id) AS versions,
          (SELECT hit FROM target) AS hit, (SELECT first FROM target) AS first,
          (SELECT jsonb_agg(jsonb_build_array(id,stop,address,box) ORDER BY pos)
           FROM ordered,target WHERE pos>=first AND pos<first+%(size)s) AS page
        FROM ordered""",
        dict(
            ids=ids,
            size=len(ids) if printing else 5,
            offset=0 if printing else p.offset,
            code=None if printing or p.code is None else p.code.strip(),
        ),
    ).fetchone()
    if len(result["versions"] or []) != len(ids):
        req.unavailable()
    if result["versions"] != [expected[i] for i in ids]:
        req.fail(412, "request_changed")
    if not result["permitted"]:
        req.fail(403, "request_access")
    if not result["ready"]:
        req.fail(409, "request_item_unavailable")
    if not printing and p.code is not None and result["hit"] is None:
        req.fail(422, "req_group_unknown")
    page = {i: (stop, address, box) for i, stop, address, box in result["page"] or []}
    rows = (
        c.execute(
            """SELECT l.id,l.request_id,l.starts_at,l.ends_at,site.name AS site_name,
             recipient.name AS recipient,unit.aggregation_number AS unit_code,
             a.aggregation_number,a.title
           FROM physical_request_lines l JOIN aggregations a ON a.id=l.aggregation_id
           JOIN aggregations unit ON unit.id=l.unit_id
           JOIN spaces site ON site.id=l.site_id JOIN users recipient ON recipient.id=l.recipient_id
           WHERE l.id=ANY(%(keys)s::bigint[])
           ORDER BY array_position(%(keys)s::bigint[],l.id)""",
            dict(keys=list(page)),
        ).fetchall()
        if page
        else []
    )
    for row in rows:
        row["pick_stop"], row["pick_address"], row["pick_box"] = page[row["id"]]
    return dict(
        items=rows, total=len(ids), offset=result["first"], matched=result["hit"]
    )


@router.post("/{key}/picklist")
@operation_policy("relationship_scoped")
def picklist(key: int, p: PickPage, connection: req.Transaction):
    return pick_rows(connection, key, p)


@router.post("/{key}/picklist/print")
@operation_policy("relationship_scoped")
def print_picklist(key: int, p: PrintSelection):
    """Release the database connection during conversion. Recheck access and locations."""
    from .application_settings import cache
    from .database import get_consistent_connection

    def read(c):
        worker = req.actor(c)
        rows = pick_rows(c, key, p, printing=True)["items"]
        return physical_picklist.snapshot(rows, worker["name"], p.zone)

    connect = contextmanager(get_consistent_connection)
    with connect() as c:
        snapshot = read(c)
        settings = cache.for_connection(c)
    pdf = physical_picklist.render(snapshot, settings)
    with connect() as c:
        if read(c) != snapshot:
            req.fail(412, "request_changed")
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="picklist-{key}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )
