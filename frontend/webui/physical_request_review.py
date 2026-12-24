"""Collect one decision for the selected items. Keep the form open during paging."""

from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .disposition.screens import date_filter
from .physical_request_views import (
    BASE,
    DATE_FIELDS,
    ICONS,
    arrow,
    explanation_key,
    self_approval_notice,
    tr,
)
from .physical_request_wizard import read_window
from .physical_return_date import duration
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t

HINT = "text-xs text-slate-600"
DECISIONS = ("approve", "refer", "reject", "propose")


def reviewable(row):
    return row["state"] in ("submitted", "under_review") and row["manage"]


def preview(row):
    """Use a copy for the review. Keep the original state and version for Cancel."""
    return dict(row, state="under_review") if reviewable(row) else row


def decision_panel(
    page, group, action, members, back, saved, set_saving, note="", receipt=None
):
    """Return a function that updates the scope without replacing the input fields."""
    from .physical_request_group_views import refs

    url = f"{BASE}/groups/{group}"
    line = members[0]
    receipt = receipt if receipt is not None else {}
    generation = 0
    ready = action != "refer"
    saving = False
    commit = tr("route_send" if action == "refer" else "review_confirm_" + action)
    prompt = explanation_key(action, members)
    required = bool(prompt and action not in ("propose", "refer"))

    def entered():
        return (reason.value or "").strip() if reason is not None else ""

    def validate():
        save.set_enabled(ready and not saving and (not required or bool(entered())))

    def remember():
        error.text = ""
        validate()

    async def load_people(offset=0):
        nonlocal generation, ready
        generation += 1
        ticket = generation
        ready = False
        validate()
        people.disable()
        routing.clear()
        try:
            data = await page.api.request(
                "POST",
                url + "/approvers",
                json=dict(lines=refs(members)),
                params=dict(offset=offset, limit=25),
            )
        except ApiError as exc:
            if ticket == generation and not panel._deleted:
                error.text = error_text(exc, page.on_error)
            return
        if ticket != generation or panel._deleted or not page.active():
            return
        count = data["total"]
        choices = {0: f'{tr("route_all")} ({count})'} if count > 1 else {}
        choices.update({r["id"]: f'{r["name"]} · {r["role"]}' for r in data["items"]})
        choice = people.value
        if choice is None and choices:
            choice = next(iter(choices))
        if choice not in choices:
            choice = None
        people.set_options(choices, value=choice)
        people.set_enabled(bool(choices))
        with routing:
            if not count:
                ui.label(tr("route_none")).classes("font-bold text-amber-900")
                ui.label(tr("group_common")).classes(HINT)
            elif count > 25:
                ui.button(
                    t("previous"), on_click=partial(load_people, offset - 25)
                ).props("flat dense no-caps").set_enabled(offset > 0)
                ui.label(
                    tr(
                        "review_range",
                        first=offset + 1,
                        last=offset + len(data["items"]),
                        total=count,
                    )
                ).classes(HINT)
                ui.button(t("next"), on_click=partial(load_people, offset + 25)).props(
                    "flat dense no-caps"
                ).set_enabled(offset + 25 < count)
        change_person()

    def change_person():
        nonlocal ready
        ready = people.enabled and people.value is not None
        one.set_visibility(people.value == 0)
        remember()

    async def confirm():
        nonlocal saving
        if saving or not ready or (required and not entered()) or panel._deleted:
            return
        try:
            payload = dict(action=action, lines=refs(members))
            if entered():
                payload["reason"] = entered()
            if any(row["state"] == "submitted" for row in members):
                payload["begin_review"] = True
            if action == "refer":
                payload.update(
                    referral_site_id=line["site_id"],
                    referred_to_id=people.value or None,
                )
            elif action == "propose":
                payload["window"] = read_window(dates, original=defaults)
            elif action == "approve" and terms.value == "fixed":
                value = date_filter(deadline[0].value, deadline[1].value)
                if not value:
                    raise ApiError(422, {"code": "request_invalid_dates"})
                payload["approved_deadline"] = value
            if receipt.get("body") != payload:
                receipt.update(body=payload, key=str(uuid4()))
            saving = True
            set_saving(True)
            validate()
            await page.api.request(
                "POST",
                url + "/decisions",
                json=dict(**payload, command_id=receipt["key"]),
            )
        except ApiError as exc:
            if not panel._deleted:
                error.text = error_text(exc, page.on_error)
                saving = False
                set_saving(False)
                validate()
            return
        await saved(len(payload["lines"]))

    with (
        ui.column()
        .classes("w-full gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3")
        .props(f"data-request-form={action}") as panel
    ):
        with ui.row().classes("w-full items-center gap-2"):
            ui.icon(ICONS[action], size="19px")
            title = ui.label().classes("font-bold")
            numbers = ui.button(
                icon="expand_more",
                on_click=lambda: listing.set_visibility(not listing.visible),
            ).props("flat dense no-caps data-review-numbers")
            ui.space()
            one = ui.label(tr("review_one")).classes(HINT)
            one.set_visibility(False)
        listing = (
            ui.label()
            .props("dir=ltr")
            .classes("w-full text-sm max-h-20 overflow-y-auto break-words")
        )
        listing.set_visibility(False)
        if action == "refer":
            people = (
                ui.select({}, label=tr("review_person"), on_change=change_person)
                .props("outlined dense bg-color=white data-review-person")
                .classes("w-full")
            )
            routing = ui.row().classes("items-center gap-2 empty:hidden")
        elif action == "approve":
            with ui.element("div").classes(
                "w-full grid grid-cols-1 sm:grid-cols-2 gap-2"
            ):
                terms = (
                    ui.select(
                        {
                            "days": tr("review_term")
                            + " · "
                            + duration(line["loan_days"]),
                            "fixed": tr("review_deadline"),
                        },
                        value="days",
                        label=tr("route_terms"),
                    )
                    .classes("w-full")
                    .props("outlined dense bg-color=white data-return-options")
                )
                with (
                    ui.column()
                    .classes("w-full min-w-0 gap-0")
                    .bind_visibility_from(terms, "value", value="fixed")
                ):
                    deadline = page.date_input(
                        "return_date", line["return_at"], required=True
                    )
                    deadline[0].props("bg-color=white")
            ui.label(tr("review_dispatch")).classes(HINT).bind_visibility_from(
                terms, "value", value="days"
            )
            ui.label(
                tr("route_after") + " " + page.format_time(line["ends_at"])
            ).classes(HINT).bind_visibility_from(terms, "value", value="fixed")
        elif action == "propose":
            from .physical_dispatch_dates import offered

            defaults = offered(line)
            if line.get("action") == "request_dates":
                ui.label(tr("pick_pending")).classes("text-amber-900 font-semibold")
            with ui.element("div").classes(
                "w-full grid grid-cols-1 sm:grid-cols-3 gap-2"
            ):
                dates = {
                    k: page.date_input(k, defaults[k], required=True)
                    for k in DATE_FIELDS
                }
                for control, _ in dates.values():
                    control.props("bg-color=white")
            ui.label(tr("review_dates")).classes(HINT)
        elif action == "reject":
            warning = ui.label().classes("text-sm text-amber-900")
        self_approval_notice(action, members)
        reason = None
        if prompt:
            with ui.row().classes("w-full items-center justify-between gap-1"):
                ui.label(tr(prompt) + (" *" if required else "")).classes(
                    "text-sm font-bold"
                )
                hint = ui.label().classes(HINT)
            reason = (
                ui.textarea(value=note)
                .classes("w-full")
                .props(
                    "outlined dense rows=2 maxlength=480 bg-color=white data-review-reason"
                    + (" aria-required=true" if required else "")
                )
            )
            reason.props["aria-label"] = tr(prompt)
            reason.on_value_change(remember)
        error = ui.label().props("role=alert").classes("text-negative empty:hidden")
        with ui.row().classes("w-full items-center justify-between gap-1"):
            ui.button(
                tr("route_back"),
                icon="arrow_back" if arrow() == "chevron_right" else "arrow_forward",
                on_click=lambda: back(entered()),
            ).props("flat no-caps data-review-back")
            save = ui.button(
                icon="check",
                color="negative" if action == "reject" else "primary",
                on_click=confirm,
            ).props("unelevated no-caps data-save-decision")

    def update(rows):
        nonlocal members, ready, generation
        changed = refs(rows) != refs(members)
        members = rows
        count = len(rows)
        suffix = f" ({count})" if count > 1 else ""
        title.text = tr(action) + suffix
        save.text = commit + suffix
        numbers.text = tr("review_numbers", count=count)
        numbers.set_visibility(count > 1)
        if count == 1:
            listing.set_visibility(False)
        listing.text = "  ·  ".join(r["aggregation_number"] for r in rows)
        if required:
            hint.text = tr("review_reason", count=count) if count > 1 else ""
        if action == "reject":
            warning.text = (
                tr("review_close_many", count=count)
                if count > 1
                else tr("review_close")
            )
        if changed:
            error.text = ""
        if action == "refer" and (changed or not generation):
            generation += 1
            ready = False
            with panel:
                ui.timer(0.01, load_people, once=True)
        validate()

    update(members)
    return update
