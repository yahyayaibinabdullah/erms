"""Check the delivery schedule before a worker starts or confirms dispatch."""

from datetime import datetime, timezone
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .locale_services import current_locale_context
from .physical_delivery_window import dispatch_issue
from .physical_request_group_views import banner, fact, refs
from .physical_request_views import BASE, CARD, FOOT, DATE_FIELDS, tr
from .physical_request_wizard import read_window
from .physical_return_date import duration
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t


def offered(row):
    """Keep a worker suggestion separate from the requester's original dates."""
    if row.get("action") != "request_dates":
        return row
    return dict(
        row,
        **dict(
            zip(
                DATE_FIELDS,
                (row["proposed_start"], row["proposed_end"], row["proposed_return"]),
            )
        ),
    )


def terms(page, row):
    if row.get("approved_deadline"):
        return page.format_time(row["approved_deadline"])
    return (
        duration(row.get("approved_days") or row["loan_days"])
        + " · "
        + tr("return_at_dispatch")
    )


def change_dates(page, rows, parent, previous=None):
    line = rows[0]
    key = line["request_id"]
    direct = sum(bool(row.get("manage")) for row in rows)
    if direct == len(rows):
        hint, send, sent = tr("direct_dates"), "direct_send", "direct_sent"
    elif direct:
        hint = tr("mixed_dates", count=direct, total=len(rows))
        send, sent = "mixed_send", "mixed_sent"
    else:
        hint, send, sent = tr("pick_hold"), "pick_send", "pick_sent"
    defaults = dict(line, return_at=line.get("approved_deadline") or line["return_at"])
    receipt = {}
    saving = False

    def ready():
        return not saving and (reason is None or bool((reason.value or "").strip()))

    async def submit():
        nonlocal saving
        if not ready():
            return
        saving = True
        save.disable()
        try:
            payload = dict(
                action="request_dates",
                **({"reason": reason.value.strip()} if reason is not None else {}),
                lines=refs(rows),
                window=read_window(dates, original=defaults),
            )
            if receipt.get("payload") != payload:
                receipt.update(payload=payload, command_id=str(uuid4()))
            await page.api.request(
                "POST",
                f"{BASE}/groups/{key}/decisions",
                json=dict(command_id=receipt["command_id"], **payload),
            )
        except ApiError as exc:
            if not dialog._deleted:
                error.text = error_text(exc, page.on_error)
            return
        finally:
            saving = False
            if not save._deleted:
                save.set_enabled(ready())
        dialog.close()
        if previous:
            previous.close()
        parent.close()
        if page.active():
            # A worker can lose access when the items return to review.
            ui.notify(tr(sent), type="positive")
            await page.table.load()

    with (
        page.container,
        ui.dialog().props("persistent") as dialog,
        ui.card().classes(CARD).props("data-request-dates"),
    ):
        with banner("van", tr("request_dates"), line["purpose"], line, len(rows)):
            ui.button(icon="close", on_click=dialog.close).props("flat round").tooltip(
                t("close")
            )
        with ui.row().classes(
            "w-full p-3 bg-blue-50 rounded-lg items-center gap-2 text-sky-950"
        ):
            ui.icon("event", color="primary")
            ui.label(hint).classes("flex-1 text-sm")
        ui.label(" · ".join(r["aggregation_number"] for r in rows)).props(
            "dir=ltr"
        ).classes("text-primary font-bold text-sm break-words max-h-20 overflow-auto")
        with ui.row().classes("w-full justify-between gap-2"):
            fact(
                "window",
                page.format_time(line["starts_at"]),
                page.format_time(line["ends_at"]),
            )
            fact("route_terms", terms(page, line))
        ui.label(tr("pick_new") + " · " + current_locale_context()[1]).classes(
            "font-bold"
        )
        with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-3 gap-2"):
            dates = {
                k: page.date_input(k, defaults[k], required=True)
                for k in DATE_FIELDS
            }
        # Show a cause only when it applies to the complete selection.
        now = datetime.now(timezone.utc)
        issues = {
            issue[0] if (issue := dispatch_issue(row, now)) else None for row in rows
        }
        cause = ""
        if issues == {"pick_missed"}:
            cause = tr("dates_missed")
        elif issues == {"pick_return_passed"}:
            cause = tr("dates_passed")
        reason = None
        if cause:
            ui.label(cause).props("data-date-cause")
        else:
            reason = ui.textarea(tr("why_dates") + " *").classes("w-full").props(
                "outlined dense rows=2 maxlength=480 aria-required=true data-date-reason"
            )
        error = ui.label().props("role=alert").classes("text-negative empty:hidden")
        with ui.row().classes(FOOT):
            back = ui.button(tr("route_back"), on_click=dialog.close).props(
                "flat no-caps data-dates-back"
            )
            save = ui.button(tr(send), icon="send", on_click=submit).props(
                "unelevated no-caps data-dates-send"
            )
            save.set_enabled(ready())
        if reason is not None:
            reason.on_value_change(lambda: save.set_enabled(ready()))
    dialog.open()


def schedule(page, rows, dialog, picking, selection, refresh):
    """Show dates in the working time zone. Keep the original inputs mounted."""

    def selected():
        chosen = selection()
        return [r for r in rows if r["id"] in chosen] if chosen else rows

    def summary():
        selected_rows = selected()
        with (
            page.container,
            ui.dialog() as detail,
            ui.card().classes(CARD).props("data-delivery-summary"),
        ):
            with banner(
                "van", tr("pick_dates"), rows[0]["purpose"], rows[0], len(selected_rows)
            ):
                ui.button(icon="close", on_click=detail.close).props(
                    "flat round"
                ).tooltip(t("close"))
            show_terms(selected_rows)
            with ui.row().classes(FOOT):
                ui.button(tr("route_back"), on_click=detail.close).props("flat no-caps")
                ui.button(
                    tr("request_dates"),
                    icon="date_range",
                    on_click=lambda: change_dates(page, selected_rows, dialog, detail),
                ).props("outline no-caps data-change-dates")
        detail.open()

    def show_terms(group):
        line = group[0]
        with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 gap-2"):
            fact(
                "pick_now",
                page.format_time(datetime.now(timezone.utc).isoformat()),
                current_locale_context()[1],
            )
            fact(
                "route_terms",
                (
                    terms(page, line)
                    if len({terms(page, r) for r in group}) == 1
                    else tr("group_varies")
                ),
            )
            for field in ("starts_at", "ends_at"):
                fact(
                    field,
                    (
                        page.format_time(line[field])
                        if len({r[field] for r in group}) == 1
                        else tr("group_varies")
                    ),
                )
        if len({(r["starts_at"], r["ends_at"], terms(page, r)) for r in group}) > 1:
            with ui.column().classes("w-full gap-1 max-h-44 overflow-auto"):
                for row in group:
                    fact(
                        "item",
                        row["aggregation_number"],
                        " · ".join(
                            [
                                page.format_time(row["starts_at"]),
                                page.format_time(row["ends_at"]),
                                terms(page, row),
                            ]
                        ),
                    )

    last_issues = None

    def tick():
        nonlocal last_issues
        now = datetime.now(timezone.utc)
        issues = list(
            dict.fromkeys(issue for r in rows if (issue := dispatch_issue(r, now)))
        )
        if issues == last_issues:
            return
        last_issues = issues
        hint.text = "  ".join(
            tr(k) + "  " + page.format_time(value) for k, value in issues
        ) or tr("pick_open")
        if picking and issues and all(k == "pick_early" for k, _ in issues):
            hint.text = tr("pick_now_allowed") + " " + hint.text
        active.set_visibility(bool(issues) or picking)
        active.classes(
            remove="bg-amber-50 text-amber-950 bg-sky-50 text-sky-950",
            add="bg-amber-50 text-amber-950" if issues else "bg-sky-50 text-sky-950",
        )
        refresh()

    with (
        ui.row()
        .classes(
            "w-full rounded-lg border border-slate-200 px-3 py-2 gap-2 items-center"
        )
        .props("data-dispatch-timing role=status") as active
    ):
        ui.icon("schedule", size="20px")
        hint = ui.label().classes("min-w-[160px] flex-1 text-sm font-semibold")
        if picking:
            ui.button(tr("pick_view_dates"), on_click=summary).props(
                "flat dense no-caps data-view-dates"
            )
    if not picking:
        show_terms(rows)
        ui.button(
            tr("request_dates"),
            icon="date_range",
            on_click=lambda: change_dates(page, rows, dialog),
        ).props("outline no-caps self-end data-change-dates")
    return tick
