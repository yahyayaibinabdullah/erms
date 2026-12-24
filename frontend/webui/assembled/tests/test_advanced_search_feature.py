"""Saved-query writes and administration through the assembled application."""
import pytest
from nicegui import ui
from frontend.webui.api_client import ApiError
from frontend.webui.assembled.tests.test_application import assembled,disposable_only,login,current_page,drawer_buttons,click_one,eventually
from frontend.webui.assembled.tests.test_shared_entity_controls import plain
from frontend.webui.assembled.tests.test_security_feature import opened
from frontend.webui.i18n_catalogue import render_message_plain as t
pytest_plugins=['nicegui.testing.user_plugin']
pytestmark=pytest.mark.asyncio

def buttons(user,key,root=None):
    if root is None:root=next(e for e in user.client.elements.values() if 'advanced-search-page' in e.classes)
    return [e for e in (root.descendants() if root else user.client.elements.values()) if isinstance(e,ui.button) and plain(e)==t(key)]
def input_for(user,key,root=None):
    if root is None:root=next(e for e in user.client.elements.values() if 'advanced-search-page' in e.classes)
    return next(e for e in (root.descendants() if root else user.client.elements.values()) if isinstance(e,(ui.input,ui.textarea)) and plain(e)==t(key))
async def enter(user):
    click_one(user,[b for b in drawer_buttons(user) if plain(b)==t('navigation.item.advanced_search')])
    await eventually(lambda:current_page(user)=='advanced-search' and any('advanced-search-page' in e.classes for e in user.client.elements.values()) and user.pending_requests==0)

async def test_advanced_query_execute_save_update_and_reasoned_delete(assembled):
    user=assembled;await login(user);await enter(user);api=user.api_clients[0]
    value='webui.render_condition.input.value_8dc59edc'
    with user:input_for(user,value).value='Test'
    search='webui.select_advanced_search.button.search_97989f23'
    await eventually(lambda:buttons(user,search)[0].enabled)
    click_one(user,buttons(user,search));await eventually(lambda:any('compact-result-item' in e.classes for e in user.client.elements.values()) and user.pending_requests==0)
    click_one(user,buttons(user,'webui.refresh_saved_actions.text.save_search_76b8ff5b'));dialog=await opened(user)
    with user:input_for(user,'webui.save_search.input.name_76ae569a',dialog).value='Assembled saved query'
    click_one(user,buttons(user,'webui.save_search.button.save_53b01f94',dialog));await eventually(lambda:not dialog.value and user.pending_requests==0)
    saved=(await api.saved_searches(q='Assembled saved query',scope='owned',limit=25,offset=0))['items'][0]
    assert saved['audience_mode']=='private'
    with user:input_for(user,value).value='Updated test'
    update='webui.refresh_saved_actions.text.update_saved_search_31788e51'
    click_one(user,buttons(user,update));await user.should_see(t('webui.persist_saved_search.notify.saved_search_updated_7bd649da'))
    updated=await api.saved_search(saved['id']);assert updated['version']>saved['version'] and 'Updated test' in str(updated['definition'])
    click_one(user,buttons(user,'webui.select_advanced_search.button.delete_f507983a'))
    dialog=await opened(user);delete='webui.delete_saved_search.button.delete_saved_search_226c4222'
    click_one(user,buttons(user,delete,dialog));await user.should_see(t('webui.remove.text.a_reason_is_required_0adbb4d3'));assert dialog.value
    with user:input_for(user,'webui.delete_saved_search.textarea.reason_for_deletion_5aca706a',dialog).value='Disposable query cleanup'
    click_one(user,buttons(user,delete,dialog));await eventually(lambda:not dialog.value and user.pending_requests==0)
    assert not (await api.saved_searches(q='Assembled saved query',scope='owned',limit=25,offset=0))['items']
    assert not user.api_failures

async def test_saved_query_administration_is_hidden_and_denied_for_viewer(assembled):
    user=assembled;await login(user,'viewer@test.invalid')
    assert not any(plain(b)==t('privilege.search.saved_search.administrator.name') for b in drawer_buttons(user))
    with pytest.raises(ApiError) as error:await user.api_clients[0].saved_search_administration(limit=25,offset=0)
    assert error.value.status_code==403


async def test_date_validation_and_server_error_recovery(assembled, monkeypatch, disposable_only):
    """Invalid local times stop submission. A date error identifies the field."""
    from frontend.webui.locale_services import set_locale_context

    user = assembled
    await login(user)
    await enter(user)
    api = user.api_clients[0]
    search = 'webui.select_advanced_search.button.search_97989f23'
    save = 'webui.refresh_saved_actions.text.save_search_76b8ff5b'
    actual_search = api.search_request
    sent = []

    async def reject_first(resource, payload, **options):
        sent.append(payload['where'])
        if len(sent) == 1:
            raise ApiError(422, "invalid datetime value for field 'date_originated'")
        return await actual_search(resource, payload, **options)

    monkeypatch.setattr(api, 'search_request', reject_first)
    with user:
        set_locale_context('en', 'America/New_York')
        field = next(e for e in user.client.elements.values() if isinstance(e, ui.select)
                     and 'date_originated' in e.options and 'id' not in e.options)
        field.value = 'date_originated'
        op = next(e for e in user.client.elements.values() if isinstance(e, ui.select)
                  and 'gt' in e.options)
        op.value = 'gt'
        date = input_for(user, 'webui.render_condition.input.value_8dc59edc')
        feedback = next(e for e in date.descendants() if isinstance(e, ui.label) and e.props.get('role') == 'alert')
        date.value = '2025-03-09T02:30'
        assert 'does not exist' in feedback.text
        assert not buttons(user, search)[0].enabled and not buttons(user, save)[0].enabled
        assert not sent
        date.value = '2025-01-01T08:25'
        assert not feedback.text and buttons(user, search)[0].enabled
    click_one(user, buttons(user, search))
    await eventually(lambda: feedback.text and 'Date originated' in feedback.text)
    assert sent == [{'and': [{'field': 'date_originated', 'operator': 'gt', 'value': '2025-01-01T13:25:00Z'}]}]
    with user:
        date.value = '2025-01-01T08:26'
        assert not feedback.text
    click_one(user, buttons(user, search))
    await eventually(lambda: any('compact-result-item' in e.classes for e in user.client.elements.values()))
    assert len(sent) == 2 and not user.api_failures
