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

from .physical_request_views import (
    BASE,
    CARD,
    DATE_FIELDS,
    DIALOG,
    FOOT,
    GRID,
    ICONS,
    STAGES,
    STATUS,
    arrow,
    decorate_table,
    field,
    heading,
    item_card,
    steps,
    tr,
    warning,
)
from .physical_request_wizard import (
    read_window,
    reason_input,
    request_form,
    required_note,
    time_fields,
)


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
        self,
        api,
        container,
        active,
        bind_remote,
        on_error,
        format_time,
        privileges,
        user,
        aggregations,
        organization,
    ):
        self.api, self.container, self.active = api, container, active
        self.bind_remote, self.on_error, self.format_time = (
            bind_remote,
            on_error,
            format_time,
        )
        self.privileges = set(privileges)
        self.user = dict(
            user, name=(user.get("localized") or {}).get("name") or user["name"]
        )
        self.aggregations = aggregations
        self.organization = organization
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

    def date_input(self, key, value=None, required=False):
        local = ""
        if value:
            local = utc_instant_to_working(
                datetime.fromisoformat(value), current_locale_context()[1]
            ).strftime("%Y-%m-%dT%H:%M")
        control, fold = wall_filter(
            key, {key: local}, label=tr(key) + (" *" if required else "")
        )
        control.classes("w-full")
        if required:
            control.props("aria-required=true")
        return control, fold

    async def open(self):
        staff = self.privileges & {
            "physical_requests.fulfil",
            "physical_requests.manage",
            "physical_requests.approve",
            "physical_requests.view_all",
        }
        creator = "physical_requests.create" in self.privileges
        with (
            self.container,
            ui.column().classes(
                "physical-request-queue w-full min-w-0 p-4 sm:p-5 gap-3"
            ),
        ):
            with ui.row().classes("w-full items-center justify-between gap-3"):
                with (
                    ui.tabs(value="mine", on_change=self.switch)
                    .props(
                        "dense no-caps inline-label narrow-indicator active-color=primary indicator-color=primary"
                    )
                    .classes("text-slate-600 max-w-full")
                ):
                    mine = ui.tab("mine", tr("mine"), "assignment_ind")
                    if staff:
                        team = ui.tab("staff", tr("staff"), "groups").props(
                            "data-staff"
                        )
                if creator:
                    new = ui.button(
                        tr("new"), icon="add", on_click=lambda: request_form(self)
                    ).props("no-caps unelevated data-new-request")
                    new.disable()
            if creator:
                notice = warning(tr("no_sites"), tr("no_sites_help"))
                notice.set_visibility(False)
            with ui.row().classes("w-full items-center gap-3"):
                query = (
                    ui.input(tr("filter"))
                    .props("outlined dense clearable")
                    .classes("w-full min-w-0 sm:w-auto sm:flex-1")
                )
                state = (
                    ui.select({v: tr(v) for v in STATUS}, label=tr("state"))
                    .props("outlined dense clearable")
                    .classes("w-48")
                )

                async def search():
                    self.criteria = dict(q=query.value or "", state=state.value)
                    await self.table.load(reset=True)

                query.on("keydown.enter", search)
                ui.button(tr("search"), icon="search", on_click=search).props(
                    "outline no-caps"
                )
            columns = [
                dict(
                    name=k,
                    field=k,
                    label=tr(
                        {
                            "title": "item",
                            "starts_at": "window",
                            "request_id": "request",
                        }.get(k, k)
                    ),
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
                    _, icon, color = STATUS[row["state"]]
                    row.update(
                        symbol=icon,
                        tone=color,
                        state=tr(row["state"]),
                        arrow=arrow(),
                        overdue_label=tr("overdue"),
                        ends_at=self.format_time(row["ends_at"]),
                        due_at=(
                            self.format_time(row["due_at"]) if row["due_at"] else "—"
                        ),
                        starts_at=self.format_time(row["starts_at"]),
                    )
                return result

            def loaded(page, result):
                page.table.selected = []
                if creator:
                    new.set_enabled(result["has_published_site"])
                    notice.set_visibility(not result["has_published_site"])
                mine.label = tr("mine") + " · " + str(result["mine_count"])
                if staff:
                    team.label = tr("staff") + " · " + str(result["staff_count"])

            self.table = PageTable(
                on_loaded=loaded,
                columns=columns,
                fetch=fetch,
                active=self.active,
                on_error=lambda error: error_text(error, self.on_error),
                empty="",
                empty_text=lambda: tr("empty"),
                selection=None,
            )
            # The queue supplies the inset for the table and its controls.
            decorate_table(self.table.table, self.show)
            self.table.table.style("width: 100% !important; margin: 0")
            self.table.status.classes("empty:hidden")
            self.table.no_data.classes("empty:hidden")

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

            if staff:
                with (
                    ui.row()
                    .classes("w-full items-center gap-2")
                    .bind_visibility_from(self.table.table, "selected", backward=bool)
                ):
                    ui.button(
                        tr("open"),
                        icon="description",
                        on_click=lambda: self.show(self.table.table.selected[0]["id"]),
                    ).props("outline no-caps").bind_enabled_from(
                        self.table.table,
                        "selected",
                        backward=lambda rows: len(rows) == 1,
                    )
                    if staff - {"physical_requests.view_all"}:
                        ui.button(
                            tr("handle_selected"),
                            icon="inventory_2",
                            on_click=handle_selected,
                        ).props("unelevated no-caps")
        await self.table.load()

    async def switch(self, event):
        if self.scope == event.value:
            return
        self.scope = event.value
        self.table.table.selected = []
        self.table.table.props["selection"] = (
            "multiple" if self.scope == "staff" else "none"
        )
        await self.table.load(reset=True)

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
            .classes(DIALOG + " !max-w-[850px]"),
        ):
            heading(
                dialog,
                tr("details"),
                "description",
                tr("request_id") + " · " + str(row["request_id"]),
            )
            item_card(row)
            stage = STATUS[row["state"]][0]
            if stage is not None:
                steps(STAGES, stage)
            if row.get("overdue"):
                warning(tr("overdue"), self.format_time(row["due_at"]))
            if row.get("proposed_start"):
                warning(
                    tr("offer"),
                    " – ".join(
                        self.format_time(row[k])
                        for k in ("proposed_start", "proposed_end")
                    ),
                )
            if (
                stage in (0, 1, 2)
                and row["state"] != "in_transit"
                and (
                    not row["eligible"]
                    or not row["in_storage"]
                    or not row["participants_eligible"]
                )
            ):
                warning(tr("unavailable"))
            if row["competing"]:
                warning(tr("competing"))
            from .physical_loan_dialogs import allowed, form

            decisions = actions(row)
            handling = allowed(row)
            with ui.row().classes("w-full items-start gap-4"):
                with ui.element("div").classes(GRID + " sm:flex-1 min-w-0"):
                    for key in (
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
                        if key == "reason" and row.get(key) == row.get("purpose"):
                            continue
                        if row.get(key) is None or row[key] == "":
                            continue
                        value = (
                            self.format_time(row[key])
                            if key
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
                            else str(row[key])
                        )
                        field(
                            tr(key),
                            value,
                            key
                            in ("reason", "instructions", "purpose", "discrepancies"),
                        )
                if decisions or handling:
                    with ui.column().classes(
                        "w-full sm:w-56 rounded-xl p-3 bg-slate-50 gap-1"
                    ):
                        ui.label(tr("actions")).classes("font-bold text-slate-600 px-2")
                        for action in decisions + handling:

                            def choose(value=action):
                                dialog.close()
                                if value in handling:
                                    form(self, [row], value)
                                elif value == "amend":
                                    request_form(self, row)
                                else:
                                    self.decision(row, value)

                            destructive = action in (
                                "reject",
                                "cancel",
                                "reject_extension",
                            )
                            ui.button(
                                tr(action),
                                icon=ICONS[action],
                                on_click=choose,
                                color="negative" if destructive else "primary",
                            ).props(
                                f"flat no-caps align=left data-item-action={action}"
                                if current_locale_context()[0] != "ar"
                                else f"flat no-caps align=right data-item-action={action}"
                            ).classes(
                                "w-full"
                            )
            with ui.row().classes(FOOT):
                ui.space()
                ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def decision(self, line, action):
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card().props(f"data-request-form={action}").classes(CARD),
        ):
            heading(
                dialog,
                tr(action),
                ICONS[action],
                tr("request_id") + " · " + str(line["request_id"]),
            )
            item_card(line)
            if action == "propose":
                dates = time_fields(self, line)
            if action == "approve":
                ui.label(tr("site_days") + " · " + str(line["loan_days"])).classes(
                    "font-semibold"
                )
                deadline = self.date_input("optional_deadline")
            if action == "accept":
                with ui.element("div").classes(GRID):
                    for key in ("proposed_start", "proposed_end", "proposed_return"):
                        field(tr(key), self.format_time(line[key]))
            if action in ("cancel", "reject"):
                warning(tr("final_warning"))
            required_note()
            reason = reason_input()
            error_label = (
                ui.label("").props("role=alert").classes("text-negative empty:hidden")
            )
            receipt = {}

            async def confirm():
                try:
                    if not (reason.value or "").strip():
                        raise ApiError(422, {"code": "value_required"})
                    payload = dict(
                        action=action, reason=reason.value, version=line["version"]
                    )
                    if action == "propose":
                        payload["window"] = read_window(dates)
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
                    await self.table.load()
                    await self.show(result["id"])

            with ui.row().classes(FOOT):
                ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
                save = ui.button(
                    tr("confirm"),
                    icon="check",
                    on_click=confirm,
                    color="negative" if action in ("reject", "cancel") else "primary",
                ).props("unelevated no-caps")
        dialog.open()
