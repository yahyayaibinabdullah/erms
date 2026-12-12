"""Select registered storage locations and box memberships."""
from functools import partial

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_space_levels import LEVELS, level_button, show_level_icons
from .physical_space_messages import space_text as t

BASE="/api/v1/physical-spaces"


def location_control(api,label,*,side,value=None,display=None,box=False,unit=True,retained_home=None,inherited_address=None,error_text=None,bulk=False,branches=False):
    choices={value:display or str(value)} if value is not None else {}
    if unit and not box:
        choices[-2]=t("missing")
        if value==-3:
            choices[-3]=t("outside")
    control=ui.select(choices,value=value,label=label).props("outlined clearable").classes("w-full")
    if unit and not box:
        ui.label(t("inherit_location")+(" · "+display_location(inherited_address) if inherited_address else "")).classes("text-xs").bind_visibility_from(
            control,"value",backward=lambda selected:selected is None)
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
                    choice = level_button(row["space_type"], text, action, address=True)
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
                    ui.button(t("inherit_location"),on_click=lambda:select(None,""))
                    ui.button(t("missing"),on_click=lambda:select(-2,t("missing")))
            feedback=ui.label().classes("text-negative")
            results=ui.column().classes("w-full gap-1")
            ui.button(t("close"),on_click=dialog.close).props("flat")
        dialog.on("hide",lambda:state.update(open=False))
        dialog.open()
        await load()
    ui.button(t("choose_box" if box else "choose_location"),icon="search",on_click=pick).props(f"flat dense data-location-picker={side}-{'box' if box else 'space'}")
    return control


def movement_fields(api,item,*,unit,error_text):
    controls={}
    for side,label in (("current","entity_metadata.field.current_location"),("assigned","entity_metadata.field.assigned_location")):
        controls[side+"_space_id"]=location_control(api,render_message(label),side=side,unit=unit,retained_home=item.get("assigned_space_id"),
            inherited_address=item.get("effective_"+side+"_location") if item.get(side+"_space_id") is None else None,
            value=item.get(side+"_space_id"),display=item.get(side+"_address") or item.get(side+"_location"),error_text=error_text)
        if unit:
            controls[side+"_box_id"]=location_control(api,t(side+"_box"),side=side,box=True,
                value=item.get(side+"_box_id"),display=item.get(side+"_box_code"),error_text=error_text)
    return controls


def changed_locations(controls,item):
    return {k:field.value for k,field in controls.items() if field.value!=item.get(k)}


def display_location(address):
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
