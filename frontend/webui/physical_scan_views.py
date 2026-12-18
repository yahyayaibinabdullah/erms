"""Show the steps, scan prompts and verified results of a physical scan."""

from functools import partial

from nicegui import ui

from .physical_location_controls import display_location
from .physical_location_views import LINE, MUTED, TILE, action_row, caption, note, technical
from .physical_space_levels import level_icon
from .physical_space_messages import space_text as t

MODES = {"move": "east", "home": "home_work", "relocate": "moving", "only": "crop_free", "tree": "account_tree"}
ACTIONS = {"move": "swap_horiz", "inventory": "fact_check", "reprint": "print", "replace": "find_replace"}
HEADING = "font-semibold text-[15px]"
PANEL = "w-full rounded-xl border border-slate-200 px-3 py-3 items-center gap-3 flex-nowrap"
ITEM = "w-full items-center gap-2 rounded-lg border border-slate-200 p-3"


def picture(key):
    return f"svguse:/static/physical-spaces/scanner.svg#wq-{key}|0 0 208 144"


def illustration(key):
    return ui.icon(picture(key)).props("aria-hidden=true").classes(
        "shrink-0 !w-[112px] !h-[78px] sm:!w-[178px] sm:!h-[123px]"
    )


def header(dialog, node):
    with action_row().classes(LINE + " px-4 sm:px-6 py-4 shrink-0 flex-nowrap"):
        with action_row().classes(TILE + " w-11 h-11"):
            ui.icon("qr_code_scanner", size="27px")
        with action_row().classes("min-w-0 flex-1 gap-1 sm:gap-3 flex-col sm:flex-row sm:items-center"):
            with ui.column().classes("min-w-0 gap-0 sm:flex-1"):
                kicker = ui.label(t("scan_workbench")).classes("text-[13px] text-slate-600 font-medium")
                title = ui.label(t("scan_workbench")).props("role=heading aria-level=2").classes("text-[21px] font-bold leading-tight")
            with action_row().classes("gap-2 items-center text-[13px] text-slate-600 sm:max-w-[40%]"):
                ui.icon(level_icon(node["space_type"]), size="18px", color="primary")
                ui.label((node.get("localized") or node)["name"]).props("dir=auto data-scanner-name").classes("break-words")
                technical(node["code"]).classes("text-blue-800 border border-slate-300 px-1 rounded")
        close = ui.button(icon="close", on_click=dialog.close).props("flat round data-scanner-close")
        close.props["aria-label"] = t("close")
    return title, kicker


def progress(step, inventory):
    keys = ["scanner_space" if inventory else "scanner_destination", "scanner_items", "scanner_badge", "scanner_review"]
    active = ("space", "items", "badge", "review", "done").index(step)
    with action_row().classes("w-full items-center gap-1 sm:gap-2 border-y border-slate-200 px-3 sm:px-6 py-3 bg-slate-50 flex-nowrap"):
        for index, key in enumerate(keys):
            if index:
                ui.element("div").classes("flex-1 border-t border-slate-300")
            color = "bg-primary text-white" if index == active else (
                "bg-teal-100 text-teal-800" if index < active else "bg-white text-slate-500 border border-slate-300"
            )
            with action_row().classes("gap-1 sm:gap-2 items-center flex-col sm:flex-row text-xs sm:text-[13px]") as mark:
                if index == active:
                    mark.props("aria-current=step")
                with action_row().classes("w-[25px] h-[25px] items-center justify-center rounded-full font-semibold " + color):
                    if index < active:
                        ui.icon("check", size="17px")
                    else:
                        ui.label(str(index + 1))
                ui.label(t(key)).classes("font-semibold text-primary" if index == active else "text-slate-600")


def choices(inventory, selected, choose):
    ui.label(t("scanner_scope" if inventory else "scanner_mode")).classes(HEADING)
    keys = ("only", "tree") if inventory else ("move", "home", "relocate")
    with ui.grid(columns=None).classes("w-full gap-2 grid-cols-1 " + ("sm:grid-cols-2" if inventory else "sm:grid-cols-3")):
        for key in keys:
            active = selected == key
            color = "border-primary bg-blue-50 ring-1 ring-primary" if active else "ring-1 ring-slate-300 bg-white"
            with ui.button(on_click=partial(choose, key), color=None).props(
                f"flat no-caps align=start data-scan-option={key} aria-pressed={str(active).lower()}"
            ).classes("border rounded-[10px] !p-3 !items-start " + color):
                with ui.column().classes("w-full gap-1 text-start"):
                    with action_row().classes(LINE + " justify-between text-primary"):
                        ui.icon(MODES[key], size="23px")
                        ui.icon("radio_button_checked" if active else "radio_button_unchecked", size="18px",
                                color="primary" if active else "blue-grey-4")
                    ui.label(t("scanner_" + key if inventory else key)).classes(
                        HEADING + " leading-snug " + ("text-primary" if active else "text-slate-900")
                    )
                    ui.label(t("scanner_" + key + "_hint")).classes("text-slate-600 font-normal text-[13px] leading-snug")


def prompt(step, action, mode, another):
    if step == "badge":
        return "badge", "scanner_badge_title", "scanner_badge_hint", "scanner_badge_label"
    if step == "space":
        if action == "inventory":
            return "inventory", "scan_step_space", "scanner_" + mode + "_label", "scanner_space_label"
        return ("destination", "scan_another" if another else "scanner_destination_title",
                "scanner_home_label" if mode == "home" else "scanner_destination_hint", "scanner_destination_label")
    if action in ("replace", "reprint"):
        return "items", "scan_step_" + step, "scan_input", "scan_input"
    key = "scanner_inventory" if action == "inventory" else "scanner_items"
    return "items", key + "_title", key + "_hint", "scanner_item_label"


def metadata(data):
    inventory = data["action"] == "inventory"
    if inventory or data["action"] == "move":
        mode = ("tree" if data["subtree"] else "only") if inventory else data["mode"]
        with action_row().classes(LINE + " text-sm text-slate-600"):
            ui.icon(MODES[mode], color="primary", size="19px")
            ui.label(t("scanner_" + mode if inventory else mode)).classes("font-semibold")
            if data["space_address"]:
                ui.label("·")
                technical(data["space_address"])
    if data.get("worker"):
        with action_row().classes(LINE + " text-teal-800 text-sm font-medium"):
            ui.icon("verified_user", size="18px")
            ui.label(t("scanner_verified") + " · " + data["worker"]).props("data-scan-worker")


def flags(data):
    for key in ("limited", "manifest_changed", "incomplete"):
        if data.get(key):
            note(t("scan_" + key), warning=True)
    if data.get("unresolved"):
        note(t("scan_unresolved") + " · " + str(data["unresolved"]), warning=True)


def totals(data):
    stats = (("found", "expected", "bg-teal-50 text-teal-800"),
             ("unscanned", "unscanned", "bg-amber-50 text-amber-900"),
             ("elsewhere", "elsewhere", "bg-blue-50 text-blue-800"))
    with ui.grid(columns=3).classes("w-full gap-2").props("data-scan-totals"):
        for key, label, color in stats:
            with ui.column().classes("rounded-lg px-3 py-2 gap-0 " + color):
                ui.label(str(data[key])).classes("text-[22px] font-bold")
                ui.label(t("scan_elsewhere" if label == "elsewhere" else "scanner_" + label)).classes("text-sm font-medium")
    note(t("scanner_inventory_note"))


def receipt(data):
    title = "scan_step_done"
    if data["action"] == "inventory":
        title = "scanner_inventory_saved"
    elif data["action"] == "move":
        title = "scanner_home_saved" if data["mode"] == "home" else "scanner_move_saved"
    with action_row().classes(PANEL + " bg-teal-50"):
        illustration("done")
        with ui.column().classes("gap-1 flex-1 min-w-0"):
            with action_row().classes(LINE + " text-teal-800 text-sm"):
                ui.icon("check_circle", size="19px")
                ui.label(t("scan_step_done"))
            if title != "scan_step_done":
                ui.label(t(title)).classes("text-xl font-bold")
            ui.label(t("scan_count") + " · " + str(data["count"])).classes(MUTED)


def item_icon(kind):
    with action_row().classes(TILE + " w-9 h-9"):
        ui.icon({"box":"inventory_2", "aggregation":"folder"}.get(kind, "place"), size="21px")


def listing(data, pack, correct):
    reviewing = data["step"] in ("review", "done")
    moving = data["action"] == "move"
    with action_row().classes(LINE):
        ui.label(t("scanner_scanned" if not reviewing else "scanner_items")).classes(HEADING)
        if not reviewing:
            ui.label(str(data["count"])).props("data-scan-count").classes(
                "rounded-full bg-blue-50 text-blue-800 font-semibold px-2 text-sm"
            )
    rows = [r for r in data["items"] if reviewing or r["observed_at"]]
    if not rows and not reviewing:
        ui.label(t("scanner_empty")).classes("w-full text-center border border-dashed rounded-lg p-4 " + MUTED)
    for row in rows:
        with action_row().classes(ITEM):
            item_icon(row["kind"])
            with ui.column().classes("flex-1 min-w-[120px] gap-1"):
                technical(row["code"]).classes("font-semibold")
                if row.get("box_code"):
                    technical(row["box_code"]).classes(MUTED)
                for address in dict.fromkeys((row["expected_address"], row["address"], row["destination"])):
                    if address:
                        with action_row().classes("gap-1 items-center " + MUTED):
                            if moving and address == row["destination"]:
                                ui.label(t("scanner_destination"))
                            technical(display_location(address))
            if moving and data["step"] == "items" and row["kind"] == "aggregation" and data["box_choices"]:
                options = {b["id"]: b["code"] for b in data["box_choices"]}
                ui.select(options, value=row["group_box_id"] if row["group_box_id"] in options else None,
                          label=t("group_in_box"), on_change=partial(pack, row["id"])).props(
                          "outlined dense clearable").classes("w-44 max-w-full")
            status = row["outcome"]
            warn = status in ("unscanned", "elsewhere")
            with action_row().classes("items-center rounded-full px-2 py-1 gap-1 text-xs font-semibold " + (
                    "bg-amber-50 text-amber-900" if warn else "bg-teal-50 text-teal-800")):
                ui.icon("warning_amber" if warn else "check_circle", size="15px")
                ui.label(t("scan_" + status if status else "scan_accepted"))
            if correct and warn and row["kind"] == "aggregation":
                ui.button(t("scan_correct"), on_click=partial(correct, row["id"])).props("flat no-caps")


def effects(result):
    if result.get("old_code"):
        technical(result["old_code"] + " → " + result["replacement_code"])
    with action_row().classes(LINE + " font-semibold"):
        ui.label(t("scanner_changes"))
        ui.badge(str(result["count"]))
    for item in result["items"]:
        with action_row().classes(ITEM + " !items-start flex-nowrap"):
            item_icon(item["kind"])
            with ui.column().classes("min-w-0 flex-1 gap-1"):
                technical(item["code"]).classes("font-semibold")
                for side in ("current", "assigned"):
                    fields = (side + "_address", side + "_box_code")
                    before, after = [tuple(item[state].get(f) for f in fields) for state in ("before","after")]
                    with action_row().classes(LINE + " text-[13px] text-slate-600"):
                        ui.label(caption(side)).classes("font-medium sm:w-32")
                        technical(" · ".join(filter(None, (display_location(before[0]), before[1]))))
                        if before == after:
                            ui.label(t("loc_unchanged"))
                        else:
                            ui.icon("arrow_forward", size="16px").classes("rtl:rotate-180")
                            technical(" · ".join(filter(None, (display_location(after[0]), after[1])))).classes("text-blue-800 font-semibold")
                if item.get("inherited_count"):
                    ui.label(t("affected_locations") + " · " + str(item["inherited_count"]))
                    for row in item["inherited"]:
                        ui.label(row["number"] + " · " + row["title"])
    for space in result.get("spaces", []):
        with action_row().classes(ITEM + " text-sm text-slate-600"):
            technical(space["address"]).classes("font-medium")
            for key in ("occupied", "reserved", "available"):
                before, after = space["before"][key], space["after"][key]
                if before is not None and after is not None:
                    ui.label(t(key))
                    technical(f"{before} → {after}")
