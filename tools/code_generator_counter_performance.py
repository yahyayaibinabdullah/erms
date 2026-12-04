"""Saved-counter page sizes, scope filters and label visibility on the owned search fixture."""
from datetime import date
import json
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient
import psycopg
from psycopg.rows import dict_row


def seed_counters(c):
    c.execute("SELECT set_config('app.event_source','seeding',true)")
    series = {}
    for name in ('units', 'history', 'parents'):
        row = c.execute("""INSERT INTO code_generators(name,kind,primary_field,pattern,max_code_length,enabled)
            VALUES (%s,'record','title','{SERIAL}',100,false) RETURNING id""", (name,)).fetchone()
        series[name] = row['id']
    # Disabled definitions retain their previously used scopes and periods.
    for name in ('units', 'history'):
        c.execute("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket,last_serial)
            SELECT %s,'org_unit',n,'never',DATE '0001-01-01',10 FROM generate_series(1,125) n""", (series[name],))
    c.execute("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket,last_serial)
        SELECT %s,'parent_aggregation',n,'monthly',month::date,10 FROM generate_series(1,100) n
        CROSS JOIN generate_series(DATE '2016-01-01',DATE '2025-12-01',interval '1 month') month""", (series['history'],))
    c.execute("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket,last_serial)
        SELECT %s,'parent_aggregation',n,'never',DATE '0001-01-01',10 FROM generate_series(1,200) n""", (series['parents'],))
    c.commit()
    return series


def page_plans(client, path, params):
    """Explain the actual SQL in its signed-in request, outside all timed samples."""
    plans = []
    execute = psycopg.Cursor.execute

    def explain(cursor, query, values=None, *args, **kwargs):
        if isinstance(query, str) and ('WITH matching AS' in query or 'authorized_aggregations' in query):
            with cursor.connection.cursor() as diagnostic:
                execute(diagnostic, 'EXPLAIN (ANALYZE,BUFFERS,SETTINGS,FORMAT JSON) ' + query, values)
                plans.append({'sql': query, 'parameters': values, 'plan': diagnostic.fetchone()['QUERY PLAN']})
        return execute(cursor, query, values, *args, **kwargs)

    with patch.object(psycopg.Cursor, 'execute', explain):
        response = client.get(path, params=params)
    assert response.status_code == 200 and plans
    return plans


def exercise(url, output, repeats):
    from backend.services.api.main import app
    from tools.check_search_performance import PASSWORD

    months = [date(year, month, 1).isoformat() for year in range(2016, 2026) for month in range(1, 13)]
    units = [('org_unit', n, '0001-01-01') for n in range(1, 126)]
    monthly = [('parent_aggregation', n, month) for n in range(1, 101) for month in months]
    parents = [('parent_aggregation', n, '0001-01-01') for n in range(1, 201)]
    cases = [
        ('original-first', 'units', {'limit': 50}, units),
        ('ui-first', 'units', {'limit': 25}, units),
        ('last', 'units', {'limit': 50, 'offset': 100}, units),
        ('past-end', 'units', {'limit': 25, 'offset': 125}, units),
        ('monthly-history', 'history', {'scope_kind': 'parent_aggregation', 'scope_id': 1,
                                       'reset_frequency': 'monthly', 'limit': 25}, monthly[:120]),
        ('mixed', 'history', {'offset': 115, 'limit': 25}, units + monthly),
        ('deep', 'history', {'offset': 12000, 'limit': 100}, units + monthly),
        ('distinct-parents', 'parents', {'offset': 100, 'limit': 100}, parents),
    ]
    samples = []
    with psycopg.connect(url, row_factory=dict_row) as c, TestClient(app) as client:
        series = seed_counters(c)
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute('VACUUM ANALYZE code_generator_counters')
        labels = {r['id']: {'aggregation_number': r['aggregation_number'], 'title': r['title']}
                  for r in c.execute('SELECT id,aggregation_number,title FROM aggregations WHERE id BETWEEN 1 AND 200')}
        unit_labels = {r['id']: {'code': r['code'], 'name': r['name']}
                       for r in c.execute('SELECT id,code,name FROM org_units WHERE id BETWEEN 1 AND 125')}
        for identity in ('reader', 'denied'):
            login = client.post('/api/v1/auth/login', json={'email': identity + '@performance.invalid', 'password': PASSWORD})
            assert login.status_code == 200, login.text
            for name, generator, params, matching in cases:
                path = f"/api/v1/code-generators/{series[generator]}/counters"
                begin = params.get('offset', 0)
                expected = matching[begin:begin + params['limit']]
                for repeat in range(repeats):
                    start = perf_counter()
                    response = client.get(path, params=params)
                    elapsed = perf_counter() - start
                    assert response.status_code == 200, response.text
                    body = response.json()
                    assert body['total'] == len(matching), (identity, name)
                    assert [(v['scope_kind'], v['scope_id'], v['period_bucket']) for v in body['items']] == expected
                    for item in body['items']:
                        scope, key = item['scope_kind'], item['scope_id']
                        assert item['next_number'] == '11'
                        assert item.get('org_unit') == (unit_labels.get(key) if scope == 'org_unit' else None)
                        assert item.get('parent_aggregation') == (labels[key] if scope == 'parent_aggregation' and identity == 'reader' else None)
                    samples.append({'identity': identity, 'case': name, 'repeat': repeat, 'seconds': elapsed,
                                    'params': params, 'total': body['total'], 'keys': expected})
            # Diagnostics run after this user's timings, with the same request identity and parameters.
            for name, generator, params, _ in cases:
                plans = page_plans(client, f"/api/v1/code-generators/{series[generator]}/counters", params)
                (output / f'{identity}-{name}-plans.json').write_text(json.dumps(plans, default=str))
            client.cookies.clear()
            (output / 'counter-pages.json').write_text(json.dumps(samples, indent=2))
    print(f"Verified {len(samples)} saved-counter pages including complete ordered keys and label visibility.", flush=True)
