"""Show the authorized boxes and aggregations of one space."""

import asyncio
from functools import partial
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .physical_location_controls import display_location
from .physical_space_context import dialog_footer, dialog_title
from .physical_space_grid import page_controls
from .physical_space_messages import space_text as t
from .physical_space_review import aggregation_count


BASE = "/api/v1/physical-spaces"
SIZE = 5
GROUPS = {"boxes": "boxes", "aggregations": "holdings_aggregations", "waiting": "holdings_waiting"}
SIDES = ("current", "assigned")


def picture(group, size):
    return ui.icon(f"svguse:/static/physical-spaces/holdings.svg#{group}|0 0 116 84", size=size).props(
        "aria-hidden=true data-holdings-picture").classes("shrink-0").style("height:0.725em")


def subject(group, title, subtitle, *, technical=False):
    with ui.grid(columns="auto minmax(0,1fr)").classes(
            "w-full items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"):
        picture(group, "min(15vw,74px)")
        with ui.column().classes("min-w-0 gap-0 items-start"):
            ui.label(title).props("dir=ltr" if technical else "dir=auto").classes(
                "max-w-full break-words text-lg font-semibold")
            if subtitle:
                ui.label(subtitle).props("dir=auto").classes("max-w-full break-words text-sm text-slate-600")


def _caption(side):
    if side == "current":
        return render_message("entity_metadata.field.current_location")
    return render_message("entity_metadata.field.assigned_location")


def _place(location, side, site_id, *, is_box=False, show_box=True):
    address = location.get("address")
    box = location.get("box_code")
    with ui.column().classes("min-w-0 gap-0.5 items-start leading-snug"):
        if location.get("restricted"):
            ui.label(t("unknown")).classes("text-sm text-slate-600")
            return
        if not address:
            if box and show_box:
                ui.label(box).props("dir=ltr").classes("text-sm font-semibold")
            missing = "holdings_waiting" if is_box or box else "not_recorded"
            ui.label(t("holdings_unassigned" if side == "assigned" else missing)).classes("text-sm text-slate-600")
            return
        if not location.get("name"):
            ui.label(display_location(address)).classes("text-sm")
            return
        if box and show_box:
            with ui.row().classes("detail-action-row items-center gap-1 text-sm font-medium"):
                ui.label(t("holdings_box"))
                ui.label(box).props("dir=ltr")
        else:
            title = " · ".join(filter(None, (location["parent_name"], location["name"])))
            if site_id and site_id != location["site_id"]:
                title = location["site_name"]
            ui.label(title).props("dir=auto").classes("text-sm font-medium break-words max-w-full")
        ui.label(address).props("dir=ltr").classes("max-w-full break-all text-xs text-slate-600")


def _mini(group):
    icon, color, background = {
        "boxes": ("inventory_2", "primary", "bg-[#edf6ff]"),
        "waiting": ("schedule", "amber-9", "bg-[#fff8e9]"),
        "aggregations": ("folder", "teal-8", "bg-[#e8f8f3]"),
    }[group]
    with ui.element("span").classes("grid place-items-center rounded-lg w-8 h-8 " + background):
        ui.icon(icon, size="19px", color=color).props("aria-hidden=true")


def contents_status(count, restricted, *, show_count=True):
    if count and show_count:
        ui.label(aggregation_count(count))
    if restricted:
        with ui.row().classes("detail-action-row items-center gap-1 text-sm text-amber-900"):
            ui.icon("lock_outline", size="16px").props("aria-hidden=true")
            ui.label(t("holdings_partial" if count else "holdings_restricted"))
    elif not count:
        ui.label(t("holdings_empty_contents")).classes("text-sm text-slate-600")


def full_badge(box):
    if box.get("full"):
        ui.badge(t("full"), color="amber-2", text_color="amber-10").props("data-box-full")


def _aggregation_details(browser, node, row, revision, parent=None, origin=None):
    if not browser.current(revision):
        return

    async def inspect(identity):
        dialog.close()
        if identity != origin:
            if parent:
                parent.close()
            with browser.host:
                await browser.box_details(node, identity, revision)

    with ui.dialog() as dialog, ui.card().props("data-holding-aggregation").classes("w-[32rem] max-w-full gap-4"):
        dialog_title(dialog, t("holdings_aggregation_details"), "folder")
        subject("aggregations", row["title"], row["code"])
        links = {}
        with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-4"):
            for side in SIDES:
                loc = row[side]
                with ui.column().classes("min-w-0 gap-1"):
                    ui.label(_caption(side)).classes("text-xs font-semibold text-slate-600")
                    _place(loc, side, node and node.get("site_id"), show_box=False)
                if loc.get("box_id"):
                    links.setdefault(loc["box_id"], []).append(side)
        for identity, sides in links.items():
            loc = row[sides[0]]
            key = "holdings_container" if len(sides) == 2 else sides[0] + "_box"
            with ui.column().classes("w-full gap-1"):
                ui.label(t(key)).classes("text-sm font-semibold")
                with ui.button(on_click=partial(inspect, identity)).props("flat no-caps").classes("w-full px-1"):
                    with ui.grid(columns="auto minmax(0,1fr) auto").classes("w-full gap-2 items-center text-start"):
                        _mini("boxes")
                        with ui.column().classes("min-w-0 gap-0 items-start"):
                            ui.label(loc["box_code"]).props("dir=ltr")
                            if loc.get("reference"):
                                ui.label(loc["reference"]).props("dir=auto").classes("text-xs text-slate-600 break-all")
                        ui.icon("chevron_right").classes("rtl:-scale-x-100")
        with dialog_footer():
            ui.button(t("previous" if parent else "close"), on_click=dialog.close).props("flat no-caps")
    dialog.open()


def member_button(browser, node, row, revision, dialog, box_id):
    with ui.column().props("role=listitem").classes("w-full"):
        with ui.button(on_click=partial(_aggregation_details, browser, node, row, revision, dialog, box_id)).props(
                "flat no-caps aria-haspopup=dialog").classes("w-full px-1 py-2"):
            with ui.grid(columns="auto minmax(0,1fr) auto").classes("w-full gap-2 items-center text-start"):
                _mini("aggregations")
                with ui.column().classes("gap-1 min-w-0 items-start"):
                    ui.label(row["title"]).props("dir=auto").classes("font-semibold break-words max-w-full")
                    ui.label(row["code"]).props("dir=ltr").classes("break-all text-xs text-slate-600")
                    with ui.row().classes("detail-action-row gap-1.5"):
                        if row["present"]:
                            ui.badge(t("occupied"), color="teal-1", text_color="teal-10")
                        if row["home"]:
                            ui.badge(t("reserved"), color="blue-1", text_color="blue-10")
                ui.icon("chevron_right").classes("rtl:-scale-x-100")


class Holdings:
    """Keep the page and sort choices for the selected space. Read fresh data on each visit."""

    def __init__(self, browser):
        self.browser = browser
        self.space = None
        self.group = "boxes"
        self.pages = {}
        self.orders = {}

    async def read(self, key, known, revision):
        if self.space != key:
            self.space, self.group = key, "boxes"
            self.pages.clear()
            self.orders.clear()
        group = self.group
        page = self.pages.get(group, 0)
        sort, descending = self.orders.get(group, ("code", False))
        params = dict(view=group, limit=SIZE, offset=page*SIZE, sort=sort, descending=descending)
        request = self.browser.api.request

        def registered():
            return request("GET", f"{BASE}/sites/{key}/boxes",
                           params=params if group == "waiting" else {"view": "counts"})

        placed = request("GET", f"{BASE}/nodes/{key}/holdings",
                         params={"view": "counts"} if group == "waiting" else params)
        waiting = None
        if known and known["space_type"] == "site":
            data, waiting = await asyncio.gather(placed, registered())
        else:
            data = await placed
            if self.browser.current(revision) and data["space"]["space_type"] == "site":
                waiting = await registered()
        totals = data["totals"]
        if waiting is not None:
            totals["waiting"] = waiting["total"]
        if page and page*SIZE >= totals[group] and self.browser.current(revision):
            self.pages[group] = max(0, (totals[group]-1)//SIZE)
            return await self.read(key, data["space"], revision)
        return data["space"], totals, (waiting if group == "waiting" else data)["items"]

    async def switch(self, group, *, page=None, order=None):
        self.group = group
        if order is not None:
            self.orders[group] = order
            page = 0
        if page is not None:
            self.pages[group] = page
        await self.browser.details("holdings")

    async def go_page(self, page):
        await self.switch(self.group, page=page)

    def register(self, node, revision):
        keys = {}
        browser = self.browser

        async def save():
            if not browser.current(revision) or not submit.enabled:
                return
            submit.disable()
            ref = (reference.value or "").strip()
            try:
                box = await browser.api.request("POST", f"{BASE}/sites/{node['id']}/boxes",
                    json={"external_reference": ref or None},
                    headers={"Idempotency-Key": keys.setdefault(ref, str(uuid4()))})
            except ApiError as error:
                if browser.current(revision):
                    feedback.set_text(browser.error_text(error))
                    submit.enable()
                return
            dialog.close()
            if browser.current(revision):
                ui.notify(t("holdings_registered") + " · " + box["code"], color="positive")
                await self.switch("waiting", order=("registered", True))

        with ui.dialog() as dialog, ui.card().props("data-holdings-register").classes("w-[30rem] max-w-full gap-4"):
            dialog_title(dialog, t("holdings_register"), "add_box")
            subject("waiting", (node.get("localized") or node)["name"], t("registration_site")+" · "+node["full_address"])
            reference = ui.input(t("holdings_reference")).props(
                'outlined clearable autofocus data-box-reference-input input-style="unicode-bidi:plaintext"').classes("w-full")
            ui.label(t("holdings_register_hint")).classes("text-sm text-slate-600")
            feedback = ui.label().props("role=alert").classes("text-negative empty:hidden")
            with dialog_footer():
                ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat no-caps")
                submit = ui.button(t("holdings_register"), on_click=save).props("unelevated no-caps")
        dialog.open()

    def _actions(self, node, revision, totals):
        from .physical_bulk_dialogs import bulk_dialog, assign_waiting

        actions = []
        if "waiting" in totals and node.get("can_administer"):
            actions.append(("holdings_register", "add_box", partial(self.register, node, revision)))
        if node.get("can_move") and node["publication"] == "published":
            command = assign_waiting if totals.get("waiting") else bulk_dialog
            actions.append(("holdings_bulk", "drive_file_move", partial(command, self.browser, node, revision)))
        return actions

    @staticmethod
    def _buttons(actions, dialog=None):
        for label, icon, callback in actions:
            def activate(command=callback):
                if dialog is None:
                    command()
                elif dialog.value:
                    with dialog.parent_slot:
                        command()
                    dialog.close()
            ui.button(t(label), icon=icon, on_click=activate).props(
                "flat dense no-caps align=left aria-haspopup=dialog").classes(
                "detail-action-row w-full justify-start text-start text-sm")

    def _card(self, group, number):
        selected = self.group == group
        color = ("border-[#218cd5] from-[#edf6ff] to-[#ddf0ff] text-[#1177bf]" if selected
                 else "border-[#dce5ef] from-white to-[#f6f9fc] text-slate-800")
        label = t(GROUPS[group])
        with ui.button(on_click=partial(self.switch, group), color=None).props(
                f"flat no-caps data-holdings-group={group} aria-pressed={str(selected).lower()}").classes(
                "relative min-w-0 rounded-xl border bg-gradient-to-br p-1 sm:p-2 lg:p-3 " + color) as control:
            control.props["aria-label"] = f"{strip_diagnostic_metadata(label)} · {number:,}"
            control.style("box-shadow:inset 0 0 0 " + ("2px #218cd5" if selected else "1px #dce5ef"))
            if selected:
                ui.element("span").props("aria-hidden=true").classes(
                    "absolute -bottom-1.5 start-1/2 sm:start-6 w-[11px] h-[11px] rotate-45 "
                    "border-b-2 border-r-2 border-[#218cd5] bg-[#edf6ff]")
            with ui.element("span").classes(
                    "w-full flex flex-col-reverse sm:flex-row items-center sm:justify-between gap-1 sm:text-start"):
                with ui.column().classes("min-w-0 gap-1 max-sm:items-center leading-tight"):
                    ui.label(f"{number:,}").props("dir=ltr").classes(
                        "w-fit max-w-full font-semibold text-xl sm:text-[25px] lg:text-[29px] tabular-nums break-all")
                    ui.label(label).classes("max-w-full break-words text-xs sm:text-sm font-semibold")
                picture(group, "clamp(48px,7.25vw,103px)").classes("sm:max-w-[46%]")

    def render(self, node, totals, items, revision):
        group = self.group
        actions = self._actions(node, revision, totals)
        layout = "md:grid-cols-[minmax(0,1fr)_minmax(11rem,20%)]" if actions else ""
        with ui.grid().classes("w-full min-w-0 grid-cols-1 gap-3.5 " + layout).props("data-holdings-summary"):
            with ui.grid(columns=len(totals)).classes("w-full min-w-0 gap-1.5 sm:gap-3").props("role=group") as cards:
                cards.props["aria-label"] = strip_diagnostic_metadata(t("holdings"))
                for key in GROUPS:
                    if key in totals:
                        self._card(key, totals[key])
            if actions:
                with ui.column().props("data-holdings-actions").classes(
                        "w-full gap-0.5 rounded-lg bg-slate-50 px-3 py-2 justify-center max-md:hidden"):
                    ui.label(t("holdings_actions")).classes("px-1 text-[13px] font-semibold text-slate-600")
                    self._buttons(actions)
        with ui.row().classes("detail-action-row w-full items-center justify-between gap-2"):
            ui.label(t(GROUPS[group])).classes("text-base font-bold").props("role=heading aria-level=3")
            ui.label(t("holdings_waiting_hint" if group == "waiting" else "holdings_scope")).classes(
                "text-[13px] text-slate-600 max-md:hidden")
            with ui.row().classes("detail-action-row items-center gap-2 md:hidden"):
                if items:
                    self._sort_menu()
                if actions:
                    def mobile():
                        with ui.dialog() as popup, ui.card().classes("w-80 max-w-full"):
                            dialog_title(popup, t("holdings_actions"), "tune")
                            self._buttons(actions, popup)
                        popup.on("hide", popup.delete)
                        popup.open()
                    ui.button(t("holdings_menu"), icon="tune", on_click=mobile).props("outline dense no-caps")
        if not items:
            with ui.column().classes("w-full items-center text-center gap-2 py-8").props("role=status"):
                picture(group, "68px")
                title = "no_registered_boxes" if group == "waiting" else "holdings_empty_" + group
                ui.label(t(title)).classes("font-semibold")
                if group == "waiting":
                    ui.label(t("holdings_empty_waiting")).classes("text-sm text-slate-600")
                elif not totals["boxes"] and not totals["aggregations"]:
                    ui.label(t("no_holdings")).classes("text-sm text-slate-600")
            return
        self._table(node, items, totals[group], revision)

    def _columns(self):
        if self.group == "waiting":
            return {"code": t("holdings_box"), "registered": t("box_registered_at"), "contents": t("holdings_contents")}
        return {"code": t("holdings_box" if self.group == "boxes" else "holdings_aggregation"),
                **{side: _caption(side) for side in SIDES}}

    def _sort_menu(self):
        with ui.button(t("holdings_sort"), icon="sort").props("flat dense no-caps"), ui.menu():
            for key, label in self._columns().items():
                for desc in (False, True):
                    ui.menu_item(label + (" ↓" if desc else " ↑"),
                                 on_click=partial(self.switch, self.group, order=(key, desc)))

    def _table(self, node, items, total, revision):
        # Native table elements keep the column headings when rows stack on a narrow screen.
        columns = self._columns()
        group = self.group
        sort, desc = self.orders.get(group, ("code", False))
        with ui.element("div").classes("w-full rounded-xl border border-slate-200 overflow-hidden"):
            with ui.element("table").classes("w-full table-fixed border-collapse text-start").props(
                    "data-holdings-table") as table:
                table.props["aria-label"] = strip_diagnostic_metadata(t(GROUPS[group]))
                with ui.element("thead").classes("bg-[#eef7fd] text-[#35546f] max-md:hidden"), ui.element("tr"):
                    for key, label in columns.items():
                        with ui.element("th").props("scope=col").classes(
                                "text-start px-2 py-1 " + ("w-[30%]" if key == "code" else "")) as head:
                            if sort == key:
                                head.props["aria-sort"] = "descending" if desc else "ascending"
                            icon = ("arrow_downward" if desc else "arrow_upward") if sort == key else "unfold_more"
                            action = partial(self.switch, group, order=(key, sort == key and not desc))
                            with ui.button(on_click=action, color=None).props(
                                    f"flat dense no-caps data-holdings-sort={key}").classes("text-[13px] font-semibold"):
                                ui.label(label)
                                ui.icon(icon, size="16px").classes("ms-1")
                    ui.element("th").classes("w-9").props("aria-hidden=true")
                with ui.element("tbody").classes("max-md:block"):
                    for item in items:
                        self._row(node, item, revision, list(columns.values()))
            if total > SIZE:
                with ui.element("div").classes("w-full border-t border-slate-200 px-3 py-2"):
                    page_controls(self.pages.get(group, 0), total, self.go_page, SIZE)

    def _row(self, node, item, revision, labels):
        group = self.group
        agg = group == "aggregations"
        action = (partial(_aggregation_details, self.browser, node, item, revision) if agg else
                  partial(self.browser.box_details, node, item["id"], revision))
        with ui.element("tr").props("data-holding-row").classes(
                "relative text-sm border-t border-slate-200 cursor-pointer hover:bg-[#f7fbfe] focus-within:bg-slate-50 "
                "max-md:grid max-md:grid-cols-2 max-md:gap-2 max-md:p-3").on("click", action):
            with ui.element("td").classes("md:px-3 md:py-2 max-md:col-span-2 max-md:pe-6"):
                with ui.button().on("click.stop", action).props("flat no-caps dense aria-haspopup=dialog").classes(
                        "w-full px-0 text-start"):
                    with ui.grid(columns="auto minmax(0,1fr)").classes("w-full gap-2.5 items-center"):
                        _mini(group)
                        with ui.column().classes("gap-0 items-start leading-snug min-w-0"):
                            ui.label(item["title"] if agg else item["code"]).props("dir=auto" if agg else "dir=ltr").classes(
                                "font-semibold text-sm max-w-full break-words")
                            sub = item["code"] if agg else item.get("external_reference")
                            if sub:
                                ui.label(sub).props("dir=ltr" if agg else "dir=auto").classes(
                                    "text-xs font-normal text-slate-600 max-w-full break-words")
                            full_badge(item)
            for index, side in enumerate(SIDES, 1):
                with ui.element("td").classes("md:px-3 md:py-2.5 min-w-0 text-start"):
                    ui.label(labels[index]).classes("md:hidden text-xs font-semibold text-slate-600")
                    if group == "waiting":
                        if index == 1:
                            ui.label(self.browser.format_time(item["date_created"]).split(",")[0])
                        else:
                            contents_status(item["member_count"], item["restricted"])
                    elif side == "assigned" and item["current"].get("address") and item["current"] == item["assigned"]:
                        with ui.row().classes("detail-action-row items-center gap-1 text-teal-800 text-[13px] font-medium"):
                            ui.icon("check_circle_outline", size="16px")
                            ui.label(t("holdings_same"))
                    else:
                        _place(item[side], side, node["site_id"], is_box=not agg)
            with ui.element("td").classes("max-md:absolute max-md:end-2 max-md:top-4"):
                ui.icon("chevron_right", size="19px", color="primary").classes("rtl:-scale-x-100")

