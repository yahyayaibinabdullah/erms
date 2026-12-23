"""Show box capacity and the selected aggregations."""

from nicegui import ui

from .physical_box_directory import picture
from .physical_location_views import action_row
from .physical_space_messages import space_text as t
from .physical_space_review import aggregation_count

SMALL = "text-xs text-[#52637b] leading-normal"
PANEL = "w-full gap-0 rounded-[10px] overflow-hidden border border-[#d3e3f3] shrink-0"
BUTTON = 'outline no-caps no-wrap padding="7px 11px"'
FLAT = "flat dense no-caps"
TITLE = "text-[15px] font-bold"


def heading(review, done, close):
    with action_row().classes(
        "w-full items-center flex-nowrap gap-3 px-3 sm:px-6 py-4 border-b border-slate-200"
    ):
        icon = "check" if done else "visibility" if review else "add_box"
        ui.icon(icon, size="23px").classes("rounded-xl p-2.5 bg-sky-100 text-primary").props(
            "aria-hidden=true"
        )
        ui.label(t("pack_done" if done else "pack_review" if review else "pack_item")).classes(
            "flex-1 text-xl font-bold leading-tight"
        ).props("role=heading aria-level=2")
        if not done:
            with action_row().classes("max-sm:hidden items-center gap-2 text-xs font-medium me-2"):
                for step, label in enumerate(("loc_select", "scanner_review"), 1):
                    active = step == 1 + int(review)
                    if step == 2:
                        ui.element("span").classes("w-5 h-px bg-slate-300")
                    with action_row().classes("items-center gap-1.5") as group:
                        circle = "grid place-items-center size-6 rounded-full font-semibold "
                        if step == 1 and review:
                            ui.icon("check", size="16px").classes(circle + "bg-emerald-50 text-teal-700")
                        else:
                            ui.label(str(step)).classes(
                                circle
                                + (
                                    "bg-primary text-white"
                                    if active
                                    else "border border-slate-200 text-slate-600"
                                )
                            )
                        if active:
                            group.props("aria-current=step")
                        ui.label(t(label)).classes(
                            "text-primary font-semibold" if active else "text-slate-600"
                        )
        ui.button(icon="close", on_click=close).props("flat dense round").props["aria-label"] = t("close")


def projection(box, used, added, selected, done):
    limit = box["box_limit"]
    if used is None:
        with action_row().classes("items-center justify-center gap-1 " + SMALL):
            ui.icon("lock_outline", size="17px")
            ui.label(t("holdings_restricted"))
            if box["full"]:
                ui.label(t("full")).classes("font-bold")
        return
    after = used + added
    total = t("directory_fraction", count=after, limit=limit) if limit else str(after)
    if done:
        ui.label(total if limit else aggregation_count(after)).classes("text-base font-bold self-center")
    else:
        with ui.grid(columns="1fr auto 1fr auto 1.35fr").classes("w-full items-center gap-1 text-center"):
            for caption, number, color in (
                ("pack_in", used, "text-slate-900"),
                ("pack_selected" if added == selected else "pack_new_claims", added, "text-primary"),
                ("pack_after", total, "text-teal-700"),
            ):
                if caption != "pack_in":
                    ui.icon("add" if caption == "pack_selected" else "arrow_forward", size="17px").classes(
                        "text-slate-600 mt-3 rtl:-scale-x-100"
                    )
                with ui.column().classes("w-full items-center gap-0"):
                    ui.label(t(caption)).classes(SMALL + " font-medium")
                    ui.label(str(number)).classes("text-[19px] leading-snug font-bold " + color)
    if limit:
        with action_row().classes("w-full flex-nowrap gap-1").props("aria-hidden=true"):
            for count, color in ((used, "#268bd2"), (added, "#1cb49e"), (limit - after, "#dbe6ef")):
                if count > 0:
                    segments = count if limit <= 12 else 1
                    for _ in range(segments):
                        ui.element("span").classes("rounded h-1.5").style(
                            f"background:{color};flex:{count/segments}"
                        )
    hint = (
        t("pack_available", count=limit - after)
        if limit and after < limit
        else (
            t("full" if done else "pack_filled")
            if limit
            else (
                t("pack_limit")
                if not done and not box.get("site_id") and not box.get("current_space_id")
                else t("directory_no_limit")
            )
        )
    )
    ui.label(hint).classes(SMALL + " text-center self-center")


def summary(box, used, added, selected, done=False):
    reached = used is not None and box["box_limit"] and used + added >= box["box_limit"]
    with ui.grid().classes(
        PANEL + " grid-cols-1 sm:grid-cols-[1.08fr_1fr] gap-3 items-center bg-[#f6faff] p-3.5"
    ):
        with ui.grid(columns="auto minmax(0,1fr)").classes("items-center gap-3"):
            picture(
                dict(box, full=box["full"] or reached, restricted=used is None, occupied=used or added),
                "72px",
            )
            with ui.column().classes("gap-1 min-w-0"):
                ui.label(t("pack_destination")).classes(SMALL)
                ui.label(box["code"]).props("dir=ltr").classes("text-xl leading-tight font-bold break-all")
                if box.get("current_address"):
                    if box.get("current_name"):
                        ui.label(box["current_name"]).props("dir=auto").classes(SMALL)
                    ui.label(box["current_address"]).props("dir=ltr").classes(SMALL + " break-all")
                else:
                    with action_row().classes(
                        "gap-1 flex-nowrap items-center rounded-md bg-amber-100 text-amber-900 px-2 py-1"
                    ):
                        ui.icon("schedule", size="14px")
                        ui.label(t("awaiting_placement")).classes("text-xs font-medium")
        with (
            ui.column()
            .classes("w-full gap-1 sm:border-s sm:ps-4 border-slate-200")
            .props("aria-live=polite data-pack-summary")
        ):
            projection(box, used, added, selected, done)


def pager(page, total, more, navigate, size):
    if not page and not more and total is None:
        return
    with action_row().classes("items-center gap-1"):
        if total:
            ui.label(
                t("pack_range", start=page * size + 1, end=min((page + 1) * size, total), count=total)
            ).classes(SMALL)
        for step, icon, label, enabled in (
            (-1, "chevron_left", "previous", page > 0),
            (1, "chevron_right", "next", more),
        ):
            button = (
                ui.button(icon=icon, on_click=lambda n=step: navigate(page + n))
                .props(f"flat dense round size=sm data-pack-{label}")
                .classes("rtl:-scale-x-100")
            )
            button.props["aria-label"] = t(label)
            button.set_enabled(enabled)


def grid(head, browse=False):
    return (
        "w-full items-center gap-x-2 sm:gap-x-3 px-2 sm:px-4 "
        + (
            "grid-cols-[22px_auto_minmax(0,1fr)] sm:grid-cols-[22px_auto_minmax(0,1fr)_30%]"
            if head
            else "grid-cols-[auto_minmax(0,1fr)_28px] sm:grid-cols-[auto_minmax(0,1fr)_30%_28px]"
        )
        + (" pe-10 sm:pe-12" if browse else "")
    )


def labels(picking, browse):
    with ui.grid().classes(grid(picking, browse) + " bg-[#edf6fd] text-[#395977] py-2 font-semibold text-xs"):
        ui.label(t("holdings_aggregation")).classes("col-span-2 col-start-2" if picking else "col-span-2")
        ui.label(t("current_box")).classes("max-sm:hidden")


def identity(item):
    with ui.column().classes("min-w-0 gap-0"):
        ui.label(item["title"]).props("dir=auto").classes(
            "text-[13px] font-semibold leading-snug line-clamp-2 break-words"
        ).tooltip(item["title"])
        ui.label(item["code"]).props("dir=ltr").classes(SMALL + " break-all")


def source(item, picking, already):
    with action_row().classes(
        "flex-nowrap items-center gap-1 max-sm:row-start-2 "
        + ("max-sm:col-start-3 " if picking else "max-sm:col-start-2 ")
        + SMALL
    ):
        if already:
            ui.icon("check", size="15px").classes("text-teal-700")
            ui.label(t("pack_already")).classes("text-teal-700 font-medium")
        elif item["boxed"]:
            ui.icon("inventory_2", size="15px")
            if item["current_box_code"]:
                ui.label(item["current_box_code"]).props("dir=ltr").classes("font-medium break-all")
            else:
                ui.label(t("pack_restricted"))
        else:
            ui.label(t("pack_loose"))


def selected_row(item, remove):
    with (
        ui.grid()
        .classes(grid(False) + " min-h-[60px] py-2 border-t border-slate-200")
        .props(f'data-pack-selected="{item["id"]}"')
    ):
        if item["boxed"]:
            picture({"occupied": True}, "38px")
        else:
            ui.icon("svguse:/static/physical-spaces/box-directory.svg#folder|0 0 82 72", size="38px").props(
                "aria-hidden=true"
            )
        identity(item)
        source(item, False, False)
        ui.button(icon="close", color="blue-grey-7", on_click=remove).props(
            "flat dense round size=sm data-pack-remove"
        ).props["aria-label"] = (t("req_remove") + " " + item["code"])
