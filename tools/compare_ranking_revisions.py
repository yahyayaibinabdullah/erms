"""Compare trusted local ranking revisions after the standard or large-text gate."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from contextvars import ContextVar
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys
from threading import Barrier
import time
from unittest.mock import patch
from uuid import uuid4

import psutil
import psycopg
from psycopg.rows import dict_row

from tools.search_benchmark_support import local_db_cpu


def _load(directory, name):
    path = directory / (name + '.py')
    spec = spec_from_file_location('backend.services.api._comparison_' + name, path)
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def compare(output, url, baseline, client=None):
    """Execute a balanced crossover on the same data and the same API process."""
    from fastapi.testclient import TestClient
    from backend.services.api.main import app
    from backend.services.api import database, search, search_execution
    from tools.check_search_performance import PASSWORD
    from tools.search_large_text_fixture import CASES, payload

    db = psycopg.conninfo.conninfo_to_dict(url).get('dbname', '')
    if not db.startswith(('erms_search_perf_', 'erms_large_text_')) or os.environ['DATABASE_URL'] != url:
        raise ValueError('Use the database of the current disposable gate.')
    old = _load(baseline, 'search')
    old.visibility_ctes = _load(baseline, 'dashboard_visibility').visibility_ctes
    previous = _load(baseline, 'search_execution').global_ranking_io
    current = search_execution.global_ranking_io
    # The standard gate wraps the current function to record its own timings.
    # Use a separate copy for both versions to keep those timings unchanged.
    revised = _load(Path(search.__file__).parent, 'search')
    variants = {'before': (old, previous), 'after': (revised, current)}
    samples, packets, ranks = [], {}, {}
    observation = ContextVar('ranking_sample')
    names = list(variants)
    orders = ((0, 1), (1, 0), (1, 0), (0, 1)) * 2
    source = {f: sha256((baseline / f).read_bytes()).hexdigest()
              for f in ('search.py', 'search_execution.py', 'dashboard_visibility.py')}
    (output / 'before-hashes.json').write_text(json.dumps(source, indent=2))

    class Capture:
        def __init__(self, connection):
            self.connection = connection

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def execute(self, stmt, params=None, **options):
            if isinstance(stmt, psycopg.sql.Composable):
                row = observation.get()
                packets.setdefault(row['version'], (stmt, params))
            return self.connection.execute(stmt, params, **options)

    def rank(connection, *args, **kwargs):
        sample = observation.get()
        sample['pid'] = connection.info.backend_pid
        start_cpu = local_db_cpu(connection)
        start = time.perf_counter()
        result = module._rank_global_search(Capture(connection), *args, **kwargs)
        sample['ranking_ms'] = (time.perf_counter() - start) * 1000
        finish_cpu = local_db_cpu(connection)
        if finish_cpu is not None and start_cpu is not None:
            sample['cpu_ms'] = 1000 * (finish_cpu - start_cpu)
        return result

    def request(headers, row, barrier):
        token = observation.set(row)
        try:
            body = dict(payload(CASES[0]), limit=25)
            barrier.wait(timeout=20)
            row.update(time=time.time(), load=os.getloadavg()[0])
            start = time.perf_counter()
            result = api.post('/api/v1/full-text-search', json=body, headers=headers)
            row['ms'] = (time.perf_counter() - start) * 1000
            assert result.status_code == 200, result.text[:200]
            return result.json()
        finally:
            observation.reset(token)

    with (nullcontext(client) if client is not None else TestClient(app)) as api, \
            psycopg.connect(url, row_factory=dict_row, autocommit=True) as c, \
            ThreadPoolExecutor(max_workers=2) as pool:
        memory = c.execute('SHOW work_mem').fetchone()['work_mem']
        with database.pool.connection() as api_connection:
            assert api_connection.info.dbname == db
            api_memory = api_connection.execute('SHOW work_mem').fetchone()['work_mem']
        print('Ranking work_mem, API pool and plan connection:', api_memory, memory, flush=True)
        assert api_memory == memory, 'Use the same work_mem for API and plan connections.'
        sessions = []
        for _ in range(2):
            api.cookies.clear()
            api.headers.pop('X-CSRF-Token', None)
            login = api.post('/api/v1/auth/login', json=dict(email='reader@performance.invalid', password=PASSWORD))
            assert login.status_code == 200, login.status_code
            sessions.append({'cookie': api.build_request('GET', '/').headers['cookie'],
                             'X-CSRF-Token': api.cookies['erms_csrf']})
        api.cookies.clear()
        assert sessions[0]['cookie'] != sessions[1]['cookie']
        expected = None
        try:
            for readers in (1, 2):
                for turn, order in enumerate(orders, 1):
                    for index in order:
                        version = names[index]
                        module, io = variants[version]
                        barrier = Barrier(readers)
                        rows = [dict(version=version, readers=readers, turn=turn, reader=i+1,
                                     peak_rss=0) for i in range(readers)]
                        with patch.object(search, '_rank_global_search', rank), patch.object(module, 'global_ranking_io', io):
                            calls = [pool.submit(request, headers, row, barrier)
                                     for headers, row in zip(sessions, rows)]
                            while not all(call.done() for call in calls):
                                for row in rows:
                                    if 'pid' in row:
                                        rss = psutil.Process(row['pid']).memory_info().rss
                                        row['peak_rss'] = max(row['peak_rss'], rss)
                                time.sleep(.05)
                            results = [call.result() for call in calls]
                        assert len({r['search_id'] for r in results}) == readers
                        for body, row in zip(results, rows):
                            hits = c.execute('SELECT hits FROM search_results_cache WHERE search_id=%s',
                                             (body['search_id'],)).fetchone()['hits']
                            assert len(hits) == 1000 and body['truncated'] and len(body['items']) == 25
                            if expected is None:
                                expected = hits, body['items'], body['totals']
                            assert expected == (hits, body['items'], body['totals'])
                            samples.append(row)
                        print('Ranking trial', readers, turn, version, [round(row['ms']) for row in rows], flush=True)
        finally:
            (output / 'paired-http.json').write_text(json.dumps(samples, indent=2))

        with c.transaction():
            c.execute("SELECT set_config('app.user_id',id::text,true) FROM users WHERE email='reader@performance.invalid'")
            for version, (statement, arguments) in packets.items():
                with search_execution.search_sql_execution(c), variants[version][1](c):
                    assert c.execute('SHOW work_mem').fetchone()['work_mem'] == memory
                    plan = c.execute(psycopg.sql.SQL('EXPLAIN (ANALYZE,BUFFERS,SETTINGS,FORMAT JSON) ') + statement,
                                     arguments, prepare=False).fetchone()['QUERY PLAN']
                    (output / f'paired-{version}-plan.json').write_text(json.dumps(plan))
                    ranks[version] = c.execute(statement, arguments, prepare=False).fetchall()
                    assert len(ranks[version]) == 1001 and ranks[version] == ranks['before']
            assert set(ranks) == set(variants)
            (output / 'paired-rows.json').write_text(json.dumps(ranks['before'], default=str))
