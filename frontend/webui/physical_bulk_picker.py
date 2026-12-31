"""Select one space for a bulk operation. Keep the draft local until the user accepts it."""

import asyncio
from functools import partial

from nicegui import ui

from . import physical_location_views as view
from .remote_select import RemoteSelect
from .api_client import ApiError
from .i18n_catalogue import strip_diagnostic_metadata
from .physical_space_levels import LEVELS, show_level_icons
from .physical_space_messages import space_text as t

OPTIONS = "/api/v1/physical-spaces/placement-options"
SEARCH_SIZE = 5
BRANCH_SIZE = 6
SLOT_SIZE = 12


def heading(dialog, title, *, side=None, subtitle=None, artwork=None):
    with view.action_row().classes(
        "w-full items-center flex-nowrap gap-3 border-b border-slate-200 bg-gradient-to-r "
        "from-blue-50 to-slate-50 px-4 py-2 shrink-0"
    ):

        def illustration(symbol):
            ui.icon(
                f"svguse:/static/physical-spaces/movement.svg#{symbol}|0 0 94 84", size="clamp(36px,7vw,56px)"
            ).props("aria-hidden=true data-bulk-art")

        with view.action_row().classes("items-center gap-0 flex-nowrap shrink-0"):
            if artwork:
                from .physical_holdings import picture

                picture(artwork, "60px")
            elif not side:
                with view.action_row().classes("items-center gap-0 flex-nowrap max-sm:hidden"):
                    illustration("from")
                    ui.icon("arrow_forward", size="18px", color="primary").classes("rtl:-scale-x-100")
            if not artwork:
                illustration(side or "to")
        with ui.column().classes("min-w-0 grow gap-0"):
            ui.label(title).classes("font-bold text-lg sm:text-xl").props("role=heading aria-level=2")
            if subtitle:
                ui.label(subtitle).props("dir=auto").classes("text-sm text-slate-600 break-words")
        close = ui.button(icon="close", on_click=dialog.close).props("flat round dense")
        close.props["aria-label"] = strip_diagnostic_metadata(t("close"))
        return close


def choices(options, value, change, *, compact=False):
    """Keep the options visible and identify the current choice."""
    with ui.grid(columns=len(options)).classes(
        "gap-1 p-0.5 rounded-lg "
        + ("max-w-full" if compact else "w-full bg-slate-50 border border-slate-200")
    ):
        for key, caption, icon in options:
            selected = key == value
            style = "bg-blue-50 text-primary" if compact else "border border-primary bg-white text-primary"
            with (
                ui.button(on_click=partial(change, key), color=None)
                .props(f"flat no-caps dense aria-pressed={str(selected).lower()} data-bulk-option={key}")
                .classes("rounded-md text-[13px] px-2 " + (style if selected else "text-slate-600"))
            ):
                with view.action_row().classes("items-center justify-center flex-nowrap gap-1.5"):
                    ui.icon(icon, size="17px").classes("max-sm:hidden")
                    ui.label(t(caption)).classes("font-semibold leading-tight")


def picker_params(applied, parent, page):
    if applied is not None:
        return dict(applied, limit=SEARCH_SIZE, offset=page * SEARCH_SIZE)
    size = SLOT_SIZE if parent and parent.get("child_type") == "slot" else BRANCH_SIZE
    params = dict(browse=True, offset=page * size, limit=size)
    if parent:
        params["parent_id"] = parent["id"]
    return params


def pages_bar(page, more, load):
    """The placement API supplies a look-ahead flag, not an exact total."""
    if not (page or more):
        return
    with view.action_row().classes("items-center gap-1"):
        for step, label, icon in (
            (-1, "previous", "chevron_left"),
            (0, "page", ""),
            (1, "next", "chevron_right"),
        ):
            if step:
                btn = ui.button(icon=icon, on_click=partial(load, page + step)).props("flat dense round")
                btn.props["aria-label"] = strip_diagnostic_metadata(t(label))
                btn.props(f"data-bulk-{label}").classes("rtl:-scale-x-100")
                btn.set_enabled(page > 0 if step < 0 else more)
            else:
                for index in range(max(page - 1, 0), page + 1 + int(more)):
                    num = ui.button(str(index + 1), on_click=partial(load, index)).classes(
                        "min-w-8 rounded-md"
                    )
                    num.props("dense " + ("unelevated aria-current=page" if page == index else "flat"))
                    num.props["aria-label"] = strip_diagnostic_metadata(t("page", number=str(index + 1)))


BULK = "/api/v1/physical-spaces/bulk"


def selector_error(browser, error):
    if error.status_code == 504:
        return t("bulk_timeout")
    return browser.error_text(error)


def filter_field(browser, kind, value=None, code=None):
    """Use the shared bounded selector. A filter does not run the search."""
    field = (
        RemoteSelect(
            {value: code} if value else {},
            label=t("site" if kind == "site" else "bulk_level"),
            value=value,
            with_input=True,
            clearable=True,
        )
        .props("outlined dense options-dense behavior=menu input-debounce=0")
        .classes("w-full min-w-0")
    )
    if kind == "site":
        field.props('input-style="direction:ltr"')

    async def fetch(**params):
        return await browser.api.request("GET", BULK + "/filters", params=dict(kind=kind, **params))

    async def selected(key):
        # The form already has the code for this Site. A different ID needs its own label.
        if kind == "site" and key == value and code:
            return {"id": key, "code": code}
        rows = (await fetch(selected_id=key))["items"]
        return rows[0] if rows else {"id": key, "code": ""}

    browser.bind_selector(
        field,
        "bulk-" + kind,
        ("code", "name"),
        ("code",) if kind == "site" else ("name",),
        page_loader=lambda q: fetch(q=q),
        selected_loader=selected,
        active=lambda: not field.is_deleted and browser.active(),
    )
    return field


def space_query(text, kind, ceiling, site):
    values = {"q": (text or "").strip(), "kind": kind, "ceiling_id": ceiling}
    if not any(values.values()):
        return {}
    return {k: v for k, v in dict(values, site_id=site).items() if v}


def unavailable(row, source, loose=False, boxed=False):
    if source:
        return False
    if not row["is_terminal"]:
        return not row["active"]
    return (
        not row["active"]
        or (row["available"] is not None and row["available"] <= 0)
        or (loose and (row["space_type"] == "slot" or row["box_usage"] == "required"))
        or (boxed and row["box_usage"] == "not_used")
    )


async def pick_space(
    browser,
    active,
    label,
    site_id,
    selected,
    *,
    source=False,
    terminal=False,
    site_code="",
    loose=False,
    boxed=False,
    carrier=None,
    taken=None,
    branch=None,
    branch_source=None,
    carriers=(),
):
    """Keep navigation, selection and submitted search criteria independent."""
    path = []
    applied = {}
    submitted_labels = []
    searching = False
    sequence = 0
    pending = None
    result = None
    page = search_page = 0

    def valid(token):
        return token == sequence and dialog.value and not dialog.is_deleted and active()

    taken = taken or {}

    def restriction(row):
        if row["space_type"] == "slot" and row["id"] in taken:
            return "mo_slot_chosen"
        if (
            branch
            and row["is_terminal"]
            and not (
                row["id"] == branch["id"]
                or (
                    row["site_id"] == branch["site_id"] and row["address"].startswith(branch["address"] + "/")
                )
            )
        ):
            return "mo_slot_other"
        if row["space_type"] == "slot" and (
            len(carriers) > 1 or ((carrier or branch_source) and row.get("available") is None)
        ):
            return "ineligible"
        return "ineligible" if unavailable(row, source, loose, boxed) else None

    def blocked(row):
        return bool(restriction(row))

    def stage(row):
        nonlocal selected
        if not blocked(row):
            selected = row
            paint()

    async def descend(row):
        nonlocal selected
        if row["is_terminal"]:
            stage(row)
            return
        path.append((row, page))
        if not terminal:
            selected = None if blocked(row) else row
        await load()

    async def up(depth):
        nonlocal selected
        index = path[depth][1] if depth < len(path) else 0
        del path[depth:]
        if not source and not terminal:
            selected = path[-1][0] if path and not blocked(path[-1][0]) else None
        await load(index)

    async def switch(mode):
        nonlocal searching
        if (mode == "search") == searching:
            return
        searching = mode == "search"
        tabs.clear()
        with tabs:
            tab_controls()
        filters.set_visibility(searching)
        subtitle.set_text(search_hint if searching else browse_hint)
        await load(search_page if searching else 0)

    def tab_controls():
        choices(
            [("browse", "browse_locations", "account_tree"), ("search", "find_location", "search")],
            "search" if searching else "browse",
            switch,
        )

    def criteria():
        return space_query(query.value, kind.value, security.value, site.value)

    def update_search():
        submit.set_enabled(pending is None and bool(criteria()))
        count = int(bool(kind.value)) + int(bool(security.value))
        filter_count.set_text(str(count))
        filter_count.set_visibility(count > 0)

    def expand_filters():
        # Keep the four controls mounted. An edit does not replace the submitted criteria.
        extra.set_visibility(not extra.visible)
        toggle.props(f"aria-expanded={str(extra.visible).lower()}")
        chevron.props("name=expand_less" if extra.visible else "name=expand_more")

    def reset_options():
        kind.set_value(None)
        security.set_value(None)
        update_search()

    def cancel_search():
        nonlocal pending
        if pending is not None:
            pending.cancel()
            pending = None

    async def search():
        if pending is not None or not criteria():
            return
        applied.clear()
        applied.update(criteria())
        submitted_labels[:] = [
            site.options.get(site.value),
            applied.get("q"),
            kind.options.get(kind.value),
            security.options.get(security.value),
        ]
        await load()

    async def clear():
        query.set_value("")
        site.set_options({site_id: site_code} if site_id else {}, value=site_id)
        kind.set_value(None)
        security.set_value(None)
        applied.clear()
        submitted_labels.clear()
        await load()

    async def locate(row):
        """Open a search hit in the hierarchy. Read only its authorized parent."""
        nonlocal selected
        path.clear()
        if (not terminal or row["is_terminal"]) and not blocked(row):
            selected = row
        if not row["is_terminal"]:
            path.append((row, 0))
        elif row["parent_id"]:
            path.append(({"id": row["parent_id"]}, 0))
        await switch("browse")

    async def browse_site():
        path.clear()
        if site.value:
            path.append(({"id": site.value}, 0))
        await switch("browse")

    def context_action():
        if terminal:
            return
        parent = path[-1][0]
        if selected and parent["id"] == selected["id"]:
            ui.badge(t("bulk_selected"), color="teal-1", text_color="teal-10")
        else:
            ui.button(t("loc_select"), on_click=partial(stage, parent)).props(view.OUTLINE).set_enabled(
                not blocked(parent)
            )

    def paint():
        if result is None:
            return
        rows = result["items"]
        for part in (context, listing, pages, preview):
            part.clear()
        with context:
            if searching and applied:
                with view.action_row().classes("w-full justify-between items-center"):
                    ui.label(" · ".join(filter(None, [t("finder_results"), *submitted_labels]))).classes(
                        "font-semibold min-w-0 flex-1 break-all"
                    )
                    ui.button(t("finder_clear"), on_click=clear).props(view.FLAT)
            elif not searching:
                if path:
                    view.hero(path[-1][0], [n for n, _ in path], up, action=context_action)
                ui.label(t("contents" if path else "sites")).classes("font-semibold")
        if searching:
            height = "h-[310px]"
        elif len(rows) <= 2:
            height = "h-[135px] max-sm:h-[210px]"
        else:
            height = "h-[280px]"
        scroll.classes(remove="h-[310px] h-[280px] h-[135px] max-sm:h-[210px]", add=height)
        with listing:
            if searching and not rows:
                with (
                    ui.column()
                    .classes("items-center w-full gap-2 py-4 text-center")
                    .props("role=status data-bulk-empty")
                ):
                    view.picture("shelf" if applied else "bay", "92px", occupied=not applied)
                    ui.label(
                        t(
                            ("no_locations" if source else "bulk_no_destinations")
                            if applied
                            else "bulk_find_space"
                        )
                    ).classes("font-bold")
                    if not applied:
                        ui.label(t("mo_space_hint")).classes(view.MUTED)
                    ui.button(t("bulk_browse_site"), icon="account_tree", on_click=browse_site).props(
                        view.FLAT
                    )
            elif not rows:
                ui.label(t("no_locations")).props("role=status").classes("p-4 text-slate-600")
            elif searching:
                for row in rows:
                    area_hit = not row["is_terminal"]
                    with ui.grid(columns="minmax(0,1fr) auto").classes("w-full items-center gap-2"):
                        view.node_card(
                            row,
                            locate if terminal and area_hit else stage,
                            search=True,
                            blocked=restriction(row),
                            selected=bool(selected and selected["id"] == row["id"]),
                        )
                        with ui.column().classes("items-end gap-1"):
                            with view.action_row().classes(
                                "gap-1 items-center text-xs text-slate-600 max-sm:hidden"
                            ):
                                ui.icon("security", size="14px")
                                ui.label(row["ceiling"])
                                ui.label(t("active" if row["active"] else "inactive"))
                            link = ui.button(icon="account_tree", on_click=partial(locate, row)).props(
                                "dense flat round data-bulk-locate"
                            )
                            link.props["aria-label"] = (
                                strip_diagnostic_metadata(t("browse_locations")) + " · " + row["address"]
                            )
                            link.tooltip(t("browse_locations"))
            else:
                cols = (
                    "grid-cols-2 sm:grid-cols-4"
                    if rows[0]["space_type"] == "slot"
                    else "grid-cols-1 sm:grid-cols-2"
                )
                with ui.grid().classes("w-full gap-2 " + cols).props("data-bulk-grid"):
                    for row in rows:
                        if carrier and row["space_type"] == "slot":
                            slot_choice(row, descend, restriction(row), selected, taken)
                            continue
                        view.node_card(
                            row,
                            descend,
                            blocked=restriction(row),
                            selected=bool(selected and selected["id"] == row["id"]),
                        )
        with pages:
            size = picker_params(applied if searching else None, path[-1][0] if path else None, page)["limit"]
            if rows:
                ui.label(
                    t("bulk_range", start=str(page * size + 1), end=str(page * size + len(rows)))
                ).classes(view.MUTED)
            pages_bar(page, result["has_more"], load)
        with preview:
            ui.label(t("bulk_selected_space" if selected else "bulk_choose")).classes(
                "text-xs text-slate-600"
            )
            if selected:
                view.technical(selected["address"]).classes("text-sm font-semibold text-primary")
            elif branch:
                view.technical(branch["address"]).classes("text-xs text-slate-600")
        if carrier:
            use.set_text(use_slot if selected and selected["space_type"] == "slot" else use_space)
        use.set_enabled(
            bool(selected and not blocked(selected) and (not terminal or selected["is_terminal"]))
        )

    async def load(index=0):
        nonlocal page, result, sequence, search_page, pending, selected
        sequence += 1
        token = sequence
        cancel_search()
        result = None
        spinner.set_visibility(True)
        use.disable()
        feedback.set_text("")
        for part in (context, listing, pages):
            part.clear()
        try:
            if searching and not applied:
                page = search_page = 0
                result = {"items": [], "has_more": False}
                paint()
                return
            parent = path[-1][0] if path else None
            if not searching and parent and "name" not in parent:
                response = await browser.api.request(
                    "GET", OPTIONS, params={"selected_id": parent["id"], "include_branches": True, "limit": 1}
                )
                if not valid(token):
                    return
                parent = next(iter(response["items"]), None)
                if parent and parent["is_terminal"] and (carrier or branch_source):
                    selected = parent if not blocked(parent) else None
                    if parent.get("parent_id"):
                        response = await browser.api.request(
                            "GET",
                            OPTIONS,
                            params={"selected_id": parent["parent_id"], "include_branches": True, "limit": 1},
                        )
                        if not valid(token):
                            return
                        parent = next(iter(response["items"]), None)
                if parent and not parent["is_terminal"]:
                    path[-1] = (parent, 0)
                else:
                    path.clear()
                    parent = None
            params = picker_params(applied if searching else None, parent, index)
            if searching:
                params.update(destination=not source, loose=loose, boxed=boxed)
                pending = asyncio.create_task(
                    browser.api.request("GET", BULK + "/spaces", params=params, _cancellable_read=True)
                )
                update_search()
                data = await pending
            else:
                data = await browser.api.request("GET", OPTIONS, params=params)
        except ApiError as error:
            if valid(token):
                if searching:
                    applied.clear()
                    submitted_labels.clear()
                feedback.set_text(selector_error(browser, error))
            return
        finally:
            if sequence == token:
                pending = None
            if valid(token):
                spinner.set_visibility(False)
                update_search()
        if valid(token):
            result = data
            page = index
            if searching:
                search_page = index
            paint()
            scroll.scroll_to(pixels=0)

    with (
        ui.dialog() as dialog,
        ui.card()
        .props("data-bulk-picker")
        .classes(view.CARD)
        .classes(remove="!max-w-[750px]", add="!max-w-[880px]"),
    ):
        if carrier and (selected or {}).get("terminal") == "slot":
            label = t("mo_slot_title")
        heading(dialog, label, side="from" if source else "to")
        if carrier or branch_source:
            from .physical_move_views import art
            from .physical_location_controls import display_location

            with view.action_row().classes("px-4 pt-2 items-center gap-2 w-full shrink-0"):
                if carrier:
                    art("box" if carrier["kind"] == "box" else "folder", "42px")
                    view.technical(carrier["code"]).classes("font-bold")
                    view.technical(display_location(carrier.get("current_address"))).classes(
                        "text-xs text-slate-600"
                    )
                else:
                    view.picture(branch_source["space_type"], "44px", occupied=True)
                    view.technical(branch_source["address"]).classes("text-sm font-bold")
                    ui.label(t("mo_unit") + " · " + str(len(carriers))).classes(view.MUTED)
                    ui.button(t("mo_range_items"), on_click=partial(branch_units, carriers)).props(view.FLAT)
        # Get both captions before the tab change removes the button and its client context.
        use_slot, use_space = t("mo_slot_use"), t("bulk_use")
        browse_hint = t(
            "bulk_source_browse" if source else "bulk_destination_browse" if terminal else "bulk_area_browse"
        )
        search_hint = t("bulk_source_search" if source else "bulk_destination_search")
        subtitle = ui.label(browse_hint).classes("w-full px-4 pt-2 -mb-1 text-sm text-slate-600")
        with ui.column().classes("w-full gap-2 px-4 pt-3 shrink-0"):
            tabs = ui.column().classes("w-full gap-0")
            with tabs:
                tab_controls()
            with ui.column().classes("w-full gap-2").props("data-bulk-filters") as filters:
                with ui.grid().classes(
                    "w-full items-end gap-2 grid-cols-[minmax(0,1fr)_auto_auto] "
                    "sm:grid-cols-[minmax(0,2.3fr)_minmax(0,1fr)_auto_auto] max-[420px]:grid-cols-2"
                ):
                    query = (
                        ui.input(t("bulk_lookup"))
                        .props("outlined dense clearable maxlength=200")
                        .classes("min-w-0 w-full max-sm:col-span-full")
                    )
                    site = filter_field(browser, "site", site_id, site_code)
                    site.classes("max-[420px]:col-span-2")
                    with (
                        ui.button(on_click=expand_filters)
                        .props("outline no-caps data-space-filters aria-expanded=false")
                        .classes("h-10 px-2") as toggle
                    ):
                        with view.action_row().classes("items-center flex-nowrap gap-1"):
                            ui.icon("tune", size="18px")
                            ui.label(t("loc_filters"))
                            filter_count = ui.badge("0").classes("rounded-md font-semibold")
                            filter_count.set_visibility(False)
                            chevron = ui.icon("expand_more", size="16px")
                    submit = ui.button(t("find_location"), icon="search", on_click=search).props(
                        view.PRIMARY + " data-bulk-search"
                    )
                    submit.disable()
                with (
                    ui.grid()
                    .classes(
                        "w-full items-center gap-2 grid-cols-2 sm:grid-cols-[1fr_1fr_auto] bg-slate-50 p-2 rounded-lg"
                    )
                    .props("data-space-extra") as extra
                ):
                    kind = (
                        ui.select({k: t(k) for k in LEVELS}, label=t("types"))
                        .props("outlined dense clearable bg-color=white")
                        .classes("w-full min-w-0")
                    )
                    show_level_icons(kind)
                    security = filter_field(browser, "security")
                    security.props("stack-label data-space-security bg-color=white")
                    ui.button(t("mo_reset_filters"), on_click=reset_options).props(
                        view.FLAT + " data-reset-options"
                    ).classes("max-sm:col-span-2")
                extra.set_visibility(False)
                query.on("keydown.enter", search)
                for field in (query, kind, security):
                    field.on_value_change(update_search)
            filters.set_visibility(False)
            context = ui.column().classes("w-full gap-2")
            feedback = ui.label().props("role=alert").classes("empty:hidden text-negative")
            spinner = ui.spinner(size="24px").classes("self-center")
        with (
            ui.scroll_area()
            .classes("w-full h-[310px] min-h-0 shrink px-4")
            .props("data-bulk-scroll") as scroll
        ):
            listing = ui.column().classes("w-full gap-1.5")
        pages = view.action_row().classes("w-full px-4 py-2 shrink-0 items-center justify-between")
        with view.action_row().classes(view.FOOT):
            preview = ui.column().classes("min-w-0 flex-1 max-sm:basis-full gap-0").props("aria-live=polite")
            ui.button(t("bulk_cancel"), on_click=dialog.close).props(view.FLAT)
            use = ui.button(t("bulk_use"), icon="check", on_click=lambda: dialog.submit(selected)).props(
                view.PRIMARY
            )
            use.disable()
        anchor = selected
        if carrier or branch_source:
            selected = None
        if anchor and (carrier or branch_source):
            path.append(({"id": anchor["id"]}, 0))
        elif selected and not selected["is_terminal"]:
            path.append(({"id": selected["id"]}, 0))
        elif selected and selected.get("parent_id"):
            path.append(({"id": selected["parent_id"]}, 0))
        elif site_id:
            path.append(({"id": site_id}, 0))

        async def initial_load():
            # A user can open Search before the dialog finishes its opening transition.
            if sequence == 0:
                await load()

        dialog.on("show", initial_load)
    try:
        choice = await dialog
        if choice and branch_source and not choice.get("terminal"):
            # A search hit does not include the last level of the Site.
            try:
                item = await browser.api.request(
                    "GET", OPTIONS, params={"selected_id": choice["id"], "include_branches": True, "limit": 1}
                )
                return next(iter(item["items"]), None)
            except ApiError as error:
                if active():
                    ui.notify(selector_error(browser, error), type="negative")
                return None
        return choice
    finally:
        cancel_search()
        if not dialog.is_deleted:
            dialog.delete()


def branch_units(rows):
    from .physical_bulk_destinations import show_list

    show_list(rows, "current")


def slot_choice(row, choose, reason, selected, taken):
    active = bool(selected and selected["id"] == row["id"])
    if row.get("available") is None:
        state = "unknown"
    elif reason in ("mo_slot_chosen", "mo_slot_other"):
        state = reason
    elif not row["active"]:
        state = "inactive"
    elif row.get("slot_box"):
        state = "occupied"
    elif not row["available"]:
        state = "reserved"
    else:
        state = "mo_range_free"
    style = (
        "bg-blue-50 border-primary text-primary"
        if active
        else (
            "bg-amber-50 border-amber-300 text-amber-800"
            if state in ("reserved", "mo_slot_chosen")
            else (
                "bg-slate-50 border-slate-200 text-slate-600"
                if reason
                else "border-blue-200 text-[#0966a6] hover:bg-sky-50"
            )
        )
    )
    with (
        ui.button(color=None, on_click=partial(choose, row))
        .props(f"flat dense no-caps data-space-choice=slot aria-pressed={str(active).lower()}")
        .classes("w-full border rounded-lg p-1 " + style) as button
    ):
        text = t(state)
        if state == "mo_slot_chosen":
            text += " · " + taken[row["id"]]
        button.props["aria-label"] = row["address"] + " · " + text
        button.set_enabled(not reason)
        with ui.column().classes("gap-0 items-center"):
            ui.icon(
                (
                    "check_circle"
                    if active
                    else "inventory_2" if state == "occupied" else "lock" if reason else "crop_square"
                ),
                size="16px",
            )
            view.technical(row["code"]).classes("font-bold text-sm")
            ui.label(text).classes("text-xs break-all")
