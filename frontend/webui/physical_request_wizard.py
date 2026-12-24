"""Create a request or amend an existing request item."""

from datetime import datetime, timezone
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .disposition.screens import date_filter
from .i18n_catalogue import render_message
from .locale_services import current_locale_context
from .physical_request_picker import Picker
from .physical_request_views import (
    BASE,
    CARD,
    DATE_FIELDS,
    explanation_key,
    FOOT,
    GRID,
    LINE,
    PANEL,
    arrow,
    field,
    heading,
    identity,
    steps,
    tr,
)
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t


def time_fields(page, line):
    with ui.row().classes("w-full items-center gap-2"):
        ui.icon("event", color="primary", size="21px")
        ui.label(tr("window")).classes("font-bold")
        ui.space()
        ui.label(current_locale_context()[1]).props("dir=ltr").classes(
            "text-xs text-slate-600"
        )
    with ui.element("div").classes(GRID):
        dates = {
            key: page.date_input(key, line.get(key) if line else None, required=True)
            for key in DATE_FIELDS
        }
        ui.label(tr("dates_hint")).classes("text-sm text-slate-600 self-center")
    return dates


def read_window(dates, *, create=False, original=None):
    result = {
        key: date_filter(control.value, fold.value)
        for key, (control, fold) in dates.items()
    }
    if not all(result.values()):
        raise ApiError(422, {"code": "request_invalid_dates"})
    # The controls show minutes. Keep the full instant for each unchanged value.
    if original:
        for key in DATE_FIELDS:
            if original.get(key):
                saved = datetime.fromisoformat(original[key]).astimezone(timezone.utc)
                if saved.replace(second=0, microsecond=0) == datetime.fromisoformat(result[key]):
                    result[key] = saved.isoformat().replace("+00:00", "Z")
    start, end, due = (datetime.fromisoformat(result[k]) for k in DATE_FIELDS)
    if create and (start >= end or end < datetime.now(timezone.utc)):
        raise ApiError(422, {"code": "req_submission_window"})
    if not start <= end < due:
        raise ApiError(422, {"code": "request_invalid_dates"})
    return result


def required_note():
    ui.label(
        render_message("webui.open_editor.label.required_fields_73ed8b5b")
    ).classes("text-xs text-slate-500")


def reason_input(key, required=True):
    return (
        ui.textarea(tr(key) + (" *" if required else ""))
        .props(
            "outlined dense autogrow data-explanation"
            + (" aria-required=true" if required else "")
        )
        .classes("w-full")
    )


def request_form(page, line=None):
    create = line is None
    action = "submit" if create else "amend"
    receipt = {}
    with (
        page.container,
        ui.dialog() as dialog,
        ui.card().classes(CARD).props("data-request-form=" + action),
    ):

        def active():
            return page.active() and dialog.value and not dialog._deleted

        eyebrow = heading(dialog, tr("new" if create else "amend"), "folder_copy")
        progress = ui.column().classes("w-full")
        with ui.column().classes("w-full gap-4") as people:
            required_note()
            items = Picker(
                page,
                active,
                "items",
                (
                    []
                    if create
                    else [
                        dict(
                            id=line["aggregation_id"],
                            title=line["title"],
                            aggregation_number=line["aggregation_number"],
                        )
                    ]
                ),
                single=not create,
            )
            ui.separator()
            recipient = Picker(
                page,
                active,
                "recipients",
                [
                    (
                        page.user
                        if create or line["recipient_id"] == page.user["id"]
                        else dict(id=line["recipient_id"], name=line["recipient"])
                    )
                ],
                items=items,
            )
        with ui.column().classes("w-full gap-4") as delivery:
            required_note()
            dates = time_fields(page, line)
            if create:
                purpose = (
                    ui.textarea(tr("purpose") + " *", placeholder=tr("purpose_hint"))
                    .props("outlined dense stack-label rows=2 aria-required=true")
                    .classes("w-full")
                )
                instructions = (
                    ui.textarea(
                        tr("instructions") + " " + tr("optional"),
                        placeholder=tr("instructions_hint"),
                    )
                    .props("outlined dense stack-label rows=2")
                    .classes("w-full")
                )
            else:
                prompt = explanation_key(action, [line])
                reason = reason_input(prompt) if prompt else None
        review = ui.column().classes("w-full gap-3")
        error = ui.label("").props("role=alert").classes("text-negative empty:hidden")
        foot = ui.row().classes(FOOT)

        def selection():
            if not items.selected or not recipient.selected:
                raise ApiError(422, {"code": "value_required"})
            return dict(
                aggregation_ids=list(items.selected),
                recipient_id=next(iter(recipient.selected)),
            )

        def payload():
            selected = selection()
            window = read_window(dates, create=create, original=line)
            required = purpose if create else reason
            if required is not None and not (required.value or "").strip():
                raise ApiError(422, {"code": "value_required"})
            if create:
                return dict(
                    **window,
                    **selected,
                    purpose=purpose.value.strip(),
                    instructions=(instructions.value or "").strip(),
                )
            return dict(
                action=action,
                **({"reason": reason.value.strip()} if reason is not None else {}),
                version=line["version"],
                window=window,
                recipient_id=selected["recipient_id"],
                aggregation_id=selected["aggregation_ids"][0],
            )

        def edit_section(key, step):
            with ui.row().classes(LINE):
                ui.label(tr(key)).classes("font-bold text-base")
                ui.space()
                ui.button(t("edit"), icon="edit", on_click=partial(go, step)).props(
                    f"flat dense no-caps data-edit={step}"
                )

        def summary(data):
            review.clear()
            with review:
                edit_section("participants", 0)
                with ui.column().classes(PANEL + " gap-2 max-h-52 overflow-y-auto"):
                    for item in items.selected.values():
                        with ui.row().classes(LINE):
                            identity(item)
                            if item.get("medium"):
                                ui.badge(
                                    tr(item["medium"]),
                                    color="blue-grey-1",
                                    text_color="blue-grey-9",
                                )
                    ui.separator()
                    with ui.row().classes(LINE):
                        identity(next(iter(recipient.selected.values())), True)
                        ui.label(tr("recipient")).classes("text-xs text-slate-600")
                edit_section("delivery", 1)
                with ui.element("div").classes(GRID):
                    for key in DATE_FIELDS:
                        field(tr(key), page.format_time(data.get("window", data)[key]))
                    for key in ("purpose", "instructions", "reason"):
                        if data.get(key):
                            field(tr(key), data[key], True)
                with ui.row().classes(
                    LINE + " bg-blue-50 rounded-lg p-3 text-blue-900 text-sm"
                ):
                    ui.icon("info", size="20px", color="primary")
                    ui.label(tr("review_help")).classes("min-w-0 flex-1")

        async def advance(index, button):
            if not active() or not button.enabled:
                return
            button.disable()
            error.text = ""
            try:
                if index == 0:
                    items.hide()
                    recipient.hide()
                    selected = selection()
                    await page.api.request(
                        "POST", BASE + "/check-selection", json=selected
                    )
                    if active() and selected == selection():
                        go(1)
                elif index == 1:
                    summary(payload())
                    go(2)
                else:
                    data = payload()
                    if data != receipt.get("body"):
                        receipt.update(body=data, key=str(uuid4()))
                    path = BASE if create else f"{BASE}/lines/{line['id']}/decisions"
                    result = await page.api.request(
                        "POST", path, json=dict(**data, command_id=receipt["key"])
                    )
                    if page.active():
                        await page.table.load(reset=create)
                    if active():
                        dialog.close()
                        await page.show(
                            result["line_ids"][0] if create else result["id"]
                        )
            except ApiError as exc:
                if active():
                    error.text = (
                        tr("check_failed")
                        if index == 0 and exc.status_code == 404
                        else error_text(exc, page.on_error)
                    )
            finally:
                if not button._deleted:
                    button.enable()

        def go(index):
            error.text = ""
            eyebrow.text = tr("step", number=index + 1)
            progress.clear()
            with progress:
                steps(("participants", "delivery", "check"), index)
            for i, part in enumerate((people, delivery, review)):
                part.set_visibility(i == index)
            foot.clear()
            with foot:
                ui.button(
                    t("previous") if index else tr("dismiss"),
                    on_click=partial(go, index - 1) if index else dialog.close,
                ).props("flat no-caps")
                label = (
                    "continue",
                    "review_request",
                    "submit" if create else "save_changes",
                )[index]
                button = ui.button(
                    tr(label),
                    icon="check" if index == 2 else None,
                    on_click=lambda: advance(index, button),
                ).props("unelevated no-caps data-advance")
                if index != 2:
                    button.props("icon-right=" + arrow())

        go(0)
    dialog.open()
