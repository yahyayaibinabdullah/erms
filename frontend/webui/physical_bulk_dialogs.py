"""Review bulk movements and replacement boxes in the Holdings tab."""
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .physical_location_controls import location_control, display_location
from .physical_space_messages import space_text as t

BASE = "/api/v1/physical-spaces"


def box_picker(browser, label, *, unplaced=False):
    selected = ui.select({}, label=label).props("outlined clearable").classes("w-full")

    async def open_search():
        state = {"text":"", "sequence":0}
        with ui.dialog() as dialog, ui.card().props("data-bulk-box-picker").classes("w-[480px] max-w-full"):
            search = ui.input(t("find_location")).props("outlined clearable")
            feedback = ui.label().classes("text-negative")
            listing = ui.column().classes("w-full")

            def choose(row):
                selected.set_options({row["id"]:row["code"]}, value=row["id"])
                dialog.close()

            async def load(page):
                state["sequence"] += 1
                sequence = state["sequence"]
                try:
                    result = await browser.api.request("GET",BASE+"/bulk/box-options",
                        params={"q":state["text"],"unplaced":unplaced,"limit":25,"offset":25*page})
                except ApiError as error:
                    feedback.set_text(browser.error_text(error))
                    return
                if sequence!=state["sequence"] or not dialog.value:
                    return
                listing.clear()
                with listing:
                    for row in result["items"]:
                        ui.button(row["code"],on_click=partial(choose,row)).props("flat no-caps dir=ltr")
                    if not result["items"]:
                        ui.label(t("no_registered_boxes"))
                    browser.pager(page,result["has_more"],load)

            async def submit():
                state["text"] = (search.value or "").strip()
                await load(0)

            ui.button(t("find_location"),icon="search",on_click=submit)
            search.on("keydown.enter",submit)
            ui.button(t("close"),on_click=dialog.close).props("flat")
        dialog.open()
        await load(0)

    ui.button(t("choose_box"),icon="search",on_click=open_search).props("flat")
    return selected


def show_review(result):
    ui.label(t("changed_items")+" · "+str(result["count"])).classes("font-semibold")
    for item in result["items"]:
        with ui.card().props("flat bordered").classes("w-full gap-1"):
            ui.label(item["code"]).props("dir=ltr").classes("font-mono")
            for side,label in (("current","current_claim"),("assigned","home_claim")):
                with ui.row().classes("items-center"):
                    ui.label(t(label))
                    for idx,state in enumerate(("before","after")):
                        if idx:
                            ui.label("→").props("aria-hidden=true")
                        data = item[state]
                        ui.label(display_location(data.get(side+"_address")) or "—").props("dir=ltr")
                        if data.get(side+"_box_code"):
                            ui.label(data[side+"_box_code"]).props("dir=ltr")
            if item.get("inherited_count"):
                ui.label(t("affected_locations")+" · "+str(item["inherited_count"]))
                for row in item["inherited"]:
                    ui.label(row["number"]+" · "+row["title"])
    for space in result.get("spaces",[]):
        with ui.card().props("flat bordered").classes("w-full gap-1"):
            ui.label(space["address"]).props("dir=ltr").classes("font-mono")
            for key in ("occupied","reserved","available"):
                before,after=space["before"][key],space["after"][key]
                if before is not None and after is not None:
                    with ui.row():
                        ui.label(t(key))
                        ui.label(f"{before} → {after}").props("dir=ltr")


def confirmation(browser, dialog, base, review_path, confirm_path, body, revision, on_done=None, *, mode=None, replacement=False):
    reason = ui.textarea(t("move_reason") + (" *" if replacement else "")).props("outlined").classes("w-full")
    if replacement:
        reason.props("aria-required=true")
    elif mode is not None:
        reason.bind_visibility_from(mode, "value", backward=lambda value: value in ("home", "relocate"))
        mode.on_value_change(lambda: reason.set_value(""))
    else:
        reason.set_visibility(False)
    feedback = ui.label().classes("text-negative")
    result_area = ui.column().classes("w-full")
    approved = {}

    def proposal():
        data = body()
        if reason.visible and (note := (reason.value or "").strip()):
            data["reason"] = note
        return data

    async def review():
        approved.clear()
        save.disable()
        result_area.clear()
        feedback.set_text("")
        submitted=proposal()
        if replacement and not submitted.get("reason"):
            feedback.set_text(t("scan_reason"))
            return
        try:
            result=await browser.api.request("POST",base+review_path,json=submitted)
        except ApiError as error:
            feedback.set_text(browser.error_text(error))
            return
        if dialog.value and browser.current(revision) and submitted==proposal():
            approved.update(body=submitted,key=str(uuid4()),token=result["review_token"])
            with result_area:
                show_review(result)
            save.enable()

    async def submit():
        reviewed=approved.get("body",{})
        current=proposal()
        if not reviewed or any(v!=current.get(k) for k,v in reviewed.items() if k!="physical_confirmed"):
            await review()
            return
        save.disable()
        try:
            receipt=await browser.api.request("POST",base+confirm_path,json={**proposal(),"review_token":approved["token"]},
                                             headers={"Idempotency-Key":approved["key"]})
        except ApiError as error:
            feedback.set_text(browser.error_text(error))
            save.enable()
            return
        dialog.close()
        if on_done:
            on_done()
        if browser.current(revision):
            ui.notify(t("bulk_saved")+" · "+str(receipt["count"]))
            await browser.details("holdings")

    with ui.row():
        ui.button(t("close"),on_click=dialog.close).props("flat")
        ui.button(t("review_move"),on_click=review)
        save=ui.button(t("confirm_assignment"),on_click=submit)
        save.disable()


def replacement(browser,box,detail,revision):
    with ui.dialog() as dialog, ui.card().props("data-replace-box").classes("w-[620px] max-w-full"):
        ui.label(t("replace_box")+" · "+box["code"]).classes("text-lg font-semibold")
        selected=box_picker(browser,t("replacement_box"),unplaced=True)
        confirmation(browser,dialog,f"{BASE}/boxes/{box['id']}","/replacement-preview","/replace",
                     lambda:{"replacement_id":selected.value},revision,detail.close,replacement=True)
    dialog.open()


def bulk_dialog(browser,node,revision):
    selected, grouping, edits, branches = {}, {}, {}, []
    review_state = {"recommendation":None}
    def pick(label, *, initial=False, branch=False):
        return location_control(browser.api,t(label),side="current",unit=False,bulk=True,branches=branch,
            value=node["id"] if initial else None,display=node["full_address"] if initial else None,error_text=browser.error_text)

    with ui.dialog() as dialog, ui.card().props("data-bulk-assignment").classes("w-[760px] max-w-full"):
        ui.label(t("bulk_assignment")).classes("text-lg font-semibold")
        mode=ui.select({k:t(k) for k in ("move","home","relocate")},value="move",label=t("bulk_mode")).props("outlined")
        selection_mode=ui.radio({"source":t("bulk_source"),"items":t("select_items")},value="source").props("inline")
        with ui.column().classes("w-full").bind_visibility_from(selection_mode,"value",backward=lambda v:v=="source"):
            source=pick("bulk_source",initial=True,branch=True)
            subtree=ui.checkbox(t("include_descendants"),value=True)
            match=ui.select({k:t(v) for k,v in (("current","current_claim"),("assigned","home_claim"),("both","both_claims"))},
                            label=t("source_matches"),value="current").props("outlined")
        with ui.column().classes("w-full").bind_visibility_from(selection_mode,"value",backward=lambda v:v=="items"):
            item=ui.select({},label=t("choose_item"),with_input=True).props("outlined").classes("w-full")
            browser.bind_selector(item,"aggregations",("aggregation_number","title"),("aggregation_number","title"))
            container=box_picker(browser,t("choose_box"))
            picked=ui.column()
            def draw_picks():
                picked.clear()
                with picked:
                    for key,code in selected.items():
                        with ui.row():
                            ui.label(code)
                            if key[0]=="aggregation" and key[1] in grouping:
                                ui.label(selected["box",grouping[key[1]]])
                            ui.button(icon="close",on_click=partial(remove,key)).props("flat round").tooltip(t("delete"))
            def remove(key):
                selected.pop(key,None)
                if key[0]=="aggregation":
                    grouping.pop(key[1],None)
                else:
                    for k in list(grouping):
                        if grouping[k]==key[1]:
                            del grouping[k]
                draw_picks()
            def add(group=False):
                if group and not (item.value and container.value):
                    ui.notify(t("select_item_box"))
                    return
                for kind,field in (("aggregation",item),("box",container)):
                    if field.value:
                        selected[kind,field.value]=str(field.options[field.value])
                if group:
                    grouping[item.value]=container.value
                draw_picks()
            ui.button(t("add_selected"),on_click=lambda:add())
            ui.button(t("group_in_box"),on_click=partial(add,True))
        def group_body():
            if selection_mode.value=="source":
                return dict(items=[],source_id=source.value,subtree=subtree.value,match=match.value,mode=mode.value)
            return dict(items=[dict(kind=k,id=i) for k,i in selected],mode=mode.value,grouping=dict(grouping))
        dest=location_control(browser.api,t("bulk_destination"),side="current",unit=False,bulk=True,branches=True,
            value=node["site_id"],display="/".join(node["full_address"].split("/")[:2]),error_text=browser.error_text)
        with ui.expansion(t("branch_mapping"),icon="account_tree").classes("w-full"):
            origin_branch=pick("bulk_source",branch=True)
            target_branch=pick("bulk_destination",branch=True)
            branch_rows=ui.column()
            def add_branch():
                if origin_branch.value and target_branch.value:
                    rule={"source_id":origin_branch.value,"destination_id":target_branch.value}
                    branches.append(rule)
                    with branch_rows, ui.row() as line:
                        ui.label(origin_branch.options[origin_branch.value]+" → "+target_branch.options[target_branch.value]).props("dir=ltr")
                        def remove_rule():
                            branches.remove(rule)
                            line.delete()
                        ui.button(icon="close",on_click=remove_rule).props("flat round").tooltip(t("delete"))
            ui.button(t("add_mapping"),on_click=add_branch)
        mappings=ui.column().classes("w-full")
        feedback=ui.label().classes("text-negative")
        def render_mappings(items):
            edits.clear()
            mappings.clear()
            with mappings:
                for row in items:
                    with ui.card().props("flat bordered").classes("w-full"):
                        ui.label(row["code"] if "code" in row else str(row["id"])).props("dir=ltr")
                        for side in ("current","assigned"):
                            if row.get(side+"_address"):
                                ui.label(display_location(row[side+"_address"])).props("dir=ltr")
                        if "required" in row:
                            ui.label(t("capacity_needed")+" · "+str(row["required"])+" / "+str(row["capacity"]))
                        field=location_control(browser.api,t("bulk_destination"),side="current",unit=False,bulk=True,
                            value=row.get("destination_id"),display=row.get("address"),error_text=browser.error_text)
                        edits[row["kind"],row["id"]]=field
        async def map_items():
            submitted=group_body()
            try:
                rows=await browser.api.request("POST",BASE+"/bulk/selection",json=submitted)
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            if dialog.value and submitted==group_body():
                review_state["recommendation"]=None
                feedback.set_text("")
                render_mappings(rows["items"])
        ui.button(t("map_items"),on_click=map_items)
        results=ui.column().classes("w-full")
        async def recommend(page=0):
            scope_id=dest.value
            if not scope_id:
                feedback.set_text(t("choose_scope"))
                return
            submitted=group_body()
            try:
                response=await browser.api.request("POST",f"{BASE}/nodes/{scope_id}/recommendations",
                    json=submitted,params={"limit":5,"offset":page*5})
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            if not dialog.value or scope_id!=dest.value or submitted!=group_body():
                return
            feedback.set_text("")
            results.clear()
            def apply(run):
                render_mappings(run["mappings"])
                review_state["recommendation"]=scope_id
            with results:
                if not response["items"]:
                    ui.label(t("no_run"))
                for run in response["items"]:
                    label=" · ".join(dict.fromkeys(r["address"] for r in run["mappings"]))
                    ui.button(label,on_click=partial(apply,run)).props("flat no-caps dir=ltr")
                browser.pager(page,response["has_more"],recommend)
        ui.button(t("recommend_run"),icon="view_week",on_click=recommend)
        physical=ui.checkbox(t("physical_confirmation"))
        physical.bind_visibility_from(mode,"value",backward=lambda v:v=="relocate")
        def body():
            rules=list(branches)
            maps=[dict(kind=kind,id=k,destination_id=f.value or dest.value) for (kind,k),f in edits.items() if f.value or dest.value]
            if not maps and not rules and dest.value:
                if selection_mode.value=="source" and source.value:
                    rules.append(dict(source_id=source.value,destination_id=dest.value))
                elif selection_mode.value=="items":
                    maps=[dict(kind=kind,id=k,destination_id=dest.value) for kind,k in selected]
            return {**group_body(),"mappings":maps,"branches":rules,"recommendation_scope":review_state["recommendation"],
                    "physical_confirmed":physical.value}
        confirmation(browser,dialog,BASE+"/bulk","/preview","/confirm",body,revision,mode=mode)
    dialog.open()


def assign_waiting(browser, node, revision):
    """Select registered boxes and review a run in the selected Site."""
    from .physical_space_context import dialog_footer, dialog_title, space_identity
    from .physical_space_grid import page_controls

    selected = set()
    sequence = 0
    site = node["id"]

    def choose(identity, checked):
        if checked:
            selected.add(identity)
        else:
            selected.discard(identity)
        review.set_enabled(bool(selected))

    async def load(page=0):
        nonlocal sequence
        sequence += 1
        request = sequence
        try:
            data = await browser.api.request("GET", f"{BASE}/sites/{site}/boxes",
                params={"view": "waiting", "limit": 5, "offset": page*5})
        except ApiError as error:
            if browser.current(revision) and dialog.value and request == sequence:
                feedback.set_text(browser.error_text(error))
            return
        if not browser.current(revision) or not dialog.value or request != sequence:
            return
        listing.clear()
        with listing:
            for row in data["items"]:
                with ui.grid(columns="auto minmax(0,1fr)").classes("w-full items-center gap-3 py-1"):
                    ui.checkbox(row["code"], value=row["id"] in selected,
                        on_change=lambda e, key=row["id"]: choose(key, e.value)).props("data-waiting-choice")
                    ui.label(row["external_reference"] or "").props("dir=auto").classes(
                        "text-xs text-slate-600 break-all")
            if not data["items"]:
                ui.label(t("no_registered_boxes"))
            page_controls(page, data["total"], load, 5)

    def advanced():
        dialog.close()
        bulk_dialog(browser, node, revision)

    async def propose():
        if not selected or not browser.current(revision) or not review.enabled:
            return
        keys = selected.copy()
        group = dict(items=[dict(kind="box", id=i) for i in sorted(keys)], mode="move")
        feedback.set_text("")
        review.disable()
        spinner.visible = True
        try:
            data = await browser.api.request("POST", f"{BASE}/nodes/{site}/recommendations",
                                             json=group, params={"limit": 1})
        except ApiError as error:
            if browser.current(revision) and dialog.value:
                feedback.set_text(browser.error_text(error))
            return
        finally:
            if browser.current(revision) and dialog.value:
                spinner.visible = False
                review.set_enabled(bool(selected))
        if not browser.current(revision) or not dialog.value or selected != keys:
            return
        if not data["items"]:
            feedback.set_text(t("no_run"))
            return
        mappings = data["items"][0]["mappings"]
        proposal = dict(**group, recommendation_scope=site, mappings=[
            {key: m[key] for key in ("kind", "id", "destination_id")} for m in mappings])

        def done():
            dialog.close()
            browser.holdings.group = "boxes"

        with ui.dialog() as check, ui.card().props("data-proposed-locations").classes("w-[32rem] max-w-full"):
            dialog_title(check, t("holdings_review"), "drive_file_move")
            space_identity(node)
            ui.label(t("holdings_proposed")).classes("font-semibold")
            with ui.column().classes("w-full gap-0 divide-y divide-slate-200"):
                for item in mappings:
                    with ui.grid(columns="auto minmax(0,1fr)").classes("w-full items-center gap-2 py-2"):
                        ui.icon("inventory_2", color="primary")
                        with ui.column().classes("gap-0 items-start"):
                            ui.label(item["code"]).props("dir=ltr").classes("font-semibold")
                            ui.label(item["address"]).props("dir=ltr").classes("text-xs text-slate-600 break-all")
            ui.button(t("previous"), on_click=check.close).props("flat dense no-caps")
            confirmation(browser, check, BASE+"/bulk", "/preview", "/confirm", lambda: proposal, revision, done)
        check.open()

    with ui.dialog() as dialog, ui.card().props("data-holdings-bulk").classes("w-[32rem] max-w-full gap-3"):
        dialog_title(dialog, t("holdings_bulk"), "drive_file_move")
        space_identity(node)
        ui.label(t("boxes_awaiting_placement")).classes("font-semibold")
        listing = ui.column().classes("w-full gap-1 divide-y divide-slate-200")
        feedback = ui.label().classes("text-negative empty:hidden").props("role=alert")
        ui.button(t("holdings_advanced"), on_click=advanced).props("flat dense no-caps")
        with dialog_footer():
            spinner = ui.spinner(size="20px").props("role=status")
            spinner.visible = False
            ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
            review = ui.button(t("holdings_review"), on_click=propose).props("unelevated no-caps")
            review.disable()
    dialog.on("show", load)
    dialog.open()
