"""Show the referral, its recipients and the live Inbox link."""

from uuid import uuid4

from nicegui import ui

from .api_client import ApiError
from .physical_request_views import (
    BASE,
    CARD,
    FOOT,
    GRID,
    LINE,
    field,
    heading,
    item_card,
    tr,
)
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t

BOX = "w-full min-w-0 rounded-xl border border-slate-200"
MUTED = "text-sm text-slate-600"
PAGE = 25


def summary(variant, title, text):
    tone = "bg-amber-50 text-amber-900" if variant == "lock" else "bg-sky-50"
    with ui.row().classes(LINE + " p-3 rounded-lg " + tone):
        ui.image(f"/static/physical-spaces/referral-{variant}.svg").props(
            'alt="" fit=contain no-spinner ratio=1.33333'
        ).classes("w-16 sm:w-20 shrink-0")
        with ui.column().classes("flex-1 min-w-0 gap-1"):
            ui.label(tr(title)).classes("text-base font-bold")
            ui.label(tr(text)).classes(MUTED)


def person(p):
    name = p["name"]
    words = name.split()
    initials = words[0][0] + (words[-1][0] if len(words) > 1 else "") if words else ""
    with ui.row().classes("flex-1 flex-nowrap items-center gap-3 min-w-0"):
        if p["id"]:
            with ui.avatar(
                color="blue-1" if p["id"] % 2 else "teal-1",
                text_color="blue-9" if p["id"] % 2 else "teal-9",
                size="35px",
                font_size="14px",
            ).classes("font-bold shrink-0"):
                ui.label(initials.upper())
        else:
            ui.avatar(icon="groups", color="blue-1", text_color="primary", size="35px")
        with ui.column().classes("min-w-0 flex-1 gap-0"):
            ui.label(name).props("dir=auto").classes("font-bold break-words max-w-full")
            ui.label(p["role"]).props("dir=auto").classes(
                "text-xs text-slate-600 break-words max-w-full"
            )


def pager(total, offset, move):
    if total <= PAGE:
        return
    with ui.row().classes("items-center gap-2 w-full justify-end"):
        ui.button(t("previous"), on_click=lambda: move(offset - PAGE)).props(
            "flat dense no-caps"
        ).set_enabled(offset > 0)
        ui.label(f"{offset+1}–{min(total,offset+PAGE)} / {total}").props("dir=ltr")
        ui.button(t("next"), on_click=lambda: move(offset + PAGE)).props(
            "flat dense no-caps"
        ).set_enabled(offset + PAGE < total)


async def refer(page, line, rows=None):
    url = f"{BASE}/lines/{line['id']}"

    if rows:
        from .physical_request_group_views import refs

        url = f"{BASE}/groups/{line['request_id']}"

    async def read(offset):
        if rows:
            return await page.api.request(
                "POST",
                url + "/approvers",
                params=dict(limit=PAGE, offset=offset),
                json=dict(lines=refs(rows)),
            )

        result = await page.api.request(
            "GET", url + "/approvers", params=dict(limit=PAGE, offset=offset)
        )
        if result["version"] != line["version"]:
            raise ApiError(412, {"code": "request_changed"})
        return result

    try:
        data = await read(0)
    except ApiError as exc:
        if page.active():
            ui.notify(error_text(exc, page.on_error), type="negative")
        return
    if not page.active():
        return
    count = data["total"]
    choice = 0 if count != 1 else data["items"][0]["id"]
    receipt = {}
    busy = False
    controls = {}

    async def back():
        dialog.close()
        if page.active():
            if rows:
                await page.show_group(line["request_id"])
            else:
                await page.show(line["id"])

    def update():
        selected = count if not choice else 1
        notice.text = (
            tr("route_unavailable")
            if not count
            else tr("route_one") if selected == 1 else tr("route_many", count=selected)
        )
        for key, (tile, radio) in controls.items():
            radio.value = key if key == choice else None
            tile.classes(
                remove="bg-blue-50 border-blue-400 border-slate-200",
                add=(
                    "bg-blue-50 border-blue-400"
                    if key == choice
                    else "border-slate-200"
                ),
            )
        save.set_enabled(bool(count and not busy))

    def choose(key):
        nonlocal choice
        if choice != key and not busy:
            choice = key
            update()

    async def move(offset):
        nonlocal busy
        if busy:
            return
        busy = True
        update()
        try:
            result = await read(offset)
            if dialog.value and page.active():
                if result["total"] != count or result["site_id"] != data["site_id"]:
                    raise ApiError(409, {"code": "req_route_changed"})
                draw(result["items"], offset)
        except ApiError as exc:
            if dialog.value:
                error.text = error_text(exc, page.on_error)
        finally:
            busy = False
            if dialog.value:
                update()

    def draw(items, offset):
        controls.clear()
        choices.clear()
        if count > 1:
            items = [
                dict(id=0, name=tr("route_all"), role=tr("route_all_hint")),
                *items,
            ]
        with choices:
            for p in items:
                key = p["id"]
                with (
                    ui.row()
                    .classes(LINE + " rounded-lg border p-3 cursor-pointer")
                    .props(f"data-approver={key}")
                    .on("click", lambda _, i=key: choose(i)) as tile
                ):
                    person(p)
                    radio = ui.radio(
                        {key: ""},
                        value=key if choice == key else None,
                        on_change=lambda e: (
                            choose(e.value) if e.value is not None else None
                        ),
                    ).props("dense")
                    radio.props["aria-label"] = p["name"]
                    controls[key] = tile, radio
            pager(count, offset, move)

    async def send():
        nonlocal busy
        if busy or not count:
            return
        busy = True
        update()
        body = dict(
            action="refer",
            version=line["version"],
            reason=(reason.value or "").strip() or None,
            referred_to_id=choice or None,
            referral_site_id=data["site_id"],
        )
        if rows:
            body.pop("version")
            body["lines"] = refs(rows)
        if receipt.get("body") != body:
            receipt.update(body=body, key=str(uuid4()))
        try:
            await page.api.request(
                "POST", url + "/decisions", json=dict(**body, command_id=receipt["key"])
            )
        except ApiError as exc:
            if dialog.value:
                error.text = error_text(exc, page.on_error)
            return
        finally:
            busy = False
            if dialog.value:
                update()
        still_open = dialog.value
        dialog.close()
        if page.active():
            await page.table.load()
            if still_open and page.active():
                if rows:
                    await page.show_group(line["request_id"])
                else:
                    await page.show(line["id"])

    with (
        page.container,
        ui.dialog() as dialog,
        ui.card().classes(CARD).props("data-request-form=refer"),
    ):
        heading(
            dialog,
            tr("refer"),
            "send",
            tr("request_id") + " · " + str(line["request_id"]),
        )
        for item in rows or [line]:
            item_card(item)
        if rows:
            ui.label(tr("group_common")).classes(MUTED)
        with ui.grid().classes(GRID):
            for label, value, icon in (
                (tr("requester"), line["requester"], "person_outline"),
                (t("site"), data["site_name"], "account_balance"),
            ):
                with ui.row().classes(LINE):
                    ui.icon(icon, size="21px", color="primary")
                    with ui.column().classes("min-w-0 gap-0 flex-1"):
                        ui.label(label).classes(
                            "text-xs font-bold uppercase text-slate-500"
                        )
                        ui.label(value).props("dir=auto").classes(
                            "font-semibold max-w-full break-words"
                        )
        if count:
            summary("route", "route_title", "route_hint")
            choices = ui.column().classes("w-full gap-2").props("role=radiogroup")
            choices.props["aria-label"] = tr("route_title")
            draw(data["items"], 0)
            reason = (
                ui.textarea(tr("why_refer"), placeholder=tr("route_placeholder"))
                .props("outlined rows=2 data-referral-reason")
                .classes("w-full")
            )
        else:
            summary("lock", "route_none", "route_none_hint")
            with ui.expansion(tr("route_help"), icon="verified_user").classes(BOX):
                for key in ("route_check", "route_retry"):
                    ui.label(tr(key)).classes("px-4 pb-3 " + MUTED)
        error = ui.label("").props("role=alert").classes("text-negative empty:hidden")
        with ui.row().classes(FOOT):
            with ui.row().classes("items-center gap-2 grow " + MUTED):
                ui.icon("inbox" if count else "lock_outline")
                notice = ui.label("").props("role=status")
            ui.button(tr("dismiss") if count else t("close"), on_click=back).props(
                "flat no-caps"
            )
            save = ui.button(tr("route_send"), icon="send", on_click=send).props(
                "unelevated no-caps data-send-referral"
            )
        update()
    dialog.open()


def referral_panel(page, line, dialog):
    info = line.get("referral")
    if not info:
        if line["state"] == "under_review":
            summary(
                "route",
                "under_review",
                "dates_accepted" if line.get("action") == "accept" else "route_idle",
            )
        return
    total = line["referral_count"] or 0
    message = (
        "route_closed"
        if line["state"] != "awaiting_approval"
        else (
            "route_single" if total == 1 else "route_group" if total else "route_legacy"
        )
    )
    with ui.column().classes(BOX + " gap-3 p-3").props("data-referral"):
        summary("sent", "route_heading", message)
        with ui.grid().classes(GRID):
            field(tr("route_by"), line["referred_by"])
            field(tr("route_when"), page.format_time(info["at"]))
        if total:
            title = tr("route_to") + (
                " · " + tr("route_all") + f" ({total})" if total > 1 else ""
            )
            ui.label(title).classes("text-xs uppercase text-slate-500 font-bold")
            host = ui.column().classes("w-full gap-3")

            async def show(offset):
                try:
                    row = await page.api.request(
                        "GET",
                        f"{BASE}/lines/{line['id']}",
                        params={"referral_offset": offset},
                    )
                    if not dialog.value or not page.active():
                        return
                    if row["version"] != line["version"]:
                        dialog.close()
                        await page.show(line["id"])
                        return
                    draw(row["referral"]["people"], offset)
                except ApiError as exc:
                    if dialog.value:
                        dialog.close()
                        ui.notify(error_text(exc, page.on_error), type="negative")

            def draw(people, offset):
                host.clear()
                with host:
                    with ui.grid().classes(GRID):
                        for p in people:
                            person(p)
                    pager(total, offset, show)

            draw(info["people"], 0)
        if info.get("reason"):
            field(tr("route_reason"), info["reason"])


def mail_heading(message):
    card = message.get("physical_request")
    if not card:
        return message["subject"]
    if not card["available"]:
        return tr("mail_update")
    action = card.get("event_action")
    title = message["subject"]
    if action == "refer":
        title = tr(
            "mail_approval"
            if card["review"]
            else "mail_referred" if card["own"] else "route_heading"
        )
    elif action in ("approve", "reject", "cancel"):
        title = tr("mail_" + action)
    elif action == "review" and card["own"]:
        title = tr("mail_review")
    return title + " · #" + str(card["request_id"])


def mail_panel(message, format_time, open_item, active):
    card = message["physical_request"]
    if not card["available"]:
        with ui.row().classes(LINE + " rounded-lg p-3 bg-slate-50"):
            ui.icon("lock_outline", color="primary")
            ui.label(tr("mail_removed"))
        return

    grouped = card["affected_count"] > 1
    extension = card.get("extension_count", 0)

    async def follow():
        if active():
            target = card["id"]
            if extension or grouped:
                scope = "staff" if extension or card["review"] or not card["own"] else "mine"
                target = (card["request_id"], scope)
            await open_item(target, message["id"])

    if card["review"]:
        ui.label(tr("mail_decide"))
    elif card["event_action"] == "refer" and card["own"]:
        ui.label(tr("mail_wait"))
    elif not grouped and card["event_action"] in ("approve", "reject", "cancel"):
        ui.label(tr("mail_outcome"))
    elif card["event_action"] == "review":
        ui.label(tr("mail_started"))
    with ui.column().classes(BOX + " gap-3 p-3").props("data-request-card"):
        if grouped:
            with ui.row().classes(LINE + " bg-sky-50 rounded-lg p-3"):
                ui.icon("folder_copy", color="primary")
                ui.label(tr("ext_affected", count=card["affected_count"])).classes("font-bold")
                ui.space()
                ui.label(tr("group_mixed" if card["mixed_state"] else card["state"]))
        else:
            item_card(card)
        if card["complete"]:
            with ui.row().classes(LINE + " text-teal-800"):
                ui.icon("done_all")
                ui.label(tr("mail_reshelved"))
        with ui.grid().classes(GRID):
            field(tr("purpose"), card["purpose"] or tr("mail_varies"))
            field(tr("requester"), card["requester"])
            field(t("site"), card["site_name"] or tr("mail_varies"))
            if card["mixed_window"]:
                field(tr("window"), tr("mail_varies"))
            else:
                field(
                    tr("window"),
                    format_time(card["starts_at"]) + " – " + format_time(card["ends_at"]),
                    True,
                )
            if extension:
                field(tr("requested_extension"), format_time(card["extension_deadline"]), True)
            elif card["referral_count"]:
                names = " · ".join(v for v in (card["first"], card["second"]) if v)
                field(
                    tr("route_to"),
                    names or tr("route_all") + f" ({card['referral_count']})",
                )
            deadline = format_time(card["earliest_return"])
            if card["fixed_deadline"]:
                label = tr("due_at")
            elif card["approved_deadline"]:
                label = tr("approved_deadline")
            else:
                label = tr("return_at")
            if card["deadline_count"] > 1:
                label = tr("mail_dates", count=card["deadline_count"])
                deadline += " – " + format_time(card["latest_return"])
            field(label, deadline, True)
        with ui.row().classes(FOOT):
            ui.label(tr("heading") + " · #" + str(card["request_id"])).classes(MUTED)
            ui.button(
                tr("extension_review" if extension else "mail_group" if grouped
                   else "mail_review_item" if card["review"] else "mail_open"),
                icon="open_in_new",
                on_click=follow,
            ).props("unelevated no-caps data-request-link")
    with ui.row().classes("items-center gap-1 " + MUTED):
        ui.icon("verified_user")
        ui.label(tr("mail_access"))
