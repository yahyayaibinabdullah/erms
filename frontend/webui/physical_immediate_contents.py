"""Show the authorized holdings of a terminal space."""

import asyncio
from functools import partial

from nicegui import ui

from .i18n_catalogue import strip_diagnostic_metadata
from .physical_box_directory import picture
from .physical_holdings import SIZE, _aggregation_details, full_badge
from .physical_location_views import action_row
from .physical_space_capacity import swatch
from .physical_space_grid import page_controls
from .physical_space_messages import space_text as t

CLAIMS = (("present", "occupied"), ("home", "reserved"))
COLUMNS = "minmax(0,1fr) clamp(61px,10vw,96px) clamp(61px,10vw,96px) 16px"


async def read_contents(api, key, page):
    """Read the two authorized pages. Do not query each box or aggregation separately."""
    path = f"/api/v1/physical-spaces/nodes/{key}/holdings"
    boxes, units = await asyncio.gather(
        *(
            api.request("GET", path, params=dict(view=view, sort="code", offset=page * SIZE, limit=SIZE))
            for view in ("boxes", "aggregations")
        )
    )
    return boxes["items"], units["items"], boxes["totals"]


def grouped_rows(boxes, units):
    """Use a visible container only for the side that is in this space."""
    members = {box["id"]: [] for box in boxes}
    other = []
    for unit in units:
        containers = {
            unit[side].get("box_id")
            for side, claim in (("current", "present"), ("assigned", "home"))
            if unit[claim]
        }
        key = next(iter(containers)) if len(containers) == 1 else None
        members.get(key, other).append(unit)
    return [(box, members[box["id"]]) for box in boxes], other


def _row(item, open_item, *, nested=False, children=None):
    box = item["kind"] == "box"
    with ui.grid(columns="auto minmax(0,1fr)").classes("w-full items-center gap-0 hover:bg-blue-50"):
        if children is not None:

            def toggle():
                children.set_visibility(not children.visible)
                expand.props["aria-expanded"] = str(children.visible).lower()
                expand.props["aria-label"] = strip_diagnostic_metadata(
                    t("bulk_collapse" if children.visible else "bulk_expand", code=item["code"])
                )
                expand.props["icon"] = "expand_more" if children.visible else "chevron_right"
                expand.classes(toggle="rtl:-scale-x-100")

            expand = ui.button(icon="expand_more", on_click=toggle).props(
                "round dense flat aria-expanded=true data-contents-toggle"
            )
            expand.props["aria-label"] = strip_diagnostic_metadata(t("bulk_collapse", code=item["code"]))
        else:
            ui.element("div").classes("w-0")
        with (
            ui.button(on_click=open_item)
            .props(f"flat no-caps align=start aria-haspopup=dialog data-contents-{item['kind']}")
            .classes("w-full min-w-0 px-1 sm:px-2 py-2 text-start")
        ):
            # Keep the status cells the same width with or without the disclosure button.
            with ui.grid(columns=COLUMNS).classes("w-full items-center gap-1"):
                with action_row().classes("items-center flex-nowrap min-w-0 gap-2"):
                    if nested:
                        ui.element("span").classes(
                            "shrink-0 w-4 sm:w-10 h-4 self-start border-s border-b border-slate-300 rounded-es-md ms-2"
                        )
                    if box:
                        picture(dict(item, occupied=True), size="38px")
                    else:
                        with ui.element("span").classes(
                            "shrink-0 grid place-items-center bg-blue-50 rounded-lg w-8 h-8 max-sm:hidden"
                        ):
                            ui.icon("folder", size="18px")
                    with ui.column().classes("min-w-0 gap-0.5 items-start"):
                        ui.label(item["code"]).props("dir=ltr").classes("max-w-full text-sm font-bold break-all")
                        if box:
                            with action_row().classes("items-center gap-2"):
                                ui.label(t("holdings_box")).classes("text-xs text-slate-600")
                                full_badge(item)
                        else:
                            ui.label(item["title"]).props("dir=auto").classes(
                                "max-w-full text-xs font-medium text-slate-600 break-words"
                            )
                            if not nested:
                                for side, claim in (("current", "present"), ("assigned", "home")):
                                    if item[claim] and item[side].get("box_code"):
                                        with action_row().classes("gap-1 text-xs text-slate-600"):
                                            ui.label(t(side + "_box"))
                                            ui.label(item[side]["box_code"]).props("dir=ltr")
                for flag, label in CLAIMS:
                    with ui.element("span").classes("grid place-items-center"):
                        if item[flag]:
                            ui.icon(
                                "check_circle_outline",
                                size="20px",
                                color="primary" if flag == "present" else "amber-9",
                            )
                            ui.label(t(label)).classes("sr-only")
                        else:
                            ui.label("—").classes("text-slate-400")
                ui.icon("chevron_right", size="16px").classes("rtl:-scale-x-100")


def immediate_contents(browser, node, data, page, revision, change):
    boxes, units, totals = data
    groups, other = grouped_rows(boxes, units)
    with action_row().classes("w-full items-center justify-between gap-2"):
        ui.label(t("contents")).classes("text-base font-bold")
        with action_row().classes("items-center gap-2 text-sm text-slate-600"):
            for kind in ("boxes", "aggregations"):
                ui.label(t("boxes" if kind == "boxes" else "holdings_aggregations"))
                ui.badge(str(totals[kind]), color="blue-1", text_color="blue-10")
    if not boxes and not units:
        ui.label(t("no_holdings"))
    else:

        def unit_row(item, nested=False):
            _row(item, partial(_aggregation_details, browser, node, item, revision), nested=nested)

        with (
            ui.column()
            .props("data-immediate-list")
            .classes("w-full gap-0 rounded-lg border border-slate-200 overflow-hidden divide-y divide-slate-200")
        ):
            with ui.grid(columns=COLUMNS).classes(
                "w-full items-center bg-sky-50 text-sky-900 text-xs font-semibold gap-1 px-2 py-2"
            ):
                ui.label(t("bulk_content"))
                for _, label in CLAIMS:
                    with action_row().classes("justify-center items-center gap-1.5"):
                        swatch(label)
                        ui.label(t(label))
            for box, children in groups:
                with ui.column().classes("w-full gap-0 bg-slate-50") as group:
                    child_host = ui.column().classes("w-full gap-0 bg-white divide-y divide-slate-200")
                    _row(
                        box,
                        partial(browser.box_details, node, box["id"], revision),
                        children=child_host if children else None,
                    )
                    child_host.move(group)
                    with child_host:
                        for item in children:
                            unit_row(item, True)
            for item in other:
                unit_row(item)
    page_controls(page, max(totals["boxes"], totals["aggregations"]), change, SIZE)
