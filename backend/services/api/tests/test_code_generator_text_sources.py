"""Text field placeholders across configuration, inspection and final creation."""
import json

import psycopg
import pytest

from .test_aggregation_file_drop import drop
from .test_code_generator_applicability import typed
from .test_code_generator_creation_baseline import assert_staged_document, stage_document
from .test_code_generator_database import actor, c, generator
from .test_code_generator_routes import PATH, configuration, create, simulation
from .test_global_privilege_enforcement import _account, _bearer


def add_field(c, kind, owner, name, order, data_type='text', default=None):
    return c.execute("""INSERT INTO resource_type_fields(kind,type_id,name,display_order,data_type,max_length,default_value)
        VALUES (%s,%s,%s,%s,%s,%s,resource_field_decode(%s,%s::jsonb)) RETURNING id""",
        (kind, owner, name, order, data_type, 100 if data_type == 'text' else None, data_type, json.dumps(default))
    ).fetchone()['id']


@pytest.mark.parametrize('kind', ['record', 'aggregation'])
@pytest.mark.parametrize('typed_target', [False, True])
def test_item_sources_are_local_literal_and_defaulted(client, c, aggregation, kind, typed_target):
    owner = typed(c, kind)
    source = add_field(c, kind, owner, 'Employee code', 1, default='E{DD}')
    target = add_field(c, kind, owner, 'Reference', 2)
    number = kind + '_number'
    if not typed_target:
        generator(c, kind=kind, primary_field=number, pattern='GENERAL-{SERIAL}')
    generator(c, kind=kind, type_id=owner, primary_field=None if typed_target else number,
              field_id=target if typed_target else None, pattern='{PRIMARY.TITLE}/{TYPE.EMPLOYEE_CODE}/{SERIAL}')
    c.commit()
    body = {'type_id': owner, 'title': ' Budget ', 'aggregation_id' if kind == 'record' else 'parent_aggregation_id': aggregation['id']}
    if typed_target:
        body[number] = 'Manual'
    result = client.post('/api/v1/' + kind + 's', json=body)
    assert result.status_code == 201, result.text
    item = result.json()
    if typed_target:
        assert item['field_values'][str(target)] == 'Budget/E{DD}/10'
    else:
        assert item[number] == 'Budget/E{DD}/10'
    body.update(field_values={str(source): None})
    response = client.post('/api/v1/' + kind + 's', json=body)
    assert response.status_code == 422, response.text
    assert response.json()['detail']['field'] == 'TYPE.EMPLOYEE_CODE'
    assert c.execute('SELECT last_serial FROM code_generator_counters').fetchone()['last_serial'] == 10


@pytest.mark.parametrize('kind', ['record', 'aggregation'])
def test_accepted_suggestion_detects_changes_even_if_result_text_matches(client, c, aggregation, kind):
    number = kind + '_number'
    generator(c, kind=kind, primary_field=number, pattern='{PRIMARY.TITLE}{PRIMARY.DESCRIPTION}/{SERIAL}')
    c.commit()
    url = '/api/v1/number-suggestions/' + kind + 's'
    params = {'parent_aggregation_id': aggregation['id']}
    def suggest(title, description):
        response = client.post(url, params=params, json={'primary_values': {'title': title, 'description': description}})
        assert response.status_code == 200, response.text
        return response.json()
    original = suggest('A', 'BC')
    updated = suggest('AB', 'C')
    assert original['suggested_number'] == updated['suggested_number'] == 'ABC/10'
    assert original['generation_intent'] != updated['generation_intent']
    body = {'aggregation_id' if kind == 'record' else 'parent_aggregation_id': aggregation['id'],
            'title': 'AB', 'description': 'C', number: 'ABC/10', 'generation_intent': {number: original['generation_intent']}}
    path = '/api/v1/' + kind + 's'
    for override in ({}, {'description': None}):
        response = client.post(path, json={**body, **override})
        assert response.status_code == 409, response.text
        assert response.json()['detail']['code'] == 'code_generator_recommendation_conflict'
    assert c.execute('SELECT count(*) AS n FROM code_generator_counters').fetchone()['n'] == 0
    body['generation_intent'][number] = updated['generation_intent']
    result = client.post(path, json=body)
    assert result.status_code == 201, result.text
    assert result.json()[number] == updated['suggested_number']


def test_draft_with_copied_typed_suggestion_keeps_component_on_source_change(client, c, aggregation):
    owner = typed(c)
    source = add_field(c, 'record', owner, 'Office', 1, default='DXB')
    generator(c, type_id=owner, pattern='{TYPE.OFFICE}-{SERIAL}')
    c.commit()
    result = client.post('/api/v1/number-suggestions/records',
        params={'parent_aggregation_id': aggregation['id'], 'type_id': owner}, json={})
    assert result.status_code == 200, result.text
    chosen = result.json()
    assert chosen['suggested_number'] == 'DXB-10'
    draft = client.post('/api/v1/record-drafts', json={'aggregation_id': aggregation['id'],
        'title': 'Copied number', 'record_number': chosen['suggested_number'],
        'generation_intent': {'record_number': chosen['generation_intent']}}).json()
    document = stage_document(client, draft['id'], b'DXB-10')
    path = f"/api/v1/record-drafts/{draft['id']}"
    failed = client.post(path + '/commit', json={'type_id': owner, 'field_values': {str(source): 'AUH'}})
    assert failed.status_code == 409, failed.text
    assert client.get(path).json()['record_number'] == chosen['suggested_number']
    assert_staged_document(client, draft['id'], document, b'DXB-10')
    assert client.patch(path, json={'title': 'Unrelated edit'}).is_success
    saved = client.post(path + '/commit', json={'type_id': owner})
    assert saved.status_code == 201, saved.text
    assert saved.json()['record_number'] == 'DXB-10'


def test_drop_resolves_each_file_before_allocating(client, c, aggregation):
    owner = typed(c)
    source = add_field(c, 'record', owner, 'Region', 1)
    generator(c, type_id=owner, pattern='{TYPE.REGION}/{PRIMARY.TITLE}/{SERIAL}')
    c.commit()
    data = {'type_id': str(owner)}
    def submit(values):
        return drop(client, aggregation, data={**data, 'record_field_values': json.dumps([{str(source): v} for v in values])})
    failed = submit(['East', ' '])
    assert failed.status_code == 422, failed.text
    assert c.execute('SELECT count(*) AS n FROM records').fetchone()['n'] == 0
    assert c.execute('SELECT count(*) AS n FROM code_generator_counters').fetchone()['n'] == 0
    result = submit(['East', 'West'])
    assert result.status_code == 201, result.text
    assert [r['record_number'] for r in c.execute('SELECT record_number FROM records ORDER BY id')] == [
        'East/first.txt/10', 'West/second.txt/20']


def test_allowed_sources_and_field_protection(client, c):
    owner = typed(c)
    other = typed(c)
    source = add_field(c, 'record', owner, 'Prefix', 1)
    add_field(c, 'record', owner, 'Quantity', 2, data_type='integer')
    add_field(c, 'record', other, 'Other', 1)
    c.commit()
    for token, change in [('PRIMARY.RECORD_NUMBER', {}), ('PRIMARY.CURRENT_LOCATION', {}),
                           ('TYPE.PREFIX', {}), ('TYPE.PREFIX', {'type_id': other}),
                           ('TYPE.QUANTITY', {'type_id': owner}), ('TYPE.OTHER', {'type_id': owner}),
                           ('TYPE.PREFIX', {'type_id': owner, 'primary_field': None, 'field_id': source}),
                           ('PRIMARY.title', {}), ('PRIMARY..TITLE', {})]:
        response = client.post(PATH, json=configuration(pattern='{' + token + '}{SERIAL}', **change))
        assert response.status_code == 422, (token, response.text)
    row = create(client, type_id=owner, pattern='{TYPE.PREFIX}{TYPE.PREFIX}{SERIAL}', enabled=False)
    assert c.execute('SELECT field_id FROM code_generator_field_sources').fetchall() == [{'field_id': source}]
    actor(c, reason='Test source field edits')
    c.execute("UPDATE resource_type_fields SET name='Display name' WHERE id=%s", (source,))
    for statement in ["UPDATE resource_type_fields SET code='NEW' WHERE id=%s",
                      "UPDATE resource_type_fields SET data_type='integer',max_length=NULL WHERE id=%s",
                      "DELETE FROM resource_type_fields WHERE id=%s"]:
        with pytest.raises(psycopg.errors.CheckViolation, match='code_generator_field_(code_)?protected'), c.transaction():
            c.execute(statement, (source,))
    c.commit()
    response = client.post(f"{PATH}/{row['id']}/retire", headers={'If-Match': str(row['version']), 'X-Change-Reason': 'Replace prefix'})
    assert response.is_success, response.text
    assert c.execute('SELECT count(*) AS n FROM code_generator_field_sources').fetchone()['n'] == 0
    actor(c, reason='Field release')
    c.execute("DELETE FROM resource_type_fields WHERE id=%s", (source,))


def test_simulation_and_counter_sample_values_do_not_allocate(client, c, aggregation):
    row = create(client, pattern='{{TYPE.EXAMPLE}}/{PRIMARY.TITLE}/{SERIAL}')
    pattern = row['pattern']
    context = {'source_values': {'PRIMARY.TITLE': 'عقد'}}
    body = simulation(configuration=configuration(pattern=pattern), context_a=context, context_b=context)
    response = client.post(PATH + '/preview', json=body)
    assert response.is_success, response.text
    assert [v['value'] for v in response.json()['items']] == [f'{{TYPE.EXAMPLE}}/عقد/{n}' for n in (10,20,30,40,50)]
    url = f"{PATH}/{row['id']}/counter"
    preview = client.get(url, params={'include_code': True}).json()['preview']
    assert preview['source_tokens'] == ['PRIMARY.TITLE'] and preview['code'] is None
    result = client.post(url + '/preview', json=context)
    assert result.status_code == 200, result.text
    assert result.json()['preview']['code'] == '{TYPE.EXAMPLE}/عقد/10'
    assert c.execute('SELECT count(*) AS n FROM code_generator_counters').fetchone()['n'] == 0
    token, _, _ = _account(client, privileges=('record.create',))
    assert client.post(url + '/preview', json=context, headers=_bearer(token)).status_code == 403
    suggest = '/api/v1/number-suggestions/records'
    assert client.post(suggest, params={'parent_aggregation_id': aggregation['id']},
                       json={'primary_values': {'title':'X'}}, headers=_bearer(token)).status_code == 404
    client.cookies.clear()
    token, _, _ = _account(client, privileges=(), suffix='no-create')
    assert client.post(suggest, json={}, headers=_bearer(token)).status_code == 403


def test_populated_129_upgrade(c):
    import os
    from pathlib import Path
    migrations = os.environ.get('ERMS_TEST_DEFERRED_MIGRATIONS', '')
    if not migrations.endswith('130_code_generator_text_sources.sql'):
        pytest.skip('requires the populated 129-to-130 upgrade run')
    from .test_code_generator_database import initialize_counter
    old = generator(c, pattern='{{TYPE.OLD}}/{SERIAL}')
    initialize_counter(c, old['id'])
    c.execute('UPDATE code_generator_counters SET last_serial=20 WHERE generator_id=%s', (old['id'],))
    owner = typed(c)
    source = add_field(c, 'record', owner, 'Team', 1)
    c.commit()
    c.execute(Path(migrations).read_text(), prepare=False)
    saved = c.execute('SELECT pattern,version FROM code_generators WHERE id=%s', (old['id'],)).fetchone()
    assert saved == {'pattern': old['pattern'], 'version': old['version']}
    assert c.execute('SELECT last_serial FROM code_generator_counters').fetchone()['last_serial'] == 20
    assert c.execute('SELECT count(*) AS n FROM code_generator_field_sources').fetchone()['n'] == 0
    actor(c)
    new = generator(c, primary_field='description', type_id=owner, pattern='{TYPE.TEAM}/{SERIAL}')
    assert c.execute('SELECT field_id FROM code_generator_field_sources WHERE generator_id=%s', (new['id'],)).fetchone()['field_id'] == source


def test_source_length_and_missing_input_never_consume_other_generators(client, c, aggregation):
    generator(c, primary_field='record_number', pattern='{PRIMARY.DESCRIPTION}/{SERIAL}', max_code_length=10)
    generator(c, primary_field='description', pattern='DOC-{SERIAL}')
    c.commit()
    body = {'aggregation_id': aggregation['id'], 'title':'Manual title'}
    for value, expected in [(None, 'code_generator_missing_context'), ('12345678', 'code_generator_length_exceeded')]:
        response = client.post('/api/v1/records', json={**body, 'description': value})
        assert response.status_code == 422, response.text
        assert response.json()['detail']['code'] == expected
    assert c.execute('SELECT count(*) AS n FROM code_generator_counters').fetchone()['n'] == 0
    response = client.post('/api/v1/records', json={**body, 'record_number': 'MANUAL'})
    assert response.status_code == 201, response.text
    assert response.json()['record_number'] == 'MANUAL' and response.json()['description'] == 'DOC-10'


def test_counter_sample_needs_permission_to_preview_parent(client, c, aggregation):
    row = create(client, pattern='{PARENT_AGGREGATION_NUMBER}/{PRIMARY.TITLE}/{SERIAL}')
    token, _, _ = _account(client, privileges=('app.settings.manage',))
    response = client.post(f"{PATH}/{row['id']}/counter/preview",
        json={'source_values': {'PRIMARY.TITLE':'Sample'}, 'parent_aggregation_id': aggregation['id']},
        headers=_bearer(token))
    assert response.status_code == 404, response.text


def test_generator_edit_waits_for_source_before_locking_its_target(c):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep
    from .test_code_generator_routes import db
    owner = typed(c)
    field = add_field(c, 'record', owner, 'Region', 1)
    row = generator(c, type_id=owner)
    c.commit()
    with db() as editor, ThreadPoolExecutor(max_workers=1) as pool:
        actor(editor, reason='Use region')
        c.execute('SELECT id FROM resource_type_fields WHERE id=%s FOR UPDATE', (field,))
        pid = editor.info.backend_pid
        update = pool.submit(editor.execute, "UPDATE code_generators SET pattern='{TYPE.REGION}/{SERIAL}' WHERE id=%s", (row['id'],))
        try:
            deadline = monotonic() + 5
            while not c.execute('SELECT pg_backend_pid()=ANY(pg_blocking_pids(%s)) AS waiting', (pid,)).fetchone()['waiting']:
                assert monotonic() < deadline, 'Generator did not reach the locked source field'
                sleep(.02)
            assert c.execute("""SELECT pg_try_advisory_xact_lock(
                code_generator_binding_key('record','record_number',NULL)) AS available""").fetchone()['available']
        finally:
            c.commit()
        update.result(timeout=5)


@pytest.mark.parametrize('kind', ['record', 'aggregation'])
def test_primary_number_and_locations_as_sources_on_root_and_record(client, c, aggregation, kind):
    owner = typed(c, kind)
    # A custom Text field with the same name is a distinct, eligible target.
    reference = add_field(c, kind, owner, 'Current location', 1)
    office = add_field(c, kind, owner, 'مكتب', 2)
    number = kind + '_number'
    tokens = [number.upper(), 'TITLE', 'DESCRIPTION']
    body = {'type_id':owner, number:'MANUAL', 'title':'T', 'description':'D', 'field_values':{str(office): 'شرق'}}
    expected = ['MANUAL', 'T', 'D']
    if kind == 'aggregation':
        tokens.extend(['ASSIGNED_LOCATION','CURRENT_LOCATION'])
        from .physical_storage_fixture import shelves
        (assigned,home),(current,actual)=shelves(c,"SH01","SH02")
        body.update(classification_id=aggregation['classification_id'], assigned_space_id=assigned, current_space_id=current)
        expected.extend([home,actual])
    else:
        body['aggregation_id'] = aggregation['id']
    pattern = '/'.join('{PRIMARY.' + token + '}' for token in tokens) + '/{TYPE.مكتب}/{SERIAL}'
    generator(c, kind=kind, primary_field=None, type_id=owner, field_id=reference, pattern=pattern)
    c.commit()
    response = client.post('/api/v1/' + kind + 's', json=body)
    assert response.status_code == 201, response.text
    assert response.json()['field_values'][str(reference)] == '/'.join([*expected, 'شرق', '10'])
    if kind == 'aggregation':
        assert response.json()['assigned_location'] == home
        assert response.json()['current_location'] == actual
    page = client.get(PATH + '/targets/fields', params={'kind':kind, 'type_id':owner, 'exclude':reference, 'limit':1})
    assert page.status_code == 200 and page.json()['total'] == 1
    assert page.json()['items'][0]['code'] == 'مكتب'
    type_path = f'/api/v1/{kind}-types/{owner}'
    version = client.get(type_path).json()['version']
    edit = client.put(f'{type_path}/fields/{office}', headers={'If-Match':str(version)},
                      json={'name':'Office', 'code':'RENAMED', 'data_type':'text', 'max_length':100})
    assert edit.status_code == 409, edit.text
    detail = edit.json()['detail']
    assert detail['message_key'] == 'code_generation.error.field_code_protected'
    assert detail['parameters']['generators'] == 'Record codes'


@pytest.mark.parametrize('count', [1, 2])
def test_drop_generates_record_title_and_preserves_component_filenames(client, c, aggregation, count):
    owner = typed(c)
    emp = add_field(c, 'record', owner, 'Emp name', 1)
    recipient = add_field(c, 'record', owner, 'Addressee', 2)
    generator(c, type_id=owner, primary_field='title', pattern='Salary Certificate for {TYPE.EMP_NAME} to {TYPE.ADDRESSEE}')
    c.commit()
    names = ['scan.pdf', 'second scan.pdf'][:count]
    files = [('files', (name, b'%PDF test', 'application/pdf')) for name in names]
    values = [{str(emp): 'Aisha', str(recipient): to} for to in ['Finance', 'HR'][:count]]
    data = {'type_id': str(owner), 'record_field_values': json.dumps(values)}
    missing = [{**value, str(recipient): None} for value in values]
    failed = drop(client, aggregation, files=files, data={**data, 'record_field_values': json.dumps(missing)})
    assert failed.status_code == 422, failed.text
    assert c.execute('SELECT count(*) AS n FROM records').fetchone()['n'] == 0
    saved = drop(client, aggregation, files=files, data=data)
    assert saved.status_code == 201, saved.text
    stored = c.execute("""SELECT r.title, d.file_name FROM records r JOIN digital_components d ON d.record_id=r.id
        ORDER BY r.id""").fetchall()
    assert stored == [{'title': 'Salary Certificate for Aisha to ' + value[str(recipient)], 'file_name': name}
                      for value, name in zip(values, names, strict=True)]
    if count == 1:
        manual = drop(client, aggregation, files=files, data={'type_id': str(owner), 'title': 'My title'})
        assert manual.status_code == 201, manual.text
        assert c.execute('SELECT title FROM records ORDER BY id DESC LIMIT 1').fetchone()['title'] == 'My title'
        untyped = drop(client, aggregation, files=files)
        assert untyped.status_code == 201, untyped.text
        assert c.execute('SELECT type_id, title FROM records ORDER BY id DESC LIMIT 1').fetchone() == {
            'type_id': None, 'title': 'scan.pdf'}


def test_untyped_single_drop_applies_title_generator(client, c, aggregation):
    generator(c, applies_to='untyped', primary_field='title', pattern='Certificate {SERIAL}')
    c.commit()
    saved = drop(client, aggregation, files=[('files', ('scan.pdf', b'%PDF test', 'application/pdf'))])
    assert saved.status_code == 201, saved.text
    assert c.execute('SELECT type_id, title FROM records').fetchone() == {'type_id': None, 'title': 'Certificate 10'}


def test_quick_drop_can_supply_missing_description_and_replay_without_duplicates(client, c, aggregation):
    from uuid import uuid4
    generator(c, applies_to='untyped', primary_field='title', pattern='Letter to {PRIMARY.DESCRIPTION}')
    c.commit()
    files = [('files', ('letter.pdf', b'%PDF test', 'application/pdf'))]
    missing = drop(client, aggregation, files=files)
    assert missing.status_code == 422
    assert missing.json()['detail']['field'] == 'PRIMARY.DESCRIPTION'
    assert c.execute('SELECT count(*) AS n FROM records').fetchone()['n'] == 0
    headers = {'Idempotency-Key': str(uuid4())}
    data = {'description': 'Finance'}
    for _ in range(2):
        saved = drop(client, aggregation, files=files, headers=headers, data=data)
        assert saved.status_code == 201, saved.text
    changed = drop(client, aggregation, files=files, headers=headers, data={'description': 'HR'})
    assert changed.status_code == 409, changed.text
    assert c.execute('SELECT type_id, title, description FROM records').fetchall() == [
        {'type_id': None, 'title': 'Letter to Finance', 'description': 'Finance'}]


def test_location_suggestion_checks_both_addresses_again_at_save(client,c,aggregation):
    from .physical_storage_fixture import shelves
    (home,assigned),(shelf,current)=shelves(c,"SH01","SH02")
    generator(c,kind="aggregation",primary_field="aggregation_number",
              pattern="{PRIMARY.CURRENT_LOCATION}|{PRIMARY.ASSIGNED_LOCATION}/{SERIAL}")
    c.commit()
    inputs={"assigned_space_id":home,"current_space_id":shelf}
    url="/api/v1/number-suggestions/aggregations"
    params={"classification_id":aggregation["classification_id"]}
    def suggest():
        r=client.post(url,params=params,json={"primary_values":inputs})
        assert r.status_code==200,r.text
        return r.json()
    first=suggest()
    assert first["suggested_number"]==current+"|"+assigned+"/10"
    body={**params,**inputs,"title":"Store issued code"}
    create="/api/v1/aggregations"
    missing=client.post(create,json={k:v for k,v in body.items() if k!="current_space_id"})
    assert missing.status_code==422,missing.text
    def accept(suggestion):
        return client.post(create,json={**body,"aggregation_number":suggestion["suggested_number"],
             "generation_intent":{"aggregation_number":suggestion["generation_intent"]}})
    c.execute("UPDATE spaces SET code='SH03' WHERE id=%s",(shelf,))
    c.commit()
    assert accept(first).status_code==409
    latest=suggest()
    saved=accept(latest)
    assert saved.status_code==201,saved.text
    assert saved.json()["aggregation_number"]==latest["suggested_number"]==current[:-1]+"3|"+assigned+"/10"
    c.execute("UPDATE spaces SET code=%s WHERE id=%s",('A'*220,shelf))
    c.commit()
    too_long=client.post(create,json=body)
    assert too_long.status_code==422,too_long.text
    assert client.get(create+"/"+str(saved.json()["id"])).json()["aggregation_number"]==latest["suggested_number"]
