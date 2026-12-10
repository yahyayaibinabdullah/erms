"""Deliver physical request notices through the in-app message service."""

import logging

from fastapi import HTTPException
from .database import pool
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
        AND CASE WHEN n.kind='escalation' THEN physical_escalation_manager(u.id,l.aggregation_id,l.site_id)
            WHEN n.kind='review_required' THEN physical_request_staff(u.id,l.site_id,'physical_requests.manage')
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

    pending = c.execute(
        """SELECT n.id,n.actor_id,n.kind,l.request_id FROM physical_request_notices n JOIN physical_request_lines l ON l.id=n.line_id WHERE n.sent_at IS NULL
        AND n.next_attempt<=now() ORDER BY n.next_attempt,n.id LIMIT %s FOR UPDATE OF n SKIP LOCKED""",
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
    alarms = c.execute(
        """SELECT a.*,l.overdue_days,l.escalation_days FROM physical_loan_alarms a
        JOIN physical_request_lines l ON l.id=a.line_id WHERE a.scheduled_at<=now() AND l.received_at IS NULL
        ORDER BY a.scheduled_at,a.line_id LIMIT %s FOR UPDATE OF a,l SKIP LOCKED""",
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
    return len(alarms)


def delivery_tick():
    with pool.connection() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        # Leave pending work for the next tick if a schema change needs the tables.
        c.execute("SET LOCAL lock_timeout = '250ms'")
        if c.execute(
            "SELECT to_regclass('physical_request_notices') IS NOT NULL AS ready"
        ).fetchone()["ready"]:
            if c.execute(
                "SELECT to_regclass('physical_loan_alarms') IS NOT NULL AS ready"
            ).fetchone()["ready"]:
                schedule(c)
            return deliver_pending(c)
    return 0
