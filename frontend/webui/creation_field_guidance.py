"""Presentation of a creation-authorized generator binding in the current form."""
import asyncio

from nicegui import background_tasks, ui

from .api_client import ApiError
from .i18n_catalogue import render_message_plain

PRIMARY = {
    'title': 'entity_metadata.field.title', 'description': 'entity_metadata.field.description',
    'record_number': 'entity_metadata.field.record_number', 'aggregation_number': 'entity_metadata.field.aggregation_number',
    'assigned_location': 'entity_metadata.field.assigned_location', 'current_location': 'entity_metadata.field.current_location',
}
CONTEXT = {
    'parent_aggregation': 'entity_metadata.field.parent_aggregation',
    'classification': 'entity_metadata.field.classification',
    'org_unit': 'webui.open_record_draft_editor.select.create_for_857b2d59',
    'PARENT_AGGREGATION_NUMBER': 'entity_metadata.field.parent_aggregation',
    'CLASSIFICATION_CODE': 'entity_metadata.field.classification',
    'CLASSIFICATION_SCHEME_CODE': 'entity_metadata.field.classification',
    'ORG_UNIT_CODE': 'webui.open_record_draft_editor.select.create_for_857b2d59',
    'ROLE_CODE': 'webui.open_record_draft_editor.select.create_for_857b2d59',
}


def preview_text(result, field):
    if 'value' in result:
        return render_message_plain('code_generation.creation.preview', field=field, value=result['value'])
    if 'maximum' in result:
        return render_message_plain('code_generation.creation.too_long', maximum=result['maximum'])
    source = result.get('missing_label')
    if not source:
        token = result['missing']
        key = PRIMARY[token[8:].lower()] if token.startswith('PRIMARY.') else CONTEXT[token]
        source = render_message_plain(key)
    return render_message_plain('code_generation.creation.missing', field=source)


class CreationFieldGuidance:
    def __init__(self, api, kind, controls, typed, *, active, inputs):
        self.api, self.kind, self.controls, self.typed = api, kind, controls, typed
        self.active, self.inputs = active, inputs
        self.bindings = {}
        self.revision = 0
        self.task = None
        for key, control in controls.items():
            if key in PRIMARY:
                control.on_value_change(self.changed)
        if typed is not None:
            typed.guidance = self

    def fields(self):
        for key, control in self.controls.items():
            if key in PRIMARY and isinstance(control, (ui.input, ui.textarea)):
                yield 0, key, render_message_plain(PRIMARY[key]), control
        if self.typed:
            yield from self.typed.text_controls

    def display(self, previews=()):
        for index, key, label, control in self.fields():
            if control.is_deleted:
                continue
            if key not in self.bindings:
                if hasattr(control, '_ordinary_label'):
                    control.set_label(control._ordinary_label)
                    del control._ordinary_label
                    control.props(remove='hint hide-bottom-space')
                continue
            if not hasattr(control, '_ordinary_label'):
                control._ordinary_label = control.label
                control.set_label(label)
            hint = (render_message_plain('code_generation.creation.record_hint') if self.kind == 'record'
                    else render_message_plain('code_generation.creation.aggregation_hint'))
            result = previews[index].get(key) if index < len(previews) else None
            if result and not (control.value or '').strip():
                hint += ' ' + preview_text(result, label)
            control.props['hint'] = hint
            control.props['hide-bottom-space'] = True
            control.update()

    def bind(self, rows, *, for_save=False):
        visible = {key for _, key, _, _ in self.fields()}
        bindings = {key: row['generator_id'] for row in rows
                    if (key := row['primary_field'] or str(row['field_id'])) in visible}
        if for_save and bindings == self.bindings:
            return
        self.bindings = bindings
        self.changed()

    def changed(self, *_):
        self.revision += 1
        revision = self.revision
        if self.task and not self.task.done():
            self.task.cancel()
        if not self.active():
            return
        self.display()
        ids = {self.bindings[key] for _, key, _, control in self.fields()
               if key in self.bindings and key != self.kind + '_number'
               and not control.is_deleted and not (control.value or '').strip()}
        if not ids:
            return

        async def refresh():
            await asyncio.sleep(.25)
            if revision != self.revision or not self.active():
                return
            try:
                result = await self.api.request('POST', '/api/v1/code-generation/field-previews',
                    params={'kind': self.kind}, json={**self.inputs(), 'generator_ids': sorted(ids)},
                    _cancellable_read=True)
            except ApiError:
                # The creation hint remains. Save performs its own validation.
                return
            if revision == self.revision and self.active():
                self.display(result['items'])
        self.task = background_tasks.create(refresh(), name='Preview generated creation fields')
