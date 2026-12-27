"""Show the same return terms in the physical request queue and the item dialog."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from html import escape

from nicegui import ui

from .locale_services import current_locale_context, month_label, utc_instant_to_working
from .physical_request_views import tr


@dataclass(frozen=True)
class ReturnDate:
    value: str
    label: str = ""
    icon: str = ""
    color: str = ""
    hint: str = ""
    instant: str | None = None


def duration(days: int) -> str:
    if days == 1:
        return tr("return_one")
    if days == 2:
        return tr("return_two")
    if 3 <= days % 100 <= 10:
        return tr("return_few", days=days)
    if days % 100 >= 11:
        return tr("return_many", days=days)
    return tr("return_other", days=days)


def deadline_hint(row) -> str:
    """Explain the deadline in the item dialog. The server supplies the deadline."""
    if row.get("state") in ("awaiting_acknowledgement", "delivery_disputed"):
        return "receipt_deadline"
    if row.get("overdue"):
        return "return_late_hint"
    if fixed := row.get("approved_deadline"):
        if datetime.fromisoformat(row["due_at"]) > datetime.fromisoformat(fixed):
            return "return_extended_hint"
        return "return_due_hint"
    if row.get("dispatched_at") and row.get("approved_days"):
        elapsed = datetime.fromisoformat(row["due_at"]) - datetime.fromisoformat(
            row["dispatched_at"]
        )
        if elapsed > timedelta(days=row["approved_days"]):
            return "return_extended_hint"
    return "return_after_dispatch_hint"


def return_date(row, format_time) -> ReturnDate:
    """Use the recorded deadline, including an approved extension."""
    state = row["state"]
    due = row.get("due_at")
    if state in ("received", "reshelved", "cancelled", "rejected"):
        return ReturnDate(format_time(due) if due else "—")
    if due:
        if row.get("overdue") and state not in ("awaiting_acknowledgement", "delivery_disputed"):
            return ReturnDate(
                format_time(due), tr("overdue"), "warning_amber", "#b62737", instant=due
            )
        return ReturnDate(
            format_time(due), tr("return_due"), "schedule", "#067561", instant=due
        )
    if fixed := row.get("approved_deadline"):
        return ReturnDate(
            format_time(fixed),
            tr("return_approved"),
            "event_available",
            "#126bc3",
            "return_fixed_hint",
            fixed,
        )
    if days := row.get("approved_days"):
        return ReturnDate(
            duration(days),
            tr("return_approved"),
            "hourglass_empty",
            "#126bc3",
            "return_duration_hint",
        )
    if state in ("submitted", "under_review", "awaiting_approval"):
        proposed = row["return_at"]
        return ReturnDate(
            format_time(proposed),
            tr("return_proposed"),
            "schedule",
            "#985600",
            "return_proposed_hint",
            proposed,
        )
    return ReturnDate("—")


def calendar_art(display: ReturnDate, days: int | None) -> str:
    """Use the working time zone for the calendar and the adjacent date."""
    if display.instant:
        lang, zone = current_locale_context()
        local = utc_instant_to_working(datetime.fromisoformat(display.instant), zone)
        title, number = month_label(local.month, lang), local.day
    else:
        title, number = tr("return_day" if days == 1 else "return_days"), days
    mark = {
        "warning_amber": "M0-7V2M0 7v.2",
        "hourglass_empty": "M-6 0l4 4L6-5",
        "event_available": "M-6 0l4 4L6-5",
        "schedule": "M0-7V0L5 3",
    }[display.icon]
    size = min(28, 70 // len(str(number)))
    return f"""<svg viewBox="0 0 96 86" aria-hidden="true" width="100%">
      <path fill="#79a6cc" opacity=".2" d="m3 69 48-8 43 12-52 12Z"/>
      <path fill="#619fd4" stroke="#28669f" stroke-width="1.6" stroke-linejoin="round" d="M20 15h52l11 54-58-4Z"/>
      <g transform="translate(14 9) rotate(5 31 34)" stroke="#23659e" stroke-linejoin="round" stroke-width="1.7">
        <rect rx="5" x="2" y="6" width="61" height="61" fill="#8cc3ef"/>
        <rect rx="5" y="2" width="61" height="61" fill="#f9fdff"/>
        <path d="M0 23V7a5 5 0 0 1 5-5h51a5 5 0 0 1 5 5v16Z" fill="#328bd5"/>
        <path d="M11-1v8m39-8v8" stroke-width="5" stroke-linecap="round"/>
        <path d="M10-1v7m39-7v7" stroke-width="2" stroke-linecap="round" stroke="#b8e3ff"/>
        <g stroke="none" text-anchor="middle" font-weight="700">
          <text x="30" y="18" font-size="11" fill="#fff">{escape(title.upper())}</text>
          <text x="29" y="51" font-size="{size}" fill="#19558e">{int(number)}</text>
        </g>
      </g>
      <g transform="translate(72 62)" fill="none" stroke-linecap="round" stroke-linejoin="round">
        <circle r="16" fill="#fff"/><circle r="13" stroke="{display.color}" stroke-width="3"/>
        <path d="{mark}" stroke="{display.color}" stroke-width="3"/>
      </g></svg>"""


def return_panel(display: ReturnDate, row) -> None:
    with (
        ui.row()
        .props("data-return-panel")
        .classes(
            "w-full items-center flex-nowrap rounded-xl border gap-3 sm:gap-4 p-3 sm:p-4"
        )
        .style(f"background:{display.color}0a;border-color:{display.color}4d")
    ):
        ui.html(calendar_art(display, row.get("approved_days"))).classes(
            "w-14 sm:w-20 shrink-0"
        ).props("aria-hidden=true")
        with ui.column().classes("gap-1 min-w-0 flex-1"):
            with ui.row().classes("items-center gap-3 font-semibold text-sm"):
                ui.label(tr("return_date")).classes("text-slate-700")
                with (
                    ui.row()
                    .classes("items-center gap-1")
                    .style(f"color:{display.color}")
                ):
                    ui.icon(display.icon, size="16px")
                    ui.label(display.label).props("data-return-label")
            ui.label(display.value).classes(
                "text-lg sm:text-xl font-bold leading-tight"
            ).props("data-return-value")
            ui.label(tr(display.hint or deadline_hint(row))).classes(
                "text-sm text-slate-700"
            )
