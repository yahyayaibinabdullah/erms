"""Pack a selection into one box with one review."""

import asyncio
from functools import partial
from uuid import uuid4

from nicegui import ui

from . import physical_packing_views as view
from .aggregation_movement_dialog import affected_rows
from .api_client import ApiError
from .classification_labels import classification_title
from .i18n_catalogue import render_message
from .physical_location_views import action_row, FOOT, PRIMARY
from .physical_scan_views import picture as scan_picture
from .physical_scan_workbench import FRAME, error_text
from .physical_space_messages import space_text as t

SIZE = 4
LIMIT = 100
CARD = "w-full !max-w-[678px] !max-h-[94dvh] flex-nowrap gap-0 p-0 rounded-xl overflow-hidden"


class PackingDialog:
    def __init__(self, browser, box, members, detail, revision):
        self.browser, self.api = browser, browser.api
        self.detail, self.revision = detail, revision
        self.box = box
        self.used = None if members["restricted"] else members["total"]
        self.path = f"/api/v1/physical-spaces/boxes/{box['id']}"
        self.sides = {"current": box["can_pack_current"], "assigned": bool(box["assigned_space_id"])}
        self.chosen = {}
        self.recent = []
        self.mode = "search"
        self.query = ""
        self.branch = []
        self.cursors = [None]
        self.page = self.list_page = self.sequence = self.scanning = 0
        self.scan_lock = asyncio.Lock()
        self.approved = self.saved = None
        self.pending = self.saving = False
        self.result = None

    def current(self):
        return self.browser.current(self.revision) and self.dialog.value and not self.dialog._deleted

    def operation(self):
        if all(self.sides.values()):
            return "relocate"
        return "move" if self.sides["current"] else "home"

    def already(self, item):
        return all(
            not self.sides[side] or item[key] for side, key in (("current", "present"), ("assigned", "home"))
        )

    def extra(self):
        return sum(not (row["present"] or row["home"]) for row in self.chosen.values())

    def full(self):
        if self.used is None:
            return self.box["full"]
        return self.box["box_limit"] is not None and self.used + self.extra() >= self.box["box_limit"]

    def blocked(self, item):
        if self.already(item):
            return t("pack_already")
        if item["id"] in self.chosen:
            return t("pack_duplicate")
        if self.full() and not (item["present"] or item["home"]):
            return t("pack_no_room")
        if len(self.chosen) >= LIMIT:
            return t("transaction_limit")
        return ""

    def ready(self):
        return bool(self.chosen and any(self.sides.values()) and not self.pending and not self.scanning)

    async def open(self):
        with ui.dialog() as self.dialog, ui.card().props("data-box-pack").classes(CARD):
            self.dialog.props["aria-label"] = t("pack_item")
            self.dialog.on("hide", self.closed)
            self.header = ui.column().classes("shrink-0 w-full gap-0")
            with ui.column().classes("w-full flex-nowrap overflow-y-auto min-h-0 gap-3.5 px-3 sm:px-6 py-4"):
                self.hero = ui.column().classes("w-full gap-0 shrink-0")
                self.controls = ui.column().classes("w-full gap-3 shrink-0 empty:hidden")
                self.results = ui.column().classes("w-full gap-2.5 shrink-0 empty:hidden")
                self.info = ui.column().classes("w-full gap-2 shrink-0 empty:hidden")
                with ui.column().classes("w-full gap-1 shrink-0") as self.editor:
                    with action_row().classes("gap-1 font-medium items-center"):
                        ui.label(t("pack_reason"))
                    self.reason = (
                        ui.textarea(placeholder=t("pack_placeholder"))
                        .props("outlined dense rows=2 data-pack-reason")
                        .classes("w-full")
                    )
                    self.reason.bind_visibility_from(self.editor, "visible")
                    self.reason.props["aria-label"] = t("pack_reason")
                    ui.label(t("pack_history")).classes(view.SMALL)
                self.notice = ui.label().props("role=alert").classes("text-negative text-sm empty:hidden")
            self.footer = action_row().classes(FOOT + " max-sm:px-2 max-sm:gap-1")
        self.dialog.open()
        await self.show("search")

    def close(self):
        if not self.saving:
            self.dialog.close()

    async def closed(self):
        self.sequence += 1
        if self.saved and self.browser.current(self.revision):
            self.detail.close()
            await self.browser.details("holdings")
        self.dialog.delete()

    def enable_save(self):
        if self.mode == "review":
            self.primary.set_enabled(
                bool(self.ready() and self.approved)
            )

    def update(self):
        self.hero.clear()
        with self.hero:
            done = self.mode == "done"
            if done:
                with (
                    action_row()
                    .props("role=status")
                    .classes(
                        "mb-3 w-full items-center gap-2 rounded-lg bg-emerald-50 text-teal-800 px-3 py-2.5"
                    )
                ):
                    ui.icon("check", size="18px")
                    key = "pack_saved_home" if self.operation() == "home" else "pack_saved"
                    ui.label(t(key, items=view.aggregation_count(len(self.recent)), box=self.box["code"]))
            view.summary(self.box, self.used, self.extra(), len(self.chosen), done)
        self.footer.clear()
        with self.footer:
            if self.mode == "done":
                ui.button(t("close"), on_click=self.close).props("flat no-caps")
                ui.button(t("pack_more"), icon="add_box", on_click=self.again).props(PRIMARY).set_enabled(
                    not self.pending and self.result is not None and not self.box["full"]
                )
                return
            if self.mode == "review":
                ui.button(t("loc_back"), icon="arrow_back_ios_new", on_click=self.back).props(
                    "flat no-caps data-pack-back"
                ).set_enabled(not self.pending)
            elif self.mode == "list":
                ui.button(t("pack_more_items"), icon="add", on_click=self.back).props(view.FLAT)
            else:
                with ui.button(t("pack_list"), icon="checklist", on_click=partial(self.show, "list")).props(
                    "flat no-caps dense data-packing-list"
                ) as button:
                    ui.badge(str(len(self.chosen)), color="blue-1", text_color="blue-9").classes("ms-1.5")
                    button.set_enabled(self.ready())
            with action_row().classes("ms-auto items-center gap-1 sm:gap-3"):
                ui.button(render_message("common.action.cancel"), on_click=self.close).props(
                    "flat dense no-caps color=blue-grey-8"
                )
                if self.mode == "review":
                    self.primary = ui.button(t("pack_save"), icon="save", on_click=self.save).props(
                        PRIMARY + " data-pack-save"
                    )
                    self.enable_save()
                else:
                    self.primary = ui.button(t("pack_review"), icon="visibility", on_click=self.review).props(
                        PRIMARY + " data-pack-review"
                    )
                    self.primary.set_enabled(self.ready())
                if self.pending:
                    self.primary.props("loading")

    def guidance(self):
        self.info.clear()
        with self.info, action_row().classes("items-center flex-nowrap gap-1.5 " + view.SMALL):
            ui.icon("info_outline", size="17px", color="primary")
            ui.label(
                t(
                    "transaction_limit"
                    if len(self.chosen) >= LIMIT
                    else "pack_no_room" if self.full() else "pack_hint"
                )
            )

    async def show(self, mode):
        if not self.current() or self.pending:
            return
        self.sequence += 1
        self.mode = mode
        self.notice.set_text("")
        for host in (self.header, self.controls, self.results, self.info):
            host.clear()
        with self.header:
            view.heading(mode == "review", mode == "done", self.close)
        self.editor.set_visibility(mode == "review" and bool(self.approved.get("offer_reason")))
        self.update()
        if mode == "review":
            self.draw_list(0)
            self.impact()
            return
        self.guidance()
        if mode == "list":
            self.draw_list(0)
            return
        with self.controls:
            if self.box["assigned_space_id"]:
                with action_row().classes("w-full gap-2 items-center"):
                    for side in self.sides:
                        if side == "current" and not self.box["can_pack_current"]:
                            continue
                        ui.checkbox(
                            t(side + "_box"),
                            value=self.sides[side],
                            on_change=partial(self.side_changed, side),
                        ).props("dense")
                        if self.box[side + "_address"]:
                            ui.label(self.box[side + "_address"]).props("dir=ltr").classes(
                                view.SMALL + " break-all"
                            )
            with action_row().classes("w-full items-center justify-between gap-1"):
                ui.label(
                    t({"search": "pack_select", "browse": "pack_browse", "scan": "pack_scan"}[mode])
                ).classes(view.TITLE)
                if mode == "search":
                    self.paging = action_row().classes("gap-1")
                else:
                    ui.button(
                        t("pack_back_search"), icon="chevron_left", on_click=partial(self.show, "search")
                    ).props(view.FLAT)
            if mode == "search":
                with action_row().classes("w-full items-center gap-2"):
                    self.search = (
                        ui.input(placeholder=t("pack_search"), value=self.query)
                        .props("outlined dense clearable maxlength=200 data-pack-search")
                        .classes("flex-1 min-w-0 max-sm:basis-full")
                    )
                    self.search.props["aria-label"] = t("pack_search")
                    with self.search.add_slot("prepend"):
                        ui.icon("search", size="20px").classes("text-slate-500")
                    self.search.on_value_change(self.search_changed)
                    ui.button(
                        t("req_browse"), icon="account_tree", on_click=partial(self.show, "browse")
                    ).props(view.BUTTON + " data-pack-browse")
                    ui.button(
                        t("pack_labels"), icon="qr_code_scanner", on_click=partial(self.show, "scan")
                    ).props(view.BUTTON + " data-pack-scan")
                self.search.run_method("focus")
            elif mode == "browse":
                self.breadcrumbs = action_row().classes("items-center w-full gap-1")
            else:
                self.scan_controls()
                return
        await self.load(0)

    async def side_changed(self, side, event):
        if not self.current() or self.pending:
            return
        if not event.value and not self.sides["assigned" if side == "current" else "current"]:
            event.sender.set_value(True)
            return
        self.sides[side] = event.value
        self.chosen = {k: v for k, v in self.chosen.items() if not self.already(v)}
        await self.show(self.mode)

    async def search_changed(self, event):
        if self.mode == "search" and self.current() and not self.pending:
            self.query = event.value or ""
            await self.load(0, debounce=True)

    async def branch_at(self, index, node=None):
        if self.pending or self.mode != "browse":
            return
        self.branch = self.branch[:index]
        if node:
            self.branch.append(node)
        self.cursors = [None]
        await self.load(0)

    def crumbs(self):
        self.breadcrumbs.clear()
        with self.breadcrumbs:
            for i, caption in enumerate([t("pack_schemes"), *(node[1] for node in self.branch)]):
                if i:
                    ui.icon("chevron_right", size="15px").classes("rtl:-scale-x-100")
                if i == len(self.branch):
                    ui.label(caption).classes("text-xs font-semibold break-words")
                else:
                    ui.button(caption, on_click=partial(self.branch_at, i)).props(view.FLAT + " size=sm")
            self.paging = action_row().classes("ms-auto gap-1")

    async def fetch(self, page, seq):
        params = dict(offset=page * SIZE, limit=SIZE, mode=self.operation())
        if self.mode == "search":
            params["q"] = self.query
        elif not self.branch:
            schemes = await self.api.browse_schemes(limit=SIZE + 1, offset=page * SIZE)
            return dict(items=schemes[:SIZE], has_more=len(schemes) > SIZE, nodes="scheme")
        else:
            kind, _, key = self.branch[-1]
            if kind in ("scheme", "branch"):
                path = (
                    f"classification-schemes/{key}/roots"
                    if kind == "scheme"
                    else f"classifications/{key}/children"
                )
                data = await self.api.browse_page(path, cursor=self.cursors[page], limit=SIZE)
                if self.current() and seq == self.sequence:
                    self.cursors[page + 1 :] = [data.get("next_cursor")]
                return dict(
                    items=data["items"], has_more=bool(data.get("next_cursor")), nodes="classification"
                )
            params["classification_id" if kind == "leaf" else "parent_id"] = key
        return await self.api.request("GET", self.path + "/packing-options", params=params)

    async def load(self, page, debounce=False):
        if self.pending or self.mode not in ("search", "browse"):
            return
        self.sequence += 1
        seq = self.sequence
        self.page = page
        self.result = None
        self.notice.set_text("")
        if self.mode == "browse":
            self.crumbs()
        self.paging.clear()
        self.results.clear()
        with self.results:
            ui.spinner().classes("self-center my-6")
        if debounce:
            await asyncio.sleep(0.24)
            if not self.current() or seq != self.sequence:
                return
        try:
            result = await self.fetch(page, seq)
        except ApiError as error:
            if self.current() and seq == self.sequence:
                self.results.clear()
                self.notice.set_text(self.browser.error_text(error))
                with self.results:
                    ui.button(t("pack_retry"), icon="refresh", on_click=partial(self.load, page)).props(
                        view.FLAT
                    )
            return
        if self.current() and seq == self.sequence:
            self.result = result
            with self.paging:
                view.pager(page, result.get("total"), result["has_more"], self.load, SIZE)
            self.rows()

    def rows(self):
        result = self.result
        self.results.clear()
        browse = self.mode == "browse"
        with self.results, ui.column().classes(view.PANEL):
            if not result.get("nodes"):
                view.labels(True, browse)
            if not result["items"]:
                ui.label(t("pack_none" if browse else "req_no_matches")).classes("p-4 " + view.SMALL)
            for item in result["items"]:
                if result.get("nodes"):
                    kind = (
                        "scheme"
                        if result["nodes"] == "scheme"
                        else "leaf" if item["is_terminal"] else "branch"
                    )
                    caption = classification_title(item) or item["code"]
                    node = (kind, caption, item["id"])
                    ui.button(
                        item["code"] + " · " + caption,
                        icon="account_tree",
                        on_click=partial(self.branch_at, len(self.branch), node),
                    ).props("flat no-caps icon-right=chevron_right data-pack-node").classes(
                        "w-full min-h-[48px] border-b border-slate-100"
                    )
                else:
                    self.row(item, browse)

    def row(self, item, browse):
        key = item["id"]
        picked = key in self.chosen
        disabled = not picked and bool(self.blocked(item))
        style = (
            "bg-[#eff8ff] border-s-[3px] border-s-sky-600"
            if picked
            else ("text-slate-500" if disabled else "cursor-pointer hover:bg-sky-50")
        )
        with (
            ui.grid()
            .classes(
                view.grid(True, browse) + " relative py-2 min-h-[60px] border-t border-slate-200 " + style
            )
            .props(f"data-pack-item={key}") as line
        ):
            check = ui.checkbox(value=picked, on_change=partial(self.toggle, item)).props("dense")
            check.props["aria-label"] = item["title"] + " · " + item["code"]
            check.set_enabled(not disabled)
            if not disabled:
                line.on("click", lambda: check.set_value(not check.value))
            ui.icon("folder", size="17px", color="blue-grey-6" if disabled else "primary").classes(
                "p-1.5 rounded-md " + ("bg-white" if picked else "bg-sky-50")
            )
            view.identity(item)
            view.source(item, True, self.already(item))
            if browse:
                node = ("parent", item["title"], key)
                arrow = (
                    ui.button(icon="chevron_right")
                    .props("flat dense round data-pack-children")
                    .classes("absolute end-1 top-3 rtl:-scale-x-100")
                )
                arrow.on("click.stop", partial(self.branch_at, len(self.branch), node))
                arrow.props["aria-label"] = t("pack_children") + " " + item["code"]

    def toggle(self, item, event):
        if self.pending or self.mode not in ("search", "browse") or not self.result:
            return
        if event.value and not self.blocked(item):
            self.chosen[item["id"]] = item
        elif not event.value:
            self.chosen.pop(item["id"], None)
        self.rows()
        self.update()
        self.guidance()

    def scan_controls(self):
        with ui.grid(columns="auto minmax(0,1fr)").classes(
            "items-center gap-3 w-full rounded-lg bg-sky-50 px-3 py-2"
        ):
            ui.icon(scan_picture("items")).props("aria-hidden=true").classes("!w-[90px] !h-[62px]")
            ui.label(t("pack_scan_hint")).classes(view.SMALL)
        with action_row().classes("w-full items-center gap-2"):
            self.scan = (
                ui.input(placeholder="W1-A-…")
                .props("outlined dense autocomplete=off autocapitalize=off spellcheck=false data-pack-code")
                .classes("min-w-0 flex-1")
            )
            self.scan.props(":input-style=\"{direction: 'ltr',textAlign: 'match-parent'}\"")
            self.scan.props["aria-label"] = t("scan_packing_item")
            with self.scan.add_slot("prepend"):
                ui.icon("qr_code_scanner", color="primary", size="20px")
            self.scan.on("keydown", self.scanned, js_handler=FRAME)
            ui.button(t("pack_add"), icon="add", on_click=self.typed).props(view.BUTTON)
        self.scan.run_method("focus")

    async def typed(self):
        value = (self.scan.value or "").strip()
        self.scan.set_value("")
        self.scan.run_method("focus")
        if value:
            await self.add_code(value)

    async def scanned(self, event):
        await self.add_code(event.args["value"])

    async def add_code(self, value):
        if self.mode != "scan" or self.pending:
            return
        self.scanning += 1
        self.update()
        seq = self.sequence
        try:
            async with self.scan_lock:
                if seq != self.sequence or not self.current():
                    return
                item = await self.api.request(
                    "GET", self.path + "/packing-item", params=dict(label=value, mode=self.operation())
                )
                if not self.current() or seq != self.sequence:
                    return
                self.results.clear()
                error = self.blocked(item)
                self.notice.set_text(error)
                if not error:
                    self.chosen[item["id"]] = item
                    with (
                        self.results,
                        action_row()
                        .classes("w-full items-center rounded-lg bg-emerald-50 text-teal-800 p-2 gap-2")
                        .props("role=status"),
                    ):
                        ui.icon("check", size="17px")
                        ui.label(t("pack_added"))
                        view.identity(item)
                    self.guidance()
        except ApiError as error:
            if self.current() and seq == self.sequence:
                self.results.clear()
                self.notice.set_text(error_text(error, self.browser.error_text))
        finally:
            self.scanning -= 1
            if self.current():
                self.update()

    def draw_list(self, page):
        self.list_page = min(page, (len(self.chosen) - 1) // SIZE)
        self.results.clear()
        with self.results:
            with action_row().classes("w-full items-center gap-2"):
                ui.label(t("pack_list")).classes(view.TITLE)
                ui.badge(str(len(self.chosen)), color="blue-1", text_color="blue-9")
                if len(self.chosen) > SIZE:
                    with action_row().classes("ms-auto"):
                        view.pager(
                            self.list_page,
                            len(self.chosen),
                            (self.list_page + 1) * SIZE < len(self.chosen),
                            self.draw_list,
                            SIZE,
                        )
            with ui.column().classes(view.PANEL):
                view.labels(False, False)
                start = self.list_page * SIZE
                for item in list(self.chosen.values())[start : start + SIZE]:
                    view.selected_row(item, partial(self.remove, item["id"]))

    async def remove(self, key):
        if self.pending or self.mode not in ("list", "review"):
            return
        self.chosen.pop(key, None)
        self.approved = None
        if not self.chosen:
            await self.back()
        elif self.mode == "review":
            await self.review()
        else:
            self.update()
            self.draw_list(self.list_page)
            self.guidance()

    def impact(self):
        impact = self.approved
        with self.info:
            with action_row().classes("items-center w-full gap-1.5 " + view.SMALL):
                ui.icon("home", size="16px", color="primary")
                ui.label(
                    t(
                        {"move": "pack_unchanged", "home": "pack_home_only", "relocate": "pack_both"}[
                            self.operation()
                        ]
                    )
                )
                count = impact["affected_count"]
                if count:
                    rows = impact["affected"]
                    only_records = len(rows) == count and all(row["entity_type"] == "record" for row in rows)
                    caption = t("move_records" if only_records else "affected_locations")
                    toggle = (
                        ui.button(
                            f"{caption} ({count})",
                        )
                        .props("icon-right=expand_more")
                        .props(view.FLAT + " data-pack-impact")
                        .classes("ms-auto text-xs")
                    )
            if count:
                with ui.column().classes("w-full max-h-48 overflow-auto gap-2") as affected:
                    affected_rows(rows, count)
                affected.set_visibility(False)

                def disclose():
                    affected.set_visibility(not affected.visible)
                    toggle.props(f"icon-right={'expand_less' if affected.visible else 'expand_more'}")
                    toggle.props["aria-expanded"] = str(affected.visible).lower()

                toggle.on_click(disclose).props("aria-expanded=false")

    async def back(self):
        if not self.pending:
            self.approved = None
            await self.show("search")

    async def review(self):
        if not self.ready():
            return
        self.pending = True
        self.sequence += 1
        self.approved = None
        self.update()
        self.notice.set_text("")
        body = dict(
            mode=self.operation(),
            box_version=self.box["version"],
            items=[dict(id=i, version=row["version"]) for i, row in self.chosen.items()],
        )
        try:
            preview = await self.api.request("POST", self.path + "/packing-preview", json=body)
        except ApiError as error:
            if self.current():
                self.pending = False
                if self.mode == "review":
                    await self.back()
                self.update()
                self.notice.set_text(self.browser.error_text(error))
            return
        if self.current():
            self.pending = False
            self.used = preview["used"]
            self.box = dict(self.box, box_limit=preview["box_limit"])
            self.approved = dict(**preview, body=body, key=str(uuid4()))
            await self.show("review")

    async def save(self):
        if not self.current() or not self.ready() or not self.approved:
            return
        reason = (self.reason.value or "").strip() if self.editor.visible else ""
        self.pending = True
        self.update()
        self.dialog.props("persistent")
        self.saving = True
        self.reason.disable()
        self.notice.set_text("")
        try:
            await self.api.request(
                "POST",
                self.path + "/pack",
                headers={"Idempotency-Key": self.approved["key"]},
                json=dict(**self.approved["body"], review_token=self.approved["review_token"],
                          **({"reason": reason} if reason else {})),
            )
        except ApiError as error:
            if self.current():
                self.pending = False
                if error.status_code in (403, 404, 409, 412, 422):
                    self.approved = None
                self.notice.set_text(self.browser.error_text(error))
            return
        finally:
            if self.current():
                self.dialog.props(remove="persistent")
                self.saving = False
                self.reason.enable()
                self.update()
        if not self.current():
            return
        self.saved = True
        self.recent = list(self.chosen)
        self.chosen.clear()
        self.approved = None
        self.mode = "done"
        self.editor.set_visibility(False)
        self.header.clear()
        with self.header:
            view.heading(False, True, self.close)
        self.results.clear()
        self.info.clear()
        if reason:
            with self.info, ui.column().classes("w-full gap-1 bg-slate-50 rounded-lg p-3"):
                ui.label(t("pack_last_reason")).classes(view.SMALL)
                ui.label(reason).props("dir=auto").classes("max-w-full break-words whitespace-pre-wrap")
        self.result = None
        self.update()
        await self.receipt(0)

    async def receipt(self, page):
        self.pending = True
        self.footer.clear()
        self.notice.set_text("")
        self.results.clear()
        with self.results:
            ui.spinner().classes("my-6 self-center")
        try:
            box, members = await asyncio.gather(
                self.api.request("GET", self.path),
                self.api.request(
                    "GET",
                    self.path + "/members",
                    params=dict(offset=page * SIZE, limit=SIZE, first=self.recent),
                ),
            )
        except ApiError as error:
            if self.current():
                self.results.clear()
                self.notice.set_text(self.browser.error_text(error))
                with self.footer:
                    ui.button(t("close"), on_click=self.close).props(view.FLAT)
                    ui.button(t("pack_retry"), icon="refresh", on_click=partial(self.receipt, page))
            return
        if not self.current():
            return
        self.pending = False
        self.box = box
        self.used = None if members["restricted"] else members["total"]
        self.result = members
        self.update()
        self.results.clear()
        with self.results:
            with action_row().classes("w-full items-center justify-between"):
                ui.label(t("holdings")).classes(view.TITLE)
                view.pager(page, members["total"], members["has_more"], self.receipt, SIZE)
            with ui.column().classes(view.PANEL):
                for item in members["items"]:
                    recent = item["id"] in self.recent
                    with ui.grid(columns="auto minmax(0,1fr) auto").classes(
                        "w-full gap-2 items-center px-3 py-2 border-b border-slate-100"
                        + (" bg-emerald-50" if recent else "")
                    ):
                        ui.icon("folder", size="17px", color="primary").classes("rounded-md p-1.5 bg-sky-50")
                        view.identity(item)
                        with action_row().classes("text-xs text-teal-700 items-center gap-1"):
                            if recent:
                                ui.icon("check", size="15px")
                            key = "occupied" if item["present"] else "reserved"
                            ui.label(t("pack_just" if recent and self.operation() != "home" else key))

    async def again(self):
        if self.pending:
            return
        self.reason.set_value("")
        self.recent = []
        self.query = ""
        self.branch = []
        self.cursors = [None]
        self.sides = {
            "current": self.box["can_pack_current"],
            "assigned": bool(self.box["assigned_space_id"]),
        }
        await self.show("search")
