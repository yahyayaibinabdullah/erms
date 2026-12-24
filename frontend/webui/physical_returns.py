"""Record receipt and verify storage in two separate operations."""

import asyncio
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .physical_loan_items import DIVIDER, FRAME, HEAD, MUTED, ROW, pager
from .physical_request_group_views import (
    arrow,
    badge,
    banner,
    item_count,
    label_for,
    refs,
)
from .physical_request_views import BASE, CARD, FOOT, tr
from .physical_scan_workbench import FRAME as SCAN_FRAME, error_text, label_button
from .physical_space_messages import space_text as t

SCAN = BASE + "/handling-scans/"
STRIP = "w-full items-center gap-2"
SMALL = "flat dense no-caps"


class ReturnDialog:
    """Keep the selection across pages. Only a scan or a check can verify a home."""

    def __init__(self, page, rows, action, parent=None, notes=None):
        self.page, self.rows, self.action, self.parent = page, rows, action, parent
        self.group = rows[0]["request_id"]
        self.url = f"{BASE}/groups/{self.group}"
        self.lines = refs(rows)
        self.total = len(rows)
        self.large = self.total > 3
        self.receive = action == "receive"
        self.ids = [r["id"] for r in rows]
        self.checked = {k: {} for k in self.ids} if self.receive else {}
        key = action, tuple(sorted((r["id"], r["version"]) for r in rows))
        self.draft = notes.setdefault(key, {}) if notes is not None else {}
        self.fields = {}
        self.command = {}
        self.generation = self.offset = self.group_offset = 0
        self.expanded = not self.receive or not self.large
        self.group_id = None
        self.sort, self.descending = "id", False
        self.busy = self.ready = False
        self.data = {}
        self.scan = None
        self.lock = asyncio.Lock()
        self.art = "return" if self.receive else "reshelve"
        with (
            page.container,
            ui.dialog().on("hide", self.clear) as self.dialog,
            ui.card()
            .props(f"data-loan-form={action}")
            .classes(CARD + " !gap-3 !p-4") as self.card,
        ):
            with banner(
                self.art, label_for(action), None, rows[0], self.total, compact=True
            ):
                if len({r["state"] for r in rows}) == 1:
                    badge(rows[0]["state"])
                else:
                    ui.badge(
                        tr("group_mixed"), color="purple-1", text_color="purple-10"
                    )
                self.close = (
                    ui.button(icon="close", on_click=self.back)
                    .props("flat round dense")
                    .tooltip(t("close"))
                )
            with ui.row().classes(STRIP + " flex-nowrap text-sm text-slate-700"):
                ui.icon("info_outline", color="primary", size="19px")
                ui.label(tr("receipt_custody" if self.receive else "receipt_check"))
            self.scanner()
            self.context = ui.column().classes("w-full gap-0")
            self.context.set_visibility(False)
            with ui.row().classes(STRIP):
                ui.label(
                    tr("receipt_returned" if self.receive else "receipt_destinations")
                ).classes("font-bold text-base")
                self.count = ui.badge(color="blue-1", text_color="blue-9").props(
                    "rounded"
                )
                ui.space()
                if self.receive and self.total > 1:
                    self.toggle = ui.button(on_click=self.all_receipts).props(
                        SMALL + " data-receipt-all"
                    )
                self.begin = ui.button(
                    tr("receipt_scan"), icon="qr_code_scanner", on_click=self.start
                ).props("outline no-caps dense data-return-scan")
            if self.large or not self.receive:
                with ui.row().classes(STRIP):
                    if self.receive:
                        self.disclose = ui.button(on_click=self.disclosure).props(
                            SMALL + " data-return-list"
                        )
                    else:
                        self.verified = (
                            ui.label()
                            .classes("text-teal-800 text-sm font-bold")
                            .props("role=status")
                        )
                    if self.large:
                        hint = tr("ext_search" if self.receive else "receipt_find")
                        self.search = (
                            ui.input(placeholder=hint)
                            .classes("flex-1 min-w-[185px]")
                            .props(
                                "outlined dense clearable debounce=300 data-return-search"
                            )
                        )
                        self.search.props["aria-label"] = hint
                        with self.search.add_slot("prepend"):
                            ui.icon("search", size="18px")
                        self.search.on_value_change(self.filter)
                if not self.receive:
                    self.bar = ui.linear_progress(value=0, color="teal").props(
                        "rounded size=5px"
                    )
            self.loading = ui.linear_progress().props("indeterminate")
            with ui.row().classes(STRIP) as self.failure:
                self.message = ui.label().classes("text-negative").props("role=alert")
                ui.button(tr("route_retry"), on_click=self.retry).props(SMALL)
            self.failure.set_visibility(False)
            self.results = (
                ui.column().classes("w-full gap-2").props("data-return-items")
            )
            if self.receive:
                with ui.element("div").classes(
                    "w-full grid grid-cols-1 sm:grid-cols-2 gap-3"
                ):
                    self.field("condition", "receipt_good", True)
                    self.field(
                        "discrepancies", "receipt_damage", False, "receipt_optional"
                    )
                with ui.column().classes("w-full gap-1"):
                    self.field("staging_area", "receipt_example", False, "receipt_free")
                    ui.label(tr("receipt_where")).classes(MUTED)
            self.error = (
                ui.label().props("role=alert").classes("text-negative empty:hidden")
            )
            with ui.row().classes(FOOT + " !pt-3"):
                self.back_button = ui.button(
                    tr("route_back"),
                    icon=(
                        "arrow_back" if arrow() == "chevron_right" else "arrow_forward"
                    ),
                    on_click=self.back,
                ).props("flat no-caps")
                self.save = ui.button(
                    icon="move_to_inbox" if self.receive else "check",
                    on_click=self.confirm,
                ).props("unelevated no-caps data-confirm-handling")
            self.refresh()
            ui.timer(0.01, self.load, once=True)
        self.dialog.open()

    def clear(self):
        self.generation += 1
        self.dialog.clear()

    def active(self):
        return not self.dialog._deleted and self.dialog.value and self.page.active()

    async def back(self):
        if self.busy:
            return
        self.dialog.close()
        if self.parent is None and self.page.active():
            await self.page.show_group(self.group)

    def field(self, key, placeholder, required, hint=None):
        name = tr("receipt_area" if key == "staging_area" else key)
        with ui.column().classes("w-full min-w-0 gap-1"):
            with ui.row().classes("w-full items-center gap-1"):
                ui.label(name).classes("font-bold text-sm")
                if required:
                    ui.label("*").classes("text-negative font-bold").props(
                        "aria-hidden=true"
                    )
                if hint:
                    ui.space()
                    ui.label(tr(hint)).classes(MUTED)
            field = (
                ui.textarea(
                    value=self.draft.get(key, ""),
                    placeholder=tr(placeholder),
                )
                .props(
                    f"outlined dense autogrow rows=1 data-return-field={key}"
                    + (" aria-required=true" if required else "")
                    + " maxlength=180"
                )
                .classes("w-full")
            )
            field.props["aria-label"] = name
            if key == "staging_area":
                with field.add_slot("prepend"):
                    ui.icon("place", size="19px", color="primary")

            def change(event):
                self.draft[key] = event.value
                self.refresh()

            field.on_value_change(change)
            self.fields[key] = field

    def values(self):
        return {k: (v.value or "").strip() for k, v in self.fields.items()}

    def refresh(self):
        if self.save._deleted:
            return
        n = len(self.checked)
        if self.receive:
            self.count.text = f"{n} / {self.total}"
            if self.total > 1:
                self.toggle.text = (
                    tr("group_clear")
                    if n == self.total
                    else tr("review_all", count=self.total)
                )
                self.toggle.set_visibility(not self.scan)
            if self.large:
                self.disclose.text = (
                    tr("receipt_hide")
                    if self.expanded
                    else tr("receipt_view", count=self.total)
                )
                self.disclose.icon = "expand_less" if self.expanded else "expand_more"
                self.disclose.props(f"aria-expanded={str(self.expanded).lower()}")
                self.search.set_visibility(self.expanded)
        else:
            self.count.text = str(self.data.get("group_total", "…"))
            self.verified.text = tr("receipt_verified", count=n, total=self.total)
            self.bar.value = n / self.total
        self.save.text = f"{label_for(self.action)} ({n})"
        values = self.values()
        self.save.set_enabled(
            bool(
                self.ready
                and n
                and not self.busy
                and (not self.receive or values["condition"])
                and (not self.scan or self.scan["step"] == "review")
            )
        )

    def all_receipts(self):
        self.mark(self.ids, {}, len(self.checked) != self.total)

    def mark(self, ids, destination, checked):
        if self.scan or self.busy or not self.ready:
            return
        for k in ids:
            if checked:
                self.checked[k] = destination
            else:
                self.checked.pop(k, None)
        self.draw()
        self.refresh()

    async def disclosure(self):
        self.expanded = not self.expanded
        await self.load()

    async def filter(self):
        self.group_offset = 0
        self.group_id = None
        await self.load()

    async def move(self, start):
        self.group_offset = start
        self.group_id = None
        await self.load()

    async def expand(self, key):
        self.group_id = None if key == self.group_id else key
        await self.load()

    async def order(self, key):
        self.descending = key == self.sort and not self.descending
        self.sort = key
        await self.load()

    async def retry(self):
        await self.load(self.offset)

    async def load(self, offset=0):
        if not self.active() or self.busy:
            return
        self.generation += 1
        current = self.generation
        self.offset = offset
        self.failure.set_visibility(False)
        self.results.clear()
        self.results.set_visibility(self.expanded)
        self.loading.set_visibility(self.expanded)
        self.ready = not self.expanded
        self.refresh()
        if not self.expanded:
            return
        query = dict(
            lines=self.lines,
            action=self.action,
            offset=offset,
            group_id=self.group_id,
            group_offset=self.group_offset,
            q=(self.search.value or "") if self.large else "",
            sort=self.sort,
            descending=self.descending,
        )
        try:
            result = await self.page.api.request(
                "POST", self.url + "/return-items", json=query, _cancellable_read=True
            )
        except ApiError as exc:
            if current == self.generation and self.active():
                self.context.clear()
                self.context.set_visibility(False)
                self.message.text = error_text(exc, self.page.on_error)
                self.failure.set_visibility(True)
                self.loading.set_visibility(False)
            return
        if current != self.generation or not self.active():
            return
        self.loading.set_visibility(False)
        self.ready = True
        self.data = result
        if not self.receive:
            self.receipt_info()
        self.draw()
        self.refresh()

    def receipt_info(self):
        self.context.clear()
        self.context.set_visibility(True)
        with (
            self.context,
            ui.element("div").classes(
                "w-full grid grid-cols-1 sm:grid-cols-2 gap-2 rounded-lg bg-slate-50 p-3"
            ),
        ):
            for k, mixed, label, plural, icon in (
                (
                    "received_by",
                    "different_workers",
                    "receipt_by",
                    "receipt_workers",
                    "person_outline",
                ),
                (
                    "staging_area",
                    "different_areas",
                    "receipt_area",
                    "receipt_areas",
                    "place",
                ),
            ):
                with ui.row().classes("items-center flex-nowrap gap-2"):
                    ui.icon(icon, color="primary", size="20px")
                    with ui.column().classes("min-w-0 gap-0"):
                        ui.label(tr(label)).classes(MUTED)
                        ui.label(
                            tr(plural)
                            if self.data[mixed]
                            else self.data[k] or tr("receipt_none")
                        ).props("dir=auto").classes(
                            "font-bold text-sm max-w-full break-words"
                        )

    def draw(self):
        if not self.ready or not self.expanded:
            return
        self.results.clear()
        with self.results:
            if self.receive:
                self.items(self.data["items"], {})
                if not self.data["total"]:
                    ui.label(tr("ext_empty")).classes(MUTED)
            else:
                for group in self.data["groups"]:
                    self.destination(group)
                if not self.data["group_total"]:
                    ui.label(tr("receipt_empty")).classes(MUTED)
                pager(self.group_offset, self.data["group_total"], 4, self.move)

    def checkbox(self, ids, destination, label):
        n = sum(k in self.checked for k in ids)
        control = ui.checkbox(
            value=True if n == len(ids) else None if n else False,
            on_change=lambda e: self.mark(ids, destination, bool(e.value)),
        ).props("dense")
        control.props["aria-label"] = label
        control.set_enabled(
            not self.scan and (self.receive or bool(destination["space_id"]))
        )

    def destination(self, group):
        ids = group["ids"]
        home = {k: group[k] for k in ("space_id", "box_id")}
        name = " · ".join(filter(None, (group["box"], group["space_name"])))
        verified = sum(k in self.checked for k in ids)
        expanded = not self.large or group["group_id"] == self.group_id
        tone = (
            "bg-teal-50 text-teal-900 text-xs font-bold"
            if verified == len(ids)
            else HEAD
        )
        address = " · ".join(filter(None, (name, group["address"])))
        with ui.column().classes(FRAME).props("data-return-destination"):
            with ui.row().classes(ROW + " py-2 " + tone):
                if self.large or len(ids) > 1:
                    self.checkbox(
                        ids,
                        home,
                        tr("receipt_all", address=address or tr("receipt_missing")),
                    )
                art = "box" if group["box"] else "rack"
                ui.image(f"/static/physical-spaces/return-{art}.svg").props(
                    'alt="" fit=contain no-spinner ratio=1.26'
                ).classes("w-11 shrink-0")
                with ui.column().classes("flex-1 min-w-0 gap-0") as heading:
                    if self.large:
                        heading.classes("cursor-pointer").on(
                            "click", partial(self.expand, group["group_id"])
                        )
                    if name:
                        with ui.row().classes("gap-1 items-center text-sm"):
                            if group["box"]:
                                ui.label(group["box"]).props("dir=ltr")
                                ui.label("·")
                            ui.label(group["space_name"]).props("dir=auto")
                        ui.label(group["address"]).classes(
                            "text-primary max-w-full break-all"
                        ).props("dir=ltr")
                    else:
                        ui.label(tr("receipt_missing")).classes("text-amber-900")
                if verified == len(ids):
                    ui.icon("check_circle", color="teal", size="18px")
                ui.label(f"{verified} / {len(ids)}").props("dir=ltr")
                if self.large:
                    b = ui.button(
                        icon="expand_less" if expanded else "expand_more",
                        on_click=partial(self.expand, group["group_id"]),
                    ).props("round flat dense data-expand-destination")
                    b.props["aria-label"] = address or tr("receipt_missing")
                    b.props(f"aria-expanded={str(expanded).lower()}")
            if expanded:
                self.items([r for r in self.data["items"] if r["id"] in ids], home)

    def items(self, rows, home):
        with (
            ui.column()
            .classes(FRAME if self.receive else "w-full gap-0")
            .props("role=table data-return-table") as table
        ):
            table.props["aria-label"] = tr("group_items")
            if self.large and self.receive and rows:
                with ui.row().classes(ROW + " py-1 " + HEAD).props("role=row"):
                    self.checkbox([r["id"] for r in rows], home, tr("receipt_page"))
                    for key, label, width in (
                        ("title", "item", "flex-1"),
                        ("aggregation_number", "ext_number", "w-1/3 sm:w-1/4"),
                    ):
                        active = self.sort == key
                        icon = (
                            ("arrow_downward" if self.descending else "arrow_upward")
                            if active
                            else "unfold_more"
                        )
                        with (
                            ui.element("div")
                            .classes(width)
                            .props(
                                "role=columnheader aria-sort="
                                + (
                                    ("descending" if self.descending else "ascending")
                                    if active
                                    else "none"
                                )
                            )
                        ):
                            ui.button(
                                tr(label), color=None, on_click=partial(self.order, key)
                            ).props(SMALL + " size=sm icon-right=" + icon)
            for index, r in enumerate(rows):
                with (
                    ui.row()
                    .classes(
                        ROW
                        + " py-2 "
                        + (DIVIDER if index or self.large or not self.receive else "")
                    )
                    .props("role=row data-return-item")
                ):
                    self.checkbox([r["id"]], home, r["aggregation_number"])
                    if not self.large or not self.receive:
                        ui.icon("folder", color="primary", size="19px").classes(
                            "rounded-lg bg-blue-50 p-2 max-sm:hidden"
                        )
                    with ui.column().classes("flex-1 min-w-0 gap-0").props("role=cell"):
                        ui.label(r["title"]).props("dir=auto").classes(
                            "text-sm font-bold max-w-full break-words"
                        )
                        if not self.receive:
                            for mixed, k in (
                                ("different_areas", "staging_area"),
                                ("different_workers", "received_by"),
                            ):
                                if self.data[mixed]:
                                    ui.label(r[k] or tr("receipt_none")).props(
                                        "dir=auto"
                                    ).classes(MUTED + " max-w-full break-words")
                        if not self.large or not self.receive:
                            self.number(r)
                    if self.large and self.receive:
                        with (
                            ui.element("div")
                            .classes("w-1/3 sm:w-1/4")
                            .props("role=cell")
                        ):
                            self.number(r)
        if self.large:
            pager(self.offset, self.data["total"], 5, self.load)

    @staticmethod
    def number(row):
        ui.label(row["aggregation_number"]).props("dir=ltr").classes(
            "text-primary text-xs font-bold max-w-full break-all"
        )

    def scanner(self):
        with ui.column().classes(
            "w-full rounded-lg bg-blue-50 p-2 gap-2"
        ) as self.scanner_panel:
            with ui.row().classes(STRIP):
                self.progress = (
                    ui.label()
                    .classes("font-bold text-sm")
                    .props("role=status aria-live=polite")
                )
                ui.space()
                ui.button(
                    tr("discard_scans"), on_click=partial(self.advance, "cancel")
                ).props(SMALL)
            ui.label(
                tr("receipt_scan_items" if self.receive else "receipt_scan_homes")
            ).classes(MUTED)
            self.frame = (
                ui.input(t("scan_input"))
                .classes("w-full bg-white")
                .props(
                    "outlined dense autocomplete=off data-scan-frame :input-style=\"{direction: 'ltr'}\""
                )
            )
            self.frame.on("keydown", self.observe, js_handler=SCAN_FRAME)
            with ui.row().classes(STRIP):
                self.finish = ui.button(
                    tr("finish_items"), on_click=partial(self.advance, "finish")
                ).props("outline no-caps")
                label_button(self.page.api, "worker", None, self.page.on_error)
            self.scan_error = (
                ui.label().classes("text-negative empty:hidden").props("role=alert")
            )
        self.scanner_panel.set_visibility(False)

    async def start(self):
        async with self.lock:
            if self.scan or self.busy:
                return
            try:
                result = await self.page.api.request(
                    "PUT",
                    SCAN + str(uuid4()),
                    json=dict(action=self.action, lines=self.lines),
                )
            except ApiError as exc:
                self.error.text = error_text(exc, self.page.on_error)
                return
            if self.active():
                self.error.text = ""
                self.manual = self.checked
                self.update_scan(result)

    async def observe(self, event):
        async with self.lock:
            if not self.scan or self.busy:
                return
            payload = dict(
                event.args, event_id=str(uuid4()), version=self.scan["version"]
            )
            for attempt in range(2):
                try:
                    result = await self.page.api.request(
                        "POST", SCAN + self.scan["id"] + "/input", json=payload
                    )
                except ApiError as exc:
                    if not attempt and exc.status_code in (0, 502, 503, 504):
                        continue
                    self.scan_error.text = error_text(exc, self.page.on_error)
                    return
                self.update_scan(result)
                return

    async def advance(self, action):
        async with self.lock:
            if not self.scan or self.busy:
                return
            try:
                result = await self.page.api.request(
                    "POST",
                    SCAN + self.scan["id"] + "/step",
                    json=dict(action=action, version=self.scan["version"]),
                )
            except ApiError as exc:
                self.scan_error.text = error_text(exc, self.page.on_error)
                return
            self.update_scan(None if action == "cancel" else result)

    def update_scan(self, data):
        if not self.active():
            return
        self.scan = data
        self.scanner_panel.set_visibility(bool(data))
        self.begin.set_visibility(not data)
        self.scan_error.text = ""
        if data:
            self.checked = {
                r["id"]: dict(space_id=r["space_id"], box_id=r["box_id"])
                for r in data["lines"]
                if r["scanned"]
            }
            step = data["step"]
            self.progress.text = (
                t("scan_step_" + step) + f" · {len(self.checked)} / {self.total}"
            )
            self.finish.set_visibility(step == "items")
            self.finish.set_enabled(bool(self.checked))
            self.frame.set_visibility(step != "review")
            if self.frame.visible:
                self.frame.run_method("focus")
        else:
            self.checked = self.manual
        self.draw()
        self.refresh()

    async def confirm(self):
        if self.busy or self.lock.locked() or not self.save.enabled:
            return
        payload = self.values()
        if self.receive and not payload["staging_area"]:
            del payload["staging_area"]
        selected = [
            dict(r, **self.checked[r["id"]])
            for r in self.lines
            if r["id"] in self.checked
        ]
        payload.update(action=self.action, lines=selected)
        if self.scan:
            payload["scan_session_id"] = self.scan["id"]
        if self.command.get("payload") != payload:
            self.command = dict(key=str(uuid4()), payload=payload)
        self.busy = True
        self.dialog.props("persistent")
        self.card.classes(add="pointer-events-none")
        self.close.disable()
        self.back_button.disable()
        self.save.disable()
        try:
            await self.page.api.request(
                "POST",
                self.url + "/handling",
                json=dict(command_id=self.command["key"], **payload),
            )
        except ApiError as exc:
            self.busy = False
            if self.active():
                self.card.classes(remove="pointer-events-none")
                self.dialog.props(remove="persistent")
                self.close.enable()
                self.back_button.enable()
                self.error.text = error_text(exc, self.page.on_error)
                self.refresh()
            return
        self.dialog.close()
        if self.parent is not None:
            self.parent.close()
        if self.page.active():
            self.success(selected, payload.get("staging_area"))
            await self.page.table.load()

    def success(self, selected, area):
        number = len(selected)
        saved = {r["id"] for r in selected}

        async def details():
            result.close()
            if self.page.active():
                await self.page.show_group(self.group)

        def open_shelves():
            result.close()
            # Each receipt advances the version once. The preview checks the new versions.
            held = [
                dict(r, version=r["version"] + 1, state="received")
                for r in self.rows
                if r["id"] in saved
            ]
            ReturnDialog(self.page, held, "reshelve")

        with (
            self.page.container,
            ui.dialog().on("hide", lambda: result.clear()) as result,
            ui.card().classes(CARD).props("data-return-success"),
        ):
            with banner(
                self.art,
                tr("receipt_received" if self.receive else "receipt_placed"),
                None,
                self.rows[0],
                number,
                compact=True,
            ):
                ui.button(icon="close", on_click=result.close).props(
                    "flat round"
                ).tooltip(t("close"))
            with ui.column().classes("w-full text-center items-center gap-2"):
                ui.icon("check_circle", color="teal", size="50px")
                ui.label(item_count(number)).classes("font-bold text-lg")
                ui.label(
                    tr("receipt_done" if self.receive else "receipt_saved")
                ).classes("text-slate-600")
                if area:
                    with ui.row().classes("items-center justify-center gap-1"):
                        ui.icon("place", color="primary")
                        ui.label(tr("receipt_area") + " ·")
                        ui.label(area).props("dir=auto").classes(
                            "font-bold max-w-full break-words"
                        )
            with ui.row().classes(STRIP + " justify-evenly rounded-lg bg-slate-50 p-3"):
                for key, n in (
                    (
                        "receipt_remaining" if self.receive else "receipt_waiting",
                        self.total - number,
                    ),
                    ("receipt_waiting" if self.receive else "reshelved", number),
                ):
                    with ui.column().classes("gap-0 items-center"):
                        ui.label(str(n)).classes("font-bold text-lg")
                        ui.label(tr(key)).classes(MUTED)
            with ui.row().classes(FOOT):
                ui.button(tr("receipt_details"), on_click=details).props(
                    "flat no-caps data-return-details"
                )
                if self.receive:
                    ui.button(
                        tr("receipt_open", count=number),
                        icon="shelves",
                        on_click=open_shelves,
                    ).props("unelevated no-caps data-open-reshelving")
                else:
                    ui.button(t("close"), on_click=result.close).props(
                        "unelevated no-caps"
                    )
        result.open()
