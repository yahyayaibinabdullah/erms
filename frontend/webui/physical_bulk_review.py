"""Review a fixed movement proposal. Keep the confirmation and the review token in the form."""

from functools import partial

from nicegui import ui

from . import physical_location_views as view
from .i18n_catalogue import render_message
from .physical_box_directory import box_count
from .physical_bulk_plan import CLAIMS, MovementPlan
from .physical_location_controls import display_location
from .physical_space_capacity import swatch
from .physical_space_grid import page_controls
from .physical_space_messages import space_text as t
from .physical_space_review import aggregation_count

SIZE = 5
FRAME = "w-full gap-0 rounded-lg border border-[#dce5ef] overflow-hidden shrink-0"
GRID = ("grid w-full items-center gap-x-2 px-3 text-start "
        "sm:grid-cols-[minmax(0,1.27fr)_minmax(0,1fr)_16px_minmax(0,1fr)_5rem_16px] "
        "max-sm:grid-cols-[minmax(0,1fr)_16px_minmax(0,1fr)_16px] max-sm:gap-y-1")
BAR = "w-full border-t border-slate-200 px-4 py-1.5 shrink-0"
ARROW = "rtl:-scale-x-100 text-slate-500"


def _address(address, *, highlight=False):
    label = ui.label(display_location(address)).classes(
        "max-w-full text-[13px] break-words " +
        ("text-[#1077bf] font-semibold" if highlight else "text-slate-800")
    )
    if address and "/" in address:
        label.props("dir=ltr").classes("font-mono break-all")
    else:
        label.props("dir=auto")


def _pair(item, side, *, move=False):
    """Show both box numbers when the location or the membership changes."""
    with ui.grid(columns="minmax(0,1fr) 18px minmax(0,1fr)").classes("w-full items-center gap-2"):
        for stage in ("before", "after"):
            after = stage == "after"
            if after:
                ui.icon("arrow_forward", size="17px").classes(ARROW)
            with ui.column().classes("min-w-0 gap-0.5"):
                if move:
                    caption = "bulk_review_after" if after else "current_claim"
                else:
                    caption = "current_claim" if side == "current" else "home_claim"
                ui.label(t(caption)).classes("text-xs text-slate-600")
                _address(item[stage].get(side + "_address"), highlight=after)
                if code := item[stage].get(side + "_box_code"):
                    view.technical(code).classes("text-xs font-semibold")


def _comparison(item, mode):
    with ui.column().classes(view.GROUP + " bg-slate-50"):
        _pair(item, "assigned" if mode == "home" else "current", move=mode == "move")
        ui.separator()
        if mode == "relocate":
            _pair(item, "assigned")
        else:
            other = "current" if mode == "home" else "assigned"
            with view.action_row().classes(view.LINE + " text-sm text-slate-600"):
                ui.icon("home" if mode == "move" else "place", size="16px")
                ui.label(t("home_claim" if mode == "move" else "current_claim"))
                _address(item["after"].get(other + "_address"))
                if code := item["after"].get(other + "_box_code"):
                    view.technical(code).classes("text-xs")


def _paged(items, render):
    """Render only one page of the items in this part of the preview."""
    host = ui.column().classes("w-full gap-2")

    def draw(page):
        host.clear()
        with host:
            for item in items[page * SIZE:(page + 1) * SIZE]:
                render(item)
            page_controls(page, len(items), draw, SIZE)

    draw(0)


def _record(item):
    with view.action_row().classes(view.LINE + " text-sm"):
        ui.icon("folder" if item["entity_type"] == "aggregation" else "description", size="16px")
        view.technical(item["number"])
        ui.label(item["title"]).props("dir=auto").classes("flex-1 min-w-32 break-words")


def _aggregation(item, mode, *, separate=False):
    count = item["inherited_count"]
    records = item["inherited"]
    only_records = count == len(records) and all(r["entity_type"] == "record" for r in records)
    label = t("bulk_review_effects" if only_records else "affected_locations")
    with ui.column().classes(FRAME):
        with ui.button(color=None, on_click=lambda: expand()).props(
            "flat no-caps data-review-aggregation aria-expanded=false"
        ).classes("w-full text-slate-800 py-2 px-3 hover:bg-blue-50") as toggle:
            with view.action_row().classes(view.LINE + " text-start flex-nowrap"):
                ui.icon("folder", size="18px", color="primary")
                view.technical(item["code"]).classes("font-bold text-sm flex-1 min-w-0")
                if count:
                    ui.label(f"{label} ({count})").classes("text-xs max-w-[50%] text-slate-600")
                indicator = ui.icon("expand_more", size="18px", color="primary")
        body = ui.column().classes("w-full border-t border-slate-200 gap-2 p-2")
        body.set_visibility(False)

        def expand():
            body.set_visibility(not body.visible)
            toggle.props(f'aria-expanded="{str(body.visible).lower()}"')
            indicator.set_name("expand_less" if body.visible else "expand_more")
            if body.visible and not list(body):
                with body:
                    if not separate:
                        _comparison(item, mode)
                    if len(records) < count:
                        ui.label(t("movement_sample", shown=len(records), total=count)).classes(view.MUTED)
                    if records:
                        _paged(records, _record)


def _capacity(space, *, title=None):
    with ui.column().classes(view.GROUP + " bg-slate-50").props("data-review-capacity"):
        if title:
            with view.action_row().classes(view.LINE + " justify-between"):
                ui.label(title).classes("font-bold text-sm")
                if space["address"]:
                    view.technical(space["address"]).classes("text-sm text-slate-600")
        else:
            view.technical(space["address"]).classes("font-semibold text-sm")
        with view.action_row().classes(view.LINE + " justify-between"):
            for claim in CLAIMS:
                before, after = (space[stage].get(claim) for stage in ("before", "after"))
                with view.action_row().classes("items-center gap-1.5 text-xs"):
                    swatch(claim)
                    ui.label(t(claim))
                    if before is None or after is None:
                        ui.label(t("unknown"))
                    else:
                        view.technical(f"{before} → {after}")


def _identity(row):
    with view.action_row().classes("flex-nowrap items-center gap-2 min-w-0"):
        if row.box:
            view.packing_picture(None, "29px")
        else:
            ui.icon("folder", size="19px", color="primary")
        view.technical(row.item["code"]).classes("font-bold text-sm min-w-0")


class MovementReview:
    def __init__(self, form, result, proposal):
        self.form = form
        self.proposal = proposal
        sites = form.browser.pages.get(None, (0, {"items": []}))[1]["items"]
        self.plan = MovementPlan(result, {s["code"]: s["levels"][-1] for s in sites if s.get("levels")})
        self.capacity_key = "bulk_review_slots" if self.plan.slots else "bulk_review_capacity"
        self.page = 0
        self.host = form.body.classes(replace="w-full min-h-0 flex-nowrap gap-0")
        self.overview()

    def screen(self, name):
        self.form.footer.set_visibility(name == "list")
        self.host.clear()
        with self.host:
            self.body = ui.column().classes(view.BODY).props(f"data-review-screen={name}")
            self.bar = ui.element("div").classes(BAR)
            self.bar.set_visibility(False)

    def banner(self):
        d = self.form.draft
        plan = self.plan
        selected = d.method == "source" and d.destination
        show_paths = selected and d.source["name"] == d.destination["name"]
        route = (d.source["address"], d.destination["address"]) if selected else ()
        parents = tuple(plan.parents.values())
        with ui.column().classes("w-full gap-1 rounded-lg bg-[#edf6fd] px-3 py-2"):
            with view.action_row().classes(view.LINE + " justify-between"):
                with view.action_row().classes("items-center gap-2 text-base font-bold"):
                    if show_paths:
                        view.technical(route[0]).classes("max-w-full text-sm")
                        ui.icon("arrow_forward", size="18px", color="primary").classes("rtl:-scale-x-100")
                        view.technical(route[1]).classes("text-primary max-w-full text-sm")
                    elif selected:
                        ui.label(d.source["name"]).props("dir=auto").classes("break-words max-w-full")
                        ui.icon("arrow_forward", size="18px", color="primary").classes("rtl:-scale-x-100")
                        ui.label(d.destination["name"]).props("dir=auto").classes("text-primary break-words max-w-full")
                    else:
                        ui.label(t("review_move"))
                hint = {"move": "bulk_review_home_stays", "home": "bulk_review_current_stays",
                        "relocate": "bulk_hint_relocate"}[plan.mode]
                with view.action_row().classes("text-slate-600 items-center gap-1 text-sm"):
                    ui.icon("home" if plan.mode != "home" else "place", size="16px").classes("text-teal-700")
                    ui.label(t(hint))
            if placement := self.proposal.get("placement"):
                with view.action_row().classes(view.LINE + " text-[13px] text-slate-600"):
                    ui.label(t("bulk_" + placement["strategy"])).classes("font-semibold")
                    if not show_paths and d.destination["address"] not in parents:
                        view.technical(d.destination["address"])
            if parents and not (show_paths and route == parents):
                with view.action_row().classes(view.LINE + " text-xs text-slate-600"):
                    view.technical(plan.parents["before"])
                    ui.icon("arrow_forward", size="15px").classes(ARROW)
                    view.technical(plan.parents["after"])
        if note := self.proposal.get("reason"):
            ui.label(note).props("dir=auto").classes("break-words max-w-full")

    def overview(self, page=None):
        if page is not None:
            self.page = page
        self.screen("list")
        p = self.plan
        with self.body:
            self.banner()
            with view.action_row().classes(view.LINE + " justify-between"):
                summary = [box_count(p.boxes)] if p.boxes else []
                summary.append(aggregation_count(p.aggregations))
                ui.label(" · ".join(summary)).classes("text-base font-bold").props("role=status data-review-totals")
                if p.spaces:
                    ui.button(f"{t(self.capacity_key)} ({len(p.spaces)})", icon="grid_on",
                              on_click=self.capacity).props(view.FLAT + " data-review-spaces")
            with ui.column().classes(FRAME):
                with ui.element("div").classes(GRID + " bg-[#edf6fd] text-[#155583] text-[13px] font-semibold py-2 max-sm:hidden"):
                    ui.label(t("holdings_box" if p.only_boxes else "bulk_content"))
                    ui.label(t("bulk_review_from"))
                    ui.element("span")
                    ui.label(t("bulk_review_to"))
                    ui.label(t("bulk_review_contents")).classes("text-center")
                start = self.page * SIZE
                for index, row in enumerate(p.rows[start:start + SIZE], start):
                    self.row(index, row)
        if len(p.rows) > SIZE:
            self.bar.set_visibility(True)
            with self.bar:
                page_controls(self.page, len(p.rows), self.overview, SIZE, show_four=True)

    def row(self, index, row):
        with ui.button(color=None, on_click=partial(self.inspect, index)).props(
            f"flat no-caps data-review-row={row.item['kind']} data-review-id={row.item['id']}"
        ).classes("w-full p-0 rounded-none border-t border-[#dce5ef] hover:bg-blue-50 text-slate-900 " +
                  ("bg-slate-50" if index % 2 else "")):
            with ui.element("div").classes(GRID + " py-2 font-normal min-h-[46px]"):
                with ui.element("div").classes("min-w-0 max-sm:col-span-2"):
                    _identity(row)
                for stage in ("before", "after"):
                    if stage == "after":
                        ui.icon("arrow_forward", size="16px").classes(ARROW + " max-sm:row-start-2 max-sm:col-start-2")
                    with ui.column().classes("min-w-0 gap-0 max-sm:row-start-2 " +
                                             ("max-sm:col-start-1" if stage == "before" else "max-sm:col-start-3")):
                        _address(self.plan.route_label(row, stage), highlight=stage == "after")
                with ui.element("div").classes("justify-self-center max-sm:col-start-3 max-sm:row-start-1"):
                    if row.box:
                        ui.label(str(len(row.members))).classes(
                            "bg-blue-100 rounded-lg text-[#1077bf] font-semibold px-2 text-[13px] sm:block max-sm:hidden")
                        ui.label(aggregation_count(len(row.members))).classes("sm:hidden text-xs")
                    else:
                        ui.label("—")
                ui.icon("chevron_right", size="18px", color="primary").classes(
                    "rtl:-scale-x-100 max-sm:col-start-4 max-sm:row-start-1 max-sm:row-span-2")

    def back(self):
        label = "bulk_review_all_boxes" if self.plan.only_boxes else "bulk_review_all_items"
        ui.button(t(label), icon="arrow_back", on_click=lambda: self.overview()).props(view.FLAT + " data-review-list")

    def inspect(self, index):
        self.page = index // SIZE
        self.screen("detail")
        row = self.plan.rows[index]
        with self.body:
            with view.action_row().classes(view.LINE + " justify-between"):
                self.back()
                _identity(row)
            _comparison(row.item, self.plan.mode)
            if row.members:
                key = "bulk_review_assigned" if self.plan.mode == "home" else "loc_packed"
                ui.label(f"{t(key)} ({len(row.members)})").classes("font-semibold")
                _paged(row.members, partial(_aggregation, mode=self.plan.mode))
            elif not row.box and row.item["inherited_count"]:
                _aggregation(row.item, self.plan.mode, separate=True)
            if spaces := self.plan.related(row):
                ui.label(t(self.capacity_key)).classes("font-semibold")
                _paged(spaces, _capacity)
        total = len(self.plan.rows)
        if total > 1:
            self.bar.set_visibility(True)
            with self.bar, view.action_row().classes(view.LINE + " justify-between"):
                key = "bulk_review_box_index" if self.plan.only_boxes else "bulk_review_item_index"
                ui.label(t(key, number=index + 1, count=total)).classes(view.MUTED).props("role=status")
                with view.action_row().classes("gap-2"):
                    for caption, offset in (("previous", -1), ("next", 1)):
                        ui.button(t(caption), on_click=partial(self.inspect, index + offset)).props(
                            view.FLAT + f" data-review-{caption}").set_enabled(0 <= index + offset < total)

    def capacity(self):
        self.screen("capacity")
        p = self.plan
        with self.body:
            with view.action_row().classes(view.LINE + " justify-between"):
                self.back()
                ui.label(f"{t(self.capacity_key)} ({len(p.spaces)})").classes("font-bold text-base")
            with view.action_row().classes("items-center gap-2 " + view.MUTED):
                ui.label(t("movement_before"))
                ui.icon("arrow_forward", size="16px").classes(ARROW)
                ui.label(t("movement_after"))
            summary = p.summary()
            for group, data in summary.items():
                _capacity(data, title=t("bulk_review_" + group))
            if p.retained_reservations():
                view.note(t("bulk_review_reserved"))
            spaces = list(p.spaces.values())
            if summary and len(spaces) > len(summary):
                with ui.expansion(render_message("resource_details.details"), icon="grid_on").props(
                    "dense data-review-breakdown"
                ).classes("w-full rounded-lg border border-slate-200"):
                    _paged(spaces, _capacity)
            elif not summary:
                _paged(spaces, _capacity)
