"""Select separately stored children for a change of current location."""
from functools import partial
from math import ceil

from nicegui import ui

from . import physical_location_views as view
from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_location_controls import display_location
from .physical_space_messages import space_text as t


PAGE_SIZE = 4
CARD = "w-full !max-w-[668px] !max-h-[92dvh] flex-nowrap gap-0 p-0 rounded-xl overflow-hidden"
FOOT = view.FOOT.replace("justify-between", "justify-end")
PANEL = "w-full gap-0 rounded-lg border border-slate-200 overflow-hidden shrink-0"


def movement_header(item, title, icon, close):
    with view.action_row().props("data-movement-header").classes(
        "w-full shrink-0 flex-nowrap items-center gap-3 px-4 sm:px-6 py-4 border-b border-slate-200"
    ):
        emblem = ui.icon(icon, size="24px").props("aria-hidden=true").classes(
            "shrink-0 rounded-xl bg-blue-50 p-2 sm:p-3 text-primary")
        with ui.column().classes("flex-1 min-w-0 gap-1"):
            heading = ui.label(title).props("role=heading aria-level=2 tabindex=-1").classes(
                "text-xl font-bold leading-tight")
            with view.action_row().classes("items-baseline gap-x-2 gap-y-0 text-sm text-slate-600"):
                if item.get("aggregation_number"):
                    ui.label(item["aggregation_number"]).props("dir=ltr").classes("font-semibold break-all")
                if item.get("title"):
                    ui.label(item["title"]).props("dir=auto").classes("min-w-0 break-words")
        ui.button(icon="close", on_click=close).props("flat round dense").props["aria-label"] = t("close")
    return heading, emblem


def packing_transfer(item, destination, origin=None):
    """Show the current location and the proposed box before the save."""
    source = item.get("effective_current_location") or item.get("current_location")
    code = item.get("current_box_code")
    if not origin or not origin.get("box_id"):
        origin = dict(name=code, space_type="box" if code else None, address=source)
    transfer(origin, destination)


def transfer(origin, destination):
    """Keep each technical address separate from its translated name."""
    with ui.grid(columns="1fr auto 1fr").props("data-child-transfer").classes(
        "w-full items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3"
    ):
        for side, place in (("from", origin), ("to", destination)):
            if side == "to":
                ui.icon("arrow_forward", size="26px").classes("text-primary rtl:-scale-x-100")
            with ui.grid().classes("min-w-0 items-center justify-items-center grid-cols-1 sm:grid-cols-[auto_auto] justify-center gap-1 sm:gap-3"):
                level = place.get("space_type")
                if level == "box" and place["address"] == "Awaiting box placement":
                    view.packing_picture(1 if side == "from" else place.get("packed"), "62px")
                elif level == "shelf":
                    ui.icon(f"svguse:/static/physical-spaces/movement.svg#{side}|0 0 94 84",
                            size="76px").props(f"aria-hidden=true data-move-rack={side}")
                elif level:
                    view.picture(level, "76px")
                with ui.column().classes("min-w-0 gap-0 items-center sm:items-start"):
                    ui.label(t("move_from" if side == "from" else "move_to")).classes("text-xs text-slate-600")
                    if place.get("name"):
                        ui.label(place["name"]).props("dir=auto").classes("font-bold break-words")
                    address = place["address"]
                    if not address or address in ("Awaiting box placement", "Missing", "Outside registered spaces"):
                        ui.label(display_location(address)).classes("text-xs text-slate-600 text-center sm:text-start")
                    else:
                        ui.label(address).props("dir=ltr").classes("text-primary text-xs font-medium break-all")


def child_header(title):
    with view.action_row().classes("w-full justify-between items-center px-4 py-2 bg-sky-50 text-slate-600 text-sm"):
        ui.label(title).classes("font-semibold")
        ui.label(render_message("entity_metadata.field.aggregation_number")).classes("max-sm:hidden")


def child_row(row, draft=None, changed=None):
    identity = row["id"]
    with view.action_row().classes(
        "w-full min-h-[52px] items-center flex-nowrap border-t border-slate-200 gap-3 px-3 py-2"
    ).props(f'data-child-id="{identity}"') as line:
        if draft is not None:
            def highlight(active):
                selected = "bg-blue-50 border-s-[3px] border-s-sky-600"
                line.classes(add=selected if active else "", remove="" if active else selected)

            def toggle(event):
                if event.value:
                    draft[identity] = row
                else:
                    draft.pop(identity, None)
                highlight(event.value)
                changed()

            check = ui.checkbox(value=identity in draft, on_change=toggle).props("dense")
            check.props["aria-label"] = f'{row["title"]} · {row["code"]}'
            line.classes("cursor-pointer hover:bg-sky-50")
            line.on("click", lambda: check.set_value(not check.value))
            highlight(check.value)
        ui.icon("folder", size="21px").props("aria-hidden=true").classes("text-primary")
        with ui.grid().classes("flex-1 min-w-0 grid-cols-1 sm:grid-cols-[1fr_auto] sm:items-center gap-0 sm:gap-3"):
            with ui.column().classes("min-w-0 gap-0"):
                ui.label(row["title"]).props("dir=auto").classes("font-semibold break-words")
                if row.get("current_address"):
                    with view.action_row().classes("items-center gap-1 text-xs text-slate-600"):
                        ui.icon("inventory_2" if row.get("current_box_code") else "place", size="15px").props("aria-hidden=true")
                        view.location_line(row.get("current_box_code"), row["current_address"])
            ui.label(row["code"]).props("dir=ltr").classes("text-sm text-slate-600 break-all justify-self-start sm:max-w-[215px]")


class ChildSelection:
    """Keep confirmed rows for this destination. Each picker has a separate draft."""

    def __init__(self, api, item, dialog, error_message, show_source):
        self.api = api
        self.item = item
        self.dialog = dialog
        self.error_message = error_message
        self.show_source = show_source
        self.host = ui.column().classes("w-full gap-2")
        self.host.set_visibility(False)
        self.confirmed = {}
        self.target = None
        self.first = None
        self.origin = None
        self.destination = None
        self.generation = 0

    async def fetch(self, page):
        params = {"offset": PAGE_SIZE * page, "limit": PAGE_SIZE}
        if self.destination.get("box_id"):
            params["destination_box_id"] = self.destination["box_id"]
        return await self.api.request(
            "GET", f"/api/v1/physical-spaces/aggregations/{self.item['id']}/accompanying-options",
            params=params)

    def current(self, generation):
        return not self.dialog.is_deleted and self.dialog.value and generation == self.generation

    def update(self, controls, destination):
        space = controls["current_space_id"]
        box = controls["current_box_id"]
        target = (space.value, box.value)
        if self.target == target:
            return
        self.generation += 1
        self.target = target
        self.confirmed.clear()
        self.host.clear()
        self.host.set_visibility(False)
        self.origin = self.destination = self.first = None
        original = self.item.get("current_space_id")
        address = self.item.get("effective_current_location") or self.item.get("current_location")
        if space.value is None and box.value:
            old_box = self.item.get("current_box_id")
            if original or box.value == old_box or (not old_box and address != "Awaiting box placement"):
                return
            self.destination = dict(id=None, box_id=box.value, name=box.options[box.value],
                                    packed=(destination or {}).get("packed"),
                                    space_type="box", address="Awaiting box placement")
        else:
            if (space.value or 0) <= 0 or space.value == original:
                return
            if not original and address in (None, "", "Missing", "Outside registered spaces", "Awaiting box placement"):
                return
            if original and original < 0:
                return
            self.destination = destination if destination and destination["id"] == space.value else dict(
                id=space.value, address=space.options[space.value],
                name=box.options.get(box.value), space_type="box" if box.value else None)
        # A single picker action can change both controls.
        with self.host:
            ui.timer(.01, partial(self.refresh, self.generation), once=True)

    async def refresh_after_conflict(self, error):
        if self.confirmed and error.status_code in {403, 404, 409, 412}:
            self.confirmed.clear()
            self.host.set_visibility(False)
            self.first = None
            await self.refresh(self.generation)

    async def refresh(self, generation):
        if not self.current(generation):
            return
        try:
            data = await self.fetch(0)
        except ApiError as err:
            if self.current(generation):
                self.host.clear()
                self.host.set_visibility(True)
                with self.host:
                    ui.label(self.error_message(err)).props("role=alert").classes("text-negative")
                    ui.button(t("wizard_retry"), icon="refresh", on_click=partial(self.refresh, generation)).props(view.FLAT)
            return
        if not self.current(generation):
            return
        self.host.clear()
        self.origin = data["origin"]
        self.show_source(self.origin)
        self.first = data
        show = bool(data["total"] and self.origin and
                    (self.origin["id"], self.origin.get("box_id")) != self.target)
        self.host.set_visibility(show)
        if not show:
            return
        with self.host:
            with ui.button(on_click=self.open).props("flat no-caps data-select-children").classes(
                "w-full bg-blue-50 rounded-lg border border-blue-200 px-3 py-2"
            ):
                with ui.grid(columns="auto 1fr auto auto").classes("w-full items-center gap-2 text-start"):
                    ui.icon("account_tree", size="19px")
                    ui.label(t("accompanying")).classes("min-w-0 font-semibold")
                    self.badge = ui.label().classes("bg-white rounded border border-blue-100 px-2 py-1 text-xs font-semibold max-sm:col-start-2 max-sm:row-start-2 justify-self-start")
                    ui.icon("chevron_right", size="18px").classes("rtl:-scale-x-100 max-sm:col-start-4")
            self.count()
            help_text = (t("move_children_box_help") if self.origin.get("box_id")
                         else t("move_children_help", origin=self.origin["name"]))
            ui.label(help_text).classes(view.MUTED)

    def count(self):
        total = self.first["total"]
        self.badge.set_text(t("move_children_summary", count=len(self.confirmed), total=total)
                            if self.confirmed else t("move_children_count", count=total))

    def review(self):
        if self.confirmed:
            with ui.column().classes(PANEL).props("data-confirmed-children"):
                child_header(f'{t("move_children_selected")} ({len(self.confirmed)})')
                for row in self.confirmed.values():
                    child_row(row)
        if self.origin and self.origin.get("box_id") and self.host.visible and self.first:
            if not self.confirmed and self.first["total"] == 1 and self.first["items"]:
                row = self.first["items"][0]
                if row.get("current_box_code"):
                    ui.label(t("move_child_stays", title=row["title"], box=row["current_box_code"])).classes(view.MUTED)
                    return
            if not self.confirmed:
                ui.label(t("move_children_box_choose")).classes(view.MUTED)
        elif self.confirmed or self.host.visible and self.first:
            ui.label(t("move_children_review")).classes(view.MUTED)

    def open(self):
        generation = self.generation
        draft = dict(self.confirmed)
        total = self.first["total"]
        loading = False

        def active():
            return self.current(generation) and not picker.is_deleted and picker.value

        def changed():
            counter.set_text(str(len(draft)))
            confirm.set_enabled(not loading and draft.keys() != self.confirmed.keys())

        def accept():
            if active() and confirm.enabled:
                self.confirmed = draft.copy()
                self.count()
                picker.close()

        async def load(page):
            nonlocal loading
            if not active() or loading:
                return
            loading = True
            progress.set_visibility(True)
            confirm.disable()
            error.set_text("")
            try:
                data = await self.fetch(page)
                if not active():
                    return
                if data["origin"] != self.origin or data["total"] != total or not data["items"]:
                    picker.close()
                    self.confirmed.clear()
                    ui.notify(t("move_children_changed"), type="warning")
                    await self.refresh(generation)
                    return
                draw(data, page)
            except ApiError as err:
                if active():
                    error.set_text(self.error_message(err))
            finally:
                loading = False
                if active():
                    progress.set_visibility(False)
                    changed()

        def draw(data, page):
            pages.clear()
            with pages:
                child_header(t("move_children_eligible"))
                for row in data["items"]:
                    child_row(row, draft, changed)
                if total > PAGE_SIZE:
                    with view.action_row().classes("w-full items-center justify-end border-t border-slate-200 p-2 gap-2"):
                        ui.label(t("move_children_page", page=page+1, pages=ceil(total/PAGE_SIZE))).classes(
                            "me-auto text-sm text-slate-600")
                        ui.button(t("previous"), on_click=partial(load, page-1)).props(view.FLAT).set_enabled(page > 0)
                        ui.button(t("next"), on_click=partial(load, page+1)).props(view.FLAT).set_enabled(data["has_more"])

        with ui.dialog() as picker, ui.card().classes(CARD).props("data-child-selector"):
            movement_header(self.item, t("accompanying"), "account_tree", picker.close)
            with ui.column().classes(view.BODY + " gap-4"):
                transfer(self.origin, self.destination)
                choice = (t("move_children_box_choose") if self.origin.get("box_id")
                          else t("move_children_choose", origin=self.origin["name"]))
                ui.label(choice).classes(view.MUTED)
                pages = ui.column().classes(PANEL)
                progress = ui.linear_progress(show_value=False).props("indeterminate")
                progress.set_visibility(False)
                error = ui.label().props("role=alert").classes("text-negative text-sm")
                error.bind_visibility_from(error, "text", backward=bool)
            with view.action_row().classes(FOOT):
                with view.action_row().props("role=status").classes("me-auto max-sm:w-full items-center gap-2 text-sm text-slate-600"):
                    counter = ui.label().classes("bg-blue-50 text-primary font-bold rounded-md px-2 py-1")
                    ui.label(t("move_children_total", total=total))
                ui.button(render_message("common.action.cancel"), on_click=picker.close).props("flat no-caps")
                confirm = ui.button(t("move_children_confirm"), icon="check", on_click=accept).props(view.PRIMARY)
            draw(self.first, 0)
            changed()
        picker.on("hide", picker.delete)
        picker.open()
