"""Saved-query restoration, sharing controls, unsaved guard and administration."""
from uuid import uuid4
import subprocess
import json
from urllib.parse import parse_qs
from selenium.webdriver.common.keys import Keys
from tools.check_webui_browser import plain


def saved_search_dialog(page):
    card = page.one('.q-dialog__inner > .q-card')
    # Wait for the dialog's scale transition before targeting a button inside it.
    page.wait.until(lambda _: page.driver.execute_script('''
        const dialog = arguments[0].parentElement;
        return ![...dialog.classList].some(name => name.endsWith('-enter-active')) &&
               !dialog.getAnimations().some(animation => animation.playState === 'running');
    ''', card))
    return card


def open_named(page, name):
    page.click(page.t('webui.select_advanced_search.button.open_saved_search_8bef667f'))
    dialog = saved_search_dialog(page)
    card = page.wait.until(lambda _: next((c for c in page.visible('.q-card',dialog)
        if any(plain(label.text)==name for label in c.find_elements('css selector','.font-semibold'))), False))
    page.click(page.t('webui.load_saved_page.button.open_2606a7e0'),card)
    page.wait.until(lambda _:not page.visible('.q-dialog__inner > .q-card'))


def result_ids(page, resource):
    prefix = f'compact-result-{resource}-'
    return [int(e.get_attribute('id').removeprefix(prefix)) for e in page.visible('.compact-result-item')]


def check_advanced_search(page):
    roles=page.api.get('/api/v1/saved-searches/audience-options/roles',params={'q':'admin','limit':25,'offset':0});roles.raise_for_status()
    role=roles.json()['items'][0]['id']
    payload={'name':'Browser saved query','category':'Regression','description':'Synthetic search fixture','audience_mode':'shared','role_ids':[role],'org_unit_ids':[],
             'definition':{'schema_version':1,'resource_type':'record','max_results':1000,'request':{'where':{'and':[{'field':'title','operator':'contains_ci','value':'Test'}]},'sort':[{'field':'id','direction':'asc'}],'limit':25,'offset':0}}}
    subprocess.run([page.args.api_python,'-c',"""
import os,psycopg,sys,json
from psycopg.types.json import Jsonb
from psycopg.conninfo import conninfo_to_dict
url=os.environ['DATABASE_URL'];assert conninfo_to_dict(url)['dbname'].startswith('erms_webui_test_')
with psycopg.connect(url) as c:
 c.execute("SELECT set_config('app.event_source','seeding',true)")
 payload=json.loads(sys.argv[1])
 owner=c.execute("SELECT id FROM users WHERE email='admin@test.invalid'").fetchone()[0]
 saved=c.execute("INSERT INTO saved_searches(owner_user_id,name,category,description,resource_type,definition,audience_mode,date_created,date_updated) VALUES(%s,%s,%s,%s,'record',%s,'shared','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z') RETURNING id",(owner,payload['name'],payload['category'],payload['description'],Jsonb(payload['definition']))).fetchone()[0]
 c.execute("INSERT INTO saved_search_role_grants(saved_search_id,role_id) VALUES(%s,%s)",(saved,payload['role_ids'][0]))
""",json.dumps(payload)],check=True,timeout=30)
    def click(key,scope=None):page.click(page.t(key),scope)
    def dialog():return page.one('.q-dialog__inner > .q-card')
    def closed():page.wait.until(lambda _:not page.visible('.q-dialog__inner > .q-card'))
    def capture(name):page.capture('advanced-'+name+'-'+page.language)
    value='webui.render_condition.input.value_8dc59edc'
    for language in ('en','ar'):
        if language=='ar':page.settings();page.language_change('ar')
        with page.check('saved search opens, executes and retains sharing controls'):
            page.drawer('advanced_search');page.one('.advanced-search-page');url=page.driver.current_url;history=page.driver.execute_script('return history.length')
            click('webui.select_advanced_search.button.open_saved_search_8bef667f');d=saved_search_dialog(page);page.see('Browser saved query');capture('saved-list')
            click('webui.load_saved_page.button.open_2606a7e0',d);closed();page.wait.until(lambda _:page.field(page.t(value)).get_attribute('value')=='Test')
            field=page.field(page.t(value));page.activate(field);field.send_keys(Keys.TAB);active=page.driver.switch_to.active_element
            assert active.text=='cancel' and active.get_attribute('role')=='button';active.send_keys(Keys.TAB);active=page.driver.switch_to.active_element
            assert plain(active.get_attribute('aria-label'))==page.t('webui.render_condition.accessible_name.negate_condition_0ee5684b')
            page.report.setdefault('focus',[]).append({'language':language,'sequence':['criterion value','clear','negate']});capture('builder')
            click('webui.select_advanced_search.button.search_97989f23',page.one('.advanced-search-submit-row'));page.wait.until(lambda _:page.visible('.compact-result-item'));capture('results')
            metadata = page.one('.compact-result-meta', scope=page.visible('.compact-result-item')[0])
            assert page.driver.execute_script(
                'const s = getComputedStyle(arguments[0]); return [s.alignItems, s.flexWrap, s.direction]',
                metadata) == ['center', 'nowrap', 'rtl' if language == 'ar' else 'ltr']
            click('webui.open_aggregation.button.edit_metadata_3ee4d255');d=dialog();page.see(page.t('webui.saved_audience.roles_help'));capture('sharing')
            click('webui.save_search.button.cancel_6ad2d1bd',d);closed()
        with page.check('unsaved guard, retained editing, discard and administration destination'):
            page.fill(page.t(value),'Changed fixture');page.drawer('dashboard');d=dialog();capture('guard')
            click('webui.confirm_discard_changes.button.keep_editing_965cc0ca',d);closed();assert page.field(page.t(value)).get_attribute('value')=='Changed fixture'
            page.drawer('dashboard');click('webui.confirm_discard_changes.button.discard_changes_81df7dc9',dialog());closed();page.one('.dashboard-overview-primary')
            page.click(page.t('privilege.search.saved_search.administrator.name'));page.see('Browser saved query');capture('administration')
            edit=next(b for b in page.visible('.erms-card button') if any(i.text=='edit' for i in b.find_elements('css selector','.q-icon')));page.activate(edit)
            page.one('.advanced-search-page');page.wait.until(lambda _:page.field(page.t(value)).get_attribute('value')=='Test');capture('administration-open')
            assert page.driver.current_url==url and page.driver.execute_script('return history.length')==history
            page.errors();page.settings()

    def read_saved(identifier):
        response=page.api.get(f'/api/v1/saved-searches/{identifier}');response.raise_for_status()
        return response.json()
    def expected_results(identifier):
        response=page.api.post(f'/api/v1/saved-searches/{identifier}/execute',json={'limit':25,'offset':0})
        response.raise_for_status();return response.json()
    for language in ('en','ar'):
        if page.language!=language:page.settings();page.language_change(language)
        for resource in ('records','aggregations'):
            with page.check(f'bare-condition {resource} reopen, clean execution, edit, save and reopen'):
                name=f'Bare {resource} {language}'
                leaf={'field':'title','operator':'contains_ci','value':'Test'}
                request={'name':name,'category':'Regression','description':'Bare-condition regression fixture',
                    'audience_mode':'private','role_ids':[],'org_unit_ids':[],
                    'definition':{'schema_version':1,'resource_type':resource[:-1],'max_results':1000,
                        'request':{'where':leaf,'sort':[{'field':'id','direction':'asc'}],'limit':25,'offset':0}}}
                response=page.api.post('/api/v1/saved-searches',json=request);response.raise_for_status();saved=response.json()
                identifier=saved['id'];assert saved['definition']['request']['where']==leaf
                expected=expected_results(identifier);assert expected['items']
                page.drawer('advanced_search');page.one('.advanced-search-page');open_named(page, name)
                page.wait.until(lambda _:page.field(page.t(value)).get_attribute('value')=='Test')
                assert read_saved(identifier)['definition']==saved['definition']
                assert read_saved(identifier)['version']==saved['version']
                capture(f'bare-{resource}-opened')
                # Merely opening the saved query must not create a discard prompt.
                page.drawer('dashboard');page.one('.dashboard-overview-primary')
                assert not page.visible('.q-dialog__inner > .q-card')
                page.drawer('advanced_search');page.one('.advanced-search-page')
                started=len(page.events())
                click('webui.select_advanced_search.button.search_97989f23',page.one('.advanced-search-submit-row'))
                page.wait.until(lambda _:result_ids(page, resource)==[item['id'] for item in expected['items']])
                assert any(e['path']==f'/api/v1/saved-searches/{identifier}/execute' and e['status']==200 for e in page.events()[started:])
                edited=expected['items'][0]['title'];assert edited!='Test'
                page.fill(page.t(value),edited)
                click('webui.refresh_saved_actions.text.update_saved_search_31788e51')
                page.wait.until(lambda _:read_saved(identifier)['version']>saved['version'])
                page.wait.until(lambda _:page.button(page.t('webui.refresh_saved_actions.text.update_saved_search_31788e51')).is_enabled())
                updated=read_saved(identifier)
                assert updated['definition']['request']['where']=={'and':[dict(leaf,value=edited)]}
                assert updated['definition']['resource_type']==saved['definition']['resource_type']
                assert updated['definition'].get('max_results')==saved['definition'].get('max_results')
                assert updated['audience_mode']==saved['audience_mode'] and updated['owner_user_id']==saved['owner_user_id']
                open_named(page, name)
                page.wait.until(lambda _:page.field(page.t(value)).get_attribute('value')==edited)
                expected=expected_results(identifier)
                click('webui.select_advanced_search.button.search_97989f23',page.one('.advanced-search-submit-row'))
                page.wait.until(lambda _:result_ids(page, resource)==[item['id'] for item in expected['items']])
                capture(f'bare-{resource}-saved-reopened');page.errors()
                page.report.setdefault('bare_condition_reopening',[]).append({'resource':resource,'language':language,
                    'stored_definition_unchanged_on_open':True,'clean_navigation':True,
                    'saved_execution_matches_api':True,'edited_value_retained':True,
                    'before_version':saved['version'],'after_version':updated['version']})
                page.settings()
    response=page.api.post('/api/v1/aggregations/search',json={
        'where':{'field':'aggregation_number','operator':'eq','value':'TEST-AGG'},'limit':1,
    })
    response.raise_for_status()
    classification_id=response.json()['items'][0]['classification_id']
    fixture_ids=[]
    for i in range(27):
        response=page.api.post('/api/v1/aggregations', headers={'Idempotency-Key': str(uuid4()), 'X-Event-Source': 'seeding'},json={
            'aggregation_number':f'PAGEGUARD-{i:02}','title':f'Pageguard fixture {i:02}',
            'classification_id':classification_id,'medium':'physical','date_opened':'2026-01-01T00:00:00Z',
        })
        response.raise_for_status()
        fixture_ids.append(response.json()['id'])
    response=page.api.post('/api/v1/saved-searches',json={
        'name':'Pagination draft fixture','audience_mode':'private',
        'definition':{'schema_version':1,'resource_type':'aggregation','max_results':1000,'request':{
            'where':{'field':'title','operator':'contains_ci','value':'Pageguard fixture'},
            'sort':[{'field':'id','direction':'asc'}],'limit':25,'offset':0,
        }},
    })
    response.raise_for_status()
    paging_query_id=response.json()['id']
    for language in ('en','ar'):
        if page.language!=language:
            page.settings();page.language_change(language)
        with page.check('advanced paging keeps the submitted saved query until Search is clicked'):
            page.drawer('advanced_search');page.one('.advanced-search-page')
            open_named(page, 'Pagination draft fixture')
            search='webui.select_advanced_search.button.search_97989f23'
            next_page='webui.select_advanced_search.accessible_name.next_page_d75b42e2'
            click(search,page.one('.advanced-search-submit-row'))
            page.wait.until(lambda _:result_ids(page, 'aggregations')==fixture_ids[:25])
            page.fill(page.t(value),'Pageguard fixture 26')
            started=len(page.events())
            click(next_page)
            page.wait.until(lambda _:result_ids(page, 'aggregations')==fixture_ids[25:])
            requests=page.events()[started:]
            assert [e['path'] for e in requests if e['method']=='POST']==[
                f'/api/v1/saved-searches/{paging_query_id}/execute',
            ]
            assert page.field(page.t(value)).get_attribute('value')=='Pageguard fixture 26'
            capture('pending-criteria-page-two')
            started=len(page.events())
            click(search,page.one('.advanced-search-submit-row'))
            page.wait.until(lambda _:result_ids(page, 'aggregations')==fixture_ids[-1:])
            assert [e['path'] for e in page.events()[started:] if e['method']=='POST']==['/api/v1/aggregations/advanced-search']
            assert not page.button(page.t(next_page)).is_enabled()
            click('webui.select_advanced_search.button.reset_507afbb7',page.one('.advanced-search-submit-row'))
            page.errors()
    check_saved_search_list_paging(page)
    check_restricted_saved_summary(page)
    assert not [e for e in page.events() if e['status'] is None or e['status']>=400]


def check_saved_search_list_paging(page):
    for index in range(27):
        response=page.api.post('/api/v1/saved-searches',json={
            'name':f'SavedPickerFixture {index:02}','audience_mode':'private',
            'definition':{'schema_version':1,'resource_type':'record','max_results':1000,'request':{
                'where':{'field':'title','operator':'contains_ci','value':'Test'},
                'sort':[{'field':'id','direction':'asc'}],'limit':25,'offset':0,
            }},
        })
        response.raise_for_status()
    query='SavedPickerFixture'
    draft='SavedPickerFixture 26'
    path='/api/v1/saved-searches'
    for language in ('en','ar'):
        if page.language!=language:
            page.settings();page.language_change(language)
        label=page.t('webui.open_saved_search_dialog.input.search_saved_searches_3352fa10')
        next_label=page.t('webui.open_saved_search_dialog.button.next_ba38d6aa')
        previous_label=page.t('webui.open_saved_search_dialog.button.previous_f6a88eee')
        apply_label=page.t('webui.open_saved_search_dialog.button.apply_filters_63a71659')
        range_text=page.t('webui.load_saved_page.text.start_value_of_total_eed8d817')

        def check_read(action, *, endpoint, term, offset, scope=None):
            started=len(page.events())
            action()
            def reads():
                return [e for e in page.events()[started:] if e['path']==endpoint and e['method']=='GET']
            page.wait.until(lambda _:bool(reads()))
            end,total=(1,1) if term==draft else (27 if offset else 25,27)
            page.see(range_text.format(start=offset+1,value=end,total=total))
            result=reads()
            assert len(result)==1 and result[0]['status']==200
            params=parse_qs(result[0]['query'])
            assert params['q']==[term] and params['offset']==[str(offset)] and params['limit']==['25']
            if scope:
                assert params['scope']==[scope]

        with page.check('saved-search chooser pages the applied query until Enter'):
            page.drawer('advanced_search');page.one('.advanced-search-page')
            page.click(page.t('webui.select_advanced_search.button.open_saved_search_8bef667f'))
            dialog=saved_search_dialog(page)
            page.fill(label,query)
            check_read(lambda:page.field(label).send_keys(Keys.ENTER),endpoint=path,term=query,offset=0,scope='all')
            page.fill(label,draft)
            check_read(lambda:page.click(next_label,dialog),endpoint=path,term=query,offset=25,scope='all')
            assert page.field(label).get_attribute('value')==draft
            page.capture('saved-chooser-pending-filter-'+language)
            mine=page.one('[role=tab]',page.t('webui.open_saved_search_dialog.tab.mine_74806472'),scope=dialog)
            check_read(lambda:page.activate(mine),endpoint=path,term=query,offset=0,scope='owned')
            assert page.field(label).get_attribute('value')==draft
            check_read(lambda:page.field(label).send_keys(Keys.ENTER),endpoint=path,term=draft,offset=0,scope='owned')
            assert not page.button(next_label,dialog).is_enabled()
            page.field(label).send_keys(Keys.ESCAPE)
            page.wait.until(lambda _:not page.visible('.q-dialog__inner > .q-card'))

        with page.check('saved-search administration pages the applied query until Apply'):
            page.click(page.t('privilege.search.saved_search.administrator.name'))
            endpoint=path+'/administration'
            page.fill(label,query)
            check_read(lambda:page.click(apply_label),endpoint=endpoint,term=query,offset=0)
            page.fill(label,draft)
            check_read(lambda:page.click(next_label),endpoint=endpoint,term=query,offset=25)
            assert page.field(label).get_attribute('value')==draft
            page.capture('saved-administration-pending-filter-'+language)
            check_read(lambda:page.click(apply_label),endpoint=endpoint,term=draft,offset=0)
            assert not page.button(previous_label).is_enabled()
            page.errors()


def check_restricted_saved_summary(page):
    """Ordinary list reads withhold the definition, including for its owner."""
    subprocess.run([page.args.api_python, "-c", """
import os, psycopg
from psycopg.types.json import Jsonb
from psycopg.conninfo import conninfo_to_dict
url = os.environ["DATABASE_URL"]
assert conninfo_to_dict(url)["dbname"].startswith("erms_webui_test_")
with psycopg.connect(url) as c:
    c.execute("SELECT set_config('app.event_source','seeding',true)")
    owner = c.execute("SELECT id FROM users WHERE email='admin@test.invalid'").fetchone()[0]
    c.execute("UPDATE roles SET is_information_governance=false WHERE id IN (SELECT role_id FROM user_role_assignments WHERE user_id=%s)", (owner,))
    t = c.execute("INSERT INTO resource_types(kind,name) VALUES ('record','Withheld catalogue name') RETURNING id").fetchone()[0]
    definition = {"schema_version":1,"resource_type":"record","request":{"where":{"field":"type_id","operator":"eq","value":t},"limit":25}}
    c.execute("INSERT INTO saved_searches(owner_user_id,name,resource_type,definition,audience_mode) VALUES (%s,'Restricted browser summary','record',%s,'private')",(owner,Jsonb(definition)))
"""],check=True,timeout=30)
    for language in ("en","ar"):
        with page.check("restricted saved search shows an explanation and disables Open in " + language):
            if page.language != language:
                page.settings()
                page.language_change(language)
            page.drawer("advanced_search")
            page.click(page.t("webui.select_advanced_search.button.open_saved_search_8bef667f"))
            dialog = saved_search_dialog(page)
            card = page.wait.until(lambda _: next((c for c in page.visible(".q-card",dialog)
                if any(plain(v.text) == "Restricted browser summary" for v in c.find_elements("css selector",".font-semibold"))),False))
            assert page.t("saved_search.error.type_forbidden") in card.text
            assert not page.button(page.t("webui.load_saved_page.button.open_2606a7e0"),card).is_enabled()
            assert "Withheld catalogue name" not in dialog.text
            page.capture("restricted-saved-summary-" + language)
            page.driver.switch_to.active_element.send_keys(Keys.ESCAPE)
            page.wait.until(lambda _:not page.visible(".q-dialog__inner > .q-card"))
            page.errors()


def check_location_conditions(page):
    """Check selection, paging, restoration and operator changes in both directions."""
    def space(address):
        response = page.api.get('/api/v1/physical-spaces/find', params={'q':address, 'spaces_only':True})
        response.raise_for_status()
        return response.json()['direct']['id']

    first = space('LOOKUP/RM1/SH1')
    other = space('LOOKUP/RM10/SH7')
    expected = {}
    for resource, field in [('records','effective_current_location'), ('aggregations','effective_assigned_location')]:
        number = '2026/047/EN' if resource == 'records' else 'PACK-en'
        match = page.api.post(f'/api/v1/{resource}/advanced-search', json={'where': {
            'field': resource[:-1] + '_number', 'operator': 'eq', 'value': number}})
        match.raise_for_status()
        assert match.json()['total'] == 1
        expected[resource] = [match.json()['items'][0]['id']]
        name = 'Location ' + resource
        saved = page.api.post('/api/v1/saved-searches', json={'name': name, 'audience_mode': 'private',
            'definition': {'resource_type':resource[:-1], 'request': {'where': {
                'field':field, 'operator':'in', 'value':[first,other]}}}})
        saved.raise_for_status()

    def entry(address):
        return page.wait.until(lambda _: next((button for button in page.visible('[data-space-option]')
            if plain(button.get_attribute("aria-label")).endswith(" · " + address)), False), address)

    def pick():
        page.activate(page.one('[data-browse-spaces]'))
        dialog = page.one('[data-space-search-dialog]')
        entry('LOOKUP')
        return dialog

    def option(address):
        page.activate(entry(address))

    def operator(key):
        select = page.visible('.advanced-search-condition .q-select')[2]
        page.activate(select)
        # The Arabic negative labels end with the complete positive label.
        label = page.t('advanced_search.operator.' + key)
        choice = page.wait.until(lambda _: next((item for item in page.visible('.q-menu .q-item')
                                                 if plain(item.text) == label), False))
        page.activate(choice)
        page.wait.until(lambda _:not page.visible('.q-menu'))

    def closed():
        page.wait.until(lambda _: not page.visible('[data-space-search-dialog]'))

    def check_order(dialog):
        layout = page.driver.execute_script("""
            const card = arguments[0], option = card.querySelector('[data-space-option]');
            const header = card.firstElementChild, icon = option.querySelector('i');
            const before = element => element.getBoundingClientRect().left;
            const button = card.querySelector('[data-select-branch]');
            return {width: innerWidth, direction: getComputedStyle(card).direction,
                    header: getComputedStyle(header).flexDirection,
                    line: getComputedStyle(icon.parentElement).flexDirection,
                    titleX: before(header.firstElementChild), closeX: before(header.lastElementChild),
                    iconX: before(icon), addressX: before(option.querySelector('[dir=ltr]')),
                    selectX: before(button)};
        """, dialog)
        page.report.setdefault('location_layout', []).append(layout)
        rtl = page.language == 'ar'
        assert layout['direction'] == ('rtl' if rtl else 'ltr'), layout
        assert (layout['titleX'] > layout['closeX']) == rtl, layout
        assert (layout['iconX'] > layout['addressX']) == rtl, layout
        assert (layout['addressX'] > layout['selectX']) == rtl, layout

    for language in ('en','ar'):
        if page.language != language:
            page.settings()
            page.language_change(language)
        for resource in ('records','aggregations'):
            with page.check('Location picker and hierarchy · '+language+' · '+resource):
                page.drawer('advanced_search')
                page.one('.advanced-search-page')
                open_named(page, 'Location ' + resource)
                page.wait.until(lambda _: 'LOOKUP/RM1/SH1' in page.one('[data-browse-spaces]').text)
                dialog = pick()
                option('LOOKUP')
                option('LOOKUP/RM1')
                entry('LOOKUP/RM1/SH1')
                page.click(page.t('spaces.ui.next'),dialog)
                option('LOOKUP/RM1/SH7')
                page.activate(page.one('[data-apply-spaces]'))
                closed()
                page.wait.until(lambda _: '+2' in page.one('[data-browse-spaces]').text)
                operator('is_within')
                dialog = pick()
                query = page.field(page.t('spaces.ui.search_space_address'))
                page.activate(query)
                query.send_keys('RM1',Keys.ENTER)
                entry('LOOKUP/RM1')
                page.check_dialog_field_layout(dialog)
                check_order(dialog)
                page.capture('location-picker-'+resource+'-'+language,target=dialog)
                if resource == 'records' and page.args.browser == 'chrome':
                    from tools.webui_browser_shell import record_resize_notifications
                    page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                        "width":375, "height":812, "deviceScaleFactor":1, "mobile":False})
                    try:
                        page.wait.until(lambda _:page.driver.execute_script("""
                            const card = arguments[0];
                            return innerWidth === 375 && card.scrollWidth <= card.clientWidth + 1 &&
                                card.getBoundingClientRect().width <= innerWidth;
                        """, dialog))
                        page.check_dialog_field_layout(dialog)
                        check_order(dialog)
                        page.capture('location-picker-narrow-'+language,target=dialog)
                    finally:
                        page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
                        page.driver.execute_async_script("""
                            const done = arguments[0];
                            requestAnimationFrame(() => requestAnimationFrame(() => done()));
                        """)
                        record_resize_notifications(page)
                item = entry('LOOKUP/RM1')
                page.activate(page.one('[data-select-branch]',scope=item.find_element('xpath','..')))
                closed()
                page.one('[data-browse-spaces]','LOOKUP/RM1')
                page.click(page.t('webui.select_advanced_search.button.search_97989f23'),
                           page.one('.advanced-search-submit-row'))
                page.wait.until(lambda _:result_ids(page, resource) == expected[resource])
                page.activate(page.one('[data-clear-space]'))
                page.wait.until(lambda _:not page.visible('[data-clear-space]'))
                operator('is_empty')
                page.wait.until(lambda _:not page.visible('[data-browse-spaces]'))
                page.click(page.t('webui.select_advanced_search.button.reset_507afbb7'),
                           page.one('.advanced-search-submit-row'))
                page.errors()
