"""Show requests and the items that the user can process."""

from datetime import datetime
from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .disposition.screens import date_filter, wall_filter
from .locale_services import current_locale_context, utc_instant_to_working
from .physical_delivery_window import DELIVERY_STATES, DeliveryTiming, can_request_dates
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
    STATUS,
    arrow,
    booking_status,
    date_guidance,
    extension_summary,
    decorate_table,
    explanation_key,
    self_approval_notice,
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
    time_fields,
)
from .physical_request_group_views import (
    ART,
    RECEIPT_ACTIONS,
    STAGE,
    STAGES,
    banner,
    group_dialog,
    item_count,
    recipient_actions,
    label_for,
    state_label,
    refs,
)
from .physical_return_date import ReturnDate, duration, return_date, return_panel
from .physical_referral import refer, referral_panel
from .physical_request_review import reviewable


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
        if line["proposed_start"] and line.get("action") != "request_dates":
            options.append("accept")
    if state == "submitted" and line["manage"]:
        options.append("review")
    if state == "under_review" and line["manage"]:
        options.append("propose")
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
            and (line["in_storage"] or line.get("can_book_ahead"))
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
        self.inbox_link = None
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
            with banner("route", tr("heading"), tr("group_hint")):
                if creator:
                    new = ui.button(
                        tr("new"), icon="add", on_click=lambda: request_form(self)
                    ).props("no-caps unelevated data-new-request")
                    new.disable()
            with ui.row().classes("w-full items-center border-b border-slate-200"):
                with (
                    ui.tabs(value=self.scope, on_change=self.switch)
                    .props(
                        "dense no-caps inline-label narrow-indicator active-color=primary indicator-color=primary"
                    )
                    .classes("text-slate-600 max-w-full")
                ):
                    mine = (
                        ui.tab("mine", tr("mine"), "assignment_ind")
                        .props("data-mine")
                        .classes("max-sm:!px-1")
                    )
                    if staff:
                        team = (
                            ui.tab("staff", tr("staff"), "groups")
                            .classes("max-sm:!px-1")
                            .props("data-staff")
                        )
            if creator:
                notice = warning(tr("no_sites"), tr("no_sites_help"))
                notice.set_visibility(False)
            with ui.row().classes("w-full items-center gap-3"):
                query = (
                    ui.input(tr("group_search"))
                    .props("outlined dense clearable")
                    .classes("w-full min-w-0 sm:w-auto sm:flex-1")
                )
                state = (
                    ui.select({v: state_label(v) for v in STATUS}, label=tr("state"))
                    .props("outlined dense clearable")
                    .classes("flex-1 min-w-0 sm:flex-none sm:w-48")
                )

                if staff:
                    self.extension_filter = ui.checkbox(tr("extension_filter")).props(
                        "dense data-extension-filter"
                    ).classes("text-sm")
                    self.extension_filter.set_visibility(self.scope == "staff")

                async def search():
                    self.criteria = dict(q=query.value or "", state=state.value)
                    if self.scope == "staff" and self.extension_filter.value:
                        self.criteria["extension_pending"] = True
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
                            "title": "group_purpose",
                            "starts_at": "window",
                            "request_id": "request",
                            "due_at": "return_date",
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
                result = await self.api.request("GET", BASE + "/groups", params=params)
                for row in result["items"]:
                    _, icon, color = STATUS[row["state"]]
                    display = (
                        ReturnDate(tr("group_dates"))
                        if row["multiple_returns"]
                        else return_date(row, self.format_time)
                    )
                    mixed = len(row["states"]) > 1
                    row.update(
                        scope=params["scope"],
                        extension_label=tr("extension_pending") if row.get("extension_count") else "",
                        title=(
                            tr("group_varies")
                            if row["multiple_purposes"]
                            else row["purpose"]
                        ),
                        count_label=item_count(row["item_count"]),
                        recipient=(
                            tr("group_recipients")
                            if row["multiple_recipients"]
                            else row["recipient"]
                        ),
                        breakdown=(
                            [
                                f"{n} · {state_label(k, row.get('awaiting_reshelving'))}"
                                for k, n in row["states"].items()
                            ]
                            if mixed
                            else []
                        ),
                        symbol=icon,
                        tone=color,
                        state=(
                            tr("group_mixed")
                            if mixed
                            else state_label(
                                row["state"], row.get("awaiting_reshelving")
                            )
                        ),
                        arrow=arrow(),
                        return_value=display.value,
                        return_label=display.label,
                        return_icon=display.icon,
                        return_color=display.color,
                        ends_at=(
                            ""
                            if row["multiple_windows"]
                            else self.format_time(row["ends_at"])
                        ),
                        starts_at=(
                            tr("group_dates")
                            if row["multiple_windows"]
                            else self.format_time(row["starts_at"])
                        ),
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
            decorate_table(self.table.table, self.show_group)
            self.table.table.style("width: 100% !important; margin: 0")
            self.table.status.classes("empty:hidden")
            self.table.no_data.classes("empty:hidden")

        await self.table.load()

    async def switch(self, event):
        if self.scope == event.value:
            return
        self.scope = event.value
        self.criteria.pop("extension_pending", None)
        self.extension_filter.set_value(False)
        self.extension_filter.set_visibility(self.scope == "staff")
        await self.table.load(reset=True)

    async def show_group(
        self, key, offset=0, selected=None, scope=None, *, size=5, feedback=None
    ):
        scope = scope or self.scope
        try:
            data = await self.api.request(
                "GET",
                f"{BASE}/groups/{key}",
                params=dict(
                    scope=scope,
                    offset=offset,
                    limit=size,
                    review_offset=0,
                ),
            )
        except ApiError as error:
            if self.active():
                ui.notify(error_text(error, self.on_error), type="negative")
            return
        if not self.active():
            return
        if not data["items"] and not offset:
            ui.notify(tr("mail_removed"), type="warning")
            return
        if not data["items"]:
            return await self.show_group(key, scope=scope, size=size, feedback=feedback)
        if data["total"] == 1 and not (
            scope == "staff" and reviewable(data["items"][0])
        ):
            if feedback:
                ui.notify(feedback, type="positive")
            self.item_dialog(data["items"][0])
        else:
            group_dialog(
                self,
                data,
                actions,
                offset,
                selected,
                scope,
                size=size,
                feedback=feedback,
            )

    async def show(self, key, *, item=False):
        try:
            row = await self.api.request("GET", f"{BASE}/lines/{key}")
        except ApiError as error:
            ui.notify(error_text(error, self.on_error), type="negative")
            await self.table.load()
            return
        if not self.active():
            return
        if item or self.inbox_link and self.inbox_link[0] == key:
            self.item_dialog(row)
        else:
            scope = (
                self.scope
                if self.scope == "staff" or row["own"] or row["is_recipient"]
                else "staff"
            )
            await self.show_group(row["request_id"], scope=scope)

    def item_dialog(self, row):
        notes = {}
        live = row["state"] in DELIVERY_STATES
        timing = DeliveryTiming(self)
        with (
            self.container,
            ui.dialog().on("hide", lambda: dialog.clear()) as dialog,
            ui.card()
            .props(f"data-request-detail={row['state']}")
            .classes(DIALOG + " !max-w-[850px]"),
        ):
            phase = STAGE.get(row["state"], 6)
            with banner(ART[phase], tr("details"), row["purpose"], row, 1):
                if live:
                    timing.clock()
                ui.button(icon="close", on_click=dialog.close).props(
                    "round flat"
                ).tooltip(t("close"))
            item_card(row)
            stage = STATUS[row["state"]][0]
            if stage is not None:
                with ui.element("div").classes("w-full max-sm:hidden"):
                    steps(STAGES, phase)
            if row["action"] in ("approve", "cancel", "reject"):
                with (
                    ui.grid()
                    .classes(GRID + " rounded-lg bg-slate-50 p-3")
                    .props("data-request-outcome")
                ):
                    field(
                        tr("route_" + row["action"] + "_by"),
                        row.get("decided_by") or row.get("approver") or "—",
                    )
                    field(tr("route_date"), self.format_time(row["updated_at"]))
                    if row.get("reason"):
                        field(tr("reason"), row["reason"], True)
            pending = row["state"] in ("in_transit", "on_loan") and row.get("requested_extension")
            if not pending:
                referral_panel(self, row, dialog)
            booking_status(self, row)
            display = return_date(row, self.format_time)
            if display.label:
                return_panel(display, row)
            if pending:
                extension_summary(self, 1, pending)
            if guidance := date_guidance(row):
                warning(
                    tr(guidance),
                    " – ".join(
                        self.format_time(row[k])
                        for k in ("proposed_start", "proposed_end", "proposed_return")
                    ),
                )
            if (
                stage in (0, 1, 2)
                and row["state"] not in ("in_transit", "delivery_disputed", "awaiting_acknowledgement")
                and (
                    not row["eligible"]
                    or (not row["in_storage"] and not row.get("awaiting_reshelving"))
                    or not row["participants_eligible"]
                )
            ):
                warning(tr("unavailable"))
            if row["state"] == "awaiting_acknowledgement":
                ui.label(tr("receipt_pending")).classes("text-sm text-slate-600")
            if row["state"] == "delivery_disputed":
                warning(tr("dispute_open"), row.get("reason") or "")
            if row["competing"]:
                warning(tr("competing"))
            from .physical_loan_dialogs import (
                DEADLINE_ACTIONS,
                RETURN_ACTIONS,
                allowed,
                form,
            )

            decisions = actions(row)
            handling = allowed(row)
            personal = recipient_actions(row) if self.scope == "mine" else []
            handling = list(dict.fromkeys(personal + handling))
            main = [
                name
                for name in ("cancel", "reject", "approve", "refer")
                if name in decisions
            ]
            secondary = [name for name in decisions if name not in main] + handling
            if can_request_dates(row):
                secondary.insert(secondary.index("dispatch"), "request_dates")

            def action_button(action, primary=False):
                async def choose():
                    if action in RECEIPT_ACTIONS:
                        form(self, [row], action, parent=dialog, recipient=action in personal)
                        return
                    if action in DEADLINE_ACTIONS or action in RETURN_ACTIONS or action == "handover":
                        form(self, [row], action, parent=dialog, notes=notes)
                        return
                    if action == "request_dates":
                        from .physical_dispatch_dates import change_dates

                        change_dates(self, [row], dialog)
                        return
                    dialog.close()
                    if action in handling:
                        form(self, [row], action, recipient=action in personal)
                    elif action == "amend":
                        request_form(self, row)
                    elif action == "review":
                        group_dialog(
                            self,
                            dict(items=[row], total=1),
                            actions,
                            0,
                            None,
                            "staff",
                            from_item=True,
                        )
                    elif action == "refer":
                        await refer(self, row)
                    else:
                        self.decision(row, action)

                negative = action in ("reject", "cancel", "reject_extension", "non_receipt")
                style = (
                    "flat"
                    if not primary
                    else (
                        "outline"
                        if negative or action == "refer" and "approve" in main
                        else "unelevated"
                    )
                )
                button = ui.button(
                    label_for(action) if action in personal else tr(action),
                    icon="send" if action == "refer" else ICONS.get(action, "task_alt"),
                    on_click=choose,
                    color="negative" if negative else "primary",
                ).props(f"{style} no-caps data-item-action={action}")
                if action in ("dispatch", "request_dates"):
                    button.props(remove="flat")
                    timing.action(button, action, [row])

            with ui.expansion(
                tr("route_information"),
                icon="assignment",
                value=not (row.get("referral") or row["state"] == "under_review"),
            ).classes("w-full border border-slate-200 rounded-lg"):
                if pending and row.get("referral"):
                    referral_panel(self, row, dialog)
                with ui.element("div").classes(GRID + " px-4 pb-3 min-w-0"):
                    field(t("site"), row["site_name"])
                    if display.label and (
                        row.get("approved_days") or row.get("approved_deadline")
                    ):
                        field(tr("return_at"), self.format_time(row["return_at"]))
                        if row.get("dispatched_at"):
                            field(
                                tr("dispatched_at"),
                                self.format_time(row["dispatched_at"]),
                            )
                        else:
                            field(tr("due_at"), tr("return_at_dispatch"))
                    history = (
                        ()
                        if display.label
                        else ("return_at", "dispatched_at", "due_at")
                    )
                    terms = (
                        ("approved_days", "approved_deadline")
                        if row.get("due_at")
                        else ()
                    )
                    if live:
                        timing.window(row)
                    for key in (
                        *(() if live else ("starts_at", "ends_at")),
                        *history,
                        "requester",
                        "recipient",
                        "manager",
                        "approver",
                        "purpose",
                        "instructions",
                        "proposed_start",
                        "proposed_end",
                        "proposed_return",
                        *terms,
                        "custodian",
                        "taken_to",
                        "last_address",
                        "home_address",
                        "home_box",
                        "next_action",
                        "recalled_at",
                        "received_at",
                        "condition_on_return",
                        "discrepancies",
                        "reason",
                    ):
                        if key == "reason" and (
                            row.get(key) == row.get("purpose")
                            or row["action"] in ("refer", "approve", "cancel", "reject")
                        ):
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
                                "recalled_at",
                                "received_at",
                            )
                            else str(row[key])
                        )
                        if key == "reason" and row["action"] == "request_dates":
                            value = {
                                "The return deadline passed before dispatch.": tr("dates_passed"),
                                "The delivery window ended before dispatch.": tr("dates_missed"),
                            }.get(value, value)
                        label = key
                        if key == "taken_to":
                            label = {
                                "in_transit": "delivery_location",
                                "awaiting_acknowledgement": "delivery_location",
                                "delivery_disputed": "delivery_location",
                                "on_loan": "delivery_location",
                                "received": "receipt_area",
                            }.get(row["state"], key)
                        field(tr(label), value, key in ("reason", "discrepancies"))
            if secondary:
                with ui.row().classes("w-full gap-1 items-center") as bar:
                    ui.label(tr("actions")).classes("text-sm font-bold text-slate-600")
                    if can_request_dates(row):
                        bar.classes("px-2 py-1 border rounded-lg")
                        timing.warning([row], bar)
                    for name in secondary:
                        action_button(name)
            if timing.updates:
                ui.timer(2, timing.tick)
            with ui.row().classes(FOOT):
                if self.inbox_link and self.inbox_link[0] in (
                    row["id"], (row["request_id"], self.scope)
                ):

                    async def inbox():
                        dialog.close()
                        await self.inbox_link[1]()

                    ui.button(
                        tr("mail_back"),
                        icon=(
                            "chevron_right"
                            if current_locale_context()[0] == "ar"
                            else "chevron_left"
                        ),
                        on_click=inbox,
                    ).props("flat no-caps")
                else:
                    ui.button(t("close"), on_click=dialog.close).props("flat no-caps")
                with ui.row().classes("items-center gap-2"):
                    for name in main:
                        action_button(name, True)
        dialog.open()

    def decision(self, line, action, rows=None):
        group = bool(rows)
        rows = rows or [line]
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card().props(f"data-request-form={action}").classes(CARD),
        ):
            if group:
                with banner(
                    "route", label_for(action), tr("group_applies"), line, len(rows)
                ):
                    ui.button(icon="close", on_click=dialog.close).props(
                        "round flat"
                    ).tooltip(t("close"))
            else:
                heading(
                    dialog,
                    tr(action),
                    ICONS[action],
                    tr("request_id") + " · " + str(line["request_id"]),
                )
            for member in rows:
                item_card(member)
            if action == "propose":
                from .physical_dispatch_dates import offered

                dates = time_fields(self, offered(line))
            if action == "approve":
                with ui.row().classes(
                    "w-full items-center bg-sky-50 rounded-lg p-3 gap-2"
                ):
                    ui.icon("info", color="primary")
                    ui.label(tr("route_terms_help")).classes("flex-1")
                with ui.column().classes(
                    "w-full rounded-lg border border-slate-200 p-3 gap-2"
                ):
                    ui.label(tr("route_terms")).classes("font-bold")
                    terms = ui.radio(
                        {
                            "days": duration(line["loan_days"]),
                            "fixed": tr("route_fixed"),
                        },
                        value="days",
                    ).props("inline dense data-return-options")
                    with (
                        ui.column()
                        .classes("w-full gap-1")
                        .bind_visibility_from(terms, "value", value="fixed")
                    ):
                        deadline = self.date_input(
                            "return_date", line["return_at"], required=True
                        )
                        ui.label(
                            tr("route_after") + " " + self.format_time(line["ends_at"])
                        ).classes("text-sm text-slate-600")
            if action == "accept":
                with ui.element("div").classes(GRID):
                    for key in ("proposed_start", "proposed_end", "proposed_return"):
                        field(tr(key), self.format_time(line[key]))
            if action in ("cancel", "reject"):
                warning(tr("group_final" if group else "final_warning"))
            final = action in ("approve", "reject", "cancel")
            self_approval_notice(action, rows)
            prompt = explanation_key(action, rows)
            required = bool(prompt and action not in ("propose", "refer"))
            reason = reason_input(prompt, required) if prompt else None
            if reason is not None and final:
                reason.props(remove="autogrow", add="rows=2")

            def ready():
                return not required or bool((reason.value or "").strip())

            error_label = (
                ui.label("").props("role=alert").classes("text-negative empty:hidden")
            )
            receipt = {}

            async def confirm():
                try:
                    if not ready():
                        raise ApiError(422, {"code": "value_required"})
                    payload = dict(action=action, version=line["version"])
                    if reason is not None and (reason.value or "").strip():
                        payload["reason"] = reason.value.strip()
                    if action == "propose":
                        payload["window"] = read_window(dates, original=offered(line))
                    if action == "approve" and terms.value == "fixed":
                        if not deadline[0].value:
                            raise ApiError(422, {"code": "request_invalid_dates"})
                        payload["approved_deadline"] = date_filter(
                            deadline[0].value, deadline[1].value
                        )
                    url = f"{BASE}/lines/{line['id']}/decisions"
                    if group:
                        url = f"{BASE}/groups/{line['request_id']}/decisions"
                        payload.pop("version")
                        payload["lines"] = refs(rows)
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
                        save.set_enabled(ready())
                still_open = dialog.value
                dialog.close()
                if self.active():
                    await self.table.load()
                    if self.active() and still_open:
                        if group:
                            await self.show_group(line["request_id"])
                        else:
                            await self.show(result["id"])

            with ui.row().classes(FOOT):

                async def back():
                    dialog.close()
                    if self.active():
                        if group:
                            await self.show_group(line["request_id"])
                        else:
                            await self.show(line["id"])

                ui.button(
                    tr("route_back") if final or group else t("close"),
                    on_click=back if final or group else dialog.close,
                ).props("flat no-caps")
                save = ui.button(
                    (
                        (label_for(action) + f" ({len(rows)})")
                        if group
                        else tr(
                            "route_confirm_cancel"
                            if action == "cancel"
                            else action if final else "confirm"
                        )
                    ),
                    icon=ICONS[action] if final else "check",
                    on_click=confirm,
                    color="negative" if action in ("reject", "cancel") else "primary",
                ).props("unelevated no-caps data-save-decision")
                if required:
                    save.disable()
                    reason.on_value_change(lambda: save.set_enabled(ready()))
        dialog.open()
