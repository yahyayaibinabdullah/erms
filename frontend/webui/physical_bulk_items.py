"""Select individual units and optionally group them in boxes before movement review."""

import asyncio
from dataclasses import dataclass, field
from functools import partial

from nicegui import ui

from . import physical_location_views as v
from .api_client import ApiError
from .classification_labels import classification_title
from .i18n_catalogue import strip_diagnostic_metadata
from .physical_bulk_picker import BULK, choices, filter_field, pages_bar, selector_error
from .physical_holdings import picture
from .physical_location_controls import display_location
from .physical_space_messages import space_text as t

SIZE = 5
LIMIT = 100
TABS = (("box", "boxes", "inventory_2"), ("aggregation", "holdings_aggregations", "folder"))
LINK = {"move": "bulk_pack", "home": "bulk_reserve", "relocate": "bulk_pack_assign"}


@dataclass
class Tab:
    site: int | None
    code: str
    mode: str = "search"
    text: str = ""
    applied: dict = field(default_factory=dict)
    submitted_site: str = ""
    page: int = 0
    branch: list = field(default_factory=list)
    index: int = 0
    cursors: list = field(default_factory=lambda: [None])

    def submit(self):
        if not self.text.strip():
            return False
        self.applied = {"q": self.text.strip()}
        if self.site:
            self.applied["site_id"] = self.site
        self.submitted_site = self.code if self.site else ""
        self.page = 0
        return True

    def reset_path(self):
        self.index = 0
        self.cursors = [None]


async def read_page(api, kind, tab, index):
    """Read one page. Use the classification service for schemes and child nodes."""
    params = {"kind": kind, "limit": SIZE}
    if tab.mode == "search":
        if not tab.applied:
            return None
        params.update(tab.applied)
    else:
        if tab.site:
            params["site_id"] = tab.site
        node = tab.branch[-1] if tab.branch else {}
        branch = node.get("type")
        if kind == "box":
            if branch == "waiting":
                params["waiting"] = True
            elif branch == "terminal":
                params["space_id"] = node["id"]
            else:
                params.update(branch_id=node.get("id", tab.site or 0), limit=6)
        elif not branch:
            rows = await api.browse_schemes(limit=5, offset=index * 4)
            return dict(nodes="scheme", items=rows[:4], has_more=len(rows) > 4)
        elif branch in ("scheme", "classification"):
            path = (
                f"classification-schemes/{node['id']}/roots"
                if branch == "scheme"
                else f"classifications/{node['id']}/children"
            )
            data = await api.browse_page(path, cursor=tab.cursors[index], limit=6)
            return dict(
                nodes="classification",
                items=data["items"],
                has_more=bool(data.get("next_cursor")),
                cursor=data.get("next_cursor"),
            )
        else:
            params["classification_id" if branch == "leaf" else "parent_id"] = node["id"]
    params["offset"] = index * params["limit"]
    return await api.request("GET", BULK + "/units", params=params, _cancellable_read=True)


def discard(chosen, links, key):
    chosen.pop(key, None)
    kind, identity = key
    if kind == "aggregation":
        links.pop(identity, None)
    else:
        for unit in [u for u, b in links.items() if b == identity]:
            del links[unit]


def projected(box, chosen, links):
    used = box.get("used")
    if used is None:
        return None
    for unit, to in links.items():
        if to != box["id"]:
            continue
        item = chosen["aggregation", unit]
        if not any(item[side].get("box_id") == to for side in ("current", "assigned")):
            used += 1
    return used


def capacity(box, total):
    limit = box.get("capacity")
    if total is None:
        ui.label(t("unknown")).classes(v.MUTED)
        return
    full = limit is not None and total >= limit
    label = t("full" if full else "bulk_in_use" if total else "loc_empty")
    if limit is not None:
        label += f" · {total} / {limit}"
    ui.badge(
        label, color="amber-1" if full else "teal-1", text_color="amber-10" if full else "teal-10"
    ).classes("py-1 px-2 rounded-full")


def location(row):
    current, assigned = row["current"], row["assigned"]
    for side, data in (("current", current), ("assigned", assigned)):
        if side == "assigned" and current == assigned:
            continue
        label = "bulk_same" if current == assigned else "bulk_" + side
        with v.action_row().classes("gap-x-1 gap-y-0 items-baseline text-xs text-slate-600"):
            if data.get("restricted"):
                ui.label(t(label) + " · " + t("bulk_restricted"))
                continue
            if current == assigned and not data.get("address") and not data.get("box_code"):
                ui.label(t("awaiting_placement")).classes("text-amber-900")
                continue
            ui.label(t(label))
            if data.get("box_code"):
                v.technical(data["box_code"]).classes("font-semibold")
            address = data.get("address")
            if address and display_location(address) == address:
                v.technical(address)
            else:
                ui.label(display_location(address))


def identity(row):
    if row["kind"] == "box":
        v.technical(row["code"]).classes("font-bold text-sm")
    else:
        with v.action_row().classes("gap-x-2 gap-y-0 items-baseline"):
            ui.label(row["title"]).props("dir=auto").classes("text-sm font-bold break-words max-w-full")
            v.technical(row["code"]).classes("text-xs text-primary font-semibold")


def symbol(row):
    if row["kind"] == "box":
        v.packing_picture(row.get("used"), "40px")
    else:
        ui.icon("folder", size="20px", color="primary").classes("rounded-lg bg-blue-50 p-2")


class ItemPicker:
    def __init__(self, form):
        self.form = form
        self.draft = form.draft
        self.chosen = self.draft.details.copy()
        self.links = self.draft.grouping.copy()
        self.uses_boxes = self.draft.source.get("box_usage") != "not_used"
        self.kind = "box" if self.uses_boxes else "aggregation"
        self.tabs = {key: Tab(form.site, form.site_code) for key, _, _ in TABS}
        self.result = None
        self.summary = False
        self.edit = None

    @property
    def tab(self):
        return self.tabs[self.kind]

    def rows(self, kind):
        return [row for (k, _), row in self.chosen.items() if k == kind]

    def screen(self, title, back):
        f = self.form
        f.screen(
            title,
            subtitle=t({"home": "bulk_home", "relocate": "bulk_relocate", "move": "mo_only"}[self.draft.mode])
            + " · "
            + t("bulk_individual"),
            art="boxes" if self.kind == "box" else "aggregations",
            back=back,
        )
        f.body.classes(remove="overflow-y-auto", add="overflow-hidden")
        with f.body:
            self.controls = ui.column().classes("w-full gap-2 shrink-0")
            self.scroll = (
                ui.scroll_area().classes("w-full h-[306px] min-h-0 shrink").props("data-unit-scroll")
            )
            with self.scroll:
                self.listing = ui.column().classes("w-full gap-1")
            self.pager = v.action_row().classes(v.LINE + " shrink-0 justify-between")
            self.actions = ui.column().classes("w-full gap-1 shrink-0")
        self.pager.set_visibility(False)
        self.actions.set_visibility(False)

    def site_control(self, tab):
        field = filter_field(self.form.browser, "site", tab.site, tab.code)
        field.props("data-unit-site")

        async def changed(event):
            tab.site = event.value
            tab.code = field.options.get(tab.site, "")
            if tab.mode == "browse":
                if self.kind == "box":
                    tab.branch.clear()
                tab.reset_path()
                await self.open()

        field.on_value_change(changed)

    async def switch(self, value):
        if value in self.tabs:
            self.kind = value
        else:
            self.tab.mode = value
        await self.open()

    async def open(self):
        self.summary = False
        self.edit = None
        self.screen("bulk_pick_items", self.form.main)
        tab = self.tab
        with self.controls:
            self.types = ui.column().classes("w-full gap-0")
            choices(
                [
                    ("search", "find_location", "search"),
                    ("browse", "bulk_by_place" if self.kind == "box" else "bulk_by_class", "account_tree"),
                ],
                tab.mode,
                self.switch,
                compact=True,
            )
            ui.separator()
            if tab.mode == "search":
                with ui.grid().classes(
                    "w-full gap-2 grid-cols-2 sm:grid-cols-[minmax(0,1fr)_10rem_auto] items-center"
                ):
                    field = (
                        ui.input(
                            t("bulk_box_query" if self.kind == "box" else "bulk_aggregation_query"),
                            value=tab.text,
                        )
                        .props("outlined dense clearable maxlength=200 data-unit-query")
                        .classes("w-full min-w-0 col-span-2 sm:col-span-1")
                    )
                    if self.kind == "box":
                        field.props('input-style="direction:ltr"')
                    self.site_control(tab)
                    button = ui.button(t("find_location"), icon="search", on_click=self.search).props(
                        v.PRIMARY + " data-unit-search"
                    )

                    def typed():
                        tab.text = field.value or ""
                        button.set_enabled(self.form.item_read is None and bool(tab.text.strip()))

                    field.on_value_change(typed)
                    field.on("keydown.enter", self.search)
                    typed()
                self.query = field
                self.submit_button = button
                self.applied = v.action_row().classes(v.LINE + " justify-between")
            else:
                if tab.branch:
                    self.breadcrumbs()
                with ui.grid(columns="minmax(0,1fr) minmax(8.5rem,29%)").classes("w-full items-center gap-2"):
                    if self.kind == "box":
                        heading = "bulk_locations"
                    elif not tab.branch:
                        heading = "bulk_schemes"
                    else:
                        heading = {"scheme": "bulk_classifications", "classification": "bulk_children"}.get(
                            tab.branch[-1]["type"], "bulk_pick_aggregations"
                        )
                    ui.label(t(heading)).classes("text-base font-bold").props("role=heading aria-level=3")
                    self.site_control(tab)
        self.buttons()
        await self.load(tab.page if tab.mode == "search" else tab.index)

    def breadcrumbs(self):
        with v.action_row().classes(v.LINE + " gap-1 text-xs"):
            ui.button(
                t("bulk_locations" if self.kind == "box" else "pack_schemes"),
                icon="account_tree",
                on_click=partial(self.up, 0),
            ).props(v.FLAT)
            for i, node in enumerate(self.tab.branch, 1):
                ui.icon("chevron_right", size="14px").classes("rtl:-scale-x-100")
                if i == len(self.tab.branch):
                    ui.label(node["label"]).props("dir=auto").classes("font-semibold break-all")
                else:
                    ui.button(node["label"], on_click=partial(self.up, i)).props(v.FLAT)

    async def up(self, index):
        tab = self.tab
        node = tab.branch[index]
        tab.index, tab.cursors = node["index"], node["cursors"]
        del tab.branch[index:]
        await self.open()

    async def descend(self, kind, row, label):
        tab = self.tab
        tab.branch.append(dict(type=kind, id=row["id"], label=label, index=tab.index, cursors=tab.cursors))
        tab.reset_path()
        await self.open()

    async def search(self):
        if self.form.item_read is None and self.tab.submit():
            await self.load(0)

    async def clear(self):
        self.tab.applied.clear()
        self.tab.page = 0
        self.query.set_value("")
        await self.load(0)

    async def load(self, index):
        form = self.form
        form.sequence += 1
        form.cancel_item_read()
        token = form.sequence
        tab = self.tab
        self.listing.clear()
        self.pager.set_visibility(False)
        form.feedback.set_text("")
        self.result = None
        if tab.mode == "search":
            self.applied.clear()
            self.applied.set_visibility(bool(tab.applied))
            if tab.applied:
                with self.applied:
                    ui.label(
                        " · ".join(filter(None, [t("finder_results"), tab.submitted_site, tab.applied["q"]]))
                    ).classes("font-semibold min-w-0 flex-1 break-words max-sm:text-xs").props(
                        "data-unit-filter-summary"
                    )
                    ui.button(t("finder_clear"), on_click=self.clear).props(v.FLAT)
        form.progress.set_visibility(True)
        if tab.mode == "search":
            self.submit_button.disable()
        form.item_read = asyncio.create_task(read_page(form.browser.api, self.kind, tab, index))
        try:
            data = await form.item_read
        except ApiError as error:
            if token == form.sequence and form.active():
                form.feedback.set_text(selector_error(form.browser, error))
            return
        finally:
            if token == form.sequence:
                form.item_read = None
            if token == form.sequence and form.active():
                form.progress.set_visibility(False)
                if tab.mode == "search":
                    self.submit_button.set_enabled(bool(tab.text.strip()))
        if token != form.sequence or not form.active():
            return
        self.result = data
        if tab.mode == "search":
            tab.page = index
        else:
            tab.index = index
            if data and "cursor" in data:
                tab.cursors[index + 1 :] = [data["cursor"]]
        self.paint()
        self.scroll.scroll_to(pixels=0)

    def buttons(self):
        if not self.summary:
            self.types.clear()
            with self.types:
                if self.uses_boxes:
                    choices(TABS, self.kind, self.switch)
        self.actions.clear()
        show = bool(self.rows("box") and self.rows("aggregation"))
        self.actions.set_visibility(show)
        if show:
            with (
                self.actions,
                ui.button(on_click=self.assign)
                .props("flat no-caps data-unit-assign")
                .classes("w-full border rounded-lg border-blue-200 bg-blue-50 px-3 py-2"),
            ):
                with v.action_row().classes(v.LINE + " flex-nowrap text-start"):
                    v.packing_picture(True, "40px")
                    with ui.column().classes("min-w-0 flex-1 gap-0"):
                        ui.label(t("bulk_link_home" if self.draft.mode == "home" else "bulk_link")).classes(
                            "font-bold"
                        )
                        ui.label(
                            t("bulk_optional") + " · " + t("bulk_links", count=str(len(self.links)))
                        ).classes("text-xs text-slate-600")
                    ui.icon("chevron_right").classes("rtl:-scale-x-100")
        f = self.form
        f.footer.clear()
        with f.footer:
            ui.button(t("loc_back"), icon="arrow_back", on_click=self.open if self.summary else f.main).props(
                v.FLAT
            )
            if not self.summary:
                ui.button(
                    t("bulk_selected") + f" ({len(self.chosen)})",
                    icon="format_list_bulleted",
                    on_click=self.selected,
                ).props(v.FLAT + " data-unit-summary").set_enabled(bool(self.chosen))
            ui.button(t("bulk_accept"), icon="check", on_click=self.accept).props(
                v.PRIMARY + " data-unit-accept"
            ).set_enabled(bool(self.chosen))

    def accept(self):
        if not self.chosen:
            return
        d = self.draft
        if d.method != "items" or self.chosen != d.details or self.links != d.grouping:
            d.clear_targets()
        d.method = "items"
        d.details = self.chosen.copy()
        d.selected = {key: row["code"] for key, row in self.chosen.items()}
        d.grouping = self.links.copy()
        self.form.main()

    def paint(self):
        self.listing.clear()
        tab = self.tab
        data = self.result
        with self.listing:
            if not data or not data["items"]:
                with (
                    ui.column()
                    .classes("w-full gap-2 py-6 items-center text-center")
                    .props("role=status data-unit-empty")
                ):
                    picture("boxes" if self.kind == "box" else "aggregations", "94px")
                    ui.label(t("pack_none" if data else "bulk_find_" + self.kind)).classes("font-bold")
                    if not data:
                        ui.label(t("bulk_hint_" + self.kind)).classes(v.MUTED)
                        ui.button(
                            t("bulk_by_place" if self.kind == "box" else "bulk_by_class"),
                            icon="account_tree",
                            on_click=partial(self.switch, "browse"),
                        ).props(v.FLAT)
            elif data.get("nodes"):
                self.nodes(data)
            else:
                self.table(data["items"])
        if data:
            index = tab.page if tab.mode == "search" else tab.index
            size = {"scheme": 4, "location": 6, "classification": 6}.get(data.get("nodes"), SIZE)
            self.pages(index, size, len(data["items"]), data["has_more"], self.load)

    def pages(self, index, size, count, more, load):
        self.pager.clear()
        self.pager.set_visibility(bool(count or more or index))
        with self.pager:
            if count:
                ui.label(t("bulk_range", start=str(index * size + 1), end=str(index * size + count))).props(
                    "aria-live=polite"
                ).classes(v.MUTED)
            pages_bar(index, more, load)

    def nodes(self, data):
        scheme = data["nodes"] == "scheme"
        with ui.grid().classes("w-full gap-2 " + ("grid-cols-1" if scheme else "grid-cols-1 sm:grid-cols-2")):
            for i, row in enumerate(data["items"]):
                kind = data["nodes"]
                if kind == "location":
                    label = row["name"] or t("holdings_waiting")
                    if row["space_type"] == "waiting":
                        kind = "waiting"
                    elif row["is_terminal"]:
                        kind = "terminal"
                else:
                    label = classification_title(row) or row["code"]
                    if not scheme and row["is_terminal"]:
                        kind = "leaf"
                with (
                    ui.card().props("flat bordered").classes("w-full p-0 rounded-lg overflow-hidden"),
                    ui.button(on_click=partial(self.descend, kind, row, label))
                    .props("flat no-caps data-unit-node=" + kind)
                    .props('padding="4px 12px"')
                    .classes("w-full h-full hover:bg-blue-50")
                ):
                    with v.action_row().classes(v.LINE + " flex-nowrap text-start gap-3"):
                        if scheme:
                            ui.icon(
                                f"svguse:/static/physical-spaces/schemes.svg#plan{i%3}|0 0 68 54", size="54px"
                            ).props("aria-hidden=true")
                        elif kind == "waiting":
                            picture("waiting", "48px")
                        elif kind == "leaf":
                            picture("aggregations", "44px")
                        elif kind == "classification":
                            ui.icon("account_tree", size="24px").classes("p-2 rounded-lg bg-blue-50")
                        else:
                            v.picture(row["space_type"], "48px", occupied=True)
                        with ui.column().classes("flex-1 min-w-0 gap-0"):
                            ui.label(label).props("dir=auto").classes(
                                "font-bold text-slate-900 break-words max-w-full"
                            )
                            if row.get("code"):
                                v.technical(row["code"]).classes("text-xs font-semibold")
                        ui.icon("chevron_right", size="18px").classes("rtl:-scale-x-100")

    def table(self, rows):
        with ui.column().classes("w-full gap-0 border border-slate-200 rounded-lg overflow-hidden"):
            with v.action_row().classes(
                v.LINE + " justify-between bg-[#edf6fd] text-[#395977] py-2 px-3 font-semibold text-xs"
            ):
                ui.label(t("bulk_selected_items" if self.summary else "bulk_" + self.kind + "_location"))
                if not self.summary:
                    ui.label(t("directory_capacity" if self.kind == "box" else "bulk_medium"))
            for row in rows:
                self.line(row)

    def line(self, row):
        key = (row["kind"], row["id"])
        picked = key in self.chosen
        with v.action_row().classes(
            v.LINE
            + " flex-nowrap border-t border-slate-200 p-2 "
            + ("bg-sky-50" if picked and not self.summary else "")
        ) as line:
            if not self.summary:

                def toggle(event):
                    if event.value:
                        if len(self.chosen) >= LIMIT:
                            self.form.feedback.set_text(t("bulk_limit"))
                            check.set_value(False)
                            return
                        self.chosen[key] = row
                        line.classes(add="bg-sky-50")
                    else:
                        discard(self.chosen, self.links, key)
                        line.classes(remove="bg-sky-50")
                    if len(self.chosen) < LIMIT:
                        self.form.feedback.set_text("")
                    self.buttons()

                check = ui.checkbox(value=picked, on_change=toggle).props(
                    "dense data-unit-check=" + str(row["id"])
                )
                check.props["aria-label"] = row["code"]
            with ui.column().classes("gap-0 max-sm:hidden shrink-0"):
                symbol(row)
            with ui.column().classes("min-w-0 flex-1 gap-0"):
                identity(row)
                location(row)
                if key[0] == "aggregation" and key[1] in self.links:
                    with v.action_row().classes("gap-1 text-xs text-primary"):
                        ui.label(t(LINK[self.draft.mode]))
                        v.technical(self.chosen["box", self.links[key[1]]]["code"])
            if key[0] == "box":
                capacity(row, projected(row, self.chosen, self.links))
            elif not self.summary:
                ui.badge(t("bulk_" + row["medium"]), color="blue-1", text_color="blue-10").classes("p-1")
                if self.tab.mode == "browse":
                    arrow = (
                        ui.button(
                            icon="chevron_right", on_click=partial(self.descend, "parent", row, row["code"])
                        )
                        .props("flat round dense data-unit-children")
                        .classes("rtl:-scale-x-100")
                    )
                    arrow.props["aria-label"] = (
                        strip_diagnostic_metadata(t("pack_children")) + " · " + row["code"]
                    )
            if self.summary:
                remove = ui.button(icon="close", on_click=partial(self.remove, key)).props("flat round dense")
                remove.props["aria-label"] = strip_diagnostic_metadata(t("bulk_remove", code=row["code"]))

    def remove(self, key):
        discard(self.chosen, self.links, key)
        if self.chosen:
            self.selected(min(self.index, (len(self.chosen) - 1) // SIZE))
        else:
            self.summary = False
            self.screen("bulk_pick_items", self.form.main)
            with self.listing:
                ui.label(t("bulk_none")).props("role=status")
            with self.form.footer:
                ui.button(t("bulk_pick_items"), icon="add", on_click=self.open).props(v.OUTLINE)

    def selected(self, index=0):
        self.summary = True
        self.edit = None
        self.index = index
        self.screen("bulk_selected_items", self.open)
        with self.listing:
            items = list(self.chosen.values())[index * SIZE : (index + 1) * SIZE]
            self.table(items)
        self.pages(index, SIZE, len(items), (index + 1) * SIZE < len(self.chosen), self.selected)
        self.buttons()

    def assign(self, index=0):
        if self.edit is None:
            self.edit = self.links.copy()
        back = self.selected if self.summary else self.open
        self.screen("bulk_link_home" if self.draft.mode == "home" else "bulk_link", back)
        with self.controls:
            v.note(t("bulk_link_hint_" + self.draft.mode))
        rows = self.rows("aggregation")
        items = rows[index * SIZE : (index + 1) * SIZE]
        with self.listing:
            for row in items:
                unit = row["id"]
                box = self.edit.get(unit)
                with v.action_row().classes(v.LINE + " border border-slate-200 rounded-lg p-2"):
                    with ui.column().classes("gap-0 min-w-0 grow basis-44"):
                        identity(row)
                        location(row)
                    label = (
                        t("choose_box")
                        if not box
                        else t(LINK[self.draft.mode]) + " · " + self.chosen["box", box]["code"]
                    )
                    ui.button(
                        label, icon="inventory_2", on_click=partial(self.choose_box, unit, index)
                    ).props(v.OUTLINE + " data-unit-link")
                    if box:
                        unlink = ui.button(
                            icon="close", on_click=partial(self.link, unit, None, index)
                        ).props("flat round dense")
                        unlink.props["aria-label"] = strip_diagnostic_metadata(
                            t("bulk_unlink", code=row["code"])
                        )
        self.pages(index, SIZE, len(items), (index + 1) * SIZE < len(rows), self.assign)

        async def apply():
            self.links = self.edit.copy()
            if self.summary:
                self.selected()
            else:
                await self.open()

        with self.form.footer:
            ui.button(t("bulk_apply_links"), icon="check", on_click=apply).props(
                v.PRIMARY + " data-unit-apply"
            )

    def link(self, unit, box, index):
        if box:
            self.edit[unit] = box
        else:
            self.edit.pop(unit, None)
        self.assign(index)

    def choose_box(self, unit, index, page=0):
        self.screen("choose_box", partial(self.assign, index))
        item = self.chosen["aggregation", unit]
        with self.controls:
            identity(item)
        boxes = self.rows("box")
        items = boxes[page * SIZE : (page + 1) * SIZE]
        with self.listing:
            for box in items:
                count = projected(box, self.chosen, self.edit)
                added = projected(box, self.chosen, dict(self.edit) | {unit: box["id"]})
                full = box["capacity"] is not None and added is not None and added > box["capacity"]
                with (
                    ui.button(on_click=partial(self.link, unit, box["id"], index))
                    .props("flat no-caps data-unit-box")
                    .classes("w-full border rounded-lg p-2 text-start") as button
                ):
                    with v.action_row().classes(v.LINE + " text-start"):
                        symbol(box)
                        with ui.column().classes("min-w-0 flex-1 gap-0 text-slate-900"):
                            identity(box)
                            location(box)
                        capacity(box, count)
                        if self.edit.get(unit) == box["id"]:
                            ui.icon("check_circle")
                    button.set_enabled(not full)
        self.pages(
            page, SIZE, len(items), (page + 1) * SIZE < len(boxes), partial(self.choose_box, unit, index)
        )
