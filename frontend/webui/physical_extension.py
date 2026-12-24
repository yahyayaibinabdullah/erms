"""Show return deadlines for a return request or an extension decision."""

from collections import Counter
from datetime import datetime, timezone
from functools import partial

from nicegui import ui

from .locale_services import current_locale_context
from .physical_loan_items import DIVIDER, FRAME, HEAD, MUTED, ROW, ItemPreview, pager
from .physical_request_views import BASE, arrow, tr

GROUPS = 3


def instant(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def duration(current, proposed, compact=False):
    """Use elapsed time. A change of time zone must not change the duration."""
    minutes = int((instant(proposed) - instant(current)).total_seconds() // 60)
    days, rest = divmod(minutes, 1440)
    hours, minutes = divmod(rest, 60)
    parts = []
    for unit, n in (("day", days), ("hour", hours), ("minute", minutes)):
        if not n:
            continue
        key = "ext_" + unit + "_"
        if compact:
            parts.append(tr(key + "short", n=n))
        elif n in (1, 2):
            parts.append(tr(key + ("one" if n == 1 else "two")))
        else:
            parts.append(tr(key + ("few" if 3 <= n % 100 <= 10 else "other"), n=n))
    if not parts:
        return tr("ext_less")
    if compact or len(parts) == 1:
        return " ".join(parts)
    first = (
        parts[0] if len(parts) == 2 else tr("ext_list", start=parts[0], end=parts[1])
    )
    return tr("ext_join", start=first, end=parts[-1])


def forward():
    return "arrow_forward" if arrow() == "chevron_right" else "arrow_back"


def stamp(page, value, *, proposed=False, large=False, keep=False):
    day, clock = page.format_time(value).split(", ")
    late = not proposed and instant(value) < datetime.now(timezone.utc)
    tone = (
        "text-red-800"
        if late
        else "text-sky-800" if proposed != keep else "text-slate-900"
    )
    ui.label(day).classes(tone + (" text-lg" if large else " text-sm") + " font-bold")
    with ui.row().classes(
        "items-center gap-1 " + ("text-red-800 text-xs" if late else MUTED)
    ):
        ui.label(clock).props("dir=ltr")
        if late:
            ui.icon("warning_amber", size="15px")
            ui.label(tr("ext_late")).classes("font-bold")


def calendar(kind, width):
    ui.image(f"/static/physical-spaces/extension-{kind}.svg").props(
        'alt="" fit=contain no-spinner ratio=0.963'
    ).classes("shrink-0 " + width)


def comparison(page, group, zone, action):
    current = group["due_at"]
    late = instant(current) < datetime.now(timezone.utc)
    keep = action != "approve_extension"
    solo = action == "recall"
    dates = [current] if solo else [current, group["requested_extension"]]
    with ui.row().classes(FRAME + " relative flex-nowrap items-stretch"):
        for index, value in enumerate(dates):
            new = index == 1
            highlight = new != keep
            color = "bg-blue-50" if highlight else "bg-slate-50"
            if new:
                kind = "alternative" if keep else "proposed"
            elif late:
                kind, color = "overdue", "bg-red-50"
            else:
                kind = "retained" if keep else "current"
            size = (
                "w-full"
                if solo
                else (
                    "w-1/2 !ps-6 sm:!ps-8 border-s border-blue-100"
                    if new
                    else "w-1/2 !pe-5"
                )
            )
            with ui.row().classes(
                "items-center flex-nowrap gap-3 py-3 px-2 sm:px-4 " + size + " " + color
            ):
                calendar(kind, "w-11" if solo else "w-11 max-sm:hidden")
                with ui.column().classes("min-w-0 gap-0"):
                    ui.label(
                        tr("requested_extension" if new else "ext_current")
                    ).classes(
                        "text-xs font-medium "
                        + (
                            "text-sky-700"
                            if highlight and not (late and not new)
                            else "text-slate-600"
                        )
                    )
                    stamp(page, value, proposed=new, large=True, keep=keep)
                if solo:
                    ui.space()
                    ui.label(zone).props("dir=ltr").classes(MUTED + " break-all")
        if solo:
            return
        with ui.element("div").classes(
            "absolute-center rounded-full bg-white border border-blue-100 shadow-sm p-1 flex"
        ):
            ui.icon(forward(), color="primary", size="21px")
    with ui.row().classes("w-full items-center gap-1 text-sm"):
        ui.icon("schedule", color="primary", size="17px")
        ui.label(tr("ext_requested")).classes(MUTED)
        ui.label(duration(current, group["requested_extension"])).classes(
            "font-semibold"
        )
        ui.space()
        ui.label(zone).props("dir=ltr").classes(MUTED)


class ExtensionPreview(ItemPreview):
    """Keep the decision selection separate from the visible deadline group."""

    def __init__(self, page, dialog, rows, lines, refresh, action):
        url = f"{BASE}/groups/{rows[0]['request_id']}/extension-items"
        super().__init__(page, dialog, lines, refresh, url)
        self.action = action
        self.zone = current_locale_context()[1]
        self.group_offset = 0
        self.due = None
        self.summary = ui.column().classes("w-full gap-2").props("data-extension-dates")
        self.controls("extension")
        if not self.large:
            # The dialog already has all the data for at most three selected items.
            counts = Counter((r["due_at"], r["requested_extension"]) for r in rows)
            groups = [
                dict(due_at=d, requested_extension=p, n=n)
                for (d, p), n in sorted(
                    counts.items(), key=lambda item: instant(item[0][0])
                )
            ]
            self.draw(
                dict(
                    groups=groups, group_total=len(groups), items=rows, total=self.total
                ),
                0,
            )

    def filters(self):
        return dict(action=self.action, group_offset=self.group_offset, due_at=self.due)

    async def disclose(self):
        self.expanded = not self.expanded
        await self.filter(None)

    async def filter(self, due):
        self.due = due if due != self.due else None
        if self.large:
            if due:
                self.expanded = True
            self.disclosure()
            if self.search.value:
                self.search.set_value("")
                return
        await self.load()

    async def change_groups(self, offset):
        self.group_offset = offset
        self.due = None
        await self.load()

    def draw(self, data, offset):
        mixed = data["group_total"] > 1
        self.summary.clear()
        self.results.clear()
        with self.summary:
            if mixed:
                self.deadlines(data)
            else:
                comparison(self.page, data["groups"][0], self.zone, self.action)
            if self.action != "approve_extension":
                if self.action == "recall":
                    message = (
                        "loan_recall_many"
                        if mixed
                        else (
                            "loan_recall_one" if self.total == 1 else "loan_recall_same"
                        )
                    )
                else:
                    message = "loan_reject_many" if mixed else "loan_reject_same"
                with ui.row().classes(
                    "w-full flex-nowrap items-start gap-2 text-slate-600 text-sm"
                ):
                    ui.icon("info_outline", color="primary", size="18px").classes(
                        "shrink-0"
                    )
                    ui.label(tr(message))
        self.results.set_visibility(self.expanded)
        if not self.expanded:
            return
        with self.results:
            if self.due:
                group = next(
                    g
                    for g in data["groups"]
                    if instant(g["due_at"]) == instant(self.due)
                )
                with ui.row().classes("w-full items-center justify-between gap-1"):
                    ui.label(
                        tr(
                            "ext_filter",
                            date=self.page.format_time(self.due),
                            count=group["n"],
                            total=self.total,
                        )
                    ).classes(MUTED)
                    ui.button(
                        tr("ext_all", total=self.total),
                        on_click=partial(self.filter, None),
                    ).props("flat dense no-caps size=sm")
            # Keep the time when a date alone cannot identify the group.
            days = {
                self.page.format_time(g["due_at"]).split(", ")[0]
                for g in data["groups"]
            }

            def deadline(value):
                stamp = self.page.format_time(value)
                return (
                    stamp if len(days) < data["group_total"] else stamp.split(", ")[0]
                )

            self.show_items(data, offset, deadline if mixed else None)

    def deadlines(self, data):
        solo = self.action == "recall"
        keep = self.action != "approve_extension"
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(tr("ext_deadlines")).classes("font-bold text-sm")
            ui.label(self.zone).props("dir=ltr").classes(MUTED)
        with ui.column().classes(FRAME):
            with ui.row().classes(ROW + " py-2 " + HEAD):
                ui.label(tr("ext_before")).classes("flex-1 min-w-0")
                if not solo:
                    ui.element("div").classes("w-4")
                    ui.label(tr("ext_after")).classes("flex-1 min-w-0")
                    ui.label(tr("ext_duration")).classes("w-1/5 max-sm:hidden")
                ui.label(tr("ext_count")).classes("w-14 text-center")
            for g in data["groups"]:
                due = g["due_at"]
                with ui.column().classes("w-full py-1 gap-0 " + DIVIDER):
                    with ui.row().classes(ROW):
                        if solo:
                            late = instant(due) < datetime.now(timezone.utc)
                            calendar("overdue" if late else "retained", "w-7")
                        with ui.column().classes("flex-1 min-w-0 gap-0"):
                            stamp(self.page, due, keep=keep)
                        if not solo:
                            proposed = g["requested_extension"]
                            span = duration(due, proposed, True)
                            ui.icon(forward(), color="primary", size="16px")
                            with ui.column().classes("flex-1 min-w-0 gap-0"):
                                stamp(self.page, proposed, proposed=True, keep=keep)
                            ui.label(span).classes("w-1/5 max-sm:hidden text-xs")
                        active = self.due is not None and instant(due) == instant(
                            self.due
                        )
                        b = (
                            ui.button(
                                str(g["n"]),
                                on_click=partial(self.filter, None if active else due),
                            )
                            .props(
                                "dense no-caps data-deadline-group "
                                + ("unelevated" if active else "outline")
                            )
                            .classes("w-14 text-sm")
                        )
                        b.props["icon-right"] = "expand_less" if active else arrow()
                        b.props["aria-label"] = tr(
                            "ext_group", date=self.page.format_time(due), count=g["n"]
                        )
                        b.props["aria-pressed"] = str(active).lower()
                    if not solo:
                        ui.label("+ " + span).classes("sm:hidden px-2 " + MUTED)
        pager(self.group_offset, data["group_total"], GROUPS, self.change_groups)
