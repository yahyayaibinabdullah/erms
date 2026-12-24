"""Select and review a change to an aggregation's physical location."""
from uuid import uuid4

from nicegui import ui

from . import physical_location_views as view
from .aggregation_child_selector import CARD, FOOT, ChildSelection, movement_header, packing_transfer, transfer
from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_location_controls import changed_locations, display_location, movement_fields, parent_location_label
from .physical_space_messages import space_text as t


def location_comparison(item, changes, impact, side, label):
    space, box = f"{side}_space_id", f"{side}_box_id"
    old_address, new_address = item.get(f"effective_{side}_location"), impact[f"{side}_address"]
    old_code, new_code = item.get(f"{side}_box_code"), impact.get(f"{side}_box_code")
    if (old_address, old_code) == (new_address, new_code) and space not in changes and box not in changes:
        return
    old_inherited = item.get("parent_aggregation_id") and not (item.get(space) or item.get(box))
    new_inherited = item.get("parent_aggregation_id") and not (
        changes.get(space, item.get(space)) or changes.get(box, item.get(box))
    )
    with ui.column().classes("w-full gap-2").props(f"data-movement-side={side}"):
        ui.label(label).classes("font-semibold text-slate-900")
        with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-2"):
            for after, address, code, inherited in (
                (False, old_address, old_code, old_inherited),
                (True, new_address, new_code, new_inherited),
            ):
                missing = address == "Missing"
                colors = "border-slate-200 bg-slate-50"
                if after:
                    colors = "border-amber-300 bg-amber-50" if missing else "border-blue-200 bg-blue-50"
                with ui.column().classes(f"min-w-0 gap-1 rounded-lg border p-3 {colors}"):
                    ui.label(t("movement_after" if after else "movement_before")).classes("text-xs font-semibold text-slate-600")
                    with ui.row(wrap=False).classes("w-full items-start gap-2", remove="row"):
                        icon = "search_off" if missing else "place" if after else "location_on"
                        ui.icon(icon, size="18px").props("aria-hidden=true").classes(
                            "mt-0.5 text-amber-800" if missing else "mt-0.5 text-primary" if after else "mt-0.5 text-slate-500")
                        technical = address and address not in {"Missing","Outside registered spaces","Awaiting box placement"}
                        ui.label(display_location(address)).props("dir=ltr" if technical else "dir=auto").classes(
                            "min-w-0 break-words font-semibold text-slate-900")
                    if code:
                        with ui.row().classes("items-center gap-1 text-slate-700", remove="row"):
                            ui.icon("inventory_2", size="16px").props("aria-hidden=true")
                            ui.label(code).props("dir=ltr").classes("text-sm")
                    if bool(old_inherited) != bool(new_inherited):
                        source = parent_location_label(side) if inherited else render_message(
                            "webui.open_aggregation.label.set_on_this_aggregation_85415ad9")
                        ui.label(source).classes("text-xs text-slate-600")


def affected_items(impact, selected, *, packing=False):
    count = impact["affected_descendant_count"] - len(selected)
    if count == 0:
        return
    rows = [row for row in impact["affected_descendants"]
            if row["entity_type"] != "aggregation" or row["entity_id"] not in selected]
    if packing:
        records = len(rows) == count and all(row["entity_type"] == "record" for row in rows)
        title = t("move_records" if records else "affected_locations")
        with ui.expansion(f"{title} ({count})").props(
            'dense switch-toggle-side header-class="bg-sky-50 text-slate-600 text-weight-bold" data-pack-impact'
        ).classes("w-full border border-slate-200 rounded-lg overflow-hidden"):
            affected_rows(rows, count)
        return
    with ui.row().classes("items-center gap-2", remove="row"):
        ui.label(t("affected_locations")).classes("font-semibold text-slate-900")
        ui.badge(str(count), color="blue-grey-1", text_color="blue-grey-9").props("rounded")
    affected_rows(rows, count)


def affected_rows(rows, count):
    if len(rows) < count:
        ui.label(t("movement_sample", shown=len(rows), total=count)).classes("text-sm text-slate-600")
    if rows:
        with ui.column().props('role=list').classes("w-full gap-0 rounded-lg border border-slate-200 divide-y divide-slate-200"):
            for row in rows:
                is_record = row["entity_type"] == "record"
                with ui.row(wrap=False).props("role=listitem").classes("w-full items-start gap-3 px-3 py-2", remove="row"):
                    ui.icon("description" if is_record else "folder", size="18px").props("aria-hidden=true").classes("mt-1 text-slate-500")
                    with ui.column().classes("min-w-0 gap-0.5"):
                        if row["title"]:
                            ui.label(row["title"]).props("dir=auto").classes("min-w-0 break-words text-sm font-semibold")
                        with ui.row().classes("items-baseline gap-2 text-xs text-slate-600", remove="row"):
                            ui.label(render_message("dashboard.resource.record" if is_record else "dashboard.resource.aggregation"))
                            ui.label(row["number"]).props("dir=ltr").classes("break-all")


def current_review(item, changes, impact, children, destination):
    address = impact["current_address"]
    current_changed = "current_space_id" in changes or "current_box_id" in changes
    packing = (destination and destination.get("box_id") and address == "Awaiting box placement"
               and destination["name"] == impact.get("current_box_code"))
    if (not current_changed or not destination or not address or address != destination["address"]
            or (not packing and (destination["id"] or 0) <= 0)):
        location_comparison(item, changes, impact, "current", view.caption("current"))
        return
    source = item.get("effective_current_location") or item.get("current_location")
    with ui.column().classes("w-full gap-1").props("data-movement-side=current"):
        if packing:
            packing_transfer(item, destination, children.origin)
            if destination.get("packed") is not None and destination.get("box_limit"):
                count = destination["packed"] + 1 + len(children.confirmed)
                view.fact(t("loc_after"), t("loc_fraction", count=count, limit=destination["box_limit"]))
        elif children.origin and children.origin["id"] != destination["id"]:
            origin = children.origin
            if item.get("current_box_code"):
                origin = dict(origin, name=item["current_box_code"], space_type="box")
            transfer(origin, destination)
        else:
            with ui.grid().classes(
                "w-full grid-cols-1 sm:grid-cols-[1fr_auto_1fr] items-center gap-2 border border-slate-200 rounded-lg p-3"
            ):
                with view.action_row().classes("items-center gap-2 flex-nowrap"):
                    ui.icon("swap_horiz", size="21px", color="primary")
                    view.location_line(item.get("current_box_code"), source)
                ui.icon("arrow_forward", size="23px", color="primary").classes(
                    "justify-self-center max-sm:hidden rtl:-scale-x-100")
                ui.icon("arrow_downward", size="20px", color="primary").classes("justify-self-center sm:hidden")
                view.location_line(impact.get("current_box_code") or destination["name"], address)
        if item.get("parent_aggregation_id") and not (item.get("current_space_id") or item.get("current_box_id")):
            ui.label(render_message("webui.open_aggregation.label.set_on_this_aggregation_85415ad9")).classes(view.MUTED)
    if not {"assigned_space_id", "assigned_box_id"}.intersection(changes):
        with view.action_row().classes(view.GROUP + " items-center flex-nowrap"):
            ui.icon("home", size="21px", color="primary")
            with ui.column().classes("flex-1 min-w-0 gap-0"):
                ui.label(view.caption("assigned")).classes("text-xs text-slate-600")
                assigned = item.get("assigned_box_code")
                if not assigned and children.origin and children.origin["address"] == impact["assigned_address"]:
                    assigned = children.origin["name"]
                view.location_line(assigned, impact["assigned_address"])
            ui.label(t("loc_unchanged")).classes("text-xs text-slate-600")


def open_movement_dialog(api, item, error_message, on_saved):
    destinations = {}
    reviewed = {}
    edit_title = render_message("webui.change_location.label.change_location_ee3c1037")
    review_title = t("review_move")

    def packing_target():
        target = destinations.get("current")
        if target and target.get("box_id") and target["box_id"] != item.get("current_box_id"):
            return target

    def movement():
        changes = changed_locations(controls, item)
        if children.confirmed:
            changes["accompanying"] = [
                {"id": key, "version": row["version"]} for key, row in sorted(children.confirmed.items())
            ]
        return changes

    def update_save():
        required = reviewed.get("reason_policy") == "required"
        save.set_enabled(bool(reviewed and (not required or (reason.value or "").strip())))

    def show_actions(active):
        packing = bool(packing_target() or (
            item.get("current_box_id") and item.get("current_space_id") is None
            and not changed_locations(controls, item)))
        unsaved.set_visibility(packing and not active)
        cancel.set_visibility(not active and not packing)
        policy = reviewed.get("reason_policy", "omit")
        reason.set_visibility(active and policy != "omit")
        reason.set_label(t("move_reason") + (" *" if policy == "required" else ""))
        reason.props["aria-required"] = policy == "required"
        reason.props["hint"] = t("missing_reason_hint") if policy == "required" else ""

    def show_review(active):
        heading.set_text(review_title if active else edit_title)
        emblem.set_name("visibility" if active else "swap_horiz")
        show_actions(active)
        edit_fields.set_visibility(not active)
        comparison.set_visibility(active)
        affected.set_visibility(active and bool(affected.default_slot.children))
        review.set_visibility(not active)
        back.set_visibility(active)
        save.set_visibility(active)
        feedback.set_text("")
        if not active:
            reviewed.clear()
            comparison.clear()
            affected.clear()
        update_save()

    async def preview():
        changes = movement()
        review.disable()
        feedback.set_text("")
        try:
            impact = await api.request("POST", f"/api/v1/aggregations/{item['id']}/location-preview", json=changes)
            if not dialog.value or movement() != changes:
                return
            comparison.clear()
            with comparison:
                current_review(item, changes, impact, children, destinations.get("current"))
                location_comparison(item, changes, impact, "assigned", render_message("entity_metadata.field.assigned_location"))
                children.review()
            affected.clear()
            with affected:
                affected_items(impact, children.confirmed, packing=bool(packing_target()))
            reviewed.update(changes=changes, key=str(uuid4()), token=impact["review_token"],
                            reason_policy=impact.get("reason_policy", "omit"))
            show_review(True)
            if reviewed["reason_policy"] == "required":
                reason.run_method("focus")
            else:
                heading.run_method("focus")
        except ApiError as err:
            if dialog.value and movement() == changes:
                feedback.set_text(error_message(err))
                await children.refresh_after_conflict(err)
        finally:
            review.set_enabled(bool(changed_locations(controls, item)))

    async def submit():
        changes = movement()
        if changes != reviewed.get("changes"):
            await preview()
            return
        note = (reason.value or "").strip() if reason.visible else ""
        if not save.enabled or (reviewed["reason_policy"] == "required" and not note):
            return
        save.disable()
        back.disable()
        reason.disable()
        try:
            saved = await api.change_aggregation_location(item["id"], item["version"],
                {**changes, **({"reason": note} if note else {}), "review_token": reviewed["token"]}, command_id=reviewed["key"])
        except ApiError as err:
            show_review(False)
            feedback.set_text(error_message(err))
            await children.refresh_after_conflict(err)
            return
        finally:
            back.enable()
            reason.enable()
        if target := packing_target():
            ui.notify(t("move_saved"), caption=target["name"], type="positive")
        dialog.close()
        await on_saved(saved)

    def changed():
        reason.set_value("")
        changes = changed_locations(controls, item)
        review.set_enabled(bool(changes))
        children.update(controls, destinations.get("current"))
        initial.set_visibility((changes.get("current_space_id") or 0) > 0)
        show_actions(False)

    def show_source(origin):
        source.clear()
        with source:
            view.location_line(item.get("current_box_code") or (origin or {}).get("name"),
                               item.get("effective_current_location") or item.get("current_location"))

    def dismiss():
        if reviewed:
            show_review(False)
        else:
            dialog.close()

    with ui.dialog() as dialog, ui.card().props("data-movement-dialog").classes(CARD):
        heading, emblem = movement_header(item, edit_title, "swap_horiz", dismiss)
        with ui.column().classes(view.BODY):
            with ui.column().classes("w-full gap-3") as edit_fields:
                initial = ui.column().classes("w-full gap-0")
                initial.set_visibility(False)
                controls = movement_fields(api, item, unit=True, error_text=error_message, destinations=destinations)
                children = ChildSelection(api, item, dialog, error_message, show_source)
                with initial, view.action_row().classes(view.GROUP + " items-center flex-nowrap"):
                    ui.icon("place", size="21px", color="primary")
                    with ui.column().classes("flex-1 min-w-0 gap-0 font-semibold"):
                        ui.label(view.caption("current")).classes("text-xs text-slate-600")
                        source = ui.column().classes("w-full gap-0")
                        show_source(None)
            comparison = ui.column().props("data-movement-comparison").classes("w-full gap-3")
            reason = ui.textarea(t("move_reason"), on_change=update_save).props(
                "outlined rows=2 data-movement-reason").classes("w-full")
            affected = ui.column().props("data-movement-impact").classes("w-full gap-2 border-t border-slate-200 pt-3")
            feedback = ui.label().props("role=alert").classes("text-negative text-sm")
            feedback.bind_visibility_from(feedback, "text", backward=bool)
        with view.action_row().classes(FOOT):
            unsaved = ui.label(t("move_unsaved")).classes("me-auto " + view.MUTED).props("role=status")
            cancel = ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat no-caps")
            back = ui.button(t("loc_back"), icon="chevron_left", on_click=dismiss).props("flat no-caps")
            review = ui.button(review_title, icon="visibility", on_click=preview).props(view.PRIMARY)
            save = ui.button(render_message("common.action.save"), icon="save", on_click=submit).props(view.PRIMARY)
        for control in controls.values():
            control.on_value_change(changed)
        review.disable()
        show_review(False)
    dialog.on("hide", dialog.delete)
    dialog.open()
