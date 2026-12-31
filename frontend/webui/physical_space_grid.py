"""Show a page of immediate children in physical storage order."""

from functools import partial

from nicegui import ui

from .i18n_catalogue import strip_diagnostic_metadata
from .physical_space_capacity import COLORS, swatch
from .physical_space_levels import level_icon
from .physical_space_messages import space_text as t


GRID_SIZE = 24


def _states(child):
    if child["space_type"] != "slot":
        return ()
    if child.get("occupied") is None or child.get("reserved") is None:
        return ("unknown",)
    return tuple(k for k in ("occupied", "reserved") if child[k]) or ("available",)


def _markers(states):
    for state in states:
        if state == "unknown":
            ui.icon("help_outline", size="15px", color="blue-grey").props("aria-hidden=true")
        else:
            swatch(state)


def _child(child, tiles, choose):
    kind, code = child["space_type"], child["code"]
    name = (child.get("localized") or child)["name"]
    states = _states(child)
    hint = " · ".join([name, code, *(strip_diagnostic_metadata(t(k)) for k in states)])
    with ui.button(on_click=partial(choose, child["id"]), color="blue-grey-2").props(
            f'outline dense no-caps data-space-child={kind}').classes(
            "w-full min-w-0 rounded-lg hover:text-primary " +
            ("min-h-[54px] px-2" if tiles else "min-h-[38px] px-1")) as button:
        button.props["aria-label"] = hint
        button.tooltip(hint)
        if tiles:
            with ui.grid(columns="auto minmax(0,1fr) auto").classes("w-full items-center gap-2 text-start"):
                with ui.element("div").classes("grid place-items-center rounded-md bg-blue-50 w-8 h-8"):
                    ui.icon(level_icon(kind), size="19px", color="primary")
                with ui.column().classes("min-w-0 gap-0 leading-tight items-start"):
                    ui.label(name).props("dir=auto").classes("w-full truncate font-semibold text-slate-900")
                    ui.label(code).props("dir=ltr").classes("max-w-full truncate text-xs text-slate-600")
                with ui.row().classes("detail-action-row items-center gap-1"):
                    _markers(states)
                    ui.icon("chevron_right", size="18px", color="primary").classes("rtl:-scale-x-100")
        else:
            with ui.row().classes("detail-action-row w-full flex-nowrap justify-center items-center gap-1.5"):
                if states:
                    _markers(states)
                else:
                    ui.icon(level_icon(kind), size="17px", color="primary")
                ui.label(code).props("dir=ltr").classes("truncate text-[13px] font-semibold text-primary")


def page_controls(page, total, change, size=GRID_SIZE, *, captions=False, show_four=False):
    pages = (total + size - 1) // size
    if pages <= 1:
        return
    with ui.row().classes("detail-action-row w-full items-center justify-between gap-2").props("data-space-pages"):
        ui.label(t("grid_range", start=f"{page*size+1:,}", end=f"{min(total,(page+1)*size):,}",
                   total=f"{total:,}")).classes("text-sm text-slate-600")
        with ui.row().classes("detail-action-row items-center gap-1"):
            def arrow(key, icon, index):
                b = ui.button(icon=None if captions else icon, on_click=partial(change, index)).props(
                    f"flat dense no-caps data-space-{key}")
                b.props["aria-label"] = strip_diagnostic_metadata(t(key))
                if captions:
                    with b, ui.row().classes("detail-action-row flex-nowrap items-center gap-1"):
                        ui.icon(icon, size="20px").props("aria-hidden=true").classes(
                            "rtl:-scale-x-100 " + ("order-last" if key == "next" else ""))
                        ui.label(t(key)).classes("max-sm:hidden")
                else:
                    b.classes("rtl:-scale-x-100")
                b.tooltip(t(key))
                b.set_enabled(0 <= index < pages)

            arrow("previous", "chevron_left", page-1)
            indices = range(pages) if show_four and pages <= 4 else range(max(0, page-1), min(pages, page+2))
            for index in indices:
                b = ui.button(str(index+1), on_click=partial(change, index)).classes("min-w-8 rounded-md")
                b.props("dense " + ("unelevated aria-current=page" if page == index else "flat"))
                b.props["aria-label"] = strip_diagnostic_metadata(t("page", number=index+1))
            arrow("next", "chevron_right", page+1)


def child_grid(data, page, choose, change):
    children = data["items"]
    total = data.get("total", len(children))
    with ui.row().classes("detail-action-row w-full items-center justify-between gap-1"):
        ui.label(t("contents")).classes("text-base font-bold")
        if children:
            kind = children[0]["space_type"]
            noun = kind if total == 1 else "shelves" if kind == "shelf" else kind + "s"
            name = strip_diagnostic_metadata(t(noun)).lower()
            ui.label(t("wizard_children", number=f"{total:,}", kind=name)).classes("text-[13px] text-slate-600")
    if not children:
        ui.label(t("no_children")).classes("text-sm text-slate-600")
        return
    tiles = total <= 4 or kind in ("building", "floor", "room", "bay")
    columns = ("grid-cols-1 sm:grid-cols-2" if tiles else
               "grid-cols-3 sm:grid-cols-4 xl:grid-cols-6" if kind == "slot" else
               "grid-cols-3 sm:grid-cols-4 xl:grid-cols-5")
    with ui.grid().classes(f"w-full min-w-0 gap-2 {columns}").props("data-space-grid"):
        for child in children:
            _child(child, tiles, choose)
    page_controls(page, total, change)
    if kind == "slot":
        with ui.row().classes("detail-action-row items-center gap-3 text-xs text-slate-600"):
            for state in COLORS:
                with ui.grid(columns="auto 1fr").classes("gap-1.5 items-center"):
                    swatch(state)
                    ui.label(t(state))
