"""Edit physical spaces, build a Site, and manage Site permissions."""
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_space_browser import BASE, PAGE_SIZE
from .physical_space_messages import space_text as t
from .relationship_select_styles import style_relationship_chip_select


LEVELS = ("site","building","floor","room","bay","row","shelf","slot")
PERMISSIONS = ("spaces.view","spaces.administer","aggregation.location.change","physical_requests.manage",
               "physical_requests.approve","physical_requests.fulfil","physical_requests.view_all")


def option(browser, kind, label, value=None, name=None, site=None):
    control = ui.select({value:name or str(value)} if value is not None else {}, value=value,
                        label=t(label),with_input=True).props("outlined dense").classes("w-full")
    style_relationship_chip_select(control, {"contacts":"user_id","security":"security_level_id",
                                            "roles":"role_id","creating-roles":"role_id"}.get(kind,""))
    async def load(**params):
        if site is not None:
            params["site_id"] = site
        return await browser.api.request("GET",f"{BASE}/setup-options/{kind}",params=params)
    async def selected(key):
        result = await load(selected_id=key)
        return result["items"][0] if result["items"] else {"id":key,"name":str(key)}
    resource = "security-levels" if kind == "security" else kind
    browser.bind_selector(control,resource,("name","code"),("code","name"),
                          page_loader=lambda query:load(q=query),selected_loader=selected,
                          active=lambda:browser.active() and not control.is_deleted)
    return control


def text_field(key,value=None,technical=False):
    control = ui.input(t(key),value=value or "").props("outlined dense").classes("w-full")
    if technical:
        control.props('input-style="direction:ltr"')
    return control


def number_field(key,value=None, *, label=None, minimum=1):
    return ui.number(label or t(key),value=value,min=minimum,step=1,precision=0).props("outlined dense").classes("w-full")


def level_selector(selected):
    control = ui.select({level:t(level) for level in LEVELS[1:]}, multiple=True, value=list(selected),
                        label=t("descendant_levels")).props("outlined dense use-chips").classes("w-full")
    def order_levels():
        ordered = [level for level in LEVELS[1:] if level in control.value]
        if ordered != control.value:
            control.set_value(ordered)
    control.on_value_change(order_levels)
    return control


def field_error(control, message):
    control.props["error-message"] = message
    control.props["error"] = True
    control.update()
    control.run_method("focus")


def space_editor(browser,mode,node):
    create = mode=="create"
    edit = mode=="edit"
    original = node if edit else {}
    settings = original.get("site_settings") or {}
    site_form = create or original.get("space_type")=="site"
    kind = "site" if create else node["space_type"] if edit else node["levels"][node["levels"].index(node["space_type"])+1]
    fields = {}
    key = str(uuid4())
    with ui.dialog() as dialog, ui.card().props("data-space-editor").classes("w-full max-w-2xl max-h-[90vh] overflow-auto"):
        ui.label(t("edit_type" if edit else "add_type",kind=t(kind))).classes("text-xl font-semibold")
        if create:
            ui.badge(t("draft"), color="amber-9")
        if node:
            ui.label(node["full_address"]).props("dir=ltr").classes("text-primary font-mono")
        if create:
            role = option(browser,"creating-roles","creating_role")
            new = ui.switch(t("new_hierarchy"),value=True)
            with ui.column().classes("w-full gap-2").bind_visibility_from(new,"value"):
                hierarchy_code = text_field("hierarchy_code",technical=True)
                hierarchy_name = text_field("hierarchy_name")
                levels = level_selector([])
            existing = option(browser,"hierarchies","hierarchy")
            existing.bind_visibility_from(new,"value",backward=lambda v:not v)
        with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-3"):
            fields["name"] = text_field("name",original.get("name"))
            fields["code"] = text_field("code",original.get("code"),technical=True)
            fields["security_level_id"] = option(browser,"security","security",
                node["security_level_id"] if node else None,node.get("security_name") if node else None,
                site=node["site_id"] if node else None)
            fields["storage_order"] = number_field("storage_order",original.get("storage_order",1))
            fields["description"] = text_field("description",original.get("description"))
            fields["deactivated"] = ui.switch(t("inactive"),value=original.get("deactivated",False))
            fields["deactivation_reason"] = text_field("deactivation_reason",original.get("deactivation_reason"))
            fields["deactivation_reason"].bind_visibility_from(fields["deactivated"],"value")
        if site_form:
            ui.separator()
            ui.label(t("site_settings")).classes("font-semibold")
            with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-3"):
                fields["address"] = text_field("address",settings.get("address"))
                fields["telephone"] = text_field("telephone",settings.get("telephone"),technical=True)
                fields["contact_user_id"] = option(browser,"contacts","contact",settings.get("contact_user_id"),
                                                   original.get("contact_name"),site=original.get("id"))
                fields["box_usage"] = ui.select({v:t(v) for v in ("required","optional","not_used")},
                    value=settings.get("box_usage"),label=t("box_usage")).props("outlined dense").classes("w-full")
                defaults = {"box_limit":4,"terminal_limit":None,"loan_days":4,"overdue_reminder_days":1,"escalation_days":7}
                for field, default in defaults.items():
                    fields[field] = number_field(field,settings.get(field,default))
                fields["reminder_days_before"] = text_field("reminder_days_before",
                    ", ".join(map(str,settings.get("reminder_days_before",[3,1,0]))),technical=True)
        feedback = ui.label().classes("text-negative")

        async def save():
            values = {field:control.value for field,control in fields.items()}
            if create:
                required_inputs = [role, hierarchy_code, hierarchy_name] if new.value else [role,existing]
                for control in required_inputs:
                    if control.value is None or not str(control.value).strip():
                        field_error(control, t("value_required"))
                        return
                    control.props.pop("error",None)
            required = ["name","code","security_level_id","storage_order"]
            if values["deactivated"]:
                required.append("deactivation_reason")
            if site_form:
                required += ["address","telephone","contact_user_id","box_usage","box_limit",
                             "loan_days","overdue_reminder_days","escalation_days"]
            for field in required:
                if values[field] is None or str(values[field]).strip()=="":
                    field_error(fields[field], t("value_required"))
                    return
                fields[field].props.pop("error",None)
            code_fields = [fields["code"]]
            if create and new.value:
                code_fields.append(hierarchy_code)
            for control in code_fields:
                if "/" in control.value:
                    field_error(control, t("invalid_code"))
                    return
            for control in fields.values():
                if isinstance(control, ui.number) and control.value is not None and (
                    control.value < 1 or not float(control.value).is_integer()
                ):
                    field_error(control, t("positive_number"))
                    return
            if not values["deactivated"]:
                values["deactivation_reason"] = None
            if site_form:
                try:
                    reminders = values["reminder_days_before"].strip()
                    values["reminder_days_before"] = [int(v.strip()) for v in reminders.replace("،",",").split(",")] if reminders else []
                    if any(v < 0 for v in values["reminder_days_before"]):
                        raise ValueError()
                except ValueError:
                    feedback.set_text(t("invalid_reminders"))
                    fields["reminder_days_before"].run_method("focus")
                    return
            headers = {"Idempotency-Key":key}
            if create:
                values["creating_role_id"] = role.value
                if new.value:
                    values["hierarchy"] = {"code":hierarchy_code.value,"name":hierarchy_name.value,
                                           "levels":["site",*[v for v in LEVELS[1:] if v in levels.value]]}
                else:
                    values["hierarchy_id"] = existing.value
                path = BASE+"/sites"
            else:
                headers["If-Match"] = str(node["version"])
                path = f"{BASE}/nodes/{node['id']}"
                if mode=="add":
                    path += "/children"
                elif site_form:
                    values["site_settings"] = {k:values.pop(k) for k in ("address","telephone","contact_user_id","box_usage",
                        "box_limit","terminal_limit","loan_days","reminder_days_before","overdue_reminder_days","escalation_days")}
            if edit and site_form:
                changed = [(field,settings[field],values["site_settings"][field]) for field in
                           ("box_usage","box_limit","terminal_limit") if settings[field]!=values["site_settings"][field]]
                if changed:
                    with ui.dialog() as review, ui.card():
                        ui.label(t("review_capacity")).classes("font-semibold")
                        for field,before,after in changed:
                            a = t(before) if field=="box_usage" else str(before) if before is not None else t("unknown")
                            b = t(after) if field=="box_usage" else str(after) if after is not None else t("unknown")
                            ui.label(t("setting_change",field=t(field),old=a,new=b))
                        with ui.row():
                            ui.button(render_message("common.action.cancel"),on_click=lambda:review.submit(False)).props("flat")
                            ui.button(render_message("common.action.save"),on_click=lambda:review.submit(True))
                    if not await review:
                        return
            save_button.disable()
            try:
                result = await browser.api.request("PUT" if edit else "POST",path,headers=headers,json=values)
            except ApiError as error:
                message = browser.error_text(error)
                field = error.detail.get("field") if isinstance(error.detail,dict) else None
                control = hierarchy_code if create and field=="hierarchy_code" else fields.get(field)
                if control is not None:
                    field_error(control, message)
                feedback.set_text(message)
                save_button.enable()
                return
            dialog.close()
            if mode=="add":
                browser.expanded.add(node["id"])
            await browser.refreshed(result["id"],saved_parent=result["parent_id"],locate=True)
        with ui.row().classes("w-full justify-end"):
            ui.button(render_message("common.action.cancel"),on_click=dialog.close).props("flat")
            save_button = ui.button(render_message("common.action.save"),icon="save",on_click=save)
    dialog.open()


async def space_wizard(browser,node):
    path = f"{BASE}/sites/{node['id']}/wizard"
    try:
        info = await browser.api.request("GET",path)
    except ApiError as error:
        if browser.active():
            ui.notify(t("wizard_has_children") if error.status_code==409 else browser.error_text(error),color="warning")
        return
    if not browser.active():
        return
    if not info["levels"]:
        ui.notify(t("no_levels"),color="info")
        return
    headers = {"If-Match":str(info["site"]["version"])}
    key = str(uuid4())
    with ui.dialog() as dialog, ui.card().classes("w-full max-w-2xl max-h-[90vh] overflow-auto"):
        ui.label(t("wizard")).classes("text-xl font-semibold")
        ui.label(node["full_address"]).props("dir=ltr").classes("font-mono")
        with ui.column().classes("w-full") as first:
            ui.label(t("configure")).classes("font-semibold")
            counts = {}
            parent = "site"
            for level in info["levels"]:
                counts[level] = number_field(level,1,label=t("per_parent",child=t(level),parent=t(parent)))
                parent = level
            security = option(browser,"security","security",node["security_level_id"],node["security_name"],site=node["id"])
            total_label = ui.label()
            def total():
                count = 1
                amount = 0
                for field in counts.values():
                    count *= max(0,int(field.value or 0))
                    amount += count
                total_label.set_text(t("total_spaces",number=amount))
            for field in counts.values():
                field.on_value_change(total)
            total()
        review = ui.column().props("data-space-wizard-review").classes("w-full")
        review.set_visibility(False)
        feedback = ui.label().classes("text-negative")
        payload = {}
        preview_request = None
        async def preview(page=0):
            nonlocal payload, preview_request
            request = preview_request = object()
            payload = {"children_per_parent":{level:field.value for level,field in counts.items()},
                       "hierarchy_version":info["hierarchy_version"],"security_level_id":security.value}
            if any(not value or int(value)!=value or value<1 for value in payload["children_per_parent"].values()):
                feedback.set_text(t("positive_counts"))
                return
            payload["children_per_parent"] = {k:int(v) for k,v in payload["children_per_parent"].items()}
            try:
                plan = await browser.api.request("POST",path+"/preview",json=payload,headers=headers,
                                                 params={"offset":page*PAGE_SIZE,"limit":PAGE_SIZE},_cancellable_read=True)
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            if not browser.active() or not dialog.value or request is not preview_request:
                return
            review.clear()
            with review:
                ui.label(t("review")).classes("font-semibold")
                parent = "site"
                for level in info["levels"]:
                    ui.label(t("per_parent",child=t(level),parent=t(parent))+" · "+str(plan["children_per_parent"][level]))
                    ui.label(t("type_total",kind=t(level),number=plan["totals"][level])).classes("text-sm text-slate-600")
                    parent = level
                ui.label(t("total_spaces",number=plan["total"])).classes("font-semibold")
                ui.label(t("capacity",value=plan["aggregation_capacity"] if plan["aggregation_capacity"] is not None else t("unknown")))
                ui.label(t("box_usage")+" · "+t(plan["settings"]["box_usage"]))
                ui.label(t("box_limit")+" · "+str(plan["settings"]["box_limit"]))
                ui.label(t("security")+ " · " + str(security.options.get(security.value,security.value)))
                for address in plan["example_addresses"]:
                    ui.label(address).props("dir=ltr").classes("font-mono")
                ui.separator()
                ui.label(t("proposed_addresses")).classes("font-semibold")
                with ui.column().props("tabindex=0").classes("w-full max-h-40 overflow-auto flex-nowrap gap-1"):
                    for address in plan["addresses"]:
                        ui.label(address).props("dir=ltr").classes("font-mono")
                browser.pager(page, plan["has_more"], preview)
            show_review(True)
        def show_review(on):
            nonlocal preview_request
            if not on:
                preview_request = None
            feedback.set_text("")
            first.set_visibility(not on)
            review.set_visibility(on)
            next_button.set_visibility(not on)
            back_button.set_visibility(on)
            confirm_button.set_visibility(on)
        async def confirm():
            confirm_button.disable()
            try:
                result = await browser.api.request("POST",path+"/confirm",json=payload,headers={**headers,"Idempotency-Key":key})
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                confirm_button.enable()
                return
            dialog.close()
            if browser.active():
                ui.notify(t("spaces_created",number=result["created"]),color="positive")
                browser.expanded.add(node["id"])
                await browser.refreshed(node["id"])
        with ui.row().classes("w-full justify-end"):
            ui.button(render_message("common.action.cancel"),on_click=dialog.close).props("flat")
            back_button = ui.button(t("previous"),on_click=partial(show_review,False)).props("flat")
            next_button = ui.button(t("review"),on_click=partial(preview,0))
            confirm_button = ui.button(t("generate"),on_click=confirm)
        show_review(False)
    dialog.open()


async def site_grants(browser,node):
    path = f"{BASE}/sites/{node['id']}/grants"
    with ui.dialog() as dialog, ui.card().classes("w-full max-w-xl max-h-[90vh] overflow-auto"):
        ui.label(t("permissions")).classes("text-lg font-semibold")
        ui.label(node["full_address"]).props("dir=ltr")
        role = option(browser,"roles","role",site=node["id"])
        keys = {p:f"privilege.{p}.name" for p in PERMISSIONS}
        choices = {p:render_message(key) for p,key in keys.items()}
        permission = ui.select(choices,label=t("permission")).props("outlined dense").classes("w-full")
        feedback = ui.label().classes("text-negative")
        rows = ui.column().classes("w-full")
        async def change(method,who,code):
            if not who or not code:
                feedback.set_text(t("value_required"))
                return
            try:
                await browser.api.request(method,f"{path}/{who}/{code}")
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            await load(0)
        async def load(page):
            try:
                result = await browser.api.request("GET",path,params={"offset":page*PAGE_SIZE,"limit":PAGE_SIZE})
            except ApiError as error:
                dialog.close()
                if browser.active():
                    ui.notify(browser.error_text(error),color="negative")
                    await browser.refreshed()
                return
            if not browser.active() or not dialog.value:
                return
            rows.clear()
            with rows:
                for entry in result["items"]:
                    with ui.row().classes("w-full items-center"):
                        ui.label(entry["role_name"]).classes("font-semibold")
                        ui.label(choices[entry["permission_code"]])
                        ui.button(t("revoke"), on_click=partial(change,"DELETE",entry["role_id"],entry["permission_code"])).props("flat dense")
                browser.pager(page,result["has_more"],load)
        async def grant():
            await change("PUT",role.value,permission.value)
        with ui.row():
            ui.button(t("grant"),on_click=grant)
            ui.button(t("close"),on_click=dialog.close).props("flat")
    dialog.open()
    await load(0)


def hierarchy_editor(browser,node):
    path = f"{BASE}/sites/{node['id']}/hierarchy"
    headers = {"If-Match":str(node["hierarchy_version"])}
    with ui.dialog() as dialog, ui.card().classes("w-full max-w-xl"):
        ui.label(t("edit_hierarchy")).classes("font-semibold text-xl")
        code = text_field("hierarchy_code",node["hierarchy_code"],True)
        name = text_field("hierarchy_name",node["hierarchy_name"])
        levels = level_selector(node["levels"][1:])
        inactive = ui.switch(t("inactive"),value=node["hierarchy_deactivated"])
        reason = text_field("deactivation_reason",node["hierarchy_reason"])
        reason.bind_visibility_from(inactive,"value")
        feedback = ui.label()
        def values():
            return {"code":code.value,"name":name.value,"deactivated":inactive.value,
                    "deactivation_reason":reason.value or None,"levels":["site",*[l for l in LEVELS[1:] if l in levels.value]]}
        reviewed = None
        async def preview():
            nonlocal reviewed
            proposed = values()
            for control in (code, name):
                if not control.value or not control.value.strip():
                    field_error(control, t("value_required"))
                    return
                control.props.pop("error", None)
            if "/" in code.value:
                field_error(code, t("invalid_code"))
                return
            if inactive.value and not (reason.value or "").strip():
                field_error(reason, t("value_required"))
                return
            try:
                effects = await browser.api.request("POST",path+"/preview",json=proposed,headers=headers,_cancellable_read=True)
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            reviewed = proposed if effects["can_save"] else None
            feedback.set_text(t("template_effect",sites=effects["sites"],spaces=effects["descendants"]) if reviewed else t("template_conflict"))
            save_button.set_enabled(reviewed is not None and reviewed == values())
        async def save():
            if reviewed is None or reviewed!=values():
                await preview()
                return
            try:
                await browser.api.request("PUT",path,json=reviewed,headers=headers)
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            dialog.close()
            await browser.refreshed(node["id"])
        with ui.row():
            ui.button(render_message("common.action.cancel"),on_click=dialog.close).props("flat")
            ui.button(t("review"),on_click=preview)
            save_button = ui.button(render_message("common.action.save"),on_click=save)
            save_button.disable()
        for field in (code,name,levels,inactive,reason):
            field.on_value_change(lambda:save_button.disable())
    dialog.open()
