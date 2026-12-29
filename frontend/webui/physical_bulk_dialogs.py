"""Review bulk movements and replacement boxes in the Holdings tab."""
from functools import partial
from uuid import uuid4

from nicegui import ui

from . import physical_location_views as view
from .api_client import ApiError
from .physical_location_controls import display_location
from .physical_space_messages import space_text as t

BASE = "/api/v1/physical-spaces"


def box_picker(browser, label, *, unplaced=False):
    selected = ui.select({}, label=label).props("outlined clearable").classes("w-full")

    async def open_search():
        state = {"text":"", "sequence":0}
        with ui.dialog() as dialog, ui.card().props("data-bulk-box-picker").classes("w-[480px] max-w-full"):
            search = ui.input(t("find_location")).props("outlined clearable")
            feedback = ui.label().classes("text-negative")
            listing = ui.column().classes("w-full")

            def choose(row):
                selected.set_options({row["id"]:row["code"]}, value=row["id"])
                dialog.close()

            async def load(page):
                state["sequence"] += 1
                sequence = state["sequence"]
                try:
                    result = await browser.api.request("GET",BASE+"/bulk/box-options",
                        params={"q":state["text"],"unplaced":unplaced,"limit":25,"offset":25*page})
                except ApiError as error:
                    feedback.set_text(browser.error_text(error))
                    return
                if sequence!=state["sequence"] or not dialog.value:
                    return
                listing.clear()
                with listing:
                    for row in result["items"]:
                        ui.button(row["code"],on_click=partial(choose,row)).props("flat no-caps dir=ltr")
                    if not result["items"]:
                        ui.label(t("no_registered_boxes"))
                    browser.pager(page,result["has_more"],load)

            async def submit():
                state["text"] = (search.value or "").strip()
                await load(0)

            ui.button(t("find_location"),icon="search",on_click=submit)
            search.on("keydown.enter",submit)
            ui.button(t("close"),on_click=dialog.close).props("flat")
        dialog.open()
        await load(0)

    ui.button(t("choose_box"),icon="search",on_click=open_search).props("flat")
    return selected


def _review_location(data, side, *, highlight=False):
    address = data.get(side + "_address")
    with ui.column().classes("min-w-0 gap-0 " + ("text-primary font-semibold" if highlight else "")):
        view.technical(display_location(address) or "—").classes("text-xs")
        if data.get(side + "_box_code"):
            view.technical(data[side + "_box_code"]).classes("text-xs text-slate-600")


def show_review(result):
    """Compare current and assigned locations. Keep the same column order for all items."""
    from .physical_space_capacity import swatch

    ui.label(t("changed_items") + " · " + str(result["count"])).classes("font-bold")
    with ui.column().classes("w-full gap-0 rounded-lg border border-slate-200 divide-y divide-slate-200"):
        for item in result["items"]:
            with ui.column().classes("w-full gap-1.5 p-3"):
                with view.action_row().classes("items-center gap-2"):
                    ui.icon("inventory_2" if item["kind"] == "box" else "folder", color="primary", size="20px")
                    view.technical(item["code"]).classes("font-bold")
                for side, label in (("current", "current_claim"), ("assigned", "home_claim")):
                    with ui.grid().classes(
                            "w-full grid-cols-[1fr_auto_1fr] sm:grid-cols-[8rem_1fr_auto_1fr] gap-2 items-center"):
                        ui.label(t(label)).classes("max-sm:col-span-3 text-xs text-slate-600")
                        _review_location(item["before"], side)
                        ui.icon("arrow_forward", size="16px").classes("rtl:-scale-x-100 text-slate-400")
                        changed = any(item["before"].get(side + field) != item["after"].get(side + field)
                                      for field in ("_address", "_box_code"))
                        _review_location(item["after"], side, highlight=changed)
                if item.get("inherited_count"):
                    with ui.expansion(t("affected_locations") + " · " + str(item["inherited_count"]),
                                      icon="account_tree").props("dense").classes("w-full text-sm bg-slate-50 rounded-md"):
                        for row in item["inherited"]:
                            with view.action_row().classes("items-center gap-2"):
                                view.technical(row["number"])
                                ui.label(row["title"]).props("dir=auto")
    for space in result.get("spaces", []):
        with ui.column().classes(view.GROUP + " bg-slate-50"):
            view.technical(space["address"]).classes("font-semibold text-sm")
            with view.action_row().classes(view.LINE + " justify-between"):
                for claim in ("occupied", "reserved", "available"):
                    before, after = space["before"][claim], space["after"][claim]
                    if before is not None and after is not None:
                        with view.action_row().classes("gap-1.5 items-center text-xs"):
                            swatch(claim)
                            ui.label(t(claim))
                            view.technical(f"{before} → {after}")


def confirmation(browser, dialog, base, review_path, confirm_path, body, revision, on_done=None, *, replacement=False):
    reason = ui.textarea(t("move_reason") + (" *" if replacement else "")).props("outlined").classes("w-full")
    if replacement:
        reason.props("aria-required=true")
    else:
        reason.set_visibility(False)
    feedback = ui.label().classes("text-negative")
    result_area = ui.column().classes("w-full")
    approved = {}

    def proposal():
        data = body()
        if reason.visible and (note := (reason.value or "").strip()):
            data["reason"] = note
        return data

    async def review():
        approved.clear()
        save.disable()
        result_area.clear()
        feedback.set_text("")
        submitted=proposal()
        if replacement and not submitted.get("reason"):
            feedback.set_text(t("scan_reason"))
            return
        try:
            result=await browser.api.request("POST",base+review_path,json=submitted)
        except ApiError as error:
            feedback.set_text(browser.error_text(error))
            return
        if dialog.value and browser.current(revision) and submitted==proposal():
            approved.update(body=submitted,key=str(uuid4()),token=result["review_token"])
            with result_area:
                show_review(result)
            save.enable()

    async def submit():
        reviewed=approved.get("body",{})
        current=proposal()
        if not reviewed or any(v!=current.get(k) for k,v in reviewed.items() if k!="physical_confirmed"):
            await review()
            return
        save.disable()
        try:
            receipt=await browser.api.request("POST",base+confirm_path,json={**proposal(),"review_token":approved["token"]},
                                             headers={"Idempotency-Key":approved["key"]})
        except ApiError as error:
            feedback.set_text(browser.error_text(error))
            save.enable()
            return
        dialog.close()
        if on_done:
            on_done()
        if browser.current(revision):
            ui.notify(t("bulk_saved")+" · "+str(receipt["count"]))
            await browser.details("holdings")

    with ui.row():
        ui.button(t("close"),on_click=dialog.close).props("flat")
        ui.button(t("review_move"),on_click=review)
        save=ui.button(t("confirm_assignment"),on_click=submit)
        save.disable()


def replacement(browser,box,detail,revision):
    with ui.dialog() as dialog, ui.card().props("data-replace-box").classes("w-[620px] max-w-full"):
        ui.label(t("replace_box")+" · "+box["code"]).classes("text-lg font-semibold")
        selected=box_picker(browser,t("replacement_box"),unplaced=True)
        confirmation(browser,dialog,f"{BASE}/boxes/{box['id']}","/replacement-preview","/replace",
                     lambda:{"replacement_id":selected.value},revision,detail.close,replacement=True)
    dialog.open()


def bulk_dialog(browser, node, revision):
    from .physical_bulk_form import BulkAssignment

    BulkAssignment(browser, node, revision).open()


def assign_waiting(browser, node, revision):
    """Select registered boxes and review a run in the selected Site."""
    from .physical_space_context import dialog_footer, dialog_title, space_identity
    from .physical_space_grid import page_controls

    selected = set()
    sequence = 0
    site = node["id"]

    def choose(identity, checked):
        if checked:
            selected.add(identity)
        else:
            selected.discard(identity)
        review.set_enabled(bool(selected))

    async def load(page=0):
        nonlocal sequence
        sequence += 1
        request = sequence
        try:
            data = await browser.api.request("GET", f"{BASE}/sites/{site}/boxes",
                params={"view": "waiting", "limit": 5, "offset": page*5})
        except ApiError as error:
            if browser.current(revision) and dialog.value and request == sequence:
                feedback.set_text(browser.error_text(error))
            return
        if not browser.current(revision) or not dialog.value or request != sequence:
            return
        listing.clear()
        with listing:
            for row in data["items"]:
                with ui.grid(columns="auto minmax(0,1fr)").classes("w-full items-center gap-3 py-1"):
                    ui.checkbox(row["code"], value=row["id"] in selected,
                        on_change=lambda e, key=row["id"]: choose(key, e.value)).props("data-waiting-choice")
                    ui.label(row["external_reference"] or "").props("dir=auto").classes(
                        "text-xs text-slate-600 break-all")
            if not data["items"]:
                ui.label(t("no_registered_boxes"))
            page_controls(page, data["total"], load, 5)

    def advanced():
        if not dialog.value or not browser.current(revision):
            return
        # Keep the full form outside the dialog that closes.
        with dialog.parent_slot:
            bulk_dialog(browser, node, revision)
        dialog.close()

    async def propose():
        if not selected or not browser.current(revision) or not review.enabled:
            return
        keys = selected.copy()
        group = dict(items=[dict(kind="box", id=i) for i in sorted(keys)], mode="move")
        feedback.set_text("")
        review.disable()
        spinner.visible = True
        try:
            data = await browser.api.request("POST", f"{BASE}/nodes/{site}/recommendations",
                                             json=group, params={"limit": 1})
        except ApiError as error:
            if browser.current(revision) and dialog.value:
                feedback.set_text(browser.error_text(error))
            return
        finally:
            if browser.current(revision) and dialog.value:
                spinner.visible = False
                review.set_enabled(bool(selected))
        if not browser.current(revision) or not dialog.value or selected != keys:
            return
        if not data["items"]:
            feedback.set_text(t("no_run"))
            return
        mappings = data["items"][0]["mappings"]
        proposal = dict(**group, recommendation_scope=site, mappings=[
            {key: m[key] for key in ("kind", "id", "destination_id")} for m in mappings])

        def done():
            dialog.close()
            browser.holdings.group = "boxes"

        with ui.dialog() as check, ui.card().props("data-proposed-locations").classes("w-[32rem] max-w-full"):
            dialog_title(check, t("holdings_review"), "drive_file_move")
            space_identity(node)
            ui.label(t("holdings_proposed")).classes("font-semibold")
            with ui.column().classes("w-full gap-0 divide-y divide-slate-200"):
                for item in mappings:
                    with ui.grid(columns="auto minmax(0,1fr)").classes("w-full items-center gap-2 py-2"):
                        ui.icon("inventory_2", color="primary")
                        with ui.column().classes("gap-0 items-start"):
                            ui.label(item["code"]).props("dir=ltr").classes("font-semibold")
                            ui.label(item["address"]).props("dir=ltr").classes("text-xs text-slate-600 break-all")
            ui.button(t("previous"), on_click=check.close).props("flat dense no-caps")
            confirmation(browser, check, BASE+"/bulk", "/preview", "/confirm", lambda: proposal, revision, done)
        check.open()

    with ui.dialog() as dialog, ui.card().props("data-holdings-bulk").classes("w-[32rem] max-w-full gap-3"):
        dialog_title(dialog, t("holdings_bulk"), "drive_file_move")
        space_identity(node)
        ui.label(t("boxes_awaiting_placement")).classes("font-semibold")
        listing = ui.column().classes("w-full gap-1 divide-y divide-slate-200")
        feedback = ui.label().classes("text-negative empty:hidden").props("role=alert")
        ui.button(t("holdings_advanced"), on_click=advanced).props("flat dense no-caps")
        with dialog_footer():
            spinner = ui.spinner(size="20px").props("role=status")
            spinner.visible = False
            ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
            review = ui.button(t("holdings_review"), on_click=propose).props("unelevated no-caps")
            review.disable()
    dialog.on("show", load)
    dialog.on("hide", dialog.delete)
    dialog.open()
