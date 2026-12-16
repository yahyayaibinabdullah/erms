"""Show the same server progress in the wizard and on the selected Site."""

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import strip_diagnostic_metadata
from .locale_services import current_locale_context
from .physical_space_messages import space_text as t


def pending(work):
    return bool(work and work["state"] in ("queued", "running"))


def _panel():
    with (
        ui.card()
        .props("flat bordered data-wizard-progress")
        .classes("w-full min-w-0 gap-3 rounded-xl border-blue-100 bg-blue-50 p-4")
    ):
        with ui.row().classes("detail-action-row w-full items-center gap-2"):
            ui.spinner(size="22px").props("aria-hidden=true")
            title = ui.label().classes("text-base font-semibold text-slate-800")
            ui.space()
            percent = ui.label().classes("font-bold text-primary tabular-nums").props("dir=ltr")
        bar = ui.linear_progress(value=0, show_value=False, size="8px").props("rounded").classes("w-full")
        bar.props["aria-label"] = strip_diagnostic_metadata(t("wizard_work"))
        if current_locale_context()[0].split("-")[0] == "ar":
            bar.props("reverse")
        with ui.column().classes("w-full gap-1").props("role=status aria-live=polite"):
            count = ui.label().classes("font-medium tabular-nums")
            ui.label(t("wizard_continue")).classes("text-sm text-slate-600")
            warning = ui.label().classes("text-sm text-amber-900 empty:hidden")

    def update(work, unavailable=False):
        done, total = work["processed"], work["total"]
        queued = work["state"] == "queued"
        level = work.get("level")
        title.set_text(
            t("wizard_queued")
            if queued
            else (
                t("wizard_processing", level=strip_diagnostic_metadata(t(level)))
                if level
                else t("wizard_work")
            )
        )
        count.set_text(t("wizard_processed", done=f"{done:,}", total=f"{total:,}"))
        bar.props("indeterminate" if queued else "indeterminate=false")
        bar.set_value(done / total)
        percent.set_text("" if queued else f"{done * 100 // total}%")
        warning.set_text(t("wizard_unavailable") if unavailable else "")

    return update


def show_operation(browser, node, work, dialog=None, dialog_host=None):
    host = browser.wizard_host
    host.clear()
    node["wizard"] = work
    busy = pending(work)
    for action in browser.wizard_controls:
        action.set_enabled(not busy)
    with host:
        if work["state"] == "failed":
            with (
                ui.card()
                .props("flat bordered data-wizard-failure")
                .classes("w-full gap-2 rounded-xl bg-red-50 border-red-200 p-4")
            ):
                with ui.row().classes("detail-action-row w-full items-center gap-2"):
                    ui.icon("error_outline", color="negative", size="22px")
                    ui.label(t("wizard_failure")).classes("font-semibold text-red-900")
                ui.label(t("wizard_error_" + work["error_code"])).classes("text-sm")
                if not node["has_children"]:
                    ui.button(t("wizard_retry"), icon="refresh", on_click=lambda: browser.wizard(node)).props(
                        "outline no-caps"
                    )
            return
        if not busy:
            return
        panel = _panel()
    panel(work)
    mirror = None
    if dialog_host is not None:
        with dialog_host:
            mirror = _panel()
        mirror(work)
    reading = False
    revision = browser.revision

    def attached():
        return browser.current(revision) and not host.is_deleted and browser.wizard_host is host

    async def poll():
        nonlocal reading, work
        if not attached():
            timer.deactivate()
            return
        if reading:
            return
        reading = True
        try:
            current = await browser.api.request(
                "GET", f"/api/v1/physical-spaces/sites/{node['id']}/wizard/status"
            )
        except ApiError as error:
            if not attached():
                return
            if error.status_code in (403, 404):
                timer.deactivate()
                if dialog and dialog.value:
                    dialog.close()
                await browser.refreshed()
            else:
                panel(work, True)
                if mirror and dialog.value:
                    mirror(work, True)
            return
        finally:
            reading = False
        if not attached() or not current:
            return
        work = current
        if pending(work):
            panel(work)
            if mirror and dialog.value:
                mirror(work)
            return
        timer.deactivate()
        if dialog and dialog.value:
            dialog.close()
        if work["state"] == "succeeded":
            ui.notify(t("spaces_created", number=work["total"]), color="positive")
            browser.expanded.add(node["id"])
        if browser.finder.query:
            await browser.details("properties", space_id=node["id"])
        else:
            await browser.refreshed(node["id"])

    with host:
        timer = ui.timer(2, poll)
