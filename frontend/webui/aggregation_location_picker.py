"""Select the storage space and box for one side of an aggregation's location."""
import asyncio
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_space_levels import LEVELS, level_button, show_level_icons
from .physical_space_messages import space_text as t

BASE = "/api/v1/physical-spaces"
PAGE_SIZE = 25


def placement_control(api, item, side, *, parent=None, security=None, error_text):
    from .physical_location_controls import display_location, parent_location_label

    label = render_message("entity_metadata.field.current_location" if side == "current" else "entity_metadata.field.assigned_location")
    space_id, box_id = (item.get(f"{side}_{part}_id") for part in ("space", "box"))
    address = item.get(f"{side}_address") or item.get(f"{side}_location")
    if space_id in (-2, -3):
        address = "Missing" if space_id == -2 else "Outside registered spaces"
    code = item.get(f"{side}_box_code")
    has_parent = lambda: bool(parent.value if parent is not None else item.get("parent_aggregation_id"))
    with ui.row().classes("w-full items-start flex-nowrap gap-2 rounded-lg border border-slate-200 p-3").props(f"data-placement-side={side}"):
        space = ui.select({space_id: display_location(address) if address else str(space_id)} if space_id is not None else {},
                          value=space_id, label=label).props("borderless dense readonly hide-dropdown-icon hide-bottom-space stack-label").classes("flex-1 min-w-0")
        box = ui.select({box_id: code or str(box_id)} if box_id else {}, value=box_id)
        box.set_visibility(False)

        def summary():
            hint = None
            if box.value:
                position = space.options.get(space.value) if space.value else t("awaiting_placement")
                text = box.options[box.value] + " · " + position
            elif space.value is not None:
                text = space.options[space.value]
            elif has_parent():
                text = display_location(item.get(f"effective_{side}_location")) if space_id is None and not box_id else ""
                hint = parent_location_label(side)
            else:
                text = t("not_recorded")
            space.props["display-value"] = text
            space.props["hint"] = hint
            space.update()

        def apply(space_key, space_label, box_key=None, box_label=None):
            box.set_options({box_key: box_label} if box_key else {}, value=box_key)
            space.set_options({space_key: space_label} if space_key is not None else {}, value=space_key)
            summary()

        def context():
            result = {"side": side}
            if item.get("id"):
                result["aggregation_id"] = item["id"]
            elif security is not None and security.value:
                result["security_level_id"] = security.value
            return result

        async def open_picker():
            parent_id = parent.value if parent is not None else item.get("parent_aggregation_id")
            await choose_placement(api, label, context(), item, parent_id, apply, error_text)

        action = ui.button(t("change_placement"), icon="edit", on_click=open_picker).props(
            f"flat dense no-caps data-location-picker={side}-space")
        action.bind_enabled_from(space, "enabled")
        space.on_value_change(summary)
        box.on_value_change(summary)
        if parent is not None:
            parent.on_value_change(summary)
        summary()

        async def resolve():
            try:
                if box_id and not code:
                    data = await api.request("GET", BASE + "/box-options", params={**context(), "selected_id": box_id, "limit": 1})
                    if data["items"] and (space.value, box.value) == (space_id, box_id):
                        row = data["items"][0]
                        apply(row["space_id"], row["address"], box_id, row["code"])
                elif space_id and space_id > 0 and not address:
                    data = await api.request("GET", BASE + "/placement-options", params={**context(), "selected_id": space_id, "limit": 1})
                    if data["items"] and (space.value, box.value) == (space_id, box_id):
                        apply(space_id, data["items"][0]["address"], box_id, code)
            except ApiError:
                return
        if (box_id and not code) or (space_id and space_id > 0 and not address):
            ui.timer(.01, resolve, once=True)
    return {f"{side}_space_id": space, f"{side}_box_id": box}


def register_in_picker(api, context, first_page, registered, error_text, *, directory=False):
    """Register under a role before placement, or register at a known Site."""
    at_site = bool(first_page["items"])
    before_site = first_page.get("before_site", False)
    scope = "site" if at_site else "role"
    submitted = ""
    request_version = 0
    command_keys = {}

    def show_options(data, page):
        options = {r["id"]: r["code"] + " · " + r["name"] for r in data["items"]}
        single = next(iter(options)) if len(options) == 1 and not page and not data["has_more"] else None
        choices.set_options(options, value=single)
        confirm.set_enabled(single is not None)
        empty.set_visibility(not options)
        search_bar.set_visibility(bool(submitted or page or data["has_more"]))
        pager.clear()
        if page or data["has_more"]:
            with pager:
                ui.button(t("previous"), on_click=partial(load, page-1)).props("flat").set_enabled(page > 0)
                ui.button(t("next"), on_click=partial(load, page+1)).props("flat").set_enabled(data["has_more"])

    async def load(page=0):
        nonlocal request_version
        request_version += 1
        version = request_version
        choices.set_options({}, value=None)
        confirm.disable()
        params = {"q": submitted, "offset": page*PAGE_SIZE, "limit": PAGE_SIZE}
        path = "/setup-options/" + ("creating-roles" if directory else "packing-roles")
        if scope == "site":
            path = "/box-registration-options"
            params.update(context)
        try:
            result = await api.request("GET", BASE + path, params=params)
        except ApiError as err:
            if version == request_version and dialog.value:
                feedback.set_text(error_text(err))
            return
        if version == request_version and dialog.value:
            feedback.set_text("")
            show_options(result, page)

    async def search():
        nonlocal submitted
        submitted = (query.value or "").strip()
        await load()

    async def switch(value):
        nonlocal scope, submitted
        scope, submitted = value, ""
        query.set_value("")
        key = "registering_role" if scope == "role" else "registration_site"
        prompt.set_text(t(key))
        query.set_label(t(key))
        empty.set_text(t("no_locations" if scope == "role" else "no_sites"))
        await load()

    async def register():
        identity = choices.value
        if not dialog.value or not identity or not confirm.enabled:
            return
        confirm.disable()
        form.props("inert")
        cancel.disable()
        dialog.props("persistent")
        path = "/boxes" if scope == "role" else f"/sites/{identity}/boxes"
        reference = (external_reference.value or "").strip()
        payload = {"registering_role_id": identity} if scope == "role" else {}
        if reference:
            payload["external_reference"] = reference
        arguments = {"json": payload} if payload else {}
        try:
            box = await api.request("POST", BASE + path, **arguments,
                headers={"Idempotency-Key": command_keys.setdefault((scope, identity, reference), str(uuid4()))})
        except ApiError as err:
            feedback.set_text(error_text(err))
            form.props(remove="inert")
            cancel.enable()
            confirm.enable()
            dialog.props(remove="persistent")
            return
        dialog.close()
        await registered(box)

    with ui.dialog() as dialog, ui.card().props("data-box-registration").classes("w-[500px] max-w-full gap-3"):
        ui.label(t("register_box_unknown" if directory else "register_box")).classes("text-xl font-semibold")
        with ui.column().classes("w-full") as form:
            if at_site and before_site:
                ui.toggle({"site":t("registration_site"), "role":t("before_site")}, value=scope,
                          on_change=lambda event:switch(event.value)).props("no-caps")
            ui.label(t("box_role_hint") if before_site else t("registration_hint")).classes("text-sm text-slate-600")
            key = "registration_site" if at_site else "registering_role"
            with ui.row().classes("w-full items-center", remove="row") as search_bar:
                query = ui.input(t(key)).props("outlined clearable").classes("flex-1 min-w-0")
                query.on("keydown.enter", search)
                ui.button(t("find_location"), icon="search", on_click=search).props("outline no-caps")
            prompt = ui.label(t(key)).classes("font-semibold")
            choices = ui.radio({}).classes("w-full").props("data-registration-sites")
            empty = ui.label(t("no_sites" if at_site else "no_locations"))
            pager = ui.row()
            external_reference = ui.input(t("external_reference")).props(
                'outlined clearable data-box-reference-input input-style="unicode-bidi:plaintext"').classes("w-full")
        feedback = ui.label().props("role=status").classes("text-negative")
        with ui.row().classes("detail-action-row w-full justify-end", remove="row"):
            cancel = ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat")
            confirm = ui.button(t("register_box_unknown" if directory else "register_box"), icon="add_box", on_click=register)
            choices.on_value_change(lambda: confirm.set_enabled(choices.value is not None))
            confirm.disable()
        if at_site:
            show_options(first_page, 0)
        else:
            empty.set_visibility(False)
            search_bar.set_visibility(False)
            ui.timer(0, load, once=True)
    dialog.open()


async def choose_placement(api, label, context, original, parent_id, apply, error_text):
    from .physical_location_controls import box_placement_dialog, display_location, parent_location_label

    side = context["side"]
    path = []
    state = dict(mode="space", q="", kind=None, site="", open=True, version=0)
    registration_sites = None
    new_box = None

    def select(*values):
        apply(*values)
        dialog.close()

    async def descend(row):
        path.append(row)
        state.update(q="", kind=None, site="")
        query.set_value("")
        kind.set_value(None)
        site_filter.set_value("")
        await load()

    async def up(index):
        del path[index:]
        await load()

    async def switch(value):
        nonlocal registration_sites
        state.update(mode=value, q="", kind=None, site="")
        path.clear()
        query.set_value("")
        site_filter.set_value("")
        kind.set_value(None)
        register_action.set_visibility(False)
        registration_feedback.set_text("")
        registration_sites = None
        if value == "box":
            sites_request = asyncio.create_task(api.request(
                "GET", BASE + "/box-registration-options", params={**context, "limit": PAGE_SIZE}))
            try:
                await load()
            finally:
                try:
                    data = await sites_request
                except ApiError as err:
                    if state["open"] and state["mode"] == "box":
                        registration_feedback.set_text(error_text(err))
                else:
                    if state["open"] and state["mode"] == "box":
                        registration_sites = data
                        register_action.set_visibility(bool(data["items"] or data.get("before_site")))
        else:
            await load()

    async def select_registered():
        if not state["open"]:
            return
        try:
            rows = await api.request("GET", BASE + "/box-options",
                params={**context, "selected_id": new_box["id"], "limit": 1})
        except ApiError as err:
            feedback.set_text(error_text(err))
            return
        if rows["items"] and not rows["items"][0]["restriction"]:
            row = rows["items"][0]
            select(row["space_id"], row["address"], row["id"], row["code"])
        else:
            await load()

    def assign_home():
        with panel:
            box_placement_dialog(api, new_box, error_text, select_registered, assigned_only=True)

    async def registered(box):
        nonlocal new_box
        new_box = box
        query.set_value(box["code"])
        state["q"] = box["code"]
        if side == "assigned":
            await load()
        else:
            await select_registered()

    async def search():
        state.update(q=(query.value or "").strip(), site=(site_filter.value or "").strip(), kind=kind.value)
        path.clear()
        await load()

    async def load(page=0):
        state["version"] += 1
        revision = state["version"]
        leaf = path[-1] if path and path[-1]["is_terminal"] else None
        boxes = leaf is not None or state["mode"] == "box"
        filters.set_visibility(state["mode"] == "space")
        query.set_label(t("search_box_address" if state["mode"] == "box" else "search_space_address"))
        params = {**context, "q": state["q"], "offset": page * PAGE_SIZE, "limit": PAGE_SIZE}
        if leaf:
            params["space_id"] = leaf["id"]
        elif not boxes:
            params.update(browse=not (state["q"] or state["kind"] or state["site"]), site_code=state["site"])
            if path:
                params["parent_id"] = path[-1]["id"]
            if state["kind"]:
                params["kind"] = state["kind"]
        results.clear()
        crumbs.clear()
        crumbs.set_visibility(bool(path))
        with crumbs:
            if path:
                ui.button(t("sites"), on_click=partial(up, 0)).props("flat dense no-caps")
            for index, node in enumerate(path, 1):
                level_button(node["space_type"], node["code"], partial(up, index), address=True)
        try:
            data = {"items": [], "has_more": False} if leaf and leaf["box_usage"] == "not_used" else await api.request(
                "GET", BASE + ("/box-options" if boxes else "/placement-options"), params=params)
        except ApiError as err:
            if state["open"] and revision == state["version"]:
                feedback.set_text(error_text(err))
            return
        if not state["open"] or revision != state["version"]:
            return
        feedback.set_text("")
        with results:
            if leaf:
                ui.label(leaf["address"]).props("dir=ltr").classes("font-semibold")
                same = leaf["id"] == original.get(f"{side}_space_id") and not original.get(f"{side}_box_id")
                returning = side == "current" and leaf["id"] == original.get("assigned_space_id") and not original.get("assigned_box_id")
                if leaf["space_type"] != "slot" and leaf["box_usage"] != "required":
                    direct = ui.button(t("direct_storage"), icon="shelves", on_click=partial(select, leaf["id"], leaf["address"])).props("outline no-caps")
                    restriction = ("security_blocked" if leaf["security_blocked"] else "inactive" if not leaf["active"] and not (same or returning)
                                   else "no_capacity" if leaf["available"] == 0 and not leaf["has_claim"] else None)
                    if restriction:
                        direct.disable()
                        ui.label(t(restriction))
                elif not data["items"]:
                    ui.label(t(("slot_reserved" if side == "current" and leaf["available"] == 0 else "slot_requires_box")
                               if leaf["space_type"] == "slot" else "choose_container"))
            for row in data["items"]:
                if boxes:
                    with ui.button(on_click=partial(select, row["space_id"], row["address"], row["id"], row["code"])).props(
                        "flat no-caps align=start").classes("w-full rounded-lg border border-slate-200") as button:
                        with ui.grid(columns="auto minmax(0, 1fr)").classes("items-center gap-3 text-start p-1"):
                            ui.icon("inventory_2",size="22px")
                            with ui.column().classes("gap-0"):
                                ui.label(row["code"]).props("dir=ltr").classes("font-semibold")
                                ui.label(row["address"] or t("awaiting_placement" if side == "current" else "no_box_home")).props("dir=auto")
                                if row["restriction"] and row["restriction"] != "no_box_home":
                                    ui.label(t(row["restriction"])).classes("text-sm")
                                elif not row["restriction"] and row["remaining"] is not None:
                                    ui.label(t("available") + " · " + str(row["remaining"])).classes("text-sm")
                    button.props["aria-label"] = row["code"]
                    button.set_enabled(not row["restriction"])
                    if row["restriction"] == "no_box_home" and new_box and row["id"] == new_box["id"]:
                        ui.button(t("assign_box_home"), on_click=assign_home).props("outline no-caps")
                else:
                    level_button(row["space_type"], row["address"] + " · " + row["name"], partial(descend, row), address=True).classes(
                        "w-full justify-start rounded-lg border border-slate-200")
                    if row["is_terminal"]:
                        ui.label(row["ceiling"] + " · " + t("available") + " · " +
                                 (t("unknown") if row["available"] is None else str(row["available"]))).classes("text-sm")
            if not data["items"] and not leaf:
                ui.label(t("no_locations"))
            if page or data["has_more"]:
                with ui.row():
                    ui.button(t("previous"), on_click=partial(load, page-1)).set_enabled(page > 0)
                    ui.button(t("next"), on_click=partial(load, page+1)).set_enabled(data["has_more"])

    with ui.dialog() as dialog, ui.card().props("data-location-search").classes("w-[640px] max-w-full gap-3") as panel:
        ui.label(label).classes("text-xl font-semibold")
        async def change_mode(event):
            await switch(event.value)
        ui.toggle({"space": t("by_space"), "box": t("by_box")}, value="space", on_change=change_mode).props("no-caps")
        query = ui.input(t("find_location")).props("outlined clearable").classes("w-full")
        query.on("keydown.enter", search)
        with ui.expansion(t("picker_filters"), icon="filter_list").classes("w-full") as filters:
            site_filter = ui.input(t("site_code")).props('outlined clearable input-style="direction:ltr"').classes("w-full")
            kind = ui.select({k:t(k) for k in LEVELS}, label=t("types")).props("outlined clearable").classes("w-full")
            show_level_icons(kind)
        with ui.row().classes("detail-action-row w-full items-center gap-2", remove="row"):
            ui.button(t("find_location"), icon="search", on_click=search).props("outline no-caps")
            register_action = ui.button(t("register_box"), icon="add_box", on_click=lambda:
                register_in_picker(api, context, registration_sites, registered, error_text)).props("outline no-caps data-register-box")
            register_action.set_visibility(False)
        registration_feedback = ui.label().classes("text-negative").props("role=status")
        registration_feedback.bind_visibility_from(registration_feedback,"text",backward=bool)
        feedback = ui.label().classes("text-negative").props("role=status")
        feedback.bind_visibility_from(feedback,"text",backward=bool)
        crumbs = ui.row().classes("items-center gap-1")
        results = ui.column().classes("w-full")
        ui.separator()
        with ui.expansion(t("other_locations")).props(
                'dense dense-toggle switch-toggle-side expand-icon=arrow_right expanded-icon=arrow_drop_down '
                'expand-icon-class="text-primary rtl:-scale-x-100" header-class="text-primary text-weight-bold" '
                'data-other-locations').classes("w-full") as other:
            with ui.column().classes("w-full gap-2"):
                def choice(title, hint, icon, on_click, *, show_address=False):
                    with ui.card().props("flat bordered").classes("w-full rounded-lg p-0 overflow-hidden"), ui.button(
                            on_click=on_click).props("flat no-caps align=start").classes("w-full") as button:
                        with ui.grid(columns="auto minmax(0, 1fr) auto").classes("w-full items-center gap-3 py-2 text-start"):
                            ui.icon(icon, size="21px").classes("text-primary rtl:-scale-x-100").props("aria-hidden=true")
                            with ui.column().classes("gap-1"):
                                ui.label(title).classes("font-semibold text-slate-800")
                                ui.label(hint).classes("text-sm font-normal text-slate-600")
                                address = None
                                if show_address:
                                    address = ui.label().props("dir=auto").classes("text-sm font-normal text-slate-600")
                                    address.bind_visibility_from(address, "text", backward=bool)
                            ui.icon("north_east", size="18px").classes("text-primary rtl:-scale-x-100").props("aria-hidden=true")
                    button.props["aria-label"] = title
                    return address
                inherited_address = choice(parent_location_label(side) if parent_id else t("clear_location"),
                    t("inherit_hint" if parent_id else "clear_location_hint"),
                    "subdirectory_arrow_right" if parent_id else "location_off", partial(select, None, None),
                    show_address=bool(parent_id))
                choice(t("mark_missing"), t("missing_reason_hint"), "help_outline", partial(select, -2, t("missing")))
        if parent_id:
            if (parent_id == original.get("parent_aggregation_id") and original.get(f"{side}_space_id") is None
                    and original.get(f"{side}_box_id") is None and original.get(f"effective_{side}_location")):
                inherited_address.set_text(display_location(original[f"effective_{side}_location"]))

            async def parent_address(event):
                if not event.value or inherited_address.text:
                    return
                try:
                    ancestor = await api.get("aggregations", parent_id)
                except ApiError:
                    return
                address = display_location(ancestor.get(f"effective_{side}_location"))
                if state["open"]:
                    inherited_address.set_text(address)
            other.on_value_change(parent_address)
        ui.separator()
        ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat").classes("self-end")
    dialog.on("hide", lambda: state.update(open=False))
    dialog.open()
    await load()
