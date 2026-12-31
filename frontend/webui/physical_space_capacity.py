"""Show physical capacity and placement conditions in the preview and Properties."""

from nicegui import ui

from .physical_space_messages import space_text as t


COLORS = {"occupied": "#218cd5", "reserved": "#cb7d09", "available": "#2db9a0"}


def swatch(key):
    shape = {"occupied": "rounded-sm", "reserved": "rotate-45", "available": "rounded-full"}[key]
    ui.element("span").classes(f"inline-block shrink-0 w-2 h-2 {shape}").style(
        f"background-color:{COLORS[key]}").props("aria-hidden=true")


def placement(node, counts):
    slots = node["levels"][-1] == "slot"
    terminal = node["space_type"] == node["levels"][-1]
    if node.get("inactive_reason"):
        return "lock", t("ineligible"), node["inactive_reason"]
    if node["publication"] == "draft":
        return "lock", t("ineligible"), t("draft_slots" if slots else "draft_storage")
    if counts is None:
        return "pending", t("wizard_capacity"), ""
    if terminal and counts.get("move_holds") and (slots or node.get("terminal_limit") is None):
        return "lock", t("ineligible"), t("mo_holding")
    if counts.get("occupied") is None:
        return "info", t("unknown"), t("capacity_unavailable")
    if not counts.get("terminal_count"):
        return "lock", t("ineligible"), t("no_children")
    if counts.get("available") == 0:
        reason = "slots_in_use" if slots else "no_storage_left"
        if terminal and slots:
            reason = "slot_in_use" if counts["occupied"] else "slot_on_hold"
        return "lock", t("ineligible"), t(reason)
    if not terminal:
        if slots:
            return "info", t("slots_only"), t("select_free_slot")
        return "info", t("ineligible"), t("placement_level")
    return "check_circle", t("eligible"), t("slot_capacity") if slots else ""


def _notice(host, node, counts):
    icon, title, body = placement(node, counts)
    colors = {
        "lock": ("#fff8e9", "#f5d69d", "#785320", "#cb7d09"),
        "check_circle": ("#ecfdf5", "#99e1ce", "#106859", "#10816b"),
    }
    bg, edge, text, symbol = colors.get(icon, ("#eff6ff", "#bfdbfe", "#145f9a", "#1177bf"))
    host.clear()
    host.style(f"background-color:{bg};border-color:{edge};color:{text}")
    with host:
        ui.icon(icon, size="21px").style(f"color:{symbol}").props("aria-hidden=true")
        with ui.column().classes("min-w-0 gap-0.5"):
            ui.label(title).classes("text-[15px] font-bold")
            if body:
                ui.label(body).classes("text-[13px] break-words")


def proportions(node, counts):
    """Do not add a second segment for a home that is also in use."""
    total = counts.get("slot_count")
    if node["levels"][-1] != "slot":
        limit = node.get("terminal_limit")
        total = limit * counts["terminal_count"] if limit and "terminal_count" in counts else None
    occupied, reserved, available = (counts.get(k) for k in COLORS)
    if not total or None in (occupied, reserved, available):
        return total, None
    return total, (occupied, max(0, total - occupied - available), available)


def _level_picture(level, occupied):
    """Show the selected level. A reservation does not put a box in the space."""
    if level in ("building", "floor"):
        return f"svguse:/static/physical-spaces/wizard.svg#{level}|0 0 116 94"
    variant = level if level == "site" or occupied else f"{level}-empty"
    return f"svguse:/static/physical-spaces/capacity.svg#{variant}|0 0 116 94"


def capacity(node):
    """Keep the five values in place while the capacity request runs."""
    level = node["space_type"]
    slots = node["levels"][-1] == "slot"
    cells = {}

    def cell(key, height=24):
        with ui.column().classes("w-full min-w-0 gap-0 justify-center").style(
                f"min-height:{height}px").props(f"data-space-measure={key}") as target:
            cells[key] = target
            if "slot_count" not in node:
                ui.skeleton(type="text", width="3rem", height=f"{height}px").props("aria-hidden=true")

    notice = ui.grid(columns="auto minmax(0, 1fr)").classes(
        "w-full rounded-xl border items-start py-3 px-3.5 gap-2.5 min-h-[68px]").props("data-space-placement role=status")
    if "slot_count" not in node:
        _notice(notice, node, None)
    with ui.column().classes(
            "w-full min-w-0 gap-2 border border-slate-200 rounded-xl bg-gradient-to-r rtl:bg-gradient-to-l "
            "from-slate-50 to-white px-3 sm:px-4 py-3.5").props(
            "data-space-capacity aria-live=polite aria-busy=true") as card:
        with ui.grid(columns="minmax(0,1fr) auto").classes("w-full items-center gap-1"):
            ui.label(t("wizard_capacity")).classes("text-sm sm:text-base font-bold")
            with ui.grid(columns="auto 1fr").classes("w-[90px] sm:w-[108px] items-center gap-1 text-slate-600 text-[13px]"):
                ui.icon("speed", size="18px")
                cell("full")
        with ui.grid().classes("w-full items-center gap-3 grid-cols-1 sm:grid-cols-[min(30%,160px)_minmax(0,1fr)]"):
            art = ui.icon(_level_picture(level, node.get("occupied"))).classes("max-w-[135px]").style(
                "width:100%;height:auto")
            art.props("aria-hidden=true data-space-illustration").classes(
                "w-full sm:max-w-[160px] justify-self-center").style("aspect-ratio:158/123")
            with ui.column().classes("w-full min-w-0 gap-2"):
                cell("slots", 38)
                meter = ui.row().classes("w-full flex-nowrap gap-0.5 rounded overflow-hidden h-[9px] bg-slate-200").props(
                    "aria-hidden=true data-space-meter")
                with ui.grid(columns=3).classes("w-full min-w-0 pt-1 gap-1"):
                    for key in COLORS:
                        with ui.column().classes("gap-0.5 min-w-0"):
                            with ui.grid(columns="auto 1fr").classes("gap-1 items-center text-xs text-slate-600") as label:
                                swatch(key)
                                ui.label(t(key)).classes("break-words")
                                if key == "available" and slots:
                                    label.tooltip(t("free_slot_hint"))
                            cell(key)
        hint = ui.label().classes("text-xs text-slate-600 empty:hidden")

    def show(counts):
        _notice(notice, node, counts)
        total, parts = proportions(node, counts)
        for item in cells.values():
            item.clear()
        with cells["full"]:
            full = counts.get("full")
            ui.label(t("unknown" if full is None else "full" if full else "not_full"))
        with cells["slots"], ui.row().classes("detail-action-row items-baseline gap-x-2 gap-y-0"):
            ui.label(t("unknown") if total is None else f"{total:,}").props("dir=ltr").classes(
                "text-[29px] leading-9 font-bold tabular-nums" if total is not None else "font-semibold")
            if total == 1:
                unit = t("slot" if slots else "req_item")
            else:
                unit = t("total_slots" if slots else "total_places")
            ui.label(unit).classes("text-sm text-slate-600")
        for key in COLORS:
            value = counts.get(key)
            with cells[key]:
                number = ui.label(t("unknown") if value is None else f"{value:,}")
                number.classes("font-bold leading-6 tabular-nums break-words " +
                               ("text-xs" if value is None else "text-lg sm:ps-3"))
                if key == "available" and value is not None:
                    number.classes("text-teal-700")
        meter.clear()
        art.name = _level_picture(level, counts.get("occupied"))
        if parts:
            with meter:
                for key, size in zip(COLORS, parts):
                    if size:
                        ui.element("span").classes("h-full").style(f"flex:{size};background-color:{COLORS[key]}")
            if parts[1] < counts["reserved"]:
                hint.set_text(t("shared_capacity"))
        elif not slots and not node.get("terminal_limit") and counts.get("occupied") is not None:
            hint.set_text(t("no_storage_limit"))
        if counts.get("move_holds"):
            hint.set_text(f'{t("mo_hold_count")} · {counts["move_holds"]}')
        card.props("aria-busy=false")

    if "slot_count" in node:
        show(node)
    return show
