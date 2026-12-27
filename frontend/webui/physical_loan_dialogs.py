"""Confirm custody changes for the request items that the worker selected."""

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .disposition.screens import date_filter
from .physical_request_views import (
    explanation_key,
    self_approval_notice,
    BASE,
    CARD,
    FOOT,
    LINE,
    item_card,
    tr,
    warning,
)
from .physical_request_group_views import (
    RECEIPT_ACTIONS,
    arrow,
    badge,
    banner,
    label_for,
    refs,
    fact,
    item_count,
)
from .physical_request_wizard import required_note
from .physical_scan_workbench import FRAME, error_text, label_button
from .physical_space_messages import space_text as t

DEADLINE_ACTIONS = {
    "approve_extension": ("ext_approved", "check"),
    "reject_extension": ("loan_rejected", "highlight_off"),
    "recall": ("loan_recalled", "assignment_return"),
}

STEPS = {
    "approved": ("pick", "dispatch"),
    "preparing": ("dispatch",),
    "in_transit": ("handover", "failed_delivery", "return_transit", "receive"),
    "on_loan": ("return_transit", "receive"),
    "return_in_transit": ("receive",),
    "received": ("reshelve",),
}
SCANNABLE = {"pick", "dispatch", "handover"}
RETURN_ACTIONS = {"receive", "reshelve"}


def delivery_location(rows, inputs):
    """Keep the dispatch location until the worker confirms a correction."""
    places = {row.get("taken_to") or "" for row in rows}
    shared = len(places) == 1
    original = next(iter(places)) if shared else ""
    value = original or tr("receipt_none" if shared else "group_varies")

    def cancel():
        inputs.pop("taken_to", None)
        editor.clear()
        editor.set_visibility(False)
        summary.set_visibility(True)
        edit_button.run_method("focus")

    def edit():
        summary.set_visibility(False)
        editor.set_visibility(True)
        with editor:
            field = (
                ui.textarea(tr("delivery_location"), value=original)
                .props("outlined dense autogrow data-delivery-location-input")
                .classes("min-w-0 flex-1")
            )
            if original or not shared:
                field.props["hint"] = tr("keep_delivery_location")
            inputs["taken_to"] = field
            undo = ui.button(icon="undo", on_click=cancel).props(
                "round dense flat data-cancel-location"
            )
            undo.props["aria-label"] = tr("cancel_location_edit")
            undo.mark("cancel-location").tooltip(tr("cancel_location_edit"))
            field.run_method("focus")

    with ui.column().classes("min-w-0 gap-0"):
        with ui.row().classes("w-full flex-nowrap items-start gap-1") as summary:
            with ui.column().classes("min-w-0 gap-0"):
                ui.label(tr("delivery_location")).classes("text-xs text-slate-600")
                ui.label(value).props("dir=auto data-delivery-location").classes(
                    "max-w-full break-words text-sm "
                    + ("font-bold" if original else "text-slate-600")
                )
            edit_button = ui.button(icon="edit", on_click=edit).props(
                "round dense flat size=sm data-edit-location"
            )
            edit_button.props["aria-label"] = tr("edit_delivery_location")
            edit_button.mark("edit-location").tooltip(tr("edit_delivery_location"))
        editor = ui.row().classes("w-full flex-nowrap items-start gap-1")
        editor.set_visibility(False)


def allowed(row):
    state = row["state"]
    if state == "delivery_disputed":
        return ["resend_ack", "redeliver"] if row["manage"] else []
    if state in ("approved", "preparing") and not row.get("in_storage", True):
        return []
    actions = list(STEPS.get(state, ())) if row["can_fulfil"] else []
    if state not in ("in_transit", "on_loan"):
        return actions
    if row["manage"] and not row["requested_extension"] and not row["recalled_at"]:
        if state == "on_loan":
            actions.append("recall")
        actions.append("extend")
    if row["requested_extension"] and (
        row["decide"] if row["referred"] else row["manage"]
    ):
        if not row["own"] or row["governance"]:
            actions.append("approve_extension")
        actions.append("reject_extension")
    return actions


def form(
    page,
    rows,
    action,
    *,
    recipient=False,
    partial_dispatch=False,
    first=None,
    parent=None,
    notes=None,
):
    from .physical_picklist import pick_list, preview
    from .physical_dispatch_dates import dispatch_issue, schedule
    from .locale_services import current_locale_context

    if action in RETURN_ACTIONS:
        from .physical_returns import ReturnDialog

        return ReturnDialog(page, rows, action, parent, notes)
    scan = {}
    receipt = {}
    inputs = {}
    verification = None
    handover = action == "handover"
    delivery_preview = handover or action in RECEIPT_ACTIONS
    by_id = {row["id"]: row for row in rows}
    selected = refs(rows)
    line = rows[0]
    group = line["request_id"]
    delivery = delivery_preview or action in ("dispatch", "failed_delivery")
    pick = action == "pick"
    prompt = explanation_key(action, rows)
    mandatory = {"next_action"} if action == "extend" else {"reason", "next_action"}
    decision = action in DEADLINE_ACTIONS
    preview_panel = None
    if decision:
        success, icon = DEADLINE_ACTIONS[action]
        note_key = action, tuple(sorted((r["id"], r["version"]) for r in selected))
        if notes is None:
            notes = {}
    title = tr("group_picklist") if pick else label_for(action)
    scene = "pick" if pick else "van" if delivery else "return"
    checked = set()
    save = None
    submitting = False
    starting_scan = False

    def refresh():
        if save is None or save._deleted:
            return
        now = datetime.now(timezone.utc)
        can_dispatch = action != "dispatch" or not any(
            dispatch_issue(row, now) for row in rows
        )
        ready = all((inputs[k].value or "").strip() for k in mandatory & inputs.keys())
        if verification is not None:
            ready = ready and verification.value
        if scan:
            ready = ready and scan["step"] == "review"
        if preview_panel is not None:
            ready = ready and preview_panel.ready
        if pick:
            n = len(checked) if not scan else sum(i["scanned"] for i in scan["lines"])
            save.text = tr("group_confirm_pick") + f" ({n})"
            ready = ready and bool(n)
        save.set_enabled(
            bool(ready and can_dispatch and not submitting and not starting_scan)
        )

    session_path = BASE + "/handling-scans/"
    lock = asyncio.Lock()
    with (
        page.container,
        ui.dialog().on("hide", lambda: dialog.clear()) as dialog,
        ui.card()
        .props(f"data-loan-form={action}")
        .classes(
            CARD
            + (
                " !gap-3 !p-4"
                if decision or pick or delivery_preview or action == "dispatch"
                else ""
            )
        ),
    ):
        with banner(
            scene,
            title,
            (
                None
                if decision or delivery_preview
                else line["purpose"] if pick else tr("group_applies")
            ),
            line,
            len(rows),
            hide_mobile_art=decision or delivery_preview,
        ):
            if decision or delivery_preview:
                if len({r["state"] for r in rows}) == 1:
                    badge(line["state"])
                else:
                    ui.badge(
                        tr("group_mixed"), color="purple-1", text_color="purple-10"
                    )
            if pick:

                async def show_pdf():
                    await preview(page, rows, dialog, printer)

                printer = ui.button(
                    tr("pick_print_list"), icon="print", on_click=show_pdf
                ).props("unelevated no-caps data-print-picklist")
            close_button = (
                ui.button(icon="close", on_click=dialog.close)
                .props("round flat")
                .tooltip(t("close"))
            )
        if partial_dispatch:
            warning(tr("group_partial"))
        if delivery or pick:
            with ui.element("div").classes(
                "w-full grid grid-cols-1 gap-2 "
                + ("sm:grid-cols-3" if pick or handover else "sm:grid-cols-2")
            ):
                if pick:
                    fact(
                        "group_worker",
                        page.user["name"],
                        (
                            line["site_name"]
                            if len({r["site_id"] for r in rows}) == 1
                            else tr("group_varies")
                        ),
                    )
                fact(
                    "recipient",
                    (
                        line["recipient"]
                        if len({r["recipient_id"] for r in rows}) == 1
                        else tr("group_recipients")
                    ),
                    (
                        line["instructions"]
                        if len({r["instructions"] for r in rows}) == 1
                        else tr("group_varies")
                    ),
                )
                if handover:
                    delivery_location(rows, inputs)
                if action == "dispatch":
                    inputs["taken_to"] = (
                        ui.textarea(tr("delivery_location"))
                        .props("outlined dense autogrow data-delivery-location-input")
                        .classes("w-full min-w-0")
                    )
                else:
                    same = len({(r["starts_at"], r["ends_at"]) for r in rows}) == 1
                    fact(
                        "window",
                        (
                            page.format_time(line["starts_at"])
                            if same
                            else tr("group_varies")
                        ),
                        (page.format_time(line["ends_at"]) + " · " if same else "")
                        + current_locale_context()[1],
                    )
        if pick or action == "dispatch":
            tick = schedule(page, rows, dialog, pick, lambda: checked, refresh)
        if pick:
            panel = pick_list(page, rows, first or rows, checked, refresh)
        if delivery_preview:
            from .physical_loan_items import HandoverPreview

            if action == "acknowledge":
                verification = ui.checkbox(tr("group_received")).props("data-confirm-receipt")
            elif action == "non_receipt":
                warning(tr("dispute_notice"))
            elif action in ("resend_ack", "redeliver"):
                ui.label(tr("resolution_note")).classes("text-sm text-slate-600")
            else:
                ui.label(tr("receipt_pending")).classes("text-sm text-slate-600")
        if handover:
            name = line["recipient"]
            statement = (
                tr("handover_one", name=name)
                if len(rows) == 1
                else tr("handover_all", name=name, count=len(rows))
            )
            verification = (
                ui.checkbox(statement)
                .props("data-verify-delivery")
                .classes(
                    "w-full rounded-lg bg-sky-50 px-2 py-1 text-sm font-semibold text-sky-950"
                )
            )
        if delivery_preview:
            preview_panel = HandoverPreview(page, dialog, rows, selected, refresh, action)
        elif not pick and not decision:
            for row in rows:
                item_card(row)

        if action in ("extend", "failed_delivery", "non_receipt", "resend_ack", "redeliver"):
            required_note()

        def field(key):
            required = key in mandatory
            inputs[key] = (
                ui.textarea(
                    tr(prompt if key == "reason" else key) + (" *" if required else "")
                )
                .props(
                    "outlined dense autogrow"
                    + (" aria-required=true" if required else "")
                )
                .classes("w-full")
            )

        if decision:
            from .physical_extension import ExtensionPreview

            preview_panel = ExtensionPreview(
                page, dialog, rows, selected, refresh, action
            )
        self_approval_notice(action, rows)
        if decision and prompt:
            with ui.row().classes(
                "w-full items-center justify-between gap-1"
            ) as question:
                ui.label(tr(prompt) + " *").classes("font-bold text-sm")
                if len(rows) > 1:
                    ui.label(
                        tr("ext_both")
                        if len(rows) == 2
                        else tr("ext_scope", count=len(rows))
                    ).classes("text-xs text-slate-600")
            inputs["reason"] = (
                ui.textarea(value=notes.pop(note_key, ""))
                .props(
                    "outlined dense rows=2 maxlength=480 aria-required=true data-extension-reason"
                )
                .classes("w-full")
            )
            inputs["reason"].props["aria-label"] = tr(prompt)
            if action == "recall":

                def check_deadline():
                    if explanation_key(action, rows) is None:
                        clock.deactivate()
                        question.set_visibility(False)
                        inputs.pop("reason").set_visibility(False)
                        refresh()

                clock = ui.timer(2, check_deadline)
        elif prompt:
            field("reason")
        if pick:
            ui.label(tr("group_unchecked")).classes("text-xs text-slate-600")
        if not recipient and action in ("dispatch", "return_transit"):
            if action == "return_transit":
                field("taken_to")
            inputs["custodian_id"] = page.selector(
                "custodians",
                "optional_custodian",
                f"{BASE}/lines/{rows[0]['id']}/handling-options/custodians",
            )
        if action in ("failed_delivery", "redeliver"):
            field("next_action")
        for key in mandatory & inputs.keys():
            inputs[key].on_value_change(refresh)
        if verification is not None:
            verification.on_value_change(refresh)
        if action == "extend":
            deadline = page.date_input("requested_extension", required=True)
        error = ui.label().props("role=alert").classes("text-negative empty:hidden")

        def update(data):
            scan.update(data)
            if pick:
                panel.set_visibility(False)
            progress.text = (
                t("scan_step_" + data["step"])
                + " · "
                + str(sum(i["scanned"] for i in data["lines"]))
                + " / "
                + str(len(rows))
            )
            if handover:
                preview_panel.update_scans(data["lines"])
                if data["recipient_verified"]:
                    verification.set_value(True)
                    verification.disable()
            else:
                show_observations(data)
            frame.set_visibility(data["step"] in ("items", "space", "badge"))
            finish.set_visibility(data["step"] == "items")
            refresh()
            begin.set_visibility(False)
            cancel_scans.set_visibility(True)
            if frame.visible:
                frame.run_method("focus")

        def show_observations(data):
            observations.clear()
            with observations:
                for observed in data["lines"]:
                    row = by_id[observed["id"]]
                    parts = [
                        row["unit_code"] or row["aggregation_number"],
                        t("scan_found" if observed["scanned"] else "scan_unscanned"),
                    ]
                    parts.extend(
                        value
                        for value in (
                            observed["destination_address"],
                            observed["box_code"],
                        )
                        if value
                    )
                    ui.label(" · ".join(parts)).props("dir=auto")

        async def begin_scan():
            nonlocal starting_scan
            if submitting or starting_scan or scan:
                return
            starting_scan = True
            begin.disable()
            refresh()
            async with lock:
                try:
                    data = await page.api.request(
                        "PUT",
                        session_path + str(uuid4()),
                        json=dict(action=action, lines=selected),
                    )
                    if dialog.value and page.active():
                        update(data)
                        error.text = ""
                except ApiError as exc:
                    if dialog.value and page.active():
                        error.text = error_text(exc, page.on_error)
                finally:
                    starting_scan = False
                    if not begin._deleted:
                        begin.enable()
                        refresh()

        async def scan_input(event):
            async with lock:
                if not scan:
                    return
                payload = dict(
                    event.args, event_id=str(uuid4()), version=scan["version"]
                )
                try:
                    try:
                        data = await page.api.request(
                            "POST", session_path + scan["id"] + "/input", json=payload
                        )
                    except ApiError as exc:
                        if exc.status_code not in (0, 502, 503, 504):
                            raise
                        data = await page.api.request(
                            "POST", session_path + scan["id"] + "/input", json=payload
                        )
                    update(data)
                    error.text = ""
                except ApiError as exc:
                    error.text = error_text(exc, page.on_error)

        async def advance(operation):
            async with lock:
                try:
                    data = await page.api.request(
                        "POST",
                        session_path + scan["id"] + "/step",
                        json=dict(version=scan["version"], action=operation),
                    )
                    if operation == "cancel":
                        dialog.close()
                    else:
                        update(data)
                    error.text = ""
                except ApiError as exc:
                    error.text = error_text(exc, page.on_error)

        if not recipient and action in SCANNABLE:
            with ui.row().classes("items-center"):
                begin = ui.button(
                    tr("use_scanner"), icon="qr_code_scanner", on_click=begin_scan
                ).props("outline no-caps")
                label_button(page.api, "worker", None, page.on_error)
            if action == "handover":
                ui.label(tr("scan_help_" + action)).classes("text-sm text-slate-600")
            if not handover:
                observations = ui.column().classes("w-full gap-1")
            progress = ui.label().props("role=status aria-live=polite")
            frame = (
                ui.input(t("scan_input"))
                .props(
                    "outlined autocomplete=off data-scan-frame :input-style=\"{direction: 'ltr'}\""
                )
                .classes("w-full")
            )
            frame.on("keydown", scan_input, js_handler=FRAME)
            finish = ui.button(
                tr("finish_items"), on_click=lambda: advance("finish")
            ).props("outline no-caps")
            cancel_scans = ui.button(
                tr("discard_scans"), on_click=lambda: advance("cancel")
            ).props("flat no-caps")
            for control in (frame, finish, cancel_scans):
                control.set_visibility(False)

        async def confirm():
            nonlocal submitting
            if (
                submitting
                or starting_scan
                or (preview_panel is not None and not preview_panel.ready)
            ):
                return
            if action == "dispatch":
                tick()
                if not save.enabled:
                    return
            if any(
                not (inputs[key].value or "").strip()
                for key in mandatory & inputs.keys()
            ) or (verification is not None and not verification.value):
                error.text = t("value_required")
                return
            payload = {k: v.value for k, v in inputs.items() if v.value}
            if action in ("dispatch", "handover"):
                place = payload.pop("taken_to", "").strip()
                if place and (
                    not handover or any(r.get("taken_to") != place for r in rows)
                ):
                    payload["taken_to"] = place
            if not (payload.get("reason") or "").strip():
                payload.pop("reason", None)
            lines = [dict(s) for s in selected]
            if scan:
                if scan["step"] != "review":
                    return
                lines = [
                    {k: i[k] for k in ("id", "version", "space_id", "box_id")}
                    for i in scan["lines"]
                ]
                payload["scan_session_id"] = scan["id"]
            elif pick:
                lines = [s for s in lines if s["id"] in checked]
                if not lines:
                    error.text = tr("group_check_required")
                    return
            if handover:
                payload["recipient_id"] = line["recipient_id"]
            try:
                if action == "extend":
                    payload["deadline"] = date_filter(
                        deadline[0].value, deadline[1].value
                    )
                payload.update(action=action, lines=lines)
                if payload != receipt.get("payload"):
                    receipt.update(key=str(uuid4()), payload=payload)
                submitting = True
                if decision or delivery_preview:
                    dialog.props("persistent")
                    close_button.disable()
                    back_button.disable()
                save.disable()
                await page.api.request(
                    "POST",
                    f"{BASE}/groups/{group}/"
                    + ("recipient" if recipient else "handling"),
                    json=dict(command_id=receipt["key"], **payload),
                )
            except ApiError as exc:
                error.text = error_text(exc, page.on_error)
                return
            finally:
                submitting = False
                if not save._deleted:
                    if decision or delivery_preview:
                        dialog.props(remove="persistent")
                        close_button.enable()
                        back_button.enable()
                    refresh()
            dialog.close()
            if parent is not None:
                parent.close()
            if page.active():
                await page.table.load()
                if page.active():
                    if decision:
                        if action == "approve_extension":
                            outcome = tr(
                                "ext_new",
                                date=page.format_time(rows[0]["requested_extension"]),
                            )
                        elif len({r["due_at"] for r in rows}) == 1:
                            outcome = (
                                tr("ext_current")
                                + " · "
                                + page.format_time(rows[0]["due_at"])
                            )
                        else:
                            outcome = tr("loan_unchanged")
                        await page.show_group(
                            group,
                            feedback=" · ".join(
                                (tr(success), item_count(len(rows)), outcome)
                            ),
                        )
                    else:
                        await page.show_group(group)

        async def back():
            if decision:
                if submitting:
                    return
                if "reason" in inputs:
                    notes[note_key] = inputs["reason"].value
            dialog.close()
            if parent is None and page.active():
                await page.show_group(group)

        with ui.row().classes(FOOT):
            back_button = ui.button(tr("route_back"), on_click=back).props(
                "flat no-caps"
            )
            if decision:
                back_button.icon = (
                    "arrow_back" if arrow() == "chevron_right" else "arrow_forward"
                )
            label = (
                tr("group_confirm_pick")
                if pick
                else (
                    tr("group_together")
                    if action == "dispatch" and len(rows) > 1
                    else (
                        title
                        if recipient or delivery_preview or len(rows) > 1
                        else tr("confirm")
                    )
                )
            )
            if decision:
                label = f"{title} ({len(rows)})"
            save = ui.button(
                label,
                icon=icon if decision else "check",
                color="negative" if action in ("reject_extension", "non_receipt") else "primary",
                on_click=confirm,
            ).props("no-caps unelevated data-confirm-handling")
        refresh()
        if pick or action == "dispatch":
            tick()
            ui.timer(2, tick)
    dialog.open()
