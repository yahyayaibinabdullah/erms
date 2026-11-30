"""Verify the live hints on primary and typed inputs, including a late response."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from nicegui import ui

from frontend.webui.creation_bindings import CreationBindings
from frontend.webui.i18n_catalogue import set_active_messages
from frontend.webui.locale_services import set_locale_context
from frontend.webui.type_controls import MetadataForm

pytest_plugins = ['nicegui.testing.user_plugin']
pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize('language', ['en', 'ar'])
@pytest.mark.parametrize('kind', ['record', 'aggregation'])
async def test_context_change_restores_labels_and_keeps_manual_values(user, language, kind):
    form = {}
    started, finish = asyncio.Event(), asyncio.Event()

    async def request(*args, **kwargs):
        started.set()
        try:
            await finish.wait()
        except asyncio.CancelledError:
            await finish.wait()  # Simulate a response already in transit.
        return {'items': [{'title': {'value': 'Old title'}, '27': {'value': 'Old reference'}}]}

    async def lookup(kind, **params):
        return {'items': ([
            {'generator_id': 1, 'primary_field': 'title', 'field_id': None},
            {'generator_id': 2, 'primary_field': None, 'field_id': 27},
        ] if params['type_id'] == 5 else [])}

    @ui.page('/field-guidance')
    async def show():
        set_locale_context(language, 'Asia/Dubai')
        messages = json.loads((Path(__file__).parents[2] / 'i18n/messages.ar.generated.json').read_text())['items']
        set_active_messages({r['message_key']: r['translated_text'] for r in messages} if language == 'ar' else {})
        api = SimpleNamespace(code_generation_bindings=lookup, request=request)
        typed = MetadataForm(api, kind, initial_type=5)
        typed.host = ui.column()
        typed.page_field_ids = ['27']
        ref = ui.input('Reference *')
        typed.text_controls = [(0, '27', 'Reference', ref)]
        title = ui.input('Title *')
        binding = CreationBindings(api, kind, {'title': title}, typed, active=lambda: True, show_error=None)
        await binding.refresh()
        form.update(typed=typed, binding=binding, ref=ref, title=title)

    await user.open('/field-guidance')
    await asyncio.wait_for(started.wait(), 2)
    title, ref = form['title'], form['ref']
    assert '*' not in title.label and ref.label == 'Reference'
    for control in (title, ref):
        assert ('Leave blank' if language == 'en' else 'اترك الحقل فارغًا') in control.props['hint']
    title.value = 'Manual title'
    form['typed'].selected = None
    form['binding'].invalidate(schedule=False)
    assert await form['binding'].refresh()
    finish.set()
    await asyncio.sleep(.02)
    assert title.label == 'Title *' and title.value == 'Manual title'
    assert ref.label == 'Reference *' and ref.value == ''
    assert all('hint' not in control.props for control in (title, ref))
