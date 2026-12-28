"""Deliver physical request notices through the in-app message service."""

import logging

from fastapi import HTTPException
from psycopg import Rollback
from psycopg.errors import LockNotAvailable, QueryCanceled, TransactionTimeout
from .database import pool
from .physical_request_transactions import retry_transaction
from .messaging.models import Selector
from .messaging.notification_registry import Placeholder, SystemNotificationDefinition

logger = logging.getLogger(__name__)
KINDS = (
    "submitted",
    "conflict",
    "referred",
    "decision",
    "changed",
    "pick",
    "dispatch",
    "handover",
    "ack_required",
    "ack_reminder",
    "ack_admin",
    "ack_escalation",
    "non_receipt",
    "redeliver",
    "failed_delivery",
    "return_transit",
    "receive",
    "reshelve",
    "recall",
    "extend",
    "approve_extension",
    "reject_extension",
    "home_changed",
    "advance",
    "due",
    "overdue",
    "escalation",
    "review_required",
)


def _pending_proposal():
    from .physical_requests import EXTENSION_PENDING

    # Handover can change the version. An old message must never describe a later proposal.
    return f"""({EXTENSION_PENDING}) AND (n.version=l.version OR NOT EXISTS (
        SELECT FROM event_history e WHERE e.entity_type='aggregation' AND e.entity_id=l.aggregation_id
          AND e.operation='PHYSICAL_REQUEST_EXTEND'
          AND e.after_state->>'physical_request_line_id'=l.id::text
          AND (e.after_state->>'version')::bigint>n.version))"""


def eligible(c, ids):
    """Check each item for the intended person before the message is made."""
    from .physical_requests import STAFF, STAFF_SCOPE
    from .dashboard_visibility import RECIPIENT_AUTHORITY_CTES, visibility_ctes

    # The worker has no signed-in account. Bind the shared view checks to the
    # original recipient from the queue. Never use the user who did the action.
    view = visibility_ctes(
        candidate_resource="aggregations", ordinary_access=True, shared_authority=True,
        fulfil_items=True, restrict_grant_sources=True,
    ).replace("current_user_id()", "role_group.member_id")
    staff = STAFF.replace("current_user_id()", "n.user_id")
    return c.execute(
        f"""WITH pending AS MATERIALIZED (
            SELECT n.*,l.aggregation_id FROM physical_request_notices n
            JOIN physical_request_lines l ON l.id=n.line_id
            JOIN users u ON u.id=n.user_id AND u.status='active' AND u.account_type='person'
            WHERE n.id=ANY(%s)
        )
        SELECT permitted.* FROM (SELECT DISTINCT user_id AS member_id FROM pending) role_group
        CROSS JOIN LATERAL (
        WITH RECURSIVE candidate_ids AS MATERIALIZED (
            SELECT DISTINCT aggregation_id AS id FROM pending WHERE user_id=role_group.member_id
        ), {RECIPIENT_AUTHORITY_CTES}, {view}, {STAFF_SCOPE},
        administrators AS MATERIALIZED (
            SELECT DISTINCT site_id FROM space_site_grants g JOIN effective_roles r ON r.id=g.role_id
            JOIN effective_privileges p ON p.code=g.permission_code WHERE g.permission_code='spaces.administer'
        ), escalation AS MATERIALIZED (
            SELECT DISTINCT n.id FROM pending n
            JOIN physical_request_lines l ON l.id=n.line_id
            JOIN live_aggregations item ON item.id=n.aggregation_id
            JOIN security_levels required ON required.id=item.security_level_id
            WHERE n.user_id=role_group.member_id AND n.kind IN ('non_receipt','escalation','ack_escalation')
              AND required.level_number<=(SELECT max(r.level_number) FROM effective_roles r
                JOIN profiles p ON p.id=r.profile_id WHERE r.is_information_governance AND p.code='INFO_GOV_MGR')
              AND (l.site_id IN (SELECT site_id FROM administrators)
                   OR l.site_id IN (SELECT site_id FROM staff_sites WHERE permission_code<>'physical_requests.fulfil'))
        )
        SELECT n.id,n.user_id FROM pending n JOIN physical_request_lines l ON l.id=n.line_id
        JOIN physical_requests h ON h.id=l.request_id JOIN authorized_aggregations v ON v.id=l.aggregation_id
        LEFT JOIN physical_custody cs ON cs.line_id=l.id
        LEFT JOIN administrators admin ON admin.site_id=l.site_id
        LEFT JOIN staff_sites manager ON manager.site_id=l.site_id AND manager.permission_code='physical_requests.manage'
        WHERE n.user_id=role_group.member_id
        AND (n.user_id IS DISTINCT FROM n.actor_id
            OR n.kind IN ('conflict','ack_required','ack_reminder','ack_admin','ack_escalation',
                          'non_receipt','review_required','advance','due','overdue','escalation')
            OR (n.kind='referred' AND l.state='awaiting_approval'
                AND l.referral->'people' @> jsonb_build_array(jsonb_build_object('id',n.user_id)))
            OR (n.kind='recall' AND n.user_id=l.recipient_id AND l.received_at IS NULL)
            OR (n.kind='changed' AND n.version=l.version AND l.action='propose'
                AND n.user_id IN (l.recipient_id,(SELECT requester_id FROM physical_requests WHERE id=l.request_id))))
        AND (n.kind NOT IN ('ack_required','ack_reminder','ack_admin','ack_escalation')
            OR (l.state='awaiting_acknowledgement' AND n.version=l.version))
        AND NOT (n.kind IN ('advance','due','overdue') AND n.user_id=l.recipient_id
            AND l.state IN ('awaiting_acknowledgement','delivery_disputed'))
        AND CASE WHEN n.kind='extend' THEN manager.site_id IS NOT NULL
                AND {_pending_proposal()}
            WHEN n.kind IN ('ack_required','ack_reminder') THEN n.user_id=l.recipient_id
            WHEN n.kind='non_receipt' THEN n.user_id IN (l.sender_id,l.worker_id)
                OR manager.site_id IS NOT NULL
                OR admin.site_id IS NOT NULL
                OR n.id IN (SELECT id FROM escalation)
            WHEN n.kind IN ('escalation','ack_escalation') THEN n.id IN (SELECT id FROM escalation)
            WHEN n.kind IN ('review_required','ack_admin') THEN manager.site_id IS NOT NULL
                OR admin.site_id IS NOT NULL
            ELSE n.user_id IN (h.requester_id,l.recipient_id) OR {staff} OR (l.dispatched_at IS NOT NULL AND
                (admin.site_id IS NOT NULL
                 OR n.user_id IN (l.sender_id,l.handed_to_id,l.received_by_id,l.worker_id,cs.custodian_id))) END
        ) permitted ORDER BY permitted.id""",
        (ids,),
    ).fetchall()


def audience(c, context):
    rows = eligible(c, [context["notice_id"]])
    return [Selector(selector_kind="user", target_id=r["user_id"]) for r in rows]


def definitions():
    return tuple(
        SystemNotificationDefinition(
            producer_code="physical_requests." + kind,
            feature_code="physical_requests",
            event_type=kind,
            contract_version=1,
            required_for_business_commit=False,
            allow_static_audience=False,
            audience_resolvers={"participant": audience},
            placeholders={
                key: Placeholder(type="integer") for key in ("notice_id", "request_id")
            },
            sample_context={"notice_id": 1, "request_id": 1},
        )
        for kind in KINDS
    )


REVIEW_DUE = """l.dispatched_at IS NOT NULL AND l.received_at IS NULL AND NOT EXISTS(SELECT FROM physical_loan_reviews r WHERE r.line_id=l.id)
        AND (NOT physical_request_people_allowed(h.requester_id,l.recipient_id,l.aggregation_id)
            OR NOT user_can_view_aggregation(h.requester_id,l.unit_id) OR NOT user_can_view_aggregation(l.recipient_id,l.unit_id)
            OR NOT disposition_private.physical_item_remaining('aggregations',l.unit_id)
            OR NOT disposition_private.physical_item_remaining('aggregations',l.aggregation_id))"""


# Resolve the event-time facts in sets. Current access can remove a reference at delivery.
EXPAND = """INSERT INTO physical_request_notices(
        line_id,version,kind,user_id,actor_id,occurrence,batch_key)
    SELECT i.line_id,i.version,e.kind,a.person,e.actor_id,e.occurrence,
           concat_ws('/',e.request_id,a.person,e.kind,e.batch)
    FROM physical_notice_events e JOIN physical_notice_items i ON i.event_id=e.id
    JOIN physical_notice_authority a ON a.event_id=e.id
    JOIN users u ON u.id=a.person AND u.status='active' AND u.account_type='person'
    WHERE e.id=%(event)s AND i.line_id=ANY(%(lines)s::bigint[])
      AND a.person IS DISTINCT FROM i.omit
      AND (a.person=ANY(i.participants)
        OR (NOT i.direct_only AND (a.staff OR a.escalation>=i.required_level)))
      AND a.clearance>=i.required_level
      AND (a.governance>=i.required_level OR (
        (i.type_roles IS NULL OR i.type_roles && a.roles)
        AND (i.view_roles IS NULL OR i.view_roles && a.roles OR i.member_unit=ANY(a.units))))
    ORDER BY a.person,i.line_id
    ON CONFLICT DO NOTHING"""


def prepare_pending(c):
    """Expand one part of one event. Keep its delivery groups closed until it is complete."""
    deferred = []
    while True:
        with c.transaction() as claim:
            row = c.execute(
                """SELECT id FROM physical_notice_events WHERE id<>ALL(%s::bigint[])
                   ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED""",
                (deferred,), prepare=False,
            ).fetchone()
            if not row:
                return 0
            event = row["id"]
            # Limit the number of pairs in one statement. Always make progress on one line.
            group = c.execute(
                """WITH ready AS (
                       SELECT i.line_id FROM physical_notice_items i
                       JOIN physical_request_lines l ON l.id=i.line_id
                       WHERE i.event_id=%(event)s ORDER BY i.line_id
                       LIMIT (SELECT greatest(1,least(100,1000/greatest(count(*),1)))
                              FROM physical_notice_authority WHERE event_id=%(event)s)
                       FOR UPDATE OF i,l SKIP LOCKED
                   )
                   SELECT array_agg(line_id) AS lines,
                       (SELECT count(*) FROM physical_notice_items WHERE event_id=%(event)s) AS remaining
                   FROM ready""", {"event": event}, prepare=False,
            ).fetchone()
            if group["lines"]:
                args = {"event": event, "lines": group["lines"]}
                c.execute(EXPAND, args, prepare=False)
                c.execute(
                    """DELETE FROM physical_notice_items WHERE event_id=%(event)s
                       AND line_id=ANY(%(lines)s::bigint[])""", args,
                )
            elif group["remaining"]:
                deferred.append(event)
                raise Rollback(claim)
            # A receipt or a response can cancel all remaining reminders.
            c.execute(
                """DELETE FROM physical_notice_events e WHERE id=%s
                   AND NOT EXISTS (SELECT FROM physical_notice_items WHERE event_id=e.id)""",
                (event,),
            )
            return 1


# Any due member can identify the group. Lock and check every member before delivery.
NEXT_NOTICE = f"""SELECT n.batch_key,n.actor_id,n.kind,item.request_id
    FROM physical_request_notices n JOIN physical_request_lines item ON item.id=n.line_id
    WHERE n.sent_at IS NULL AND n.next_attempt<=now()
    AND n.batch_key<>ALL(%s::text[])
    AND NOT EXISTS (SELECT FROM physical_notice_events e
        WHERE e.request_id=item.request_id AND e.kind=n.kind
          AND n.batch_key=concat_ws('/',e.request_id,n.user_id,e.kind,e.batch))
    AND (n.occurrence IS NULL OR n.kind='home_changed' OR NOT EXISTS (
        SELECT FROM physical_loan_alarms a JOIN physical_request_lines l ON l.id=a.line_id
        WHERE l.request_id=item.request_id AND l.received_at IS NULL
        AND a.kind=n.kind AND a.scheduled_at=n.occurrence))
    AND (n.kind<>'review_required' OR NOT EXISTS (
        SELECT FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
        WHERE l.request_id=item.request_id AND {REVIEW_DUE}))
    ORDER BY n.next_attempt,n.id LIMIT 1 FOR UPDATE OF item,n SKIP LOCKED"""


def deliver_pending(c):
    """Deliver at most one complete group. Defer groups with a busy or delayed member."""
    deferred = []
    while True:
        with c.transaction() as claim:
            # The queue can grow by thousands of rows between two calls.
            head = c.execute(NEXT_NOTICE, (deferred,), prepare=False).fetchone()
            if not head:
                return 0
            group = c.execute(
                """WITH locked AS (
                    SELECT n.id FROM physical_request_notices n
                    JOIN physical_request_lines l ON l.id=n.line_id
                    WHERE n.batch_key=%(key)s AND n.sent_at IS NULL AND n.next_attempt<=now()
                    ORDER BY l.id,n.id FOR UPDATE OF l,n SKIP LOCKED
                )
                SELECT array_agg(id ORDER BY id) AS ids, count(*)=(
                    SELECT count(*) FROM physical_request_notices
                    WHERE batch_key=%(key)s AND sent_at IS NULL) AS complete FROM locked""",
                {"key": head["batch_key"]},
                prepare=False,
            ).fetchone()
            if not group["complete"]:
                deferred.append(head["batch_key"])
                # Release the candidate and the other members before the next group.
                raise Rollback(claim)
            _deliver_group(c, head, group["ids"])
            return 1


def _deliver_group(c, head, ids):
    from .messaging.notifications import emit_system_notification

    members = [row["id"] for row in eligible(c, ids)]
    if len(members) != len(ids):
        c.execute(
            "DELETE FROM physical_request_notices WHERE id=ANY(%s) AND NOT (id=ANY(%s::bigint[]))",
            (ids, members),
        )
    if not members:
        return
    # Retain the integer source contract for templates and old Inbox messages.
    source = members[0]
    sent = False
    try:
        with c.transaction():
            result = emit_system_notification(
                transaction=c,
                producer_code="physical_requests." + head["kind"],
                source_event_id=str(source),
                context={"notice_id": source, "request_id": head["request_id"]},
                triggered_by_user_id=head["actor_id"],
            )
            sent = result.status != "disabled"
    except HTTPException as error:
        logger.info(
            "Physical request notice %s awaits messaging configuration or delivery (%s)",
            source,
            error.status_code,
        )
    if sent:
        c.execute(
            """UPDATE physical_request_notices SET sent_at=clock_timestamp(),delivery_notice_id=%s
            WHERE id=ANY(%s)""",
            (source, members),
        )
    else:
        c.execute(
            "UPDATE physical_request_notices SET next_attempt=now()+interval '1 minute' WHERE id=ANY(%s)",
            (members,),
        )


def schedule(c, limit=50):
    """Queue each due notice once. Advance repeated notices from their original deadline."""
    count = _schedule_alarms(c, limit)
    _schedule_reviews(c, limit)
    return count


def _schedule_alarms(c, limit):
    alarms = c.execute(
        """SELECT a.*,l.overdue_days,l.escalation_days FROM physical_request_lines l
        JOIN physical_loan_alarms a ON a.line_id=l.id WHERE a.scheduled_at<=now() AND l.received_at IS NULL
        ORDER BY a.scheduled_at,a.line_id LIMIT %s FOR UPDATE OF l,a SKIP LOCKED""",
        (limit,),
    ).fetchall()
    for a in alarms:
        c.execute(
            "SELECT notify_physical_loan(%s,%s,%s)",
            (a["line_id"], a["kind"], a["scheduled_at"]),
        )
        c.execute(
            "DELETE FROM physical_loan_alarms WHERE line_id=%s AND kind=%s AND scheduled_at=%s",
            (a["line_id"], a["kind"], a["scheduled_at"]),
        )
        if a["kind"] in ("overdue", "escalation"):
            days = a["overdue_days"] if a["kind"] == "overdue" else a["escalation_days"]
            c.execute(
                """INSERT INTO physical_loan_alarms SELECT %(line_id)s,%(kind)s,%(scheduled_at)s::timestamptz+
                (1+floor(extract(epoch FROM now()-%(scheduled_at)s)/(%(days)s*86400.0)))
                *%(days)s*interval '24 hours' ON CONFLICT DO NOTHING""",
                {**a, "days": days},
            )
    return len(alarms)


def _schedule_reviews(c, limit):
    # Keep the obligation open when access ends or the physical material is destroyed.
    review = c.execute(
        f"""SELECT l.id FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
        WHERE {REVIEW_DUE}
        ORDER BY l.id LIMIT %s FOR UPDATE OF l SKIP LOCKED""",
        (limit,),
    ).fetchall()
    for row in review:
        c.execute("SELECT notify_physical_loan(%s,'review_required')", (row["id"],))
        c.execute(
            "INSERT INTO physical_loan_reviews(line_id) VALUES(%s) ON CONFLICT DO NOTHING",
            (row["id"],),
        )
    return len(review)


SCHEDULE_BATCH_SIZE = 5
TICK_LIMIT = 50


def _batch(operation, limit):
    with pool.connection() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        c.execute("SET LOCAL transaction_timeout = '5s'")
        c.execute("SET LOCAL statement_timeout = '2s'")
        c.execute("SET LOCAL lock_timeout = '250ms'")
        ready = c.execute(
            """SELECT to_regclass('physical_notice_events') IS NOT NULL AS notices,
                      to_regclass('physical_loan_alarms') IS NOT NULL AS alarms"""
        ).fetchone()
        if not ready["notices"] or (
            operation is not deliver_pending and not ready["alarms"]
        ):
            return 0
        if operation in (deliver_pending, prepare_pending):
            return operation(c)
        return operation(c, limit)


def _process(operation):
    count = 0
    batch_size = 1 if operation in (deliver_pending, prepare_pending) else SCHEDULE_BATCH_SIZE
    while count < TICK_LIMIT:
        limit = min(batch_size, TICK_LIMIT - count)
        try:
            processed = retry_transaction(_batch, operation, limit)
        except (LockNotAvailable, QueryCanceled, TransactionTimeout) as error:
            # The transaction has ended. Leave the work for a later cycle.
            logger.warning("Physical request worker deferred %s (%s)", operation.__name__, error.sqlstate)
            break
        count += processed
        if processed < limit:
            break
    return count


def delivery_tick():
    """Release the locks for each batch before the next batch starts."""
    _process(_schedule_alarms)
    _process(_schedule_reviews)
    _process(prepare_pending)
    return _process(deliver_pending)


def extension_actions(c, user, rows):
    """Return the message IDs that still need a decision on this Inbox page."""
    sources = {}
    for row in rows:
        if (row["readable"] and "delivery_id" in row and not row.get("is_test")
                and row.get("system_producer_code") == "physical_requests.extend"):
            source = row.get("source_event_id") or ""
            if source.isdecimal() and len(source) <= 19 and int(source) < 2**63:
                sources[int(source)] = row["id"]
    if not sources:
        return set()

    from .physical_requests import STAFF_SCOPE, visibility_ctes

    acl = visibility_ctes(candidate_resource="aggregations", ordinary_access=True,
                          fulfil_items=True, restrict_grant_sources=True)
    live = c.execute(
        f"""WITH RECURSIVE proposals AS MATERIALIZED (
            SELECT n.delivery_notice_id,l.aggregation_id,l.site_id FROM physical_request_notices n
            JOIN physical_request_lines l ON l.id=n.line_id
            WHERE n.delivery_notice_id=ANY(%s::bigint[]) AND n.user_id=%s AND n.kind='extend'
              AND n.sent_at IS NOT NULL AND n.user_id=current_user_id() AND {_pending_proposal()}
        ), candidate_ids AS (SELECT DISTINCT aggregation_id AS id FROM proposals),
        {acl}, {STAFF_SCOPE}
        SELECT DISTINCT p.delivery_notice_id FROM proposals p
        JOIN authorized_aggregations v ON v.id=p.aggregation_id
        JOIN staff_sites g ON g.site_id=p.site_id AND g.permission_code='physical_requests.manage'""",
        (list(sources), user),
    ).fetchall()
    return {sources[r["delivery_notice_id"]] for r in live}


def request_card(c, user, envelope):
    """Resolve only the original delivery. Never copy live details into a message."""
    code = envelope.get("system_producer_code") or ""
    kind = code.removeprefix("physical_requests.")
    if (
        not code.startswith("physical_requests.")
        or kind not in KINDS
        or envelope.get("is_test")
        or "delivery_id" not in envelope
    ):
        return None
    source = envelope.get("source_event_id") or ""
    if not source.isdecimal() or len(source) > 19 or int(source) > 2**63 - 1:
        return {"available": False}
    from .physical_requests import STAFF, STAFF_SCOPE, visibility_ctes

    # Resolve all counts and dates from the current user's permitted items only.
    acl = visibility_ctes(
        candidate_resource="aggregations",
        ordinary_access=True,
        fulfil_items=True,
        restrict_grant_sources=True,
    )
    row = c.execute(
        f"""WITH RECURSIVE members AS MATERIALIZED (
            SELECT n.line_id,n.version,l.request_id,
                CASE WHEN n.kind='extend' AND {_pending_proposal()} THEN l.requested_extension END AS proposal
            FROM physical_request_notices n
            JOIN physical_request_lines l ON l.id=n.line_id
            WHERE n.delivery_notice_id=%(id)s AND n.kind=%(kind)s AND n.user_id=%(user)s
              AND n.sent_at IS NOT NULL AND current_user_id()=%(user)s
        ), candidate_ids AS MATERIALIZED (
            SELECT DISTINCT aggregation_id AS id FROM physical_request_lines
            WHERE request_id=(SELECT min(request_id) FROM members)
        ), {acl}, {STAFF_SCOPE},
        permitted AS MATERIALIZED (
            SELECT l.id,l.request_id,l.aggregation_id,l.state,l.starts_at,l.ends_at,l.return_at,
                l.due_at,l.approved_deadline,l.purpose,l.site_id,h.requester_id,l.referral,
                %(user)s IN (h.requester_id,l.recipient_id) AS own,
                CASE WHEN m.version=l.version THEN l.action END AS event_action,
                l.state='awaiting_approval' AND EXISTS (SELECT FROM staff_sites g
                    WHERE g.site_id=l.site_id AND g.permission_code='physical_requests.approve')
                    AND (l.referral IS NULL OR l.referral->'people' @>
                         jsonb_build_array(jsonb_build_object('id',%(user)s::bigint))) AS review,
                CASE WHEN m.proposal IS NOT NULL AND EXISTS (SELECT FROM staff_sites g
                    WHERE g.site_id=l.site_id AND g.permission_code='physical_requests.manage')
                    THEN m.proposal END AS extension_proposal,
                m.line_id IS NOT NULL AS affected
            FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
            JOIN authorized_aggregations v ON v.id=l.aggregation_id
            LEFT JOIN members m ON m.line_id=l.id
            WHERE l.request_id=(SELECT min(request_id) FROM members)
              AND (%(user)s IN (h.requester_id,l.recipient_id) OR {STAFF})
        ), summary AS (
            SELECT count(*) AS affected_count, min(id) AS id, bool_and(own) AS own,
                count(extension_proposal) AS extension_count,
                min(extension_proposal) AS extension_deadline,
                bool_or(review) AS review, count(DISTINCT state)>1 AS mixed_state,
                count(DISTINCT (starts_at,ends_at))>1 AS mixed_window,
                %(kind)s IN ('extend','approve_extension','reject_extension') OR
                    count(DISTINCT coalesce(referral->'people','[]'::jsonb))>1 AS mixed_referral,
                CASE WHEN count(DISTINCT purpose)=1 THEN min(purpose) END AS purpose,
                CASE WHEN count(DISTINCT site_id)=1 THEN min(site_id) END AS site_id,
                CASE WHEN count(event_action)=count(*) AND count(DISTINCT event_action)=1
                    THEN min(event_action) END AS event_action,
                bool_and(due_at IS NOT NULL) AS fixed_deadline,
                bool_and(approved_deadline IS NOT NULL) AS approved_deadline,
                min(coalesce(due_at,approved_deadline,return_at)) AS earliest_return,
                max(coalesce(due_at,approved_deadline,return_at)) AS latest_return,
                count(DISTINCT coalesce(due_at,approved_deadline,return_at)) AS deadline_count
            FROM permitted WHERE affected
        )
        SELECT g.*,l.request_id,l.state,l.starts_at,l.ends_at,l.return_at,
            CASE WHEN g.affected_count=1 THEN a.aggregation_number END AS aggregation_number,
            CASE WHEN g.affected_count=1 THEN a.title END AS title,
            s.name AS site_name,u.name AS requester,%(kind)s::text AS kind,
            %(kind)s='reshelve' AND (SELECT bool_and(state='reshelved') FROM permitted) AS complete,
            CASE WHEN NOT g.mixed_referral THEN jsonb_array_length(l.referral->'people') END AS referral_count,
            CASE WHEN NOT g.mixed_referral AND jsonb_array_length(l.referral->'people')<=2
                THEN l.referral->'people'->0->>'name' END AS first,
            CASE WHEN NOT g.mixed_referral AND jsonb_array_length(l.referral->'people')=2
                THEN l.referral->'people'->1->>'name' END AS second
        FROM summary g JOIN permitted l USING(id) JOIN users u ON u.id=l.requester_id
        JOIN aggregations a ON a.id=l.aggregation_id LEFT JOIN spaces s ON s.id=g.site_id""",
        dict(id=int(source), kind=kind, user=user),
    ).fetchone()
    return dict(available=True, **row) if row else {"available": False}
