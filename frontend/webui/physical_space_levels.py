"""Display the same icon for a space level throughout the WebUI."""
import json

from nicegui import ui

LEVELS = ("site", "building", "floor", "room", "bay", "row", "shelf", "slot")


def terminal_limit_key(levels) -> str | None:
    """Return the capacity label for the lowest selected level. A Site always exists."""
    lowest = next((level for level in reversed(LEVELS) if level in levels), "site")
    return None if lowest == "slot" else f"terminal_limit_{lowest}"


def level_icon(level: str) -> str:
    return f"svguse:/static/physical-spaces/levels.svg#{level}"


def level_heading(level: str, title: str, size_class: str = "text-2xl") -> None:
    with ui.grid(columns="auto minmax(0, 1fr)").props("data-space-heading").classes("items-center gap-2"):
        ui.icon(level_icon(level), size="1.5rem").props("aria-hidden=true")
        ui.label(title).classes(f"font-semibold {size_class}")


def level_button(level: str, label: str, on_click, *, address: bool = False) -> ui.button:
    with ui.button(on_click=on_click).props("flat no-caps") as button:
        with ui.grid(columns="auto minmax(0, 1fr)").classes("items-center gap-2 text-start"):
            ui.icon(level_icon(level), size="20px")
            text = ui.label(label)
            if address:
                text.props("dir=ltr")
    return button


def show_level_icons(control: ui.select) -> None:
    # NiceGUI sends the option index to Quasar. The label can be in any language.
    icons = json.dumps([level_icon(level) for level in control.options])
    icon_name = f"'{icons}[props.opt.value]'"
    control.add_slot("option", f"""
        <q-item v-bind="props.itemProps">
          <q-item-section side><q-icon :name={icon_name} size="20px" /></q-item-section>
          <q-item-section><q-item-label>{{{{ props.opt.label }}}}</q-item-label></q-item-section>
        </q-item>
    """)
    if control.multiple:
        # Keep focus in place until the chip handles the remove click.
        control.add_slot("selected-item", f"""
            <q-chip dense removable class="gap-2" :key="props.opt.value" :icon={icon_name} :label="props.opt.label"
                @mousedown.prevent
                :tabindex="props.tabindex" @remove="props.removeAtIndex(props.index)" />
        """)
    else:
        control.add_slot("selected-item", f"""
            <span class="inline-flex items-center gap-2">
              <q-icon :name={icon_name} size="20px" /><span>{{{{ props.opt.label }}}}</span>
            </span>
        """)
