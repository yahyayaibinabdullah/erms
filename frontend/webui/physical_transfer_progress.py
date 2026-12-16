"""Show the user's Site transfers and download a completed file."""

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import strip_diagnostic_metadata
from .locale_services import current_locale_context, format_instant
from .physical_space_context import dialog_footer, dialog_title
from .physical_space_messages import SPACE_MESSAGE_KEYS, space_text as t
from .physical_space_progress import pending


def transfer_dialog(browser, work=None):
    from .physical_space_browser import BASE

    current = work["id"] if work else None
    offset = 0
    busy = False
    revision = browser.revision

    def active():
        return browser.current(revision) and not dialog.is_deleted and dialog.value

    def download(item):
        ui.download.from_url(f"/site-files/{item['id']}", f"site-{item['site_id']}.json", "application/json")
        if current:
            dialog.close()

    async def open_site(item):
        dialog.close()
        await browser.refreshed(item["site_id"], locate=True)

    def row(item):
        exporting = item["kind"] == "export"
        with ui.column().classes("w-full rounded-xl border border-slate-200 p-4 gap-2"):
            with ui.row().classes("detail-action-row w-full items-center gap-2"):
                ui.icon("download" if exporting else "file_upload", color="primary", size="22px")
                ui.label(t("transfer_" + item["kind"])).classes("font-semibold text-base")
                if item["code"]:
                    ui.label(item["code"]).props("dir=ltr").classes("font-mono break-all text-primary")
                ui.space()
                ui.label(browser.format_time(item["requested_at"])).classes("text-sm text-slate-600")
            if item.get("name") and item["name"] != item["code"]:
                ui.label(item["name"]).props("dir=auto").classes("font-semibold text-slate-800 break-words")
            if pending(item):
                total, done = item["total"], item["processed"]
                stage = (
                    "queued"
                    if item["state"] == "queued"
                    else "writing" if exporting else "saving" if total else "reading"
                )
                with ui.row().classes("detail-action-row w-full items-center gap-2"):
                    ui.spinner(size="18px")
                    ui.label(t("transfer_" + stage)).classes("font-medium")
                    if total:
                        ui.space()
                        ui.label(f"{done*100//total}%").classes("font-bold text-primary").props("dir=ltr")
                bar = ui.linear_progress(value=done / total if total else 0, show_value=False, size="8px")
                bar.props("rounded").classes("w-full")
                bar.props["aria-label"] = strip_diagnostic_metadata(t("transfer_" + stage))
                if not total:
                    bar.props("indeterminate")
                if current_locale_context()[0].split("-")[0] == "ar":
                    bar.props("reverse")
                if total:
                    ui.label(t("wizard_processed", done=f"{done:,}", total=f"{total:,}")).classes("text-sm")
            elif item["state"] == "failed":
                key = item["error_code"]
                ui.label(
                    t(key if key in SPACE_MESSAGE_KEYS and key.startswith("transfer_") else "transfer_failed")
                ).classes("text-negative")
            elif exporting:
                language, timezone = current_locale_context()
                deadline = format_instant(item["download_expires_at"], timezone, language, show_seconds=True)
                with ui.row().classes("detail-action-row w-full items-center gap-x-2 gap-y-1 text-sm"):
                    ui.icon("schedule", size="18px").classes("text-slate-500").props("aria-hidden=true")
                    ui.label(t("transfer_download_deadline")).classes("text-slate-600")
                    ui.label(deadline).classes("font-medium").props("data-transfer-deadline")
                    ui.label(timezone).classes("text-slate-500").props("dir=ltr")
                if item["downloadable"]:
                    ui.button(t("transfer_download"), icon="download", on_click=lambda: download(item)).props(
                        "unelevated no-caps"
                    )
                else:
                    ui.label(t("transfer_expired")).classes("text-sm")
            else:
                ui.label(t("transfer_created")).classes("text-sm")
                ui.button(t("open_details"), icon="open_in_new", on_click=lambda: open_site(item)).props(
                    "outline no-caps"
                )

    async def poll(start=None):
        nonlocal offset, busy
        if not active():
            timer.deactivate()
            return
        if busy:
            return
        busy = True
        target = offset if start is None else start
        try:
            data = await browser.api.request(
                "GET",
                BASE + "/transfers",
                params={"operation_id": current} if current else {"offset": target, "limit": 10},
            )
            if not active():
                return
            offset = target
            items = data["items"]
            if current and items and items[0]["kind"] == "import" and items[0]["state"] == "succeeded":
                timer.deactivate()
                await open_site(items[0])
                return
            warning.text = ""
            body.clear()
            with body:
                if not items:
                    ui.label(t("transfer_empty")).classes("text-slate-600")
                for item in items:
                    row(item)
            running = any(pending(i) for i in items)
            info.set_visibility(running)
            close.set_text(t("wizard_background" if running else "close"))
            previous.set_visibility(offset > 0)
            following.set_visibility(data["more"])
            timer.active = running
        except ApiError as exc:
            if not active():
                return
            if exc.status_code in (403, 404):
                timer.deactivate()
                body.clear()
                warning.text = t("transfer_unavailable")
            else:
                warning.text = t("wizard_unavailable")
                timer.activate()
        finally:
            busy = False

    with (
        browser.host,
        ui.dialog() as dialog,
        ui.card().props("data-transfer-progress").classes("w-[640px] max-w-full gap-4"),
    ):
        dialog_title(dialog, t("transfer_list"), "swap_vert")
        body = ui.column().classes("w-full gap-3").props("role=status")
        with body:
            if work:
                row(work)
            else:
                ui.spinner(size="24px")
        info = ui.label(t("transfer_continue")).classes("text-sm text-slate-600")
        info.set_visibility(pending(work))
        warning = ui.label().classes("text-amber-900 empty:hidden")
        with dialog_footer():
            previous = ui.button(t("previous"), on_click=lambda: poll(max(0, offset - 10))).props(
                "flat no-caps"
            )
            following = ui.button(t("next"), on_click=lambda: poll(offset + 10)).props("flat no-caps")
            previous.set_visibility(False)
            following.set_visibility(False)
            ui.space()
            close = ui.button(
                t("wizard_background" if pending(work) else "close"), on_click=dialog.close
            ).props("outline no-caps")
        timer = ui.timer(1.5, poll, immediate=not current)
    dialog.on("hide", timer.cancel)
    dialog.open()
