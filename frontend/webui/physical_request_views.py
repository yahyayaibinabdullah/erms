"""Show physical request items, their state and the next permitted actions."""

from datetime import datetime, timezone

from nicegui import ui

from .locale_services import current_locale_context
from .physical_space_messages import space_text as t

DIALOG = "physical-request-dialog w-full max-h-[90vh] flex-nowrap overflow-auto rounded-xl gap-4 p-5 sm:p-6"
CARD = DIALOG + " !max-w-[740px]"
FOOT = "w-full items-center justify-between border-t border-slate-200 pt-4 gap-2"
PANEL = "w-full rounded-lg border border-slate-200 bg-slate-50 p-3"
GRID = "w-full grid grid-cols-1 sm:grid-cols-2 gap-x-5 gap-y-3"
LINE = "w-full items-center flex-nowrap gap-3"
DATE_FIELDS = ("starts_at", "ends_at", "return_at")
BASE = "/api/v1/physical-requests"
STAGES = ("request", "check", "delivery", "loan", "return")
# Map each state to its step, icon and badge colors.
STATUS = {
    "submitted": (0, "schedule", "blue"),
    "under_review": (1, "rate_review", "orange"),
    "awaiting_approval": (1, "hourglass_top", "orange"),
    "approved": (2, "check_circle", "teal"),
    "rejected": (None, "cancel", "red"),
    "cancelled": (None, "block", "blue-grey"),
    "preparing": (2, "inventory_2", "blue"),
    "awaiting_acknowledgement": (2, "hourglass_top", "orange"),
    "delivery_disputed": (2, "report_problem", "red"),
    "in_transit": (2, "local_shipping", "indigo"),
    "on_loan": (3, "assignment_ind", "purple"),
    "return_in_transit": (4, "local_shipping", "indigo"),
    "received": (4, "inventory", "teal"),
    "reshelved": (5, "done_all", "teal"),
}
ICONS = {
    "amend": "edit",
    "accept": "event_available",
    "review": "rate_review",
    "queue": "schedule",
    "propose": "date_range",
    "refer": "forward_to_inbox",
    "approve": "check_circle",
    "reject": "cancel",
    "cancel": "block",
    "pick": "inventory_2",
    "dispatch": "local_shipping",
    "request_dates": "edit_calendar",
    "acknowledge": "task_alt",
    "non_receipt": "report_problem",
    "resend_ack": "forward_to_inbox",
    "redeliver": "local_shipping",
    "handover": "handshake",
    "return_transit": "assignment_return",
    "receive": "inventory",
    "reshelve": "shelves",
    "extend": "more_time",
    "recall": "assignment_return",
    "failed_delivery": "report_problem",
    "approve_extension": "event_available",
    "reject_extension": "event_busy",
}


def explanation_key(action, rows, now=None):
    """Select one question for the whole operation. Check the action before making the answer mandatory."""
    if action == "cancel":
        return "why_cancel" if any(not row["own"] for row in rows) else None
    if action == "amend":
        return "why_amend" if rows[0]["state"] in ("approved", "preparing") else None
    if action == "recall":
        instant = now or datetime.now(timezone.utc)
        return (
            "why_early"
            if any(datetime.fromisoformat(r["due_at"]) > instant for r in rows)
            else None
        )
    return {
        "propose": "date_note",
        "reject": "review_hint_reject",
        "refer": "why_refer",
        "extend": "why_extend",
        "non_receipt": "missing_details",
        "resend_ack": "findings",
        "redeliver": "findings",
        "failed_delivery": "why_failed",
        "reject_extension": "why_decline",
    }.get(action)


def tr(key, **values):
    return t("req_" + key, **values)


def extension_summary(page, count, deadline):
    """Keep the proposed date separate from the deadline that is in effect."""
    with ui.row().classes(
        "w-full items-center rounded-lg bg-amber-50 px-3 py-2 gap-x-3 gap-y-1 text-sm text-amber-950"
    ).props("data-extension-summary"):
        ui.icon("more_time", size="sm")
        ui.label(tr("extension_pending") + (f" ({count})" if count > 1 else "")).classes("font-bold")
        ui.label(tr("requested_extension") + " · " + (
            page.format_time(deadline) if deadline else tr("group_dates")
        )).classes("font-semibold")
        ui.label(tr("extension_authority")).classes("text-xs")


def date_guidance(row):
    """Identify who must act before approval can continue."""
    if row.get("state") != "under_review" or not row.get("proposed_start"):
        return None
    if row.get("action") == "request_dates":
        return "send_suggestion" if row.get("manage") else "wait_reviewer"
    return "accept_to_continue" if row.get("own") else "wait_requester"


def self_approval_notice(action, rows):
    if action not in ("approve", "approve_extension") or not any(
        row["own"] for row in rows
    ):
        return
    key = "self_request" if action == "approve" else "self_extension"
    with (
        ui.row()
        .classes(
            "w-full items-center gap-2 rounded-lg bg-sky-50 p-3 text-sm text-sky-900"
        )
        .props("role=note data-self-approval")
    ):
        ui.icon("info", color="primary").props("aria-hidden=true")
        ui.label(tr(key)).classes("min-w-0 flex-1")


def arrow():
    return "chevron_left" if current_locale_context()[0] == "ar" else "chevron_right"


def heading(dialog, title, icon, eyebrow=None):
    with ui.row().classes(LINE + " border-b border-slate-200 pb-4"):
        with ui.element("div").classes("rounded-lg bg-blue-50 p-3 shrink-0"):
            ui.icon(icon, color="primary", size="26px")
        with ui.column().classes("min-w-0 flex-1 gap-0"):
            label = ui.label(eyebrow or "").classes(
                "text-xs font-semibold text-slate-500 empty:hidden"
            )
            ui.label(title).classes("text-xl font-bold leading-tight")
        ui.button(icon="close", on_click=dialog.close).props("round flat").tooltip(
            t("close")
        )
    return label


def steps(labels, index):
    with ui.row().classes("w-full items-center flex-nowrap gap-1 sm:gap-3"):
        for i, key in enumerate(labels):
            if i:
                ui.element("div").classes("h-px bg-slate-200 flex-1")
            done = i < index
            active = i == index
            text = (
                "text-teal-700"
                if done
                else "text-primary" if active else "text-slate-500"
            )
            with ui.row().classes(
                "items-center justify-center gap-1 sm:gap-2 text-xs sm:text-sm font-semibold "
                + text
            ) as row:
                if active:
                    row.props("aria-current=step")
                color = (
                    "bg-teal-600 text-white"
                    if done
                    else "bg-primary text-white" if active else "bg-slate-100"
                )
                with ui.element("div").classes(
                    "w-6 h-6 flex items-center justify-center rounded-full " + color
                ):
                    if done:
                        ui.icon("check", size="16px")
                    else:
                        ui.label(str(i + 1))
                ui.label(tr(key)).classes("text-center")


def warning(title, hint=None):
    with (
        ui.row()
        .classes(
            LINE + " rounded-lg border border-amber-200 bg-amber-50 text-amber-900 p-3"
        )
        .props("role=status") as box
    ):
        ui.icon("info", size="21px").classes("text-amber-700")
        with ui.column().classes("flex-1 min-w-0 gap-1"):
            ui.label(title).classes("font-bold")
            if hint:
                ui.label(hint).classes("text-sm")
    return box


def booking_status(page, row, *, compact=False):
    """Show the difference between a reservation and physical availability."""
    if compact and row.get("action") == "accept":
        with ui.row().classes("items-center gap-1 text-teal-800 text-xs font-semibold"):
            ui.icon("event_available", size="16px")
            ui.label(tr("dates_accepted")).props("data-dates-accepted")
    if not row.get("awaiting_reshelving"):
        return
    previous = row.get("outstanding")
    message = "booking_wait"
    if row["state"] in ("submitted", "under_review", "awaiting_approval"):
        if row.get("can_book_ahead"):
            message = "booking_ahead"
        elif row.get("competing"):
            message = "booking_conflict"
        else:
            message = "booking_paused"
    style = (
        "gap-0.5 text-xs text-amber-900"
        if compact
        else "rounded-lg border border-amber-200 bg-amber-50 p-3 gap-1 text-sm text-amber-900"
    )
    with (
        ui.column().classes("w-full min-w-0 " + style).props("role=status data-booking")
    ):
        with ui.row().classes("items-center gap-1"):
            ui.icon("schedule", size="16px")
            ui.label(tr(previous["state"] if previous else "booking_out")).classes(
                "font-semibold"
            )
            if previous:

                async def open_previous():
                    # Read the line again to check the current user's access.
                    await page.show(previous["id"], item=True)

                ui.button(
                    tr("booking_open", number=previous["request_id"]),
                    on_click=open_previous,
                ).props("flat dense no-caps data-booking-link").classes("text-xs")
        ui.label(tr(message)).classes("leading-snug")


def field(label, value, wide=False):
    with ui.column().classes(
        "min-w-0 gap-1 border-b border-slate-200 pb-2 "
        + ("sm:col-span-2" if wide else "")
    ):
        ui.label(label).classes(
            "text-xs uppercase tracking-wide font-bold text-slate-500"
        )
        ui.label(str(value)).props("dir=auto").classes(
            "max-w-full break-words whitespace-pre-line font-semibold"
        )


def identity(item, person=False):
    ui.icon("person" if person else "folder", color="primary", size="21px").classes(
        "p-2 bg-blue-50 shrink-0 " + ("rounded-full" if person else "rounded-lg")
    )
    with ui.column().classes("min-w-0 flex-1 gap-0"):
        ui.label(item["name" if person else "title"]).props("dir=auto").classes(
            "max-w-full break-words font-bold"
        )
        code = item.get("email" if person else "aggregation_number")
        if code:
            ui.label(code).props("dir=ltr").classes(
                "text-xs text-primary font-semibold break-all"
            )
        if item.get("description"):
            ui.label(item["description"]).props("dir=auto").classes(
                "text-xs text-slate-600 line-clamp-2"
            )
        if item.get("blocked"):
            ui.label(tr(item["blocked"])).classes("text-xs text-amber-900")


def item_card(item):
    with ui.row().classes(LINE + " " + PANEL):
        identity(item)
        if item.get("state"):
            _, icon, color = STATUS[item["state"]]
            with ui.badge(color=color + "-1", text_color=color + "-10").classes(
                "gap-1 px-2 py-1 font-semibold"
            ):
                ui.icon(icon, size="16px")
                ui.label(tr(item["state"]))


def decorate_table(table, show):
    table.style("container: request-queue / inline-size")
    table.add_slot(
        "body-cell-request_id",
        """
        <q-td :props="props" data-request-number><q-btn no-caps flat dense color="primary" class="text-weight-bold"
        @click.stop="$parent.$emit('open-item',props.row.id)" :label="'#'+props.value" dir="ltr" /><div class="text-caption text-blue-grey-8">{{props.row.count_label}}</div></q-td>""",
    )
    table.add_slot(
        "body-cell-title",
        """
        <q-td :props="props" :data-request-title="props.row.scope"><div class="row no-wrap items-center" style="gap:10px">
          <q-avatar rounded color="blue-1" text-color="primary" size="36px" icon="folder"/>
          <div style="white-space:normal;overflow-wrap:anywhere;min-width:130px;max-width:340px">
          <bdi class="text-weight-bold">{{props.value}}</bdi><div class="text-primary text-caption">
          <bdi class="text-blue-grey-8">{{props.row.recipient}}</bdi></div></div>
          <q-icon class="request-title-chevron hidden" color="primary" size="20px" :name="props.row.arrow"/>
        </div></q-td>""",
    )
    table.add_slot(
        "body-cell-state",
        """
        <q-td :props="props" data-request-state><div v-if="props.row.breakdown.length">
          <strong>{{props.value}}</strong>
          <div v-for="line in props.row.breakdown" :key="line" class="text-caption text-blue-grey-8">{{line}}</div>
        </div><q-badge v-else rounded :color="props.row.tone+'-1'"
          :text-color="props.row.tone+'-10'" class="q-py-xs q-px-sm text-weight-bold">
          <q-icon :name="props.row.symbol" size="16px"/>&nbsp;{{props.value}}
        </q-badge>
        <div v-if="props.row.extension_label" class="q-mt-xs">
          <q-badge rounded color="amber-1" text-color="amber-10" class="q-py-xs q-px-sm text-weight-bold"
                   data-extension-pending>
            <q-icon name="more_time" size="16px"/>&nbsp;{{props.row.extension_label}}
          </q-badge>
        </div></q-td>""",
    )
    table.add_slot(
        "body-cell-starts_at",
        """
        <q-td :props="props" data-request-window>
        <div class="request-date-caption hidden text-xs font-semibold">{{props.col.label}}</div>
        <div>{{props.value}}</div><div class="text-caption text-blue-grey-7">
        {{props.row.ends_at}}</div></q-td>""",
    )
    table.add_slot(
        "body-cell-due_at",
        """
        <q-td :props="props" data-return-cell>
        <div class="request-date-caption hidden text-xs font-semibold">{{props.col.label}}</div>
        <div class="row items-center justify-between no-wrap" style="gap:12px">
         <div class="column items-start" style="gap:4px">
          <strong data-return-value :style="{color: props.row.overdue ? props.row.return_color : ''}">
            {{props.row.return_value}}
          </strong>
          <div v-if="props.row.return_label" class="row items-center no-wrap text-xs font-semibold"
               :style="{color: props.row.return_color, gap: '5px'}">
            <q-icon size="15px" :name="props.row.return_icon"/>
            <span data-return-label>{{props.row.return_label}}</span>
          </div>
         </div>
         <q-icon class="request-chevron" color="primary" size="20px" :name="props.row.arrow"/>
        </div></q-td>""",
    )
    table.on("open-item", lambda e: show(e.args))
    table.on("rowClick", lambda e: show(e.args[1]["id"]), args=[[], ["id"]])
