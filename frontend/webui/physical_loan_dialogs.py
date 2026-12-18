"""Confirm custody changes for the request items that the worker selected."""

import asyncio
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .disposition.screens import date_filter
from .physical_request_views import BASE, CARD, FOOT, ICONS, heading, item_card, tr
from .physical_request_wizard import required_note
from .physical_scan_workbench import FRAME, error_text, label_button
from .physical_space_messages import space_text as t

STEPS = {
    "approved": ("pick", "dispatch"),
    "preparing": ("dispatch",),
    "in_transit": ("handover", "failed_delivery", "return_transit", "receive"),
    "on_loan": ("return_transit", "receive"),
    "return_in_transit": ("receive",),
    "received": ("reshelve",),
}
SCANNABLE = {"pick", "dispatch", "handover", "receive", "reshelve"}


def allowed(row):
    state = row["state"]
    actions = list(STEPS.get(state, ())) if row["can_fulfil"] else []
    if state in ("in_transit", "on_loan", "return_in_transit") and row["manage"]:
        actions.append("recall")
        if state != "return_in_transit":
            actions.append("extend")
    if row["requested_extension"] and (
        row["decide"] if row["referred"] else row["manage"]
    ):
        if not row["own"] or row["governance"]:
            actions.append("approve_extension")
        actions.append("reject_extension")
    return actions


def choose(page, rows):
    if not rows:
        return
    with (
        page.container,
        ui.dialog() as dialog,
        ui.card().classes(CARD),
    ):
        heading(dialog, tr("handle_selected"), "inventory_2")
        for row in rows:
            item_card(row)
        options = [k for k in allowed(rows[0]) if all(k in allowed(r) for r in rows)]
        if not options:
            ui.label(tr("no_common_action"))
        for action in options:

            def select(k=action):
                dialog.close()
                form(page, rows, k)

            ui.button(tr(action), icon=ICONS[action], on_click=select).props(
                "outline no-caps"
            )
        ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
    dialog.open()


def form(page, rows, action):
    scan = {}
    receipt = {}
    inputs = {}
    verified = {}
    by_id = {row["id"]: row for row in rows}
    selected = [dict(id=r["id"], version=r["version"]) for r in rows]
    session_path = BASE + "/handling-scans/"
    lock = asyncio.Lock()
    with (
        page.container,
        ui.dialog() as dialog,
        ui.card().props(f"data-loan-form={action}").classes(CARD),
    ):
        heading(dialog, tr(action), ICONS[action])
        for row in rows:
            item_card(row)
            if action == "handover":
                verified[row["id"]] = ui.checkbox(
                    tr("verify_recipient") + " · " + row["recipient"]
                )
            if action == "reshelve":
                verified[row["id"]] = ui.checkbox(
                    tr("verify_home")
                    + " · "
                    + " / ".join(
                        str(v) for v in (row["home_address"], row["home_box"]) if v
                    )
                )

        required_note()
        mandatory = {"reason", "condition", "next_action"}

        def field(key):
            required = key in mandatory
            inputs[key] = (
                ui.textarea(tr(key) + (" *" if required else ""))
                .props(
                    "outlined dense autogrow"
                    + (" aria-required=true" if required else "")
                )
                .classes("w-full")
            )

        field("reason")
        if action in ("dispatch", "handover", "return_transit"):
            field("taken_to")
        if action in ("dispatch", "return_transit"):
            inputs["custodian_id"] = page.selector(
                "custodians",
                "optional_custodian",
                f"{BASE}/lines/{rows[0]['id']}/handling-options/custodians",
            )
        if action == "failed_delivery":
            field("next_action")
        if action == "receive":
            field("condition")
            field("discrepancies")
            desk = page.selector(
                "spaces",
                "receiving_space",
                f"{BASE}/lines/{rows[0]['id']}/handling-options/spaces",
            )
        if action == "extend":
            deadline = page.date_input("requested_extension", required=True)
        if action in ("approve_extension", "reject_extension", "recall"):
            for row in rows:
                ui.label(tr("due_at") + " · " + page.format_time(row["due_at"]))
                if row["requested_extension"]:
                    ui.label(
                        tr("requested_extension")
                        + " · "
                        + page.format_time(row["requested_extension"])
                    )
        error = ui.label().props("role=alert").classes("text-negative empty:hidden")

        def update(data):
            scan.update(data)
            progress.text = (
                t("scan_step_" + data["step"])
                + " · "
                + str(sum(i["scanned"] for i in data["lines"]))
                + " / "
                + str(len(rows))
            )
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
            frame.set_visibility(data["step"] in ("items", "space", "badge"))
            finish.set_visibility(data["step"] == "items")
            if action == "handover" and data["recipient_verified"]:
                for box in verified.values():
                    box.set_value(True)
            if action == "reshelve" and data["step"] == "review":
                for box in verified.values():
                    box.set_value(True)
            save.set_enabled(data["step"] == "review")
            begin.set_visibility(False)
            cancel_scans.set_visibility(True)
            if action == "receive":
                desk.set_visibility(False)
            if frame.visible:
                frame.run_method("focus")

        async def begin_scan():
            async with lock:
                try:
                    data = await page.api.request(
                        "PUT",
                        session_path + str(uuid4()),
                        json=dict(action=action, lines=selected),
                    )
                    update(data)
                    error.text = ""
                except ApiError as exc:
                    error.text = error_text(exc, page.on_error)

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

        if action in SCANNABLE:
            with ui.row().classes("items-center"):
                begin = ui.button(
                    tr("use_scanner"), icon="qr_code_scanner", on_click=begin_scan
                ).props("outline no-caps")
                label_button(page.api, "worker", None, page.on_error)
            if action in ("handover", "receive", "reshelve"):
                ui.label(tr("scan_help_" + action)).classes("text-sm text-slate-600")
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
            if any(
                not (inputs[key].value or "").strip()
                for key in mandatory & inputs.keys()
            ) or any(not v.value for v in verified.values()):
                error.text = t("value_required")
                return
            payload = {k: v.value for k, v in inputs.items() if v.value}
            lines = [dict(s) for s in selected]
            if scan:
                if scan["step"] != "review":
                    return
                lines = [
                    {k: i[k] for k in ("id", "version", "space_id", "box_id")}
                    for i in scan["lines"]
                ]
                payload["scan_session_id"] = scan["id"]
            for line, row in zip(
                sorted(lines, key=lambda s: s["id"]),
                sorted(rows, key=lambda s: s["id"]),
            ):
                if action == "handover":
                    line["recipient_id"] = row["recipient_id"]
                if not scan and action == "reshelve":
                    line.update(space_id=row["home_id"], box_id=row["home_box_id"])
                if not scan and action == "receive":
                    line["space_id"] = desk.value
            try:
                if action == "extend":
                    payload["deadline"] = date_filter(
                        deadline[0].value, deadline[1].value
                    )
                payload.update(action=action, lines=lines)
                if payload != receipt.get("payload"):
                    receipt.update(key=str(uuid4()), payload=payload)
                save.disable()
                await page.api.request(
                    "POST",
                    BASE + "/handling",
                    json=dict(command_id=receipt["key"], **payload),
                )
            except ApiError as exc:
                error.text = error_text(exc, page.on_error)
                return
            finally:
                if not save._deleted:
                    save.enable()
            dialog.close()
            if page.active():
                page.table.table.selected = []
                await page.table.load()
                if len(rows) == 1:
                    await page.show(rows[0]["id"])

        with ui.row().classes(FOOT):
            ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
            save = ui.button(tr("confirm"), icon="check", on_click=confirm).props(
                "no-caps unelevated"
            )
    dialog.open()
