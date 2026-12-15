"""Select registered storage locations and box memberships."""
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_space_levels import LEVELS, level_button, show_level_icons
from .physical_space_messages import space_text as t

BASE="/api/v1/physical-spaces"


def location_control(api,label,*,side,value=None,display=None,box=False,unit=True,retained_home=None,error_text=None,bulk=False,branches=False,creation_parent=None,has_parent=False):
    choices={value:display or str(value)} if value is not None else {}
    if unit and not box:
        choices[-2]=t("missing")
        if value==-3:
            choices[-3]=t("outside")
    control=ui.select(choices,value=value,label=label).props("outlined clearable").classes(
        "flex-1 min-w-0" if creation_parent is not None else "w-full")
    async def resolve_selected():
        if value is None or value<0 or display or control.value!=value:
            return
        try:
            result=await api.request("GET",BASE+("/box-options" if box else "/placement-options"),
                    params={"selected_id":value,"limit":1,**({"side":side} if box else {})})
            if result["items"] and control.value==value:
                row=result["items"][0]
                choices[value]=(row["code"]+" · " if box else "")+row["address"]
                control.set_options(dict(choices),value=value)
        except ApiError:
            return
    if value is not None and value>0 and not display:
        ui.timer(.01,resolve_selected,once=True)
    async def pick():
        state={"q":"","page":0,"path":[],"browse":False,"kind":None,"site_filter":"","version":0,"open":True}
        def select(key,text):
            if key is not None:
                choices[key]=text
            control.set_options(dict(choices),value=key)
            dialog.close()
        async def load(page=0):
            state["version"]+=1
            rev=state["version"]
            params={"q":state["q"],"offset":page*25,"limit":25}
            if box:
                params["side"]=side
            else:
                params.update(browse=state["browse"],site_code=state["site_filter"])
                if state["kind"] and not state["browse"]:
                    params["kind"]=state["kind"]
                if state["path"]:
                    params["parent_id"]=state["path"][-1]
            try:
                response=await api.request("GET",BASE+("/box-options" if box else "/placement-options"),params=params)
            except ApiError as err:
                if state["open"] and rev==state["version"]:
                    feedback.set_text(error_text(err) if error_text else t("location_load_failed"))
                return
            if not state["open"] or rev!=state["version"]:
                return
            state["page"]=page
            feedback.set_text("")
            results.clear()
            with results:
                for row in response["items"]:
                    if box:
                        text = row["code"]+" · "+row["address"]
                        ui.button(text,on_click=partial(select,row["id"],text)).props("flat no-caps dir=ltr")
                        continue
                    text = row["address"]
                    action = partial(select,row["id"],text) if row["is_terminal"] else partial(descend,row["id"])
                    label = text + " · " + row["name"] if row["space_type"] == "site" else text
                    choice = level_button(row["space_type"], label, action, address=True)
                    if not row["is_terminal"]:
                        if branches:
                            ui.button(t("select_space"),on_click=partial(select,row["id"],text)).props("flat")
                        continue
                    kept=row["id"]==value or (side=="current" and row["id"]==retained_home)
                    restriction=None
                    if not kept and not bulk:
                        if not row["active"]:
                            restriction="inactive"
                        elif unit and (row["space_type"]=="slot" or row["box_usage"]=="required"):
                            restriction="choose_container"
                        elif not unit and row["box_usage"]=="not_used":
                            restriction="boxes_prohibited"
                        elif row["available"]==0 and (unit or row["space_type"]=="slot"):
                            restriction="no_capacity"
                    choice.set_enabled(restriction is None)
                    if restriction:
                        ui.label(t(restriction)).classes("text-xs")
                    ui.label(t("available")+" · "+(t("unknown") if row["available"] is None else str(row["available"]))).classes("text-xs")
                    ui.label(row["ceiling"]+" · "+t("active" if row["active"] else "inactive")).classes("text-xs")
                if not response["items"]:
                    ui.label(t("no_locations"))
                with ui.row():
                    ui.button(t("previous"),on_click=partial(load,page-1)).set_enabled(page>0)
                    ui.button(t("next"),on_click=partial(load,page+1)).set_enabled(response["has_more"])
        async def descend(key):
            state["path"].append(key)
            await load()
        async def browse():
            if state["browse"] and state["path"]:
                state["path"].pop()
            else:
                state.update(browse=True,path=[])
            state.update(q="",site_filter=(site_filter.value or "").strip())
            await load()
        async def search():
            state.update(q=(query.value or "").strip(),browse=False,path=[],kind=None if box else kind.value,
                         site_filter="" if box else (site_filter.value or "").strip())
            await load()
        with ui.dialog() as dialog, ui.card().props("data-location-search").classes("w-[620px] max-w-full"):
            ui.label(label).classes("text-lg font-semibold")
            query=ui.input(t("find_location")).props("outlined clearable").classes("w-full")
            query.on("keydown.enter",search)
            if not box:
                with ui.row().classes("w-full"):
                    site_filter=ui.input(t("site_code")).props('outlined clearable input-style="direction:ltr"').classes("flex-1 min-w-36")
                    kind=ui.select({k:t(k) for k in LEVELS},
                                   label=t("types")).props("outlined clearable").classes("flex-1 min-w-36")
                    show_level_icons(kind)

            with ui.row():
                ui.button(t("find_location"),icon="search",on_click=search)
                if not box:
                    ui.button(t("browse_locations"),icon="account_tree",on_click=browse)
                if unit and not box:
                    if has_parent or (creation_parent is not None and creation_parent.value is not None):
                        ui.button(parent_location_label(side),on_click=lambda:select(None,""))
                    elif creation_parent is None:
                        ui.button(t("clear_location"),on_click=lambda:select(None,""))
                    ui.button(t("missing"),on_click=lambda:select(-2,t("missing")))
            feedback=ui.label().classes("text-negative")
            results=ui.column().classes("w-full gap-1")
            ui.button(t("close"),on_click=dialog.close).props("flat")
        dialog.on("hide",lambda:state.update(open=False))
        dialog.open()
        await load()
    action = t("choose_box" if box else "choose_location")
    picker = ui.button(None if creation_parent is not None else action, icon="search", on_click=pick).props(
        f"flat data-location-picker={side}-{'box' if box else 'space'}")
    if creation_parent is not None:
        picker.props("round").bind_enabled_from(control, "enabled")
        picker.props["aria-label"] = action + " · " + label
        picker.tooltip(action)
    else:
        picker.props("dense")
    return control


def parent_location_label(side):
    return t("same_current_location" if side == "current" else "same_assigned_location")


def movement_fields(api, item, *, unit, error_text):
    controls = {}
    for side, label in (("current", "entity_metadata.field.current_location"),
                        ("assigned", "entity_metadata.field.assigned_location")):
        space_key = f"{side}_space_id"
        if unit:
            from .aggregation_location_picker import placement_control
            controls.update(placement_control(api, item, side, error_text=error_text))
        else:
            controls[space_key] = location_control(
                api, render_message(label), side=side, unit=False,
                retained_home=item.get("assigned_space_id"), value=item.get(space_key),
                display=item.get(f"{side}_address"), error_text=error_text,
            )
    return controls


def changed_locations(controls,item):
    return {k:field.value for k,field in controls.items() if field.value!=item.get(k)}


def display_location(address):
    if address=="Awaiting box placement":
        return t("awaiting_placement")
    if address=="Missing":
        return t("missing")
    if address=="Outside registered spaces":
        return t("outside")
    return address or t("not_recorded")


async def read_custody(api, aggregation_id, address):
    if address == "Outside registered spaces" and aggregation_id:
        return await api.request("GET",f"/api/v1/physical-requests/aggregations/{aggregation_id}/custody")
    return {}


def show_custody(custody):
    for field in ("custodian","taken_to","last_address"):
        if custody.get(field):
            with ui.row().classes("items-baseline gap-2"):
                ui.label(t("req_"+field)).classes("text-slate-600")
                ui.label(custody[field]).props("dir=auto")


def box_placement_dialog(api, box, error_text, on_saved, *, assigned_only=False):
    with ui.dialog() as dialog, ui.card().props("data-box-placement").classes("w-[560px] max-w-full"):
        ui.label(t("place_box")+" · "+box["code"]).classes("text-lg font-semibold")
        if assigned_only:
            key = "assigned_space_id"
            controls = {key: location_control(api, render_message("entity_metadata.field.assigned_location"),
                        side="assigned", unit=False, value=box.get(key), error_text=error_text)}
        else:
            controls = movement_fields(api, box, unit=False, error_text=error_text)
        reason=ui.textarea(t("move_reason")).props("outlined").classes("w-full")
        feedback=ui.label()
        reviewed={}
        def body():
            return {**changed_locations(controls,box),"reason":(reason.value or "").strip()}
        async def preview():
            try:
                proposal=body()
                result=await api.request("POST",f"{BASE}/boxes/{box['id']}/placement-preview",json=proposal)
                reviewed.update(proposal=proposal,version=result["version"],token=result["review_token"],key=str(uuid4()))
                feedback.set_text(t("affected_members")+" · "+str(result["affected_members"])+" "+", ".join(m["code"] for m in result["members"]))
                save.enable()
            except ApiError as err:
                save.disable()
                feedback.set_text(error_text(err))
        async def submit():
            if reviewed.get("proposal")!=body():
                await preview()
                return
            save.disable()
            try:
                await api.request("POST",f"{BASE}/boxes/{box['id']}/placement",json={**body(),"review_token":reviewed["token"]},
                   headers={"If-Match":str(reviewed["version"]),"Idempotency-Key":reviewed["key"]})
            except ApiError as err:
                feedback.set_text(error_text(err))
                save.enable()
                return
            dialog.close()
            await on_saved()
        with ui.row():
            ui.button(t("close"),on_click=dialog.close).props("flat")
            ui.button(t("review_move"),on_click=preview)
            save=ui.button(render_message("common.action.save"),on_click=submit)
            save.disable()
    dialog.open()
