"""Plan a physical move. Verify each trip separately at the time of the work."""

import asyncio
from datetime import date, datetime, time, timedelta
from functools import partial
from uuid import uuid4

from nicegui import ui

from . import physical_location_views as view
from .api_client import ApiError
from .locale_services import current_locale_context, working_datetime_to_utc
from .physical_bulk_dialogs import BASE
from .physical_bulk_picker import filter_field, pages_bar, pick_space
from . import physical_move_views as cards
from .physical_move_views import art, badge, heading, label, number
from .remote_select import RemoteSelect
from .i18n_catalogue import strip_diagnostic_metadata
from .physical_space_messages import space_text as t

URL = BASE + "/moves"
STATES = ("draft", "released", "active", "paused", "complete", "cancelled", "expired")
WORK = ("released", "active", "paused")
INPUT = "outlined dense clearable"


def code(text):
    return view.technical(text or "—").classes("text-xs break-all")


def instant(value, offset):
    day = date.fromisoformat(value) + timedelta(days=offset)
    return working_datetime_to_utc(datetime.combine(day, time.min), current_locale_context()[1]).isoformat()


class Orders:
    def __init__(self, browser, scope):
        self.browser = browser
        self.revision = browser.revision
        self.scope = scope
        self.inline = False
        self.mine = False
        self.query = {}
        self.page = 0
        self.sort = "updated_at"
        self.descending = True
        self.sequence = 0

    def active(self):
        return self.browser.current(self.revision) and (self.inline or self.browser.workspace_view == "moves")

    async def open(self):
        with self.browser.body, ui.column().classes("w-full gap-3 p-4 max-sm:px-2").props("data-move-orders"):
            with view.action_row().classes(view.LINE + " justify-between"):
                with view.action_row().classes("items-center flex-nowrap gap-2"):
                    art("trolley", "clamp(68px,10vw,106px)")
                    ui.label(label("orders")).classes("font-bold text-xl").props("role=heading aria-level=2")
                self.tabs = view.action_row().classes(cards.SEGMENT).props("data-order-scopes")
                ui.button(label("new"), icon="add", on_click=self.create).props(
                    view.PRIMARY + " data-order-new"
                )
            if self.scope:
                self.scope_chip = ui.chip(label("scope"), removable=True, on_value_change=self.unscope)
            with ui.grid().classes(
                "w-full items-start gap-2 grid-cols-2 lg:grid-cols-[minmax(0,2.1fr)_1.15fr_1fr_auto_auto]"
            ):
                self.q = (
                    ui.input(label("query"))
                    .props(INPUT + " maxlength=200")
                    .classes("min-w-0 w-full max-lg:col-span-2")
                    .on("keydown.enter", self.submit)
                )
                with self.q.add_slot("prepend"):
                    ui.icon("search", size="20px", color="primary")
                self.worker = self.worker_filter()
                self.state = (
                    ui.select({k: label(k) for k in STATES}, label=label("state"))
                    .props(INPUT)
                    .classes("w-full min-w-0")
                )
                self.filters = ui.button(t("loc_filters"), icon="tune", on_click=self.expand).props(
                    view.OUTLINE + " data-order-filters aria-expanded=false"
                )
                ui.button(label("search"), icon="search", on_click=self.submit).props(
                    view.PRIMARY + " data-order-search"
                )
            with ui.grid().classes(
                "w-full items-end gap-2 rounded-xl bg-slate-50 p-3 grid-cols-2 sm:grid-cols-[1fr_1fr_1fr_auto]"
            ).props("data-order-extra") as self.extra:
                self.site = filter_field(self.browser, "site")
                self.start = (
                    ui.input(label("from"))
                    .props("type=date stack-label outlined dense")
                    .classes("resource-date-field w-full min-w-0")
                )
                self.end = (
                    ui.input(label("to"))
                    .props("type=date stack-label outlined dense")
                    .classes("resource-date-field w-full min-w-0")
                )
                ui.button(t("req_clear_filters"), icon="restart_alt", on_click=self.reset).props(view.FLAT)
                for control in (self.start, self.end, self.site):
                    control.on_value_change(self.update_filters)
            self.extra.set_visibility(False)
            self.feedback = ui.label().props("role=status").classes("empty:hidden text-negative")
            self.table = ui.column().classes("w-full gap-3 min-w-0")
            with view.action_row().classes("w-full justify-end"):
                refresh = ui.button(icon="refresh", on_click=self.refresh).props(
                    view.FLAT + " data-move-refresh"
                )
                refresh.tooltip(label("refresh"))
                refresh.props["aria-label"] = strip_diagnostic_metadata(label("refresh"))
        await self.load()

    def worker_filter(self):
        # The options use the access rules of this directory, including the initial space or box scope.
        position = {"offset": 0, "query": ""}
        with ui.column().classes("w-full min-w-0 gap-0"):
            control = (
                RemoteSelect({}, label=label("worker"), with_input=True, clearable=True)
                .props("outlined dense options-dense behavior=menu input-debounce=0 maxlength=120")
                .classes("w-full min-w-0")
            )
            with view.action_row().classes("gap-1") as arrows:
                previous = (
                    ui.button(icon="chevron_left", on_click=lambda: move(-1))
                    .props(view.FLAT)
                    .tooltip(t("previous"))
                )
                following = (
                    ui.button(icon="chevron_right", on_click=lambda: move(1))
                    .props(view.FLAT)
                    .tooltip(t("next"))
                )
                for button in (previous, following):
                    button.classes("rtl:-scale-x-100")
            arrows.set_visibility(False)

        async def options(query):
            if query != position["query"]:
                position.update(query=query, offset=0)
            offset = position["offset"]
            params = dict(self.scope, worker_options=True, worker=query, offset=offset, limit=25)
            data = await self.browser.api.request("GET", URL, params=params, _cancellable_read=True)
            if self.active() and not arrows.is_deleted and position == dict(query=query, offset=offset):
                previous.set_enabled(offset > 0)
                following.set_enabled(data["has_more"])
                arrows.set_visibility(bool(offset or data["has_more"]))
            return data

        async def move(delta):
            position["offset"] = max(0, position["offset"] + delta * 25)
            await reload_options(position["query"])
            if self.active() and not control.is_deleted:
                control.run_method("showPopup")

        reload_options = self.browser.bind_selector(
            control,
            "move-workers",
            ("name",),
            ("name",),
            page_loader=options,
            active=lambda: self.active() and not control.is_deleted,
        )
        return control

    def update_filters(self):
        count = sum(bool(c.value) for c in (self.site, self.start, self.end))
        self.filters.set_text(t("loc_filters") + (f" ({count})" if count else ""))

    def expand(self):
        self.extra.set_visibility(not self.extra.visible)
        self.filters.props(f"aria-expanded={str(self.extra.visible).lower()}")

    async def reset(self):
        for field in (self.q, self.worker, self.state, self.site, self.start, self.end):
            field.set_value(None)
        self.update_filters()
        self.query = {}
        await self.load(0)

    async def refresh(self):
        await self.load()

    async def switch(self, mine):
        if self.mine != mine:
            self.mine = mine
            await self.load(0)

    async def unscope(self):
        self.scope = {}
        await self.load(0)

    async def create(self):
        choice = await pick_space(self.browser, self.active, t("bulk_source"), None, None, source=True)
        if choice and self.active():
            await self.edit(choice["id"])

    async def edit(self, key, order=None):
        from .physical_bulk_form import BulkAssignment

        try:
            node = await self.browser.api.request("GET", f"{BASE}/nodes/{key}", params={"part": "properties"})
            if not self.active():
                return
            form = BulkAssignment(self.browser, node, self.revision)
            form.physical_only = True
            if order:
                await restore(form, order)
            if self.active():
                with self.browser.body:
                    form.open()
        except ApiError as exc:
            self.feedback.set_text(self.browser.error_text(exc))

    async def submit(self):
        query = dict(
            q=(self.q.value or "").strip(),
            worker_id=self.worker.value,
            site=self.site.options.get(self.site.value),
            state=self.state.value,
        )
        try:
            if self.start.value:
                query["start"] = instant(self.start.value, 0)
            if self.end.value:
                query["end"] = instant(self.end.value, 1)
            if self.start.value and self.end.value and self.start.value > self.end.value:
                raise ValueError()
        except ValueError:
            self.feedback.set_text(label("invalid"))
            return
        self.query = {k: v for k, v in query.items() if v}
        await self.load(0)

    async def change_sort(self, field, descending):
        self.descending = descending if descending is not None else field == self.sort and not self.descending
        self.sort = field
        await self.load(0)

    async def load(self, page=None):
        if self.inline or not self.active():
            return
        if page is not None:
            self.page = page
        self.sequence += 1
        token = self.sequence
        self.feedback.set_text("")
        params = dict(
            self.query,
            **self.scope,
            mine=self.mine,
            offset=self.page * cards.SIZE,
            limit=cards.SIZE,
            sort=self.sort,
            descending=self.descending,
        )
        self.table.clear()
        with self.table:
            ui.linear_progress(show_value=False).props("indeterminate")
            ui.label(label("loading")).props("role=status").classes(view.MUTED)
        try:
            result = await self.browser.api.request("GET", URL, params=params, _cancellable_read=True)
        except ApiError as exc:
            if self.active() and token == self.sequence:
                self.table.clear()
                self.feedback.set_text(self.browser.error_text(exc))
            return
        if not self.active() or token != self.sequence:
            return
        counts = result["counts"]
        total = counts["mine" if self.mine else "all"]
        if self.page and not result["items"] and total:
            await self.load((total - 1) // cards.SIZE)
            return
        if not total:
            self.page = 0
        self.tabs.clear()
        with self.tabs:
            for flag, key, icon in ((False, "all", "view_list"), (True, "mine", "person_outline")):
                cards.segment(key, icon, self.mine == flag, partial(self.switch, flag), counts[key])
        self.table.clear()
        with self.table:
            cards.directory(self, result)

    async def work(self, key):
        # The list refresh removes its row buttons. Keep the work dialog outside the list.
        with self.browser.host if self.inline else self.browser.body:
            await Work(self, key).open()


async def restore(form, order):
    """Restore the editable criteria. Review the changed proposal before release."""
    p = order["proposal"]
    d = form.draft
    d.mode, d.note = p["mode"], p.get("reason") or ""
    d.match, d.subtree = p["match"], p["subtree"]
    d.grouping = {int(k): v for k, v in p["grouping"].items()}
    form.order = order
    if not p["source_id"]:
        d.method = "items"
        for item in order["edit_lines"][0]["selection"]:
            key = item["kind"], item["id"]
            before = item["before"]
            d.selected[key] = item["code"]
            d.details[key] = dict(
                kind=item["kind"],
                id=item["id"],
                code=item["code"],
                title="",
                capacity=None,
                **{
                    side: dict(
                        address=before[side + "_address"],
                        box_id=before.get(side + "_box_id"),
                        box_code=before.get(side + "_box_code"),
                    )
                    for side in ("current", "assigned")
                },
            )
    spaces = {s["id"]: s for s in order["edit_spaces"]}
    if p.get("placement"):
        d.destination = spaces[p["placement"]["destination_id"]]
        d.strategy = p["placement"]["strategy"]
    elif not p["mappings"] and len(p["branches"]) == 1 and p["branches"][0]["source_id"] == p["source_id"]:
        d.destination = spaces[p["branches"][0]["destination_id"]]
    else:
        d.mapped_only = p.get("mapped_only", False)
        d.branches = [(spaces[b["source_id"]], spaces[b["destination_id"]]) for b in p["branches"]]
        for item in p["mappings"]:
            k = item["kind"], item["id"]
            d.mappings[k] = dict(
                item,
                code=d.selected.get(k, str(k[1])),
                address=spaces[item["destination_id"]]["address"],
                space_type=spaces[item["destination_id"]]["space_type"],
            )
        if p["recommendation_scope"]:
            d.scope = spaces[p["recommendation_scope"]]


def release_controls(form, proposal, result):
    order = getattr(form, "order", {})
    lines = result["lines"]
    unknown = {l["destination"]: l["address"] for l in lines if l["limit"] is None}

    def inspect():
        checks = {}
        with ui.dialog() as dialog, ui.card().classes(view.CARD):
            heading(dialog, label("inspect"), subtitle=form.subtitle)
            with ui.column().classes(view.BODY):
                with view.action_row().classes(view.LINE + " rounded-xl bg-blue-50 p-3"):
                    art(
                        (
                            "slot"
                            if lines[0]["level"] == "slot"
                            else "bare" if lines[0]["level"] == "shelf" else "room"
                        ),
                        "78px",
                    )
                    with ui.column().classes("gap-1 flex-1"):
                        ui.label(f'{label("count")} · {len(lines)}').classes("font-bold text-lg")
                        boxes = sum(line.get("kind") == "box" for line in lines)
                        if boxes and boxes < len(lines):
                            ui.label(
                                f'{t("boxes")} · {boxes}   {t("holdings_aggregations")} · {len(lines)-boxes}'
                            )
                        if any(line["level"] != "slot" for line in lines):
                            places = sum(
                                len(line["members"]) + len(line["dependents"])
                                for line in lines
                                if line["level"] != "slot"
                            )
                            ui.label(f'{label("need")} · {places}')
                        ui.label(label("pending_home" if proposal["mode"] == "move" else "both"))
                        ui.label(label("hold")).classes(view.MUTED)
                with view.action_row().classes(view.LINE + " justify-between"):
                    routes = {
                        side: list(dict.fromkeys(line.get(side) or t("awaiting_placement") for line in lines))
                        for side in ("origin", "address")
                    }
                    cards.route(
                        dict(origin=" / ".join(routes["origin"]), destination=" / ".join(routes["address"]))
                    )
                    trips = ui.label().classes("text-sm font-bold").props("aria-live=polite")
                    badge("draft")

                def show_trips():
                    n = size.value
                    count = (
                        (len(lines) + int(n) - 1) // int(n) if n and n == int(n) and 1 <= n <= 100 else "—"
                    )
                    trips.set_text(f'{label("trip_total")} · {count}')

                with view.action_row().classes(view.LINE):
                    worker_id = order.get("worker_id")
                    worker = (
                        RemoteSelect(
                            {worker_id: order["worker"]} if worker_id else {},
                            label=label("worker"),
                            value=worker_id,
                            with_input=True,
                            clearable=True,
                        )
                        .props("outlined dense options-dense behavior=menu")
                        .classes("flex-1 min-w-44")
                        .tooltip(label("worker_default"))
                    )
                    form.browser.bind_selector(
                        worker,
                        "users",
                        ("name",),
                        ("name",),
                        filters={"status": "active", "account_type": "person"},
                        active=lambda: not worker.is_deleted and form.active(),
                    )
                    size = (
                        ui.number(label("size"), value=order.get("trip_size", 5), min=1, max=100, step=1)
                        .props("outlined dense")
                        .classes("w-36")
                    )
                size.on_value_change(show_trips)
                show_trips()
                ui.label(label("worker_default")).classes(view.MUTED)
                if unknown:
                    ui.label(label("unknown")).classes("font-semibold text-amber-900")
                    for k, address in unknown.items():
                        with view.action_row().classes(view.LINE):
                            code(address)
                            checks[k] = ui.checkbox(label("fit"))
                feedback = ui.label().classes("empty:hidden text-negative").props("role=alert")
                conflicts = ui.column().classes("w-full gap-1 empty:hidden").props("data-order-conflicts")
            tokens = {}

            async def submit(release):
                if not size.value or size.value != int(size.value) or not 1 <= size.value <= 100:
                    feedback.set_text(label("invalid"))
                    return
                if release and not all(ch.value for ch in checks.values()):
                    feedback.set_text(label("fit_error"))
                    return
                data = dict(
                    proposal=dict(proposal, review_token=result["review_token"]),
                    trip_size=int(size.value),
                    worker_id=worker.value,
                    fit=[k for k, ch in checks.items() if ch.value],
                    release=release,
                    order_id=order.get("id"),
                    version=order.get("version"),
                )
                if all("destination" in line for line in lines):
                    data["reviewed"] = [
                        dict(kind=line["kind"], id=line["id"], destination_id=line["destination"])
                        for line in lines
                    ]
                conflicts.clear()
                buttons.props("inert")
                dialog.props("persistent")
                try:
                    receipt = await form.browser.api.request(
                        "POST",
                        URL,
                        json=data,
                        headers={"Idempotency-Key": tokens.setdefault(str(data), str(uuid4()))},
                    )
                except ApiError as exc:
                    if feedback.is_deleted:
                        return
                    feedback.set_text(form.browser.error_text(exc))
                    if isinstance(exc.detail, dict) and exc.detail.get("conflicts"):
                        feedback.set_text(label("conflict"))
                        by_item = {(line["kind"], line["id"]): line for line in lines}
                        groups = {}
                        for row in exc.detail["conflicts"]:
                            line = by_item.get((row["kind"], row["id"]))
                            if line:
                                groups.setdefault((line["address"], row["order_id"]), []).append(line["code"])

                        def revise():
                            dialog.close()
                            form.main()

                        with conflicts:
                            for (address, other), codes in groups.items():
                                with ui.column().classes(view.GROUP + " text-sm gap-1"):
                                    with view.action_row().classes(view.LINE):
                                        ui.icon("lock", color="warning")
                                        code(address).classes("font-bold")
                                        ui.space()
                                        code(number(other))
                                    code(" · ".join(codes))
                            ui.button(t("bulk_assignment"), icon="edit_location_alt", on_click=revise).props(
                                view.OUTLINE
                            )
                    buttons.props(remove="inert")
                    dialog.props(remove="persistent")
                    return
                dialog.close()
                form.dialog.close()
                if form.browser.current(form.revision):
                    browser = form.browser
                    if release and getattr(browser, "tab", None) == "holdings":
                        orders = Orders(browser, {})
                        orders.inline = True
                        with browser.host:
                            await orders.work(receipt["id"])
                    elif getattr(browser, "tab", None) == "moves":
                        orders = browser.order_list
                        await orders.load()
                        if orders.active():
                            with browser.host:
                                await orders.work(receipt["id"])
                    else:
                        await browser.moves()
                        if browser.workspace_view == "moves":
                            await browser.order_list.work(receipt["id"])

            with view.action_row().classes(view.FOOT) as buttons:
                ui.button(t("loc_back"), on_click=dialog.close).props(view.FLAT)
                ui.button(label("save"), icon="save", on_click=partial(submit, False)).props(
                    view.OUTLINE + " data-move-save"
                )
                ui.button(label("release"), icon="lock", on_click=partial(submit, True)).props(
                    view.PRIMARY + " data-move-release"
                )
        dialog.open()

    with form.footer:
        ui.label(label("never")).classes(view.MUTED)
        ui.button(label("inspect"), icon="fact_check", on_click=inspect).props(
            view.PRIMARY + " data-review-confirm"
        )


class Work:
    """Show one trip. A selection never changes the stored location."""

    def __init__(self, orders, key):
        self.orders = orders
        self.browser = orders.browser
        self.path = f"{URL}/{key}"
        self.key = key
        self.tab = "pick"
        self.trip = 1
        self.page = 0
        self.sequence = 0

    def active(self):
        return self.orders.active() and not self.dialog.is_deleted and self.dialog.value

    async def open(self):
        with ui.dialog() as self.dialog, ui.card().classes(view.CARD.replace("750px", "826px")).props(
            "data-order-work"
        ) as self.panel:
            ui.spinner()

        async def closed():
            self.dialog.delete()
            if self.orders.inline and self.orders.active():
                await self.browser.details("holdings")

        self.dialog.on("hide", closed)
        self.dialog.open()
        await self.load()

    async def load(self, page=0):
        self.sequence += 1
        token = self.sequence
        self.page = page
        try:
            data = await self.browser.api.request(
                "GET",
                self.path,
                params=dict(trip=self.trip, page=page + 1, view=self.tab),
                _cancellable_read=True,
            )
        except ApiError as exc:
            if self.active() and token == self.sequence:
                self.dialog.close()
                ui.notify(self.browser.error_text(exc), color="negative")
            return
        if self.active() and token == self.sequence:
            self.data = data
            self.panel.clear()
            with self.panel:
                self.draw(data)

    async def change(self, tab, trip):
        self.tab, self.trip = tab, trip
        await self.load()

    async def edit(self):
        d = self.data
        p = d["proposal"]
        key = p["source_id"] or d["edit_spaces"][0]["id"]
        self.dialog.close()
        await self.orders.edit(key, d)

    def draw(self, d):
        self.panel.props(
            f'data-order-version={d["version"]} data-order-stage={self.tab} data-order-trip={self.trip}'
        )
        state = d["state"]
        owner = d["mine"]
        live = state in WORK
        can_work = live and owner and state != "paused"
        supervise = live and (d["manage"] or owner)
        heading(
            self.dialog,
            number(self.key) + " · " + label("work"),
            f'{d["worker"]} · {label("revision")} {d["revision"]}',
            state=state,
        )
        self.checks = {}
        self.mark_page = None
        with ui.column().classes(view.BODY):
            cards.facts(d)
            if d["review_due"]:
                with view.action_row().classes(
                    view.LINE + " rounded-lg bg-amber-50 text-amber-900 p-2 text-sm"
                ):
                    badge("review_due")
                    ui.label(label("review_warning")).classes("flex-1")
            if live and not owner:
                with view.action_row().classes(view.LINE + " rounded-lg bg-blue-50 px-3 py-2 text-sm"):
                    ui.icon("lock_outline", color="primary")
                    ui.label(label("owner_only")).classes("flex-1")
            if d["issue"]:
                with view.action_row().classes(
                    view.LINE + " bg-red-50 text-red-900 px-3 py-2 rounded-lg text-sm"
                ):
                    badge("issue")
                    if problem := d.get("first_issue"):
                        code(problem["code"]).classes("font-semibold")
                        ui.label(problem["reason"]).props("dir=auto").classes("min-w-36 flex-1 break-words")
                        ui.button(
                            label("review_issue"),
                            icon="assignment_late",
                            on_click=partial(self.show_issue, problem),
                        ).props("flat dense no-caps color=negative data-review-issue")
            if d["issued"]:
                with view.action_row().classes(
                    view.LINE + " rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900"
                ):
                    ui.icon("print")
                    ui.label(label("issued") + " · " + ", ".join(map(str, d["issued"]))).classes("flex-1")
                    if supervise:
                        ui.button(label("reconcile"), on_click=partial(self.action, "reconcile", [])).props(
                            view.FLAT
                        )
            with view.action_row().classes(view.LINE + " justify-between"):
                with view.action_row().classes(cards.SEGMENT).props("data-work-tabs"):
                    for key, icon in (("pick", "outbox"), ("place", "move_to_inbox"), ("history", "history")):
                        cards.segment(
                            key if key == "history" else key + "_tab",
                            icon,
                            self.tab == key,
                            partial(self.change, key, self.trip),
                        )
                if self.tab != "history":
                    with view.action_row().classes("items-center gap-1"):
                        for n, icon in ((-1, "chevron_left"), (1, "chevron_right")):
                            if n > 0:
                                ui.label(f'{label("trip")} {self.trip} / {d["trips"]}').classes(
                                    "text-sm font-semibold"
                                )
                            arrow = (
                                ui.button(icon=icon, on_click=partial(self.change, self.tab, self.trip + n))
                                .props(f"flat round dense data-work-trip={n}")
                                .classes("rtl:-scale-x-100")
                            )
                            arrow.props["aria-label"] = strip_diagnostic_metadata(
                                t("previous" if n < 0 else "next")
                            )
                            arrow.set_enabled(1 <= self.trip + n <= d["trips"])
            ui.label(
                label(
                    {"draft": "draft_note", "paused": "wait"}.get(
                        state, "pending_home" if d["mode"] == "move" else "both"
                    )
                )
            ).classes(view.MUTED)
            if self.tab == "history":
                for event in d["items"]:
                    with ui.column().classes(view.GROUP + " gap-1 text-sm"):
                        ui.label(label(event["action"]) + " · " + event["actor"]).classes("font-bold")
                        ui.label(
                            f'{self.browser.format_time(event["occurred_at"])} · {label("revision")} {event["revision"]} · {event["worker"]}'
                        ).classes(view.MUTED)
                        if event["numbers"]:
                            code(", ".join(map(str, event["numbers"])))
                        if event["reason"]:
                            ui.label(event["reason"]).props("dir=auto")
            else:
                pick = self.tab == "pick"
                here, other = ("origin", "address") if pick else ("address", "origin")
                eligible = {
                    line["number"]
                    for line in d["items"]
                    if can_work and not line["issue"] and line["state"] == ("pending" if pick else "transit")
                }
                with view.action_row().classes(view.LINE + " justify-between"):
                    ui.label(f'{label("count")} · {d["trip_count"]}').classes("font-semibold text-sm")
                    if eligible:
                        self.mark_page = (
                            ui.checkbox(label("select_page"), value=False, on_change=self.select_page)
                            .props("dense data-select-page")
                            .classes("text-sm")
                        )
                previous = object()
                with ui.column().classes(cards.TABLE):
                    columns = (
                        "grid items-center w-full gap-2 px-3 "
                        "sm:grid-cols-[minmax(0,1.25fr)_minmax(0,1.9fr)_minmax(0,1fr)_32px] "
                        "max-sm:grid-cols-[minmax(0,1fr)_auto_32px]"
                    )
                    with ui.element("div").classes(columns + " max-sm:hidden " + cards.HEAD):
                        ui.label(label("unit"))
                        ui.label(label("destination" if pick else "source"))
                        ui.label(label("state"))
                    for line in d["items"]:
                        # The API groups pickup by source and placement by destination within a trip.
                        if previous != line[here]:
                            previous = line[here]
                            with view.action_row().classes(
                                cards.SECTION + " bg-slate-50 py-1.5 px-3 text-sm border-t border-slate-200"
                            ):
                                ui.icon("place" if pick else "flag", color="primary", size="17px")
                                ui.label(label("pickup_location" if pick else "placement_location")).classes(
                                    view.MUTED
                                )
                                cards.address(previous or t("awaiting_placement"))
                        with ui.element("div").classes(columns + " border-t border-slate-200 py-2.5 text-sm"):
                            with view.action_row().classes("items-center flex-nowrap gap-1.5 min-w-0"):
                                if line["number"] in eligible:
                                    check = ui.checkbox(value=False, on_change=self.selection).props(
                                        "dense data-move-unit"
                                    )
                                    check.props["aria-label"] = line["code"]
                                    self.checks[line["number"]] = check
                                art("fold" if line["kind"] == "aggregation" else "box", "35px")
                                code(line["code"]).classes("font-bold !text-sm")
                            with ui.column().classes(
                                "min-w-0 gap-0.5 max-sm:col-span-full max-sm:row-start-2"
                            ):
                                ui.label(label("destination" if pick else "source")).classes(
                                    cards.MUTED + " sm:hidden"
                                )
                                cards.address(line[other] or t("awaiting_placement"))
                                if line.get("trolley"):
                                    ui.label(line["trolley"]).props("dir=auto")
                                if line["issue"]:
                                    ui.label(line["issue"]).props("dir=auto").classes("text-negative text-sm")
                            badge(line["state"])
                            if supervise and line["state"] != "placed":
                                with ui.button(icon="more_vert").props("flat dense round").tooltip(
                                    label("controls")
                                ):
                                    with ui.menu():
                                        for act in (["resolve", "replace"] if line["issue"] else ["report"]):
                                            ui.menu_item(
                                                label(act), on_click=partial(self.action, act, [line])
                                            )
                            if line["kind"] == "box" and line["members"]:
                                for m in line["members"]:
                                    if m["pack"] and line["state"] == "pending":
                                        ui.label(
                                            label("pack") + " · " + m["code"] + " · " + (m["origin"] or "—")
                                        ).classes("col-span-full font-bold text-amber-900")
                                with ui.expansion(
                                    label("units") + f' · {sum(m["carry"] for m in line["members"])}',
                                    icon="folder_open",
                                ).props("dense").classes(
                                    "col-span-full w-full text-xs bg-slate-50 rounded-lg"
                                ):
                                    code(" · ".join(m["code"] for m in line["members"] if m["carry"]))
        with view.action_row().classes(view.LINE + " justify-end px-4"):
            pages_bar(self.page, d["has_more"], self.load)
        with view.action_row().classes(view.FOOT):
            ui.button(t("close"), on_click=self.dialog.close).props(view.FLAT + " data-work-close")
            ui.button(icon="refresh", on_click=partial(self.load, self.page)).props(view.FLAT).tooltip(
                label("reload")
            )
            if "proposal" in d:
                ui.button(label("cancel"), on_click=partial(self.action, "cancel", [])).props(view.FLAT)
                ui.button(label("edit"), icon="edit", on_click=self.edit).props(view.PRIMARY)
            if supervise:
                with ui.button(label("controls"), icon="more_horiz").props(view.FLAT):
                    with ui.menu():
                        actions = ["handover", "cancel"]
                        if owner:
                            actions.insert(0, "resume" if state == "paused" else "pause")
                        if d["issued"]:
                            actions.append("reconcile")
                        elif state == "released" and not d["issue"]:
                            actions.append("expire")
                        for act in actions:
                            ui.menu_item(label(act), on_click=partial(self.action, act, []))
            ui.space()
            if can_work and self.tab != "history":
                ui.button(label("paper"), icon="print", on_click=partial(self.action, "paper", [])).props(
                    view.OUTLINE + " data-order-print"
                )
                self.confirm = ui.button(
                    label("review_" + self.tab), icon="check", on_click=self.review
                ).props(view.PRIMARY + " data-work-review")
                self.confirm.disable()

    async def show_issue(self, problem):
        self.tab, self.trip = "pick", problem["trip"]
        await self.load(problem["page"] - 1)

    def select_page(self, event):
        if getattr(self, "updating", False):
            return
        self.updating = True
        try:
            for control in self.checks.values():
                control.set_value(event.value)
        finally:
            self.updating = False
        self.selection()

    def selection(self):
        if getattr(self, "updating", False):
            return
        count = sum(bool(c.value) for c in self.checks.values())
        self.confirm.set_enabled(bool(count))
        self.confirm.set_text(label("review_" + self.tab) + (f" ({count})" if count else ""))
        if self.mark_page is not None:
            self.updating = True
            try:
                self.mark_page.set_value(count == len(self.checks))
            finally:
                self.updating = False

    async def review(self):
        selected = [
            l for l in self.data["items"] if l["number"] in self.checks and self.checks[l["number"]].value
        ]
        if selected:
            await self.action(self.tab, selected)

    async def preview(self, area, send, page):
        """Use the work pages in server order. Do not issue a copy on open."""
        data, trip = self.data, self.trip
        area.clear()
        send.disable()
        with area:
            ui.spinner()

        async def route(step):
            if self.tab == step and self.page == page:
                return data
            return await self.browser.api.request(
                "GET", self.path, params=dict(trip=trip, page=page + 1, view=step), _cancellable_read=True
            )

        try:
            pickup, placement = await asyncio.gather(route("pick"), route("place"))
        except ApiError as exc:
            if not area.is_deleted and self.active():
                area.clear()
                with area:
                    ui.label(self.browser.error_text(exc)).classes("text-negative")
            return
        if area.is_deleted or not self.active():
            return
        area.clear()
        with area:
            if self.data is not data or any(
                item["version"] != data["version"] for item in (pickup, placement)
            ):
                ui.label(label("unavailable")).classes("text-negative")
                return
            cards.paper_preview(data, pickup["items"], placement["items"])
            pages_bar(page, pickup["has_more"], partial(self.preview, area, send))
        send.enable()

    async def action(self, act, lines):
        d = self.data
        payload = dict(
            version=d["version"],
            revision=d["revision"],
            numbers=[l["number"] for l in lines],
            action=act,
            trip=self.trip,
        )
        dest = None
        if act == "replace":
            dest = await pick_space(
                self.browser,
                self.active,
                t("bulk_destination"),
                None,
                None,
                terminal=True,
                boxed=lines[0]["kind"] == "box",
                loose=lines[0]["kind"] == "aggregation",
            )
            if not dest or not self.active():
                return
            payload["destination"] = dest["id"]
        with ui.dialog() as dialog, ui.card().classes(view.CARD):
            heading(
                dialog,
                label(act),
                subtitle=number(self.key) + " · " + d["worker"],
                picture="sheet" if act in ("paper", "reconcile") else "trolley",
            )
            with ui.column().classes(view.BODY):
                if lines:
                    ui.label(f'{label("selection")} · {len(lines)}').classes("text-base font-bold")
                    with ui.column().classes(cards.TABLE):
                        for line in lines:
                            with ui.element("div").classes(
                                "w-full grid grid-cols-[1fr_auto_1fr] sm:grid-cols-[1fr_1.4fr_auto_1.4fr] gap-2 items-center px-3 py-2 border-b last:border-b-0 text-sm"
                            ):
                                with view.action_row().classes("items-center gap-1 max-sm:col-span-full"):
                                    art("fold" if line["kind"] == "aggregation" else "box", "34px")
                                    code(line["code"]).classes("font-bold")
                                cards.address(line["origin"] or t("awaiting_placement"))
                                ui.icon("arrow_forward", color="primary").classes("rtl:-scale-x-100")
                                cards.address(dest["address"] if dest else line["address"])
                if act == "handover":
                    await self.worker_lookup(payload)
                if act == "paper":
                    ui.label(label("preview")).classes("text-sm font-semibold text-blue-900")
                    paper = ui.column().classes("w-full gap-2")
                    ui.label(label("print_note"))
                    ui.label(label("reprint")).classes(view.MUTED)
                scans = trolley = reason = verified = sheets = fit = None
                if act in ("pick", "place"):
                    if act == "pick":
                        trolley = (
                            ui.input(label("ticket")).props("dense outlined maxlength=120").classes("w-full")
                        )
                    scans = (
                        ui.textarea(label("scan_labels"))
                        .props('outlined stack-label rows=3 input-style="direction:ltr"')
                        .classes("w-full")
                    )
                    ui.label(label("pick_scan" if act == "pick" else "pair")).classes(view.MUTED)
                if dest and dest.get("available") is None:
                    fit = ui.checkbox(label("fit"))
                if act in ("pick", "place", "cancel", "expire", "handover", "replace", "resume"):
                    caption = {"pick": "confirm_pick", "place": "confirm_place", "expire": "safety"}.get(
                        act, "confirm"
                    )
                    verified = ui.checkbox(label(caption)).props("data-work-verified")
                if act == "reconcile" or (d["issued"] and act in ("cancel", "handover", "replace")):
                    sheets = ui.checkbox(label("sheets"))
                if act in ("cancel", "report", "resolve", "replace", "handover") and d["state"] != "draft":
                    reason = (
                        ui.textarea(label("why") if act == "report" else label("reason"))
                        .props("outlined rows=2 maxlength=1000")
                        .classes("w-full")
                    )
                message = ui.label().classes("empty:hidden text-negative").props("role=alert")
            tokens = {}

            async def submit():
                if (
                    verified
                    and not verified.value
                    or sheets
                    and not sheets.value
                    or fit
                    and not fit.value
                    or reason
                    and not (reason.value or "").strip()
                    or act == "handover"
                    and not payload.get("worker_id")
                ):
                    message.set_text(label("check"))
                    return
                body = dict(
                    payload,
                    confirmed=bool(verified and verified.value),
                    sheets_returned=bool(sheets and sheets.value),
                    fit=bool(fit and fit.value),
                    reason=reason.value if reason else "",
                    trolley=trolley.value or "" if trolley else "",
                    scans=[s.strip() for s in (scans.value or "").splitlines() if s.strip()] if scans else [],
                )
                path = self.path + "/actions"
                if act == "paper":
                    path = self.path + "/picklist"
                    body = dict(
                        version=d["version"],
                        revision=d["revision"],
                        trip=self.trip,
                        zone=current_locale_context()[1],
                    )
                send.disable()
                try:
                    result = await self.browser.api.request(
                        "POST",
                        path,
                        json=body,
                        headers={"Idempotency-Key": tokens.setdefault(str(body), str(uuid4()))},
                        timeout=90,
                    )
                except ApiError as exc:
                    if not send.is_deleted:
                        message.set_text(self.browser.error_text(exc))
                        send.enable()
                    return
                if act == "paper" and self.active():
                    ui.download(
                        result, f"{number(self.key)}-r{d['revision']}-t{self.trip}.pdf", "application/pdf"
                    )
                dialog.close()
                if self.active():
                    await self.load(self.page)
                await self.orders.load()

            with view.action_row().classes(view.FOOT):
                ui.button(t("loc_back"), on_click=dialog.close).props(view.FLAT + " data-work-back")
                send = ui.button(
                    label("issue_copy" if act == "paper" else act),
                    icon="print" if act == "paper" else "check",
                    on_click=submit,
                ).props(view.PRIMARY + (" data-paper-submit" if act == "paper" else " data-work-submit"))
        dialog.on("hide", dialog.delete)
        dialog.open()
        if act == "paper":
            await self.preview(paper, send, self.page)

    async def worker_lookup(self, payload):
        submitted = ""
        sequence = 0

        async def search():
            nonlocal submitted
            submitted = (field.value or "").strip()
            await refresh(0)

        async def refresh(page):
            nonlocal sequence
            sequence += 1
            token = sequence
            payload.pop("worker_id", None)
            options.clear()
            if not submitted:
                return
            try:
                result = await self.browser.api.request(
                    "GET",
                    self.path + "/workers",
                    params={"q": submitted, "offset": page * 5},
                    _cancellable_read=True,
                )
            except ApiError as exc:
                if token == sequence and not options.is_deleted:
                    ui.notify(self.browser.error_text(exc), color="negative")
                return
            if token == sequence and not options.is_deleted:
                with options:
                    ui.radio(
                        {u["id"]: u["name"] for u in result["items"]},
                        on_change=lambda e: payload.update(worker_id=e.value),
                    )
                    pages_bar(page, result["has_more"], refresh)

        with view.action_row().classes(view.LINE):
            field = ui.input(label("worker")).props(INPUT).classes("grow").on("keydown.enter", search)
            ui.button(label("search"), icon="search", on_click=search).props(view.OUTLINE)
        options = ui.column().classes("w-full")
