"""Inspect selected physical request items without changing the action scope."""

from functools import partial

from nicegui import ui

from .api_client import ApiError
from .physical_request_views import BASE, arrow, tr
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t

MUTED = "text-xs text-slate-600"
FRAME = "w-full rounded-lg border border-slate-200 overflow-hidden gap-0"
ROW = "w-full items-center flex-nowrap gap-2 px-2 sm:px-3"
HEAD = "bg-sky-50 text-sky-900 text-xs font-bold"
DIVIDER = "border-t border-slate-200"
PAGE = 5


def small_items(rows, deadline, indicator):
    with ui.column().classes(FRAME):
        for i, row in enumerate(rows):
            with ui.row().classes(ROW + " py-2 " + (DIVIDER if i else "")):
                with ui.element("div").classes(
                    "p-2 rounded-lg bg-blue-50 shrink-0 flex"
                ):
                    ui.icon("folder", color="primary", size="18px")
                with ui.row().classes(
                    "flex-1 min-w-0 items-center gap-x-3 gap-y-0 justify-between"
                ):
                    ui.label(row["title"]).props("dir=auto").classes(
                        "text-sm font-semibold max-w-full break-words"
                    )
                    ui.label(row["aggregation_number"]).props("dir=ltr").classes(
                        "text-primary text-xs font-semibold max-w-full break-all"
                    )
                if indicator:
                    indicator(row)
                if deadline:
                    ui.label(deadline(row["due_at"])).classes(MUTED + " w-24")


def pager(start, count, size, move):
    if count <= size:
        return
    last = (count - 1) // size * size
    rtl = arrow() == "chevron_left"
    with ui.row().classes("w-full items-center justify-between gap-1 " + MUTED):
        ui.label(
            tr(
                "review_range",
                first=start + 1,
                last=min(start + size, count),
                total=count,
            )
        ).props("role=status")
        with ui.row().classes("items-center gap-1"):

            def button(icon, label, target):
                b = ui.button(icon=icon, on_click=partial(move, target)).props(
                    "flat round dense size=sm"
                )
                b.props["aria-label"] = label
                b.tooltip(label)
                b.set_enabled(0 <= target <= last and target != start)
                return b

            button("last_page" if rtl else "first_page", tr("ext_first"), 0)
            button(
                "chevron_right" if rtl else "chevron_left", t("previous"), start - size
            )
            ui.label(
                tr("ext_page", page=start // size + 1, pages=last // size + 1)
            ).classes("font-semibold")
            button(arrow(), t("next"), start + size).mark("extension-next")
            button("first_page" if rtl else "last_page", tr("ext_last"), last)


class ItemPreview:
    """Keep the item list separate from the selection and the form controls."""

    def __init__(self, page, dialog, lines, refresh, url):
        self.page = page
        self.dialog = dialog
        self.lines = lines
        self.refresh = refresh
        self.url = url
        self.total = len(lines)
        self.large = self.total > 3
        self.expanded = not self.large
        self.indicator = None
        self.sort = "id"
        self.descending = False
        self.generation = 0
        self.ready = not self.large

    def controls(self, prefix):
        self.prefix = prefix
        with ui.row().classes("w-full items-center gap-2"):
            if self.large:
                self.toggle = ui.button(on_click=self.disclose).props(
                    f"flat no-caps align=between data-{self.prefix}-toggle"
                )
                self.search = (
                    ui.input(placeholder=tr("ext_search"))
                    .classes("min-w-[180px] flex-1")
                    .props(
                        f"outlined dense clearable debounce=300 data-{self.prefix}-search"
                    )
                )
                self.search.props["aria-label"] = tr("ext_search")
                with self.search.add_slot("prepend"):
                    ui.icon("search", size="18px")
                self.search.on_value_change(self.reload)
                self.disclosure()
            else:
                ui.label(
                    tr("item")
                    if self.total == 1
                    else tr("ext_affected", count=self.total)
                ).classes("font-bold text-sm")
        self.results = (
            ui.column().classes("w-full gap-1").props(f"data-{self.prefix}-items")
        )
        self.progress = ui.linear_progress().props("indeterminate").classes("w-full")
        with ui.row().classes("w-full items-center gap-1") as self.failure:
            self.message = (
                ui.label().props("role=alert").classes("text-negative text-sm flex-1")
            )
            ui.button(t("pack_retry"), on_click=self.reload).props("flat no-caps")
        self.failure.set_visibility(False)
        self.progress.set_visibility(self.large)
        if self.large:
            ui.timer(0.01, self.initial, once=True)

    async def initial(self):
        if not self.generation:
            await self.load()

    def disclosure(self):
        key = "ext_affected" if self.expanded else "ext_view"
        self.toggle.text = tr(key, count=self.total)
        self.toggle.icon = None if self.expanded else "folder_copy"
        self.toggle.props["icon-right"] = (
            "expand_less" if self.expanded else "expand_more"
        )
        self.toggle.props["aria-expanded"] = str(self.expanded).lower()
        self.toggle.classes(
            add=(
                "w-full border border-slate-200 rounded-lg bg-slate-50 py-2"
                if not self.expanded
                else ""
            ),
            remove=(
                "w-full border border-slate-200 rounded-lg bg-slate-50 py-2"
                if self.expanded
                else ""
            ),
        )
        self.search.set_visibility(self.expanded)

    async def order(self, column):
        self.descending = self.sort == column and not self.descending
        self.sort = column
        await self.load()

    async def reload(self):
        await self.load()

    async def load(self, offset=0):
        if self.dialog._deleted or not self.dialog.value or not self.page.active():
            return
        self.generation += 1
        generation = self.generation
        self.ready = False
        self.refresh()
        self.message.text = ""
        self.failure.set_visibility(False)
        self.progress.set_visibility(True)
        body = dict(
            lines=self.lines,
            **self.filters(),
            offset=offset if self.expanded else None,
            sort=self.sort,
            descending=self.descending,
            q=(self.search.value or "") if self.large else "",
        )
        try:
            result = await self.page.api.request(
                "POST", self.url, json=body, _cancellable_read=True
            )
        except ApiError as exc:
            result = None
            error = exc
        if (
            generation != self.generation
            or self.dialog._deleted
            or not self.dialog.value
            or not self.page.active()
        ):
            return
        self.progress.set_visibility(False)
        if result is None:
            self.results.clear()
            self.message.text = error_text(error, self.page.on_error)
            self.failure.set_visibility(True)
            return
        self.draw(result, offset)
        self.ready = True
        self.refresh()

    def show_items(self, data, offset, deadline=None):
        if not self.large:
            small_items(data["items"], deadline, self.indicator)
        elif not data["total"]:
            with ui.row().classes(ROW + " py-2 justify-center " + MUTED):
                ui.label(tr("ext_empty"))
                ui.button(
                    tr("ext_clear"), on_click=lambda: self.search.set_value("")
                ).props("flat no-caps dense")
        else:
            self.table(data["items"], deadline)
            pager(offset, data["total"], PAGE, self.load)

    def table(self, rows, deadline):
        cols = [
            ("title", "item", "flex-1 min-w-0"),
            ("aggregation_number", "ext_number", "w-1/3 sm:w-1/4"),
        ]
        if deadline:
            cols.append(("due_at", "ext_due", "w-1/4"))
        with (
            ui.column()
            .classes(FRAME)
            .props(f"role=table data-{self.prefix}-table") as table
        ):
            table.props["aria-label"] = tr("ext_affected", count=self.total)
            with ui.row().classes(ROW + " py-1 " + HEAD).props("role=row"):
                for key, label, width in cols:
                    active = key == self.sort
                    direction = (
                        ("descending" if self.descending else "ascending")
                        if active
                        else "none"
                    )
                    with (
                        ui.element("div")
                        .classes(width)
                        .props(f"role=columnheader aria-sort={direction}")
                    ):
                        icon = (
                            ("arrow_downward" if self.descending else "arrow_upward")
                            if active
                            else "unfold_more"
                        )
                        ui.button(
                            tr(label), color=None, on_click=partial(self.order, key)
                        ).props(
                            f"flat no-caps dense size=sm icon-right={icon}"
                        ).classes(
                            "max-w-full text-start"
                        )
            for row in rows:
                with (
                    ui.row()
                    .classes(ROW + " py-1.5 text-xs " + DIVIDER)
                    .props("role=row")
                ):
                    for key, _, width in cols:
                        value = row[key]
                        if key == "due_at":
                            value = deadline(value)
                        with (
                            ui.element("div")
                            .classes(width + " flex flex-col")
                            .props("role=cell")
                        ):
                            code = key == "aggregation_number"
                            ui.label(value).props(
                                "dir=ltr" if code else "dir=auto"
                            ).classes(
                                "max-w-full break-all font-semibold text-primary"
                                if code
                                else "max-w-full break-words"
                            )

                            if code and self.indicator:
                                self.indicator(row)


class HandoverPreview(ItemPreview):
    """Show only the current page. Keep scan results for the selected dispatch."""

    def __init__(self, page, dialog, rows, lines, refresh, action="handover"):
        self.action = action
        url = f"{BASE}/groups/{rows[0]['request_id']}/handover-items"
        super().__init__(page, dialog, lines, refresh, url)
        self.units = {
            r["id"]: r["unit_code"]
            for r in rows
            if r.get("unit_code") and r["unit_code"] != r["aggregation_number"]
        }
        self.scanned = {}
        self.labels = {}
        self.indicator = self.scan_label
        self.controls(action)
        if not self.large:
            self.draw(dict(items=rows, total=self.total), 0)

    def filters(self):
        return {} if self.action == "handover" else {"action": self.action}

    async def disclose(self):
        self.expanded = not self.expanded
        self.disclosure()
        if self.search.value:
            self.search.set_value("")
            return
        await self.load()

    def draw(self, data, offset):
        self.labels.clear()
        self.results.clear()
        self.results.set_visibility(self.expanded)
        if self.expanded:
            with self.results:
                self.show_items(data, offset)

    def scan_label(self, row):
        key = row["id"]
        self.labels[key] = (
            ui.label().classes("text-xs break-words").props("data-handover-scan")
        )
        self.show_scan(key)

    def show_scan(self, key):
        label = self.labels[key]
        label.set_visibility(key in self.scanned)
        if key in self.scanned:
            done = self.scanned[key]
            status = t("scan_found" if done else "scan_unscanned")
            label.text = (
                self.units[key] + " · " + status if key in self.units else status
            )
            label.classes(
                add="text-teal-800" if done else "text-slate-600",
                remove="text-slate-600" if done else "text-teal-800",
            )

    def update_scans(self, lines):
        self.scanned = {r["id"]: r["scanned"] for r in lines}
        for key, label in self.labels.items():
            if not label._deleted:
                self.show_scan(key)
