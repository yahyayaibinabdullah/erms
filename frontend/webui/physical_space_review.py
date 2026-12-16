"""Show the proposed hierarchy and the capacity of one space at each level."""

from functools import partial

from nicegui import ui

from .i18n_catalogue import strip_diagnostic_metadata
from .physical_space_levels import level_icon
from .physical_space_messages import space_text as t


def _level_name(level):
    return strip_diagnostic_metadata(t(level)).lower()


def _plural(level):
    return "shelves" if level == "shelf" else level + "s"


def aggregation_count(count, *, per_box=False):
    if count is None:
        return t("unknown")
    key = "wizard_per_box" if per_box else "wizard_aggregations"
    if count == 2:
        return t(f"{key}_two")
    # The Arabic form of the noun depends on the last two digits.
    form = "one" if count == 1 else "few" if 3 <= count % 100 <= 10 else "other"
    return t(f"{key}_{form}", number=f"{count:,}")


def _contents(plan, index):
    levels = plan["levels"]
    level = levels[index]
    settings = plan["settings"]
    if level == "slot":
        return t("wizard_one_box"), aggregation_count(settings["box_limit"], per_box=True)
    capacity = plan["aggregation_capacity"]
    limit = capacity // plan["totals"][level] if capacity is not None else None
    if level == levels[-1]:
        return t("wizard_capacity"), aggregation_count(limit)
    child = levels[index + 1]
    count = plan["children_per_parent"][child]
    description = (t(f"wizard_one_{child}") if count == 1 else
                   t("wizard_children", number=f"{count:,}", kind=_level_name(_plural(child))))
    return description, aggregation_count(limit)


def _site_summary(site, levels, settings, security=None):
    name = (site.get("localized") or {}).get("name") or site["name"]
    usage = settings["box_usage"]
    if levels[-1] == "slot":
        box_title, box_value = t("wizard_boxes_required"), t("wizard_per_slot")
    elif usage == "not_used":
        box_title, box_value = t("box_usage"), t(usage)
    else:
        box_title = t("wizard_boxes_required" if usage == "required" else "wizard_boxes_optional")
        box_value = aggregation_count(settings["box_limit"], per_box=True)

    with ui.grid().props("data-space-identity").classes(
        "w-full grid-cols-1 sm:grid-cols-[minmax(0,1fr)_auto] items-center gap-3 "
        "rounded-lg border border-slate-200 bg-slate-50 p-3"
    ):
        with ui.grid(columns="auto minmax(0,1fr)").classes("items-center gap-2 min-w-0"):
            ui.avatar(icon=level_icon("site"), color="blue-1", text_color="primary", size="40px")
            with ui.column().classes("gap-0 min-w-0"):
                ui.label(t("site")).classes("text-xs text-slate-600")
                with ui.row().classes("detail-action-row items-center max-w-full gap-2"):
                    ui.label(name).classes("text-lg min-w-0 leading-tight font-semibold break-words")
                    ui.label(site["code"]).props("dir=ltr").classes(
                        "rounded border border-slate-200 bg-white px-1.5 font-mono text-xs text-blue-800 break-all"
                    )
        features = [("inventory_2", box_title, box_value)]
        if security is not None:
            features.insert(0, ("security", t("security"), security))
        with ui.grid(columns=len(features)).classes(
            "gap-2 border-t border-slate-200 pt-2 sm:border-0 sm:pt-0 sm:max-w-[394px] items-center"
        ):
            for index, (icon, title, value) in enumerate(features):
                divider = "border-s border-slate-200 ps-3" if index else ""
                with ui.grid().classes("grid-cols-1 sm:grid-cols-[auto_minmax(0,1fr)] items-center gap-2 " + divider):
                    ui.icon(icon, color="primary", size="18px").classes("max-sm:hidden")
                    with ui.column().classes("gap-0 min-w-0"):
                        ui.label(title).classes("text-xs text-slate-600")
                        ui.label(value).classes("text-sm font-semibold break-words")


def wizard_counts(site, levels, settings, security_selector):
    """Update the totals immediately. The server checks the values before review."""
    _site_summary(site, levels, settings)
    counts = {}
    totals = {}
    parent = "site"
    with ui.grid().classes(
        "w-full grid-cols-[minmax(0,1.25fr)_minmax(4rem,1fr)_minmax(0,.65fr)] items-center gap-2 sm:gap-x-4"
    ):
        ui.label(t("wizard_level")).classes("text-sm text-slate-600")
        ui.label(t("wizard_count")).classes("text-sm text-slate-600")
        ui.label(t("wizard_total")).classes("text-sm text-slate-600 text-end")
        for level in levels:
            label = t("wizard_count_label", children=strip_diagnostic_metadata(t(_plural(level))),
                      parent=_level_name(parent))
            with ui.grid(columns="auto minmax(0,1fr)").classes("items-center gap-2"):
                ui.icon(level_icon(level), color="primary", size="18px")
                ui.label(label).classes("text-sm font-medium")
            field = ui.number(value=1, min=1, step=1).props("outlined dense aria-required=true").classes("min-w-0")
            field.props["aria-label"] = strip_diagnostic_metadata(label)
            counts[level] = field
            totals[level] = ui.label().classes("text-end font-semibold tabular-nums break-all")
            parent = level
    security = security_selector()
    limit = settings["box_limit"] if levels[-1] == "slot" else settings["terminal_limit"]
    with ui.grid(columns=2).classes("w-full gap-0 rounded-lg border border-slate-200 p-3").props("role=status"):
        with ui.column().classes("gap-0 pe-3 min-w-0"):
            ui.label(t("wizard_spaces")).classes("text-sm text-slate-600")
            total_label = ui.label().classes("font-bold text-xl break-all")
        with ui.column().classes("gap-0 border-s border-slate-200 ps-3 min-w-0"):
            ui.label(t("wizard_site_capacity")).classes("text-sm text-slate-600")
            capacity_label = ui.label().classes("font-bold text-xl text-teal-800 break-all")

    def total():
        count = 1
        amount = 0
        for level, field in counts.items():
            value = field.value
            if not value or value < 1 or not float(value).is_integer():
                count = 0
            else:
                count *= int(value)
            amount += count
            totals[level].set_text(f"{count:,}" if count else "—")
        total_label.set_text(f"{amount:,}" if count else "—")
        total_label.props["aria-label"] = strip_diagnostic_metadata(t("total_spaces", number=amount)) if count else "—"
        capacity_label.set_text(f"{count * limit:,}" if count and limit else t("unknown"))

    for field in counts.values():
        field.on_value_change(total)
    total()
    return counts, security


def wizard_review(site, plan, security):
    """Use the server totals. A selection changes only the illustration and the address highlight."""
    levels = plan["levels"]
    rows = []
    segments = []
    columns = "minmax(0,1.06fr) minmax(0,1.12fr) minmax(0,.82fr)"
    grid = "items-center w-full gap-1 px-2 sm:px-3 text-start"
    selected = "bg-[#eaf5ff] text-blue-800 border-sky-600"
    unselected = "text-slate-800 border-transparent"

    def select(index):
        for i, ((button, cells), segment) in enumerate(zip(rows, segments, strict=True)):
            active = index == i
            button.props(f'aria-pressed="{str(active).lower()}"')
            cells.classes(add=selected if active else unselected, remove=unselected if active else selected)
            segment.classes(replace="inline rounded px-1 font-bold bg-blue-100 text-blue-800" if active else "inline")
        level = levels[index]
        picture.name = f"svguse:/static/physical-spaces/wizard.svg#{level}|0 0 116 94"
        heading.set_text(t(f"wizard_one_{level}"))
        contents, limit = _contents(plan, index)
        description.set_text(contents)
        capacity.set_text(limit)

    _site_summary(site, levels, plan["settings"], security)
    with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-[minmax(0,1.57fr)_minmax(0,1fr)] gap-3 sm:gap-4"):
        with ui.column().props("role=group data-wizard-levels").classes(
            "min-w-0 gap-0 flex-nowrap rounded-lg border border-slate-200 overflow-hidden tabular-nums"
        ) as group:
            group.props["aria-label"] = strip_diagnostic_metadata(t("wizard_levels"))
            with ui.grid(columns=columns).classes(
                grid + " min-h-9 bg-[#eef7fd] text-[#35546f] text-xs font-bold tracking-wide"
            ):
                ui.label(t("wizard_level"))
                ui.label(t("wizard_parent"))
                ui.label(t("wizard_total")).classes("text-end")
            parent = "site"
            for index, level in enumerate(levels):
                per = t("wizard_per", number=f'{plan["children_per_parent"][level]:,}', parent=_level_name(parent))
                total = f'{plan["totals"][level]:,}'
                ui.separator()
                with ui.button(color=None, on_click=partial(select, index)).props(
                    f"flat no-caps square padding=none data-wizard-level={level}"
                ).classes("w-full grow") as button:
                    button.props["aria-label"] = strip_diagnostic_metadata(
                        f'{t(level)} · {per} · {t("wizard_total")} {total}'
                    )
                    with ui.grid(columns=columns).classes(
                        grid + " self-stretch min-h-9 sm:min-h-[42px] border-s-[3px] py-1 text-[13px] sm:text-sm leading-snug"
                    ) as cells:
                        rows.append((button, cells))
                        with ui.grid(columns="auto minmax(0,1fr)").classes("items-center gap-1 sm:gap-2"):
                            ui.icon(level_icon(level), color="primary", size="18px")
                            ui.label(t(level)).classes("font-semibold")
                        ui.label(per).classes("font-normal")
                        ui.label(total).classes("text-end font-bold break-all")
                parent = level
            with ui.row().classes(
                "detail-action-row bg-slate-50 w-full items-center justify-between gap-1 border-t border-slate-200 "
                "px-3 py-2 text-sm font-semibold"
            ):
                ui.label(t("wizard_spaces"))
                ui.label(f'{plan["total"]:,}').props("data-wizard-total").classes("text-base font-bold break-all")
        with ui.grid().props("aria-live=polite aria-atomic=true data-wizard-focus").classes(
            "min-w-0 grid-cols-[40%_minmax(0,1fr)] sm:grid-cols-1 gap-1 rounded-lg border "
            "border-slate-200 bg-slate-50 p-3 items-center sm:text-center"
        ):
            with ui.grid().classes("row-span-2 sm:row-span-1 h-[106px] sm:h-[120px] place-content-center"):
                picture = ui.icon("", size="min(25vw,148px)").props("aria-hidden=true data-wizard-picture")
            with ui.column().classes("w-full sm:items-center gap-0 text-sm"):
                heading = ui.label().classes("text-base font-bold mb-1")
                description = ui.label()
                capacity = ui.label().classes("font-semibold break-words")
            with ui.column().classes("w-full sm:items-center gap-0 border-t border-slate-200 pt-2"):
                ui.label(t("wizard_site_capacity")).classes("text-xs text-slate-600")
                site_capacity = plan["aggregation_capacity"]
                ui.label(f"{site_capacity:,}" if site_capacity is not None else t("unknown")).props(
                    "data-wizard-capacity"
                ).classes("text-2xl leading-tight font-bold text-teal-800 break-all")
    with ui.row().classes("detail-action-row w-full items-center gap-x-4 gap-y-1"):
        with ui.row().classes("detail-action-row items-center gap-2 text-sm text-slate-600"):
            ui.icon("place", size="18px", color="primary")
            ui.label(t("wizard_example", level=_level_name(levels[-1])))
        parts = plan["example_addresses"][0].rsplit("/", len(levels))
        with ui.element("bdi").props("dir=ltr data-wizard-address").classes("font-mono text-sm break-all"):
            ui.label(parts[0]).classes("inline")
            for part in parts[1:]:
                ui.label("/").classes("inline mx-0.5 text-slate-500")
                segments.append(ui.label(part))
    select(len(levels) - 1)
