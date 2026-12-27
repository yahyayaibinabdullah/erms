"""Choose physical spaces for a location condition without changing storage."""
from functools import partial

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .physical_location_views import action_row
from .physical_space_levels import level_icon
from .physical_space_messages import space_text as t

BASE = "/api/v1/physical-spaces"
PAGE_SIZE = 6
MAX_SELECTION = 100


def render_space_condition(api, node, changed, error_message, active):
    """Keep only the IDs or explicit states in the editable search."""
    multiple = node["operator"] in {"in", "not_in"}
    hierarchy = node["operator"] in {"within", "not_within"}
    states = {} if hierarchy else {-2: t("missing")}
    if not hierarchy and node["field"] == "effective_current_location":
        states.update({-3: t("outside"), "Awaiting box placement": t("awaiting_placement")})
    value = node.get("value")
    values = (value or []) if multiple else ([] if value in (None, "") else [value])
    selected = {key: states.get(key, t("unknown")) for key in values}
    host = action_row().props("data-search-space").classes("items-center grow min-w-48 max-w-full gap-1")

    def current():
        return not host.is_deleted and active()

    def apply(selection):
        if not current():
            return
        selected.clear()
        selected.update(selection)
        node["value"] = list(selected) if multiple else next(iter(selected), None)
        paint()
        changed()

    async def browse():
        await _browse(api, dict(selected), states, multiple, hierarchy, apply, current, error_message)

    def paint():
        host.clear()
        with host:
            with ui.button(on_click=browse).props("outline no-caps data-browse-spaces").classes(
                "min-w-0 grow px-2"
            ) as button:
                ui.icon("account_tree", size="20px").classes("mx-1")
                if selected:
                    key = next(iter(selected))
                    address = ui.label(selected[key]).classes("break-all")
                    if key not in states:
                        address.props("dir=ltr").classes("font-mono")
                    if len(selected) > 1:
                        ui.badge(f"+{len(selected) - 1}").props("dir=ltr").classes("mx-1")
                    button.tooltip(t("browse_locations"))
                else:
                    ui.label(t("browse_locations"))
            if selected:
                clear = ui.button(icon="cancel", on_click=lambda: apply({})).props("flat dense round data-clear-space")
                clear.props["aria-label"] = strip_diagnostic_metadata(t("req_group_clear"))
                clear.tooltip(t("req_group_clear"))

    async def restore():
        # Resolve the full list in one request. Never reuse labels from a saved definition.
        try:
            result = await api.request("GET", BASE + "/addresses", params={"space_id": ids})
        except ApiError as error:
            if current():
                ui.notify(error_message(error), color="negative")
            return
        if current() and list(selected) == list(values):
            selected.update({row["id"]: row["address"] for row in result["items"] if row["id"] in selected})
            paint()

    paint()
    ids = [key for key in selected if type(key) is int and key > 0]
    if ids:
        ui.timer(0.01, restore, once=True)


async def _browse(api, draft, states, multiple, hierarchy, apply, current, error_message):
    """Keep a page and submitted search for each step in the hierarchy."""
    history = []
    revision = 0

    def finish():
        if not dialog.is_deleted and dialog.value:
            dialog.close()
            apply(draft)

    def choose(key, text):
        if not multiple:
            draft.clear()
            draft[key] = text
            finish()
            return
        if key in draft:
            del draft[key]
        elif len(draft) < MAX_SELECTION:
            draft[key] = text
        paint_selection()

    def paint_selection():
        if not multiple:
            return
        for key, button in choices.items():
            button.set_icon("check_box" if key in draft else "check_box_outline_blank")
            button.props["aria-pressed"] = "true" if key in draft else "false"
            button.set_enabled(key in draft or len(draft) < MAX_SELECTION)
        count.set_text(f"{len(draft)} / {MAX_SELECTION}")
        selected_rows.clear()
        with selected_rows:
            for key, text in draft.items():
                chip = ui.button(text, icon="close", on_click=partial(choose, key, text)).props(
                    "outline dense no-caps").classes("max-w-full break-all")
                if key not in states:
                    chip.props("dir=ltr")

    def option(key, text, icon, name=None, *, branch=False):
        def descend():
            return load(parent=key, address=text)

        with action_row().classes("w-full items-center gap-1 flex-nowrap"):
            action = descend if branch else partial(choose, key, text)
            with ui.button(on_click=action).props("flat no-caps data-space-option").classes(
                    "min-w-0 flex-1 px-2 py-2") as entry:
                entry.props["aria-label"] = strip_diagnostic_metadata((name + " · " if name else "") + text)
                with action_row().classes("w-full items-center text-start gap-2 flex-nowrap"):
                    ui.icon(icon, size="24px").props("aria-hidden=true")
                    with ui.column().classes("min-w-0 grow items-start gap-0"):
                        if name:
                            ui.label(name).props("dir=auto").classes("font-semibold break-words")
                            ui.label(text).props("dir=ltr").classes("text-sm font-mono break-all text-slate-600")
                        else:
                            ui.label(text)
                    if branch:
                        ui.icon("chevron_right").classes("rtl:-scale-x-100")
            if branch and not hierarchy:
                return
            if multiple:
                button = ui.button(icon="check_box_outline_blank", on_click=action).props("flat round dense")
                button.props["aria-label"] = strip_diagnostic_metadata(t("loc_select") + " · " + text)
                choices[key] = button
            elif branch:
                ui.button(t("loc_select"), on_click=partial(choose, key, text)).props("outline no-caps data-select-branch")

    async def load(parent=None, address="", term="", offset=0, *, back=False):
        nonlocal revision
        revision += 1
        token = revision
        params = {"limit": PAGE_SIZE, "offset": offset}
        if term:
            params.update(q=term, spaces_only=True)
        elif parent is not None:
            params["parent_id"] = parent
        loading.set_visibility(True)
        feedback.set_text("")
        try:
            data = await api.request("GET", BASE + ("/find" if term else "/nodes"), params=params)
        except ApiError as error:
            if valid(token):
                loading.set_visibility(False)
                feedback.set_text(error_message(error))
            return
        if not valid(token):
            return
        loading.set_visibility(False)
        if back:
            history.pop()
        if history and history[-1][0] == parent:
            history.pop()
        elif parent is None:
            history.clear()
        history.append((parent, address, term, offset))
        choices.clear()
        results.clear()
        with results:
            with action_row().classes("w-full items-center gap-2"):
                if len(history) > 1:
                    ui.button(t("loc_back"), icon="arrow_back", on_click=go_back).props("flat dense no-caps")
                if address:
                    ui.label(address).props("dir=ltr").classes("font-mono break-all")
                else:
                    ui.label(t("loc_results" if term else "sites")).classes("font-semibold")
                ui.space()
                if term:
                    ui.button(t("browse_locations"), icon="account_tree", on_click=reset).props("flat dense no-caps")
            for row in data["items"]:
                terminal = row["is_terminal"] if term else row["space_type"] == row["levels"][-1]
                option(row["id"], row["address" if term else "full_address"],
                       level_icon(row["space_type"]), row["name"], branch=not terminal)
            if not data["items"]:
                ui.label(t("no_locations")).props("role=status")
            if offset or data["has_more"]:
                with action_row().classes("w-full items-center justify-between gap-1"):
                    ui.button(t("previous"), on_click=partial(load, parent, address, term, offset - PAGE_SIZE)
                              ).props("flat dense no-caps").set_enabled(offset > 0)
                    ui.label(f"{offset + 1}–{offset + len(data['items'])}").props("dir=ltr")
                    ui.button(t("next"), on_click=partial(load, parent, address, term, offset + PAGE_SIZE)
                              ).props("flat dense no-caps").set_enabled(data["has_more"])
            if states and parent is None and not term:
                with ui.expansion(t("other_locations")).classes("w-full"):
                    for key, label in states.items():
                        option(key, label, "inventory_2" if key == "Awaiting box placement" else "location_off")
        paint_selection()

    def valid(token):
        return current() and token == revision and not dialog.is_deleted and dialog.value

    async def go_back():
        previous = history[-2]
        query.set_value(previous[2])
        await load(*previous, back=True)

    async def reset():
        query.set_value("")
        await load()

    async def search():
        await load(term=(query.value or "").strip())

    choices = {}
    with ui.dialog() as dialog, ui.card().props("data-space-search-dialog").classes(
            "w-[640px] max-w-full gap-2 p-4"):
        with action_row().classes("w-full items-center gap-2"):
            ui.icon("account_tree", size="24px", color="primary")
            ui.label(t("choose_location")).classes("text-lg font-semibold")
            ui.space()
            close = ui.button(icon="close", on_click=dialog.close).props("flat round dense data-cancel-spaces")
            close.props["aria-label"] = strip_diagnostic_metadata(t("close"))
        with action_row().classes("w-full items-center gap-2"):
            query = ui.input(t("search_space_address")).props(
                'outlined dense clearable autofocus autocomplete=off input-style="unicode-bidi:plaintext"'
            ).classes("min-w-40 grow")
            query.on("keydown.enter", search)
            ui.button(t("find_location"), icon="search", on_click=search).props("no-caps")
        loading = ui.linear_progress(show_value=False).props("indeterminate")
        feedback = ui.label().props("role=alert").classes("text-negative empty:hidden")
        results = ui.column().classes("w-full min-h-0 flex-1 overflow-auto gap-1")
        if multiple:
            with ui.expansion(render_message("advanced_search.space.selection"), icon="checklist").classes("w-full"):
                selected_rows = action_row().classes("w-full gap-1 max-h-32 overflow-auto")
            with action_row().classes("w-full items-center justify-between"):
                count = ui.label().props("dir=ltr role=status")
                ui.button(t("loc_select"), icon="check", on_click=finish).props("no-caps data-apply-spaces")
            paint_selection()
    dialog.on("hide", dialog.delete)
    dialog.open()
    await load()
