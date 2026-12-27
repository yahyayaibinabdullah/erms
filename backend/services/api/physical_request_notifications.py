"""Deliver physical request notices through the in-app message service."""

import logging

from fastapi import HTTPException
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


def audience(c, context):
    row = c.execute(
        """SELECT n.user_id FROM physical_request_notices n JOIN users u ON u.id=n.user_id
        JOIN physical_request_lines l ON l.id=n.line_id LEFT JOIN physical_custody cs ON cs.line_id=l.id
        WHERE n.id=%s AND u.status='active' AND u.account_type='person'
        AND user_can_view_aggregation(u.id,l.aggregation_id)
        AND (n.kind NOT IN ('ack_required','ack_reminder','ack_admin','ack_escalation')
            OR (l.state='awaiting_acknowledgement' AND n.version=l.version))
        AND NOT (n.kind IN ('advance','due','overdue') AND n.user_id=l.recipient_id
            AND l.state IN ('awaiting_acknowledgement','delivery_disputed'))
        AND CASE WHEN n.kind IN ('ack_required','ack_reminder') THEN u.id=l.recipient_id
            AND physical_request_line_visible(u.id,l.id)
            WHEN n.kind='non_receipt' THEN u.id IN (l.sender_id,l.worker_id)
                OR physical_request_staff(u.id,l.site_id,'physical_requests.manage')
                OR physical_request_staff(u.id,l.site_id,'spaces.administer')
                OR physical_escalation_manager(u.id,l.aggregation_id,l.site_id)
            WHEN n.kind IN ('escalation','ack_escalation') THEN physical_escalation_manager(u.id,l.aggregation_id,l.site_id)
            WHEN n.kind IN ('review_required','ack_admin') THEN physical_request_staff(u.id,l.site_id,'physical_requests.manage')
                OR physical_request_staff(u.id,l.site_id,'spaces.administer')
            ELSE physical_request_line_visible(u.id,n.line_id) OR (l.dispatched_at IS NOT NULL AND
                (physical_request_staff(u.id,l.site_id,'spaces.administer')
                 OR u.id IN (l.sender_id,l.handed_to_id,l.received_by_id,l.worker_id,cs.custodian_id))) END""",
        (context["notice_id"],),
    ).fetchone()
    return [Selector(selector_kind="user", target_id=row["user_id"])] if row else []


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


def deliver_pending(c, limit=50):
    from .messaging.notifications import emit_system_notification

    # Skip an item in use before the worker takes its notice.
    pending = c.execute(
        """SELECT n.id,n.actor_id,n.kind,l.request_id
        FROM physical_request_lines l JOIN physical_request_notices n ON n.line_id=l.id
        WHERE n.sent_at IS NULL AND n.next_attempt<=now()
        ORDER BY n.next_attempt,n.id LIMIT %s FOR UPDATE OF l,n SKIP LOCKED""",
        (limit,),
    ).fetchall()
    for n in pending:
        sent = False
        if not audience(c, {"notice_id": n["id"]}):
            # Access ended. Discard this delivery before the message service renders it.
            c.execute("DELETE FROM physical_request_notices WHERE id=%s", (n["id"],))
            continue
        try:
            with c.transaction():
                result = emit_system_notification(
                    transaction=c,
                    producer_code="physical_requests." + n["kind"],
                    source_event_id=str(n["id"]),
                    context={"notice_id": n["id"], "request_id": n["request_id"]},
                    triggered_by_user_id=n["actor_id"],
                )
                sent = result.status != "disabled"
        except HTTPException as error:
            logger.info(
                "Physical request notice %s awaits messaging configuration or delivery (%s)",
                n["id"],
                error.status_code,
            )
        if sent:
            c.execute(
                "UPDATE physical_request_notices SET sent_at=clock_timestamp() WHERE id=%s",
                (n["id"],),
            )
        else:
            c.execute(
                "UPDATE physical_request_notices SET next_attempt=now()+interval '1 minute' WHERE id=%s",
                (n["id"],),
            )
    return len(pending)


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
        """SELECT l.id FROM physical_request_lines l JOIN physical_requests h ON h.id=l.request_id
        WHERE l.dispatched_at IS NOT NULL AND l.received_at IS NULL AND NOT EXISTS(SELECT FROM physical_loan_reviews r WHERE r.line_id=l.id)
        AND (NOT physical_request_people_allowed(h.requester_id,l.recipient_id,l.aggregation_id)
            OR NOT user_can_view_aggregation(h.requester_id,l.unit_id) OR NOT user_can_view_aggregation(l.recipient_id,l.unit_id)
            OR NOT disposition_private.physical_item_remaining('aggregations',l.unit_id)
            OR NOT disposition_private.physical_item_remaining('aggregations',l.aggregation_id))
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


BATCH_SIZE = 5
TICK_LIMIT = 50


def _batch(operation, limit):
    with pool.connection() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        c.execute("SET LOCAL lock_timeout = '250ms'")
        ready = c.execute(
            """SELECT to_regclass('physical_request_notices') IS NOT NULL AS notices,
                      to_regclass('physical_loan_alarms') IS NOT NULL AS alarms"""
        ).fetchone()
        if not ready["notices"] or (operation is not deliver_pending and not ready["alarms"]):
            return 0
        return operation(c, limit)


def _process(operation):
    count = 0
    while count < TICK_LIMIT:
        limit = min(BATCH_SIZE, TICK_LIMIT - count)
        processed = retry_transaction(_batch, operation, limit)
        count += processed
        if processed < limit:
            break
    return count


def delivery_tick():
    """Release the locks for each batch before the next batch starts."""
    _process(_schedule_alarms)
    _process(_schedule_reviews)
    return _process(deliver_pending)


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
    row = c.execute(
        """SELECT l.id,l.request_id,l.state,l.starts_at,l.ends_at,l.return_at,
        a.aggregation_number,a.title,s.name AS site_name,u.name AS requester,
        %(user)s IN (h.requester_id,l.recipient_id) AS own, n.kind,
        CASE WHEN n.version=l.version THEN l.action END AS event_action,
        l.state='awaiting_approval' AND physical_request_staff(%(user)s,l.site_id,'physical_requests.approve')
           AND (l.referral IS NULL OR l.referral->'people' @> jsonb_build_array(jsonb_build_object('id',%(user)s::bigint))) AS review,
        jsonb_array_length(l.referral->'people') AS referral_count,
        CASE WHEN jsonb_array_length(l.referral->'people')<=2 THEN l.referral->'people'->0->>'name' END AS first,
        CASE WHEN jsonb_array_length(l.referral->'people')=2 THEN l.referral->'people'->1->>'name' END AS second
        FROM physical_request_notices n JOIN physical_request_lines l ON l.id=n.line_id
        JOIN physical_requests h ON h.id=l.request_id JOIN users u ON u.id=h.requester_id
        JOIN aggregations a ON a.id=l.aggregation_id JOIN spaces s ON s.id=l.site_id
        WHERE n.id=%(id)s AND n.kind=%(kind)s AND n.user_id=%(user)s
          AND physical_request_line_visible(%(user)s,l.id)""",
        dict(id=int(source), kind=kind, user=user),
    ).fetchone()
    return dict(available=True, **row) if row else {"available": False}
