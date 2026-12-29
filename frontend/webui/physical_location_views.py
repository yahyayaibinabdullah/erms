"""Show the common parts of the placement dialogs."""

from functools import partial

from nicegui import ui

from .i18n_catalogue import render_message
from .physical_space_capacity import _level_picture
from .physical_space_levels import level_icon
from .physical_space_messages import space_text as t

CARD = "w-full !max-w-[750px] !max-h-[92vh] flex-nowrap gap-0 p-0 rounded-xl overflow-hidden"
BODY = "w-full min-h-0 flex-nowrap gap-3 overflow-y-auto px-4 sm:px-6 py-4"
FOOT = "detail-action-row w-full shrink-0 items-center justify-between gap-2 border-t border-slate-200 px-4 sm:px-6 py-3"
LINE = "w-full items-center gap-2"
TILE = "items-center justify-center shrink-0 bg-blue-50 text-primary rounded-lg"
GROUP = "w-full rounded-lg border border-slate-200 gap-2 p-3"
PRIMARY = 'unelevated no-caps padding="8px 16px"'
OUTLINE = 'outline no-caps padding="6px 12px"'
FLAT = "flat dense no-caps"
MUTED = "text-slate-600 text-sm"
PACK = "svguse:/static/physical-spaces/packing.svg#pack|0 0 116 94"


def action_row():
    """Keep the reading order for the content and the button icons."""
    return ui.row().classes("detail-action-row")


def technical(text):
    return ui.label(text).props("dir=ltr").classes("font-mono break-all text-start")


def caption(side):
    return render_message("entity_metadata.field.current_location" if side == "current"
                          else "entity_metadata.field.assigned_location")


def location_line(code, address):
    from .physical_location_controls import display_location

    with action_row().classes("items-baseline min-w-0 gap-x-1 gap-y-0"):
        if code and code != address:
            ui.label(code).props("dir=auto").classes("break-words")
            ui.label("·").props("aria-hidden=true")
        technical = address and address not in ("Missing", "Outside registered spaces", "Awaiting box placement")
        ui.label(display_location(address)).props("dir=ltr" if technical else "dir=auto").classes("break-words")


def header(dialog, title, code, *, box=False):
    with action_row().classes(LINE + " flex-nowrap px-4 sm:px-6 pt-4 pb-3 shrink-0"):
        with action_row().classes(TILE + " w-12 h-12"):
            ui.icon("inventory_2" if box else "place", size="26px")
        with ui.column().classes("gap-0 flex-1 min-w-0"):
            ui.label(title).props("role=heading aria-level=2").classes("text-xl font-bold leading-tight")
            with action_row().classes("gap-1 items-baseline " + MUTED):
                ui.label(t("holdings_box" if box else "holdings_aggregation"))
                if code:
                    ui.label("·")
                    technical(code)
        close = ui.button(icon="close", on_click=dialog.close).props("round flat")
        close.props["aria-label"] = t("close")
        return close


def note(text, *, warning=False):
    color = (
        "border-amber-200 bg-amber-50 text-amber-900" if warning else "border-blue-100 bg-blue-50 text-blue-900"
    )
    with action_row().classes("w-full gap-2 flex-nowrap rounded-lg border p-3 items-start " + color):
        ui.icon("warning_amber" if warning else "info_outline", size="20px")
        ui.label(text).classes("flex-1 min-w-0 text-sm")


def fact(label, value, *, code=False):
    with action_row().classes(LINE + " justify-between text-sm"):
        ui.label(label).classes("text-slate-600")
        (technical(value) if code else ui.label(str(value))).classes("font-semibold")


def picture(level, size="92px", *, occupied=False):
    source = PACK if level == "box" else _level_picture(level, occupied)
    ui.icon(source, size=size).props(f"aria-hidden=true data-location-art={level}").classes("shrink-0")


def packing_picture(packed, size="54px"):
    """Use the closed box when the worker cannot see its contents."""
    from .physical_box_directory import picture as box_picture

    box_picture({"restricted": packed is None, "occupied": packed}, size=size)


def hero(row, path=None, up=None, change=None, *, action=None):
    with action_row().classes(GROUP + " items-center bg-slate-50 gap-3"):
        picture(row["space_type"], occupied=bool(row.get("slot_box")))
        with ui.column().classes("min-w-[140px] flex-1 gap-1"):
            if path:
                with action_row().classes(LINE + " gap-0 text-sm"):
                    ui.button(t("sites"), icon=level_icon("site"), on_click=partial(up, 0)).props(FLAT)
                    for i, part in enumerate(path, 1):
                        ui.icon("chevron_right", size="17px").classes("rtl:-scale-x-100 text-slate-400")
                        if i == len(path):
                            technical(part["code"]).classes("font-semibold").props("aria-current=location")
                        else:
                            ui.button(part["code"], on_click=partial(up, i)).props(FLAT + " dir=ltr")
            name = row["name"]
            if not path and row.get("site_name") and row["space_type"] != "site":
                name = row["site_name"] + " · " + name
            ui.label(name).props("dir=auto").classes("text-lg font-bold leading-tight break-words")
            if not path or row["is_terminal"]:
                technical(row["address"]).classes("text-primary text-sm")
            usage = {"not_used": "loc_direct", "required": "wizard_boxes_required", "optional": "loc_optional"}
            with action_row().classes("items-center gap-x-4 gap-y-1 " + MUTED):
                for icon, text in (
                    ("security", row["ceiling"]),
                    (
                        "inventory_2",
                        t("wizard_per_slot" if row["space_type"] == "slot" else usage[row["box_usage"]]),
                    ),
                ):
                    with action_row().classes("gap-1 items-center"):
                        ui.icon(icon, size="16px").classes("text-primary")
                        ui.label(text)
        if action:
            action()
        if change:
            ui.button(t("loc_change"), icon="edit", on_click=change).props(FLAT)


def pager(page, more, load):
    if page or more:
        with action_row().classes("gap-1 items-center"):
            for key, icon, step, enabled in (
                ("previous", "chevron_left", -1, page > 0),
                ("next", "chevron_right", 1, more),
            ):
                btn = (
                    ui.button(icon=icon, on_click=partial(load, page + step))
                    .props("round flat dense")
                    .classes("rtl:-scale-x-100")
                )
                btn.props["aria-label"] = t(key)
                btn.set_enabled(enabled)


def plural(level):
    return t("shelves" if level == "shelf" else level + "s")


def node_card(row, select, *, search=False, blocked=None, selected=None):
    level = row["space_type"]
    slot = level == "slot" and not search
    code = row["address"] if search else row["code"]
    with (
        ui.card().props("flat bordered").classes("w-full min-w-0 rounded-lg p-0 overflow-hidden"),
        ui.button(on_click=partial(select, row))
        .props("flat no-caps align=start")
        .classes("w-full h-full min-w-0 p-2 hover:bg-blue-50") as action,
    ):
        action.props["aria-label"] = code + " · " + row["name"]
        if selected is not None:
            action.props(f'data-space-choice={level} aria-pressed={str(selected).lower()}')
            if selected:
                action.classes("bg-blue-50 border border-primary rounded-lg")
        with action_row().classes(LINE + " flex-nowrap text-start"):
            if not slot:
                if selected is not None:
                    picture(level, "44px" if search else "52px", occupied=level!="slot" or bool(row.get("slot_box")))
                elif level == "site":
                    picture(level, "60px")
                else:
                    with action_row().classes(TILE + " w-10 h-10"):
                        ui.icon(level_icon(level), size="22px")
            with ui.column().classes("flex-1 min-w-0 gap-0"):
                if slot:
                    with action_row().classes("items-center gap-1"):
                        ui.icon("lock" if blocked else "inventory_2" if row.get("slot_box") else level_icon("slot"), size="17px")
                        technical(code).classes("font-semibold")
                    state = row.get("slot_box") or t(
                        "reserved"
                        if row["available"] == 0
                        else "unknown" if row["available"] is None else "loc_empty"
                    )
                    if selected is None:
                        ui.label(t(blocked) if blocked else state).classes(MUTED)
                    else:
                        _placement_status(row)
                else:
                    ui.label(row["name"]).props("dir=auto").classes("font-semibold text-slate-900 break-words")
                    with action_row().classes("items-center gap-1 " + MUTED):
                        technical(code)
                        if not search and row.get("child_type"):
                            child = t(row["child_type"]) if row["child_count"] == 1 else plural(row["child_type"])
                            ui.label("· " + str(row["child_count"]) + " " + child.lower())
                    if selected is not None and row["is_terminal"]:
                        _placement_status(row)
                    if blocked and (selected is None or row.get("available")):
                        ui.label(t(blocked)).classes(MUTED)
            if selected:
                ui.icon("check_circle_outline", size="17px", color="primary")
            if not slot and (selected is None or (not search and not row["is_terminal"])):
                ui.icon("chevron_right", size="20px").classes("rtl:-scale-x-100")
    action.set_enabled(not blocked)


def _placement_status(row):
    from .physical_space_capacity import swatch

    with action_row().classes("items-center gap-1.5 text-xs text-slate-600"):
        if not row["active"]:
            ui.label(t("inactive"))
        elif row.get("slot_box"):
            swatch("occupied")
            ui.label(t("occupied"))
        elif row["available"] is None:
            ui.label(t("unknown"))
        elif row["space_type"] == "slot" and not row["available"]:
            swatch("reserved")
            ui.label(t("reserved"))
        else:
            swatch("available" if row["available"] else "occupied")
            ui.label(t("available") + " · " + str(row["available"]))
