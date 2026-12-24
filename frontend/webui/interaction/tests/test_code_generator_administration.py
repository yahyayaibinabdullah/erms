"""Settings interactions, exact inputs, server paging and late-response safety."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.code_generator_administration import (
    BASE, code_generation_page, counter_dialog, edit_generator)
from frontend.webui.entity_selectors import build_relationship_selector
from frontend.webui.i18n_catalogue import set_active_messages
from frontend.webui.code_generator_messages import t
from frontend.webui.locale_services import set_locale_context

pytest_plugins=['nicegui.testing.user_plugin']
pytestmark=pytest.mark.asyncio
ROOT=Path(__file__).parents[4]
AR={v['message_key']:v['translated_text'] for v in json.loads(
    (ROOT/'frontend/webui/i18n/messages.ar.generated.json').read_text())['items']}


def definition(identity=1, **changes):
    row=dict(id=identity,version=1,name=f'Name{identity:03}',kind='record',
        primary_field='record_number',type_id=None,field_id=None,pattern='R{SERIAL}',
        start='10',increment='10',scope='generator',reset_frequency='never',
        padding_width=None,max_code_length=128,enabled=False,
        target_snapshot={'type_name':None,'field_name':None})
    row.update(changes)
    row.setdefault('applies_to','type' if row['type_id'] is not None else 'all')
    return row


def samples(prefix='R'):
    return {'items':[dict(value=f'{prefix}{n}',serial=str(n),date='2026-12-31',
        scope_kind='generator',scope_id=0,period_bucket='0001-01-01',reset=False)
        for n in (10,20,30,40,50)],'warnings':[],'working_timezone':'Asia/Dubai'}


class Api:
    def __init__(self):
        self.calls=[]
        self.rows=[definition(i) for i in range(1,131)]
        self.preview=samples()
        self.preview_handler=None
        self.save_error=None
        self.history=AsyncMock(return_value=[])
        self.counter_version=0
        self.saved_counters=[]
        self.next_number='10'
        self.counter_error=None
        self.field_handler=None
        self.save_handler=None

    async def request(self, method, path, **kwargs):
        self.calls.append((method,path,deepcopy(kwargs)))
        params=kwargs.get('params',{})
        if path==BASE+'/targets/primary':
            targets = [params['kind']+'_number', 'title', 'description']
            locations = ['assigned_location', 'current_location'] if params['kind'] == 'aggregation' else []
            return {'items':[{'key': key, 'max_length': None} for key in targets], 'source_keys': targets + locations}
        if path in (BASE+'/targets/types',BASE+'/targets/fields'):
            if path.endswith('/fields') and self.field_handler and params.get('selected'):
                result=await self.field_handler(params['selected'])
                if result is not None:return result
            prefix='Field' if path.endswith('/fields') else 'Type'
            rows=[{'id':i,'name':f'{prefix}{i:03}','code':f'FIELD_{i}','max_length':128} for i in range(1,131)]
            selected=params.get('selected')
            rows=[v for v in rows if not params.get('q') or params['q'] in v['name'] or v['id']==selected]
            rows.sort(key=lambda v:(v['id']!=selected,v['name']))
            return {'items':rows[params.get('offset',0):params.get('offset',0)+params.get('limit',25)],'total':len(rows)}
        if path==BASE+'/preview':
            return await self.preview_handler(kwargs['json']) if self.preview_handler else deepcopy(self.preview)
        if path.endswith('/counter/advance'):
            if self.counter_error:raise self.counter_error
            self.counter_version+=1
            self.next_number=kwargs['json']['next_number']
            return {**kwargs['json'],'version':self.counter_version}
        if path.endswith('/counters'):
            return {'items':self.saved_counters,'total':len(self.saved_counters)}
        if path.endswith('/counter'):
            return {**params,'version':self.counter_version,'next_number':self.next_number,'last_serial':None,'forward_next':None,
                    'preview':{'code':'R'+self.next_number,'fields':[]}}
        if path==BASE and method=='GET':
            rows=[v for v in self.rows if params.get('q','').casefold() in v['name'].casefold()
                  and (params.get('kind') is None or v['kind']==params['kind'])
                  and (params.get('enabled') is None or v['enabled']==params['enabled'])]
            rows.sort(key=lambda v:(v['name'],v['id']),reverse=params.get('descending',False))
            return {'items':deepcopy(rows[params['offset']:params['offset']+params['limit']]),'total':len(rows)}
        if method in ('POST','PUT'):
            if self.save_error:raise self.save_error
            if self.save_handler:await self.save_handler(kwargs['json'])
            result={**definition(201),**kwargs['json']}
            if method=='POST':self.rows.append(result)
            return result
        if method=='GET' and path.startswith(BASE+'/'):
            return deepcopy(next(row for row in self.rows if row['id']==int(path.split('/')[-1])))
        raise AssertionError((method,path,kwargs))


def mark(user, element):
    element.mark(f'control-{element.id}')
    return user.find(marker=f'control-{element.id}')


async def open_dialog(user, *, row=None, language='en', api=None, audit=False, render_history=None):
    api=api or Api()
    holder={};live={'value':True};saved=AsyncMock()
    @ui.page('/generator-dialog')
    async def page():
        set_locale_context(language,'Asia/Dubai')
        set_active_messages(AR if language=='ar' else {})
        holder['form']=await edit_generator(api=api,row=row,active=lambda:live['value'],on_error=str,
            bind_relationship=build_relationship_selector(api,error_message=str),
            direction=lambda:'rtl' if language=='ar' else 'ltr',on_saved=saved,
            render_history=render_history,can_audit=lambda:audit)
    await user.open('/generator-dialog')
    return api,holder['form'],live,saved


@pytest.mark.parametrize('language',['en','ar'])
async def test_create_requires_name_but_not_reason_and_keeps_exact_big_serial(user,language):
    api,form,_,saved=await open_dialog(user,language=language)
    mark(user,form['save_button']).click()
    await asyncio.sleep(.02)
    assert not any(m=='POST' and p==BASE for m,p,_ in api.calls)
    form['controls']['name'].value='Contract series'
    form['controls']['max_code_length'].value='6000'
    form['controls']['start'].value='9'*5000
    form['controls']['increment'].value='10'
    form['controls']['padding_width'].value='0'
    mark(user,form['save_button']).click()
    await asyncio.sleep(.03)
    payload=next(v for m,p,v in api.calls if m=='POST' and p==BASE)
    assert payload['json']['name']=='Contract series'
    assert payload['json']['start']=='9'*5000 and isinstance(payload['json']['start'],str)
    assert payload['json']['increment']=='10' and payload['json']['padding_width']==0
    assert 'X-Change-Reason' not in payload['headers']
    assert saved.await_count==1 and not form['dialog'].value


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_record_title_template_saves_without_serial_settings(user, language):
    pattern = 'Salary Certificate for {TYPE.EMP_NAME} to {TYPE.ADDRESSEE}'
    row = definition(type_id=7, primary_field='title', enabled=True)
    api, form, _, saved = await open_dialog(user, row=row, language=language)
    controls = form['controls']
    serial_settings = ['scope', 'reset_frequency', 'start', 'increment', 'padding_width']
    group = next(el for el in form['dialog'].descendants()
                 if el.props.get('role') == 'group' and controls['scope'] in el.descendants())
    heading = next(el for el in group.descendants() if isinstance(el, ui.label))
    expected = AR['code_generation.ui.serial_settings'] if language == 'ar' else 'Settings for {placeholder}'
    assert heading.text == expected.format(placeholder='\u2068{SERIAL}\u2069')
    assert group.props['aria-labelledby'] == f'c{heading.id}'
    assert all(controls[key] in group.descendants() for key in serial_settings)
    assert controls['max_code_length'] not in group.descendants()
    controls['increment'].value = '7'
    for template, uses_counter in [('{{SERIAL}}', False), ('{SERIAL}', True), (pattern, False)]:
        controls['pattern'].value = template
        assert group.visible == uses_counter
        assert controls['increment'].value == '7'
        assert controls['max_code_length'].visible
    controls['start'].value = ''
    controls['reason'].value = 'Generate the title from the certificate details'
    mark(user, form['save_button']).click()
    await asyncio.sleep(.03)
    request = next(v['json'] for method, _, v in api.calls if method == 'PUT')
    assert (request['primary_field'], request['type_id'], request['pattern']) == ('title', 7, pattern)
    assert saved.await_count == 1


@pytest.mark.parametrize('language',['en','ar'])
async def test_edit_requires_reason_and_stale_version_retains_inputs(user,language):
    api,form,_,saved=await open_dialog(user,row=definition(),language=language)
    form['controls']['name'].value='Updated name'
    mark(user,form['save_button']).click();await asyncio.sleep(.02)
    assert not any(m=='PUT' for m,_,_ in api.calls)
    form['controls']['reason'].value='Clarify purpose'
    api.save_error=ApiError(412,{'code':'code_generator_stale_version'})
    mark(user,form['save_button']).click();await asyncio.sleep(.03)
    request=next(v for m,_,v in api.calls if m=='PUT')
    assert request['headers']=={'If-Match':'1','X-Change-Reason':'Clarify purpose'}
    assert form['dialog'].value and form['controls']['name'].value=='Updated name'
    assert form['controls']['reason'].value=='Clarify purpose'
    assert form['state']['stale'] and not form['save_button'].enabled
    assert saved.await_count==0


async def test_preview_is_one_five_value_request_and_changes_refresh_without_writes(user):
    api,form,_,_=await open_dialog(user)
    form['controls']['name'].value='Preview series'
    form['controls']['max_code_length'].value='128'
    form['tabs'].value='preview'
    with form['dialog']:
        await form['preview']()
    assert len(form['table'].rows)==5
    assert [r['value'] for r in form['table'].rows]==['R10','R20','R30','R40','R50']
    assert sum(p==BASE+'/preview' for _,p,_ in api.calls)==1
    assert not any(m in ('POST','PUT') and p!=BASE+'/preview' for m,p,_ in api.calls)
    form['controls']['start'].value='20'
    await asyncio.sleep(.45)
    requests=[v for _,p,v in api.calls if p==BASE+'/preview']
    assert len(requests)==2 and requests[-1]['json']['configuration']['start']=='20'
    form['controls']['name'].value=''
    assert form['table'].rows==[]
    await asyncio.sleep(.45)
    assert len([v for _,p,v in api.calls if p==BASE+'/preview'])==2


async def test_independent_pattern_warning_is_visible_and_edit_preview_identifies_itself(user):
    api=Api()
    api.preview['warnings']=['independent_number_pattern']
    _,form,_,_=await open_dialog(user,row=definition(enabled=True),api=api)
    form['tabs'].value='preview'
    with form['dialog']:
        await form['preview']()
    assert api.calls[-1][2]['json']['generator_id']==1
    await user.should_see(t('independent_pattern'))
    form['controls']['pattern'].value='OTHER{SERIAL}'
    await user.should_not_see(t('independent_pattern'))


@pytest.mark.parametrize('abandon',['change','close','navigate'])
async def test_late_preview_never_replaces_new_results_or_revives_abandoned_dialog(user,abandon):
    api=Api();started=asyncio.Event();release=asyncio.Event()
    async def preview(body):
        if body['configuration']['pattern']=='R{SERIAL}':
            started.set();await release.wait();return samples('OLD')
        return samples('NEW')
    api.preview_handler=preview
    _,form,live,_=await open_dialog(user,api=api)
    form['controls']['name'].value='Late preview';form['controls']['max_code_length'].value='128'
    form['controls']['pattern'].value='R{SERIAL}'
    with form['dialog']:
        pending=asyncio.create_task(form['preview']())
    await asyncio.wait_for(started.wait(),2)
    if abandon=='change':
        form['controls']['pattern'].value='N{SERIAL}'
        await asyncio.sleep(.45)
        assert form['table'].rows[0]['value']=='NEW10'
    elif abandon=='close':form['dialog'].close()
    else:live['value']=False
    release.set();await pending
    assert not any(row['value'].startswith('OLD') for row in form['table'].rows)


async def test_listing_pages_beyond_100_and_keeps_draft_filters_unsubmitted(user):
    api=Api();holder={}
    @ui.page('/generators')
    async def page():
        set_locale_context('en','UTC');set_active_messages({})
        holder['view']=await code_generation_page(api=api,container=ui.column(),
            bind_relationship=build_relationship_selector(api,error_message=str),active=lambda:True,on_error=str)
    await user.open('/generators')
    view=holder['view']
    await view['page'].move(4)
    assert view['page'].table.rows[0]['id']==101
    view['query'].value='Name129'
    await view['page'].move(1)
    assert [r['id'] for r in view['page'].table.rows]==[126,127,128,129,130]
    assert api.calls[-1][2]['params']['q']==''
    await view['search']()
    assert view['page'].page==1
    assert [r['id'] for r in view['page'].table.rows]==[129]
    assert all(call[2]['params']['limit']<=50 for call in api.calls if call[1]==BASE)
    assert 'erms-page-table' in view['page'].table._classes


@pytest.mark.parametrize('allowed',[False,True])
async def test_history_is_lazy_and_requires_separate_audit_permission(user,allowed):
    # The production timeline callback is synchronous.
    rendered=[]
    def timeline(rows,host):rendered.extend(rows)
    api,form,_,_=await open_dialog(user,row=definition(),audit=allowed,render_history=timeline)
    assert api.history.await_count==0
    form['tabs'].value='history';await asyncio.sleep(.03)
    assert api.history.await_count==int(allowed)
    if allowed:api.history.assert_awaited_with('code-generators',1,limit=26,offset=0)


async def test_typed_target_retains_selected_ids_and_reads_capacity_once(user):
    row=definition(primary_field=None,type_id=1,field_id=2,
        target_snapshot={'type_name':'Type001','field_name':'Field002'})
    api,form,_,_=await open_dialog(user,row=row)
    await asyncio.sleep(.03)
    assert form['target']['type']['id']==1 and form['target']['field']['id']==2
    assert form['target']['field']['max_length']==128
    field_reads=[v for _,p,v in api.calls if p==BASE+'/targets/fields']
    assert len(field_reads)==1 and field_reads[0]['params']['selected']==2
    assert field_reads[0]['params']['limit']==1


@pytest.mark.parametrize("typing_first", [False, True], ids=["open-then-filter", "type-to-open"])
async def test_empty_type_selector_loads_one_bounded_page_and_accepts_typed_matches(user, typing_first):
    api, form, _, _ = await open_dialog(user)
    applies_to = next(control for control in user.find(ui.select).elements if control.label == "Applies to")
    applies_to.value = "type"
    await user.should_see("Type")
    control = next(control for control in user.find(ui.select).elements if control.label == "Type")
    # Quasar only mounts an empty menu (and emits popup-show) if this slot exists.
    assert not control.options and "no-option" in control.slots
    filter_input = next(listener.handler for listener in control._event_listeners.values()
                        if listener.type == "inputValue")
    popup = mark(user, control)
    if typing_first:
        filter_input(SimpleNamespace(args="120"))
        popup.trigger("popupShow")
    else:
        popup.trigger("popupShow")
        await user.should_see("Type025")
        assert len(control.options) == 25
        filter_input(SimpleNamespace(args="120"))
    await user.should_see("Type120")
    assert control.options == {120: "Type120"}
    requests = [args["params"] for _, path, args in api.calls if path == BASE + "/targets/types"]
    assert [r["q"] for r in requests] == (["120"] if typing_first else ["", "120"])
    assert all(r["limit"] == 25 for r in requests)
    control.value = 120
    await user.should_not_see(marker=f"control-{control.id}")
    assert form["target"]["type"]["id"] == 120


async def test_older_field_lookup_cannot_replace_a_later_selection(user):
    api=Api();started=asyncio.Event();release=asyncio.Event()
    async def field(identity):
        if identity==3:
            started.set();await release.wait()
            return {'items':[{'id':3,'name':'Field003','max_length':60}],'total':1}
    api.field_handler=field
    row=definition(primary_field=None,type_id=1,field_id=2,
        target_snapshot={'type_name':'Type001','field_name':'Field002'})
    _,form,_,_=await open_dialog(user,row=row,api=api)
    field=next(control for control in user.find(ui.select).elements if control.label=='Text field')
    field.set_options({2:'Field002',3:'Field003',4:'Field004'})
    field.value=3
    await asyncio.wait_for(started.wait(),2)
    assert not form['target']['ready']
    field.value=4
    await asyncio.sleep(.03)
    assert form['target']['field']['id']==4 and form['target']['ready']
    release.set();await asyncio.sleep(.03)
    assert form['target']['field']['id']==4


async def test_combined_month_scope_preview_sends_fictional_contexts_and_shows_each_reset(user):
    api,form,_,_=await open_dialog(user)
    controls=form['controls']
    controls['name'].value='Monthly unit series';controls['max_code_length'].value='100'
    controls['pattern'].value='{ORG_UNIT_CODE}/{YYYY}/{MM}/{SERIAL}'
    controls['scope'].value='org_unit';controls['reset_frequency'].value='monthly'
    form['scenario'].value='combined'
    form['sample_date'].value='2026-11-27'
    form['sample_controls']['A']['org_unit_code'].value='FIN'
    form['sample_controls']['B']['org_unit_code'].value='HR'
    items=[dict(value=value,serial=serial,date=day,scope_kind='org_unit',scope_id=scope,
        period_bucket=day[:7]+'-01',reset=reset) for value,serial,day,scope,reset in [
            ('FIN/2026/11/10','10','2026-11-30',1,False),
            ('FIN/2026/11/20','20','2026-11-30',1,False),
            ('HR/2026/11/10','10','2026-11-30',2,False),
            ('FIN/2026/12/10','10','2026-12-01',1,True),
            ('HR/2026/12/10','10','2026-12-01',2,True)]]
    api.preview={**samples(),'items':items}
    with form['dialog']:await form['preview']()
    body=next(v['json'] for _,p,v in api.calls if p==BASE+'/preview')
    assert body['scenario']=='combined' and body['context_a']['org_unit_code']=='FIN'
    assert body['context_b']['org_unit_code']=='HR'
    assert [bool(v['reset_label']) for v in form['table'].rows]==[False,False,False,True,True]
    assert [v['scope_label'] for v in form['table'].rows]==['Context A','Context A','Context B','Context A','Context B']
    assert not any('/counter' in p for _,p,_ in api.calls)


async def test_saving_freezes_controls_and_ignores_a_success_after_navigation(user):
    api=Api();started=asyncio.Event();release=asyncio.Event()
    async def saving(body):started.set();await release.wait()
    api.save_handler=saving
    _,form,live,saved=await open_dialog(user,api=api)
    form['controls']['name'].value='Pending save';form['controls']['max_code_length'].value='128'
    mark(user,form['save_button']).click()
    await asyncio.wait_for(started.wait(),2)
    assert all(not control.enabled for control in form['controls'].values())
    assert form['dialog']._props['persistent'] is True
    live['value']=False
    release.set();await asyncio.sleep(.03)
    assert saved.await_count==0


@pytest.mark.parametrize('language',['en','ar'])
async def test_history_uses_the_shared_timeline_and_styled_localized_change_table(user,language):
    from frontend.webui.audit_workspace import build_audit_workspace
    api=Api();holder={}
    api.history.return_value=[dict(id=1,entity_type='code_generator',entity_id=1,operation='UPDATE',
        occurred_at='2026-11-27T00:00:00Z',actor_name='Audit actor',actor_email='audit@test.invalid',
        source='web_ui',changed_fields=['name'],before_state={'name':'Original series'},
        after_state={'name':'Historical series'},metadata={},reason='Clarify purpose')]
    @ui.page('/generator-shared-history')
    async def page():
        set_locale_context(language,'UTC');set_active_messages(AR if language=='ar' else {})
        host=ui.column()
        workspace=build_audit_workspace(api=api,table_container=host,
            principal=lambda:{'global_privileges':['audit.view','app.settings.manage']},
            selected=lambda:False,enter=lambda:None,error_message=str,format_timestamp=str,
            set_connection_status=lambda _:None,can_open_settings=lambda:True,
            open_settings=AsyncMock(),open_destination=AsyncMock(),
            direction=lambda:'rtl' if language=='ar' else 'ltr')
        holder['form']=await edit_generator(api=api,row=definition(name='Current series'),
            active=lambda:True,on_error=str,bind_relationship=build_relationship_selector(api,error_message=str),
            direction=lambda:'rtl' if language=='ar' else 'ltr',on_saved=AsyncMock(),
            can_audit=lambda:True,render_history=workspace.render_event_timeline)
    await user.open('/generator-shared-history')
    holder['form']['tabs'].value='history';await asyncio.sleep(.03)
    assert any(label.text=='Historical series' for label in user.find(ui.label).elements)
    detail_icon = 'chevron_left' if language == 'ar' else 'chevron_right'
    button, = (button for button in user.find(ui.button).elements if button.icon == detail_icon)
    mark(user,button).click();await asyncio.sleep(.02)
    changes=next(table for table in user.find(ui.table).elements if table.rows and 'before' in table.rows[0])
    assert changes.rows==[{'field':'الاسم' if language=='ar' else 'Name',
                          'before':'Original series','after':'Historical series'}]
    assert 'erms-page-table' in changes._classes
    assert all(column['align']==('right' if language=='ar' else 'left') for column in changes.columns)


async def test_counter_adjustment_preserves_exact_strings_and_requires_reason_and_fresh_version(user):
    api=Api();holder={}
    @ui.page('/generator-counter')
    async def page():
        set_locale_context('en','UTC');set_active_messages({})
        holder['form']=await counter_dialog(api=api,row=definition(),active=lambda:True,on_error=str,direction=lambda:'ltr',
            bind_relationship=build_relationship_selector(api,error_message=str), scope_browsers={}, working_timezone='UTC')
    await user.open('/generator-counter')
    form=holder['form']
    assert [(method,path) for method,path,_ in api.calls]==[('GET',f'{BASE}/1/counter')]
    await user.should_see('Next serial number · 10')
    assert form['selector'] is None and form['period'] is None and form['history'] is None
    assert not form['adjustments'].value
    form['adjustments'].open()
    form['desired'].value='10'
    with form['dialog']:
        await form['apply']()
    await user.should_see('Enter a whole number greater than the current next number.')
    assert form['state']['loaded']['number']=='10'
    form['desired'].value='9'*300
    with form['dialog']:
        await form['apply']()
    assert not any(p.endswith('/advance') for _,p,_ in api.calls)
    form['reason'].value='Continue imported series'
    api.counter_error=ApiError(412,{'code':'code_generator_stale_version'})
    with form['dialog']:
        await form['apply']()
    assert form['desired'].value=='9'*300 and form['reason'].value=='Continue imported series'
    assert form['state']['loaded'] is None
    request=next(v for _,p,v in api.calls if p.endswith('/advance'))
    assert request['json']['next_number']=='9'*300 and request['headers']['If-Match']=='0'
    count=len(api.calls)
    with form['dialog']:await form['apply']()
    assert len(api.calls)==count
    api.counter_error=None;api.counter_version=1
    with form['dialog']:
        await form['load']()
        await form['apply']()
    assert [v['headers']['If-Match'] for _,p,v in api.calls if p.endswith('/advance')]==['0','1']
    await user.should_see('Next serial number · '+'9'*300)


@pytest.mark.parametrize('scope,resource,reset,display,bucket', [
    ('classification','classifications','yearly','2026','2026-01-01'),
    ('org_unit','org-units','monthly','2026-11','2026-11-01'),
    ('parent_aggregation','aggregations','never',None,'0001-01-01'),
])
async def test_counter_uses_configured_scope_and_period_and_loads_after_selection(user,scope,resource,reset,display,bucket):
    api=Api()
    holder={}
    binder=build_relationship_selector(api,error_message=str)
    from unittest.mock import Mock
    bind=Mock(wraps=binder)
    @ui.page('/scoped-counter')
    async def page():
        set_locale_context('en','UTC')
        set_active_messages({})
        holder['form']=await counter_dialog(api=api,row=definition(scope=scope, reset_frequency=reset),
            active=lambda:True,on_error=str,direction=lambda:'ltr',bind_relationship=bind,
            scope_browsers={},working_timezone='Asia/Dubai')
    await user.open('/scoped-counter')
    form=holder['form']
    selector=form['selector']
    assert bind.call_args.args[1]==resource
    assert not api.calls
    assert not any(c.label in ('Count separately for','Restart numbering') for c in user.find(ui.select).elements)
    if display is None:
        assert form['period'] is None
    else:
        form['period'].value=display
    selector.set_options({1242:'HR · Human resources'},value=1242)
    await user.should_see('Next serial number · 10')
    params=dict(scope_kind=scope,scope_id=1242,reset_frequency=reset,period_bucket=bucket)
    assert api.calls[-1]==('GET',f'{BASE}/1/counter',{'params':{**params,'include_code':True}})
    assert not any(path.endswith('/counters') for _,path,_ in api.calls)
    form['adjustments'].open()
    form['desired'].value='501'
    form['reason'].value='Continue numbering after import'
    with form['dialog']:
        await form['apply']()
    assert [args['json'] for method,path,args in api.calls if method=='POST']==[{**params,'next_number':'501'}]
    assert not form['adjustments'].value
    await user.should_see('R501')
    await user.should_see('Next serial number · 501')
    if display:
        with form['dialog']:
            form['history'].open()
        await user.should_see('No numbers have been used for this selection yet.')
        assert api.calls[-1][2]['params']==dict(scope_kind=scope,scope_id=1242,reset_frequency=reset,limit=25,offset=0)
    selector.set_value(None)
    await user.should_see('Select an item to see its next number.')
    assert form['state']['loaded'] is None and form['desired'].value==''


async def test_extra_role_for_preview_refreshes_code_without_opening_adjustment(user):
    api=Api()
    original=api.request
    async def request(method,path,**kwargs):
        result=await original(method,path,**kwargs)
        role=kwargs['params'].get('role_id')
        result['preview']={'fields':['role'],'code':'OPS-0010' if role else None}
        return result
    api.request=request
    @ui.page('/counter-role')
    async def page():
        set_locale_context('en','UTC')
        set_active_messages({})
        await counter_dialog(api=api,row=definition(pattern='{ROLE_CODE}-{SERIAL}'),
            active=lambda:True,on_error=str,direction=lambda:'ltr',
            bind_relationship=build_relationship_selector(api,error_message=str),
            scope_browsers={},working_timezone='UTC')
    await user.open('/counter-role')
    await user.should_see('Choose the remaining fields to see the full code.')
    role=next(iter(user.find(ui.select).elements))
    role.set_options({23:'OPS · Operations'},value=23)
    await user.should_see('OPS-0010')
    role.set_value(None)
    await user.should_see('Choose the remaining fields to see the full code.')
    await user.should_not_see('OPS-0010')
    assert [kwargs['params'].get('role_id') for _,_,kwargs in api.calls]==[None,23,None]


async def test_viewing_code_and_closing_with_an_unsubmitted_edit_only_reads_counter(user):
    api=Api()
    @ui.page('/view-next-code')
    async def page():
        set_locale_context('en','UTC')
        set_active_messages({})
        await counter_dialog(api=api,row=definition(),active=lambda:True,on_error=str,direction=lambda:'ltr',
            bind_relationship=None,scope_browsers={},working_timezone='UTC')
    await user.open('/view-next-code')
    await user.should_see('R10')
    user.find('Change next number').click()
    await user.should_see('New next number')
    user.find('New next number').type('501')
    user.find('Reason for change *').type('Unused draft')
    dialog=next(iter(user.find(ui.dialog).elements))
    user.find(ui.button,content='Close').click()
    assert not dialog.value
    assert [method for method,_,_ in api.calls]==['GET']


async def test_late_counter_response_cannot_overwrite_a_different_year(user):
    api=Api()
    original=api.request
    pending=asyncio.Event()
    started=asyncio.Event()
    async def request(method,path,**kwargs):
        result=await original(method,path,**kwargs)
        if kwargs['params']['period_bucket']=='2001-01-01':
            started.set()
            await pending.wait()
            result['next_number']='404'
        return result
    api.request=request
    holder={}
    @ui.page('/annual-counter')
    async def page():
        set_locale_context('en','UTC')
        set_active_messages({})
        holder['form']=await counter_dialog(api=api,row=definition(reset_frequency='yearly'),
            active=lambda:True,on_error=str,direction=lambda:'ltr',bind_relationship=None,
            scope_browsers={},working_timezone='Asia/Dubai')
    await user.open('/annual-counter')
    form=holder['form']
    form['period'].value='2001'
    await asyncio.wait_for(started.wait(),1)
    form['period'].value='2030'
    await user.should_see('Next serial number · 10')
    pending.set()
    await asyncio.sleep(.03)
    assert form['state']['loaded']['key']['period_bucket']=='2030-01-01'
    await user.should_not_see('Next serial number · 404')
    form['period'].value=''
    await user.should_see('Enter a four-digit year.')
    assert form['state']['loaded'] is None


@pytest.mark.parametrize('language',['en','ar'])
@pytest.mark.parametrize('applicability',['all','untyped','type'])
async def test_applies_to_selector_sends_the_exact_population_and_clears_old_types(user,language,applicability):
    api,form,_,_=await open_dialog(user,language=language)
    form['controls']['name'].value='Scoped record numbers'
    form['controls']['max_code_length'].value='128'
    control=next(v for v in user.find(ui.select).elements if v.label==(AR['code_generation.ui.applies_to'] if language=='ar' else 'Applies to'))
    assert set(control.options)=={'all','untyped','type'}
    control.value=applicability
    await asyncio.sleep(.03)
    owners=[v for v in user.find(ui.select).elements if v.label==(AR['code_generation.ui.type'] if language=='ar' else 'Type')]
    if applicability=='type':
        assert len(owners)==1
        mark(user,form['save_button']).click();await asyncio.sleep(.02)
        assert not any(m=='POST' and p==BASE for m,p,_ in api.calls)
        owners[0].set_options({7:'Type007'},value=7)
        await asyncio.sleep(.04)
    else:assert not owners
    mark(user,form['save_button']).click();await asyncio.sleep(.03)
    body=next(v['json'] for m,p,v in api.calls if m=='POST' and p==BASE)
    assert body['applies_to']==applicability
    assert body['type_id']==(7 if applicability=='type' else None)


@pytest.mark.parametrize('language',['en','ar'])
async def test_editing_selected_type_to_untyped_clears_type_and_preserves_reason_rules(user,language):
    api,form,_,_=await open_dialog(user,language=language,row=definition(type_id=7,
        target_snapshot={'type_name':'Type007'}))
    control=next(v for v in user.find(ui.select).elements if v.label==(AR['code_generation.ui.applies_to'] if language=='ar' else 'Applies to'))
    assert control.value=='type'
    control.value='untyped';await asyncio.sleep(.03)
    assert form['target']['type'] is None
    assert not [v for v in user.find(ui.select).elements if v.label==(AR['code_generation.ui.type'] if language=='ar' else 'Type')]
    mark(user,form['save_button']).click();await asyncio.sleep(.02)
    assert not any(m=='PUT' for m,_,_ in api.calls)
    form['controls']['reason'].value='Separate untyped numbering'
    mark(user,form['save_button']).click();await asyncio.sleep(.03)
    request=next(v for m,_,v in api.calls if m=='PUT')
    assert request['json']['applies_to']=='untyped' and request['json']['type_id'] is None
    assert request['headers']['X-Change-Reason']=='Separate untyped numbering'


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_retired_generator_opens_read_only_settings_and_history(user, language):
    api = Api()
    row = definition(status="retired", type_id=13, field_id=17, primary_field=None,
                     target_snapshot={"field_name": "Employee code", "type_name": "Employee",
                                      "applies_to": "type"})
    api.rows = [row]
    @ui.page('/retired-generator')
    async def page():
        set_locale_context(language, 'UTC')
        set_active_messages(AR if language == 'ar' else {})
        view = await code_generation_page(api=api, container=ui.column(), active=lambda: True,
            on_error=str, bind_relationship=build_relationship_selector(api,error_message=str),
            render_history=lambda events, host: None, can_audit=lambda: True)
        await view['edit'](row)

    await user.open('/retired-generator')
    await user.should_see('Employee code')
    await user.should_see('R{SERIAL}')
    def label(key):
        return AR['code_generation.ui.' + key] if language == 'ar' else t(key)
    await user.should_not_see(kind=ui.button, content=label('save'))
    await user.should_not_see(kind=ui.button, content=label('set_next_number'))
    user.find(kind=ui.expansion, content=label('history')).elements.pop().open()
    await asyncio.sleep(.03)
    api.history.assert_awaited_once()
    user.find(kind=ui.expansion, content=label('saved_counters')).elements.pop().open()
    await user.should_see(label('no_used_periods'))
    counters = user.find(kind=ui.expansion, content=label('saved_counters')).elements.pop()
    counters.close()
    api.saved_counters = [
        dict(scope_kind='classification', scope_id=45,
             classification={'scheme_code':'SA','code':'1242','title':'متابعة الدعاوى القضائية'},
             reset_frequency='yearly', period_bucket='2026-01-01', last_serial='2', forward_next=None),
        dict(scope_kind='classification', scope_id=83, reset_frequency='monthly',
             period_bucket='2025-12-01', last_serial=None, forward_next='51'),
        dict(scope_kind='parent_aggregation', scope_id=14, reset_frequency='never',
             parent_aggregation={'aggregation_number':'HR-100','title':'Personnel files'},
             period_bucket='0001-01-01', last_serial='7', forward_next=None),
        dict(scope_kind='org_unit', scope_id=26, reset_frequency='never',
             org_unit={'code':'FIN','name':'الشؤون المالية'}, period_bucket='0001-01-01',
             last_serial='3', forward_next=None),
    ]
    counters.open()
    await user.should_see('SA / 1242')
    await user.should_see('متابعة الدعاوى القضائية')
    await user.should_see('#83')
    for value in ('HR-100', 'Personnel files', 'FIN', 'الشؤون المالية'):
        await user.should_see(value)
    for value in ('#14', '#26', '0001-01-01'):
        await user.should_not_see(value)
    for key, value in [('counter_year','2026'), ('last_serial','2'),
                       ('counter_month','2025-12'), ('next_number','51')]:
        caption = next(v for v in counters.descendants() if isinstance(v, ui.label) and v.text == label(key))
        assert value in [v.text for v in caption.parent_slot.parent if isinstance(v, ui.label)]
    await user.should_not_see('#45')
    assert all(method == 'GET' for method, path, args in api.calls)


@pytest.mark.parametrize('language', ['en', 'ar'])
async def test_aggregation_locations_are_only_offered_as_pattern_inputs(user, language):
    row = definition(kind='aggregation', primary_field='title')
    _, form, _, _ = await open_dialog(user, language=language, row=row)
    selects = [control for control in form['dialog'].descendants() if isinstance(control, ui.select)]
    target = next(control for control in selects if 'aggregation_number' in control.options)
    placeholder = next(control for control in selects if 'SERIAL' in control.options)
    assert set(target.options) == {'aggregation_number', 'title', 'description'}
    assert {'PRIMARY.ASSIGNED_LOCATION', 'PRIMARY.CURRENT_LOCATION'} <= set(placeholder.options)
    assert 'PRIMARY.TITLE' not in placeholder.options


@pytest.mark.parametrize('language', ['en', 'ar'])
async def test_text_sources_offer_eligible_fields_and_update_simulation_inputs(user, language):
    row = definition(type_id=5, pattern='{TYPE.OFFICE}/{PRIMARY.TITLE}/{SERIAL}', enabled=True)
    api, form, _, _ = await open_dialog(user, language=language, row=row)
    controls = form['controls']
    picker = next(v for v in form['dialog'].descendants() if isinstance(v, ui.select)
                  and 'PRIMARY.TITLE' in v.options)
    assert 'PRIMARY.RECORD_NUMBER' not in picker.options
    assert 'PRIMARY.DESCRIPTION' in picker.options
    await user.should_see(AR['code_generation.ui.insert_type_source'] if language == 'ar' else 'Insert type field')
    form['tabs'].value = 'preview'
    inputs = [v for v in form['dialog'].descendants() if isinstance(v, ui.input) and v.props.get('label') == '{TYPE.OFFICE}']
    assert len(inputs) == 2
    inputs[0].value = 'East'
    inputs[1].value = 'West'
    with form['dialog']:
        await form['preview']()
    body = next(v['json'] for _, p, v in api.calls if p == BASE + '/preview')
    assert body['context_a']['source_values'] == {'TYPE.OFFICE':'East','PRIMARY.TITLE':'A'}
    assert body['context_b']['source_values'] == {'TYPE.OFFICE':'West','PRIMARY.TITLE':'B'}
    controls['pattern'].value = '{{TYPE.OFFICE}}/{PRIMARY.TITLE}/{SERIAL}'
    assert all(v.is_deleted for v in inputs)


async def test_next_code_uses_entered_text_without_adjusting_counter(user):
    calls = []
    async def request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        text = kwargs.get('json', {}).get('source_values', {}).get('PRIMARY.TITLE')
        return {'version': 0, 'next_number': '10', 'preview': {
            'fields': [], 'source_tokens': ['PRIMARY.TITLE'], 'code': text + '/10' if text else None}}
    @ui.page('/counter-text')
    async def page():
        set_active_messages({})
        await counter_dialog(api=SimpleNamespace(request=request), row=definition(pattern='{PRIMARY.TITLE}/{SERIAL}'),
            active=lambda:True, on_error=str, direction=lambda:'ltr',
            bind_relationship=None, scope_browsers={}, working_timezone='UTC')
    await user.open('/counter-text')
    user.find('{PRIMARY.TITLE}').type('Budget')
    await user.should_see('Budget/10')
    assert calls[-1][1].endswith('/counter/preview')
    assert calls[-1][2]['json']['source_values'] == {'PRIMARY.TITLE': 'Budget'}
    assert not any(path.endswith('/advance') for _, path, _ in calls)


@pytest.mark.parametrize('language', ['en', 'ar'])
async def test_applicability_guide_opens_and_closes_without_changing_form(user, language):
    _, form, _, _ = await open_dialog(user, language=language)
    label = lambda key: AR['code_generation.ui.' + key] if language == 'ar' else {
        'precedence_title': 'Which generator applies?', 'close': 'Close'}[key]
    button = next(b for b in user.find(ui.button).elements
                  if b.props.get('aria-label') == label('precedence_title'))
    guide = next(d for d in user.find(ui.dialog).elements if d.props.get('aria-labelledby'))
    assert not guide.value
    mark(user, button).click()
    assert guide.value
    await user.should_see('INV-1')
    await user.should_see('UNT-1')
    await user.should_see('REG-1')
    close = next(e for e in guide.descendants() if isinstance(e, ui.button) and e.text == label('close'))
    mark(user, close).click()
    assert not guide.value
    assert form['dialog'].value and form['target']['applies_to'] == 'all'


@pytest.mark.parametrize('language', ['en', 'ar'])
async def test_checker_shows_winner_and_general_name_then_refreshes_on_kind_change(user, language):
    calls = []

    async def read(method, path, *, params):
        assert (method, path) == ('GET', BASE + '/effective')
        calls.append(dict(params))
        return {'total': 1, 'items': [{
            'primary_field': params['kind'] + '_number', 'field_id': None, 'generator_id': 12,
            'generator_name': 'Untyped register', 'applies_to': 'untyped', 'general_name': 'General register'}]}

    @ui.page('/effective-generators')
    async def show():
        from types import SimpleNamespace
        from frontend.webui.code_generator_administration import effective_generator_dialog
        set_locale_context(language, 'UTC')
        set_active_messages(AR if language == 'ar' else {})
        await effective_generator_dialog(SimpleNamespace(request=read),
                                         lambda: True, str, lambda: 'rtl' if language == 'ar' else 'ltr')

    await user.open('/effective-generators')
    table, = user.find(ui.table).elements
    assert table.rows[0]['generator_name'] == 'Untyped register'
    assert 'General register' in table.rows[0]['reason']
    kind = next(s for s in user.find(ui.select).elements if 'aggregation' in s.options)
    kind.value = 'aggregation'
    await asyncio.sleep(.03)
    assert table.rows[0]['primary_field'] == 'aggregation_number'
    assert [(p['kind'], p['limit'], p['offset']) for p in calls] == [('record',25,0), ('aggregation',25,0)]
