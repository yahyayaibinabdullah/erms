"""Date and time inputs for Advanced Search and saved search filters."""
from __future__ import annotations

from nicegui import ui

from .advanced_search_dates import (
    MAX_DATE_VALUES, SearchDateError, search_date_input, search_date_value, search_instant,
)
from .i18n_catalogue import render_message


class SearchDateInput:
    """Keep the submitted instant separate from the local display value."""

    def __init__(self, label, value="", *, multiple=False, changed=None):
        self.multiple = multiple
        self.changed = changed
        self.value = value
        self.input_error = None
        if multiple:
            display = ", ".join(search_date_input(item, include_offset=True) for item in value)
        else:
            display = search_date_input(value)
        with ui.column().classes("grow w-64 max-w-full min-w-0 gap-1"):
            self.control = ui.input(label, value=display).without_auto_validation()
            self.control.props("outlined dense clearable hide-bottom-space").classes("w-full resource-date-field")
            if multiple:
                # Do not send the first invalid character back over a later edit.
                self.control.props('debounce=250 input-style="direction: ltr"')
            else:
                self.control.props("type=datetime-local step=any stack-label")
            # The default message area always aligns text to the left.
            with self.control.add_slot("error"):
                self.feedback = ui.label().props("role=alert").classes("w-full text-start")
            self.choices = ui.column().classes("w-full gap-1")
        self.control.on_value_change(lambda: self.read())
        if display:
            self.read(initial=True)

    @property
    def error(self) -> str | None:
        return self.feedback.text or None

    @error.setter
    def error(self, message: str | None) -> None:
        if message == self.error:
            return
        self.feedback.text = message or ""
        if message:
            self.control.props("error")
        else:
            self.control.props(remove="error")

    def read(self, *, initial=False, occurrence=None):
        self.choices.clear()
        self.input_error = None
        raw = self.control.value or ""
        values = [part.strip() for part in raw.split(",")] if self.multiple and raw else [raw]
        if not raw and self.changed:
            self.input_error = render_message("advanced_search.validation.value_required")
        elif self.multiple and len(values) > MAX_DATE_VALUES:
            self.input_error = render_message("advanced_search.validation.datetime_list")
        elif raw:
            for index, item in enumerate(values):
                try:
                    if initial and not self.multiple:
                        # A saved instant can fall in the second occurrence of a repeated hour.
                        values[index] = search_instant(self.value)
                    else:
                        values[index] = search_instant(item, occurrence)
                except SearchDateError as error:
                    self.input_error = str(error)
                    if error.ambiguous:
                        self.show_occurrences(index, item)
                    break
        self.error = self.input_error
        self.value = (values if raw else []) if self.multiple else values[0]
        if self.changed and not initial:
            self.changed()

    def show_occurrences(self, index, item):
        def choose(event):
            if not self.multiple:
                self.read(occurrence=event.value)
                return
            parts = self.control.value.split(",")
            parts[index] = search_date_input(search_instant(item, event.value), include_offset=True)
            self.control.value = ",".join(parts)

        with self.choices:
            ui.radio({
                "earlier": render_message("advanced_search.datetime.earlier"),
                "later": render_message("advanced_search.datetime.later"),
            }, on_change=choose).props("dense").classes("gap-2")


def render_search_dates(node, changed):
    """Update only the edited condition. Keep invalid drafts out of requests."""
    operator = node["operator"]
    value = node.get("value")
    controls = []

    def validate_range():
        first, last = controls
        last.error = last.input_error
        if first.value and last.value and not (first.input_error or last.input_error):
            try:
                search_date_value(operator, [first.value, last.value])
            except SearchDateError as error:
                last.error = str(error)

    def update():
        if operator == "between":
            node["value"] = [field.value for field in controls]
            validate_range()
        else:
            node["value"] = controls[0].value
        changed()

    if operator == "between":
        start, end = value if value and len(value) == 2 else ("", "")
        controls.append(SearchDateInput(render_message("webui.render_condition.input.from_8e3ed147"), start, changed=update))
        controls.append(SearchDateInput(render_message("webui.render_condition.input.to_5f691965"), end, changed=update))
        validate_range()
    elif operator in {"in", "not_in"}:
        controls.append(SearchDateInput(render_message("webui.render_condition.input.values_comma_separated_c3e84e2f"),
                                        value or [], multiple=True, changed=update))
    else:
        controls.append(SearchDateInput(render_message("webui.render_condition.input.value_8dc59edc"), value, changed=update))
    return controls
