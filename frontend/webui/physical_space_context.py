"""Show the selected space in an action dialog."""

from nicegui import ui

from .i18n_catalogue import strip_diagnostic_metadata
from .physical_space_levels import level_icon
from .physical_space_messages import space_text as t


def dialog_title(dialog, title, icon):
    with ui.row().classes("detail-action-row w-full items-center gap-3 border-b border-slate-200 pb-3"):
        ui.icon(icon, color="primary", size="1.4rem")
        ui.label(title).classes("grow text-xl font-semibold")
        close = ui.button(icon="close", on_click=dialog.close).props("flat round dense")
        close.props["aria-label"] = strip_diagnostic_metadata(t("close"))


def space_identity(node):
    level = node["space_type"]
    name = (node.get("localized") or {}).get("name") or node.get("name")
    address = node.get("full_address") or node.get("address") or node["code"]
    with (
        ui.row()
        .props("data-space-identity")
        .classes(
            "detail-action-row w-full items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3"
        )
    ):
        ui.avatar(icon=level_icon(level), color="blue-1", text_color="primary", size="38px")
        with ui.column().classes("grow min-w-0 gap-0"):
            ui.label(t(level)).classes("text-xs text-slate-600")
            if name and name != address:
                ui.label(name).classes("text-lg font-semibold break-words")
        ui.label(address).props("dir=ltr").classes(
            "rounded border border-slate-300 bg-white px-2 py-1 font-mono text-sm text-primary break-all"
        )


def dialog_footer():
    return ui.row().classes(
        "detail-action-row w-full items-center justify-end gap-2 border-t border-slate-200 pt-3"
    )
