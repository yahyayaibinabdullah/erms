"""Show move orders with the same row and paging controls as Boxes."""

from functools import partial

from nicegui import ui

from . import physical_location_views as view
from .i18n_catalogue import strip_diagnostic_metadata
from .physical_box_directory import MUTED, SIZE, box_count
from .physical_space_grid import page_controls
from .physical_space_messages import space_text as t

COLUMNS = (
    "grid w-full items-center gap-x-3 px-3.5 "
    "md:grid-cols-[minmax(0,1.14fr)_minmax(0,1.8fr)_minmax(0,1.15fr)_minmax(0,1fr)_minmax(0,1.15fr)_minmax(0,1.05fr)_17px]"
)
HEAD = "min-h-[43px] bg-[#edf6fd] text-[#345774] text-[13px] font-semibold"
TABLE = "w-full gap-0 overflow-hidden rounded-[10px] border border-[#dce5ef]"
SEGMENT = "items-center gap-1 p-1 bg-slate-50 border border-slate-200 rounded-xl max-w-full"
SECTION = "w-full items-center gap-2 flex-nowrap"
COLORS = {"placed": "#18ae92", "transit": "#248cd9", "pending": "#dfe8f1"}
ICONS = {
    "draft": "edit_note",
    "released": "lock",
    "active": "local_shipping",
    "paused": "pause_circle",
    "complete": "check_circle",
    "cancelled": "cancel",
    "expired": "timer_off",
    "pending": "inventory_2",
    "transit": "local_shipping",
    "placed": "check_circle",
    "issue": "warning_amber",
    "review_due": "schedule",
    "held": "lock_outline",
}


def label(name):
    return t("mo_" + name)


def number(key):
    return f"MV-{key:03d}"


def art(kind, size="42px"):
    box = {"box": "82 72", "folder": "82 72", "fold": "82 72", "sheet": "82 72", "trolley": "146 96"}.get(
        kind, "116 94"
    )
    image = ui.icon(f"svguse:/static/physical-spaces/move-orders.svg#mo-{kind}|0 0 {box}", size=size)
    image.props(f"aria-hidden=true data-move-art={kind}").classes("shrink-0")
    if kind == "trolley":
        image.style("height:0.658em").classes("rtl:-scale-x-100")
    else:
        image.style("height:0.88em")


def badge(state):
    style = {
        "complete": "bg-teal-50 text-teal-800",
        "placed": "bg-teal-50 text-teal-800",
        "paused": "bg-amber-50 text-amber-900",
        "transit": "bg-indigo-50 text-indigo-900",
        "issue": "text-red-800",
        "review_due": "text-amber-800",
    }.get(
        state,
        (
            "bg-slate-100 text-slate-700"
            if state in ("draft", "expired", "cancelled")
            else "bg-blue-50 text-[#0966a6]"
        ),
    )
    padding = "text-xs" if state in ("issue", "review_due") else "text-[12.5px] py-1 px-2"
    with view.action_row().classes(
        f"items-center gap-1 font-semibold rounded-md leading-tight {style} {padding}"
    ):
        ui.icon(ICONS[state], size="15px").props("aria-hidden=true")
        ui.label(label(state))


def heading(dialog, title, subtitle, picture="trolley", state=None):
    with view.action_row().classes(
        "w-full items-center flex-nowrap gap-3 border-b border-slate-200 bg-gradient-to-r "
        "from-blue-50 to-slate-50 px-4 py-3 shrink-0"
    ):
        art(picture, "clamp(54px,9vw,88px)" if picture == "trolley" else "64px")
        with ui.column().classes("min-w-0 flex-1 gap-0"):
            ui.label(subtitle).classes("text-xs text-[#1077bf] font-semibold break-words")
            ui.label(title).classes("font-bold text-lg sm:text-xl").props("role=heading aria-level=2")
        if state:
            badge(state)
        close = ui.button(icon="close", on_click=dialog.close).props("flat round dense")
        close.props["aria-label"] = strip_diagnostic_metadata(t("close"))
        return close


def segment(key, icon, selected, callback, count=None):
    style = (
        "border-blue-300 bg-white text-[#1077bf] shadow-sm"
        if selected
        else "border-transparent text-slate-600"
    )
    with ui.button(color=None, on_click=callback).classes(
        "rounded-lg border py-1.5 px-2 sm:px-3 text-[13px] font-semibold " + style
    ).props(f"flat dense no-caps data-move-switch={key} aria-pressed={str(selected).lower()}"):
        with view.action_row().classes("gap-1.5 items-center flex-nowrap"):
            ui.icon(icon, size="18px").props("aria-hidden=true")
            ui.label(label(key))
            if count is not None:
                ui.label(f"{count:,}").classes(
                    "text-xs px-1.5 rounded-md "
                    + ("bg-blue-100 text-[#09588a]" if selected else "bg-slate-200 text-slate-700")
                )


def meter(counts):
    total = sum(counts[k] for k in COLORS)
    with view.action_row().classes("w-full gap-0 rounded-full overflow-hidden h-[7px] flex-nowrap").props(
        "role=img data-order-progress"
    ) as bar:
        bar.props["aria-label"] = strip_diagnostic_metadata(
            " · ".join(f"{label(k)} {counts[k]}" for k in COLORS)
        )
        for k, color in COLORS.items():
            if total and counts[k]:
                ui.element("span").classes("h-full").style(f"flex:{counts[k]};background:{color}")


def facts(d):
    with ui.column().classes(TABLE):
        with ui.grid(columns=4).classes("w-full items-center gap-0 max-sm:grid-cols-2"):
            for k, value in {**d["counts"], "held": d["held"]}.items():
                with view.action_row().classes("items-center justify-center gap-2 py-2 text-[13px]"):
                    ui.icon(ICONS[k], size="18px", color="primary")
                    ui.label(str(value)).classes("text-xl font-bold")
                    ui.label(label(k))
        meter(d["counts"])


def address(text):
    with ui.element("div").classes("max-w-full min-w-0 leading-snug").props("dir=ltr"):
        pieces = (text or "—").split("/")
        for i, part in enumerate(pieces):
            ui.label(part + ("/" if i < len(pieces) - 1 else "")).classes("inline-block max-w-full break-all")


def route(item):
    with ui.column().classes("min-w-0 gap-1 max-md:col-span-2"):
        for side, icon in (("origin", "place"), ("destination", "flag")):
            values = item[side].split(" / ")
            with view.action_row().classes("max-w-full items-center flex-nowrap gap-1 " + MUTED):
                ui.icon(icon, size="15px", color="primary").tooltip(
                    label("source" if side == "origin" else side)
                )
                address(values[0])
                if len(values) > 1:
                    ui.label(f"+{len(values)-1}").props("dir=ltr").classes("font-semibold")


def order_row(item, screen):
    total, placed = item["total"], item["placed"]
    transit = item["transit"]
    boxed = total == item["box_count"]
    with ui.button(color=None, on_click=partial(screen.work, item["id"])).props(
        "flat no-caps aria-haspopup=dialog data-move-open"
    ).classes("group w-full rounded-none hover:bg-[#f3f9ff] p-0 text-[#182238]"):
        with ui.element("div").classes(
            COLUMNS + " min-h-[76px] py-2.5 text-start font-normal text-sm border-t border-[#dce5ef] "
            "[overflow-wrap:anywhere] max-md:gap-y-2 max-md:gap-x-2 max-md:px-2.5 "
            "max-md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_14px]"
        ):
            with view.action_row().classes("min-w-0 items-center flex-nowrap gap-2 max-sm:gap-1"):
                art(
                    "sheet" if item["state"] == "draft" else "box" if boxed else "fold",
                    "clamp(28px,4vw,42px)",
                )
                with ui.column().classes("min-w-0 gap-0.5"):
                    ui.label(number(item["id"])).props("dir=ltr").classes(
                        "font-bold text-base max-lg:text-sm text-[#1077bf] group-hover:underline"
                    )
                    ui.label(box_count(total) if boxed else f'{label("unit")} · {total}').classes(MUTED)
            route(item)
            with ui.column().classes("gap-0.5 min-w-0 max-md:row-start-4"):
                ui.label(label("worker")).classes("md:hidden " + MUTED)
                ui.label(item["worker"]).props("dir=auto")
            with ui.column().classes("min-w-0 gap-1 max-md:col-span-2 max-md:row-start-3"):
                with view.action_row().classes("items-center gap-1"):
                    ui.label(f"{placed} / {total}").props("dir=ltr").classes("font-semibold")
                    ui.label(label("placed")).classes(MUTED)
                meter(dict(placed=placed, transit=transit, pending=total - placed - transit))
            with ui.column().classes("gap-1 min-w-0 max-md:row-start-1 max-md:col-start-2"):
                badge(item["state"])
                for k in ("issue", "review_due"):
                    if item[k]:
                        badge(k)
            with ui.column().classes("min-w-0 gap-0.5 max-md:row-start-4 max-md:col-start-2"):
                ui.label(label("updated_at")).classes("md:hidden " + MUTED)
                ui.label(screen.browser.format_time(item["updated_at"])).classes("text-[13px] leading-normal")
            ui.icon("chevron_right", size="20px").props("aria-hidden=true").classes(
                "text-primary rtl:-scale-x-100 max-md:row-start-1 max-md:col-start-3"
            )


def directory(screen, data):
    counts = data["counts"]
    total = counts["mine" if screen.mine else "all"]
    icons = {
        "id": None,
        "route": "alt_route",
        "worker": "person_outline",
        "placed": "donut_large",
        "state": "label_outline",
        "updated_at": "schedule",
    }
    labels = {k: label("progress" if k == "placed" else k) for k in icons}
    with view.action_row().classes(view.LINE + " justify-between"):
        ui.label(f'{label("orders")} · {total:,}').props(
            "role=heading aria-level=2 aria-live=polite"
        ).classes("font-bold")
        with ui.button(t("holdings_sort"), icon="sort").classes("md:hidden").props(view.FLAT), ui.menu():
            for key, title in labels.items():
                for desc in (False, True):
                    ui.menu_item(
                        title + (" ↓" if desc else " ↑"), on_click=partial(screen.change_sort, key, desc)
                    )
        with view.action_row().classes("items-center gap-3"):
            if screen.query and total:
                ui.button(t("finder_clear"), on_click=screen.reset).props(view.FLAT)
            if total:
                for k, color in COLORS.items():
                    with view.action_row().classes("items-center gap-1 " + MUTED):
                        ui.element("span").classes("size-[9px] rounded-sm").style("background:" + color)
                        ui.label(label(k))
    if not total:
        with ui.column().classes(TABLE + " items-center py-6 text-center gap-2"):
            art("sheet", "84px")
            ui.label(label("no_matches" if screen.query else "none_mine" if screen.mine else "none")).classes(
                "text-lg font-bold"
            )
            if screen.query:
                ui.button(t("finder_clear"), icon="clear", on_click=screen.reset).props(view.OUTLINE)
            elif screen.mine:
                ui.button(label("all"), icon="view_list", on_click=partial(screen.switch, False)).props(
                    view.OUTLINE
                )
            else:
                ui.label(label("start_hint")).classes(MUTED)
        return
    with ui.column().classes(TABLE):
        with ui.element("div").classes(COLUMNS + " max-md:hidden " + HEAD):
            for key, title in labels.items():
                active = key == screen.sort
                icon = (
                    ("arrow_downward" if screen.descending else "arrow_upward") if active else "unfold_more"
                )
                with ui.button(color=None, on_click=partial(screen.change_sort, key, None)).props(
                    f"flat dense no-caps aria-pressed={str(active).lower()} data-order-sort={key}"
                ).classes("justify-self-start text-[13px] font-semibold px-0"):
                    with view.action_row().classes("items-center gap-1 flex-nowrap text-start leading-tight"):
                        if icons[key]:
                            ui.icon(icons[key], size="16px").props("aria-hidden=true")
                        ui.label(title)
                        ui.icon(icon, size="15px").classes("text-primary" if active else "text-slate-500")
        for item in data["items"]:
            order_row(item, screen)
        if total > SIZE:
            with ui.element("div").classes("w-full border-t border-[#dce5ef] px-3 py-2"):
                page_controls(screen.page, total, screen.load, SIZE, captions=True)


def paper_preview(data, pickup, placement):
    """Show one page of each route. Only the issued PDF has printable labels."""
    with ui.column().classes(TABLE + " p-4 bg-white border-slate-300 gap-3 text-sm").props(
        "dir=rtl data-paper-preview"
    ):
        with view.action_row().classes(view.LINE + " justify-between font-bold"):
            ui.label(label("sheet_title"))
            ui.label(number(data["id"])).props("dir=ltr")
        with view.action_row().classes(view.LINE + " justify-between"):
            ui.label(data["worker"]).props("dir=auto")
            ui.label(f'{label("sheet_trip")} {data["trip"]} · {label("sheet_revision")} {data["revision"]}')
        for step, lines, side in (("pick", pickup, "origin"), ("place", placement, "address")):
            row = "w-full grid grid-cols-[22px_1fr_1.7fr] items-center gap-2 px-2 py-1 "
            with ui.column().classes(TABLE):
                with ui.element("div").classes(row + HEAD):
                    ui.icon("outbox" if step == "pick" else "move_to_inbox")
                    ui.label(label("sheet_unit"))
                    ui.label(label("sheet_" + step))
                for line in lines:
                    tick = line["state"] == "placed" or (step == "pick" and line["state"] == "transit")
                    with ui.element("div").classes(row + " border-t border-slate-200"):
                        ui.icon("check_box" if tick else "check_box_outline_blank")
                        ui.label(line["code"]).props("dir=ltr").classes("break-all font-semibold")
                        address(line[side] or t("awaiting_placement"))
        ui.label(label("sheet_sign") + "  ____________________")
