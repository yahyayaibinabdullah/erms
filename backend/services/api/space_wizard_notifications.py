"""Send one governed Wathiq message to the administrator who started the Site operation."""

import logging
from zoneinfo import ZoneInfo

from .database import pool
from .messaging.models import Selector
from .messaging.notification_registry import Placeholder, SystemNotificationDefinition

logger = logging.getLogger(__name__)


def audience(c, context):
    row = c.execute(
        """SELECT w.requested_by FROM space_operations w JOIN users u ON u.id=w.requested_by
           WHERE w.id=%s AND w.requested_by=current_user_id() AND u.status='active'
             AND u.account_type='person' AND (space_site_access(w.site_id,'spaces.administer') OR
                (w.site_id IS NULL AND w.kind='import' AND user_has_global_privilege(current_user_id(),'spaces.administer')))""",
        (context["operation_id"],),
    ).fetchone()
    return [Selector(selector_kind="user", target_id=row["requested_by"])] if row else []


def definitions():
    return tuple(
        SystemNotificationDefinition(
            producer_code="spaces." + kind,
            feature_code="spaces",
            event_type=kind,
            contract_version=2 if kind == "export_succeeded" else 1,
            required_for_business_commit=False,
            allow_static_audience=False,
            audience_resolvers={"requester": audience},
            placeholders={
                "operation_id": Placeholder(type="text"), "site_code": Placeholder(type="text"),
                **({"expires_at": Placeholder(type="datetime"), "timezone": Placeholder(type="text")}
                   if kind == "export_succeeded" else {}),
            },
            sample_context={
                "operation_id": "00000000-0000-0000-0000-000000000001", "site_code": "AW",
                **({"expires_at": "2030-01-08T14:30:00+04:00", "timezone": "Asia/Dubai"}
                   if kind == "export_succeeded" else {}),
            },
        )
        for kind in (
            "wizard_succeeded",
            "wizard_failed",
            "export_succeeded",
            "export_failed",
            "import_succeeded",
            "import_failed",
        )
    )


def delivery_tick():
    from .localization import _effective_preference
    from .messaging.notifications import emit_system_notification

    with pool.connection() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        if not c.execute("SELECT to_regclass('space_operations') AS ready").fetchone()["ready"]:
            return
        work = c.execute("""SELECT w.id,w.kind,w.state,w.requested_by,w.download_expires_at,s.code FROM space_operations w
               LEFT JOIN spaces s ON s.id=w.site_id WHERE w.notice_due<=now()
               ORDER BY w.notice_due,w.id LIMIT 1 FOR UPDATE OF w SKIP LOCKED""").fetchone()
        if not work:
            return
        c.execute("SELECT set_config('app.user_id',%s,true)", (str(work["requested_by"]),))
        context = {"operation_id": str(work["id"]), "site_code": work["code"] or "—"}
        if audience(c, context):
            try:
                with c.transaction():
                    if work["download_expires_at"] is not None:
                        zone = _effective_preference(c, work["requested_by"])["working_timezone"]
                        deadline = work["download_expires_at"].astimezone(ZoneInfo(zone))
                        context.update(expires_at=deadline.isoformat(), timezone=zone)
                    emit_system_notification(
                        transaction=c,
                        producer_code="spaces." + work["kind"] + "_" + work["state"],
                        source_event_id=str(work["id"]),
                        context=context,
                        triggered_by_user_id=work["requested_by"],
                    )
            except Exception:
                logger.warning("The Site notification will be retried", exc_info=True)
                c.execute(
                    "UPDATE space_operations SET notice_due=now()+interval '1 minute' WHERE id=%s",
                    (work["id"],),
                )
                return
        c.execute("UPDATE space_operations SET notice_due=NULL WHERE id=%s", (work["id"],))
