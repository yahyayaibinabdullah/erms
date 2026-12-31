"""Search from either tab in the Physical spaces workspace."""
from functools import partial

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .physical_space_levels import level_icon
from .physical_space_messages import space_text as t


class SpaceFinder:
    def __init__(self, browser):
        self.browser = browser
        self.query = ""
        self.page = 0
        self.input = None

    def controls(self):
        with ui.column().props("data-space-finder").classes("w-full min-w-0 gap-1 border-b border-slate-200 px-4 py-3") as self.bar:
            with ui.row().classes("detail-action-row w-full items-center gap-2"):
                self.input = ui.input(t("finder_title"), value=self.query).props(
                    'outlined dense autofocus autocomplete=off input-style="unicode-bidi:plaintext"'
                ).classes("grow min-w-0")
                self.input.props["placeholder"] = strip_diagnostic_metadata(t("finder_placeholder"))
                with self.input.add_slot("prepend"):
                    ui.icon("qr_code_scanner", color="primary").props("aria-hidden=true")
                self.input.on("keydown.enter", lambda event: self.submit(event.args), js_handler="""
                    event => {
                        if (event.isComposing || event.repeat) return;
                        event.preventDefault();
                        const value = event.target.value;
                        event.target.select();
                        emit(value);
                    }""")
                ui.button(t("find_location"), icon="search", on_click=lambda: self.submit(self.input.value)).props("outline no-caps")
            hint = ui.label(t("finder_hint")).classes("text-xs text-slate-600")
            self.input.props["aria-describedby"] = f"c{hint.id}"

    def reset(self):
        self.query = ""
        self.page = 0
        if self.input is not None and not self.input.is_deleted:
            self.input.set_value("")

    async def clear(self):
        if self.browser.workspace_view == "boxes":
            await self.browser.directory()
        else:
            await self.browser.back()

    async def submit(self, value):
        term = (value or "").strip()
        if term:
            await self.results(term, 0, open_exact=True)
        elif self.query or (self.browser.tab == "boxes" and self.browser.box_query):
            await self.clear()

    async def resume(self):
        if self.input is not None and not self.input.is_deleted:
            self.input.set_value(self.query)
        await self.results(self.query, self.page)

    async def results(self, query, page, *, open_exact=False):
        browser = self.browser
        browser.revision += 1
        revision = browser.revision
        self.query, self.page = query, page
        browser.tab = "find"
        browser.workspace(browser.workspace_view)
        browser.save_view()
        with browser.body, ui.column().props("data-finder-results").classes("w-full min-w-0 gap-3 p-4") as pane:
            with ui.row().classes("detail-action-row w-full items-center justify-between gap-2"):
                with ui.row().classes("detail-action-row items-center gap-2"):
                    ui.label(t("finder_results")).classes("text-lg font-semibold").props("role=heading aria-level=2")
                    count = ui.badge().props("outline color=primary").classes("tabular-nums")
                    count.set_visibility(False)
                ui.button(t("finder_clear"), on_click=self.clear).props("flat dense no-caps")
            loading = ui.label(render_message("webui.execute_search.text.searching_ec84eae6")).props("role=status")
        try:
            data = await browser.api.request("GET", "/api/v1/physical-spaces/find",
                                            params={"q": query, "offset": page * 50, "limit": 50})
        except ApiError as error:
            if browser.current(revision):
                loading.set_text(t("scan_unavailable") if error.status_code == 404 else browser.error_text(error))
            return
        if not browser.current(revision):
            return
        if page and not data["items"]:
            await self.results(query, max(0, (data["total"] - 1) // 50))
            return
        loading.delete()
        count.set_text(str(data["total"]))
        count.set_visibility(True)
        with pane:
            if data["items"]:
                with ui.column().classes("w-full min-w-0 gap-0 divide-y divide-slate-200 rounded-lg border border-slate-200"):
                    for row in data["items"]:
                        self.result_row(row, revision)
            else:
                ui.label(t("finder_empty")).props("role=status").classes("py-3 text-slate-600")
            browser.pager(page, data["has_more"], partial(self.results, query))
        if open_exact and data["direct"]:
            await self.open_item(data["direct"], revision)

    def result_row(self, row, revision):
        box = row["kind"] == "box"
        icon = "inventory_2" if box else level_icon(row["space_type"])
        context = (row["context_name"] or t("awaiting_placement")) if box else " · ".join(
            part for part in (t(row["space_type"]), row["context_name"]) if part)
        with ui.button(on_click=partial(self.open_item, row, revision)).props(
                "flat no-caps color=primary data-finder-row").classes("w-full px-3 py-2"):
            with ui.row().classes("detail-action-row w-full items-center gap-3 text-start"):
                ui.icon(icon, size="24px").props("aria-hidden=true")
                with ui.column().classes("min-w-0 grow items-start gap-0"):
                    ui.label(row["name"]).props("dir=ltr" if box else "dir=auto").classes("font-semibold break-words")
                    ui.label(context).classes("text-sm font-normal text-slate-600 break-words")
                if row["address"]:
                    ui.label(row["address"]).props("dir=ltr").classes("max-w-full font-mono text-sm break-all")
                ui.icon("chevron_right", size="18px").classes("rtl:-scale-x-100").props("aria-hidden=true")

    async def open_item(self, row, revision):
        browser = self.browser
        if not browser.current(revision):
            return
        if row["kind"] == "box":
            browser.workspace_view = "boxes"
            browser.workspace_tabs.value = "boxes"
            browser.save_view()
            await browser.box_details(None, row["id"], revision)
        else:
            await browser.details("properties", space_id=row["id"])
