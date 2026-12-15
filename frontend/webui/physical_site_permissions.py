"""Review and edit the permissions of each role at a Site."""

from functools import partial

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_space_context import dialog_footer, dialog_title, space_identity
from .physical_space_dialogs import option
from .physical_space_messages import space_text as t

GROUPS = {
    "title": ("spaces.view", "spaces.administer", "aggregation.location.change"),
    "req_heading": (
        "physical_requests.view_all",
        "physical_requests.manage",
        "physical_requests.approve",
        "physical_requests.fulfil",
    ),
}
PAGE_SIZE = 25


async def site_grants(browser, node):
    path = f"/api/v1/physical-spaces/sites/{node['id']}/grants"
    roles = {}
    selected = None
    page_ids = []
    added = []
    page = 0
    more = False
    revision = 0

    def current():
        return browser.active() and dialog.value

    def remember(row):
        key = row["role_id"]
        if key not in roles:
            permissions = set(row["permissions"])
            roles[key] = {
                "name": (row.get("localized") or {}).get("name") or row["name"],
                "previous": permissions,
                "permissions": permissions.copy(),
            }
        return key

    def changed():
        return {key: row for key, row in roles.items() if row["previous"] != row["permissions"]}

    def toggle(key, permission, event):
        values = roles[key]["permissions"]
        if event.value:
            values.add(permission)
        else:
            values.discard(permission)
        draw_roles()
        save.set_enabled(bool(changed()))
        feedback.set_text("")

    def select(key):
        nonlocal selected
        selected = key
        draw_roles()
        checks.clear()
        with checks:
            for title, permissions in GROUPS.items():
                ui.label(t(title)).classes(
                    "w-full rounded bg-blue-50 px-3 py-1 text-sm font-semibold text-primary"
                )
                for permission in permissions:
                    key_name = f"privilege.{permission}.name"
                    ui.checkbox(
                        render_message(key_name),
                        value=permission in roles[key]["permissions"],
                        on_change=partial(toggle, key, permission),
                    ).props(f"data-grant={permission}")

    def draw_roles():
        sidebar.clear()
        with sidebar:
            keys = list(dict.fromkeys([*page_ids, *added]))
            if selected is not None and selected not in keys:
                keys.append(selected)
            for key in keys:
                row = roles[key]
                with (
                    ui.button(on_click=partial(select, key))
                    .props(
                        f"flat no-caps data-grant-role={key} aria-pressed={str(key==selected).lower()}"
                    )
                    .classes(
                        "w-full text-start "
                        + ("bg-blue-50 text-primary" if key == selected else "text-slate-700")
                    )
                ):
                    with ui.column().classes("w-full items-start gap-0 py-1"):
                        ui.label(row["name"]).classes("text-start leading-snug")
                        ui.label(t("role_permission_count", count=len(row["permissions"]))).classes(
                            "text-xs text-slate-600"
                        )
            if page or more:
                browser.pager(page, more, load)

    async def load(index):
        nonlocal page_ids, page, more, selected, revision
        revision += 1
        version = revision
        try:
            result = await browser.api.request(
                "GET", path, params={"by_role": True, "offset": index * PAGE_SIZE, "limit": PAGE_SIZE}
            )
        except ApiError as error:
            if current() and version == revision:
                feedback.set_text(browser.error_text(error))
            return
        if not current() or version != revision:
            return
        page_ids = [remember(row) for row in result["items"]]
        page, more = index, result["has_more"]
        if page_ids:
            select(page_ids[0])
        else:
            draw_roles()

    async def add():
        nonlocal revision
        key = picker.value
        if not key:
            return
        revision += 1
        version = revision
        if key not in roles:
            try:
                response = await browser.api.request(
                    "GET", path, params={"by_role": True, "role_id": key, "limit": 1}
                )
            except ApiError as error:
                feedback.set_text(browser.error_text(error))
                return
            if not current() or version != revision:
                return
            remember(
                next(
                    iter(response["items"]), {"role_id": key, "name": picker.options[key], "permissions": []}
                )
            )
        if key not in added and key not in page_ids:
            added.append(key)
        select(key)
        add_box.set_visibility(False)
        picker.set_value(None)

    async def submit():
        if not save.enabled or not changed():
            return
        changes = [
            {"role_id": key, "previous": sorted(row["previous"]), "permissions": sorted(row["permissions"])}
            for key, row in changed().items()
        ]
        save.disable()
        body.props("disabled")
        try:
            await browser.api.request("PATCH", path, json=changes)
        except ApiError as error:
            if current():
                feedback.set_text(browser.error_text(error))
                body.props(remove="disabled")
                save.enable()
            return
        if current():
            dialog.close()
            await browser.refreshed(node["id"])

    with (
        ui.dialog() as dialog,
        ui.card().props("data-site-grants").classes("w-[760px] max-w-full max-h-[90vh] overflow-auto gap-4"),
    ):
        dialog_title(dialog, t("permissions"), "verified_user")
        space_identity(node)
        with ui.element("fieldset").classes("w-full min-w-0 border-0 p-0 m-0") as body:
            with ui.row().classes("detail-action-row w-full items-center justify-between"):
                ui.label(t("permissions_by_role")).classes("font-semibold")
                ui.button(
                    t("add_role"), icon="add", on_click=lambda: add_box.set_visibility(not add_box.visible)
                ).props("flat no-caps")
            with ui.column().classes("w-full gap-2 mb-3") as add_box:
                picker = option(browser, "roles", "role", site=node["id"])
                ui.button(t("select_role"), on_click=add).props("outline no-caps")
            add_box.set_visibility(False)
            with ui.element("div").classes(
                "grid w-full grid-cols-1 sm:grid-cols-[2fr_3fr] overflow-hidden rounded-lg border border-slate-200"
            ):
                sidebar = ui.column().classes("min-w-0 bg-slate-50 p-2 gap-1")
                checks = ui.column().classes("min-w-0 p-4 gap-1")
        feedback = ui.label().props("role=status").classes("text-negative empty:hidden")
        with dialog_footer():
            ui.button(render_message("common.action.cancel"), on_click=dialog.close).props("flat no-caps")
            save = ui.button(render_message("common.action.save"), icon="check", on_click=submit).props(
                "no-caps"
            )
            save.disable()
    dialog.open()
    await load(0)
