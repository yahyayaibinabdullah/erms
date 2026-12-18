"""Select request items and a recipient. Keep accepted choices across pages."""

import asyncio
from functools import partial

from nicegui import ui

from .api_client import ApiError
from .physical_request_views import (
    BASE,
    CARD,
    FOOT,
    LINE,
    PANEL,
    heading,
    identity,
    tr,
    warning,
)
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t


class Selection:
    """Keep changes local until the requester accepts them."""

    def __init__(self, picker):
        self.picker = picker
        self.pending = picker.selected.copy()
        self.revision = 0

    async def load(self, path, offset):
        kind, key, _ = path.split("/")
        result = await self.picker.lookup(
            limit=50,
            offset=offset,
            **{
                "classification_id" if kind == "classifications" else "parent_id": int(
                    key
                )
            },
        )
        return dict(
            items=result["items"],
            next_cursor=offset + 50 if result["has_more"] else None,
        )

    def toggle(self, item, render):
        if item["id"] in self.pending:
            del self.pending[item["id"]]
        else:
            if self.picker.single:
                self.pending.clear()
            self.pending[item["id"]] = item
        render()

    def option(self, item, render):
        checked = item["id"] in self.pending
        button = ui.button(
            icon="check_circle" if checked else "add_circle_outline",
            on_click=partial(self.toggle, item, render),
        ).props("round flat dense")
        button.props(
            f'data-choose-item={item["id"]} aria-pressed={str(checked).lower()}'
        )
        button.set_enabled(not item.get("blocked"))
        button.tooltip(tr(item.get("blocked") or ("remove" if checked else "add")))

    def footer(self, dialog, render):
        with ui.row().classes("w-full gap-1 max-h-24 overflow-auto"):
            for item in self.pending.values():
                with ui.row().classes(
                    "items-center gap-1 rounded-full bg-blue-50 px-2"
                ):
                    ui.label(
                        item["name"]
                        if self.picker.person
                        else item["aggregation_number"]
                    ).props("dir=auto" if self.picker.person else "dir=ltr").classes(
                        "text-primary text-xs font-semibold"
                    ).tooltip(
                        item.get("title") or item.get("email") or item["name"]
                    )
                    ui.button(
                        icon="close", on_click=partial(self.toggle, item, render)
                    ).props("flat dense round size=sm").tooltip(tr("remove"))

        def apply():
            if not self.picker.active():
                return
            self.picker.selected = self.pending
            self.picker.render()
            dialog.close()

        with ui.row().classes(FOOT):
            ui.button(tr("dismiss"), on_click=dialog.close).props("flat no-caps")
            ui.button(
                tr("use_selection") + " · " + str(len(self.pending)),
                icon="check",
                on_click=apply,
            ).props("unelevated no-caps data-apply-items").set_enabled(
                bool(self.pending)
            )

    async def open_results(self, show_all):
        person = self.picker.person
        with (
            ui.dialog() as dialog,
            ui.card().classes(CARD).props("data-request-results"),
        ):
            heading(
                dialog,
                tr("people_results" if person else "item_results"),
                "search",
                tr("new"),
            )
            with ui.row().classes("w-full items-center gap-2"):
                query = (
                    ui.input(
                        tr("people_hint" if person else "items_hint"),
                        value="" if show_all else self.picker.input.value,
                    )
                    .props("outlined dense clearable")
                    .classes("w-full sm:w-auto sm:flex-1 min-w-0")
                )
                if not person:
                    medium = (
                        ui.select(
                            {key: tr(key) for key in ("physical", "mixed")},
                            label=tr("all_media"),
                        )
                        .props("outlined dense clearable")
                        .classes("w-40")
                    )
                ui.button(tr("search"), icon="search", on_click=lambda: submit()).props(
                    "outline no-caps"
                )
            with ui.row().classes("w-full items-center justify-between"):
                only = ui.checkbox(
                    tr("eligible_only" if person else "requestable"),
                    value=show_all and not person,
                    on_change=lambda: submit(),
                )
                count = (
                    ui.label()
                    .classes("text-sm text-slate-600")
                    .props("aria-live=polite")
                )
            results = ui.column().classes(
                "w-full gap-0 border border-slate-200 rounded-lg overflow-auto min-h-16"
            )
            footer = ui.column().classes("w-full gap-2")
            applied = {}

            def render():
                for item, button in buttons:
                    selected = item["id"] in self.pending
                    button.props(f"aria-pressed={str(selected).lower()}")
                    button.icon = "check_circle" if selected else "add_circle_outline"
                footer.clear()
                with footer:
                    self.footer(dialog, render)

            def clear():
                query.value = ""
                if not person:
                    medium.value = None
                if only.value:
                    only.value = False
                    return
                return submit()

            async def submit():
                applied.clear()
                applied["q"] = query.value or ""
                if person:
                    applied["eligible_only"] = only.value
                else:
                    applied["include_unavailable"] = not only.value
                    if medium.value:
                        applied["medium"] = medium.value
                await fetch(0)

            def current(revision):
                return (
                    self.picker.active() and dialog.value and self.revision == revision
                )

            async def fetch(offset):
                self.revision += 1
                revision = self.revision
                count.text = ""
                results.clear()
                buttons.clear()
                with results:
                    ui.spinner().classes("self-center my-6")
                try:
                    page = await self.picker.lookup(**applied, limit=5, offset=offset)
                except ApiError as error:
                    if current(revision):
                        results.clear()
                        with results:
                            ui.label(
                                error_text(error, self.picker.page.on_error)
                            ).classes("text-negative p-3")
                    return
                if not current(revision):
                    return
                results.clear()
                count.text = tr("matches") + " · " + str(page["total"])
                with results:
                    if not page["items"]:
                        with ui.column().classes("w-full p-4 items-center gap-1"):
                            ui.label(tr("no_matches"))
                            ui.button(tr("clear_filters"), on_click=clear).props(
                                "flat no-caps"
                            )
                    for item in page["items"]:
                        with ui.row().classes(LINE + " p-3 border-b border-slate-100"):
                            identity(item, person)
                            if item.get("medium"):
                                ui.badge(
                                    tr(item["medium"]),
                                    color="blue-grey-1",
                                    text_color="blue-grey-9",
                                )
                            button = ui.button(
                                icon="add_circle_outline",
                                on_click=partial(self.toggle, item, render),
                            )
                            button.props(
                                f'round flat dense data-result={item["id"]}'
                            ).set_enabled(not item.get("blocked"))
                            buttons.append((item, button))
                    if offset or page["has_more"]:
                        with ui.row().classes(
                            "w-full items-center justify-end px-3 py-2 gap-3"
                        ):
                            ui.label(
                                f'{offset+1}–{offset+len(page["items"])} / {page["total"]}'
                            ).props("dir=ltr")
                            ui.button(
                                t("previous"), on_click=partial(fetch, offset - 5)
                            ).props("flat dense no-caps").set_enabled(offset > 0)
                            ui.button(
                                t("next"), on_click=partial(fetch, offset + 5)
                            ).props("flat dense no-caps").set_enabled(page["has_more"])
                render()

            buttons = []
            query.on("keydown.enter", submit)
            render()
        dialog.open()
        await submit()


class Picker:
    def __init__(self, page, active, kind, selected, *, single=True, items=None):
        self.page = page
        self.active = active
        self.kind = kind
        self.person = kind == "recipients"
        self.single = single
        self.items = items
        self.recipient = None
        if items is not None:
            items.recipient = self
        self.selected = {row["id"]: row for row in selected}
        self.revision = 0
        self.pending = None
        self.area = ui.column().classes("w-full gap-2").props("data-picker=" + kind)
        self.render()

    async def lookup(self, **params):
        if self.items and self.items.selected:
            params["aggregation_ids"] = list(self.items.selected)
        if not self.person:
            params.setdefault("include_unavailable", True)
        return await self.page.api.request(
            "GET", BASE + "/selectors/" + self.kind, params=params
        )

    def choose(self, item):
        if self.single:
            self.selected.clear()
        self.selected[item["id"]] = item
        self.render()

    def remove(self, key):
        self.selected.pop(key, None)
        self.render()
        self.input.run_method("focus")

    async def select_person(self, node):
        try:
            result = await self.lookup(selected=node["id"])
            if not self.active():
                return False
            if not result["items"]:
                ui.notify(tr("active_person"), type="warning")
                return False
            if result["items"][0].get("blocked"):
                ui.notify(tr("recipient_blocked"), type="warning")
                return False
            self.choose(result["items"][0])
            return True
        except ApiError as error:
            ui.notify(error_text(error, self.page.on_error), type="negative")
            return False

    async def browse(self):
        self.hide()
        if self.person:
            await self.page.organization(
                selection_mode="user", on_selection=self.select_person
            )
        else:
            await self.page.aggregations(
                None, active=self.active, request_picker=Selection(self)
            )

    async def results_dialog(self, show_all):
        self.hide()
        await Selection(self).open_results(show_all)

    def hide(self):
        self.revision += 1
        if self.pending:
            self.pending.cancel()
            self.pending = None
        if hasattr(self, "results") and not self.results._deleted:
            self.results.set_visibility(False)

    def render(self):
        self.hide()
        if self.recipient:
            # The old recipient matches refer to a different set of items.
            self.recipient.hide()
        self.area.clear()
        with self.area:
            browse = not self.person or "organization.browse" in self.page.privileges
            label = (
                "recipient"
                if self.person
                else "replacement" if self.single else "items"
            )
            with ui.row().classes(LINE):
                ui.label(tr(label) + " *").classes("font-bold")
                if self.person and self.page.user["id"] not in self.selected:
                    ui.space()
                    ui.button(
                        tr("myself"),
                        icon="person",
                        on_click=partial(self.choose, self.page.user),
                    ).props("flat dense no-caps data-myself")
            populated = self.person and bool(self.selected)
            if not populated:
                with ui.row().classes(LINE):
                    self.input = (
                        ui.input(
                            placeholder=tr(
                                "people_hint" if self.person else "items_hint"
                            )
                        )
                        .props(
                            'outlined dense clearable autocomplete=off aria-required=true aria-label="'
                            + tr(label)
                            + '"'
                        )
                        .classes("flex-1 min-w-0")
                    )
                    with self.input.add_slot("prepend"):
                        ui.icon(
                            "person" if self.person else "folder",
                            color="primary",
                            size="21px",
                        )
                    with self.input.add_slot("append"):
                        ui.button(icon="arrow_drop_down", on_click=self.toggle).props(
                            "flat dense round color=blue-grey"
                        ).tooltip(tr("search"))
                    self.input.on_value_change(self.schedule)
                    self.input.on("keydown.enter", self.search)
                    self.input.on("keydown.esc.stop", self.hide)
                    if browse:
                        ui.button(
                            tr("browse"), icon="account_tree", on_click=self.browse
                        ).props("outline no-caps data-browse")
                self.results = (
                    ui.column()
                    .classes(
                        "w-full gap-1 rounded-lg border border-slate-200 shadow-sm"
                    )
                    .props("aria-live=polite")
                )
                self.results.set_visibility(False)
                if browse:
                    ui.label(tr("org_help" if self.person else "tree_help")).classes(
                        "text-xs text-slate-600"
                    )
            if self.selected:
                with ui.column().classes("w-full gap-2 max-h-48 overflow-y-auto"):
                    for key, row in self.selected.items():
                        with (
                            ui.row()
                            .classes(LINE + " " + PANEL)
                            .props(f"data-choice={key}")
                        ):
                            identity(row, self.person)
                            if self.person and key == self.page.user["id"]:
                                ui.badge(
                                    tr("you"), color="blue-1", text_color="primary"
                                )
                            if self.person and browse:
                                ui.button(
                                    tr("change"),
                                    icon="account_tree",
                                    on_click=self.browse,
                                ).props("flat dense no-caps data-browse")
                            ui.button(
                                icon="close", on_click=partial(self.remove, key)
                            ).props("flat dense round data-remove").tooltip(
                                tr("remove_recipient" if self.person else "remove")
                            )

    def schedule(self, event):
        self.hide()
        if not (event.value or "").strip():
            return

        async def later():
            await asyncio.sleep(0.25)
            self.pending = None
            await self.search()

        self.pending = asyncio.create_task(later())

    async def toggle(self):
        if self.results.visible:
            self.hide()
        else:
            await self.search()

    async def search(self):
        if not self.active() or self.input._deleted:
            return
        self.hide()
        revision = self.revision
        query = self.input.value or ""
        self.results.clear()
        self.results.set_visibility(True)
        with self.results:
            ui.spinner(size="24px").classes("m-2")
        try:
            result = await self.lookup(q=query, offset=0, limit=3)
        except ApiError as error:
            if self.active() and revision == self.revision:
                self.results.clear()
                with self.results:
                    ui.label(error_text(error, self.page.on_error)).classes(
                        "text-negative p-3"
                    )
            return
        if not self.active() or revision != self.revision or self.input._deleted:
            return
        self.results.clear()
        with self.results:
            with ui.row().classes(
                LINE + " bg-slate-50 px-3 py-1 text-xs text-slate-600 font-semibold"
            ):
                ui.label(
                    tr("matches") + " · " + str(result["total"])
                    if result["items"]
                    else tr("no_matches")
                )
                ui.space()
                ui.button(icon="close", on_click=self.hide).props(
                    "round dense flat"
                ).tooltip(t("close"))
            if (
                not self.person
                and result["items"]
                and not result["has_more"]
                and all(
                    row.get("blocked") == "location_required" for row in result["items"]
                )
            ):
                warning(tr("no_available"))
            with ui.column().classes("w-full max-h-56 gap-0 overflow-auto"):
                for item in result["items"]:
                    used = item["id"] in self.selected
                    disabled = bool(item.get("blocked")) or used
                    with (
                        ui.item(
                            on_click=None if disabled else partial(self.choose, item)
                        )
                        .classes("w-full items-center gap-3 border-b border-slate-100")
                        .props(
                            f'data-match={item["id"]} aria-disabled={str(disabled).lower()}'
                        )
                    ):
                        identity(item, self.person)
                        if item.get("medium"):
                            ui.badge(
                                tr(item["medium"]),
                                color="blue-grey-1",
                                text_color="blue-grey-9",
                            )
                        ui.icon(
                            (
                                "block"
                                if item.get("blocked")
                                else "check_circle" if used else "add_circle_outline"
                            ),
                            color="blue-grey" if disabled else "primary",
                            size="21px",
                        )
            with ui.row().classes("w-full justify-end gap-2 px-2"):
                if query:
                    ui.button(
                        tr("all_people" if self.person else "show_available"),
                        on_click=partial(self.results_dialog, True),
                    ).props("flat dense no-caps")
                if result["items"]:
                    ui.button(
                        tr("all_matches"),
                        icon="search",
                        on_click=partial(self.results_dialog, False),
                    ).props("flat dense no-caps data-show-results")
