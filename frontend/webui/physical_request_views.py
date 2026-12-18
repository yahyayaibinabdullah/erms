"""Show physical request items, their state and the next permitted actions."""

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


def tr(key, **values):
    return t("req_" + key, **values)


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
    table.add_slot(
        "body-cell-request_id",
        """
        <q-td :props="props"><q-btn no-caps flat dense color="primary" class="text-weight-bold"
        @click.stop="$parent.$emit('open-item',props.row.id)" :label="'#'+props.value" dir="ltr" /></q-td>""",
    )
    table.add_slot(
        "body-cell-title",
        """
        <q-td :props="props"><div class="row no-wrap items-center" style="gap:10px">
          <q-avatar rounded color="blue-1" text-color="primary" size="36px" icon="folder"/>
          <div style="white-space:normal;overflow-wrap:anywhere;min-width:130px;max-width:340px">
          <bdi class="text-weight-bold">{{props.value}}</bdi><div class="text-primary text-caption">
          <bdi dir="ltr">{{props.row.aggregation_number}}</bdi></div></div>
        </div></q-td>""",
    )
    table.add_slot(
        "body-cell-state",
        """
        <q-td :props="props"><q-badge rounded :color="props.row.tone+'-1'"
          :text-color="props.row.tone+'-10'" class="q-py-xs q-px-sm text-weight-bold">
          <q-icon :name="props.row.symbol" size="16px"/>&nbsp;{{props.value}}
        </q-badge></q-td>""",
    )
    table.add_slot(
        "body-cell-starts_at",
        """
        <q-td :props="props"><div>{{props.value}}</div><div class="text-caption text-blue-grey-7">
        {{props.row.ends_at}}</div></q-td>""",
    )
    table.add_slot(
        "body-cell-due_at",
        """
        <q-td :props="props"><div class="row items-center justify-between no-wrap" style="gap:12px">
         <div :class="props.row.overdue ? 'text-negative' : ''">{{props.value}}
          <div v-if="props.row.overdue" class="text-caption">{{props.row.overdue_label}}</div></div>
         <q-icon color="primary" size="20px" :name="props.row.arrow"/>
        </div></q-td>""",
    )
    table.on("open-item", lambda e: show(e.args))
    table.on("rowClick", lambda e: show(e.args[1]["id"]), args=[[], ["id"]])
