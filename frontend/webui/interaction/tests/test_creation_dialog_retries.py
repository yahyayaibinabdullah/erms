"""Actual draft dialog: blank generated fields and lost final response."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.i18n_catalogue import render_message as t
from frontend.webui.locale_services import set_locale_context
from frontend.webui.record_capture import build_record_capture
from frontend.webui.resource_number_controls import build_number_controls

pytest_plugins = ['nicegui.testing.user_plugin']
pytestmark = pytest.mark.asyncio


def record_editor(api, bind_relationship=lambda *a, **k: None):
    number=build_number_controls(api,show_api_error=lambda e:ui.notify(str(e)))
    return build_record_capture(add_number_suggestion=number.add_number_suggestion,
        api=api,bind_remote_relationship_select=bind_relationship,
        bind_resource_security_select=lambda *a,**k:None,browse_advanced_aggregation=AsyncMock(),
        error_message=str,load_recent=AsyncMock(),preview_record_components=AsyncMock(),
        render_component_cards=lambda *a,**k:None,render_table=lambda *a:None,
        set_searched=lambda *a:None,show_number_conflict=number.show_number_conflict,
        validation_error_message=str)


async def test_lost_draft_response_retries_original_commit_without_updating_a_deleted_draft(user):
    calls=[]
    parent={'id':7,'aggregation_number':'A7','title':'Parent','owning_org_unit_id':1,
            'security_level_id':1,'medium':'mixed'}
    async def commit(draft_id,role,**kwargs):
        calls.append((draft_id,role,kwargs))
        if len(calls)==1:
            raise ApiError(503,'Response lost after creation')
        return {'id':71,'record_number':'R10','title':'T10'}
    api=SimpleNamespace(
        create_record_draft=AsyncMock(return_value={'id':99}),
        list=AsyncMock(return_value=[{'id':1,'name':'General','level_number':0}]),
        creation_role_options=AsyncMock(return_value=[{'role_id':1,'org_unit_id':1,'label':'Creator'}]),
        get=AsyncMock(return_value=parent),draft_components=AsyncMock(return_value=[]),
        request=AsyncMock(return_value=[]), update_record_draft=AsyncMock(),
        commit_record_draft=AsyncMock(side_effect=commit),discard_record_draft=AsyncMock(),
        code_generation_bindings=AsyncMock(return_value={'total':2,'items':[
            {'generator_id':1,'generator_name':'Numbers','primary_field':'record_number','field_id':None},
            {'generator_id':2,'generator_name':'Titles','primary_field':'title','field_id':None}]}))
    committed=AsyncMock()
    @ui.page('/draft-retry')
    async def page():
        set_locale_context("en", "Asia/Dubai")
        open_editor = record_editor(api)
        await open_editor(7,on_committed=committed)
    await user.open('/draft-retry')
    user.find(t('webui.open_record_draft_editor.button.create_record_dd0193d6')).click()
    await user.should_see(t('code_generation.action.retry_original'))
    assert api.update_record_draft.await_count==1
    assert len(calls)==1
    fields=[e for e in user.client.elements.values() if isinstance(e,ui.input)]
    assert fields and all(not e.enabled for e in fields)
    user.find(t('code_generation.action.retry_original')).click()
    for _ in range(50):
        if committed.called:break
        await asyncio.sleep(.01)
    committed.assert_awaited_once_with({'id':71,'record_number':'R10','title':'T10'})
    assert calls[0]==calls[1]
    assert api.update_record_draft.await_count==1
    saved=api.update_record_draft.call_args.args[1]
    assert saved['aggregation_id']==7 and saved['record_number'] is None and saved['title'] is None


async def test_records_page_create_for_follows_selected_parent(user):
    first = {"role_id": 11, "label": "Records Unit — Records Manager"}
    second = {"role_id": 12, "label": "Records Unit — Clerk"}
    options = {7: [first, second], 8: [first], 9: []}
    api = SimpleNamespace(
        create_record_draft=AsyncMock(return_value={"id": 99}),
        list=AsyncMock(return_value=[{"id": 1, "name": "General", "level_number": 0}]),
        creation_role_options=AsyncMock(side_effect=options.__getitem__),
        get=AsyncMock(side_effect=lambda _, key: {"id": key, "medium": "mixed", "security_level_id": 1}),
        draft_components=AsyncMock(return_value=[]), request=AsyncMock(return_value=[]),
        code_generation_bindings=AsyncMock(return_value={"total": 0, "items": []}),
    )
    parents = {7: "Two eligible roles", 8: "One eligible role", 9: "No eligible roles"}
    selectors = {}

    def bind_parent(control, *args, **kwargs):
        control.set_options(parents)
        selectors["parent"] = control

    @ui.page('/create-for')
    async def page():
        set_locale_context("en", "Asia/Dubai")
        await record_editor(api, bind_parent)()

    await user.open('/create-for')
    role = next(e for e in user.find(ui.select).elements
                if e.label == t("webui.open_record_draft_editor.select.create_for_857b2d59"))
    parent = selectors["parent"]
    assert not role.enabled and role.value is None and not role.options
    api.creation_role_options.assert_not_awaited()

    parent.set_value(7)
    await user.should_see(t("webui.open_record_draft_editor.label.choose_one_of_your_roles_in_the_parent_agg_e5eca9a8"))
    assert role.enabled and not role.props.get("readonly")
    assert role.options == {11: first["label"], 12: second["label"]}
    assert role.value is None
    role.set_value(11)
    parent.set_value(8)
    await user.should_see(t("webui.open_record_draft_editor.label.create_for_was_set_automatically_because_y_974126aa"))
    assert role.enabled and role.props["readonly"] and role.value == 11
    parent.set_value(9)
    await user.should_see(t("webui.open_record_draft_editor.label.you_do_not_have_an_effective_role_in_the_p_124c1ce3"))
    assert not role.enabled and role.value is None and not role.options
    parent.set_value(None)
    await user.should_see(t("webui.open_record_draft_editor.label.select_a_parent_aggregation_before_choosin_e92b6402"))
    assert not role.enabled and not role.options
    assert [c.args for c in api.creation_role_options.await_args_list] == [(7,), (8,), (9,)]
