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


def member_list(items):
    with ui.column().classes(view.GROUP + " gap-0"):
        with ui.grid(columns="minmax(0,1fr) minmax(0,1.25fr)").classes(
            "w-full text-sm font-semibold text-slate-600 pb-2"
        ):
            ui.label(t("holdings_aggregation"))
            ui.label(t("loc_existing"))
        for item in items:
            old = item.get("assigned") or {}
            with ui.grid(columns="minmax(0,1fr) minmax(0,1.25fr)").classes(
                "w-full border-t border-slate-200 py-2 text-sm"
            ):
                with ui.column().classes("min-w-0 gap-0"):
                    view.technical(item["code"]).classes("font-semibold")
                    if not item["present"]:
                        ui.label(t("loc_away")).classes(view.MUTED)
                if old.get("restricted") or item.get("restricted"):
                    ui.label(t("holdings_restricted"))
                elif address := old.get("address") or item.get("old_address"):
                    view.technical(display_location(address))
                else:
                    ui.label(t("holdings_unassigned")).classes(view.MUTED)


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
        payload = {"reason": (reason.value or "").strip()}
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
        data = proposal()
        review.set_enabled(bool(data["reason"]) and len(data) > 1 and not busy)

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
            else:
                view.note(t("loc_keep" if mode == "temporary" else "loc_replace"), warning=mode == "permanent")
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
        if not data["reason"] or len(data) == 1:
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
        save.set_enabled(not moving or confirm.value)
        summary.clear()
        with summary:
            ui.label(
                t("loc_" + mode) if moving else t("loc_assign") if mode == "home" else t("clear_location")
            ).classes("text-lg font-bold")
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
            elif moving:
                view.note(t("loc_replace" if mode == "permanent" else "loc_keep"), warning=mode == "permanent")
            if result["affected_members"] > result["packed"]:
                view.note(t("loc_away_hint"))
            with view.action_row().classes(view.LINE + " justify-between"):
                ui.label(t("affected_members") + " · " + str(result["affected_members"])).classes("font-bold")
                view.pager(page, (page + 1) * 10 < result["affected_members"], preview)
            if result["members"]:
                member_list(result["members"])
            view.fact(t("move_reason"), data["reason"])

    async def submit():
        if busy or not reviewed or not save.enabled or proposal() != reviewed["body"]:
            return
        data = {**reviewed["body"], "review_token": reviewed["token"]}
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
            reason = (
                ui.textarea(t("move_reason") + " *", on_change=inputs_changed)
                .props("outlined rows=2 aria-required=true")
                .classes("w-full")
            )
        with ui.column().classes(view.BODY) as details:
            summary = ui.column().classes("w-full gap-3")
            confirm = ui.checkbox(t("loc_confirm"), on_change=lambda e: save.set_enabled(e.value)).props(
                "data-placement-confirm"
            )
        feedback = ui.label().props("role=alert").classes("text-negative px-5 text-sm")
        feedback.bind_visibility_from(feedback, "text", backward=bool)
        progress = ui.linear_progress().props("indeterminate")
        progress.set_visibility(False)
        with view.action_row().classes(view.FOOT, remove="row") as actions:
            ui.button(render_message("common.action.cancel"), on_click=dialog.close).props(view.FLAT)
            review = ui.button(t("loc_review_home" if assigned_only else "loc_review"), on_click=preview).props(
                view.PRIMARY + " data-placement-review"
            )
        with view.action_row().classes(view.FOOT, remove="row") as final:
            ui.button(t("loc_back"), on_click=edit).props(view.FLAT)
            save = ui.button(icon="check", on_click=submit).props(view.PRIMARY + " data-placement-save")
        edit()
        change_mode(mode, initial=True)
    dialog.open()
