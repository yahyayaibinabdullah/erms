"""Edit physical spaces, build a Site, and manage Site permissions."""
from copy import deepcopy
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .entity_translation_editor import entity_translation_editor
from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .physical_space_context import dialog_title, space_identity
from .physical_space_browser import BASE, PAGE_SIZE
from .physical_space_levels import LEVELS, level_heading, show_level_icons, terminal_limit_key
from .physical_space_messages import space_text as t
from .relationship_select_styles import style_relationship_chip_select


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
    show_level_icons(control)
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


async def space_editor(browser,mode,node):
    create = mode=="create"
    edit = mode=="edit"
    original = node if edit else {}
    settings = original.get("site_settings") or {}
    site_form = create or original.get("space_type")=="site"
    kind = "site" if create else node["space_type"] if edit else node["levels"][node["levels"].index(node["space_type"])+1]
    fields = {}
    required = ["name", "code", "security_level_id", "storage_order"]
    if create:
        required.insert(0, "creating_role_id")
    else:
        required.append("deactivation_reason")
    if site_form:
        required.extend(("address", "telephone", "contact_user_id", "box_usage", "box_limit",
                         "loan_days", "overdue_reminder_days", "escalation_days"))
    key = str(uuid4())
    with ui.dialog() as dialog, ui.card().props("data-space-editor").classes("w-full max-w-2xl max-h-[90vh] overflow-auto"):
        level_heading(kind, t("edit_type" if edit else "add_type",kind=t(kind)), "text-xl")
        if create:
            ui.badge(t("draft"), color="amber-9")
        if node:
            space_identity(node)
        ui.label(render_message("webui.open_editor.label.required_fields_73ed8b5b")).classes("text-xs text-slate-500")
        if create:
            fields["creating_role_id"] = option(browser,"creating-roles","creating_role")
        with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-3"):
            fields["name"] = text_field("name",original.get("name"))
            fields["code"] = text_field("code",original.get("code"),technical=True)
            fields["security_level_id"] = option(browser,"security","security",
                node["security_level_id"] if node else None,node.get("security_name") if node else None,
                site=node["site_id"] if node else None)
            fields["storage_order"] = number_field("storage_order",original.get("storage_order",1))
            fields["description"] = text_field("description",original.get("description"))
            if not create:
                fields["deactivated"] = ui.switch(t("inactive"),value=original.get("deactivated",False))
                fields["deactivation_reason"] = text_field("deactivation_reason",original.get("deactivation_reason"))
                fields["deactivation_reason"].bind_visibility_from(fields["deactivated"],"value")
        if create:
            levels = level_selector([])
        translations = deepcopy(original.get("translations") or {})
        stage_translations = await entity_translation_editor(
            browser.api, resource="physical-spaces", row=original, fields=("name","description"),
            languages=browser.languages, dialog=dialog, uses_external_reason=False,
            get_external_reason=lambda: None, error_message=browser.error_text,
            show_api_error=lambda error: ui.notify(browser.error_text(error), color="negative"),
            definition_translations=translations,
        )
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

                previous_limit_key = terminal_limit_key(original.get("levels", ()))

                def update_terminal_limit():
                    nonlocal previous_limit_key
                    label_key = terminal_limit_key(levels.value if create else original["levels"])
                    limit = fields["terminal_limit"]
                    if label_key != previous_limit_key:
                        limit.set_value(None)
                        previous_limit_key = label_key
                    if label_key:
                        limit.set_label(t(label_key))
                    limit.set_visibility(label_key is not None)

                update_terminal_limit()
                if create:
                    levels.on_value_change(update_terminal_limit)

                fields["reminder_days_before"] = text_field("reminder_days_before",
                    ", ".join(map(str,settings.get("reminder_days_before",[3,1,0]))),technical=True)
        for field in required:
            control = fields[field]
            control.set_label(render_message("webui.field_input.text.label_29445dc3", label=strip_diagnostic_metadata(control.label)))
            control.props("aria-required=true")
        feedback = ui.label().classes("text-negative")

        async def save():
            values = {field:control.value for field,control in fields.items()
                      if field != "terminal_limit" or control.visible}
            for field in required:
                if field == "deactivation_reason" and not values["deactivated"]:
                    continue
                if values[field] is None or str(values[field]).strip()=="":
                    field_error(fields[field], t("value_required"))
                    return
                fields[field].props.pop("error",None)
            if "/" in values["code"]:
                field_error(fields["code"], t("invalid_code"))
                return
            for field in values:
                control = fields[field]
                if isinstance(control, ui.number) and control.value is not None and (
                    control.value < 1 or not float(control.value).is_integer()
                ):
                    field_error(control, t("positive_number"))
                    return
            if not create and not values["deactivated"]:
                values["deactivation_reason"] = None
            stage_translations()
            if translations != (original.get("translations") or {}):
                values["translations"] = translations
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
                values["levels"] = ["site", *[v for v in LEVELS[1:] if v in levels.value]]
                path = BASE+"/sites"
            else:
                headers["If-Match"] = str(node["version"])
                path = f"{BASE}/nodes/{node['id']}"
                if mode=="add":
                    path += "/children"
                elif site_form:
                    values["site_settings"] = {k:values.pop(k) for k in ("address","telephone","contact_user_id","box_usage",
                        "box_limit","terminal_limit","loan_days","reminder_days_before","overdue_reminder_days","escalation_days") if k in values}
            if edit and site_form:
                changed = [(field,settings[field],values["site_settings"][field]) for field in
                           ("box_usage","box_limit","terminal_limit") if field in values["site_settings"]
                           and settings[field]!=values["site_settings"][field]]
                if changed:
                    with ui.dialog() as review, ui.card():
                        ui.label(t("review_capacity")).classes("font-semibold")
                        for field,before,after in changed:
                            a = t(before) if field=="box_usage" else str(before) if before is not None else t("unknown")
                            b = t(after) if field=="box_usage" else str(after) if after is not None else t("unknown")
                            label = fields[field].label if field=="terminal_limit" else t(field)
                            ui.label(t("setting_change",field=label,old=a,new=b))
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
                control = fields.get(field)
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
        dialog_title(dialog,t("wizard"),"account_tree")
        space_identity(node)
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
                    total_label_key = {"room": "rooms", "bay": "bays", "slot": "slots"}.get(level, level)
                    ui.label(t("type_total",kind=t(total_label_key),number=plan["totals"][level])).classes("text-sm text-slate-600")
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


def hierarchy_editor(browser,node):
    path = f"{BASE}/sites/{node['id']}/hierarchy"
    headers = {"If-Match":str(node["hierarchy_version"])}
    with ui.dialog() as dialog, ui.card().classes("w-full max-w-xl"):
        dialog_title(dialog,t("edit_site_levels"),"schema")
        space_identity(node)
        levels = level_selector(node["levels"][1:])
        previous_limit_key = terminal_limit_key(node["levels"])
        previous_limit = node["site_settings"]["terminal_limit"]
        if previous_limit_key and previous_limit is not None:
            notice = ui.label(t("setting_change", field=t(previous_limit_key), old=str(previous_limit), new=t("unknown")))
            notice.bind_visibility_from(levels, "value", lambda selected: terminal_limit_key(selected) != previous_limit_key)
        feedback = ui.label()
        def values():
            return {"levels":["site",*[level for level in LEVELS[1:] if level in levels.value]]}
        reviewed = None
        async def preview():
            nonlocal reviewed
            proposed = values()
            try:
                effects = await browser.api.request("POST",path+"/preview",json=proposed,headers=headers,_cancellable_read=True)
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            reviewed = proposed if effects["can_save"] else None
            feedback.set_text(t("levels_effect",spaces=effects["descendants"]) if reviewed else t("template_conflict"))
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
        levels.on_value_change(lambda:save_button.disable())
    dialog.open()
