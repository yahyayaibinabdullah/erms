"""Select the storage space and box for one side of an aggregation's location."""

import asyncio
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from . import physical_location_views as view
from .i18n_catalogue import render_message
from .physical_space_levels import LEVELS, show_level_icons
from .physical_space_messages import space_text as t

BASE = "/api/v1/physical-spaces"
PAGE_SIZE = 25


def placement_control(api, item, side, *, parent=None, security=None, error_text, fields=None,
                      destinations=None):
    from .physical_location_controls import display_location, parent_location_label

    label = render_message(
        "entity_metadata.field.current_location"
        if side == "current"
        else "entity_metadata.field.assigned_location"
    )
    space_id, box_id = (item.get(f"{side}_{part}_id") for part in ("space", "box"))
    address = item.get(f"{side}_address") or item.get(f"{side}_location")
    if space_id in (-2, -3):
        address = "Missing" if space_id == -2 else "Outside registered spaces"
    code = item.get(f"{side}_box_code")
    has_parent = lambda: bool(parent.value if parent is not None else item.get("parent_aggregation_id"))
    frame = ui.column().classes("w-full shrink-0 gap-0 rounded-lg border border-slate-200 overflow-hidden")
    frame.props(f"data-placement-side={side}")
    with frame, view.action_row().classes("w-full items-start flex-nowrap gap-2 px-3 py-2") as heading:
        space = (
            ui.select(
                (
                    {space_id: display_location(address) if address else str(space_id)}
                    if space_id is not None
                    else {}
                ),
                value=space_id,
                label=label,
            )
            .props("borderless dense readonly hide-dropdown-icon hide-bottom-space stack-label")
            .classes("flex-1 min-w-0")
        )
        box = ui.select({box_id: code or str(box_id)} if box_id else {}, value=box_id)
        box.set_visibility(False)
        if destinations is not None:
            space.set_visibility(False)
            icon = ui.icon("place" if side == "current" else "home", color="primary", size="21px").classes("self-center")
            if side == "current" and box_id and space_id is None:
                with ui.column().classes("self-center") as original_picture:
                    view.packing_picture(1, "48px")
            else:
                original_picture = None
            details = ui.column().classes("flex-1 self-center min-w-0 gap-0 font-semibold")

        def summary():
            hint = None
            if box.value:
                position = space.options.get(space.value) if space.value else t("awaiting_placement")
                text = box.options[box.value] + " · " + position
            elif space.value is not None:
                text = space.options[space.value]
            elif has_parent():
                text = (
                    display_location(item.get(f"effective_{side}_location"))
                    if space_id is None and not box_id
                    else ""
                )
                hint = parent_location_label(side)
            else:
                text = t("not_recorded")
            space.props["display-value"] = text
            space.props["hint"] = hint
            space.update()
            if destinations is not None:
                moving = side == "current" and (space.value or 0) > 0 and space.value != space_id
                destination = destinations.get(side, {})
                packing = (side == "current" and space.value is None and box.value != box_id
                           and box.value is not None and box.value == destination.get("box_id"))
                details.clear()
                if side == "current":
                    route.clear()
                    route.set_visibility(bool(packing))
                    show_original = original_picture is not None and box.value == box_id and space.value is None
                    if original_picture is not None:
                        original_picture.set_visibility(show_original)
                    icon.set_visibility(not packing and not show_original)
                    icon.set_name("swap_horiz" if moving else "place")
                    action.props["icon"] = "inventory_2" if packing else "edit"
                    action.set_text(t("loc_change_box" if packing else "change_placement"))
                    heading.classes(add="bg-sky-50" if packing else "", remove="" if packing else "bg-sky-50")
                    if packing:
                        from .aggregation_child_selector import packing_transfer

                        with details:
                            ui.label(label).classes("text-xs text-slate-600")
                        with route:
                            packing_transfer(item, destination)
                        return
                with details:
                    ui.label(t("move_to") if moving else label).classes("text-xs text-slate-600")
                    if box.value:
                        view.location_line(box.options[box.value], space.options.get(space.value) or "Awaiting box placement")
                    elif (space.value or 0) > 0:
                        target = destinations.get(side, {})
                        name = target.get("name") if target.get("id") == space.value else None
                        view.location_line(name, text)
                    elif text:
                        ui.label(text).props("dir=auto").classes("break-words")
                    if hint:
                        ui.label(hint).classes(view.MUTED)

        def apply(space_key, space_label, box_key=None, box_label=None, node=None, *, packing=None):
            target = "current" if packing else side
            if destinations is not None:
                destinations[target] = dict(id=space_key, name=box_label or (node or {}).get("name"),
                                         space_type="box" if box_key else (node or {}).get("space_type"),
                                         address=space_label)
                if target == "current" and box_key and space_key is None:
                    destinations[target].update(address="Awaiting box placement", box_id=box_key,
                                                packed=(packing or {}).get("packed"),
                                                box_limit=(packing or {}).get("box_limit"))
            if target != side:
                fields["current_box_id"].set_options({box_key: box_label}, value=box_key)
                fields["current_space_id"].set_options({space_key: space_label} if space_key else {}, value=space_key)
                return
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
            await choose_placement(
                api, label, context(), item, parent_id, apply, error_text, fields=fields,
                start_by_box=bool(side == "current" and box.value and space.value is None)
            )

        action = ui.button(t("change_placement"), icon="edit", on_click=open_picker).props(
            f"flat dense no-caps data-location-picker={side}-space"
        )
        action.bind_enabled_from(space, "enabled")
        if destinations is not None:
            action.classes("self-center")
            if side == "current":
                with frame:
                    route = ui.column().classes("w-full gap-0").props("data-packing-route")
        space.on_value_change(summary)
        box.on_value_change(summary)
        if parent is not None:
            parent.on_value_change(summary)
        summary()

        async def resolve():
            try:
                if box_id and not code:
                    data = await api.request(
                        "GET", BASE + "/box-options", params={**context(), "selected_id": box_id, "limit": 1}
                    )
                    if data["items"] and (space.value, box.value) == (space_id, box_id):
                        row = data["items"][0]
                        apply(row["space_id"], row["address"], box_id, row["code"])
                elif space_id and space_id > 0 and not address:
                    data = await api.request(
                        "GET",
                        BASE + "/placement-options",
                        params={**context(), "selected_id": space_id, "limit": 1},
                    )
                    if data["items"] and (space.value, box.value) == (space_id, box_id):
                        apply(space_id, data["items"][0]["address"], box_id, code)
            except ApiError:
                return

        if (box_id and not code) or (space_id and space_id > 0 and not address):
            ui.timer(0.01, resolve, once=True)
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
                ui.button(t("previous"), on_click=partial(load, page - 1)).props("flat").set_enabled(page > 0)
                ui.button(t("next"), on_click=partial(load, page + 1)).props("flat").set_enabled(data["has_more"])

    async def load(page=0):
        nonlocal request_version
        request_version += 1
        version = request_version
        choices.set_options({}, value=None)
        confirm.disable()
        params = {"q": submitted, "offset": page * PAGE_SIZE, "limit": PAGE_SIZE}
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
            box = await api.request(
                "POST",
                BASE + path,
                **arguments,
                headers={"Idempotency-Key": command_keys.setdefault((scope, identity, reference), str(uuid4()))},
            )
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
                ui.toggle(
                    {"site": t("registration_site"), "role": t("before_site")},
                    value=scope,
                    on_change=lambda event: switch(event.value),
                ).props("no-caps")
            ui.label(t("box_role_hint") if before_site else t("registration_hint")).classes(
                "text-sm text-slate-600"
            )
            key = "registration_site" if at_site else "registering_role"
            with view.action_row().classes("w-full items-center", remove="row") as search_bar:
                query = ui.input(t(key)).props("outlined clearable").classes("flex-1 min-w-0")
                query.on("keydown.enter", search)
                ui.button(t("find_location"), icon="search", on_click=search).props("outline no-caps")
            prompt = ui.label(t(key)).classes("font-semibold")
            choices = ui.radio({}).classes("w-full").props("data-registration-sites")
            empty = ui.label(t("no_sites" if at_site else "no_locations"))
            pager = view.action_row()
            external_reference = (
                ui.input(t("external_reference"))
                .props('outlined clearable data-box-reference-input input-style="unicode-bidi:plaintext"')
                .classes("w-full")
            )
        feedback = ui.label().props("role=status").classes("text-negative")
        with view.action_row().classes("detail-action-row w-full justify-end", remove="row"):
            cancel = ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat")
            confirm = ui.button(
                t("register_box_unknown" if directory else "register_box"), icon="add_box", on_click=register
            )
            choices.on_value_change(lambda: confirm.set_enabled(choices.value is not None))
            confirm.disable()
        if at_site:
            show_options(first_page, 0)
        else:
            empty.set_visibility(False)
            search_bar.set_visibility(False)
            ui.timer(0, load, once=True)
    dialog.open()


async def choose_placement(
    api,
    label,
    context,
    original,
    parent_id,
    apply,
    error_text,
    *,
    fields=None,
    start_by_box=False,
    destination_box=None,
):
    """Keep the choice local until the worker accepts it."""
    from .physical_location_controls import box_placement_dialog, display_location, parent_location_label

    side = context["side"]
    path = []
    state = dict(mode="box" if start_by_box else "space", q="", kind=None, site="", open=True, version=0, selection=None)
    registration_sites = None
    box_target = destination_box is not None
    current = (fields or {}).get("current_space_id")

    def stage(space_id=None, address=None, box_id=None, code=None, *, title=None, node=None):
        state["selection"] = node if box_target else (space_id, address, box_id, code)
        if not box_target and node:
            state["selection"] += (node,)
        summary.clear()
        with summary:
            ui.icon("check_circle", size="22px")
            with ui.column().classes("flex-1 gap-0 min-w-0"):
                ui.label(title or code or address).props("dir=auto").classes("font-bold break-words")
                if address and address != (title or code or address):
                    view.technical(address).classes("text-sm")
            ui.button(icon="close", on_click=reset).props("round flat dense").props["aria-label"] = t("loc_remove")
        summary.set_visibility(True)
        accept.set_visibility(True)
        accept.enable()

    def reset():
        state["selection"] = None
        summary.set_visibility(False)
        accept.set_visibility(state["mode"] != "box")
        accept.disable()

    def use():
        if state["selection"] is None:
            return
        if box_target:
            apply(state["selection"])
        else:
            apply(*state["selection"])
        dialog.close()

    def clear_filters():
        state.update(q="", kind=None, site="")
        query.set_value("")
        kind.set_value(None)
        site_filter.set_value("")

    async def descend(row):
        path.append(row)
        clear_filters()
        filters.set_visibility(False)
        await load()

    async def up(index):
        del path[index:]
        clear_filters()
        await load()

    async def switch(event):
        nonlocal registration_sites
        state.update(mode=event.value)
        path.clear()
        clear_filters()
        filters.set_visibility(False)
        registration_sites = None
        registration_feedback.set_text("")
        await load_mode()

    async def load_mode():
        if state["mode"] != "box":
            await load()
            return
        # Keep the client slot in the UI task so that the fields use the active language.
        pending = asyncio.create_task(registration())
        try:
            await load()
        finally:
            await pending

    async def registration():
        nonlocal registration_sites
        try:
            data = await api.request(
                "GET", BASE + "/box-registration-options", params={**context, "limit": PAGE_SIZE}
            )
        except ApiError as err:
            if state["open"] and state["mode"] == "box":
                with panel:
                    registration_feedback.set_text(error_text(err))
            return
        if state["open"] and state["mode"] == "box":
            registration_sites = data
            register_action.set_visibility(bool(data["items"] or data.get("before_site")))

    async def resolve(box, target_side):
        try:
            resp = await api.request(
                "GET",
                BASE + "/box-options",
                params={**context, "side": target_side, "selected_id": box["id"], "limit": 1},
            )
        except ApiError as err:
            feedback.set_text(error_text(err))
            return
        if not state["open"]:
            return
        row = next(iter(resp["items"]), None)
        if row is None or row["restriction"]:
            feedback.set_text(t(row["restriction"] if row else "no_locations"))
            return
        return row

    async def home_saved(box):
        row = await resolve(box, side)
        if row:
            path.clear()
            clear_filters()
            if state["mode"] == "box":
                query.set_value(row["code"])
                state["q"] = row["code"]
            await load()
            stage(row["space_id"], row["address"], row["id"], row["code"])

    def assign_home(box, destination=None):
        with panel:
            box_placement_dialog(
                api, box, error_text, partial(home_saved, box), assigned_only=True, destination=destination
            )

    async def registered(box):
        reset()
        clear_filters()
        query.set_value(box["code"])
        state["q"] = box["code"]
        await load()

    async def select_box(row):
        """Set the proposed current box. The parent form owns the save."""
        version = state["version"]
        if side == "assigned":
            if current is None or not current.enabled:
                return
            row = await resolve(row, "current")
        if not row or not state["open"] or not dialog.value or version != state["version"]:
            return
        if row.get("blocked_full") or row.get("restriction"):
            feedback.set_text(t(row.get("restriction") or "no_capacity"))
            return
        state["open"] = False
        apply(row["space_id"], row["address"], row["id"], row["code"], packing=row)
        dialog.close()

    def box_card(row, destination=None):
        address = row["address"]
        full = row.get("blocked_full")
        blocked = row["restriction"]
        no_home = blocked == "no_box_home"
        same_box = row.get("already_packed") or row["id"] == original.get("current_box_id")
        style = "w-full gap-3 px-3 py-2 border-t border-slate-200" if state["mode"] == "box" else view.GROUP
        with view.action_row().classes(style + " items-center").props(f'data-box-choice={row["id"]}'):
            if not address:
                view.packing_picture(row.get("packed"))
            else:
                with view.action_row().classes(view.TILE + " w-10 h-10"):
                    ui.icon("inventory_2", size="22px")
            with ui.column().classes("gap-0.5 flex-1 min-w-[125px]"):
                with view.action_row().classes("items-center gap-2"):
                    ui.label(row["code"]).props("dir=ltr").classes("font-bold text-base")
                    if full or (address and row.get("remaining") is not None):
                        badge = t("full") if full else t("available") + " · " + str(row["remaining"])
                        color = "bg-slate-100 text-slate-700" if full else "bg-teal-50 text-teal-800"
                        ui.label(badge).classes("rounded-full px-2 py-0.5 text-xs font-semibold " + color)
                if not address:
                    ui.label(t("loc_no_home" if no_home else "awaiting_placement")).classes(view.MUTED)
                details = [row.get("external_reference"), row.get("site_name") if not address else None]
                if not address and row.get("box_limit") and row.get("packed") is not None:
                    details.append(t("loc_fraction", count=row["packed"], limit=row["box_limit"]))
                if any(details):
                    ui.label(" · ".join(filter(None, details))).props("dir=auto").classes(
                        view.MUTED + " break-all"
                    )
                if address:
                    view.technical(address).classes(view.MUTED)
                if blocked and not no_home:
                    ui.label(t(blocked)).classes("text-sm text-amber-900")
                elif no_home and not full:
                    ui.label(t("loc_only_current")).classes(view.MUTED)
            with view.action_row().classes("items-center gap-2 ms-auto"):
                if no_home and row.get("can_place") and not full:
                    ui.button(
                        t("loc_assign"), icon="place", on_click=partial(assign_home, row, destination)
                    ).props(view.OUTLINE)
                if not address and same_box:
                    ui.label(t("current_box")).classes(view.MUTED + " font-semibold")
                elif (
                    not address
                    and not full
                    and (
                        not blocked
                        or (no_home and current is not None and current.enabled and row.get("can_place"))
                    )
                ):
                    ui.button(t("loc_select_box"), on_click=partial(select_box, row)).props(
                        view.OUTLINE + " data-select-box")
                elif address and not blocked:
                    ui.button(
                        t("loc_select"), on_click=partial(stage, row["space_id"], address, row["id"], row["code"])
                    ).props(view.OUTLINE)

    async def search():
        state.update(q=(query.value or "").strip(), site=(site_filter.value or "").strip(), kind=kind.value)
        path.clear()
        await load()

    def destination_issue(row):
        if not box_target or not row["is_terminal"]:
            return
        if row["box_usage"] == "not_used":
            return "boxes_prohibited"
        kept = row["id"] in (original.get("current_space_id"), original.get("assigned_space_id"))
        if not kept and not row["active"]:
            return "inactive"
        if (
            row["space_type"] == "slot"
            and not kept
            and (row["available"] == 0 or row.get("slot_box") not in (None, original["code"]))
        ):
            return "slot_reserved"

    def render_leaf(leaf, data, waiting):
        if box_target:
            issue = destination_issue(leaf)
            if issue:
                view.note(t(issue), warning=True)
            else:
                stage(address=leaf["address"], title=leaf["name"], node=leaf)
            return
        same = leaf["id"] == original.get(side + "_space_id") and not original.get(side + "_box_id")
        returning = (
            side == "current"
            and leaf["id"] == original.get("assigned_space_id")
            and not original.get("assigned_box_id")
        )
        if leaf["space_type"] != "slot" and leaf["box_usage"] != "required":
            restriction = (
                "security_blocked"
                if leaf["security_blocked"]
                else (
                    "inactive"
                    if not leaf["active"] and not (same or returning)
                    else "no_capacity" if leaf["available"] == 0 and not leaf["has_claim"] else None
                )
            )
            with view.action_row().classes(view.GROUP + " items-center"):
                ui.icon("shelves", size="24px").classes("text-primary")
                with ui.column().classes("gap-0 flex-1"):
                    ui.label(t("direct_storage")).classes("font-bold")
                    ui.label(
                        t(restriction)
                        if restriction
                        else t("available")
                        + " · "
                        + (t("unknown") if leaf["available"] is None else str(leaf["available"]))
                    ).classes(view.MUTED)
                ui.button(
                    t("loc_select"), on_click=partial(stage, leaf["id"], leaf["address"], title=leaf["name"], node=leaf)
                ).props(view.OUTLINE).set_enabled(not restriction)
        elif not data["items"] or waiting:
            view.note(
                t(
                    "loc_reserve"
                    if waiting
                    else (
                        "slot_reserved"
                        if leaf["available"] == 0
                        else "slot_requires_box" if leaf["space_type"] == "slot" else "choose_container"
                    )
                )
            )
            ui.button(t("loc_go_boxes"), icon="inventory_2", on_click=lambda: tabs.set_value("box")).props(
                view.OUTLINE
            )

    async def load(page=0):
        state["version"] += 1
        revision = state["version"]
        leaf = path[-1] if path and path[-1]["is_terminal"] else None
        by_box = state["mode"] == "box"
        boxes = leaf is not None or by_box
        search_mode = not by_box and bool(state["q"] or state["site"] or state["kind"])
        slots = path and path[-1].get("child_type") == "slot"
        size = 4 if boxes else 12 if slots else 6
        filter_button.set_visibility(not by_box)
        query.set_label(t("loc_box_query" if by_box else "search_space_address"))
        query_icon.set_name("qr_code_scanner" if by_box else "search")
        accept.set_visibility(not by_box or state["selection"] is not None)
        box_list.set_visibility(by_box)
        box_rows.clear()
        box_hint.set_visibility(False)
        box_count.set_text("")
        register_action.set_visibility(
            by_box
            and bool(registration_sites and (registration_sites["items"] or registration_sites.get("before_site")))
        )
        params = {**context, "q": state["q"], "offset": page * size, "limit": size}
        empty_slot = bool(leaf and leaf["space_type"] == "slot" and not leaf.get("slot_box") and leaf["available"])
        if leaf:
            params["space_id"] = leaf["id"]
        elif not boxes:
            params.update(browse=not search_mode, site_code=state["site"], include_branches=True)
            if path:
                params["parent_id"] = path[-1]["id"]
            if state["kind"]:
                params["kind"] = state["kind"]
        results.clear()
        feedback.set_text("")
        loading.set_visibility(True)
        waiting = False
        try:
            if leaf and (box_target or leaf["box_usage"] == "not_used" or empty_slot):
                data = {"items": [], "has_more": False}
            else:
                data = await api.request(
                    "GET", BASE + ("/box-options" if boxes else "/placement-options"), params=params
                )
            if (
                empty_slot
                and not box_target
                and side == "assigned"
                and leaf["active"]
                and not leaf["security_blocked"]
            ):
                waiting = True
                data = await api.request(
                    "GET",
                    BASE + "/box-options",
                    params={**context, "without_home": True, "limit": size, "offset": page * size},
                )
        except ApiError as err:
            if state["open"] and revision == state["version"]:
                feedback.set_text(error_text(err))
            return
        finally:
            if state["open"] and revision == state["version"]:
                loading.set_visibility(False)
        if not state["open"] or revision != state["version"]:
            return
        rows = data["items"]
        with results:
            if path:
                view.hero(path[-1], path, up)
            elif search_mode:
                ui.button(t("finder_back"), icon="account_tree", on_click=partial(up, 0)).props(view.FLAT)
            if leaf:
                render_leaf(leaf, data, waiting)
            if by_box:
                box_count.set_text(str(len(rows)) if not page and not data["has_more"] else "")
            if not leaf or rows:
                with view.action_row().classes(view.LINE + " justify-between") as navigation:
                    navigation.set_visibility(not by_box or bool(page or data["has_more"]))
                    if not by_box:
                        heading = (
                            t("loc_unassigned" if waiting else "boxes")
                            if boxes
                            else (
                                t("loc_results")
                                if search_mode
                                else (
                                    view.plural(path[-1]["child_type"])
                                    if path and path[-1].get("child_type")
                                    else t("sites")
                                )
                            )
                        )
                        with view.action_row().classes("gap-2 items-center"):
                            ui.label(heading).classes("font-bold")
                            if not page and not data["has_more"]:
                                ui.label(str(len(rows))).classes(
                                    "rounded-full text-primary bg-blue-50 px-2 font-bold"
                                )
                    if page or data["has_more"]:
                        ui.label(str(page * size + 1) + "–" + str(page * size + len(rows))).props(
                            "dir=ltr"
                        ).classes(view.MUTED)
                        view.pager(page, data["has_more"], load)
                if by_box:
                    with box_rows:
                        for row in rows:
                            box_card(row)
                    box_hint.set_visibility(any(not row["address"] for row in rows))
                elif boxes:
                    for row in rows:
                        box_card(row, leaf if waiting else None)
                else:
                    width = "138px" if slots else "265px"
                    with ui.grid(columns=f"repeat(auto-fill,minmax(min(100%,{width}),1fr))").classes(
                        "w-full gap-2"
                    ):
                        for row in rows:
                            view.node_card(row, descend, search=search_mode, blocked=destination_issue(row))
                if not rows:
                    ui.label(t("no_locations")).classes("w-full text-center p-4 " + view.MUTED)

    with ui.dialog() as dialog, ui.card().props("data-location-search").classes(view.CARD) as panel:
        if start_by_box:
            from .aggregation_child_selector import movement_header

            movement_header(original, label, "inventory_2", dialog.close)
        else:
            view.header(dialog, label, original.get("code" if box_target else "aggregation_number"), box=box_target)
        if not box_target:
            with (
                ui.tabs(value=state["mode"], on_change=switch)
                .props(
                    "inline-label no-caps dense align=left active-color=primary indicator-color=primary content-class=detail-action-row"
                )
                .classes("w-full shrink-0 px-3 text-slate-600") as tabs
            ):
                ui.tab("space", label=t("by_space"), icon="account_tree").props("content-class=detail-action-row")
                ui.tab("box", label=t("by_box"), icon="inventory_2").props("content-class=detail-action-row")
        ui.separator()
        with ui.column().classes(view.BODY):
            with view.action_row().classes(view.LINE):
                with (
                    ui.input(t("search_space_address"))
                    .props('outlined dense clearable maxlength=200 input-style="unicode-bidi:plaintext"')
                    .classes("flex-1 min-w-[min(100%,225px)]") as query
                ):
                    with query.add_slot("prepend"):
                        query_icon = ui.icon("search", size="20px").classes("text-primary")
                query.on("keydown.enter", search)
                filter_button = ui.button(
                    t("loc_filters"),
                    icon="filter_list",
                    on_click=lambda: filters.set_visibility(not filters.visible),
                ).props(view.OUTLINE)
                ui.button(t("find_location"), icon="search", on_click=search).props(view.PRIMARY)
            with view.action_row().classes(view.LINE) as filters:
                site_filter = (
                    ui.input(t("site_code"))
                    .props('outlined dense clearable input-style="direction:ltr"')
                    .classes("flex-1 min-w-36")
                )
                site_filter.on("keydown.enter", search)
                kind = (
                    ui.select({k: t(k) for k in LEVELS}, label=t("types"))
                    .props("outlined dense clearable")
                    .classes("flex-1 min-w-36")
                )
                show_level_icons(kind)
            filters.set_visibility(False)
            with ui.column().classes("w-full gap-0 rounded-lg border border-slate-200 overflow-hidden shrink-0") as box_list:
                with view.action_row().classes(view.LINE + " bg-sky-50 px-3 py-1.5 text-slate-600"):
                    ui.label(t("by_box")).classes("font-bold text-sm")
                    box_count = ui.label().classes("text-sm font-semibold")
                    ui.space()
                    register_action = ui.button(
                        t("register_box"),
                        icon="add",
                        on_click=lambda: register_in_picker(api, context, registration_sites, registered, error_text),
                    ).props(view.FLAT + " data-register-box")
                box_rows = ui.column().classes("w-full gap-0")
            box_list.set_visibility(False)
            registration_feedback = ui.label().classes("text-negative").props("role=status")
            feedback = ui.label().classes("text-negative").props("role=alert")
            for status in (registration_feedback, feedback):
                status.bind_visibility_from(status, "text", backward=bool)
            loading = ui.spinner().classes("self-center")
            results = ui.column().classes("w-full gap-2")
            with view.action_row().classes("w-full items-center flex-nowrap gap-2 bg-sky-50 p-3 rounded-lg") as box_hint:
                ui.icon("visibility", size="18px", color="primary").props("aria-hidden=true")
                ui.label(t("loc_select_box_hint")).classes("text-sm flex-1 min-w-0")
            box_hint.set_visibility(False)
            if not box_target:
                ui.separator()
                with (
                    ui.expansion(t("other_locations"))
                    .props(
                        "dense dense-toggle switch-toggle-side expand-icon=arrow_right expanded-icon=arrow_drop_down "
                        'expand-icon-class="text-primary rtl:-scale-x-100" header-class="text-primary text-weight-bold" '
                        "data-other-locations"
                    )
                    .classes("w-full") as other
                ):
                    with ui.grid(columns="repeat(auto-fit,minmax(min(100%,265px),1fr))").classes("w-full gap-2"):

                        def choice(title, hint, icon, on_click, *, show_address=False):
                            with (
                                ui.card().props("flat bordered").classes("w-full rounded-lg p-0 overflow-hidden"),
                                ui.button(on_click=on_click)
                                .props("flat no-caps align=start")
                                .classes("w-full") as button,
                            ):
                                with ui.grid(columns="auto minmax(0, 1fr) auto").classes(
                                    "w-full items-center gap-3 py-2 text-start"
                                ):
                                    ui.icon(icon, size="21px").classes("text-primary rtl:-scale-x-100").props(
                                        "aria-hidden=true"
                                    )
                                    with ui.column().classes("gap-1"):
                                        ui.label(title).classes("font-semibold text-slate-800")
                                        ui.label(hint).classes("text-sm font-normal text-slate-600")
                                        address = None
                                        if show_address:
                                            address = (
                                                ui.label()
                                                .props("dir=auto")
                                                .classes("text-sm font-normal text-slate-600")
                                            )
                                            address.bind_visibility_from(address, "text", backward=bool)
                                    ui.icon("north_east", size="18px").classes(
                                        "text-primary rtl:-scale-x-100"
                                    ).props("aria-hidden=true")
                            button.props["aria-label"] = title
                            return address

                        inherited_address = choice(
                            parent_location_label(side) if parent_id else t("clear_location"),
                            t("inherit_hint" if parent_id else "clear_location_hint"),
                            "subdirectory_arrow_right" if parent_id else "location_off",
                            partial(
                                stage,
                                None,
                                None,
                                title=parent_location_label(side) if parent_id else t("clear_location"),
                            ),
                            show_address=bool(parent_id),
                        )
                        choice(
                            t("mark_missing"),
                            t("missing_reason_hint"),
                            "help_outline",
                            partial(stage, -2, t("missing")),
                        )
                if parent_id:
                    if (
                        parent_id == original.get("parent_aggregation_id")
                        and original.get(f"{side}_space_id") is None
                        and original.get(f"{side}_box_id") is None
                        and original.get(f"effective_{side}_location")
                    ):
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
        summary = (
            view.action_row()
            .classes("w-full shrink-0 items-center px-5 py-2 text-teal-900 bg-teal-50 border-t border-teal-200")
            .props("role=status")
        )
        summary.set_visibility(False)
        with view.action_row().classes(view.FOOT, remove="row"):
            ui.button(render_message("common.action.cancel"), on_click=dialog.close).props(view.FLAT)
            accept = ui.button(t("loc_use"), icon="check", on_click=use).props(view.PRIMARY + " data-use-location")
            accept.disable()
    dialog.on("hide", lambda: state.update(open=False))
    dialog.open()
    await load_mode()
