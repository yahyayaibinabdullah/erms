"""Describe the authorized fields of a Spaces event for the shared audit view."""

from .event_labels import event_label
from .i18n_catalogue import render_message
from .physical_space_messages import SPACE_MESSAGE_KEYS, space_text as t

FIELD_KEYS = {
    "full_address": "full_address",
    "name": "name",
    "code": "code",
    "external_reference": "external_reference",
    "storage_order": "storage_order",
    "security_level_id": "security",
    "description": "description",
    "deactivated": "inactive",
    "deactivation_reason": "deactivation_reason",
    "levels": "descendant_levels",
    "address": "address",
    "telephone": "telephone",
    "box_usage": "box_usage",
    "box_limit": "box_limit",
    "terminal_limit": "terminal_limit",
    "loan_days": "loan_days",
    "overdue_reminder_days": "overdue_reminder_days",
    "escalation_days": "escalation_days",
    "reminder_days_before": "reminder_days_before",
    "publication": "publication_status",
    "contact_user_id": "contact",
    "previous_box_code": "replaces_box",
    "replacement_code": "replaced_by",
    "permission_code": "permission",
    "role_id": "role",
}


def present(event, node, display_change):
    before, after = event.get("before_state") or {}, event.get("after_state") or {}
    state = after or before
    entity, operation = event["entity_type"], event["operation"]
    entity_label = {
        "space_site": "site_settings",
        "space_hierarchy": "hierarchy",
        "space_site_grant": "permissions",
        "physical_box": "physical_box",
        "aggregation": "physical_aggregation",
    }.get(entity, node["space_type"])
    subject = t(entity_label)
    address = event.get("address") or node["full_address"]
    identity = (
        state.get("code")
        if entity == "physical_box"
        else (address if address != node["full_address"] else "")
    )
    if entity == "space_site_grant":
        identity = event.get("role_name") or str(state.get("role_id") or "—")
    fields = list(
        dict.fromkeys(
            [
                *(event.get("changed_fields") or []),
                "current_address",
                "assigned_address",
                "previous_box_code",
                "replacement_code",
            ]
        )
    )
    rows = []
    for field in fields:
        if before.get(field) == after.get(field):
            continue
        if field in ("current_address", "assigned_address"):
            label = (
                render_message("entity_metadata.field.current_location")
                if field == "current_address"
                else render_message("entity_metadata.field.assigned_location")
            )
        elif field in FIELD_KEYS:
            label = t(FIELD_KEYS[field])
        else:
            continue

        def value(side, snapshot):
            raw = snapshot.get(field)
            if raw is None:
                return "—"
            if field == "permission_code":
                key = f"privilege.{raw}.name"
                return render_message(key)
            if field == "role_id" and event.get("role_name"):
                return event["role_name"]
            if field == "contact_user_id":
                name = event.get("old_contact_name" if side == "before" else "new_contact_name")
                return f"{name} (#{raw})" if name else str(raw)
            if field == "security_level_id":
                reference = event.get("old_security" if side == "before" else "new_security") or {}
                return reference.get("name") or reference.get("code") or str(raw)
            return display_change(field, raw)

        rows.append({
            "field": label, "before": value("before", before), "after": value("after", after),
            "technical": field in {"full_address", "code", "telephone", "current_address", "assigned_address",
                                   "previous_box_code", "replacement_code"},
        })
    if before.get("translations") != after.get("translations"):
        old, new = before.get("translations") or {}, after.get("translations") or {}
        for lang in sorted(old.keys() | new.keys()):
            for key in ("name", "description"):
                previous = old.get(lang, {}).get(key)
                following = new.get(lang, {}).get(key)
                if previous != following:
                    rows.append(
                        {"field": f"{t(key)} ({lang})", "before": previous or "—", "after": following or "—"}
                    )
    if entity == "space_site_grant" and operation in ("CREATE", "DELETE"):
        permission_key = f"privilege.{state['permission_code']}.name"
        permission = render_message(permission_key)
        title = t(
            "permission_granted" if operation == "CREATE" else "permission_revoked", permission=permission
        )
    elif operation == "UPDATE" and len(rows) == 1:
        title = t("field_changed", field=rows[0]["field"])
    elif operation in ("CREATE", "UPDATE", "DELETE"):
        title = t("history_" + operation.lower(), subject=subject)
    elif operation == "RESOURCE_LOCATION_CHANGED":
        title = t("movement_event")
    else:
        key = "event_" + operation.lower()
        title = t(key) if key in SPACE_MESSAGE_KEYS else event_label(operation, event=event)
    icon = {"space_site_grant": "verified_user", "space_site": "tune", "space_hierarchy": "account_tree"}.get(
        entity
    )
    event["_space"] = {
        "title": title,
        "subject": subject,
        "identity": identity,
        "rows": rows,
        "icon": icon or {"CREATE": "add", "DELETE": "delete_outline", "SITE_DEFINITION_EXPORTED": "file_download",
                         "SITE_DEFINITION_IMPORTED": "file_upload"}.get(operation, "edit"),
        "node": node,
    }
    event["reason"] = event.get("movement_reason") or event.get("reason")
    return event
