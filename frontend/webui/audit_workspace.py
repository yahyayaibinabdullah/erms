"""Per-client audit workspace and the shared entity-history dialogs.

The host supplies navigation destinations and shell entry; this module owns
filters, request revisions, immutable event presentation and dialog lifetimes.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from nicegui import ui

from .api_client import ErmsApiClient, ApiError
from .audit_actor_select import bind_audit_actor_select, actor_condition
from .audit_labels import audit_entity_type_label
from .capabilities import can_navigate
from .disposition.messages import text as disposition_text
from .locale_services import current_locale_context
from .event_labels import event_label
from .i18n_catalogue import render_message, render_message_plain
from .remote_select import RemoteSelect


def event_value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def event_reference_value(event: dict[str, Any], side: str, field: str, value: Any) -> str:
    """Prefer the immutable readable identity captured with a new audit event."""
    references = (
        (event.get("metadata") or {})
        .get("reference_snapshots", {})
        .get(side, {})
    )
    snapshot = references.get(field) or {}
    if not snapshot:
        return event_value(value)
    primary = snapshot.get("code") or snapshot.get("name") or snapshot.get("title")
    secondary = snapshot.get("title") or snapshot.get("name") or snapshot.get("email")
    if secondary == primary:
        secondary = None
    identity = " — ".join(str(part) for part in (primary, secondary) if part)
    return identity or event_value(value)


def historical_type_label(before: dict, after: dict) -> str:
    if not (before.get("type_id") or after.get("type_id")):
        return ""
    names = []
    for side in (before, after):
        if "type_id" in side:
            name = side.get("type_name")
            if not name:
                name = f"#{side['type_id']}" if side["type_id"] else render_message_plain("resource_types.ui.untyped")
            if name not in names:
                names.append(name)
    return " → ".join(names)


def event_entity_identity(event: dict[str, Any]) -> tuple[str, str]:
    if space := event.get("_space"):
        return space["subject"], space["identity"]
    entity_type = event["entity_type"]
    if entity_type in ('disposition_job', 'disposition_task'):
        from .audit_labels import disposition_event_identity
        return disposition_event_identity(event)
    snapshot = event.get("after_state") or event.get("before_state") or {}
    if event.get("operation") == "EXPORT" and entity_type == "classification_scheme":
        snapshot = (event.get("metadata") or {}).get("scheme") or snapshot
    current = event.get("_current_entity") or event.get("_historical_entity") or {}
    metadata = event.get("metadata") or {}
    entity_title = entity_type.replace('_', ' ').title()
    if entity_type in ("aggregation_type", "record_type", "code_generator", "application_setting"):
        entity_title = audit_entity_type_label(entity_type)
    heading = render_message("webui.event_entity_identity.text.title_entity_id_3be1e8f8",
                             title=entity_title, entity_id=event['entity_id'])
    if metadata.get("redacted"):
        return heading, ""
    type_name = (event.get("display_references") or {}).get("type_name")
    if entity_type == "code_generator":
        return heading, snapshot.get("name") or metadata.get("generator_name") or current.get("name") or ""
    if entity_type in ("aggregation_type", "record_type"):
        return heading, snapshot.get("name") or type_name or ""
    if entity_type in ("resource_type_field", "resource_field_choice"):
        return heading, " — ".join(part for part in (type_name, snapshot.get("name")) if part)

    if entity_type == "user_role_assignment":
        parties = (event.get("metadata") or {}).get("assignment_parties") or {}
        assigned_user = parties.get("user") or {}
        assigned_role = parties.get("role") or {}
        user_identity = assigned_user.get("name") or "Unknown user"
        if assigned_user.get("email"):
            user_identity += f" ({assigned_user['email']})"
        role_identity = " — ".join(
            str(part) for part in (assigned_role.get("code"), assigned_role.get("name"))
            if part
        ) or "Unknown role"
        return "Role assignment", f"{user_identity} → {role_identity}"

    value = lambda field: snapshot.get(field) or current.get(field)
    identities = {
        "aggregation": (value("aggregation_number"), value("title")),
        "record": (value("record_number"), value("title")),
        "digital_component": (value("file_name"), None),
        "org_unit": (value("code"), value("name")),
        "user": (value("name"), value("email")),
        "role": (value("code"), value("name")),
        "classification_scheme": (value("code"), value("title")),
        "classification": (value("code"), value("title")),
    }
    primary, secondary = identities.get(entity_type, (None, None))
    identity = " — ".join(str(value) for value in (primary, secondary) if value)
    if entity_type in ("aggregation", "record"):
        before, after = event.get("before_state") or {}, event.get("after_state") or {}
        if event.get("operation") == "TYPE_METADATA_CHANGED":
            before, after = metadata.get("before") or before, metadata.get("after") or after
        # Never fill a withheld side with a title borrowed from another event.
        if (after or before).get("values_withheld") or (not snapshot and before.get("values_withheld")):
            identity = ""
        identity = " — ".join(part for part in (identity, historical_type_label(before, after)) if part)
    return heading, identity


def hydrate_historical_audit_identities(events_list: list[dict[str, Any]]) -> None:
    """Reuse immutable snapshots within the result set without extra API calls."""
    identities: dict[tuple[str, int], dict[str, Any]] = {}
    for event in reversed(events_list):
        snapshot = event.get("after_state") or event.get("before_state")
        if snapshot:
            identities[(event["entity_type"], event["entity_id"])] = snapshot
    for event in events_list:
        event["_historical_entity"] = identities.get((event["entity_type"], event["entity_id"]))


def event_actor_identity(event: dict[str, Any]) -> tuple[str, str | None]:
    if event.get("actor_name"):
        email = event.get("actor_email")
        return event["actor_name"], email if event.get("_space") else email or "No email address"
    actor_type = event.get("actor_type") or "unknown"
    if event.get("actor_user_id"):
        return "User identity was not captured", None
    labels = {
        "anonymous": render_message("webui.event_actor_identity.text.anonymous_actor_7be4bc7f"),
        "automated_process": render_message("webui.event_actor_identity.text.automated_process_0d4c2aac"),
        "user": render_message("webui.event_actor_identity.text.application_user_f9f45948"),
    }
    return labels.get(actor_type, actor_type.replace("_", " ").title()), None


@dataclass(frozen=True)
class AuditWorkspace:
    select_audit_trail: Callable[..., Awaitable[None]]
    show_entity_history: Callable[[str, dict[str, Any]], Awaitable[None]]
    render_event_timeline: Callable[[list[dict[str, Any]], Any], None]
    show_event_detail: Callable[[dict[str, Any]], None]
    navigate_to_event_entity: Callable[[dict[str, Any]], Awaitable[None]]
    can_open_event_entity: Callable[[dict[str, Any]], bool]


def build_audit_workspace(
    *, api: ErmsApiClient, table_container: Any,
    principal: Callable[[], dict[str, Any] | None],
    selected: Callable[[], bool], enter: Callable[[], None],
    error_message: Callable[[ApiError], str], format_timestamp: Callable[[Any], str],
    set_connection_status: Callable[[bool], None],
    can_open_settings: Callable[[], bool],
    open_settings: Callable[[dict[str, Any]], Awaitable[None]],
    open_destination: Callable[[str, dict[str, Any]], Awaitable[None]],
    direction: Callable[[], str] | None = None,
) -> AuditWorkspace:
    """Build once for each root-page client; no state is shared between clients."""
    revision = 0

    def can_open_event_entity(event: dict[str, Any]) -> bool:
        if event.get("entity_type") in {"application_setting", "code_generator"}:
            return can_open_settings()
        return event.get("entity_type") in {"aggregation", "record", "digital_component", "org_unit", "user", "role"}

    async def navigate_to_event_entity(event: dict[str, Any]) -> None:
        if event.get("entity_type") in {"application_setting", "code_generator"}:
            await open_settings(event)
            return
        entity = event.get("_current_entity")
        if not entity:
            resources = {
                "aggregation": "aggregations", "record": "records",
                "digital_component": "digital-components", "org_unit": "org-units",
                "user": "users", "role": "roles",
                "classification_scheme": "classification-schemes",
                "classification": "classifications",
            }
            resource = resources.get(event["entity_type"])
            if not resource:
                ui.notify(render_message("webui.navigate_to_event_entity.notify.this_event_type_does_not_have_a_standalone_d2f6c8ef"), color="warning")
                return
            try:
                entity = await api.get(resource, event["entity_id"])
                event["_current_entity"] = entity
            except ApiError as error:
                if error.status_code == 404:
                    if event['entity_type'] in ('aggregation','record','digital_component'):
                        try:proof=await api.disposition_page(f"retained/{event['entity_type']}/{event['entity_id']}",audit=True)
                        except ApiError:proof=None
                        if proof:
                            from .disposition.destruction import retained_detail
                            await retained_detail(api=api,proof=proof,active=lambda:True,on_error=error_message,format_timestamp=format_timestamp)
                            return
                    ui.notify(render_message("webui.navigate_to_event_entity.notify.this_entity_no_longer_exists_its_historica_a20fef91"), color="warning")
                else:
                    ui.notify(error_message(error), color="negative", close_button=True)
                return
        origin_dialog = event.get("_origin_dialog")
        if origin_dialog:
            origin_dialog.close()
            await asyncio.sleep(0.15)
        await open_destination(event["entity_type"], entity)

    def show_event_detail(event: dict[str, Any]) -> None:
        disposition_event = event.get('display_presentation') == 'disposition'
        entity_heading, entity_identity = event_entity_identity(event)
        dialog = ui.dialog()
        before = event.get("before_state") or {}
        after = event.get("after_state") or {}
        changed = event.get("changed_fields") or sorted(set(before) | set(after))
        actor_name, actor_email = event_actor_identity(event)

        async def open_entity() -> None:
            dialog.close()
            await asyncio.sleep(0.05)
            await navigate_to_event_entity(event)

        with dialog, ui.card().classes("p-0 max-h-[calc(100vh-32px)]").style("width: 960px; max-width: calc(100vw - 32px)"):
            with ui.row().classes("w-full items-center px-5 pt-5" + (" detail-action-row" if event.get("_space") else "")):
                ui.avatar(icon=event["_space"]["icon"] if event.get("_space") else "history", color="blue-1", text_color="primary")
                with ui.column().classes("gap-0 grow"):
                    operation_heading = ui.label(event["_space"]["title"] if event.get("_space") else event_label(event["operation"], event=event)).classes("text-xl font-semibold")
                    if not disposition_event:
                        operation_heading.tooltip(event["operation"])
                    ui.label(entity_heading).classes("text-sm text-slate-500")
                    if entity_identity and not (event.get("_space") and entity_identity==event["_space"]["node"]["full_address"]):
                        ui.label(entity_identity).classes("text-sm font-medium text-slate-700 line-clamp-1")
                if can_open_event_entity(event):
                    ui.button(
                        render_message("webui.show_event_detail.button.open_entity_ef774537"), icon="open_in_new",
                        on_click=open_entity,
                    ).props("flat no-caps color=primary")
                ui.button(icon="close", on_click=dialog.close).props("flat round")
            with ui.column().classes("w-full px-5 pb-4 gap-4 overflow-y-auto"):
                if space := event.get("_space"):
                    from .physical_space_context import space_identity
                    from .physical_space_messages import space_text
                    space_identity(space["node"])
                metadata = (ui.grid().classes("w-full grid-cols-2 md:grid-cols-4 gap-3")
                            if space else ui.row().classes("w-full gap-5 text-sm"))
                with metadata:
                    with ui.column().classes("gap-0"):
                        ui.label(render_message("webui.show_event_detail.label.occurred_608bfcc8")).classes("component-meta-label")
                        ui.label(format_timestamp(event.get("occurred_at"))).classes("text-sm text-slate-700")
                    with ui.column().classes("gap-0 min-w-0" if space else "gap-0 min-w-[220px]"):
                        ui.label(render_message("webui.show_event_detail.label.actor_43121a3e")).classes("component-meta-label")
                        ui.label(actor_name).classes("text-sm font-medium text-slate-700")
                        if actor_email:
                            ui.label(actor_email).classes("text-xs text-slate-500")
                    with ui.column().classes("gap-0"):
                        ui.label(render_message("webui.show_event_detail.label.source_c6457d34")).classes("component-meta-label")
                        source = event.get("source")
                        ui.label(space_text("web_application") if space and source=="web_ui" else source or "—").classes("text-sm text-slate-700")
                    if space:
                        with ui.column().classes("gap-0"):
                            ui.label(space_text("event_id")).classes("component-meta-label")
                            ui.label(str(event["id"])).props("dir=ltr").classes("text-sm font-mono")
                        options = event.get("export_options") or {}
                        for field, key in (("include_security", "exported_security"), ("include_contact", "exported_contact")):
                            if isinstance(options.get(field), bool):
                                with ui.column().classes("gap-0"):
                                    ui.label(space_text(key)).classes("component-meta-label")
                                    ui.label(space_text("yes" if options[field] else "no")).classes("text-sm text-slate-700")
                if event.get("reason") and event["operation"] not in ("DISPOSITION_BLOCKERS_DETECTED", "DISPOSITION_BLOCKERS_RESOLVED"):
                    with ui.card().classes("w-full bg-blue-50 shadow-none border border-blue-100"):
                        ui.label(render_message("webui.show_event_detail.label.change_reason_93b265ba")).classes("component-meta-label")
                        ui.label(event["reason"]).classes("text-sm")
                if disposition_event:
                    from .disposition.history import readable_event_fields
                    readable_event_fields(event, format_timestamp)
                elif (space is not None and space['rows']) or (space is None and (changed or event['entity_type']=='code_generator')):
                    ui.label(render_message("webui.show_event_detail.label.field_changes_252aeebc")).classes("font-semibold")
                    if space is not None:
                        change_rows = space['rows']
                    elif event['entity_type']=='code_generator':
                        from .code_generator_audit import change_rows as generator_change_rows
                        change_rows = generator_change_rows(event,format_timestamp)
                    else:
                        change_rows = [
                        {
                            "field": field.replace("_", " ").title(),
                            "before": event_reference_value(event, "before", field, before.get(field)),
                            "after": event_reference_value(event, "after", field, after.get(field)),
                        }
                        for field in changed
                        ]
                    rtl = direction()=='rtl' if direction else current_locale_context()[0].startswith('ar')
                    align = 'right' if rtl else 'left'
                    change_table = ui.table(
                        columns=[
                            {"name": "field", "label": render_message_plain('resource_types.ui.field'), "field": "field", "align": align},
                            {"name": "before", "label": render_message_plain('disposition.ui.revision_before'), "field": "before", "align": align},
                            {"name": "after", "label": render_message_plain('disposition.ui.revision_after'), "field": "after", "align": align},
                        ], rows=change_rows, row_key="field",
                    ).props("flat bordered separator=horizontal wrap-cells hide-bottom").classes("erms-page-table w-full shrink-0")
                    for key in ("before", "after"):
                        value = f"{{{{ props.row.{key} }}}}"
                        if space:
                            value = f"""<bdi :dir="props.row.technical ? 'ltr' : 'auto'">{value}</bdi>"""
                        change_table.add_slot(f"body-cell-{key}", f'<q-td :props="props"><div class="audit-value">{value}</div></q-td>')
                if can_navigate("audit-trail", (principal() or {}).get("global_privileges", [])):
                    with ui.expansion(disposition_text('history_technical'), icon='code', value=False).classes('w-full'):
                        with ui.grid(columns=2).classes("w-full gap-3"):
                            identifiers = [
                                (render_message("webui.show_event_detail.label.request_id"), event.get("request_id")),
                                (render_message("webui.select_audit_trail.input.correlation_id_e6872415"), event.get("correlation_id")),
                                (render_message("webui.show_event_detail.label.transaction_id"), event.get("transaction_id")),
                            ]
                            if not space:
                                identifiers.append((render_message("spaces.ui.event_id"), event.get("id")))
                            for label, value in identifiers:
                                with ui.column().classes("gap-0 min-w-0"):
                                    ui.label(label).classes("component-meta-label")
                                    ui.label(event_value(value)).props("dir=ltr").classes("text-xs text-slate-600 break-all")
                        if disposition_event or event.get("metadata"):
                            ui.label(render_message("webui.show_event_detail.label.metadata_426a77f1")).classes("font-semibold")
                            ui.code(json.dumps(event if disposition_event else event["metadata"], ensure_ascii=False, indent=2, sort_keys=True, default=str)).classes("w-full text-xs")
                if space:
                    from .physical_space_context import dialog_footer
                    with dialog_footer():
                        ui.button(space_text("back_to_history"),on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def render_event_timeline(events_list: list[dict[str, Any]], container: Any) -> None:
        container.clear()
        with container:
            if not events_list:
                with ui.column().classes("w-full items-center py-10 text-slate-400 gap-2"):
                    ui.icon("history_toggle_off").classes("text-4xl")
                    ui.label(render_message("webui.render_event_timeline.label.no_matching_events_bd2c227e"))
                return
            previous_correlation = None
            previous_day = None
            for event in events_list:
                actor_name, actor_email = event_actor_identity(event)
                space = event.get("_space")
                timestamp = format_timestamp(event["occurred_at"])
                if space:
                    day, separator, clock = timestamp.partition(", ")
                    if day != previous_day:
                        with ui.row().classes("detail-action-row w-full items-center gap-3 pt-2"):
                            ui.label(day).classes("font-semibold text-sm text-slate-600")
                            ui.separator().classes("grow w-auto")
                        previous_day = day
                        previous_correlation = None
                    timestamp = clock if separator else timestamp
                correlation = event.get("correlation_id")
                if correlation and correlation != previous_correlation:
                    ui.label(render_message("webui.render_event_timeline.label.correlation_group_value_5807bee2", value=str(correlation)[:8])).props("data-audit-correlation").classes(
                        "text-xs text-slate-500 font-medium mt-2"
                    ).tooltip(render_message("webui.render_event_timeline.tooltip.events_sharing_this_correlation_id_belong_6351adea"))
                previous_correlation = correlation
                operation = space["title"] if space else event_label(event["operation"], event=event)
                entity_heading, entity_identity = event_entity_identity(event)
                with ui.card().classes("audit-event w-full px-4 py-3") as card:
                    if space:
                        card.on("click", lambda _, item=event: show_event_detail(item))
                        card.classes("cursor-pointer")

                    with ui.row().classes("w-full items-center no-wrap gap-3" + (" detail-action-row" if space else "")):
                        ui.avatar(icon=space["icon"] if space else {"CREATE": "add", "UPDATE": "edit", "DELETE": "delete"}.get(event["operation"], "bolt"), color="blue-1", text_color="primary", size="36px")
                        with ui.column().classes("gap-0 grow min-w-0"):
                            operation_heading = ui.label(operation).classes("font-semibold")
                            if event.get('display_presentation') != 'disposition':
                                operation_heading.tooltip(event["operation"])
                            ui.label(entity_heading).classes("text-xs text-slate-500")
                            if entity_identity:
                                ui.label(entity_identity).classes("text-sm font-medium text-slate-700 line-clamp-1")
                            if not space and event.get("changed_fields"):
                                if event['entity_type']=='code_generator':
                                    from .code_generator_audit import field_label
                                    fields = [field_label(field) for field in event['changed_fields']]
                                else:
                                    fields = [field.replace('_',' ') for field in event['changed_fields']]
                                ui.label(", ".join(fields)).classes("text-xs text-slate-400 line-clamp-1")
                        with ui.column().classes("items-end gap-0"):
                            ui.label(timestamp).classes("text-xs font-medium text-slate-600")
                            ui.label(actor_name).classes("text-xs font-medium text-slate-600")
                            if actor_email:
                                ui.label(actor_email).classes("text-xs text-slate-400")
                            if not space:
                                ui.label(event.get("source", render_message("webui.render_event_timeline.label.unknown_509e35f5"))).classes("text-xs text-slate-400")
                        if space and event.get("survey") and event.get("_open_survey"):
                            from .physical_space_messages import space_text
                            ui.button(space_text("scan_details")).props("flat no-caps").on("click.stop",event["_open_survey"])
                        if can_open_event_entity(event):
                            ui.button(icon="open_in_new").on(
                                "click.stop", lambda _, item=event: navigate_to_event_entity(item),
                            ).props("flat round dense color=primary").props(
                                f"aria-label={render_message_plain('webui.render_event_timeline.tooltip.open_current_entity_208e2a65')!r}"
                            ).tooltip(render_message("webui.render_event_timeline.tooltip.open_current_entity_208e2a65"))
                        ui.button(icon="chevron_left" if direction and direction()=="rtl" else "chevron_right").on(
                            "click.stop", lambda _, item=event: show_event_detail(item),
                        ).props("flat round dense color=blue-grey").tooltip(render_message("webui.render_event_timeline.tooltip.view_audit_details_74f728b6"))

    async def show_entity_history(resource: str, entity: dict[str, Any]) -> None:
        page_size = 25
        try:
            history = await api.history(resource, entity["id"], limit=page_size + 1, offset=0)
        except ApiError as error:
            ui.notify(error_message(error), color="negative", close_button=True)
            return
        name = entity.get("title") or entity.get("name") or entity.get("file_name") or render_message("webui.show_entity_history.text.id_56b4dfc9", id=entity['id'])
        dialog = ui.dialog()
        offset = 0
        has_next = False
        loading = False
        with dialog, ui.card().classes("p-0 max-h-[calc(100vh-32px)]").style("width: 820px; max-width: calc(100vw - 32px)"):
            with ui.row().classes("w-full items-center px-5 py-4 border-b"):
                ui.avatar(icon="manage_history", color="blue-1", text_color="primary")
                with ui.column().classes("gap-0 grow min-w-0"):
                    ui.label(render_message("webui.show_entity_history.label.event_history_670b1156")).classes("text-xl font-semibold")
                    ui.label(name).classes("text-sm text-slate-500 line-clamp-1")
                event_range = ui.badge(color="primary").classes("entity-history-range").props("outline dir=ltr")
                ui.button(icon="close", on_click=dialog.close).props("flat round")
            with ui.row().classes("entity-history-pager w-full justify-end px-5 gap-2") as pager:
                previous = ui.button(render_message("relationships.ui.previous")).classes("entity-history-previous").props("flat dense no-caps")
                following = ui.button(render_message("relationships.ui.next")).classes("entity-history-next").props("flat dense no-caps")
            timeline = ui.column().classes("w-full gap-2 px-5 pb-5 overflow-y-auto")

        def update_controls() -> None:
            pager.set_visibility(offset > 0 or has_next)
            previous.set_enabled(not loading and offset > 0)
            following.set_enabled(not loading and has_next)

        def render_page(rows: list[dict[str, Any]]) -> None:
            nonlocal has_next
            has_next = len(rows) > page_size
            events = [{**event, "_current_entity": entity, "_origin_dialog": dialog}
                      for event in rows[:page_size]]
            event_range.text = (
                f"{offset + 1}–{offset + len(events)}" if events and (offset or has_next)
                else str(len(events))
            )
            render_event_timeline(events, timeline)
            update_controls()

        async def move_page(delta: int) -> None:
            nonlocal offset, loading
            target = offset + delta * page_size
            if loading or not dialog.value or target < 0 or (delta > 0 and not has_next):
                return
            loading = True
            update_controls()
            try:
                rows = await api.history(resource, entity["id"], limit=page_size + 1, offset=target)
                if dialog.value and not dialog.is_deleted:
                    offset = target
                    render_page(rows)
            except ApiError as error:
                if dialog.value and not dialog.is_deleted:
                    ui.notify(error_message(error), color="negative", close_button=True)
            finally:
                loading = False
                if dialog.value and not dialog.is_deleted:
                    update_controls()

        previous.on_click(lambda: move_page(-1))
        following.on_click(lambda: move_page(1))
        render_page(history)
        dialog.open()

    async def select_audit_trail(*, initial_entity_type: str | None = None) -> None:
        nonlocal revision
        revision += 1
        audit_page_revision = revision

        def audit_page_is_current() -> bool:
            return (selected() and revision == audit_page_revision)

        enter()
        with table_container:
            with ui.column().classes("w-full p-5 gap-4"):
                with ui.card().classes("w-full shadow-none border border-slate-200 p-4"):
                    ui.label(render_message("webui.select_audit_trail.label.filter_events_5327c240")).classes("font-semibold")
                    with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3"):
                        type_filter = ui.select(
                            {initial_entity_type: audit_entity_type_label(initial_entity_type)}
                            if initial_entity_type else {},
                            value=initial_entity_type,
                            label=render_message("webui.select_audit_trail.select.entity_type_3b68096e"), clearable=True,
                        ).props("outlined dense use-input options-dense").classes("w-full")
                        operation_filter = ui.select(
                            [],
                            label=render_message("webui.select_audit_trail.select.operation_c3539ad5"), clearable=True,
                        ).props("outlined dense use-input options-dense").classes("w-full")
                        source_filter = ui.select(
                            [], label=render_message("webui.select_audit_trail.select.source_47e0b469"), clearable=True,
                        ).props("outlined dense use-input options-dense").classes("w-full")
                        actor_filter = ui.select(
                            [], label=render_message("webui.select_audit_trail.select.actor_type_1e26e211"), clearable=True,
                        ).props("outlined dense use-input options-dense").classes("w-full")
                        with ui.column().classes("w-full sm:col-span-2 gap-1"):
                            actor_identity_filter = RemoteSelect(
                                {}, label=render_message("audit.filter.actor_identity"),
                                with_input=True, clearable=True,
                            ).props("outlined dense options-dense input-debounce=0").classes("w-full remote-relationship-select")
                            actor_identity_filter.props["placeholder"] = render_message("audit.filter.actor_identity_hint")
                            actor_suggestion_status = ui.label(
                                render_message("audit.filter.actor_suggestions_hint")
                            ).classes("text-xs text-slate-500")
                        from_filter = ui.input(render_message("webui.select_audit_trail.input.from_0cee5608")).props("outlined dense type=datetime-local").classes("w-full")
                        until_filter = ui.input(render_message("webui.select_audit_trail.input.until_dafbbcb5")).props("outlined dense type=datetime-local").classes("w-full")
                        entity_id_filter = ui.number(render_message("webui.select_audit_trail.number.entity_id_39367eca"), min=1, format="%.0f").props("outlined dense clearable").classes("w-full")
                        correlation_filter = ui.input(render_message("webui.select_audit_trail.input.correlation_id_e6872415")).props("outlined dense clearable").classes("w-full")
                    with ui.row().classes("w-full justify-end"):
                        reset_button = ui.button(render_message("audit.filter.clear"), icon="filter_alt_off").props("flat no-caps")
                        refresh_button = ui.button(render_message("webui.select_audit_trail.button.apply_filters_bf49489c"), icon="filter_alt").props("unelevated no-caps")
                with ui.row().classes("w-full items-center gap-2"):
                    result_summary = ui.label().classes("text-sm text-slate-500 grow")
                    previous_button = ui.button(render_message("webui.select_audit_trail.button.previous_928715e5"), icon="chevron_left").props("flat dense no-caps")
                    next_button = ui.button(render_message("webui.select_audit_trail.button.next_4982f418"), icon="chevron_right").props("flat dense no-caps")
                    previous_button.disable()
                    next_button.disable()
                result_cap_notice = ui.label().classes("text-sm text-amber-700")
                result_cap_notice.set_visibility(False)
                results_container = ui.column().classes("w-full gap-2")

        page = {"offset": 0, "size": 50, "total": 0, "where": None, "loading": False}

        actor_search, selected_actor, reset_actor = bind_audit_actor_select(
            actor_identity_filter, actor_suggestion_status, api=api,
            active=audit_page_is_current,
            scope=lambda: {"entity_type": type_filter.value, "actor_type": actor_filter.value},
            on_error=lambda error: ui.notify(error_message(error), color="negative", close_button=True),
        )

        try:
            filter_options = await api.event_history_filter_options()
            if not audit_page_is_current():
                return
            type_filter.options = {
                value: audit_entity_type_label(value)
                for value in filter_options["entity_types"]
            }
            # Keep the shortcut's scope even before any matching event exists.
            if initial_entity_type:
                type_filter.options.setdefault(
                    initial_entity_type, audit_entity_type_label(initial_entity_type)
                )
            operation_filter.options = {code: event_label(code) for code in filter_options["operations"]}
            source_filter.options = filter_options["sources"]
            actor_filter.options = filter_options["actor_types"]
            for control in (
                type_filter, operation_filter, source_filter, actor_filter,
            ):
                control.update()
        except ApiError as error:
            if audit_page_is_current() and error.status_code != 401:
                ui.notify(
                    render_message("webui.select_audit_trail.notify.could_not_load_audit_operation_filters_err_1e52391b", error_message=error_message(error)),
                    color="warning",
                    close_button=True,
                )

        def read_audit_filters() -> dict[str, Any] | None:
            conditions: list[dict[str, Any]] = []
            for field, operator, value in (
                ("entity_type", "eq", type_filter.value),
                ("operation", "eq", operation_filter.value),
                ("source", "eq", source_filter.value),
                ("actor_type", "eq", actor_filter.value),
                ("entity_id", "eq", int(entity_id_filter.value) if entity_id_filter.value else None),
                ("correlation_id", "eq", (correlation_filter.value or "").strip()),
                ("occurred_at", "gte", from_filter.value),
                ("occurred_at", "lte", until_filter.value),
            ):
                if value not in (None, ""):
                    conditions.append({"field": field, "operator": operator, "value": value})
            actor = selected_actor()
            actor_identity = actor_search["query"]
            if actor:
                conditions.append(actor_condition(actor))
            elif actor_identity:
                conditions.append({"or": [
                    {"field": field, "operator": "contains_ci", "value": actor_identity}
                    for field in ("actor_name", "actor_email")
                ]})
            if not conditions:
                return None
            return conditions[0] if len(conditions) == 1 else {"and": conditions}

        async def load_audit_events(offset: int, where: dict[str, Any] | None) -> None:
            if not audit_page_is_current() or results_container.is_deleted or page["loading"]:
                return
            page["loading"] = True
            refresh_button.props("loading disable")
            payload: dict[str, Any] = {
                "sort": [{"field": "occurred_at", "direction": "desc"}, {"field": "id", "direction": "desc"}],
                "limit": page["size"], "offset": offset,
            }
            if where is not None:
                payload["where"] = where
            try:
                response = await api.search_request("event-history", payload)
                if not audit_page_is_current() or results_container.is_deleted:
                    return
                events_list = response["items"]
                hydrate_historical_audit_identities(events_list)
                page.update(offset=offset, where=where, total=response["total"])
                result_cap_notice.set_visibility(bool(response.get("truncated")))
                if response.get("truncated"):
                    result_cap_notice.text = render_message("audit.filter.results_capped", limit=response["result_cap"])
                first = page["offset"] + 1 if events_list else 0
                last = page["offset"] + len(events_list)
                result_summary.text = render_message("webui.load_audit_events.text.showing_first_last_of_total_matching_event_a86705af", first=first, last=last, total=page['total'])
                if page["offset"] > 0:
                    previous_button.enable()
                else:
                    previous_button.disable()
                if last < page["total"]:
                    next_button.enable()
                else:
                    next_button.disable()
                render_event_timeline(events_list, results_container)
                set_connection_status(True)
            except ApiError as error:
                if audit_page_is_current() and not results_container.is_deleted:
                    ui.notify(error_message(error), color="negative", close_button=True)
            finally:
                page["loading"] = False
                if audit_page_is_current() and not results_container.is_deleted:
                    refresh_button.props(remove="loading disable")

        async def apply_filters() -> None:
            await load_audit_events(0, read_audit_filters())

        async def previous_page() -> None:
            if page["offset"] > 0:
                await load_audit_events(max(0, page["offset"] - page["size"]), page["where"])

        async def next_page() -> None:
            if page["offset"] + page["size"] < page["total"]:
                await load_audit_events(page["offset"] + page["size"], page["where"])

        async def reset_filters() -> None:
            if page["loading"]:
                return
            for control in (operation_filter, source_filter, actor_filter,
                            from_filter, until_filter,
                            entity_id_filter, correlation_filter):
                control.value = None
            reset_actor()
            type_filter.value = initial_entity_type
            await apply_filters()

        reset_button.on("click", reset_filters)
        refresh_button.on("click", apply_filters)
        previous_button.on("click", previous_page)
        next_button.on("click", next_page)
        await apply_filters()

    return AuditWorkspace(
        select_audit_trail=select_audit_trail, show_entity_history=show_entity_history,
        render_event_timeline=render_event_timeline, show_event_detail=show_event_detail,
        navigate_to_event_entity=navigate_to_event_entity, can_open_event_entity=can_open_event_entity,
    )
