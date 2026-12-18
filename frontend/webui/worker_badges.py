"""Show the worker badge for one active person."""
from functools import partial

from nicegui import ui

from .api_client import ApiError
from .event_labels import event_label
from .i18n_catalogue import render_message
from .physical_scan_workbench import print_registered_label
from .physical_space_context import dialog_footer, dialog_title


ROW = "detail-action-row w-full items-center gap-2"
MUTED = "text-[13px] text-slate-600"
DIALOG = "w-full !max-w-[515px] rounded-xl p-5 gap-4"
CODE = "font-mono text-sm break-all"


def worker_badge(api, person, avatar, timestamp, error_message, *, can_view_history, current):
    path = f"/api/v1/users/{person['id']}/worker-badge"
    panel = ui.column().classes("w-full gap-3 mt-2").props("data-worker-badge")
    client = ui.context.client
    badge = {}
    busy = False

    def mounted():
        return not panel.is_deleted and current()

    def masked():
        return "W1-W-••••••••••••" + badge["suffix"]

    async def load():
        if not mounted():
            return
        try:
            result = await api.request("GET", path)
        except ApiError as exc:
            if mounted():
                panel.clear()
                with panel, ui.row().classes(ROW):
                    ui.label(error_message(exc)).props("role=alert")
                    ui.button(render_message("worker_badge.retry"), icon="refresh", on_click=load).props("flat no-caps")
            return
        if mounted():
            draw(result)

    async def perform(action, *, dialog=None, reason=None):
        nonlocal busy
        if busy or not mounted():
            return
        data = {} if action == "issue" else {"version": badge["version"]}
        if reason is not None:
            data["reason"] = reason.value.strip()
            if not data["reason"]:
                return
        busy = True
        try:
            result = await api.request("POST", path + "/" + action, json=data)
        except ApiError as exc:
            if not mounted():
                return
            code = exc.detail.get("code") if isinstance(exc.detail, dict) else None
            if code == "badge_changed":
                if dialog:
                    dialog.close()
                ui.notify(render_message("worker_badge.changed"), color="warning")
                await load()
            elif code == "badge_reason" and reason is not None:
                reason.error = render_message("worker_badge.invalid_reason")
            else:
                ui.notify(error_message(exc), color="negative")
            return
        finally:
            busy = False
        if not mounted():
            return
        if dialog:
            dialog.close()
        if action == "code":
            draw(badge, revealed=result["payload"])
        elif action == "print":
            draw(badge)
            version = badge["version"]

            async def print_current(dialog):
                if not mounted() or not dialog.value:
                    return
                try:
                    latest = await api.request("GET", path)
                except ApiError as exc:
                    if mounted() and dialog.value:
                        dialog.close()
                        ui.notify(error_message(exc), color="negative")
                    return
                if not mounted() or not dialog.value:
                    return
                dialog.close()
                if latest.get("version") != version:
                    draw(latest)
                    ui.notify(render_message("worker_badge.changed"), color="warning")
                    return
                await print_registered_label(result, render_message("worker_badge.title"), result["code"])

            with client.content:
                print_preview(result, print_current)
        else:
            draw(result, message=render_message("worker_badge.issued") if action == "issue" else render_message("worker_badge.replaced"))

    def confirm(replacing):
        if busy or not mounted():
            return
        draw(badge)
        icon = "sync" if replacing else "add_card"
        with client.content, ui.dialog() as dialog, ui.card().classes(DIALOG).props("data-badge-confirm"):
            title = render_message("worker_badge.replace") if replacing else render_message("worker_badge.issue")
            dialog_title(dialog, title, icon)
            with ui.row().classes(ROW + " bg-slate-50 border border-slate-200 rounded-lg p-3 flex-nowrap"):
                avatar(person, size="48px")
                with ui.column().classes("flex-1 min-w-0 gap-0"):
                    ui.label(person["name"]).classes("text-lg font-semibold break-words").props("dir=auto")
                    if person.get("email"):
                        ui.label(person["email"]).classes(MUTED + " break-all").props("dir=ltr")
                    if replacing:
                        ui.label(masked()).classes(CODE).props("dir=ltr")
            reason = None
            if replacing:
                with ui.row().classes(ROW + " !items-start flex-nowrap rounded-lg p-3 bg-amber-50 border border-amber-200 text-amber-950"):
                    ui.icon("warning_amber", size="22px")
                    with ui.column().classes("min-w-0 flex-1 gap-1"):
                        ui.label(render_message("worker_badge.warning")).classes("font-semibold")
                        ui.label(render_message("worker_badge.warning_detail"))
                reason = ui.textarea(
                    label=render_message("worker_badge.reason") + " *", placeholder=render_message("worker_badge.reason_example"),
                ).props("outlined stack-label required autofocus maxlength=500 rows=2 data-badge-reason").classes("w-full")
            else:
                ui.label(render_message("worker_badge.issue_hint"))

            async def submit():
                save.disable()
                cancel.disable()
                dialog.props("persistent")
                try:
                    await perform("replace" if replacing else "issue", dialog=dialog, reason=reason)
                finally:
                    if not dialog.is_deleted and dialog.value:
                        dialog.props(remove="persistent")
                        save.enable()
                        cancel.enable()

            with dialog_footer():
                cancel = ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat no-caps")
                if not replacing:
                    cancel.props("autofocus")
                save = ui.button(title, icon=icon, color="negative" if replacing else "primary",
                                 on_click=submit).props("no-caps data-badge-save")
                if replacing:
                    save.disable()

                    def validate():
                        reason.error = None
                        save.set_enabled(bool(reason.value.strip()) and not busy)

                    reason.on_value_change(validate)
        dialog.on("hide", dialog.delete)
        dialog.open()

    def draw(result, *, revealed=None, message=None):
        nonlocal badge
        badge = result
        panel.clear()
        with panel:
            if message:
                with ui.row().classes(ROW + " bg-teal-50 text-teal-800 p-3 rounded-lg").props("role=status"):
                    ui.icon("check_circle_outline", size="20px")
                    ui.label(message)
            with ui.column().classes("w-full gap-0 border border-slate-200 rounded-xl overflow-hidden"):
                with ui.row().classes(ROW + " bg-slate-50 p-3 sm:p-4 sm:gap-4 flex-nowrap"):
                    art = "wb-issued" if badge["issued"] else "wb-new"
                    ui.icon(f"svguse:/static/physical-spaces/worker-badges.svg#{art}|0 0 208 144").props("aria-hidden=true").classes(
                        "shrink-0 !w-[68px] !h-[48px] sm:!w-[120px] sm:!h-[84px]"
                    )
                    with ui.column().classes("flex-1 min-w-0 gap-1"):
                        with ui.row().classes(ROW):
                            ui.label(render_message("worker_badge.title")).classes("text-lg font-semibold")
                            if badge["issued"]:
                                ui.badge(render_message("worker_badge.active"), color="teal-1", text_color="teal-10")
                            else:
                                ui.badge(render_message("worker_badge.none"), color="blue-grey-1", text_color="blue-grey-9")
                        if badge["issued"]:
                            with ui.row().classes(ROW):
                                ui.label(revealed or masked()).props("dir=ltr data-badge-code").classes(CODE + " select-all")
                                if revealed:
                                    ui.button(render_message("worker_badge.hide"), icon="visibility_off",
                                              on_click=lambda: draw(badge)).props("flat dense no-caps data-badge-hide")
                                else:
                                    ui.button(render_message("worker_badge.show"), icon="visibility",
                                              on_click=partial(perform, "code")).props("flat dense no-caps data-badge-show")
                            if badge["issued_at"]:
                                ui.label(render_message("worker_badge.date", date=timestamp(badge["issued_at"]))).classes(MUTED)
                        else:
                            ui.label(render_message("worker_badge.none_hint")).classes(MUTED)
                with ui.row().classes(ROW + " p-3 border-t border-slate-200"):
                    if badge["issued"] and can_view_history:
                        def history():
                            if mounted() and not busy:
                                draw(badge)
                                with client.content:
                                    badge_history(api, path, person, timestamp, mounted, error_message)

                        ui.button(render_message("worker_badge.history"), icon="history", on_click=history).props(
                            "flat no-caps data-badge-history"
                        )
                    ui.space()
                    if badge["issued"]:
                        ui.button(render_message("worker_badge.replace"), icon="sync", on_click=partial(confirm, True)).props(
                            "outline no-caps data-badge-replace"
                        )
                        ui.button(render_message("worker_badge.print"), icon="print", on_click=partial(perform, "print")).props(
                            "no-caps data-badge-print"
                        )
                    else:
                        ui.button(render_message("worker_badge.issue"), icon="add_card", on_click=partial(confirm, False)).props(
                            "no-caps data-badge-issue"
                        )

    with panel:
        ui.skeleton(type="rect").classes("w-full h-32")
        ui.timer(0.01, load, once=True)


def print_preview(label, print_current):
    kind = render_message("worker_badge.title")
    with ui.dialog() as dialog, ui.card().classes(DIALOG).props("data-badge-preview"):
        dialog_title(dialog, render_message("worker_badge.print"), "print")
        with ui.column().classes("w-full bg-white text-slate-950 rounded-lg border border-dashed border-slate-400 p-4 gap-1"):
            with ui.row().classes(ROW + " flex-nowrap"):
                with ui.column().classes("min-w-0 grow gap-0"):
                    ui.label(kind)
                    ui.label(label["code"]).classes("text-lg font-semibold break-words").props("dir=auto")
                ui.image(label["qr"]).props("fit=contain").classes("w-24 h-24 shrink-0")
            ui.image(label["bars"]).props("fit=contain").classes("w-full h-14")
            ui.label(label["payload"]).classes(CODE + " w-full text-center !text-xs").props("dir=ltr data-badge-print-code")
        with ui.row().classes(ROW + " flex-nowrap " + MUTED):
            ui.icon("file_copy", size="18px")
            ui.label(render_message("worker_badge.print_hint", size="A4"))
        with dialog_footer():
            ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat no-caps")
            async def submit():
                send.disable()
                await print_current(dialog)

            send = ui.button(render_message("worker_badge.print_now"), icon="print",
                             on_click=submit).props("no-caps data-badge-send")
    dialog.on("hide", dialog.delete)
    dialog.open()


def badge_history(api, path, person, timestamp, mounted, error_message):
    size = 10
    page = 0

    async def show(offset=0):
        nonlocal page
        if not mounted() or not dialog.value:
            return
        prev.disable()
        following.disable()
        try:
            result = await api.request("GET", path + "/history", params={"offset": offset, "limit": size})
        except ApiError as exc:
            if dialog.value and mounted():
                items.clear()
                paging.set_visibility(False)
                with items:
                    ui.label(error_message(exc)).props("role=alert")
                    ui.button(render_message("worker_badge.retry"), icon="refresh",
                              on_click=partial(show, offset)).props("flat no-caps")
            return
        if not dialog.value or not mounted():
            return
        page = offset
        items.clear()
        with items:
            if not result["items"]:
                ui.label(render_message("worker_badge.no_history")).classes(MUTED)
            for event in result["items"]:
                with ui.row().classes(ROW + " flex-nowrap !items-start border-b border-slate-100 py-3"):
                    ui.icon("sync" if event["operation"] == "WORKER_BADGE_REPLACED" else "badge",
                            size="21px", color="primary").classes("rounded-lg p-2 bg-blue-50")
                    with ui.column().classes("gap-1 flex-1 min-w-0"):
                        ui.label(event_label(event["operation"])).classes("font-semibold")
                        with ui.row().classes("detail-action-row gap-1 " + MUTED):
                            if event["actor_name"]:
                                ui.label(event["actor_name"]).props("dir=auto").classes("break-words")
                                ui.label("·").props("aria-hidden=true")
                            ui.label(timestamp(event["occurred_at"]))
                        if event["reason"]:
                            ui.label(event["reason"]).classes("break-words").props("dir=auto")
        prev.set_enabled(page > 0)
        following.set_enabled(result["has_more"])
        paging.set_visibility(page > 0 or result["has_more"])

    with ui.dialog() as dialog, ui.card().classes(DIALOG).props("data-badge-events"):
        dialog_title(dialog, render_message("worker_badge.history"), "history")
        ui.label(person["name"]).classes("font-semibold").props("dir=auto")
        items = ui.column().classes("gap-0 w-full")
        with dialog_footer():
            with ui.row().classes("detail-action-row gap-1 me-auto") as paging:
                prev = ui.button(render_message("webui.select_user_details.button.previous_c3ab235e"),
                                 on_click=lambda: show(page - size)).props("flat no-caps")
                following = ui.button(render_message("webui.select_user_details.button.next_8ec4fd0d"),
                                      on_click=lambda: show(page + size)).props("flat no-caps")
            ui.button(render_message("worker_badge.close"), on_click=dialog.close).props("flat no-caps data-badge-close")
        paging.set_visibility(False)
        ui.timer(0.01, show, once=True)
    dialog.on("hide", dialog.delete)
    dialog.open()
