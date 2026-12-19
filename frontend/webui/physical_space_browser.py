"""Browse physical spaces and open their Site administration controls."""
import asyncio
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .physical_space_messages import reminder_schedule, space_text as t
from .physical_space_context import dialog_footer, dialog_title, space_identity
from .physical_space_levels import level_button, level_icon, terminal_limit_key
from .physical_space_capacity import capacity
from .physical_space_grid import GRID_SIZE, child_grid
from .physical_space_finder import SpaceFinder
from . import physical_box_directory as boxes
from .physical_holdings import Holdings, contents_status, full_badge, member_button, subject
from .physical_space_progress import pending, show_operation


BASE = "/api/v1/physical-spaces"
PAGE_SIZE = 50


class SpaceBrowser:
    def __init__(self, api, host, active, bind_selector, error_text, format_time, can_create, remember, *, languages=(), render_history=None):
        self.api = api
        self.host = host
        self.active = active
        self.bind_selector = bind_selector
        self.error_text = error_text
        self.format_time = format_time
        self.can_create = can_create
        self.remember = remember
        self.render_history = render_history
        self.history_size = 50
        self.holdings = Holdings(self)
        self.languages = languages
        self.pages = {}
        self.expanded = set()
        self.selected = None
        self.revision = 0
        self.branch_requests = {}
        self.box_order = ("code", False)
        self.box_query = ""
        self.box_page = 0
        self.contents_page = 0
        self.tab = None
        self.workspace_tabs = None
        self.workspace_view = "sites"
        self.finder = SpaceFinder(self)
        self.tree = None
        self.selected_button = None
        self.small_actions = None
        self.wizard_host = None
        self.wizard_controls = []
        self.detail_panel = None
        self.detail_buttons = {}
        self.detail_heading = None
        self.heading_values = None

    def current(self, revision):
        return self.active() and self.revision == revision

    async def branch(self, parent, page, anchor=None):
        size = PAGE_SIZE if parent is None else GRID_SIZE
        params = {"offset": page * size, "limit": size}
        if parent is not None:
            params["parent_id"] = parent
        if anchor is not None:
            params["anchor_id"] = anchor
        return await self.api.request("GET", BASE + "/nodes", params=params)

    def save_view(self):
        self.remember({"selected":self.selected["id"] if self.selected else None, "tab":self.tab,
                       "finder":self.finder.query, "finder_page":self.finder.page, "workspace":self.workspace_view,
                       "page":self.contents_page, "box_order":self.box_order, "box_query":self.box_query,
                       "box_page":self.box_page, "root_page":self.pages.get(None,(0,None))[0],
                       "branches":{str(p):self.pages[p][0] for p in self.expanded if p in self.pages}})

    async def open(self, saved=None):
        saved = saved or {}
        self.box_order = tuple(saved.get("box_order", self.box_order))
        self.workspace_view = saved.get("workspace", "sites")
        self.finder.query = saved.get("finder", "")
        self.finder.page = saved.get("finder_page", 0)
        revision = self.revision
        root_page = saved.get("root_page",0)
        try:
            roots = await self.branch(None,root_page)
        except ApiError as error:
            if self.active():
                ui.notify(self.error_text(error), color="negative")
            return
        if self.active():
            self.pages[None] = (root_page, roots)
            self.layout()
            branches = [(int(key),page) for key,page in saved.get("branches",{}).items() if str(key).isdigit()]
            results = await asyncio.gather(*(self.branch(key,page) for key,page in branches),return_exceptions=True)
            if not self.current(revision):
                return
            for (key,page),result in zip(branches,results):
                if isinstance(result,dict):
                    self.expanded.add(key)
                    self.pages[key] = page,result
            self.paint_tree()
            if self.finder.query and saved.get("tab") == "find":
                self.workspace_view = saved.get("workspace", "sites")
                await self.finder.resume()
                return
            if saved.get("selected") and saved.get("tab") in ("properties", "history", "holdings"):
                self.contents_page = saved.get("page", 0)
                await self.details(saved["tab"], space_id=saved["selected"])
                return
            if saved.get("tab") == "boxes":
                await self.directory(saved.get("box_page", 0), saved.get("box_query", ""))
                return
            if saved.get("selected") and self.tree is not None:
                await self.select(saved["selected"], saved.get("page", 0), refreshed=True)
            elif roots["items"]:
                await self.select(roots["items"][0]["id"])

    def workspace(self, view):
        self.workspace_view = view
        if self.workspace_tabs is None or self.workspace_tabs.is_deleted:
            self.host.clear()
            with self.host, ui.column().classes("w-full min-w-0 gap-0").props("data-space-workspace"):
                with ui.row().classes("detail-action-row w-full items-center justify-between gap-2 border-b border-slate-200 px-4 py-2"):
                    with ui.tabs(value=view, on_change=self.switch_workspace).props(
                            "dense no-caps inline-label narrow-indicator active-color=primary indicator-color=primary "
                            "content-class=detail-action-row"
                    ).classes("text-slate-600") as self.workspace_tabs:
                        ui.tab("sites", t("sites"), "account_tree").props("data-sites content-class=detail-action-row")
                        ui.tab("boxes", t("boxes"), "inventory_2").props("data-boxes content-class=detail-action-row")
                    self.toolbar = ui.row().classes("detail-action-row items-center gap-2")
                self.finder.controls()
                self.body = ui.column().classes("w-full min-w-0 gap-0")
        self.workspace_tabs.value = view
        self.toolbar.clear()
        self.toolbar.set_visibility(False)
        self.body.clear()

    async def switch_workspace(self, event):
        if event.value == self.workspace_view or event.value != self.workspace_tabs.value:
            return
        if event.value == "boxes":
            await self.directory()
        elif event.value == "sites":
            await self.back()

    def site_actions(self):
        from .physical_site_transfer import import_dialog
        from .physical_transfer_progress import transfer_dialog

        ui.button(t("create_site"), icon="add", on_click=self.create_site).props("unelevated no-caps no-wrap")
        ui.button(t("transfer_import"), icon="file_upload", on_click=partial(import_dialog, self)).props("outline no-caps no-wrap")

        ui.button(t("transfer_list"), icon="swap_vert", on_click=partial(transfer_dialog, self)).props("flat no-caps no-wrap")

    def layout(self):
        self.workspace("sites")
        root_page, roots = self.pages.get(None, (0, None))
        if root_page == 0 and roots is not None and not roots["items"]:
            self.tree = None
            with self.body, ui.column().classes("w-full items-center gap-3 px-5 py-10 text-center").props("data-empty-sites"):
                with ui.element("div").classes("grid place-items-center rounded-2xl border border-blue-100 bg-blue-50 w-16 h-16"):
                    ui.icon(level_icon("site"), size="32px").classes("text-primary").props("aria-hidden=true")
                with ui.column().classes("items-center gap-1"):
                    ui.label(t("no_sites")).classes("text-xl font-semibold text-slate-800").props("role=heading aria-level=2")
                    if self.can_create:
                        ui.label(t("empty_site_setup")).classes("max-w-xl text-sm text-slate-600")
                if self.can_create:
                    with ui.grid().classes("detail-action-row w-full max-w-full grid-cols-1 sm:w-auto sm:grid-cols-3 gap-2 pt-2"):
                        self.site_actions()
            return
        if self.can_create:
            self.toolbar.set_visibility(True)
            with self.toolbar:
                self.site_actions()
        self.tree_and_pane(self.body)
        with self.pane, ui.column().classes("w-full items-center gap-2 rounded-lg bg-slate-50 px-4 py-9 text-center"):
            ui.icon("touch_app", size="24px").classes("text-slate-400").props("aria-hidden=true")
            ui.label(t("select_space")).classes("text-sm text-slate-600")

    def tree_and_pane(self, host):
        with host, ui.grid().classes(
                "w-full min-w-0 grid-cols-1 md:grid-cols-[minmax(13rem,23%)_minmax(0,1fr)] items-start gap-5 p-4"):
            with ui.column().classes("w-full min-w-0 gap-0 rounded-lg border border-slate-200"):
                with ui.row().classes("detail-action-row w-full items-center gap-2 rounded-t-lg bg-slate-50 px-3 py-2"):
                    ui.icon("account_tree", size="18px").classes("text-primary").props("aria-hidden=true")
                    ui.label(t("hierarchy")).classes("font-semibold text-slate-800")
                    ui.button(t("toggle_tree"), on_click=self.toggle_tree).props("flat dense no-caps").classes("md:hidden")
                self.tree = ui.column().props("data-space-tree").classes("w-full min-w-0 gap-1 max-h-[65vh] overflow-auto p-2")
            self.pane = ui.column().props("data-space-summary").classes("w-full min-w-0 gap-3")
        self.paint_tree()

    async def directory(self, page=0, query=""):
        self.finder.reset()
        self.revision += 1
        revision = self.revision
        self.tab = "boxes"
        self.box_page, self.box_query = page, query
        self.save_view()
        self.workspace("boxes")
        self.finder.input.set_value(query)
        async def registered(box):
            if self.current(revision):
                await self.directory(page, query)
                if self.current(revision + 1) and self.tab == "boxes":
                    with self.host:
                        await self.box_details(None, box["id"], self.revision)
        if self.can_create:
            from .aggregation_location_picker import register_in_picker
            self.toolbar.set_visibility(True)
            with self.toolbar:
                ui.button(t("register_box_unknown"), icon="add_box", on_click=lambda:
                    register_in_picker(self.api, {}, {"items": [], "before_site": True}, registered,
                                       self.error_text, directory=True)).props("unelevated no-caps")
        async def change(index, order=None):
            if self.current(revision):
                if order:
                    self.box_order = order
                await self.directory(index, query)

        async def open_box(identity):
            if self.current(revision):
                await self.box_details(None, identity, revision)

        with self.body, ui.column().classes("w-full min-w-0 gap-3 p-4 max-sm:px-2").props("data-box-directory") as results:
            ui.spinner(size="24px").classes("self-center")
        params = dict(offset=page*boxes.SIZE, limit=boxes.SIZE, q=query,
                      sort=self.box_order[0], descending=self.box_order[1])
        try:
            data = await self.api.request("GET", BASE + "/boxes", params=params)
        except ApiError as error:
            if self.current(revision):
                results.clear()
                with results:
                    ui.label(self.error_text(error)).classes("text-negative")
            return
        if not self.current(revision):
            return
        if page and not data["items"]:
            await change(max(0, (data["total"]-1)//boxes.SIZE))
            return
        results.clear()
        with results:
            boxes.directory(data, page, self.box_order, change, open_box)

    def toggle_tree(self):
        self.tree.set_visibility(not self.tree.visible)

    def pager(self, page, more, callback):
        if not page and not more:
            return
        with ui.row().classes("detail-action-row items-center gap-2"):
            previous = ui.button(t("previous"), on_click=partial(callback, page-1)).props("outline dense no-caps")
            previous.set_enabled(page > 0)
            ui.label(t("page", number=page+1))
            following = ui.button(t("next"), on_click=partial(callback, page+1)).props("outline dense no-caps")
            following.set_enabled(more)

    def paint_tree(self):
        self.selected_button = None
        if self.tree is None or self.tree.is_deleted:
            return
        self.tree.clear()
        with self.tree:
            self.paint_branch(None)

    def paint_branch(self, parent):
        if parent not in self.pages:
            return
        page, result = self.pages[parent]
        if not result["items"]:
            ui.label(t("no_sites" if parent is None else "no_children")).classes("text-sm text-slate-500")
        for row in result["items"]:
            key = row["id"]
            name = (row.get("localized") or row)["name"]
            with ui.grid(columns="1.5rem minmax(0,1fr) auto").classes("w-full items-center gap-1"):
                if row["levels"][-1] != row["space_type"]:
                    opened = key in self.expanded
                    toggle = ui.button(icon="expand_more" if opened else "chevron_right", on_click=partial(self.expand, key)).props(
                        f'flat dense round size=sm aria-expanded="{str(opened).lower()}"')
                    toggle.tooltip(t("collapse" if opened else "expand", name=name))
                    if not opened:
                        toggle.classes("rtl:-scale-x-100")
                label = f'{row["code"]} · {name}'
                choose = partial(self.select, key)
                button = level_button(row["space_type"], label, choose).props("dense align=left").classes(
                    "detail-action-row col-start-2 w-full min-w-0 rounded-md px-1")
                button.props["aria-label"] = f'{t(row["space_type"])} · {label}'
                if self.selected and key == self.selected["id"]:
                    button.props("aria-current=true")
                    button.classes("bg-blue-50 text-primary")
                    self.selected_button = button
                if row.get("wizard_pending"):
                    ui.spinner(size="18px").props("data-wizard-tree").tooltip(t("wizard_work"))
            if key in self.expanded:
                with ui.column().classes("ms-3 w-auto self-stretch gap-1 border-s border-slate-200 ps-1.5"):
                    self.paint_branch(key)
        self.pager(page, result["has_more"], partial(self.page_branch,parent))

    async def page_branch(self, parent, page):
        token = self.branch_requests[parent] = object()
        try:
            result = await self.branch(parent,page)
        except ApiError as error:
            if self.active() and self.branch_requests.get(parent) is token:
                ui.notify(self.error_text(error),color="negative")
            return
        if self.active() and self.tab is None and self.branch_requests.get(parent) is token:
            self.pages[parent] = page,result
            if parent is None and page == 0 and not result["items"]:
                self.selected = None
                self.layout()
            else:
                self.paint_tree()
            self.save_view()

    async def expand(self, key):
        if key in self.expanded:
            self.expanded.remove(key)
            self.branch_requests.pop(key,None)
            self.paint_tree()
            self.save_view()
        else:
            self.expanded.add(key)
            await self.page_branch(key, self.pages.get(key,(0,None))[0])

    async def select(self, key, page=0, *, refreshed=False):
        self.revision += 1
        revision = self.revision
        try:
            known=next((row for _,branch in self.pages.values() for row in branch["items"] if row["id"]==key),None)
            terminal=bool(known and known["space_type"]==known["levels"][-1])
            cached_page, children = self.pages.get(key, (None, None))
            if refreshed and not terminal and page == cached_page:
                node = await self.api.get("physical-spaces/nodes", key)
            else:
                node, children = await asyncio.gather(
                    self.api.get("physical-spaces/nodes", key), self._read_contents(key, page, terminal))
            if terminal!=(node["space_type"]==node["levels"][-1]):
                terminal=not terminal
                children=await self._read_contents(key, page, terminal)
        except ApiError as error:
            if self.current(revision):
                ui.notify(self.error_text(error),color="negative")
            return
        if not self.current(revision):
            return
        self.selected = node
        self.mark_wizard(node)
        self.contents_page = page
        self.tab = None
        self.paint_tree()
        self.pane.clear()
        with self.pane:
            self.heading(node, True)
            with self.summary_layout(node):
                self.measures(node)
                host = ui.column().classes("w-full min-w-0 gap-2.5 pt-1").props(
                    "data-space-contents aria-live=polite aria-busy=false")
                self._contents(host, node, children, page, revision)
        self.save_view()

    def _contents(self, host, node, data, page, revision):
        terminal = node["space_type"] == node["levels"][-1]

        async def change(index):
            if not self.current(revision) or host.is_deleted or host.props["aria-busy"] == "true":
                return
            host.props("aria-busy=true")
            try:
                fresh = await self._read_contents(node["id"], index, terminal)
            except ApiError as error:
                if self.current(revision):
                    ui.notify(self.error_text(error), color="negative")
                return
            finally:
                if not host.is_deleted:
                    host.props("aria-busy=false")
            if self.current(revision) and not host.is_deleted:
                self.contents_page = index
                self._contents(host, node, fresh, index, revision)
                self.save_view()

        async def choose(key):
            if not self.current(revision):
                return
            parent = node["id"]
            self.expanded.add(parent)
            self.branch_requests.pop(parent, None)
            self.pages[parent] = page, data
            await self.select(key)

        host.clear()
        with host:
            if terminal:
                ui.label(t("contents")).classes("text-base font-bold")
                with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-2"):
                    self.holding_rows(node, data, revision)
                self.pager(page, data["has_more"], change)
            else:
                child_grid(data, page, choose, change)

    async def _read_contents(self, key, page, terminal):
        if terminal:
            return await self.api.request("GET", f"{BASE}/nodes/{key}/holdings",
                                          params={"offset": 12 * page, "limit": 12})
        return await self.branch(key, page)

    def holding_rows(self,node,placed,revision):
        if not placed["items"]:
            ui.label(t("no_holdings"))
        for item in placed["items"]:
            with ui.row().classes("items-center"):
                if item["kind"]=="box":
                    ui.button(item["code"],on_click=partial(self.box_details,node,item["id"],revision)).props("flat no-caps dir=ltr")
                    full_badge(item)
                else:
                    ui.label(item["code"]).props("dir=ltr")
                for field,label in (("present","occupied"),("home","reserved")):
                    if item[field]:
                        ui.badge(t(label))

    def heading(self, node, preview=False):
        name = (node.get("localized") or node)["name"]
        with ui.row().classes("resource-detail-header detail-action-row w-full items-start gap-2").props(
                "data-space-heading"):
            ui.avatar(icon=level_icon(node["space_type"]), color="blue-1", text_color="primary",
                      size="42px").props("rounded").classes("shrink-0")
            with ui.column().classes("min-w-0 grow gap-1 items-start basis-36"):
                if preview:
                    title = ui.button(on_click=partial(self.details, "properties"), color="blue-grey-10").props(
                        "flat no-caps align=start data-space-open-title").classes("p-0 max-w-full text-start")
                    title.props["aria-label"] = f'{name} · {strip_diagnostic_metadata(t("open_details"))}'
                else:
                    title = ui.column().classes("max-w-full gap-0").props("role=heading aria-level=2")
                with title, ui.column().classes("items-start gap-0 min-w-0"):
                    ui.label(node["full_address"]).props("dir=ltr").classes(
                        "text-xs text-primary font-semibold break-all")
                    ui.label(name).props("dir=auto data-space-title").classes(
                        "text-xl text-slate-900 font-bold break-words leading-tight line-clamp-3")
                with ui.row().classes("detail-action-row items-center gap-2 text-sm text-slate-600"):
                    draft = node["publication"] == "draft"
                    ui.badge(t(node["publication"]), color="amber-2" if draft else "green-1",
                             text_color="brown-9" if draft else "green-10")
                    ui.label(t(node["space_type"]))
                    if node["inactive_reason"]:
                        ui.badge(t("inactive"), color="grey-8").tooltip(node["inactive_reason"])
            with ui.row().classes("detail-action-row gap-1 items-center"):
                if preview:
                    ui.button(render_message("resource_details.details"), icon="info_outline",
                              on_click=partial(self.details, "properties")).props(
                        "flat dense no-caps data-space-open").tooltip(t("open_details"))
                self.small_actions = ui.column().classes("lg:hidden empty:hidden")

    def summary_layout(self, node):
        from .resource_detail_header import metadata_layout

        facts, panel = metadata_layout()
        facts.style("flex-grow:4")
        panel.classes("max-lg:hidden max-w-[240px] px-3 py-3").props("data-space-actions")
        with facts:
            self.wizard_host = ui.column().classes("w-full gap-0 empty:hidden")
        with panel:
            self.actions(node)
        # Keep one set of actions and one wizard progress monitor at all widths.
        if self.small_actions is not None:
            with ui.dialog() as dialog, ui.card().classes("w-72 max-w-full gap-1") as card:
                ui.button(icon="close", on_click=dialog.close).props("flat dense round").classes("self-end").tooltip(t("close"))
            parent = panel.parent_slot.parent

            def open_actions():
                panel.move(card)
                panel.classes(remove="max-lg:hidden")
                dialog.open()

            def restore():
                if not parent.is_deleted and not panel.is_deleted:
                    panel.move(parent)
                    panel.classes("max-lg:hidden")

            dialog.on("hide", restore)
            with self.small_actions:
                ui.button(t("space_actions"), icon="more_vert", on_click=open_actions).props(
                    "flat dense no-caps aria-haspopup=dialog")
        return facts

    def measures(self, node):
        return capacity(node)

    def mark_wizard(self, node):
        if node["space_type"] != "site":
            return
        for root in self.pages.get(None, (0, {"items": []}))[1]["items"]:
            if root["id"] == node["id"]:
                root["wizard_pending"] = pending(node.get("wizard"))

    def actions(self, node):
        from .physical_scan_workbench import label_button, workbench
        from .resource_detail_header import detail_action_group
        from .physical_site_transfer import export_dialog

        self.wizard_controls = []
        admin = node["can_administer"]
        props = "flat dense no-caps align=start no-wrap"
        classes = "w-full text-start min-h-[37px]"

        def action(text, icon, callback, *, color="primary", lock=True):
            button = ui.button(text, icon=icon, color=color, on_click=callback).props(props).classes(classes)
            if lock:
                self.wizard_controls.append(button)

        ui.label(t("space_actions")).classes("text-sm font-bold text-slate-600 px-1 pb-1")
        if admin:
            action(t("edit"), "edit", partial(self.editor, "edit", node))
            levels = node["levels"]
            index = levels.index(node["space_type"])
            if index + 1 < len(levels):
                action(t("add_type", kind=t(levels[index+1])), "add", partial(self.editor, "add", node))
        label_button(self.api, "space", node["id"], self.error_text, can_retire=admin).props(props).classes(classes)
        if node["publication"] == "published":
            action(t("scan_workbench"), "qr_code_scanner", partial(workbench, self, node), lock=False)
        if not admin:
            return
        site = node["space_type"] == "site"
        if site or not node["has_children"]:
            ui.separator().classes("my-1")
            with ui.expansion(render_message("webui.select_record_details.expansion.advanced_73101adb"),
                              value=True).props("dense").classes("resource-advanced-actions w-full", remove="nicegui-expansion"):
                if site:
                    with detail_action_group(t("hierarchy")).classes("pt-2"):
                        if not node["has_children"] and len(levels) > 1:
                            action(t("wizard"), "account_tree", partial(self.wizard, node))
                        action(t("edit_site_levels"), "schema", partial(self.template, node))
                group = detail_action_group(t("site_management")) if site else ui.column().classes("w-full gap-1")
                with group.classes("pt-2"):
                    if site:
                        if node["publication"] == "draft":
                            action(t("publish"), "publish", partial(self.confirm, "publish", node))
                        action(t("transfer_export"), "download", partial(export_dialog, self, node))
                        action(t("permissions"), "key", partial(self.grants, node), lock=False)
                    if not node["has_children"]:
                        action(t("delete"), "delete_outline", partial(self.confirm, "delete", node), color="negative")
        if node.get("wizard") and node["wizard"]["state"] != "succeeded":
            show_operation(self, node, node["wizard"])

    def _mount_details(self):
        self.tree = None
        if self.finder.query:
            self.workspace("sites")
            host = self.body
        else:
            self.host.clear()
            host = self.host
        with host, ui.column().classes("w-full min-w-0 gap-4 p-4"):
            if self.finder.query:
                ui.button(t("finder_back"), icon="search", on_click=self.finder.resume).props("flat dense no-caps")
            else:
                ui.button(t("back_tree"), icon="account_tree", on_click=self.back).props(
                    "flat dense no-caps").classes("detail-action-row")
            self.detail_heading = ui.column().classes("w-full min-w-0 gap-0")
            self.heading_values = None
            with ui.row().classes("detail-action-row w-full gap-1 border-b border-slate-200"):
                self.detail_buttons = {
                    section: ui.button(t(section), on_click=partial(self.details, section)).props(
                        f"flat no-caps data-space-tab={section}")
                    for section in ("properties", "holdings", "history")
                }
            self.detail_panel = ui.column().classes("w-full min-w-0 gap-4").props("role=region")

    def _select_tab(self, tab, *, loading):
        self.tab = tab
        for section, button in self.detail_buttons.items():
            active = section == tab
            button.props(f"aria-pressed={str(active).lower()} color=" + ("primary" if active else "blue-grey-8"))
            button.style("border-radius:0;border-bottom:2px solid " + ("currentColor" if active else "transparent"))
        if self.small_actions is not None:
            self.small_actions.clear()
        self.detail_panel.clear()
        self.detail_panel.props(f"aria-labelledby=c{self.detail_buttons[tab].id} "
                                f"data-space-panel={tab} aria-busy={str(loading).lower()}")
        if loading:
            with self.detail_panel:
                ui.spinner(size="24px").props("role=status")

    def _update_heading(self, node):
        values = (node["space_type"], (node.get("localized") or node)["name"], node["full_address"],
                  node["publication"], node["inactive_reason"])
        if values != self.heading_values:
            self.detail_heading.clear()
            with self.detail_heading:
                self.heading(node)
            self.heading_values = values

    def _show_tab(self, node, tab, mounted):
        if not mounted:
            self._mount_details()
        self.selected = node
        self._update_heading(node)
        self._select_tab(tab, loading=False)

    async def _load_properties(self, key, revision, mounted):
        """Show the fields as soon as they arrive. Update only the counts later."""
        path = f"{BASE}/nodes/{key}"
        capacity = asyncio.create_task(self.api.request("GET", path, params={"part": "capacity"}))
        try:
            node = await self.api.request("GET", path, params={"part": "properties"})
            if not self.current(revision):
                return
            self._show_tab(node, "properties", mounted)
            with self.detail_panel, self.summary_layout(node):
                show_counts = self.measures(node)
                self.properties(node)
            self.save_view()
            try:
                counts = await capacity
            except ApiError as error:
                if error.status_code in (401, 403, 404):
                    raise
                if self.current(revision):
                    show_counts({})
                    ui.notify(self.error_text(error), color="negative")
                return
            if self.current(revision):
                show_counts(counts)
        finally:
            # A failed or abandoned properties request can leave the other read pending.
            if not capacity.done():
                capacity.cancel()
            await asyncio.gather(capacity, return_exceptions=True)

    async def details(self, tab, page=0, *, space_id=None):
        if self.tab == "find" and tab == "holdings" and space_id is None:
            await self.finder.resume()
            return
        if self.tab == "boxes" and tab == "holdings":
            await self.directory(self.box_page, self.box_query)
            return
        self.revision += 1
        revision = self.revision
        key = space_id if space_id is not None else self.selected["id"]
        if self.selected and self.selected["id"] != key:
            self.contents_page = self.pages.get(key, (0, None))[0]
        mounted = (self.detail_panel is not None and not self.detail_panel.is_deleted
                   and self.selected is not None and self.selected["id"] == key)
        if mounted:
            self._select_tab(tab, loading=True)
        try:
            if tab == "history":
                history = await self.api.request(
                    "GET", f"{BASE}/nodes/{key}/history",
                    params={"limit": self.history_size, "offset": page * self.history_size})
                node = history["space"]
            elif tab == "holdings":
                known = self.selected if self.selected and self.selected["id"] == key else None
                node, totals, items = await self.holdings.read(key, known, revision)
            else:
                await self._load_properties(key, revision, mounted)
                return
        except ApiError as error:
            if not self.current(revision):
                return
            if self.detail_panel is not None and not self.detail_panel.is_deleted:
                self.detail_panel.clear()
                self.detail_panel.props("aria-busy=false")
                if error.status_code in (401, 403, 404):
                    self.detail_heading.clear()
                    self.heading_values = None
                with self.detail_panel:
                    ui.label(self.error_text(error)).props("role=alert").classes("text-negative")
            else:
                ui.notify(self.error_text(error), color="negative")
            return
        if not self.current(revision):
            return
        if tab == "history" and page and not history["items"]:
            await self.details("history", 0, space_id=key)
            return
        self._show_tab(node, tab, mounted)
        with self.detail_panel:
            if tab == "holdings":
                self.holdings.render(node, totals, items, revision)
            else:
                from .physical_space_history import present
                from .physical_scan_workbench import inventory_evidence
                with ui.row().classes("detail-action-row w-full items-center justify-between border-b border-slate-200 pb-2"):
                    ui.label(t("history")).classes("font-semibold text-lg")
                    ui.label(render_message("messaging.list.newest_first")).classes("text-sm text-slate-600")
                timeline = ui.column().classes("w-full gap-2 min-w-0")
                events = [present(event,node,self.display_change) for event in history["items"]]
                for event in events:
                    if event.get("survey"):
                        event["_open_survey"] = partial(inventory_evidence,self,node["id"],event["survey"])
                self.render_history(events,timeline)
                async def resize(event):
                    self.history_size = event.value
                    await self.details("history")
                with ui.row().classes("detail-action-row w-full items-center justify-between gap-3"):
                    ui.select([5,10,25,50],value=self.history_size,label=t("events_per_page"),
                              on_change=resize).props("outlined dense data-space-page-size").classes("min-w-[140px]")
                    with ui.row().classes("detail-action-row items-center gap-2"):
                        pages = max(1,(history["total"]+self.history_size-1)//self.history_size)
                        ui.label(render_message("webui.render_results.text.page_page_number_of_page_count_1680e7c0",
                                                page_number=page+1,page_count=pages)).classes("text-sm text-slate-600")
                        ui.button(t("previous"),on_click=partial(self.details,"history",page-1)).props("flat no-caps").set_enabled(page>0)
                        ui.button(t("next"),on_click=partial(self.details,"history",page+1)).props("flat no-caps").set_enabled(history["has_more"])
        self.save_view()

    @classmethod
    async def inspect_box(cls, api, host, active, error_text, format_time, box_id):
        """Open the box from metadata without mounting the space administration workspace."""
        browser = cls(api, host, active, None, error_text, format_time, False, None)
        browser.tab = "metadata"
        with host:
            await browser.box_details(None, box_id, browser.revision)

    async def box_details(self, node, box_id, revision):

        try:
            box,first_members = await asyncio.gather(self.api.request("GET", f"{BASE}/boxes/{box_id}"),
                    self.api.request("GET",f"{BASE}/boxes/{box_id}/members",params={"limit":50, "locations":True}))
        except ApiError as error:
            if self.current(revision):
                ui.notify(self.error_text(error), color="negative")
            return
        if not self.current(revision):
            return
        command_id = str(uuid4())
        manage = self.tab != "metadata"

        async def remove():
            if not self.current(revision) or not confirm.enabled:
                return
            confirm.disable()
            try:
                path = f"{BASE}/sites/{box['site_id']}/boxes/{box_id}" if box["site_id"] else f"{BASE}/boxes/{box_id}"
                await self.api.request("DELETE", path, headers={"Idempotency-Key": command_id})
            except ApiError as error:
                if self.current(revision):
                    feedback.set_text(self.error_text(error))
                    confirm.enable()
                return
            confirmation.close()
            detail.close()
            if self.current(revision):
                await self.details("holdings")

        async def open_link(identity):
            detail.close()
            with self.host:
                await self.box_details(node, identity, revision)

        def edit_reference():
            async def save():
                if not self.current(revision) or not save_button.enabled:
                    return
                save_button.disable()
                try:
                    await self.api.request("PUT", f"{BASE}/boxes/{box_id}/external-reference",
                        json={"external_reference": reference.value or None}, headers={"If-Match": str(box["version"])})
                except ApiError as error:
                    feedback.set_text(self.error_text(error))
                    save_button.enable()
                    return
                editor.close()
                if self.current(revision) and detail.value:
                    if self.tab == "find":
                        detail.close()
                        await self.finder.resume()
                        if self.current(revision + 1):
                            await self.box_details(node, box_id, self.revision)
                    elif self.tab in ("holdings", "boxes"):
                        detail.close()
                        await self.details("holdings")
                        if self.current(revision + 1):
                            await self.box_details(node, box_id, self.revision)
                    else:
                        await open_link(box_id)

            with ui.dialog() as editor, ui.card().classes("w-[460px] max-w-full gap-3"):
                dialog_title(editor, t("external_reference"), "edit")
                ui.label(box["code"]).props("dir=ltr").classes("font-mono")
                reference = ui.input(t("external_reference"), value=box.get("external_reference") or "").props(
                    'outlined clearable autofocus data-box-reference-input input-style="unicode-bidi:plaintext"').classes("w-full")
                feedback = ui.label().props("role=status").classes("text-negative")
                with dialog_footer():
                    ui.button(render_message("common.action.cancel"), on_click=editor.close).props("flat no-caps")
                    save_button = ui.button(render_message("common.action.save"), on_click=save).props("no-caps")
            editor.open()

        async def page_members(page):
            try:
                result = await self.api.request("GET", f"{BASE}/boxes/{box_id}/members",
                                                params={"offset": PAGE_SIZE * page, "limit": PAGE_SIZE, "locations": True})
            except ApiError as err:
                if self.current(revision) and detail.value:
                    ui.notify(self.error_text(err), color="negative")
                return
            if self.current(revision) and detail.value:
                show_members(result, page)

        def show_members(result, page):
            member_host.clear()
            with member_host:
                contents_status(result.get("total", len(result["items"])), result.get("restricted"), show_count=False)
                if result["items"]:
                    with ui.column().props("role=list").classes("w-full gap-0 divide-y divide-slate-200"):
                        for item in result["items"]:
                            member_button(self, node, item, revision, detail, box_id)
                elif result.get("total"):
                    ui.label(t("no_box_members")).classes("text-sm text-slate-600")
                self.pager(page, result["has_more"], page_members)

        reading = None
        if self.tab == "boxes" and "packed_count" in first_members:
            occupied = first_members["packed_count"]
            reading = dict(box, restricted=first_members["restricted"], has_visible=bool(first_members["total"]),
                           occupied=occupied, reserved=first_members["total"]-occupied if occupied is not None else None)

        from .physical_scan_workbench import label_button
        with ui.dialog().props(f'aria-label="{box["code"]}"') as detail, ui.card().props("data-space-box-details").classes(
                "w-[38rem] max-w-full max-h-[90dvh] flex-nowrap gap-0 overflow-auto p-0"):
            if not manage:
                detail.on("hide", detail.delete)
            with ui.row().classes("detail-action-row w-full items-center justify-between gap-2 border-b border-slate-200 px-5 py-3"):
                with ui.grid(columns="auto auto").classes("items-center gap-2"):
                    if reading:
                        boxes.picture(reading)
                    else:
                        ui.icon("inventory_2", size="24px").classes("text-primary").props("aria-hidden=true")
                    if self.tab == "holdings":
                        ui.label(t("holdings_box_details")).classes("text-xl font-semibold").props("role=heading aria-level=2")
                    else:
                        ui.label(box["code"]).classes("font-mono text-xl font-semibold").props("dir=ltr role=heading aria-level=2")
                label_button(self.api, "box", box_id, self.error_text).props("no-caps no-wrap")
            with ui.column().classes("w-full min-w-0 gap-4 px-5 py-4"):
                if self.tab == "holdings":
                    waiting = not (box["current_address"] or box["assigned_address"])
                    subject("waiting" if waiting else "boxes", box["code"],
                            t("holdings_waiting") if waiting else None, technical=True)
                if box.get("registering_role_id") and not box.get("site_id"):
                    owner = (t("registering_role"), box.get("registering_role_name"), False)
                else:
                    owner = (t("site" if box.get("registering_role_id") else "registration_site"), box["registration_address"], True)
                reference_caption = t("external_reference")
                facts = (
                    (render_message("entity_metadata.field.current_location"),
                     box["current_address"] or t("awaiting_placement"), bool(box["current_address"]), box.get("current_name")),
                    (render_message("entity_metadata.field.assigned_location"),
                     box["assigned_address"] or t("holdings_unassigned"), bool(box["assigned_address"]), box.get("assigned_name")),
                    (*owner, box.get("registration_name")),
                    (t("box_registered_at"), self.format_time(box["date_created"]), False, None),
                    (reference_caption, box.get("external_reference"), False, None),
                )
                with ui.element("dl").props("data-box-facts").classes("m-0 grid w-full grid-cols-1 gap-x-5 gap-y-3 sm:grid-cols-2"):
                    for caption, value, address, name in facts:
                        with ui.element("div").classes("min-w-0"):
                            with ui.element("dt").classes("flex items-center gap-1 text-xs text-slate-600"):
                                ui.label(caption)
                                if manage and caption == reference_caption and box.get("can_edit_reference"):
                                    edit = ui.button(icon="edit", on_click=edit_reference).props("flat round dense size=sm")
                                    edit.props["aria-label"] = strip_diagnostic_metadata(reference_caption)
                            with ui.element("dd").classes("m-0 mt-0.5"):
                                if name:
                                    ui.label(name).props("dir=auto").classes("w-fit max-w-full break-words font-semibold")
                                ui.label(value or "—").props("dir=ltr" if address else "dir=auto").classes(
                                    "w-fit max-w-full break-all font-mono text-sm text-slate-600" if address else "w-fit max-w-full break-words")
                if reading and not reading["restricted"]:
                    with ui.column().classes("w-full gap-1.5 rounded-lg bg-slate-50 px-3 py-2"):
                        ui.label(t("directory_capacity")).classes("text-xs text-slate-600")
                        boxes.capacity(reading, detail=True)
                for field, label in (("previous_box", "replaces_box"), ("replacement", "replaced_by")):
                    linked = box.get(field)
                    if linked:
                        with ui.row().classes("detail-action-row items-center gap-2"):
                            ui.label(t(label)).classes("text-sm text-slate-600")
                            ui.button(linked["code"], on_click=partial(open_link, linked["id"])).props("flat dense no-caps dir=ltr")
                with ui.column().classes("w-full gap-1"):
                    with ui.row().classes("detail-action-row w-full items-center gap-2 border-b border-slate-200 pb-1"):
                        ui.label(t("holdings")).classes("font-semibold").props("role=heading aria-level=3")
                        if not reading or reading["restricted"]:
                            full_badge(box)
                    member_host = ui.column().classes("w-full gap-2")
                    show_members(first_members, 0)
            with ui.row().classes("detail-action-row w-full items-center gap-2 border-t border-slate-200 px-4 py-3"):
                ui.button(t("close"), on_click=detail.close).props("flat no-caps")
                if manage and box["can_move"]:
                    from .physical_bulk_dialogs import replacement
                    action_style = 'outline no-caps no-wrap padding="5px 9px"'
                    ui.button(t("replace_box"), icon="swap_horiz", on_click=partial(replacement,self,box,detail,revision)).props(action_style)
                    ui.button(t("place_box"), icon="place", on_click=lambda:self.place_box_dialog(box,detail,revision,first_members)).props(action_style + " data-place-box")
                    if box["can_pack_current"] or box["assigned_space_id"]:
                        ui.button(t("pack_item"), icon="add_box", on_click=lambda:self.pack_dialog(box,detail,revision)).props(action_style)
                if manage and box["can_delete"]:
                    ui.button(t("delete"), color="negative", icon="delete_outline", on_click=lambda: confirmation.open()).props("flat no-caps")
        if manage and box["can_delete"]:
            with ui.dialog() as confirmation, ui.card().props("data-space-box-delete"):
                ui.label(t("delete")).classes("text-lg font-semibold")
                ui.label(box["code"]).classes("font-mono").props("dir=ltr")
                feedback = ui.label().classes("text-negative")
                with ui.row().classes("detail-action-row items-center gap-2"):
                    ui.button(render_message("common.action.cancel"), on_click=confirmation.close).props("flat no-caps")
                    confirm = ui.button(t("delete"), color="negative", on_click=remove).props("no-caps")
        detail.open()

    def pack_dialog(self,box,detail,revision):
        with ui.dialog() as dialog, ui.card().props("data-box-pack").classes("w-[560px] max-w-full"):
            ui.label(t("pack_item")+" · "+box["code"]).classes("font-semibold")
            item=ui.select({},label=t("choose_item"),with_input=True).props("outlined").classes("w-full")
            self.bind_selector(item,"aggregations",("aggregation_number","title"),("aggregation_number","title"))
            scan = ui.input(t("scan_packing_item")).props('outlined clearable input-style="direction:ltr"').classes("w-full")
            async def scan_item():
                try:
                    unit = await self.api.request("GET", f"{BASE}/boxes/{box['id']}/packing-item",
                                                  params={"label":(scan.value or "").strip()})
                    item.set_options({unit["id"]:unit["code"]+" · "+unit["title"]},value=unit["id"])
                    feedback.set_text("")
                except ApiError as err:
                    item.set_value(None)
                    feedback.set_text(self.error_text(err))
            scan.on("keydown.enter",scan_item)
            sides={}
            for side,key in (("current","current_box"),("assigned","assigned_box")):
                if (side == "current" and box["can_pack_current"]) or box[side+"_space_id"]:
                    sides[side]=ui.checkbox(t(key)+" · "+(box[side+"_address"] or t("awaiting_placement")),value=True)
            reason=ui.textarea(t("move_reason")).props("outlined").classes("w-full")
            feedback=ui.label()
            approved={}
            def fields():
                return {k:v for side,check in sides.items() if check.value
                        for k,v in ((side+"_box_id",box["id"]),(side+"_space_id",box[side+"_space_id"]))}
            async def review():
                if not item.value or not fields():
                    return
                try:
                    path=f"/api/v1/aggregations/{item.value}"
                    unit,impact=await asyncio.gather(self.api.get("aggregations",item.value),
                        self.api.request("POST",path+"/location-preview",json=fields()))
                    approved.update(id=item.value,version=unit["version"],fields=fields(),key=str(uuid4()),token=impact["review_token"])
                    feedback.set_text(t("affected_locations")+" · "+str(impact["affected_descendant_count"]))
                    save.enable()
                except ApiError as err:
                    feedback.set_text(self.error_text(err))
                    save.disable()
            async def submit():
                if item.value!=approved.get("id") or fields()!=approved.get("fields"):
                    await review()
                    return
                try:
                    await self.api.change_aggregation_location(item.value,approved["version"],
                            {**fields(),"reason":(reason.value or "").strip(),"review_token":approved["token"]},command_id=approved["key"])
                except ApiError as err:
                    feedback.set_text(self.error_text(err))
                    return
                dialog.close()
                detail.close()
                if self.current(revision):
                    await self.details("holdings")
            with ui.row():
                ui.button(t("close"),on_click=dialog.close).props("flat")
                ui.button(t("review_move"),on_click=review)
                save=ui.button(render_message("common.action.save"),on_click=submit)
                save.disable()
        dialog.open()

    def place_box_dialog(self, box, detail, revision, members=None):
        from .physical_location_controls import box_placement_dialog

        async def refresh_holdings():
            detail.close()
            if self.current(revision):
                if self.tab == "holdings":
                    self.holdings.group = "boxes"
                await self.details("holdings")

        box_placement_dialog(self.api, box, self.error_text, refresh_holdings, members=members)

    @staticmethod
    def display_change(field,value):
        if value is None:
            return "—"
        if field in ("box_usage","publication"):
            return t(value)
        if field=="deactivated":
            return t("inactive") if value else t("active")
        if field == "reminder_days_before":
            return reminder_schedule(value)
        if isinstance(value,list):
            return ", ".join(t(v) if field=="levels" else str(v) for v in value)
        return str(value)

    def properties(self,node):
        values = {"code":node["code"],"security":node["security_name"],
                  "storage_order":node["storage_order"],"description":(node.get("localized") or node)["description"]}
        values["last_inventory"] = self.format_time(node["last_inventory"]) if node.get("last_inventory") else None
        settings = node.get("site_settings")
        if settings:
            values["descendant_levels"] = " · ".join(t(level) for level in node["levels"][1:]) or "—"
            values.update({k:settings[k] for k in ("address","telephone","box_limit")})
            limit_key = terminal_limit_key(node["levels"])
            if limit_key:
                values[limit_key] = settings["terminal_limit"]
            values.update(contact=node["contact_name"], box_usage=t(settings["box_usage"]))
        elif node.get("parent_name"):
            values.update(parent_space=node["parent_name"], box_usage=t(node["box_usage"]), box_limit=node["box_limit"])
        groups = {"space_information": values}
        if settings:
            groups["loan_settings"] = {
                "loan_days": settings["loan_days"],
                "reminder_schedule": reminder_schedule(settings["reminder_days_before"]),
                "overdue_reminder_days": settings["overdue_reminder_days"],
                "escalation_days": settings["escalation_days"],
            }
        with ui.column().classes("w-full gap-2 pt-1").props("data-space-properties"):
            for title, fields in groups.items():
                ui.label(t(title)).classes("text-base font-bold")
                with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-x-5 gap-y-2.5 pb-2"):
                    for name, value in fields.items():
                        with ui.column().classes("min-w-0 gap-0.5 border-b border-slate-200 pb-2"):
                            ui.label(t(name)).classes("text-xs text-slate-500 font-bold uppercase")
                            if name == "parent_space":
                                ui.button(value, on_click=partial(self.details, "properties", space_id=node["parent_id"])).props(
                                    "flat dense no-caps align=start data-space-parent").classes("p-0 text-start")
                                continue
                            ui.label(str(value) if value is not None and value != "" else "—").classes(
                                "font-semibold text-slate-800 break-words max-w-full").props(
                                "dir=ltr" if name in ("code", "telephone") else "dir=auto")

    async def back(self):
        self.finder.reset()
        self.revision += 1
        self.tab = None
        self.layout()
        if self.tree is not None:
            roots = self.pages.get(None, (0, {"items": []}))[1]["items"]
            if self.selected:
                await self.select(self.selected["id"], self.contents_page)
            elif roots:
                await self.select(roots[0]["id"])
        self.save_view()

    async def refreshed(self, key=None, *, saved_parent=None, locate=False):
        if not self.active():
            return
        self.revision += 1
        revision = self.revision
        return_to_history = self.tab == "history"
        self.branch_requests.clear()
        parents = [None,*sorted(self.expanded)]
        results = await asyncio.gather(*(self.branch(p,self.pages.get(p,(0,None))[0],
            anchor=key if locate and p==saved_parent else None) for p in parents), return_exceptions=True)
        if not self.current(revision):
            return
        self.pages = {}
        for parent, result in zip(parents, results):
            if isinstance(result, ApiError):
                if parent is None or result.status_code not in (403, 404):
                    ui.notify(self.error_text(result), color="negative")
            elif isinstance(result, BaseException):
                raise result
            else:
                self.pages[parent] = result["offset"] // (PAGE_SIZE if parent is None else GRID_SIZE), result
        self.expanded.intersection_update(self.pages)
        self.selected = None
        self.tab = None
        if self.finder.query:
            await self.finder.resume()
            return
        self.layout()
        self.save_view()
        if key and None in self.pages and self.tree is not None:
            if return_to_history:
                await self.details("history",space_id=key)
                return
            await self.select(key, refreshed=True)
            if self.active() and self.selected_button:
                self.selected_button.run_method("focus")

    async def create_site(self):
        await self.editor("create",None)

    async def editor(self, mode, node):
        from .physical_space_dialogs import space_editor
        await space_editor(self,mode,node)

    async def wizard(self,node):
        from .physical_space_dialogs import space_wizard
        await space_wizard(self,node)

    async def grants(self,node):
        from .physical_site_permissions import site_grants
        await site_grants(self,node)

    def template(self,node):
        from .physical_space_dialogs import hierarchy_editor
        hierarchy_editor(self,node)

    def confirm(self, action, node):
        async def submit():
            try:
                if action=="delete":
                    await self.api.request("DELETE",f"{BASE}/nodes/{node['id']}",headers={"If-Match":str(node["version"])})
                    self.expanded.discard(node["id"])
                    key = node["parent_id"]
                else:
                    await self.api.request("POST",f"{BASE}/sites/{node['id']}/publish",headers={"If-Match":str(node["version"])})
                    key = node["id"]
            except ApiError as error:
                feedback.set_text(self.error_text(error))
                return
            dialog.close()
            await self.refreshed(key)
        with ui.dialog() as dialog, ui.card().classes("w-[520px] max-w-full gap-4"):
            dialog_title(dialog,t(action),"publish" if action=="publish" else "delete_outline")
            space_identity(node)
            if action=="publish":
                ui.label(t("publish_effect"))
            feedback = ui.label().classes("text-negative")
            with dialog_footer():
                ui.button(render_message("common.action.cancel"),on_click=dialog.close).props("flat no-caps")
                ui.button(t(action),on_click=submit).props("no-caps")
        dialog.open()
