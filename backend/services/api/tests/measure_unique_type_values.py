"""UF-11. Explicit disposable benchmark; invoke with run_disposable_acl_tests.py -s."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from math import ceil
import os
import platform
from statistics import median
from threading import Barrier, Event, Thread
from time import perf_counter
from uuid import uuid4

import psycopg
import pytest

from .test_code_generator_applicability import typed
from .test_code_generator_database import c, generator
from .test_code_generator_text_sources import add_field
from .test_resource_type_access import ok
from .test_unique_type_values import resources


@contextmanager
def observe_waits():
    waits = Counter()
    stop = Event()
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as observer:

        def observe():
            while not stop.is_set():
                rows = observer.execute(
                    """SELECT coalesce(wait_event_type||'/'||wait_event,'running'),
                    cardinality(pg_blocking_pids(pid))>0 FROM pg_stat_activity
                    WHERE datname=current_database() AND pid<>pg_backend_pid() AND state='active'"""
                )
                for event, blocked in rows:
                    waits[event] += 1
                    if blocked:
                        waits["blocked_backend_samples"] += 1
                stop.wait(0.02)

        worker = Thread(target=observe)
        worker.start()
        try:
            yield waits
        finally:
            stop.set()
            worker.join()


@pytest.mark.parametrize("kind", ["record", "aggregation"])
def test_populated_unique_requests(client, c, aggregation, kind):
    owner = typed(c, kind)
    field = add_field(c, kind, owner, "Reference", 1)
    generator(
        c,
        kind=kind,
        type_id=owner,
        field_id=field,
        primary_field=None,
        pattern="REF-{SERIAL}",
        start=1,
        increment=1,
    )
    count = 6000
    ids = sorted(resources(c, kind, aggregation["id"], owner, count))
    # Three successive runs of 2,000 occupied serials, each followed by a gap.
    c.execute(
        """INSERT INTO resource_type_values(kind,resource_id,type_id,field_id,data_type,text_capacity,value)
        SELECT f.kind,rid,f.type_id,f.id,f.data_type,f.text_capacity,
            ROW('REF-'||(n+(n-1)/2000),NULL,NULL,NULL,NULL,NULL,NULL)::resource_field_literal
        FROM unnest(%s::bigint[]) WITH ORDINALITY r(rid,n) CROSS JOIN resource_type_fields f WHERE f.id=%s""",
        (ids, field),
    )
    c.execute("ANALYZE resource_type_values")
    c.commit()
    samples = defaultdict(list)
    batches = []
    base = f"/api/v1/{kind}-types/{owner}"
    field_settings = {"name": "Reference", "data_type": "text", "max_length": 100}
    body = {
        "type_id": owner,
        "title": "Performance fixture",
        "aggregation_id" if kind == "record" else "parent_aggregation_id": aggregation[
            "id"
        ],
    }

    def measured(group, method, path, status, **kwargs):
        start = perf_counter()
        response = client.request(method, path, **kwargs)
        samples[group].append(perf_counter() - start)
        return ok(response, status)

    def set_unique(on):
        version = ok(client.get(base))["version"]
        measured(
            "enable" if on else "disable",
            "PUT",
            base + f"/fields/{field}",
            200,
            headers={"If-Match": str(version)},
            json={**field_settings, "unique_values": on},
        )

    def create(group, manual=None):
        data = {**body, kind + "_number": str(uuid4())}
        if manual is not None:
            data["field_values"] = {str(field): manual}
        result = measured(
            group,
            "POST",
            f"/api/v1/{kind}s",
            201,
            json=data,
            headers={"Idempotency-Key": str(uuid4())},
        )
        return result["field_values"][str(field)]

    with observe_waits() as waits:
        for _ in range(5):
            create("manual_off", str(uuid4()))
        for iteration in range(3):
            set_unique(True)
            if iteration < 2:
                set_unique(False)
        for _ in range(5):
            create("manual_on", str(uuid4()))
        for n in (2001, 4002, 6003):
            assert create("skip_2000") == f"REF-{n}"
        for iteration in range(3):
            barrier = Barrier(8)

            def concurrent(_):
                barrier.wait(timeout=30)
                return create("8_creators")

            with ThreadPoolExecutor(max_workers=8) as pool:
                started = perf_counter()
                codes = list(pool.map(concurrent, range(8)))
                batches.append(perf_counter() - started)
            assert set(codes) == {f"REF-{6004+iteration*8+n}" for n in range(8)}
    assert (
        c.execute("SELECT last_serial FROM code_generator_counters").fetchone()[
            "last_serial"
        ]
        == 6027
    )
    pg = c.execute("SELECT version() AS version,pg_jit_available() AS jit").fetchone()
    stats = {
        key: dict(
            n=len(v),
            median=median(v),
            p95=sorted(v)[ceil(0.95 * len(v)) - 1],
            maximum=max(v),
            samples=v,
            above_3s=[x for x in v if x > 3],
        )
        for key, v in samples.items()
    }
    print(
        "UF_METRICS "
        + json.dumps(
            dict(
                kind=kind,
                initial_population=count,
                host=platform.platform(),
                postgres=pg,
                series=stats,
                waits=waits,
                concurrent_batch_seconds=batches,
                concurrent_creates_per_second=24 / sum(batches),
            )
        )
    )
