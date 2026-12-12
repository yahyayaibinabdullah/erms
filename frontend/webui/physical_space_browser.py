"""Browse physical spaces and open their Site administration controls."""
import asyncio
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_space_messages import space_text as t
from .physical_space_levels import level_button, level_heading


BASE = "/api/v1/physical-spaces"
PAGE_SIZE = 50


class SpaceBrowser:
    def __init__(self, api, host, active, bind_selector, error_text, format_time, can_create, remember):
        self.api = api
        self.host = host
        self.active = active
        self.bind_selector = bind_selector
        self.error_text = error_text
        self.format_time = format_time
        self.can_create = can_create
        self.remember = remember
        self.pages = {}
        self.expanded = set()
        self.selected = None
        self.revision = 0
        self.branch_requests = {}
        self.contents_page = 0
        self.tab = None
        self.selected_button = None

    def current(self, revision):
        return self.active() and self.revision == revision

    async def branch(self, parent, page, anchor=None):
        params = {"offset": page * PAGE_SIZE, "limit": PAGE_SIZE}
        if parent is not None:
            params["parent_id"] = parent
        if anchor is not None:
            params["anchor_id"] = anchor
        return await self.api.request("GET", BASE + "/nodes", params=params)

    def save_view(self):
        self.remember({"selected":self.selected["id"] if self.selected else None, "tab":self.tab,
                       "page":self.contents_page,"root_page":self.pages.get(None,(0,None))[0],
                       "branches":{str(p):self.pages[p][0] for p in self.expanded if p in self.pages}})

    async def open(self, saved=None):
        saved = saved or {}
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
            if not self.active():
                return
            for (key,page),result in zip(branches,results):
                if isinstance(result,dict):
                    self.expanded.add(key)
                    self.pages[key] = page,result
            self.paint_tree()
            if saved.get("selected"):
                await self.select(saved["selected"],saved.get("page",0))
                if self.active() and self.selected and saved.get("tab") in ("properties","history","holdings"):
                    await self.details(saved["tab"])

    def layout(self):
        self.host.clear()
        with self.host:
            with ui.row().classes("w-full items-start gap-5 p-4"):
                with ui.column().classes("w-full md:w-80 shrink-0 rounded-lg bg-slate-50 p-3 gap-2"):
                    with ui.row().classes("w-full items-center justify-between"):
                        ui.label(t("hierarchy")).classes("text-lg font-semibold")
                        if self.can_create:
                            from .physical_site_transfer import import_dialog
                            ui.button(t("transfer_import"), icon="file_upload", on_click=partial(import_dialog,self)).props("flat dense")
                            ui.button(t("create_site"), icon="add", on_click=self.create_site).props("flat dense")
                    ui.button(t("toggle_tree"), icon="account_tree", on_click=self.toggle_tree).props("flat dense").classes("md:hidden")
                    self.tree = ui.column().props("data-space-tree").classes("w-full gap-0")
                self.pane = ui.column().props("data-space-summary").classes("flex-1 min-w-0 w-full gap-3")
        self.paint_tree()
        with self.pane:
            ui.label(t("select_space")).classes("text-slate-500")

    def toggle_tree(self):
        self.tree.set_visibility(not self.tree.visible)

    def pager(self, page, more, callback):
        if not page and not more:
            return
        with ui.row().classes("items-center gap-2"):
            previous = ui.button(t("previous"), on_click=partial(callback, page-1)).props("outline dense")
            previous.set_enabled(page > 0)
            ui.label(t("page", number=page+1))
            following = ui.button(t("next"), on_click=partial(callback, page+1)).props("outline dense")
            following.set_enabled(more)

    def paint_tree(self):
        self.selected_button = None
        self.tree.clear()
        with self.tree:
            self.paint_branch(None, 0)

    def paint_branch(self, parent, depth):
        if parent not in self.pages:
            return
        page, result = self.pages[parent]
        if not result["items"]:
            ui.label(t("no_sites" if parent is None else "no_children")).classes("text-sm text-slate-500")
        for row in result["items"]:
            key = row["id"]
            with ui.grid(columns="auto auto").classes("w-full items-center justify-start gap-1").style(f"padding-inline-start:{depth*0.65}rem"):
                if row["levels"][-1] != row["space_type"]:
                    opened = key in self.expanded
                    ui.button(icon="expand_less" if opened else "expand_more", on_click=partial(self.expand, key)).props(
                        f'flat dense round aria-expanded="{str(opened).lower()}"'
                    ).tooltip(t("collapse" if opened else "expand", name=row["name"]))
                label = f'{row["code"]} · {row["name"]}'
                button = level_button(row["space_type"], label, partial(self.select, key)).props("dense")
                button.props["aria-label"] = f'{t(row["space_type"])} · {label}'
                if self.selected and key == self.selected["id"]:
                    button.classes("bg-blue-50 text-primary")
                    self.selected_button = button
            if key in self.expanded:
                self.paint_branch(key, depth+1)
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

    async def select(self, key, page=0):
        self.revision += 1
        revision = self.revision
        try:
            known=next((row for _,branch in self.pages.values() for row in branch["items"] if row["id"]==key),None)
            terminal=bool(known and known["space_type"]==known["levels"][-1])
            async def contents(is_terminal):
                if is_terminal:
                    return await self.api.request("GET",f"{BASE}/nodes/{key}/holdings",params={"offset":PAGE_SIZE*page,"limit":PAGE_SIZE})
                return await self.branch(key,page)
            node,children=await asyncio.gather(self.api.get("physical-spaces/nodes",key),contents(terminal))
            if terminal!=(node["space_type"]==node["levels"][-1]):
                terminal=not terminal
                children=await contents(terminal)
        except ApiError as error:
            if self.current(revision):
                ui.notify(self.error_text(error),color="negative")
            return
        if not self.current(revision):
            return
        self.selected = node
        self.contents_page = page
        self.tab = None
        self.paint_tree()
        self.pane.clear()
        with self.pane:
            self.heading(node)
            self.actions(node)
            self.measures(node)
            ui.button(t("open_details"),icon="open_in_full",on_click=partial(self.details,"properties")).props("outline")
            ui.separator()
            ui.label(t("contents")).classes("font-semibold")
            if terminal:
                self.holding_rows(node,children,revision)
            else:
                for child in children["items"]:
                    level_button(child["space_type"], f'{child["code"]} · {child["name"]}',
                                 partial(self.from_contents,child["id"]))
                if not children["items"]:
                    ui.label(t("no_children"))
            self.pager(page,children["has_more"],partial(self.select,key))
        self.save_view()

    async def from_contents(self, key):
        parent = self.selected["id"]
        self.expanded.add(parent)
        await self.page_branch(parent,self.contents_page)
        if self.active():
            await self.select(key)

    def holding_rows(self,node,placed,revision):
        if not placed["items"]:
            ui.label(t("no_holdings"))
        for item in placed["items"]:
            with ui.row().classes("items-center"):
                if item["kind"]=="box":
                    ui.button(item["code"],on_click=partial(self.box_details,node,item["id"],revision)).props("flat no-caps dir=ltr")
                else:
                    ui.label(item["code"]).props("dir=ltr")
                for field,label in (("present","occupied"),("home","reserved")):
                    if item[field]:
                        ui.badge(t(label))

    def heading(self, node):
        level_heading(node["space_type"], node["name"])
        ui.label(node["full_address"]).props("dir=ltr").classes("font-mono text-primary")
        with ui.row().classes("items-center gap-2"):
            ui.badge(t(node["publication"]), color="amber-9" if node["publication"]=="draft" else "green-8")
            ui.label(t(node["space_type"]))
            if node["inactive_reason"]:
                ui.badge(t("inactive"), color="grey-8")
                ui.label(node["inactive_reason"])

    def measures(self,node):
        terminal = node["levels"][-1]
        eligible = (node["space_type"] == terminal and node["publication"] == "published"
                    and not node["inactive_reason"])
        ui.label(t("eligible" if eligible else "ineligible"))
        capacity = node["slot_count"] if terminal=="slot" else (
            node["terminal_count"] * node["terminal_limit"] if node["terminal_limit"] is not None else None
        )
        with ui.row().classes("gap-5"):
            for label, value in (("slots",node["slot_count"]),("occupied",node.get("occupied")),("reserved",node.get("reserved")),
                                 ("available",node.get("available")),("full",None if node.get("full") is None else t("yes" if node["full"] else "no"))):
                with ui.column().classes("gap-0"):
                    ui.label(t(label)).classes("text-xs text-slate-600")
                    ui.label(t("unknown") if value is None else str(value)).classes("font-semibold")

    def actions(self,node):
        from .physical_scan_workbench import label_button,workbench
        with ui.row():
            label_button(self.api,"space",node["id"],self.error_text,can_retire=node["can_administer"])
            if node["publication"]=="published":
                ui.button(t("scan_workbench"),icon="qr_code_scanner",on_click=partial(workbench,self,node)).props("outline")
        if not node["can_administer"]:
            return
        with ui.row().classes("gap-1"):
            ui.button(t("edit"), icon="edit", on_click=partial(self.editor,"edit",node)).props("flat dense")
            levels = node["levels"]
            level = levels.index(node["space_type"])
            if level+1 < len(levels):
                ui.button(t("add_type",kind=t(levels[level+1])),icon="add",on_click=partial(self.editor,"add",node)).props("flat dense")
            if node["space_type"] == "site":
                from .physical_site_transfer import export_dialog
                ui.button(t("transfer_export"),icon="download",on_click=partial(export_dialog,self,node)).props("flat dense")
                ui.button(t("wizard"),icon="account_tree",on_click=partial(self.wizard,node)).props("flat dense")
                if node["publication"] == "draft":
                    ui.button(t("publish"),icon="publish",on_click=partial(self.confirm,"publish",node)).props("flat dense")
                ui.button(t("permissions"),icon="key",on_click=partial(self.grants,node)).props("flat dense")
                ui.button(t("edit_site_levels"),icon="schema",on_click=partial(self.template,node)).props("flat dense")
            if not node["has_children"]:
                ui.button(t("delete"),icon="delete_outline",on_click=partial(self.confirm,"delete",node)).props("flat dense")

    async def details(self, tab, page=0):
        self.revision += 1
        revision = self.revision
        key = self.selected["id"]
        try:
            history = None
            boxes = None
            node_request = self.api.get("physical-spaces/nodes",key)
            if tab == "history":
                node, history = await asyncio.gather(node_request, self.api.request(
                    "GET",f"{BASE}/nodes/{key}/history",params={"limit":PAGE_SIZE,"offset":page*PAGE_SIZE}))
            elif tab == "holdings":
                params={"limit":PAGE_SIZE,"offset":page*PAGE_SIZE}
                calls=[node_request,self.api.request("GET",f"{BASE}/nodes/{key}/holdings",params=params)]
                if self.selected["space_type"]=="site":
                    calls.append(self.api.request("GET",f"{BASE}/sites/{key}/boxes",params=params))
                node,placed,*unplaced=await asyncio.gather(*calls)
                boxes=unplaced[0] if unplaced else None
            else:
                node = await node_request
        except ApiError as error:
            if self.current(revision):
                ui.notify(self.error_text(error),color="negative")
            return
        if not self.current(revision):
            return
        self.tab = tab
        self.selected = node
        self.host.clear()
        with self.host, ui.column().classes("w-full gap-3"):
            ui.button(t("back_tree"),icon="account_tree",on_click=self.back).props("flat")
            self.heading(node)
            with ui.row().classes("w-full gap-2 border-b"):
                for section in ("properties","holdings","history"):
                    ui.button(t(section),on_click=partial(self.details,section)).props(
                        ("unelevated" if tab==section else "flat")+f" data-space-tab={section} aria-pressed={str(tab==section).lower()}")
            if tab == "properties":
                self.actions(node)
                self.measures(node)
                self.properties(node)
            elif tab == "holdings":
                if node.get("can_move") and node["publication"]=="published":
                    from .physical_bulk_dialogs import bulk_dialog
                    ui.button(t("bulk_assignment"),icon="drive_file_move",on_click=partial(bulk_dialog,self,node,revision)).props("outline")
                self.holding_rows(node,placed,revision)
                self.pager(page,placed["has_more"],partial(self.details,"holdings"))
                if boxes is not None:
                    self.show_registered_boxes(node, boxes, page, revision)
            else:
                for event in history["items"]:
                    with ui.card().classes("w-full gap-1").props("flat bordered"):
                        ui.label(t("movement_event" if event["operation"]=="RESOURCE_LOCATION_CHANGED" else "event_"+event["operation"].lower())).classes("font-semibold")
                        snapshot = event["after_state"] or event["before_state"] or {}
                        if event["entity_type"] == "physical_box":
                            ui.label(snapshot["code"]).props("dir=ltr").classes("font-mono")
                            for field,label in (("previous_box_code","replaces_box"),("replacement_code","replaced_by")):
                                if snapshot.get(field):
                                    with ui.row():
                                        ui.label(t(label))
                                        ui.label(snapshot[field]).props("dir=ltr").classes("font-mono")
                        ui.label(event["address"] or snapshot.get("site_address") or node["code"]).props("dir=ltr").classes("font-mono")
                        ui.label(" · ".join(str(v) for v in (self.format_time(event["occurred_at"]),
                                 event["actor_name"] or event["actor_user_id"]) if v))
                        if event.get("survey"):
                            from .physical_scan_workbench import inventory_evidence
                            ui.button(t("scan_details"),on_click=partial(inventory_evidence,self,node["id"],event["survey"])).props("flat")
                        if event.get("movement_reason"):
                            ui.label(event["movement_reason"])
                        if event["operation"] in ("UPDATE","RESOURCE_LOCATION_CHANGED"):
                            before = event["before_state"] or {}
                            after = event["after_state"] or {}
                            if event["entity_type"] in ("physical_box","aggregation"):
                                for side,msg in (("current","entity_metadata.field.current_location"),("assigned","entity_metadata.field.assigned_location")):
                                    field=side+"_address"
                                    if before.get(field)!=after.get(field):
                                        ui.label(t("setting_change",field=render_message(msg),old=before.get(field) or "—",new=after.get(field) or "—"))
                            names = {"full_address":"full_address","security_level_id":"security","contact_user_id":"contact"}
                            visible = {"name","code","storage_order","description","deactivation_reason","address","telephone",
                                       "box_usage","box_limit","terminal_limit","loan_days","overdue_reminder_days","escalation_days",
                                       "reminder_days_before","publication","deactivated","levels"}
                            names.update(publication="publication_status",deactivated="inactive",levels="descendant_levels")
                            for field in event["changed_fields"]:
                                if field in visible or field in names:
                                    ui.label(t("setting_change",field=t(names.get(field,field)),
                                               old=self.display_change(field,before.get(field)),
                                               new=self.display_change(field,after.get(field)))).classes("text-sm")
                if not history["items"]:
                    ui.label(t("no_events"))
                self.pager(page,history["has_more"],partial(self.details,"history"))
        self.save_view()

    def show_registered_boxes(self, node, boxes, page, revision):
        ui.separator()
        ui.label(t("boxes_awaiting_placement")).classes("font-semibold")
        if node["can_administer"]:
            command_id = str(uuid4())
            async def register():
                if not self.current(revision) or not action.enabled:
                    return
                action.disable()
                try:
                    await self.api.request("POST", f"{BASE}/sites/{node['id']}/boxes",
                                           headers={"Idempotency-Key": command_id})
                except ApiError as error:
                    if self.current(revision):
                        ui.notify(self.error_text(error), color="negative")
                        action.enable()
                    return
                if self.current(revision):
                    action.enable()
                    await self.details("holdings")
            action = ui.button(t("register_box"), icon="add_box", on_click=register).props("outline")
        for box in boxes["items"]:
            ui.button(box["code"], on_click=partial(self.box_details, node, box["id"], revision)).props(
                "flat no-caps dir=ltr").classes("font-mono")
        if not boxes["items"]:
            ui.label(t("no_registered_boxes"))
        self.pager(page, boxes["has_more"], partial(self.details,"holdings"))

    async def box_details(self, node, box_id, revision):
        path = f"{BASE}/sites/{node['id']}/boxes/{box_id}"
        try:
            box,first_members = await asyncio.gather(self.api.request("GET", f"{BASE}/boxes/{box_id}"),
                    self.api.request("GET",f"{BASE}/boxes/{box_id}/members",params={"limit":50}))
        except ApiError as error:
            if self.current(revision):
                ui.notify(self.error_text(error), color="negative")
            return
        if not self.current(revision):
            return
        command_id = str(uuid4())

        async def remove():
            if not self.current(revision) or not confirm.enabled:
                return
            confirm.disable()
            try:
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

        with ui.dialog() as detail, ui.card().props("data-space-box-details"):
            from .physical_scan_workbench import label_button
            label_button(self.api,"box",box_id,self.error_text)
            ui.label(box["code"]).classes("text-lg font-semibold font-mono").props("dir=ltr")
            ui.label(t("registration_site"))
            ui.label(box["registration_address"] or "—").classes("font-mono").props("dir=ltr")
            ui.label(self.format_time(box["date_created"]))
            for label_key,k in (("entity_metadata.field.current_location","current_address"),("entity_metadata.field.assigned_location","assigned_address")):
                ui.label(render_message(label_key))
                ui.label(box[k] or "—").props("dir=ltr")
            async def open_link(identity):
                detail.close()
                with self.host:
                    await self.box_details(node,identity,revision)
            for field,label in (("previous_box","replaces_box"),("replacement","replaced_by")):
                linked=box.get(field)
                if linked:
                    with ui.row().classes("items-center"):
                        ui.label(t(label))
                        ui.button(linked["code"],on_click=partial(open_link,linked["id"])).props("flat no-caps dir=ltr")
            member_host=ui.column().classes("w-full")
            async def page_members(page):
                try:
                    result=await self.api.request("GET",f"{BASE}/boxes/{box_id}/members",params={"offset":50*page,"limit":50})
                    if self.current(revision) and detail.value:
                        show_members(result,page)
                except ApiError as err:
                    if self.current(revision):
                        ui.notify(self.error_text(err),color="negative")
            def show_members(result,page):
                member_host.clear()
                with member_host:
                    ui.label(t("holdings"))
                    for item in result["items"]:
                        with ui.row():
                            ui.label(item["code"]).props("dir=ltr")
                            ui.label(item["title"])
                            for flag,label in (("present","occupied"),("home","reserved")):
                                if item[flag]:
                                    ui.badge(t(label))
                    if not result["items"]:
                        ui.label(t("no_holdings"))
                    if page or result["has_more"]:
                        self.pager(page,result["has_more"],page_members)
            show_members(first_members,0)
            with ui.row():
                ui.button(t("close"), on_click=detail.close).props("flat")
                if box["can_move"]:
                    from .physical_bulk_dialogs import replacement
                    ui.button(t("replace_box"),on_click=partial(replacement,self,box,detail,revision)).props("outline")
                    ui.button(t("place_box"), on_click=lambda:self.place_box_dialog(box,detail,revision)).props("outline")
                    if box["current_space_id"] or box["assigned_space_id"]:
                        ui.button(t("pack_item"),on_click=lambda:self.pack_dialog(box,detail,revision)).props("outline")
                if box["can_delete"]:
                    ui.button(t("delete"), icon="delete_outline", on_click=lambda: confirmation.open()).props("outline")
        with ui.dialog() as confirmation, ui.card().props("data-space-box-delete"):
            ui.label(t("delete")).classes("text-lg font-semibold")
            ui.label(box["code"]).classes("font-mono").props("dir=ltr")
            feedback = ui.label().classes("text-negative")
            with ui.row():
                ui.button(render_message("common.action.cancel"), on_click=confirmation.close).props("flat")
                confirm = ui.button(t("delete"), on_click=remove)
        detail.open()

    def pack_dialog(self,box,detail,revision):
        with ui.dialog() as dialog, ui.card().props("data-box-pack").classes("w-[560px] max-w-full"):
            ui.label(t("pack_item")+" · "+box["code"]).classes("font-semibold")
            item=ui.select({},label=t("choose_item"),with_input=True).props("outlined").classes("w-full")
            self.bind_selector(item,"aggregations",("aggregation_number","title"),("aggregation_number","title"))
            sides={}
            for side,key in (("current","current_box"),("assigned","assigned_box")):
                if box[side+"_space_id"]:
                    sides[side]=ui.checkbox(t(key)+" · "+box[side+"_address"],value=True)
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

    def place_box_dialog(self,box,detail,revision):
        from .physical_location_controls import movement_fields,changed_locations
        with ui.dialog() as dialog, ui.card().props("data-box-placement").classes("w-[560px] max-w-full"):
            ui.label(t("place_box")+" · "+box["code"]).classes("text-lg font-semibold")
            controls=movement_fields(self.api,box,unit=False,error_text=self.error_text)
            reason=ui.textarea(t("move_reason")).props("outlined").classes("w-full")
            feedback=ui.label()
            reviewed={}
            def body():
                return {**changed_locations(controls,box),"reason":(reason.value or "").strip()}
            async def preview():
                try:
                    proposal=body()
                    result=await self.api.request("POST",f"{BASE}/boxes/{box['id']}/placement-preview",json=proposal)
                    reviewed.update(proposal=proposal,version=result["version"],token=result["review_token"],key=str(uuid4()))
                    feedback.set_text(t("affected_members")+" · "+str(result["affected_members"])+" "+", ".join(m["code"] for m in result["members"]))
                    save.enable()
                except ApiError as err:
                    save.disable()
                    feedback.set_text(self.error_text(err))
            async def submit():
                if reviewed.get("proposal")!=body():
                    await preview()
                    return
                save.disable()
                try:
                    await self.api.request("POST",f"{BASE}/boxes/{box['id']}/placement",json={**body(),"review_token":reviewed["token"]},
                       headers={"If-Match":str(reviewed["version"]),"Idempotency-Key":reviewed["key"]})
                except ApiError as err:
                    feedback.set_text(self.error_text(err))
                    save.enable()
                    return
                dialog.close()
                detail.close()
                if self.current(revision):
                    await self.details("holdings")
            with ui.row():
                ui.button(t("close"),on_click=dialog.close).props("flat")
                ui.button(t("review_move"),on_click=preview)
                save=ui.button(render_message("common.action.save"),on_click=submit)
                save.disable()
        dialog.open()

    @staticmethod
    def display_change(field,value):
        if value is None:
            return "—"
        if field in ("box_usage","publication"):
            return t(value)
        if field=="deactivated":
            return t("inactive") if value else t("active")
        if isinstance(value,list):
            return ", ".join(t(v) if field=="levels" else str(v) for v in value)
        return str(value)

    def properties(self,node):
        values = {"code":node["code"],"security":node["security_name"],
                  "storage_order":node["storage_order"],"description":node["description"]}
        values["last_inventory"] = self.format_time(node["last_inventory"]) if node.get("last_inventory") else None
        settings = node.get("site_settings")
        if settings:
            values["descendant_levels"] = " · ".join(t(level) for level in node["levels"][1:]) or "—"
            values.update({k:settings[k] for k in ("address","telephone","box_limit","terminal_limit","loan_days",
                                                   "overdue_reminder_days","escalation_days")})
            values.update(contact=node["contact_name"],box_usage=t(settings["box_usage"]),
                          reminder_days_before=", ".join(map(str,settings["reminder_days_before"])))
        with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-4"):
            for name, value in values.items():
                with ui.column().classes("gap-0"):
                    ui.label(t(name)).classes("text-xs text-slate-600")
                    ui.label(str(value) if value is not None else "—")

    async def back(self):
        self.tab = None
        self.layout()
        await self.select(self.selected["id"],self.contents_page)

    async def refreshed(self, key=None, *, saved_parent=None, locate=False):
        if not self.active():
            return
        self.revision += 1
        revision = self.revision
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
                self.pages[parent] = result["offset"] // PAGE_SIZE, result
        self.expanded.intersection_update(self.pages)
        self.selected = None
        self.tab = None
        self.layout()
        self.save_view()
        if key and None in self.pages:
            await self.select(key)
            if self.active() and self.selected_button:
                self.selected_button.run_method("focus")

    def create_site(self):
        self.editor("create",None)

    def editor(self, mode, node):
        from .physical_space_dialogs import space_editor
        space_editor(self,mode,node)

    async def wizard(self,node):
        from .physical_space_dialogs import space_wizard
        await space_wizard(self,node)

    async def grants(self,node):
        from .physical_space_dialogs import site_grants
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
        with ui.dialog() as dialog, ui.card():
            ui.label(t(action)).classes("text-lg font-semibold")
            ui.label(node["full_address"]).props("dir=ltr")
            feedback = ui.label().classes("text-negative")
            with ui.row():
                ui.button(render_message("common.action.cancel"),on_click=dialog.close).props("flat")
                ui.button(t(action),on_click=submit)
        dialog.open()
