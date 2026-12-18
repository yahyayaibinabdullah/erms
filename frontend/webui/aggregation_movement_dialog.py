"""Select and review a change to an aggregation's physical location."""
from functools import partial
from uuid import uuid4

from nicegui import ui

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


def affected_items(impact):
    count = impact["affected_descendant_count"]
    rows = impact["affected_descendants"]
    with ui.row().classes("items-center gap-2", remove="row"):
        ui.label(t("affected_locations")).classes("font-semibold text-slate-900")
        ui.badge(str(count), color="blue-grey-1", text_color="blue-grey-9").props("rounded")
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


async def choose_accompanying(api, identity, selected, feedback, error_message):
    with ui.dialog() as picker, ui.card():
        ui.label(t("accompanying"))
        options = ui.column()

        async def load(page=0):
            try:
                data = await api.request("GET", f"/api/v1/physical-spaces/aggregations/{identity}/accompanying-options",
                                         params={"offset": 25*page, "limit": 25})
            except ApiError as err:
                feedback.set_text(error_message(err))
                picker.close()
                return
            options.clear()
            with options:
                for row in data["items"]:
                    def toggle(event, row=row):
                        if event.value:
                            selected[row["id"]] = row["version"]
                        else:
                            selected.pop(row["id"], None)
                    ui.checkbox(row["code"]+" · "+row["title"], value=row["id"] in selected, on_change=toggle)
                if not data["items"]:
                    ui.label(t("no_holdings"))
                with ui.row():
                    ui.button(t("previous"), on_click=partial(load, page-1)).set_enabled(page > 0)
                    ui.button(t("next"), on_click=partial(load, page+1)).set_enabled(data["has_more"])
        ui.button(t("close"), on_click=picker.close)
    picker.open()
    await load()


def open_movement_dialog(api, item, error_message, on_saved):
    selected = {}
    reviewed = {}
    edit_title = render_message("webui.change_location.label.change_location_ee3c1037")
    review_title = t("review_move")

    def movement():
        changes = changed_locations(controls, item)
        if selected:
            changes["accompanying"] = [{"id": key, "version": value} for key, value in sorted(selected.items())]
        return changes

    def update_save():
        save.set_enabled(bool(reviewed and (reason.value or "").strip()))

    def show_review(active):
        heading.set_text(review_title if active else edit_title)
        edit_fields.set_visibility(not active)
        comparison.set_visibility(active)
        affected.set_visibility(active)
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
                location_comparison(item, changes, impact, "current", render_message("entity_metadata.field.current_location"))
                location_comparison(item, changes, impact, "assigned", render_message("entity_metadata.field.assigned_location"))
            affected.clear()
            with affected:
                affected_items(impact)
            reviewed.update(changes=changes, key=str(uuid4()), token=impact["review_token"])
            show_review(True)
            heading.run_method("focus")
        except ApiError as err:
            feedback.set_text(error_message(err))
        finally:
            review.set_enabled(bool(changed_locations(controls, item)))

    async def submit():
        changes = movement()
        if changes != reviewed.get("changes"):
            await preview()
            return
        note = (reason.value or "").strip()
        if not note or not save.enabled:
            return
        save.disable()
        back.disable()
        reason.disable()
        try:
            saved = await api.change_aggregation_location(item["id"], item["version"],
                {**changes, "reason": note, "review_token": reviewed["token"]}, command_id=reviewed["key"])
        except ApiError as err:
            show_review(False)
            feedback.set_text(error_message(err))
            return
        finally:
            back.enable()
            reason.enable()
        dialog.close()
        await on_saved(saved)

    with ui.dialog() as dialog, ui.card().props("data-movement-dialog").classes(
            "w-[640px] max-w-full max-h-[90dvh] flex-nowrap gap-0 p-0 overflow-hidden"):
        with ui.row(wrap=False).props("data-movement-header").classes(
                "w-full shrink-0 items-center gap-3 px-5 py-4 border-b border-slate-200", remove="row"):
            ui.icon("swap_horiz", size="24px").props("aria-hidden=true").classes("shrink-0 rounded-lg bg-blue-50 p-2 text-primary")
            with ui.column().classes("min-w-0 gap-1"):
                heading = ui.label(edit_title).props("role=heading aria-level=2 tabindex=-1").classes("text-xl font-semibold leading-tight")
                with ui.row().classes("items-baseline gap-x-2 gap-y-0 text-sm text-slate-600", remove="row"):
                    if item.get("aggregation_number"):
                        ui.label(item["aggregation_number"]).props("dir=ltr").classes("font-medium break-all")
                    if item.get("title"):
                        ui.label(item["title"]).props("dir=auto").classes("min-w-0 break-words")
        with ui.column().classes("w-full min-h-0 flex-nowrap gap-4 overflow-y-auto px-5 py-4"):
            with ui.column().classes("w-full gap-3") as edit_fields:
                controls = movement_fields(api, item, unit=True, error_text=error_message, reason_field=lambda:reason)
                if (item.get("current_space_id") or 0) > 0 or item.get("effective_current_location"):
                    ui.button(t("accompanying"), on_click=lambda: choose_accompanying(
                        api, item["id"], selected, feedback, error_message)).props("flat")
            comparison = ui.column().props("data-movement-comparison").classes("w-full gap-3")
            reason = ui.textarea(t("move_reason")+" *", on_change=update_save).props(
                "outlined rows=2 aria-required=true").classes("w-full")
            reason.props["hint"] = t("missing_reason_hint")
            affected = ui.column().props("data-movement-impact").classes("w-full gap-2 border-t border-slate-200 pt-3")
            feedback = ui.label().props("role=alert").classes("text-negative text-sm")
            feedback.bind_visibility_from(feedback, "text", backward=bool)
        with ui.row().classes("detail-action-row w-full shrink-0 justify-end items-center gap-2 border-t border-slate-200 px-5 py-3", remove="row"):
            back = ui.button(t("previous"), on_click=lambda: show_review(False)).props("flat no-caps")
            review = ui.button(review_title, icon="preview", on_click=preview).props("unelevated no-caps")
            save = ui.button(render_message("common.action.save"), icon="save", on_click=submit).props("unelevated no-caps")
        for control in controls.values():
            control.on_value_change(lambda: review.set_enabled(bool(changed_locations(controls, item))))
        review.disable()
        show_review(False)
    dialog.open()
