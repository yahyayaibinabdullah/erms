"""Show one authorized page of boxes, locations and capacity."""

from functools import partial

from nicegui import ui

from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .physical_holdings import full_badge
from .physical_space_grid import page_controls
from .physical_space_messages import space_text as t
from .physical_space_review import aggregation_count


SIZE = 5
COLUMNS = ("grid w-full items-center gap-x-3.5 px-3.5 "
           "md:grid-cols-[minmax(0,1.04fr)_minmax(0,1.13fr)_minmax(0,1.13fr)_minmax(0,.81fr)_17px]")
MUTED = "text-[12.5px] text-[#52637b] leading-normal"
COLORS = {"occupied": "#2291db", "reserved": "#e7a133", "available": "#dfe8f1"}


def box_count(number):
    if number in (1, 2):
        return t("directory_one" if number == 1 else "directory_two")
    return t("directory_few" if 3 <= number % 100 <= 10 else "directory_other", number=f"{number:,}")


def picture(box, size="clamp(30px,6vw,47px)"):
    variant = "closed" if box.get("restricted") or box.get("full") else "packed" if box.get("occupied") else "empty"
    ui.icon(f"svguse:/static/physical-spaces/box-directory.svg#{variant}|0 0 82 72", size=size).props(
        f"aria-hidden=true data-box-picture={variant}").classes("shrink-0").style("height:0.878em")


def legend(counts=None):
    with ui.row().classes("detail-action-row items-center gap-x-4 gap-y-1 " + MUTED):
        for key, color in COLORS.items():
            with ui.row().classes("detail-action-row items-center gap-1.5"):
                ui.element("span").classes("size-[9px] rotate-45 rounded-sm" if key == "reserved" else
                                           "size-[10px] rounded-[3px]").style(f"background:{color}")
                ui.label(t(key) if counts is None else f"{counts[key]:,} {t(key)}")


def capacity(box, *, detail=False):
    with ui.column().classes("w-full min-w-0 gap-1.5").props("data-box-capacity"):
        if box.get("restricted"):
            full_badge(box)
            with ui.grid(columns="auto minmax(0,1fr)").classes("items-center gap-1 " + MUTED):
                ui.icon("lock_outline", size="16px").props("aria-hidden=true")
                ui.label(t("holdings_partial" if box["has_visible"] else "holdings_restricted"))
            return
        occupied, reserved, limit = box["occupied"], box["reserved"], box["box_limit"]
        used = occupied + reserved
        if limit is None:
            ui.label(aggregation_count(used) if used else t("loc_empty")).classes("font-semibold")
            ui.label(t("directory_no_limit")).classes(MUTED)
            return
        with ui.row().classes("detail-action-row items-center gap-1.5"):
            ui.label(t("directory_fraction", count=used, limit=limit)).classes("font-semibold")
            full_badge(box)
            if not used:
                ui.label(t("loc_empty")).classes(MUTED)
        counts = dict(occupied=occupied, reserved=reserved, available=max(0, limit-used))
        segmented = max(used, limit) <= 12
        with ui.row().classes("detail-action-row w-full flex-nowrap gap-1").props("role=img data-box-meter") as meter:
            meter.props["aria-label"] = strip_diagnostic_metadata(t("directory_meter", **counts))
            # Keep the bar small when the Site permits many aggregations in a box.
            for key, number in counts.items():
                if not number:
                    continue
                fill = COLORS[key]
                if key == "reserved":
                    fill = "repeating-linear-gradient(120deg, transparent 0 4px, #ffffff59 4px 6px)," + fill
                for _ in range(number if segmented else 1):
                    ui.element("span").classes("h-[7px] rounded-[3px]").style(
                        f"flex:{1 if segmented else number};background:{fill}")
        if detail:
            legend(counts)


def _location(box, side, caption):
    address = box[side + "_address"]
    with ui.column().props(f"data-box-location={side}").classes(
            "min-w-0 gap-0.5 max-md:row-start-2 max-md:self-start " +
            ("max-md:col-span-2" if side == "current" else "")):
        ui.label(caption).classes("md:hidden text-xs text-slate-600")
        if address == "In storage transit":
            ui.label(t("mo_transit")).classes("text-primary font-semibold")
        elif side == "assigned" and not address:
            ui.label(t("holdings_unassigned")).classes(MUTED)
        elif side == "current" and (not address or address == box["assigned_address"]):
            with ui.grid(columns="auto minmax(0,1fr)").classes(
                    "items-center gap-1.5 text-[13px] font-medium " +
                    ("text-[#087864]" if address else "text-[#915500]")):
                ui.icon("check_circle_outline" if address else "schedule", size="16px").props("aria-hidden=true")
                ui.label(t("directory_same" if address else "awaiting_placement"))
        else:
            ui.label(box[side + "_name"]).classes("font-semibold").props("dir=auto")
            # Keep each level code together when a long address wraps.
            with ui.element("div").classes("max-w-full max-lg:tracking-[-0.2px] " + MUTED).props("dir=ltr data-box-address"):
                parts = address.split("/")
                for index, part in enumerate(parts):
                    ui.label(part + ("/" if index < len(parts)-1 else "")).classes("inline-block max-w-full")


def _row(box, labels, open_box):
    with ui.button(color=None, on_click=partial(open_box, box["id"])).props(
            "flat no-caps aria-haspopup=dialog data-box-row").classes(
            "group w-full rounded-none hover:bg-[#f3f9ff] p-0 text-[#182238]"):
        with ui.element("div").classes(COLUMNS + " min-h-[72px] py-3 text-start font-normal text-sm "
                "border-t border-[#dce5ef] [overflow-wrap:anywhere] max-md:gap-y-3 max-md:gap-x-1.5 max-md:px-2.5 "
                "max-md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)_12px]"):
            with ui.grid(columns="auto minmax(0,1fr)").classes("items-center min-w-0 gap-2 max-sm:gap-1"):
                picture(box)
                with ui.column().classes("min-w-0 gap-0.5"):
                    ui.label(box["code"]).props("dir=ltr data-box-code").classes(
                        "text-base max-sm:text-sm font-bold text-[#1077bf] group-hover:underline")
                    ui.label(box["external_reference"] or t("directory_no_reference")).props(
                        "dir=auto data-box-reference").classes("max-w-full " + MUTED)
            for side in ("assigned", "current"):
                _location(box, side, labels[side])
            with ui.element("div").classes("w-full max-w-[165px] max-md:row-start-1 max-md:col-start-2"):
                capacity(box)
            ui.icon("chevron_right", size="20px").props("aria-hidden=true").classes(
                "text-primary rtl:-scale-x-100 max-md:row-start-1 max-md:col-start-3")


def directory(data, page, order, change, open_box):
    if not data["items"]:
        ui.label(t("no_boxes")).classes("w-full text-center py-6 text-slate-600")
        return
    total = data["total"]
    labels = {"code": t("directory_box"), "assigned": render_message("entity_metadata.field.assigned_location"),
              "current": render_message("entity_metadata.field.current_location"), "capacity": t("directory_capacity")}
    icons = {"assigned": "home", "current": "place", "capacity": "speed"}
    with ui.row().classes("detail-action-row w-full items-center justify-between gap-2"):
        ui.label(box_count(total)).classes("text-base font-bold").props("role=heading aria-level=2 aria-live=polite")
        with ui.button(t("holdings_sort"), icon="sort").props("flat dense no-caps").classes("md:hidden"), ui.menu():
            for key, label in labels.items():
                for desc in (False, True):
                    ui.menu_item(label + (" ↓" if desc else " ↑"), on_click=partial(change, 0, (key, desc)))
        legend()
    with ui.column().classes("w-full gap-0 overflow-hidden rounded-[10px] border border-[#dce5ef]"):
        with ui.element("div").classes(COLUMNS + " min-h-[43px] bg-[#edf6fd] text-[#345774] max-md:hidden"):
            for key, label in labels.items():
                active = key == order[0]
                icon = ("arrow_downward" if order[1] else "arrow_upward") if active else "unfold_more"
                with ui.button(color=None, on_click=partial(change, 0, (key, active and not order[1]))).props(
                        f"flat dense no-caps data-box-sort={key} aria-pressed={str(active).lower()}").classes(
                        "justify-self-start text-[13px] font-semibold px-0"):
                    with ui.row().classes("detail-action-row items-center gap-1 flex-nowrap"):
                        if key in icons:
                            ui.icon(icons[key], size="16px").props("aria-hidden=true")
                        ui.label(label)
                        ui.icon(icon, size="15px").classes("text-primary" if active else "text-slate-500")
        for box in data["items"]:
            _row(box, labels, open_box)
        if total > SIZE:
            with ui.element("div").classes("w-full border-t border-[#dce5ef] px-3 py-2"):
                page_controls(page, total, change, SIZE, captions=True)
