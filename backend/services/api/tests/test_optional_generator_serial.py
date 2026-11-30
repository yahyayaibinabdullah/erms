"""Unnumbered templates render exact text and use only the target's existing uniqueness rules."""
import os
from pathlib import Path

import psycopg
import pytest

from .test_code_generator_database import actor, c, generator, initialize_counter
from .test_code_generator_routes import PATH, configuration, create, simulation
from .test_code_generator_text_sources import add_field

TITLE = 'Salary Certificate for {TYPE.EMP_NAME} to {TYPE.ADDRESSEE}'


def test_salary_certificate_title_can_repeat_without_using_a_counter(client, c, aggregation):
    owner = c.execute("INSERT INTO resource_types(kind,name) VALUES ('record','Salary Certificate') RETURNING id").fetchone()['id']
    emp = add_field(c, 'record', owner, 'Emp name', 1)
    recipient = add_field(c, 'record', owner, 'Addressee', 2)
    c.commit()
    settings = configuration(name='Salary Certificate - Title', primary_field='title', type_id=owner,
                             pattern=TITLE, max_code_length=100)
    saved = client.post(PATH, json=settings)
    assert saved.status_code == 201, saved.text
    identity = saved.json()['id']
    number = create(client, pattern='R/{SERIAL}')
    sources = {'source_values':{'TYPE.EMP_NAME':'Aisha', 'TYPE.ADDRESSEE':'Finance'}}
    data = simulation(configuration=settings, context_a=sources, context_b=sources)
    preview = client.post(PATH + '/preview', json=data)
    assert preview.status_code == 200, preview.text
    title = 'Salary Certificate for Aisha to Finance'
    assert [(x['value'], x['serial']) for x in preview.json()['items']] == [(title, None)] * 5
    for expected in ('R/10','R/20'):
        result = client.post('/api/v1/records', json={'type_id':owner, 'aggregation_id':aggregation['id'],
            'field_values':{str(emp):'Aisha', str(recipient):'Finance'}})
        assert result.status_code == 201, result.text
        assert (result.json()['title'],result.json()['record_number']) == (title,expected)
    stored = c.execute('SELECT title, record_number FROM records WHERE type_id=%s ORDER BY id', (owner,)).fetchall()
    assert stored == [{'title': title, 'record_number': number} for number in ('R/10', 'R/20')]
    assert client.get(f'{PATH}/{identity}/counter').status_code == 422
    assert client.post(f'{PATH}/{identity}/counter/advance',json={'next_number':'99'},
                       headers={'If-Match':'0','X-Change-Reason':'test'}).status_code == 422
    assert c.execute('SELECT generator_id,last_serial FROM code_generator_counters').fetchall() == [
        {'generator_id':number['id'], 'last_serial':20}]


@pytest.mark.parametrize('kind',['record','aggregation'])
def test_serial_free_unique_numbers_report_conflicts(client, c, aggregation, kind):
    number = kind + '_number'
    create(client, kind=kind, primary_field=number, pattern='{PRIMARY.TITLE}/{{SERIAL}}')
    url = '/api/v1/number-suggestions/' + kind + 's'
    params = {'parent_aggregation_id':aggregation['id']}
    suggestion = client.post(url,params=params,json={'primary_values':{'title':'REF'}})
    assert suggestion.status_code == 200, suggestion.text
    assert suggestion.json()['suggested_number'] == 'REF/{SERIAL}'
    body = {'title':'REF', 'aggregation_id' if kind=='record' else 'parent_aggregation_id':aggregation['id']}
    resource = '/api/v1/' + kind + 's'
    first = client.post(resource,json=body)
    assert first.status_code == 201, first.text
    assert first.json()[number] == 'REF/{SERIAL}'
    for response in (client.post(resource,json=body),client.post(url,params=params,json={'primary_values':{'title':'REF'}})):
        assert response.status_code == 409, response.text
        assert response.json()['detail']['code'] == 'code_generator_number_taken'
    stale = client.post(resource,json={**body, number:'REF/{SERIAL}',
        'generation_intent':{number:suggestion.json()['generation_intent']}})
    assert stale.status_code == 409, stale.text
    assert c.execute('SELECT count(*) AS n FROM code_generator_counters').fetchone()['n'] == 0


def test_130_to_131_upgrade_preserves_serials(c):
    paths = [Path(p) for p in os.environ.get('ERMS_TEST_DEFERRED_MIGRATIONS','').split(os.pathsep) if p]
    if not paths or paths[-1].stem != '131_optional_generator_serial':
        pytest.skip('requires the migration 131 upgrade runner')
    for migration in paths[:-1]:
        c.commit()
        c.execute(migration.read_text(),prepare=False)
    actor(c)
    count = generator(c, pattern='N{SERIAL}')
    initialize_counter(c,count['id'])
    c.execute('UPDATE code_generator_counters SET last_serial=20 WHERE generator_id=%s',(count['id'],))
    with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
        generator(c,primary_field='title',pattern=TITLE)
    c.commit()
    c.execute(paths[-1].read_text(),prepare=False)
    actor(c,reason='Optional serial')
    c.execute("UPDATE code_generators SET pattern='Literal' WHERE id=%s",(count['id'],))
    with pytest.raises(psycopg.errors.CheckViolation, match='no_counter'), c.transaction():
        c.execute('UPDATE code_generator_counters SET forward_next=60 WHERE generator_id=%s',(count['id'],))
    c.execute("UPDATE code_generators SET pattern='N{SERIAL}', increment=10 WHERE id=%s",(count['id'],))
    assert c.execute('SELECT last_serial FROM code_generator_counters').fetchone()['last_serial'] == 20
