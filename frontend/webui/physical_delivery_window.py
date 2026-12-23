"""Show the delivery times and the actions that the worker can use now."""

from datetime import datetime, timezone

from nicegui import ui

from .locale_services import current_locale_context, utc_instant_to_working
from .physical_request_views import tr

DELIVERY_STATES = {"approved", "preparing", "in_transit"}
BEFORE_DISPATCH = {"approved", "preparing"}


def window_state(row, now):
    if now < datetime.fromisoformat(row["starts_at"]):
        return "upcoming"
    if now > datetime.fromisoformat(row["ends_at"]):
        return "expired"
    return "open"


def dispatch_issue(row, now):
    fixed = row.get("approved_deadline")
    if fixed and datetime.fromisoformat(fixed) <= now:
        return "pick_return_passed", fixed
    state = window_state(row, now)
    if state == "upcoming":
        return "pick_early", row["starts_at"]
    if state == "expired":
        return "pick_missed", row["ends_at"]
    return None


def can_request_dates(row):
    return (
        row["state"] in BEFORE_DISPATCH
        and row["can_fulfil"]
        and row.get("in_storage", True)
        and not row.get("site_changed")
    )


def issue_for(rows, now):
    """Show a common limit only if it applies to all items in this selection."""
    issues = {dispatch_issue(r, now) for r in rows}
    if len(issues) > 1:
        return "window_mixed", None
    return next(iter(issues), None)


def warning_text(page, issue, now):
    key, value = issue
    if not value or key == "pick_return_passed":
        return tr(key)
    local = utc_instant_to_working(
        datetime.fromisoformat(value), current_locale_context()[1]
    )
    early = key == "pick_early"
    if local.date() == utc_instant_to_working(now, current_locale_context()[1]).date():
        clock = page.format_time(value).split(", ")[-1]
        return tr("window_opens_today" if early else "window_closed_today", time=clock)
    return tr(
        "window_opens" if early else "window_closed", date=page.format_time(value)
    )


class DeliveryTiming:
    """Update the clock and timing controls without a request to the server."""

    def __init__(self, page):
        self.page = page
        self.now = datetime.now(timezone.utc)
        self.updates = []

    def watch(self, read, apply):
        previous = read(self.now)
        apply(previous)

        def tick():
            nonlocal previous
            current = read(self.now)
            if current != previous:
                apply(current)
                previous = current

        self.updates.append(tick)

    def tick(self):
        self.now = datetime.now(timezone.utc)
        for update in self.updates:
            update()

    def clock(self):
        with (
            ui.row()
            .classes("items-center justify-end gap-1 text-xs text-slate-600")
            .props("data-window-clock")
        ):
            ui.icon("schedule", size="16px")
            value = ui.label()
        zone = current_locale_context()[1]
        self.watch(
            lambda now: now.replace(second=0, microsecond=0),
            lambda now: value.set_text(
                f'{tr("window_now")} · {self.page.format_time(now.isoformat())} · {zone}'
            ),
        )

    def window(self, row, live=True):
        with ui.column().classes("gap-0 min-w-0").props("data-window"):
            with ui.row().classes("items-center gap-1 text-xs text-slate-600"):
                ui.label(tr("window"))
                if live:
                    badge = (
                        ui.row()
                        .classes("items-center gap-1 rounded-full px-2 font-semibold")
                        .props("role=status data-window-status")
                    )
            with ui.element("div").classes(
                "grid grid-cols-[auto_1fr] gap-x-2 items-baseline text-sm max-w-full"
            ):
                for label, key in (
                    ("window_starts", "starts_at"),
                    ("window_ends", "ends_at"),
                ):
                    ui.label(tr(label)).classes("text-xs text-slate-600")
                    with ui.row().classes(
                        "gap-x-1.5 gap-y-0 min-w-0 items-baseline"
                    ) as stamp:
                        date, _, time = self.page.format_time(row[key]).partition(", ")
                        ui.label(date).classes("font-bold")
                        if time:
                            ui.label(time).props("dir=ltr").classes("whitespace-nowrap")
        if not live:
            return

        def show(state):
            icon, tone = {
                "open": ("check_circle", "bg-teal-50 text-teal-800"),
                "upcoming": ("schedule", "bg-amber-50 text-amber-900"),
                "expired": ("warning_amber", "bg-red-50 text-red-800"),
            }[state]
            badge.classes(
                remove="bg-teal-50 text-teal-800 bg-amber-50 text-amber-900 bg-red-50 text-red-800",
                add=tone,
            )
            badge.clear()
            with badge:
                ui.icon(icon, size="14px")
                ui.label(tr("window_" + state))
            stamp.classes(
                remove="text-red-800", add="text-red-800" if state == "expired" else ""
            )

        self.watch(lambda now: window_state(row, now), show)

    def warning(self, rows, bar):
        if not rows:
            return
        hint = (
            ui.row()
            .classes("items-center flex-nowrap gap-1 text-xs font-semibold")
            .props("role=status data-window-warning")
        )

        def show(value):
            issue, _ = value
            text = warning_text(self.page, issue, self.now) if issue else ""
            early = bool(issue and issue[0] == "pick_early")
            tone = (
                "border-amber-200 bg-amber-50" if early else "border-red-200 bg-red-50"
            )
            bar.classes(
                remove="border-amber-200 bg-amber-50 border-red-200 bg-red-50 border-slate-200 bg-slate-50",
                add=tone if text else "border-slate-200 bg-slate-50",
            )
            hint.clear()
            hint.set_visibility(bool(text))
            if text:
                hint.classes(
                    remove="text-amber-900 text-red-800",
                    add="text-amber-900" if early else "text-red-800",
                )
                with hint:
                    ui.icon("schedule" if early else "warning_amber", size="16px")
                    ui.label(text)

        zone = current_locale_context()[1]

        def read(now):
            return issue_for(rows, now), utc_instant_to_working(now, zone).date()

        self.watch(read, show)

    def action(self, button, action, rows):
        def update(blocked):
            if action == "dispatch":
                button.set_enabled(not blocked)
            else:
                button.props(
                    "unelevated" if blocked else "outline",
                    remove="outline" if blocked else "unelevated",
                )

        self.watch(lambda now: bool(issue_for(rows, now)), update)
