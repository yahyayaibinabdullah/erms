"""Presentation of a creation-authorized generator binding in the current form."""
import asyncio

from nicegui import background_tasks, ui

from .api_client import ApiError
from .i18n_catalogue import render_message_plain
from .resource_number_controls import request_suggestion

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
            if (key in PRIMARY or key in {"current_space_id","assigned_space_id","current_box_id","assigned_box_id"}
                    or kind == "aggregation" and key == "medium"):
                control.on_value_change(self.changed)
        if typed is not None:
            typed.guidance = self

    def fields(self):
        for key, control in self.controls.items():
            if key in PRIMARY and isinstance(control, (ui.input, ui.textarea)):
                yield 0, key, render_message_plain(PRIMARY[key]), control
        if self.typed:
            yield from self.typed.text_controls

    def explanation(self, control, key):
        number = key == self.kind + '_number'
        origin = getattr(getattr(control, '_creation_number_state', None), 'origin', None)
        if number and origin:
            if origin.get('generator_id') != self.bindings[key]['generator_id']:
                return render_message_plain('code_generation.creation.changed_number')
            return render_message_plain('code_generation.creation.chosen_number')
        if (control.value or '').strip():
            if number:
                return render_message_plain('code_generation.creation.entered_number')
            return render_message_plain('code_generation.creation.entered_text')
        if self.kind == 'record':
            return render_message_plain('code_generation.creation.record_hint')
        return render_message_plain('code_generation.creation.aggregation_hint')

    def add_indicator(self, control, key, label):
        control._ordinary_label = control.label
        control._was_stacked = 'stack-label' in control.props
        control.set_label(label)
        control.props('stack-label label-slot')
        with control.add_slot('label'), ui.element('span').classes('inline-flex items-center gap-1'):
            ui.label(label)
            tip = render_message_plain('code_generation.creation.how_filled', field=label)
            button = ui.button(icon='o_bolt', color=None).props('flat dense round size=sm').classes(
                'all-pointer-events text-slate-500')
            button.props['aria-label'] = tip
            button.props['aria-expanded'] = 'false'
            with button:
                tooltip = ui.tooltip(tip).props('anchor="top middle" self="bottom middle"')
            with button, ui.menu().props('no-parent-event').classes('p-3 max-w-xs') as menu:
                explanation = ui.label()
                generator = ui.label().classes('text-sm text-slate-600')
            def expanded(event):
                button.props['aria-expanded'] = 'true' if event.value else 'false'
                if event.value:
                    tooltip.run_method('hide')
                    tooltip.props('disable')
                else:
                    tooltip.props(remove='disable')
            menu.on_value_change(expanded)

            async def show():
                if not self.active() or key not in self.bindings:
                    return
                explanation.set_text(self.explanation(control, key))
                menu.toggle()
                if not menu.value or key != self.kind + '_number' or (control.value or '').strip():
                    return
                number = getattr(control, '_creation_number_state', None)
                if number is None or number.context is None:
                    return
                revision, context = self.revision, number.context()
                try:
                    sample = await request_suggestion(self.api, self.kind + 's', context)
                except ApiError:
                    return  # The explanation is still valid without a sample.
                if (self.active() and not menu.is_deleted and menu.value and revision == self.revision
                        and context == number.context() and not (control.value or '').strip()
                        and sample.get('generation_intent', {}).get('generator_id') == self.bindings[key]['generator_id']
                        and sample.get('suggested_number')):
                    explanation.set_text(render_message_plain('code_generation.creation.number_example',
                                                              number=sample['suggested_number']))
            button.on('click.stop.prevent', show)
            control._generator_labels = explanation, generator

    def display(self, previews=()):
        for index, key, label, control in self.fields():
            if control.is_deleted:
                continue
            if key not in self.bindings:
                if hasattr(control, '_ordinary_label'):
                    for child in list(control.slots['label'].children):
                        child.delete()
                    del control.slots['label']
                    control.props(remove='label-slot hint hide-bottom-space')
                    if not control._was_stacked:
                        control.props(remove='stack-label')
                    control.set_label(control._ordinary_label)
                    del control._ordinary_label, control._generator_labels, control._was_stacked
                continue
            if not hasattr(control, '_ordinary_label'):
                self.add_indicator(control, key, label)
            explanation, generator = control._generator_labels
            explanation.set_text(self.explanation(control, key))
            generator.set_text(render_message_plain('code_generation.creation.generator_name',
                                                    name=self.bindings[key]['generator_name']))
            result = previews[index].get(key) if index < len(previews) else None
            if result and not (control.value or '').strip():
                control.props['hint'] = preview_text(result, label)
                control.props['hide-bottom-space'] = True
            else:
                control.props(remove='hint hide-bottom-space')
            control.update()

    def bind(self, rows, *, for_save=False):
        visible = {key for _, key, _, _ in self.fields()}
        bindings = {key: row for row in rows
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
        ids = {self.bindings[key]['generator_id'] for _, key, _, control in self.fields()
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
