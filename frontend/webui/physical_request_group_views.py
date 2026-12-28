"""Show the accessible items of a request and actions for compatible selections."""

from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial

from nicegui import ui

from .api_client import ApiError
from .physical_delivery_window import (
    DELIVERY_STATES,
    DeliveryTiming,
    can_request_dates,
    issue_for,
)
from .physical_request_views import (
    BASE,
    ICONS,
    LINE,
    STATUS,
    arrow,
    booking_status,
    date_guidance,
    extension_summary,
    steps,
    tr,
)
from .physical_return_date import return_date
from .physical_request_review import DECISIONS, decision_panel, preview, reviewable
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t

STAGES = ("request", "check", "group_picking", "delivery", "loan", "return")
STAGE = {
    "submitted": 0,
    "under_review": 1,
    "awaiting_approval": 1,
    "approved": 2,
    "preparing": 3,
    "in_transit": 3,
    "awaiting_acknowledgement": 3,
    "delivery_disputed": 3,
    "on_loan": 4,
    "return_in_transit": 5,
    "received": 5,
}
ART = ("sent", "route", "pick", "van", "route", "return", "return")
MUTED = "text-xs text-slate-600"
RECEIPT_ACTIONS = ("acknowledge", "non_receipt", "resend_ack", "redeliver")
ACTIONS = (
    "review",
    *DECISIONS,
    "accept",
    "pick",
    "request_dates",
    "dispatch",
    *RECEIPT_ACTIONS,
    "handover",
    "failed_delivery",
    "approve_extension",
    "reject_extension",
    "return_transit",
    "extend",
    "recall",
    "receive",
    "reshelve",
    "cancel",
)
BATCH_KEYS = {
    "approve": ("state", "loan_days", "ends_at", "return_at"),
    "reject": ("state",),
    "refer": ("site_id",),
    "propose": ("proposed_start", "proposed_end", "proposed_return"),
    "accept": ("proposed_start", "proposed_end", "proposed_return"),
    "request_dates": (
        "starts_at",
        "ends_at",
        "approved_deadline",
        "approved_days",
        "return_at",
    ),
    "dispatch": ("recipient_id", "starts_at", "ends_at", "instructions"),
    **{op: ("recipient_id", "dispatched_at") for op in RECEIPT_ACTIONS},
    "handover": ("recipient_id", "dispatched_at"),
    "failed_delivery": ("recipient_id", "dispatched_at"),
    "approve_extension": ("requested_extension",),
    "reject_extension": ("requested_extension",),
    "receive": ("site_id",),
}


def refs(rows):
    return [dict(id=r["id"], version=r["version"]) for r in rows]


def label_for(key):
    return tr(
        "group_" + key
        if key
        in (
            "cancel",
            "pick",
            "handover",
            "acknowledge",
            "return_transit",
            "extend",
            "receive",
        )
        else key
    )


def state_label(state, waiting=False):
    if state == "approved" and waiting:
        return tr("approved")
    return tr(
        {"approved": "group_ready", "preparing": "group_picked"}.get(state, state)
    )


def item_count(n):
    return tr("group_one") if n == 1 else tr("group_count", count=n)


@contextmanager
def banner(
    art, title, subtitle, line=None, count=None, *, compact=False, hide_mobile_art=False
):
    with ui.row().classes(
        "w-full rounded-xl border border-blue-100 bg-gradient-to-r from-blue-50 to-slate-50 items-center gap-3 "
        + ("py-2 px-4" if compact else "p-3")
    ):
        ui.image(f"/static/physical-spaces/request-{art}.svg").props(
            'alt="" fit=contain no-spinner ratio=1.33333'
        ).classes(
            "w-[76px] shrink-0 max-sm:hidden"
            if compact
            else (
                "sm:w-24 shrink-0 max-sm:hidden"
                if hide_mobile_art
                else "w-16 sm:w-24 shrink-0"
            )
        )
        with ui.column().classes("gap-0 min-w-0 flex-1"):
            if line:
                ui.label(
                    f'{tr("request")} #{line["request_id"]} · {item_count(count)}'
                ).classes("uppercase text-xs text-primary font-bold")
            ui.label(title).props("dir=auto").classes(
                "text-xl font-bold leading-tight max-w-full break-words"
            )
            if subtitle:
                ui.label(subtitle).props("dir=auto").classes(
                    "text-sm text-slate-600 max-w-full break-words"
                )
        yield


def badge(state, waiting=False):
    _, icon, tone = STATUS[state]
    with ui.badge(color=tone + "-1", text_color=tone + "-10").classes(
        "rounded-full px-2 py-1 gap-1 font-semibold"
    ):
        ui.icon(icon, size="16px")
        ui.label(state_label(state, waiting))


def recipient_actions(row):
    if not row["is_recipient"] or not row["unit_code"]:
        return []
    if row["state"] in ("in_transit", "awaiting_acknowledgement"):
        return ["acknowledge", "non_receipt"]
    if row["state"] == "on_loan":
        return ["return_transit"] + (
            [] if row["requested_extension"] or row["recalled_at"] else ["extend"]
        )
    return []


def options(scope, row, decisions):
    from .physical_loan_dialogs import allowed

    if scope == "mine":
        return [
            op for op in decisions(row) if row["own"] and op in ("accept", "cancel")
        ] + recipient_actions(row)
    result = [op for op in decisions(row) if op not in ("accept", "amend", "cancel")]
    if can_request_dates(row):
        result.append("request_dates")
    for op in allowed(row):
        if op == "dispatch" and row["state"] != "preparing":
            continue
        if op == "extend":
            continue
        if (
            op == "receive"
            and row["state"] != "return_in_transit"
            and not row["next_action"]
        ):
            continue
        if (
            op == "return_transit"
            and row["state"] == "in_transit"
            and not row["next_action"]
        ):
            continue
        result.append(op)
    return result


def return_hint(rows):
    """Explain why staff cannot request the return of all selected items."""
    managed = [r for r in rows if r["manage"]]
    states = {r["state"] for r in managed}
    if not states or not states <= {"on_loan", "in_transit", "return_in_transit"}:
        return ""
    if states == {"in_transit"}:
        return tr("loan_outbound")
    if states == {"return_in_transit"}:
        return tr("loan_inbound")
    if states == {"on_loan"} and all(r["recalled_at"] for r in managed):
        return tr("loan_already")
    if any(
        r["state"] != "on_loan" or r["recalled_at"] or r["requested_extension"]
        for r in managed
    ):
        return tr("loan_eligible")
    return ""


def batches(selection, scope, decisions):
    groups = defaultdict(lambda: defaultdict(list))
    for row in selection:
        for op in options(scope, row, decisions):
            groups[op][tuple(row.get(k) for k in BATCH_KEYS.get(op, ()))].append(row)
    for op in ACTIONS:
        for i, rows in enumerate(groups[op].values(), 1):
            yield op, rows, i if len(groups[op]) > 1 else None


def fact(key, value, caption=None):
    with ui.column().classes("min-w-0 gap-0"):
        ui.label(tr(key)).classes(MUTED)
        ui.label(value).props("dir=auto").classes(
            "max-w-full break-words font-bold text-sm"
        )
        if caption:
            ui.label(caption).props("dir=auto").classes(
                MUTED + " max-w-full break-words"
            )


def history(page, key, scope, opened=False):
    async def load(offset):
        try:
            data = await page.api.request(
                "GET",
                f"{BASE}/groups/{key}/history",
                params=dict(offset=offset, scope=scope),
            )
        except ApiError as error:
            ui.notify(error_text(error, page.on_error), type="negative")
            return
        if not page.active() or body._deleted:
            return
        body.clear()
        with body:
            for event in data["items"]:
                with ui.row().classes(
                    "w-full items-center text-sm gap-2 border-b border-slate-100 py-1"
                ):
                    ui.label(page.format_time(event["occurred_at"])).classes(MUTED)
                    ui.label(event["aggregation_number"]).props("dir=ltr").classes(
                        "font-bold"
                    )
                    if event["action"] in ACTIONS or event["action"] in (
                        "amend",
                        "queue",
                    ):
                        ui.label(label_for(event["action"]) if event["action"] == "acknowledge" else tr(event["action"]))
                    if event.get("findings"):
                        ui.label(event["findings"]).props("dir=auto").classes("break-words")
                    badge(event["state"])
            if not data["total"]:
                ui.label(tr("group_no_history"))
            if data["total"] > 25:
                with ui.row().classes("gap-2 items-center"):
                    ui.button(t("previous"), on_click=partial(load, offset - 25)).props(
                        "flat no-caps"
                    ).set_enabled(offset > 0)
                    ui.label(
                        f'{offset+1}–{min(offset+25,data["total"])} / {data["total"]}'
                    ).props("dir=ltr")
                    ui.button(t("next"), on_click=partial(load, offset + 25)).props(
                        "flat no-caps"
                    ).set_enabled(offset + 25 < data["total"])

    async def expand(event):
        if event.value:
            await load(0)

    with (
        ui.expansion(
            tr("group_history"), icon="history", value=opened, on_value_change=expand
        )
        .classes("w-full text-primary")
        .props("data-group-history dense") as section
    ):
        body = ui.column().classes("w-full gap-1 text-slate-800 max-h-40 overflow-auto")
        if opened:
            ui.timer(0.01, partial(load, 0), once=True)
    return section


def group_dialog(
    page,
    data,
    decisions,
    offset,
    selected,
    scope,
    *,
    from_item=False,
    size=5,
    feedback=None,
):
    from .physical_loan_dialogs import DEADLINE_ACTIONS, RETURN_ACTIONS, form

    rows, total = data["items"], data["total"]
    line = rows[0]
    key = line["request_id"]
    multiple = total > 1
    reviewing = from_item
    expanded = True
    snapshot = None
    panel = None
    action = None
    criteria = ()
    notes = {}
    receipt = {}
    busy = False
    states = set(data.get("states") or (r["state"] for r in rows))
    live = bool(states & DELIVERY_STATES)
    common_dispatch = states == {"in_transit"} and not data.get(
        "different_dispatches", len({r.get("dispatched_at") for r in rows}) > 1
    )
    original = line
    url = f"{BASE}/groups/{key}"

    def eligible(row):
        if reviewing:
            if not reviewable(row):
                return False
            if action:
                pending = preview(row)
                return action in decisions(pending) and compatible(pending)
            return True
        return bool(options(scope, row, decisions))

    def compatible(row):
        return tuple(row.get(k) for k in BATCH_KEYS.get(action, ())) == criteria

    def candidates(batch):
        return {r["id"]: r for r in batch if eligible(r)}

    def compact(batch):
        return {
            r["id"]: dict(
                r, manage=True, can_fulfil=False, decide=False, requested_extension=None
            )
            for r in batch
        }

    def return_refs(batch):
        return {
            r["id"]: dict(r, request_id=key, manage=False, can_fulfil=True)
            for r in batch
        }

    def receipt_refs(batch):
        return {
            r["id"]: dict(r, request_id=key, manage=scope == "staff", is_recipient=scope == "mine",
                          can_fulfil=False, own=False, instructions=None)
            for r in batch
        }

    receipts = receipt_refs(data.get("receipt_selection", []))
    receipt_count = next(iter(receipts.values()), {}).get("selection_total", 0)
    receipts.update({r["id"]: r for r in rows if r["id"] in receipts})
    returning = return_refs(data.get("return_selection", []))
    return_count = next(iter(returning.values()), {}).get(
        "selection_total", len(returning)
    )
    returning.update({r["id"]: r for r in rows if r["id"] in returning})
    targets = compact(data.get("review_selection", []))
    targets.update({r["id"]: r for r in rows if scope == "staff" and reviewable(r)})
    review_count = data.get("review_count", len(targets)) if scope == "staff" else 0
    if selected is None:
        selected = candidates(rows)
        if receipt_count == len(receipts):
            selected.update(receipts)
        if return_count == len(returning):
            selected.update(returning)
        if review_count == len(targets):
            selected.update(targets)

    def common(field, flag, other="group_varies"):
        return (
            tr(other)
            if data.get("different_" + flag, len({r[field] for r in rows}) > 1)
            else line[field]
        )

    def pending_rows():
        return [r for r in selected.values() if reviewable(r)]

    def saving(value):
        nonlocal busy
        busy = value
        dialog.props(
            "persistent" if value else "", remove="" if value else "persistent"
        )
        for block in (head, grid, foot):
            block.classes(
                add="pointer-events-none" if value else "",
                remove="" if value else "pointer-events-none",
            )

    def begin():
        nonlocal reviewing, snapshot, feedback
        if busy:
            return
        feedback = None
        snapshot = (rows, offset, size, selected.copy(), expanded, log.value)
        reviewing = True
        selected.clear()
        selected.update({k: r for k, r in snapshot[3].items() if reviewable(r)})
        draw()

    def leave():
        nonlocal reviewing, rows, offset, size, selected, expanded, panel, action
        if busy:
            return
        if from_item:
            dialog.close()
            page.item_dialog(original)
            return
        rows, offset, size, selected, expanded, opened = snapshot
        reviewing = False
        panel = action = None
        notes.clear()
        form_slot.clear()
        draw(opened)

    def back(note):
        nonlocal panel, action
        if busy:
            return
        notes[action] = note
        panel = action = None
        form_slot.clear()
        draw()

    async def saved(count):
        still_open = dialog.value
        dialog.close()
        if page.active():
            await page.table.load()
            if still_open and page.active():
                status = {
                    "approve": "approved",
                    "refer": "review_sent",
                    "propose": "review_proposal",
                    "reject": "rejected",
                }
                outcome = tr(status[action]) + (
                    " · " + item_count(count) if multiple else ""
                )
                if from_item:
                    ui.notify(outcome, type="positive")
                    await page.show(original["id"], item=True)
                else:
                    await page.show_group(
                        key, offset=offset, scope=scope, size=size, feedback=outcome
                    )

    async def process(op, members):
        nonlocal action, panel, expanded, criteria
        if not dialog.value or busy or any(r["id"] not in selected for r in members):
            return
        if reviewing:
            action = op
            criteria = tuple(members[0].get(k) for k in BATCH_KEYS.get(op, ()))
            expanded = False
            with form_slot:
                panel = decision_panel(
                    page,
                    key,
                    action,
                    list(candidates(selected.values()).values()),
                    back,
                    saved,
                    saving,
                    notes.get(action, ""),
                    receipt,
                )
            draw()
            return
        if op == "request_dates":
            from .physical_dispatch_dates import change_dates

            change_dates(page, members, dialog)
            return
        if op in RECEIPT_ACTIONS:
            form(page, members, op, recipient=scope == "mine", parent=dialog)
            return
        if op in DEADLINE_ACTIONS or op in RETURN_ACTIONS or op == "handover":
            form(page, members, op, parent=dialog, notes=notes)
            return
        if op == "dispatch" and issue_for(members, datetime.now(timezone.utc)):
            draw()
            return
        if op == "pick":
            try:
                result = await page.api.request(
                    "POST",
                    url + "/picklist",
                    json=dict(lines=refs(members)),
                    _cancellable_read=True,
                )
            except ApiError as exc:
                ui.notify(error_text(exc, page.on_error), type="negative")
                return
            if not dialog.value or not page.active():
                return
            first = result["items"]
        dialog.close()
        if op in ("approve", "reject", "accept", "cancel"):
            page.decision(members[0], op, members)
        else:
            form(
                page,
                members,
                op,
                first=first if op == "pick" else None,
                recipient=scope == "mine",
                partial_dispatch=op == "dispatch"
                and (
                    total > len(rows)
                    or any(
                        r not in members
                        and (STAGE.get(r["state"], 6) <= 2 or r["state"] == "preparing")
                        for r in rows
                    )
                ),
            )

    async def fetch(start, limit, **params):
        result = await page.api.request(
            "GET", url, params=dict(scope=scope, offset=start, limit=limit, **params)
        )
        if result.get("revision") != data.get("revision") or result["total"] != total:
            raise ApiError(412, {"code": "request_changed"})
        return result

    async def move(start, limit):
        nonlocal rows, offset, size, busy
        if busy or not dialog.value:
            return
        busy = True
        try:
            result = await fetch(start, limit)
        except ApiError as exc:
            ui.notify(error_text(exc, page.on_error), type="negative")
            draw()
            return
        finally:
            busy = False
        if not page.active() or not dialog.value:
            return
        rows, offset, size = result["items"], start, limit
        for row in rows:
            k = row["id"]
            if k in receipts:
                receipts[k] = row
            if k in returning:
                returning[k] = row
            if k in targets:
                targets[k] = row
            if k in selected:
                if (
                    options(scope, row, decisions)
                    and row["version"] == selected[k]["version"]
                ):
                    selected[k] = row
                else:
                    selected.pop(k)
        draw()

    def change(k, checked):
        if busy or checked == (k in selected):
            return
        current = candidates(rows)
        if checked and k in current:
            selected[k] = current[k]
        else:
            selected.pop(k, None)
        draw()

    def mark_page():
        if busy:
            return
        current = candidates(rows)
        if current.keys() <= selected.keys():
            for k in current:
                selected.pop(k, None)
        else:
            selected.update(current)
        draw()

    def clear():
        if not busy:
            selected.clear()
            draw()

    async def select_all():
        nonlocal busy
        if busy:
            return
        busy = True
        try:
            needed = max(review_count, 0 if reviewing else max(return_count, receipt_count))
            if (
                review_count > len(targets)
                or not reviewing
                and (return_count > len(returning) or receipt_count > len(receipts))
            ):
                for start in range(100, needed, 100):
                    more = await fetch(offset, size, review_offset=start)
                    if not page.active() or not dialog.value:
                        return
                    targets.update(compact(more["review_selection"]))
                    receipts.update(receipt_refs(more.get("receipt_selection", [])))
                    returning.update(return_refs(more.get("return_selection", [])))
        except ApiError as exc:
            ui.notify(error_text(exc, page.on_error), type="negative")
            return
        finally:
            busy = False
        selected.update(candidates(targets.values()))
        if not reviewing:
            selected.update(candidates(receipts.values()))
            selected.update(candidates(returning.values()))
        selected.update(candidates(rows))
        draw()

    async def inspect(k):
        if not reviewing:
            dialog.close()
            await page.show(k, item=True)

    def toggle_details():
        nonlocal expanded
        if busy:
            return
        expanded = not expanded
        draw()

    def close():
        if not busy:
            dialog.close()

    async def back_to_inbox():
        if not busy:
            dialog.close()
            await page.inbox_link[1]()

    def draw_header(active, timing):
        nonlocal line
        line = rows[0]
        stage = min(STAGE.get(s, 6) for s in states)
        with ui.row().classes("w-full items-center gap-2 sm:flex-nowrap"):
            inbox = page.inbox_link and page.inbox_link[0] == (key, scope)
            ui.button(
                tr("review_cancel" if reviewing else "mail_back" if inbox else scope),
                icon="arrow_back" if arrow() == "chevron_right" else "arrow_forward",
                on_click=leave if reviewing else back_to_inbox if inbox else dialog.close,
            ).props("flat dense no-caps" + (" data-cancel-review" if reviewing else ""))
            ui.label(tr("review_request" if reviewing else "details")).classes(
                "font-bold flex-1 min-w-fit"
            )
            if reviewing:
                ui.label(tr("review_exit")).classes(MUTED + " max-sm:hidden")
            elif live:
                timing.clock()
            ui.button(icon="close", on_click=close).props("round flat dense").tooltip(
                t("close")
            )
        shown = states.copy()
        if reviewing and active:
            stage = 1
            if len(active) == total:
                shown = {"under_review"}
            elif "submitted" in shown:
                shown.add("under_review")
        with banner(
            ART[stage],
            common("purpose", "purposes", "heading"),
            common("site_name", "sites", "group_sites"),
            line,
            total,
            compact=True,
        ):
            with ui.column().classes("items-end gap-0 max-sm:max-w-[48%]"):
                if len(shown) > 1:
                    ui.badge(
                        tr("group_mixed"),
                        color="deep-purple-1",
                        text_color="deep-purple-9",
                    ).classes("rounded-full px-3 py-1 font-semibold")
                else:
                    badge(next(iter(shown)), data.get("awaiting_reshelving"))
                if common_dispatch and line.get("dispatched_at"):
                    ui.label(
                        tr("window_dispatched")
                        + " · "
                        + page.format_time(line["dispatched_at"])
                    ).classes(MUTED + " font-semibold text-end").props(
                        "data-dispatch-stamp"
                    )
                ui.button(
                    tr("review_hide" if expanded else "review_show"),
                    icon="expand_less" if expanded else "expand_more",
                    on_click=toggle_details,
                ).props("flat dense no-caps data-toggle-details").classes("text-xs")
        if expanded:
            with ui.element("div").classes("w-full max-sm:hidden"):
                if states - {"cancelled", "rejected"}:
                    steps(STAGES, stage)
            with ui.element("div").classes(
                "w-full grid grid-cols-2 md:grid-cols-[1fr_1fr_1.2fr_1fr] gap-2 pb-2 border-b border-slate-200"
            ):
                fact("requester", line["requester"])
                fact(
                    "recipient",
                    common("recipient", "recipients", "group_recipients"),
                    common("instructions", "instructions") or None,
                )
                if data.get(
                    "different_windows",
                    len({(r["starts_at"], r["ends_at"]) for r in rows}) > 1,
                ):
                    fact("window", tr("group_dates"))
                else:
                    timing.window(line, live=live and not reviewing)
                dates = {return_date(r, page.format_time) for r in rows}
                if len(dates) == 1 and not data.get("different_returns"):
                    date = dates.pop()
                    fact("return_date", date.value, date.label)
                else:
                    fact("return_date", tr("group_dates"))

    def draw_actions(active, current, timing):
        available = {**candidates(targets.values()), **current}
        if not reviewing:
            available.update(candidates(receipts.values()))
            available.update(candidates(returning.values()))
        extra = 0 if reviewing else max(0, return_count - len(returning)) + max(0, receipt_count - len(receipts))
        n = len(active)
        here = len(current.keys() & active.keys())
        count = tr("review_total", count=n, total=total)
        hint = tr("review_pages", count=here, other=n - here) if total > size else ""
        with ui.row().classes("w-full items-center gap-2"):
            ui.label(tr("group_items" if multiple else "review_item")).classes(
                "text-base font-bold"
            )
            if multiple:
                ui.badge(str(total), color="blue-1", text_color="blue-9").props(
                    "rounded"
                )
            ui.space()
            if multiple and (available or n or review_count):
                if action:
                    ui.label(count + (" · " + hint if hint else "")).classes(MUTED)
                if (
                    available.keys() - active.keys()
                    or review_count > len(targets)
                    or extra
                ):
                    label = (
                        tr(
                            "review_all",
                            count=len(available)
                            + extra
                            + max(0, review_count - len(targets)),
                        )
                        if total > size and (review_count or return_count or receipt_count)
                        else tr("group_page" if total > size else "group_all")
                    )
                    ui.button(label, on_click=select_all).props(
                        "flat dense no-caps data-bulk-toggle"
                    )
                if n and not action:
                    ui.button(tr("group_clear"), on_click=clear).props(
                        "flat dense no-caps data-bulk-toggle"
                    )
        if panel:
            panel(list(active.values()))
            return
        if not (available or n or review_count):
            return
        pending = pending_rows() if scope == "staff" else []
        started = sum(r["state"] == "under_review" for r in pending)
        if not multiple and (pending or reviewing):
            count = tr(
                "review_decision"
                if reviewing
                else "under_review" if started else "review_ready"
            )
        if not n:
            hint = tr("review_select")
        choices = (
            [preview(r) for r in pending]
            if reviewing
            else [r for r in selected.values() if scope != "staff" or not reviewable(r)]
        )
        if scope == "staff" and not reviewing and n:
            hint = " ".join(filter(None, (hint, return_hint(choices))))
        empty_delivery = (
            not n and not reviewing and states in ({"preparing"}, {"in_transit"})
        )
        if empty_delivery:
            choices = list(current.values())
        date_rows = (
            [r for r in choices if can_request_dates(r)]
            if n and scope == "staff" and not reviewing
            else []
        )
        with ui.row().classes(
            "w-full px-3 py-2 items-center rounded-lg border border-slate-200 bg-slate-50 gap-2"
        ) as bar:
            with ui.row().classes(
                "items-center justify-between gap-1 "
                + ("w-full" if reviewing else "flex-1 min-w-[158px]")
            ):
                with ui.column().classes("gap-0"):
                    ui.label(count).classes("font-bold text-sm").props("role=status")
                    timing.warning(date_rows, bar)
                    for key in dict.fromkeys(filter(None, map(date_guidance, active.values()))):
                        ui.label(tr(key)).classes(
                            "text-sm text-amber-900"
                        ).props("data-date-guidance")
                if hint:
                    ui.label(hint).classes(MUTED)
            if not reviewing and (pending or (review_count and not n)):
                name = (
                    "review"
                    if not started
                    else (
                        "review_continue"
                        if started == len(pending)
                        else "review_chosen"
                    )
                )
                ui.button(
                    tr(name) + (f" ({len(pending)})" if multiple else ""),
                    icon=ICONS["review"],
                    on_click=begin,
                ).props("unelevated no-caps data-group-action=review").set_enabled(
                    bool(pending)
                )
            for op, members, index in batches(choices, scope, decisions):
                negative = op in ("reject", "cancel", "reject_extension", "non_receipt")
                label = label_for(op)
                if index:
                    label += f' · {members[0]["aggregation_number"]}'
                if multiple and (op != "request_dates" or n and len(members) != n):
                    label += f" ({0 if empty_delivery else len(members)})"
                style = (
                    "outline"
                    if negative
                    or reviewing
                    and op != "approve"
                    or op in ("failed_delivery", "request_dates")
                    else "unelevated"
                )
                button = ui.button(
                    label,
                    icon=ICONS.get(op, "task_alt"),
                    on_click=partial(process, op, members),
                    color="negative" if negative else "primary",
                ).props(f"{style} no-caps data-group-action={op}")
                if empty_delivery:
                    button.disable()
                elif op in ("request_dates", "dispatch"):
                    timing.action(button, op, members)

    def table(active, current):
        checkable = multiple and (review_count or current or selected)
        with ui.row().classes(
            LINE
            + " sticky top-0 z-10 px-3 py-2 bg-sky-50 text-xs font-bold text-sky-900"
        ):
            if checkable:
                marked = len(current.keys() & active.keys())
                master = ui.checkbox(
                    value=(None if 0 < marked < len(current) else bool(marked)),
                    on_change=mark_page,
                ).props("dense data-mark-page")
                master.props["aria-label"] = tr("group_page")
                master.set_enabled(bool(current))
            ui.label(tr("item")).classes("flex-1")
            ui.label(tr("group_location")).classes("flex-1 max-sm:hidden")
            ui.label(tr("group_status")).classes("w-1/4 max-sm:hidden")
        for row in rows:
            k = row["id"]
            with (
                ui.row()
                .classes(
                    "w-full px-3 py-1 items-center gap-3 border-t border-slate-200 sm:flex-nowrap "
                    + ("bg-sky-50" if multiple and k in active else "")
                )
                .props(f"data-group-line={k}")
            ):
                if checkable:
                    if k in current:
                        check = ui.checkbox(
                            value=k in active,
                            on_change=lambda e, i=k: change(i, e.value),
                        ).props("dense")
                        check.props["aria-label"] = row["title"]
                    else:
                        ui.label("—").classes("w-5")
                with ui.row().classes(
                    "flex-nowrap flex-1 items-center min-w-[140px] gap-2"
                ) as item:
                    if not reviewing:
                        item.classes("cursor-pointer").props(
                            "role=button tabindex=0"
                        ).on("click", partial(inspect, k)).on(
                            "keydown.enter", partial(inspect, k)
                        )
                    with ui.element("div").classes(
                        "p-1.5 bg-blue-50 rounded-lg shrink-0"
                    ):
                        ui.icon("folder", color="primary", size="18px")
                    with ui.column().classes("min-w-0 gap-0"):
                        ui.label(row["title"]).props("dir=auto").classes(
                            "font-bold text-sm leading-tight max-w-full break-words"
                        )
                        ui.label(row["aggregation_number"]).props("dir=ltr").classes(
                            "text-xs font-semibold text-primary"
                        )
                with ui.column().classes("gap-0 w-full sm:w-auto sm:flex-1 min-w-0"):
                    ui.label(row["home_box"] or "—").props("dir=ltr").classes(
                        "font-bold text-sm"
                    )
                    ui.label(row["home_address"] or "—").props("dir=ltr").classes(
                        MUTED + " max-w-full break-all"
                    )
                with ui.column().classes("gap-0 w-full sm:w-1/4"):
                    badge(
                        "under_review" if reviewing and k in active else row["state"],
                        row.get("awaiting_reshelving"),
                    )
                    if row["state"] == "delivery_disputed" and row.get("reason"):
                        ui.label(row["reason"]).props("dir=auto").classes(MUTED + " break-words")
                    booking_status(page, row, compact=True)
                    if row["state"] in ("on_loan", "in_transit") and row.get("requested_extension"):
                        if data.get("extension_count") != total or not data.get("extension_deadline"):
                            label = tr("extension_pending")
                            if not data.get("extension_deadline"):
                                label += " · " + page.format_time(row["requested_extension"])
                            ui.label(label).classes("text-xs font-semibold text-amber-900")
                    if (
                        row["state"] == "in_transit"
                        and not common_dispatch
                        and row.get("dispatched_at")
                    ):
                        ui.label(
                            tr("window_dispatched")
                            + " · "
                            + page.format_time(row["dispatched_at"])
                        ).classes(MUTED).props("data-item-dispatch")
                    for field, label in (
                        ("proposed_start", "offer"),
                        ("recalled_at", "loan_recalled"),
                    ):
                        if row[field]:
                            if (
                                field == "proposed_start"
                                and row.get("action") == "request_dates"
                            ):
                                label = "pick_pending"
                            ui.label(
                                tr(label) + " · " + page.format_time(row[field])
                            ).classes(MUTED)
                            break
                    else:
                        if row["next_action"]:
                            ui.label(row["next_action"]).classes(MUTED + " break-words")
                    if row["competing"]:
                        ui.label(tr("competing")).classes("text-xs text-amber-900")

    def footer(opened):
        nonlocal log
        with ui.row().classes(
            "w-full items-start justify-between gap-2 border-t border-slate-200 pt-1"
        ):
            with ui.column().classes("flex-1 min-w-[155px] gap-0"):
                log = history(page, key, scope, opened)
            if total > 5:
                with ui.row().classes("items-center gap-2"):
                    ui.label(tr("review_rows")).classes(MUTED)
                    picker = (
                        ui.select(
                            [5, 10],
                            value=size,
                            on_change=lambda e: move(
                                offset // e.value * e.value, e.value
                            ),
                        )
                        .props("dense outlined data-review-size")
                        .classes("w-16")
                    )
                    picker.props["aria-label"] = tr("review_rows")
                    ui.label(
                        tr(
                            "review_range",
                            first=offset + 1,
                            last=offset + len(rows),
                            total=total,
                        )
                    ).classes(MUTED)
                    ui.pagination(
                        1,
                        (total + size - 1) // size,
                        value=offset // size + 1,
                        direction_links=True,
                        on_change=lambda e: move((e.value - 1) * size, size),
                    ).props(
                        ":max-pages=6 boundary-numbers ellipses dense data-review-pager"
                    )

    def draw(opened=False):
        current = candidates(rows)
        active = candidates(selected.values())
        if panel and not active:
            back("")
            return
        for slot in (head, grid, foot):
            slot.clear()
        with head:
            timing = DeliveryTiming(page)
            draw_header(active, timing)
            if data.get("extension_count"):
                extension_summary(page, data["extension_count"], data["extension_deadline"])
            if states == {"awaiting_acknowledgement"}:
                ui.label(tr("receipt_pending")).classes(MUTED)
            if feedback:
                with (
                    ui.row()
                    .classes(
                        "w-full items-center gap-2 rounded-lg bg-teal-50 text-teal-900 px-3 py-2"
                    )
                    .props("role=status")
                ):
                    ui.icon("check_circle", size="18px")
                    ui.label(feedback)
            draw_actions(active, current, timing)
            if timing.updates:
                ui.timer(2, timing.tick)
        with grid:
            table(active, current)
        with foot:
            footer(opened)

    def escape():
        if not busy:
            if panel:
                back("")
            elif reviewing:
                leave()
            else:
                dialog.close()

    log = None
    with (
        page.container,
        ui.dialog()
        .props("no-esc-dismiss")
        .on("hide", lambda: dialog.clear()) as dialog,
        ui.card()
        .classes(
            "physical-request-dialog w-full !max-w-[1040px] max-h-[90vh] flex-nowrap overflow-auto rounded-xl gap-2 px-4 py-2"
        )
        .props(f"data-request-group={key}")
        .on("keydown.esc.stop.prevent", escape),
    ):
        head = ui.column().classes("w-full gap-2 shrink-0")
        form_slot = ui.column().classes("w-full gap-0 shrink-0 empty:hidden")
        grid = (
            ui.column()
            .classes(
                "w-full min-h-[95px] flex-nowrap gap-0 rounded-lg border border-slate-200 overflow-y-auto"
            )
            .props("data-request-table")
        )
        foot = ui.column().classes("w-full gap-0 shrink-0")
        draw()
    dialog.open()
