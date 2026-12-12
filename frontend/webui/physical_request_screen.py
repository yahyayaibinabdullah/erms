"""Use the request queues and review one physical item at a time."""

from datetime import datetime
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .disposition.screens import date_filter, wall_filter
from .locale_services import current_locale_context, utc_instant_to_working
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t
from .remote_select import RemoteSelect
from .resource_relationships import PageTable

BASE = "/api/v1/physical-requests"
STATES = (
    "submitted",
    "under_review",
    "awaiting_approval",
    "approved",
    "rejected",
    "cancelled",
    "preparing",
    "in_transit",
    "on_loan",
    "return_in_transit",
    "received",
    "reshelved",
)
DATE_FIELDS = ("starts_at", "ends_at", "return_at")


def tr(key):
    return t("req_" + key)


def actions(line):
    state = line["state"]
    if state not in (
        "submitted",
        "under_review",
        "awaiting_approval",
        "approved",
        "preparing",
    ):
        return []
    options = []
    if line["own"]:
        options.append("amend")
        if line["proposed_start"]:
            options.append("accept")
    if state == "submitted" and line["manage"]:
        options.append("review")
    if state == "under_review" and line["manage"]:
        options.extend(("queue", "propose"))
        if not line["proposed_start"]:
            options.append("refer")
    decision = (
        state == "under_review"
        and line["manage"]
        or state == "awaiting_approval"
        and line["decide"]
    )
    if decision:
        if (
            line["eligible"]
            and line["participants_eligible"]
            and line["in_storage"]
            and not line["proposed_start"]
            and (not line["own"] or line["governance"])
            and (not line["referred"] or state == "awaiting_approval")
        ):
            options.append("approve")
        options.append("reject")
    if line["manage"] or line["own"]:
        options.append("cancel")
    return options


class Requests:
    def __init__(
        self, api, container, active, bind_remote, on_error, format_time, privileges
    ):
        self.api, self.container, self.active = api, container, active
        self.bind_remote, self.on_error, self.format_time = (
            bind_remote,
            on_error,
            format_time,
        )
        self.privileges = set(privileges)
        self.scope = "mine"
        self.criteria = dict(q="", state=None)

    def selector(self, kind, label, path=None):
        path = path or BASE + "/selectors/" + kind
        control = (
            RemoteSelect({}, label=tr(label), with_input=True)
            .props("outlined dense clearable")
            .classes("w-full")
        )

        position = {"query": None, "offset": 0}

        async def load(query):
            if query != position["query"]:
                position.update(query=query, offset=0)
            offset = position["offset"]
            data = await self.api.request(
                "GET",
                path,
                params={"q": query, "offset": offset, "limit": 25},
            )
            if not control._deleted and (query, offset) == (
                position["query"],
                position["offset"],
            ):
                previous.set_visibility(offset > 0)
                following.set_visibility(data["has_more"])
            return data

        async def move(delta):
            position["offset"] = max(0, position["offset"] + 25 * delta)
            await refresh(position["query"] or "")
            if not control._deleted:
                control.run_method("showPopup")

        with ui.row().classes("gap-2"):
            previous = ui.button(t("previous"), on_click=lambda: move(-1)).props(
                "flat dense no-caps"
            )
            following = ui.button(t("next"), on_click=lambda: move(1)).props(
                "flat dense no-caps"
            )
            previous.set_visibility(False)
            following.set_visibility(False)

        async def hydrate(identity):
            data = await self.api.request("GET", path, params={"selected": identity})
            if not data["items"]:
                raise ApiError(404, {"code": "request_unavailable"})
            return data["items"][0]

        refresh = self.bind_remote(
            control,
            "users" if kind == "recipients" else "aggregations",
            ("name",),
            ("name",),
            page_loader=load,
            selected_loader=hydrate,
            min_query_length=0,
            active=lambda: self.active() and not control._deleted,
        )
        return control

    def date_input(self, key, value=None):
        local = ""
        if value:
            local = utc_instant_to_working(
                datetime.fromisoformat(value), current_locale_context()[1]
            ).strftime("%Y-%m-%dT%H:%M")
        return wall_filter(key, {key: local}, label=tr(key))

    async def open(self):
        with self.container, ui.column().classes("physical-request-queue w-full min-w-0 p-4 sm:p-5 gap-3"):
            with ui.row().classes("w-full items-center gap-3 empty:hidden"):
                options = {"mine": tr("mine")}
                if self.privileges & {
                    "physical_requests.fulfil",
                    "physical_requests.manage",
                    "physical_requests.approve",
                    "physical_requests.view_all",
                }:
                    options["staff"] = tr("staff")
                if len(options) > 1:
                    ui.toggle(options, value=self.scope, on_change=self.switch).props(
                        "no-caps"
                    )
                if "physical_requests.create" in self.privileges:
                    ui.button(tr("new"), icon="add", on_click=self.create).props(
                        "no-caps"
                    )
            with ui.row().classes("w-full items-center gap-3"):
                query = (
                    ui.input(tr("filter"))
                    .props("outlined dense clearable")
                    .classes("w-full min-w-0 sm:w-auto sm:flex-1")
                )
                state = (
                    ui.select({v: tr(v) for v in STATES}, label=tr("state"))
                    .props("outlined dense clearable")
                    .classes("w-48")
                )

                async def search():
                    self.criteria = dict(q=query.value or "", state=state.value)
                    await self.table.load(reset=True)

                query.on("keydown.enter", search)
                ui.button(tr("search"), on_click=search).props("outline no-caps")
            columns = [
                dict(
                    name=k,
                    field=k,
                    label=tr(k),
                    align="right" if current_locale_context()[0] == "ar" else "left",
                    sortable=True,
                )
                for k in ("request_id", "title", "state", "starts_at", "due_at")
            ]

            async def fetch(page):
                params = dict(
                    scope=self.scope,
                    limit=page.size,
                    offset=(page.page - 1) * page.size,
                    sort=page.sort or "id",
                    descending=page.descending if page.sort else True,
                    **{k: v for k, v in self.criteria.items() if v is not None},
                )
                result = await self.api.request("GET", BASE, params=params)
                for row in result["items"]:
                    row.update(
                        state=tr(row["state"])
                        + (" · " + tr("overdue") if row["overdue"] else ""),
                        due_at=self.format_time(row["due_at"]) if row["due_at"] else "",
                        starts_at=self.format_time(row["starts_at"]),
                    )
                return result

            self.table = PageTable(
                columns=columns,
                fetch=fetch,
                active=self.active,
                on_error=lambda error: error_text(error, self.on_error),
                empty="",
                empty_text=lambda: tr("empty"),
                selection="multiple",
            )
            # The queue supplies the inset for the table and its controls.
            self.table.table.style("width: 100% !important; margin: 0")
            self.table.status.classes("empty:hidden")
            self.table.no_data.classes("empty:hidden")

            async def show():
                if self.table.table.selected:
                    await self.show(self.table.table.selected[0]["id"])

            async def handle_selected():
                try:
                    rows = await self.api.request(
                        "POST",
                        BASE + "/handling-selection",
                        json={"line_ids": [r["id"] for r in self.table.table.selected]},
                    )
                    if self.active():
                        from .physical_loan_dialogs import choose

                        choose(self, rows)
                except ApiError as error:
                    ui.notify(error_text(error, self.on_error), type="negative")

            with ui.row().classes("w-full items-center gap-2"):
                ui.button(tr("open"), icon="description", on_click=show).props(
                    "outline no-caps"
                ).bind_enabled_from(
                    self.table.table, "selected", backward=lambda rows: len(rows) == 1
                )
                if self.privileges & {
                    "physical_requests.fulfil",
                    "physical_requests.manage",
                    "physical_requests.approve",
                }:
                    ui.button(
                        tr("handle_selected"), icon="inventory_2", on_click=handle_selected
                    ).props("outline no-caps").bind_enabled_from(
                        self.table.table, "selected", backward=bool
                    )
        await self.table.load()

    async def switch(self, event):
        self.scope = event.value
        self.table.table.selected = []
        await self.table.load(reset=True)

    def create(self):
        self.form(None, "submit")

    async def show(self, key):
        try:
            row = await self.api.request("GET", f"{BASE}/lines/{key}")
        except ApiError as error:
            ui.notify(error_text(error, self.on_error), type="negative")
            await self.table.load()
            return
        if not self.active():
            return
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card()
            .props(f"data-request-detail={row['state']}")
            .classes("w-[640px] max-w-full"),
        ):
            ui.label(row["aggregation_number"] + " · " + row["title"]).props(
                "dir=auto"
            ).classes("text-lg font-semibold")
            ui.label(tr(row["state"])).classes("text-primary")
            for field in (
                "request_id",
                "requester",
                "recipient",
                "manager",
                "approver",
                "purpose",
                "instructions",
                *DATE_FIELDS,
                "proposed_start",
                "proposed_end",
                "proposed_return",
                "approved_days",
                "approved_deadline",
                "dispatched_at",
                "due_at",
                "custodian",
                "taken_to",
                "last_address",
                "home_address",
                "home_box",
                "next_action",
                "requested_extension",
                "recalled_at",
                "received_at",
                "condition_on_return",
                "discrepancies",
                "reason",
            ):
                if row.get(field) is None or row[field] == "":
                    continue
                value = (
                    self.format_time(row[field])
                    if field
                    in (
                        *DATE_FIELDS,
                        "proposed_start",
                        "proposed_end",
                        "proposed_return",
                        "approved_deadline",
                        "dispatched_at",
                        "due_at",
                        "requested_extension",
                        "recalled_at",
                        "received_at",
                    )
                    else str(row[field])
                )
                with ui.row().classes("items-baseline gap-2"):
                    ui.label(tr(field)).classes("text-slate-600")
                    ui.label(value).props("dir=auto")
            if row.get("overdue"):
                ui.label(tr("overdue")).classes("text-negative")
            if row["state"] in (
                "submitted",
                "under_review",
                "awaiting_approval",
                "approved",
                "preparing",
            ) and (
                not row["eligible"]
                or not row["in_storage"]
                or not row["participants_eligible"]
            ):
                ui.label(tr("unavailable")).classes("text-amber-900")
            if row["competing"]:
                ui.label(tr("competing")).classes("text-amber-900")
            with ui.row().classes("w-full gap-2"):
                for action in actions(row):

                    def choose(value=action):
                        dialog.close()
                        self.form(row, value)

                    ui.button(tr(action), on_click=choose).props("outline no-caps")
                from .physical_loan_dialogs import allowed, form

                for action in allowed(row):

                    def handle(value=action):
                        dialog.close()
                        form(self, [row], value)

                    ui.button(tr(action), on_click=handle).props("outline no-caps")
                ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def form(self, line, action):
        create = action == "submit"
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card()
            .props(f"data-request-form={action}")
            .classes("w-[640px] max-w-full"),
        ):
            ui.label(tr("new" if create else action)).classes("text-lg font-semibold")
            items = {}
            recipient = None
            if create or action == "amend":
                item = self.selector("items", "item" if create else "replacement")
                if create:
                    selected = ui.column().classes("w-full")

                    def render_items():
                        selected.clear()
                        with selected:
                            for key, label in items.items():

                                def remove(identity=key):
                                    items.pop(identity)
                                    render_items()

                                with ui.row().classes("items-center"):
                                    ui.label(label).props("dir=auto")
                                    ui.button(icon="close", on_click=remove).props(
                                        "flat dense round"
                                    ).tooltip(tr("remove"))

                    def add():
                        if item.value:
                            items[item.value] = item.options[item.value]
                            item.set_value(None)
                            render_items()

                    ui.button(tr("add"), on_click=add).props("outline no-caps")
                recipient = self.selector("recipients", "recipient")
            dates = {}
            if create or action in ("amend", "propose"):
                for key in DATE_FIELDS:
                    dates[key] = self.date_input(key, line.get(key) if line else None)
            if create:
                purpose = (
                    ui.textarea(tr("purpose"))
                    .props("outlined dense autogrow")
                    .classes("w-full")
                )
                instructions = (
                    ui.textarea(tr("instructions"))
                    .props("outlined dense autogrow")
                    .classes("w-full")
                )
            else:
                reason = (
                    ui.textarea(tr("reason"))
                    .props("outlined dense autogrow")
                    .classes("w-full")
                )
            if action == "approve":
                ui.label(tr("site_days") + " · " + str(line["loan_days"]))
                deadline = self.date_input("optional_deadline")
            error_label = ui.label("").props("role=alert").classes("text-negative")
            receipt = {}

            async def confirm():
                try:
                    if dates:
                        window = {
                            key: date_filter(control.value, fold.value)
                            for key, (control, fold) in dates.items()
                        }
                        if not all(window.values()):
                            raise ApiError(422, {"code": "request_invalid_dates"})
                    if create:
                        selection = list(items)
                        if item.value and item.value not in selection:
                            selection.append(item.value)
                        if (
                            not selection
                            or not recipient.value
                            or not (purpose.value or "").strip()
                        ):
                            raise ApiError(422, {"code": "value_required"})
                        payload = dict(
                            **window,
                            aggregation_ids=selection,
                            recipient_id=recipient.value,
                            purpose=purpose.value,
                            instructions=instructions.value or "",
                        )
                        url = BASE
                    else:
                        if not (reason.value or "").strip():
                            raise ApiError(422, {"code": "value_required"})
                        payload = dict(
                            action=action, reason=reason.value, version=line["version"]
                        )
                        if dates:
                            payload["window"] = window
                        if action == "amend":
                            if recipient.value:
                                payload["recipient_id"] = recipient.value
                            if item.value:
                                payload["aggregation_id"] = item.value
                        if action == "approve" and deadline[0].value:
                            payload["approved_deadline"] = date_filter(
                                deadline[0].value, deadline[1].value
                            )
                        url = f"{BASE}/lines/{line['id']}/decisions"
                    if receipt.get("body") != payload:
                        receipt.update(body=payload, key=str(uuid4()))
                    save.disable()
                    result = await self.api.request(
                        "POST", url, json=dict(**payload, command_id=receipt["key"])
                    )
                except ApiError as error:
                    error_label.text = error_text(error, self.on_error)
                    return
                finally:
                    if not save._deleted:
                        save.enable()
                dialog.close()
                if self.active():
                    await self.table.load(reset=create)
                    await self.show(result["line_ids"][0] if create else result["id"])

            with ui.row().classes("w-full justify-end"):
                ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
                save = ui.button(
                    tr("submit" if create else "confirm"), on_click=confirm
                ).props("no-caps")
        dialog.open()
