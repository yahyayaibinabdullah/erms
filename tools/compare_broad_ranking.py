"""Compare the captured ranking statement with one maximum score per file."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
from threading import Barrier
import time

import psycopg
from psycopg.rows import dict_row

from backend.services.api.search_execution import GLOBAL_RANKING_IO_CONCURRENCY, global_ranking_io, search_sql_execution
from tools.search_benchmark_support import local_db_cpu


def grouped_scores(statement):
    """Change only the numeric output of the chunk step in the diagnostic query."""
    start = 'scored_component_chunks AS MATERIALIZED ('
    if statement.count(start) != 1:
        raise ValueError('The ranking statement changed. Check the comparison.')
    before, scores = statement.split(start)
    end = re.search(r'\),\s+(?:metadata_scores AS NOT MATERIALIZED|component_scores AS MATERIALIZED) \(', scores)
    if not end:
        raise ValueError('Missing score boundary in the ranking statement.')
    chunks, after = scores[:end.start()], scores[end.start():]
    return (before + start + 'SELECT digital_component_id, max(score) AS score FROM ('
            + chunks + ') AS chunks GROUP BY digital_component_id' + after)


def compare(output, url, statement, arguments, ranking_io=GLOBAL_RANKING_IO_CONCURRENCY):
    """Run after the HTTP checks. Give each active reader a separate session."""
    name = psycopg.conninfo.conninfo_to_dict(url).get('dbname', '')
    if not name.startswith(('erms_search_perf_', 'erms_large_text_')):
        raise ValueError('Use the disposable benchmark database.')
    queries = {'current': statement, 'per_file': grouped_scores(statement)}
    samples = []

    def run(connection, version, gate):
        with connection.transaction():
            connection.execute("SELECT set_config('app.user_id',id::text,true) FROM users "
                               "WHERE email='reader@performance.invalid'")
            with search_sql_execution(connection), global_ranking_io(connection, ranking_io):
                if gate is None:
                    return connection.execute(
                        'EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON) ' + queries[version],
                        arguments, prepare=False,
                    ).fetchone()['QUERY PLAN']
                gate.wait(timeout=30)
                cpu = local_db_cpu(connection)
                start = time.perf_counter()
                rows = connection.execute(queries[version], arguments, prepare=False).fetchall()
                elapsed = 1000 * (time.perf_counter() - start)
                end = local_db_cpu(connection)
                return rows, dict(version=version, elapsed_ms=elapsed, load=os.getloadavg()[0],
                                  cpu_ms=None if cpu is None or end is None else 1000 * (end - cpu))

    with (psycopg.connect(url, row_factory=dict_row) as first,
          psycopg.connect(url, row_factory=dict_row) as second,
          ThreadPoolExecutor(max_workers=2) as pool):
        readers = [first, second]
        expected = None
        try:
            for count in (1, 2):
                for turn in range(4):
                    order = list(queries)
                    if turn % 2:
                        order.reverse()
                    for version in order:
                        gate = Barrier(count)
                        calls = [pool.submit(run, db, version, gate) for db in readers[:count]]
                        for reader, call in enumerate(calls, start=1):
                            rows, sample = call.result()
                            if expected is None:
                                assert len(rows) == 1001
                                expected = rows
                            assert rows == expected, (count, version, turn, reader)
                            samples.append(dict(sample, readers=count, reader=reader, turn=turn + 1))
        finally:
            (output / 'ranking-comparison.json').write_text(json.dumps(samples, indent=2))
        for version in queries:
            plan = run(first, version, None)
            (output / f'ranking-{version}-plan.json').write_text(json.dumps(plan, indent=2))
