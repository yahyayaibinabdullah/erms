"""Aggregation creation, metadata and governed state writes through the real UI/API."""
import pytest
from nicegui import ui
from frontend.webui.assembled.tests.test_application import assembled,login,current_page,drawer_buttons,click_one,eventually
from frontend.webui.assembled.tests.test_shared_entity_controls import plain, visible_text
from frontend.webui.i18n_catalogue import render_message_plain as t

pytest_plugins=['nicegui.testing.user_plugin']
pytestmark=pytest.mark.asyncio

async def open_seed_aggregation(user):
    click_one(user,[b for b in drawer_buttons(user) if plain(b)=='Aggregations'])
    await eventually(lambda:current_page(user)=='aggregations' and user.pending_requests==0)
    with user:next(i for i in user.find(ui.input).elements if plain(i)==t('webui.index.input.search_by_number_title_or_description_e21ed520')).value='TEST-AGG'
    click_one(user,[b for b in user.find(ui.button).elements if plain(b)==t('webui.index.button.search_4d02b714') and 'unelevated' in b.props and 'dense' not in b.props])
    await eventually(lambda:any(b.props.get('aria-label')=='Open aggregation' for b in user.find(ui.button).elements))
    click_one(user,[b for b in user.find(ui.button).elements if b.props.get('aria-label')=='Open aggregation'])
    await eventually(lambda:current_page(user)=='aggregation-details' and
                     any('resource-detail-header' in e.classes for e in user.client.elements.values()) and
                     user.pending_requests==0)


async def choose_missing(user, form, side):
    previous = set(user.client.elements)
    click_one(user,[b for b in form.descendants() if b.props.get("data-location-picker")==side+"-space"])
    await eventually(lambda:any(e.id not in previous and "data-location-search" in e.props for e in user.client.elements.values()))
    panel = max((e for e in user.client.elements.values() if "data-location-search" in e.props), key=lambda e:e.id)
    with user:
        next(e for e in panel.descendants() if isinstance(e,ui.expansion) and plain(e)==t("spaces.ui.other_locations")).open()
    click_one(user,[b for b in panel.descendants() if isinstance(b,ui.button) and b.props.get("aria-label","").endswith(t("spaces.ui.mark_missing"))])
    accept, = (b for b in panel.descendants() if "data-use-location" in b.props)
    assert accept.visible and accept.enabled and plain(accept) == t("spaces.ui.loc_use")
    click_one(user, [accept])
    placement, = (e for e in form.descendants() if e.props.get("data-placement-side") == side)
    label = t(f"entity_metadata.field.{side}_location")
    space, = (e for e in placement.descendants() if isinstance(e, ui.select) and plain(e) == label)
    assert space.value == -2 and visible_text(space.options[-2]) == t("spaces.ui.missing")


async def test_digital_aggregation_saves_without_draft_physical_locations(assembled):
    user = assembled
    await login(user)
    api = user.api_clients[0]
    classification_id = (await api.get('aggregations', 1))['classification_id']
    click_one(user, [button for button in drawer_buttons(user) if plain(button) == 'Aggregations'])
    await eventually(lambda: current_page(user) == 'aggregations' and user.pending_requests == 0)
    click_one(user, [button for button in user.find(ui.button).elements if plain(button) == 'Add'])
    await eventually(lambda: any(dialog.value for dialog in user.find(ui.dialog).elements) and user.pending_requests == 0)
    dialog = next(dialog for dialog in user.find(ui.dialog).elements if dialog.value)
    fields = {plain(field).removesuffix(' *'): field for field in dialog.descendants()
              if isinstance(field, (ui.input, ui.select, ui.textarea))}
    with user:
        fields['Classification'].set_options({classification_id: 'Test terminal'}, value=classification_id)
        fields['Aggregation number'].value = 'DIGITAL-PLACEMENT'
        fields['Title'].value = 'Digital aggregation without storage'
        fields['Medium'].value = 'physical'
        section = next(e for e in dialog.descendants() if isinstance(e,ui.expansion) and "data-aggregation-storage" in e.props)
        section.open()
    for side in ("current","assigned"):
        await choose_missing(user,dialog,side)
    with user:
        fields[t('spaces.ui.move_reason')].value = 'Physical item reported missing'
        fields['Medium'].value = 'digital'
    click_one(user, [button for button in dialog.descendants() if isinstance(button, ui.button) and plain(button) == 'Save'])
    await eventually(lambda: not dialog.value and user.pending_requests == 0)
    result = await api.search_request('aggregations', {
        'where': {'field': 'aggregation_number', 'operator': 'eq', 'value': 'DIGITAL-PLACEMENT'},
        'limit': 1, 'offset': 0,
    })
    saved = await api.get('aggregations', result['items'][0]['id'])
    assert saved['medium'] == 'digital'
    assert all(saved[key] is None for key in ('current_space_id', 'assigned_space_id', 'current_box_id', 'assigned_box_id'))


async def test_aggregation_child_metadata_location_vital_review_close_and_reopen(assembled):
    user=assembled;await login(user);api=user.api_clients[0];await open_seed_aggregation(user)
    edit_key='webui.open_aggregation.button.edit_metadata_3ee4d255'
    def buttons(label,root=None):return [b for b in (root.descendants() if root else user.client.elements.values()) if isinstance(b,ui.button) and plain(b)==label]
    def click(label,root=None):click_one(user,buttons(label,root))
    def fields(d):return {plain(e).removesuffix(' *'):e for e in d.descendants() if isinstance(e,(ui.input,ui.select,ui.number,ui.textarea))}
    async def refreshed(old):await eventually(lambda:any(b.id!=old for b in buttons(t(edit_key))) and user.pending_requests==0)
    async def opened_editor():
        def dialogs():
            return [d for d in user.client.elements.values() if isinstance(d,ui.dialog) and d.value
                    and 'resource-details-dialog' not in d.classes]
        await eventually(lambda:bool(dialogs()) and user.pending_requests==0)
        return max(dialogs(),key=lambda d:d.id)
    click(t('webui.open_aggregation.text.add_child_aggregation_13879ca9'));d=await opened_editor();f=fields(d)
    storage = next(e for e in d.descendants() if isinstance(e, ui.expansion) and 'data-aggregation-storage' in e.props)
    assert not storage.value
    with user:
        storage.open()
    notes = [e for e in storage.descendants() if isinstance(e, ui.label) and plain(e) == t('spaces.ui.creation_inherit_locations')]
    assert len(notes) == 1 and notes[0].visible
    assert not any(isinstance(e, ui.label) and plain(e) in {
        t('spaces.ui.same_assigned_location'), t('spaces.ui.same_current_location')
    } for e in storage.descendants())
    assert f['Parent aggregation'].value==1 and not f['Parent aggregation'].enabled
    assert f['Medium'].value=='physical' and not f['Medium'].enabled
    assert f['Classification'].value is None and not f['Classification'].enabled
    with user:f['Aggregation number'].value='AGG-CHILD';f['Title'].value='Aggregation child fixture'
    click('Save',d);await eventually(lambda:not d.value and user.pending_requests==0)
    child=(await api.search_request('aggregations',{'where':{'field':'aggregation_number','operator':'eq','value':'AGG-CHILD'},'limit':1,'offset':0}))['items'][0]
    assert child['parent_aggregation_id']==1 and child['medium']=='physical'
    child_card=next(e for e in user.client.elements.values() if 'aggregation-child-preview' in e.classes and any(getattr(x,'text',None)=='Aggregation child fixture' for x in e.descendants()))
    click_one(user,[child_card])
    await eventually(lambda:any(
        'resource-detail-header' in e.classes and any(isinstance(label,ui.label) and plain(label)=='AGG-CHILD' for label in e.descendants())
        for e in user.client.elements.values()) and user.pending_requests==0)
    click(t('resource_details.details'))
    await refreshed(0)
    old=buttons(t(edit_key))[0].id;click(t(edit_key));d=await opened_editor()
    with user:
        fields(d)['Title'].value='Updated aggregation child'
        fields(d)[t('webui.open_editor.textarea.reason_for_change_172dcfd9')].value='Correct the filing title'
    click('Save',d);await eventually(lambda:not d.value);await refreshed(old)
    assert (await api.get('aggregations',child['id']))['title']=='Updated aggregation child'
    events = await api.history('aggregations', child['id'])
    assert any(event.get('reason') == 'Correct the filing title' for event in events)
    for action,key in [('vital','webui.open_aggregation.button.vital_status_69064d77'),('review','webui.open_aggregation.button.next_review_699d407b'),('location','webui.open_aggregation.button.location_5c67a431')]:
        old=buttons(t(edit_key))[0].id;click(t(key));d=await opened_editor()
        with user:
            next(e for e in d.descendants() if isinstance(e,ui.textarea)).value='Governed regression fixture'
            if action=='vital':next(e for e in d.descendants() if isinstance(e,ui.checkbox)).value=True
            elif action=='review':next(e for e in d.descendants() if isinstance(e,ui.input) and not isinstance(e,ui.textarea)).value='2099-01-01T09:30'
        if action=='location':
            for side in ("current","assigned"):
                await choose_missing(user,d,side)
            click(t('spaces.ui.review_move'),d)
            await eventually(lambda:any(b.enabled for b in buttons('Save',d)))
        await eventually(lambda:user.pending_requests==0)
        click('Save',d);await eventually(lambda:not d.value);await refreshed(old)
    saved=await api.get('aggregations',child['id']);assert saved['is_vital'] and saved['date_of_next_review'].startswith('2099-')
    assert saved['assigned_location']=='Missing' and saved['current_location']=='Missing'
    click(t('webui.open_aggregation.button.close_5dfd4eee'))
    await eventually(lambda:bool(buttons(t('webui.open_aggregation.button.reopen_96cb2ac2'))) and user.pending_requests==0)
    assert (await api.get('aggregations',child['id']))['date_closed'] is not None
    assert not buttons(t(edit_key))
    click(t('webui.open_aggregation.button.reopen_96cb2ac2'));d=await opened_editor()
    with user:next(e for e in d.descendants() if isinstance(e,ui.textarea)).value='Reopen fixture'
    click(t('webui.show_reopen_aggregation.button.reopen_3a12b38d'),d)
    await eventually(lambda:not d.value);await refreshed(old)
    assert (await api.get('aggregations',child['id']))['date_closed'] is None
    assert not user.api_failures
