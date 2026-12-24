"""Review the physical placement of one box and the effect on its members."""

from functools import partial
from uuid import uuid4

from nicegui import ui

from . import physical_location_views as view
from .aggregation_location_picker import BASE, choose_placement
from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_location_controls import display_location
from .physical_space_messages import space_text as t


def member_home(address, restricted=False):
    if restricted:
        ui.label(t("holdings_restricted")).classes(view.MUTED)
    elif not address:
        ui.label(t("holdings_unassigned")).classes(view.MUTED)
    elif address in ("Missing", "Outside registered spaces"):
        ui.label(display_location(address))
    else:
        view.technical(address).classes("text-[13px]")


def member_list(items, *, mode=None, assigned_address=None):
    compare = mode is not None
    columns = (
        "sm:grid-cols-[minmax(0,.66fr)_minmax(0,1fr)_18px_minmax(0,1fr)]"
        if compare else "sm:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]"
    )
    row = "w-full items-center gap-x-2 gap-y-1 px-3 py-2 text-sm " + columns
    with ui.column().classes("w-full gap-0 rounded-lg overflow-hidden border border-[#dce5ef]"):
        with ui.element("div").classes(row + " grid max-sm:hidden bg-[#edf6fd] text-[#345774] font-semibold"):
            ui.label(t("holdings_aggregation"))
            ui.label(t("loc_existing"))
            if compare:
                ui.label(t("loc_new_home")).classes("col-start-4")
        for item in items:
            old = item.get("assigned") or {}
            address = old.get("address") or item.get("old_address")
            restricted = old.get("restricted") or item.get("restricted")
            with ui.element("div").classes(row + " grid border-t border-[#dce5ef]").props("data-placement-member"):
                with ui.column().classes("min-w-0 gap-0"):
                    view.technical(item["code"]).classes("font-semibold")
                    if not item["present"]:
                        ui.label(t("loc_away")).classes(view.MUTED)
                with ui.column().classes("min-w-0 gap-0").props("data-existing-home"):
                    ui.label(t("loc_existing")).classes("sm:hidden text-xs text-slate-600")
                    member_home(address, restricted)
                if compare:
                    ui.icon("arrow_forward", size="18px").props("aria-hidden=true").classes(
                        "max-sm:hidden text-primary rtl:-scale-x-100"
                    )
                    with ui.column().classes("min-w-0 gap-0").props("data-new-home"):
                        ui.label(t("loc_new_home")).classes("sm:hidden text-xs text-slate-600")
                        if mode in ("permanent", "home"):
                            member_home(assigned_address)
                        else:
                            member_home(address, restricted)


def open_placement(api, box, error_text, on_saved, *, assigned_only, destination, members):
    path = f"{BASE}/boxes/{box['id']}"
    mode = "home" if assigned_only else "temporary"
    choices = {"home" if assigned_only else "current": destination}
    reviewed = {}
    generation = 0
    busy = False

    def side():
        return "assigned" if mode == "home" else "current"

    def proposal():
        row = choices.get("home" if mode == "home" else "current")
        payload = {}
        if mode.startswith("clear_"):
            payload[mode[6:] + "_space_id"] = None
        elif row:
            payload[side() + "_space_id"] = row["id"]
            if mode in ("temporary", "permanent"):
                payload["placement_mode"] = mode
            if mode == "permanent":
                payload["assigned_space_id"] = row["id"]
        return payload

    def inputs_changed():
        review.set_enabled(bool(proposal()) and not busy)

    def update_save():
        confirmed = mode not in ("temporary", "permanent") or confirm.value
        explained = mode != "clear_assigned" or bool((reason.value or "").strip())
        save.set_enabled(bool(reviewed) and confirmed and explained)

    def set_busy(value):
        nonlocal busy
        busy = value
        if value:
            dialog.props("persistent")
            panel.props("inert")
        else:
            dialog.props(remove="persistent")
            panel.props(remove="inert")
        progress.set_visibility(value)
        inputs_changed()

    def set_destination(row):
        reason.set_value("")
        choices["home" if mode == "home" else "current"] = row
        show_target()

    async def choose():
        with panel:
            await choose_placement(
                api,
                view.caption(side()),
                {"side": side()},
                box,
                None,
                set_destination,
                error_text,
                destination_box=box,
            )

    def show_target():
        target.clear()
        with target:
            if mode.startswith("clear_"):
                view.fact(view.caption(mode[6:]), t("clear_location"))
            else:
                row = choices.get("home" if mode == "home" else "current")
                with view.action_row().classes(view.LINE + " justify-between"):
                    ui.label(t("loc_destination") if mode != "home" else view.caption("assigned")).classes(
                        "font-bold"
                    )
                    if not box.get("current_space_id"):
                        ui.label(t("awaiting_placement")).classes(
                            "text-xs px-2 py-1 rounded-full bg-amber-50 text-amber-900"
                        )
                if row:
                    view.hero(row, change=choose)
                else:
                    with view.action_row().classes(view.GROUP + " bg-slate-50 items-center"):
                        view.picture("box", "78px")
                        with ui.column().classes("gap-1 min-w-[130px] flex-1"):
                            if box.get("external_reference"):
                                ui.label(box["external_reference"]).props("dir=auto").classes(
                                    "font-semibold break-all"
                                )
                            if box.get("current_address"):
                                view.technical(box["current_address"]).classes(view.MUTED)
                            else:
                                ui.label(t("loc_pick_hint")).classes(view.MUTED)
                        ui.button(t("choose_location"), icon="account_tree", on_click=choose).props(
                            view.OUTLINE + " data-location-picker=" + side() + "-space"
                        )
        inputs_changed()

    def change_mode(key, *, initial=False):
        nonlocal mode
        keep_destination = not initial and mode in modes and key in modes
        if key != mode:
            reason.set_value("")
        mode = key
        feedback.set_text("")
        for name, button in modes.items():
            active = mode == name
            button.props(f'aria-checked="{str(active).lower()}"')
            frames[name].classes(
                remove="border-blue-400 bg-blue-50 border-slate-200",
                add="border-blue-400 bg-blue-50" if active else "border-slate-200",
            )
            symbols[name].set_name("radio_button_checked" if active else "radio_button_unchecked")
        impact.clear()
        with impact:
            if mode == "home":
                view.note(t("loc_home_notice"))
                if assigned_only:
                    ui.label(t("loc_independent")).classes(view.MUTED)
            elif mode.startswith("clear_"):
                view.note(t("loc_clear_hint"), warning=True)
            elif mode == "temporary":
                view.note(t("loc_keep"))
        if keep_destination:
            inputs_changed()
        else:
            show_target()

    async def load_members(page=0):
        nonlocal generation
        generation += 1
        n = generation
        try:
            result = (
                members
                if not page and members is not None
                else await api.request(
                    "GET", path + "/members", params={"locations": True, "limit": 50, "offset": 50 * page}
                )
            )
        except ApiError as err:
            feedback.set_text(error_text(err))
            return
        if not dialog.value or n != generation:
            return
        content.clear()
        with content:
            member_list(result["items"])
            view.pager(page, result["has_more"], load_members)

    def edit():
        reviewed.clear()
        summary.clear()
        reason.set_visibility(False)
        confirm.set_value(False)
        save.disable()
        form.set_visibility(True)
        details.set_visibility(False)
        actions.set_visibility(True)
        final.set_visibility(False)
        feedback.set_text("")

    async def preview(page=0):
        if busy:
            return
        data = proposal()
        if not data:
            return
        set_busy(True)
        try:
            result = await api.request(
                "POST", path + "/placement-preview", json=data, params={"offset": page * 10, "limit": 10}
            )
        except ApiError as err:
            edit()
            feedback.set_text(error_text(err))
            return
        finally:
            set_busy(False)
        if not dialog.value or proposal() != data:
            return
        if reviewed and result["review_token"] != reviewed["token"]:
            edit()
            feedback.set_text(t("loc_stale"))
            return
        if not reviewed:
            reviewed.update(body=data, version=result["version"], token=result["review_token"], key=str(uuid4()))
        moving = mode in ("temporary", "permanent")
        form.set_visibility(False)
        actions.set_visibility(False)
        feedback.set_text("")
        details.set_visibility(True)
        final.set_visibility(True)
        confirm.set_visibility(moving)
        save.set_text(
            t("loc_" + mode)
            if moving
            else t("loc_save_home") if mode == "home" else render_message("common.action.save")
        )
        required = mode == "clear_assigned"
        changed_home = box.get("assigned_space_id") and data.get("assigned_space_id") != box["assigned_space_id"]
        reason.set_visibility(required or ("assigned_space_id" in data and bool(changed_home or result["replaced_homes"])))
        reason.set_label(t("move_reason") + (" *" if required else ""))
        reason.props["aria-required"] = required
        update_save()
        summary.clear()
        with summary:
            with view.action_row().classes(view.LINE):
                title = "loc_proposed" if moving else "loc_assign" if mode == "home" else "clear_location"
                ui.label(t(title)).classes("text-lg font-bold")
                if moving:
                    ui.label(t("loc_" + mode)).classes("rounded-full bg-blue-50 text-blue-900 text-sm px-3 py-1")
            if not mode.startswith("clear_"):
                view.hero(choices["home" if mode == "home" else "current"])
            with ui.column().classes(view.GROUP):
                for key in ("current", "assigned"):
                    changed = key + "_space_id" in data
                    value = result[key + "_address"] if changed else None
                    view.fact(
                        view.caption(key),
                        value or t("holdings_unassigned" if changed else "loc_unchanged"),
                        code=bool(value),
                    )
                if moving:
                    view.fact(t("loc_packed"), result["packed"])
                if result["affected_members"] > result["packed"]:
                    view.fact(t("loc_away"), result["affected_members"] - result["packed"])
                view.fact(
                    t("loc_replaced" if "assigned_space_id" in data else "loc_retained"),
                    result["replaced_homes"] if "assigned_space_id" in data else result["prior_homes"],
                )
            if mode == "home" and assigned_only:
                view.note(t("loc_independent"))
            elif mode == "temporary":
                view.note(t("loc_keep"))
            elif mode == "permanent" and result["replaced_homes"]:
                view.note(t("loc_replace"), warning=True)
            if result["affected_members"] > result["packed"]:
                view.note(t("loc_away_hint"))
            with view.action_row().classes(view.LINE + " justify-between"):
                ui.label(t("affected_members") + " · " + str(result["affected_members"])).classes("font-bold")
                view.pager(page, (page + 1) * 10 < result["affected_members"], preview)
            if result["members"]:
                member_list(result["members"], mode=mode, assigned_address=result.get("assigned_address"))

    async def submit():
        if busy or not reviewed or not save.enabled or proposal() != reviewed["body"]:
            return
        data = {**reviewed["body"], "review_token": reviewed["token"]}
        if reason.visible and (note := (reason.value or "").strip()):
            data["reason"] = note
        if "placement_mode" in data:
            if not confirm.value:
                return
            data["physical_confirmed"] = True
        set_busy(True)
        try:
            await api.request(
                "POST",
                path + "/placement",
                json=data,
                headers={"If-Match": str(reviewed["version"]), "Idempotency-Key": reviewed["key"]},
            )
        except ApiError as err:
            if err.status_code in (403, 404, 409, 412, 422):
                edit()
            feedback.set_text(error_text(err))
            return
        finally:
            set_busy(False)
        dialog.close()
        if mode in ("permanent", "temporary"):
            ui.notify(t("loc_done_" + mode), type="positive")
        await on_saved()

    with ui.dialog() as dialog, ui.card().classes(view.CARD).props("data-box-placement") as panel:
        view.header(dialog, t("assign_box_home" if assigned_only else "place_box"), box["code"], box=True)
        ui.separator()
        modes = {}
        frames = {}
        symbols = {}
        with ui.column().classes(view.BODY) as form:
            target = ui.column().classes("w-full gap-2")
            if not assigned_only:
                with ui.column().classes(view.GROUP):
                    with view.action_row().classes(view.LINE + " justify-between"):
                        ui.label(t("loc_packed")).classes("font-semibold")
                        if members and members.get("packed_count") is not None:
                            ui.label(str(members["packed_count"])).classes(
                                "text-primary bg-blue-50 px-2 rounded-full font-bold"
                            )
                        ui.space()

                        async def expand():
                            content.set_visibility(not content.visible)
                            toggle.set_text(t("loc_hide" if content.visible else "loc_view"))
                            if content.visible:
                                await load_members()

                        toggle = ui.button(t("loc_view"), on_click=expand).props(view.FLAT)
                    if members and members.get("restricted"):
                        ui.label(t("holdings_restricted")).classes(view.MUTED)
                    elif members and members.get("reserved_count") is not None:
                        view.fact(t("loc_reserved"), members["reserved_count"])
                    content = ui.column().classes("w-full gap-1")
                    content.set_visibility(False)
                ui.label(t("loc_how")).classes("font-bold")
                with (
                    ui.grid(columns="repeat(auto-fit,minmax(min(100%,255px),1fr))")
                    .classes("w-full gap-2")
                    .props("role=radiogroup")
                ):
                    for key in ("temporary", "permanent"):
                        with (
                            ui.column().classes("w-full rounded-lg border overflow-hidden") as frames[key],
                            ui.button(on_click=partial(change_mode, key))
                            .props("flat no-caps align=start role=radio data-placement-mode=" + key)
                            .classes("w-full h-full px-3 py-3") as modes[key],
                        ):
                            with view.action_row().classes("items-start gap-2 flex-nowrap w-full text-start"):
                                symbols[key] = ui.icon("radio_button_unchecked", size="20px")
                                with ui.column().classes("min-w-0 flex-1 gap-1"):
                                    ui.label(t("loc_" + key)).classes("font-bold text-slate-900")
                                    ui.label(t("loc_" + key + "_hint")).classes(
                                        "font-normal leading-snug " + view.MUTED
                                    )
                with ui.expansion(t("other_locations")).props("dense").classes("w-full"):
                    with view.action_row().classes(view.LINE):
                        ui.button(t("assign_box_home"), icon="place", on_click=partial(change_mode, "home")).props(
                            view.FLAT
                        )
                        for key in ("current", "assigned"):
                            if box.get(key + "_space_id"):
                                ui.button(
                                    t("clear_location") + " · " + view.caption(key),
                                    on_click=partial(change_mode, "clear_" + key),
                                ).props(view.FLAT)
            impact = ui.column().classes("w-full gap-2")
        with ui.column().classes(view.BODY).props("data-placement-details") as details:
            summary = ui.column().classes("w-full gap-3")
            reason = ui.textarea(t("move_reason"), on_change=update_save).props("outlined rows=2").classes("w-full")
        feedback = ui.label().props("role=alert").classes("text-negative px-5 text-sm")
        feedback.bind_visibility_from(feedback, "text", backward=bool)
        progress = ui.linear_progress().props("indeterminate")
        progress.set_visibility(False)
        with view.action_row().classes(view.FOOT, remove="row") as actions:
            ui.button(render_message("common.action.cancel"), on_click=dialog.close).props(view.FLAT)
            review = ui.button(t("loc_review_home" if assigned_only else "loc_review"), on_click=preview).props(
                view.PRIMARY + " data-placement-review"
            )
        with ui.column().classes("w-full shrink-0 gap-2 border-t border-slate-200 px-4 sm:px-6 py-3").props(
            "data-placement-footer"
        ) as final:
            confirm = ui.checkbox(t("loc_confirm"), on_change=update_save).props(
                "dense data-placement-confirm"
            ).classes("text-sm font-medium")
            with view.action_row().classes(view.LINE + " justify-between", remove="row"):
                ui.button(t("loc_back"), on_click=edit).props(view.FLAT + " data-placement-back")
                save = ui.button(icon="check", on_click=submit).props(view.PRIMARY + " data-placement-save")
        edit()
        change_mode(mode, initial=True)
    dialog.open()
