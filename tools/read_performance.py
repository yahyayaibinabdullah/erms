"""Compare the same first pages with and without competing database reads."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from threading import Barrier, Event
from time import perf_counter
from uuid import uuid4

import psutil
import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from tools.controlled_performance import summary
from tools.search_benchmark_support import trace_operations, trace_request


@contextmanager
def competing_reads(url, count):
    """Use the test database only. Start timing after each reader completes one scan."""
    if not count:
        yield []
        return
    ready = Barrier(count + 1, timeout=30)
    stop = Event()
    scans = [0] * count

    def read(index):
        try:
            with psycopg.connect(url) as db:
                db.execute("SET TRANSACTION READ ONLY")
                db.execute("SET LOCAL max_parallel_workers_per_gather=0")
                db.execute("SET LOCAL statement_timeout='10s'")
                while not stop.is_set():
                    db.execute("SELECT sum(id) FROM aggregations").fetchone()
                    scans[index] += 1
                    if scans[index] == 1:
                        ready.wait()
        except BaseException:
            ready.abort()
            raise

    with ThreadPoolExecutor(max_workers=count) as pool:
        workers = [pool.submit(read, index) for index in range(count)]
        try:
            ready.wait()
            yield scans
        finally:
            stop.set()
            for worker in workers:
                worker.result()


def box_case(db):
    def ids(statement, *params):
        return [row["id"] for row in db.execute(statement, params)]

    site = ids("SELECT id FROM spaces WHERE space_type='site' ORDER BY storage_order,id LIMIT 1")[0]
    children = "SELECT id FROM spaces WHERE parent_id=%s ORDER BY storage_order,id"
    room = ids(children, site)[0]
    placed = ids("SELECT id FROM physical_boxes WHERE current_space_id IS NOT NULL ORDER BY id")
    free = ids(children, room)[len(placed):][:10]
    assert len(free) == 10 and len(placed) >= 40
    assert len(ids("SELECT id FROM aggregations WHERE current_box_id=%s", placed[0])) == 56
    assert not ids("SELECT id FROM aggregations WHERE current_box_id=ANY(%s)", placed[1:40])
    group = dict(mode="relocate", items=[dict(kind="box", id=k) for k in placed[:40]])
    return [("40 boxes", 40, f"/api/v1/physical-spaces/nodes/{site}/recommendations", group,
             [[place] * 40 for place in free])]


def search_cases(db):
    from tools.check_search_performance import oracle

    phrase = "common OR universal"
    hits = oracle(db, phrase, None)
    assert hits[0]["total"] == 204012
    expected = [{key: h[key] for key in ("type", "id", "score")} for h in hits[:1000]]
    cases = [("combined", size, "/api/v1/full-text-search",
              dict(record_where={"full_text": {"query": phrase}},
                   aggregation_where={"full_text": {"query": phrase, "sources": ["metadata"]}},
                   result_types=["records", "aggregations"], limit=size, include_totals=size == 100),
              expected) for size in (10, 25, 100)]
    cases.append(("empty location", 100, "/api/v1/records/advanced-search",
                  dict(where=dict(field="effective_current_location", operator="is_null"), limit=100),
                  [dict(id=i, score=0.0) for i in range(1, 1001)]))
    return cases


def check_result(db, name, count, body, expected):
    if name == "40 boxes":
        assert [row["targets"] for row in body["items"]] == expected
        return
    actual = db.execute("SELECT hits FROM search_results_cache WHERE search_id=%s",
                        (body["search_id"],)).fetchone()
    assert actual["hits"] == expected
    if name == "combined":
        items = [dict(type=r["type"], id=r[r["type"]]["id"], score=r["score"]) for r in body["items"]]
    else:
        items = [dict(id=r["id"], score=r.get("_search", {}).get("relevance", 0.0)) for r in body["items"]]
    assert items == expected[:count]
    db.commit()


def exercise_reads(url, output, repeats, *, boxes):
    from backend.services.api import physical_runs, search, search_cache
    from backend.services.api.main import app
    from tools.check_search_performance import PASSWORD

    rows, blocks = [], []
    with psycopg.connect(url, row_factory=dict_row) as db, TestClient(app) as client:
        assert db.info.dbname.startswith("erms_search_perf_") and url == os.environ["DATABASE_URL"]
        cases = box_case(db) if boxes else search_cases(db)
        db.commit()
        (output / "read-cases.json").write_text(json.dumps(cases))
        client.post("/api/v1/auth/login", json=dict(email="reader@performance.invalid",
                                                   password=PASSWORD)).raise_for_status()
        client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]
        try:
            with (trace_operations(physical_runs, ("recommendation_inventory", "demand_rows", "runs")),
                  trace_operations(search, ("_rank_global_search", "_save_global_search", "_global_search_page")),
                  trace_operations(search_cache, ("cached_search_rows",))):
                for repeat in range(repeats):
                    for readers in ((0, 4) if repeat % 2 == 0 else (4, 0)):
                        with competing_reads(url, readers) as counts:
                            blocks.append(dict(repeat=repeat, readers=readers, scans=counts))
                            for name, count, path, payload, expected in cases[::1 if repeat % 2 == 0 else -1]:
                                row = dict(index=len(rows), users=1, repeat=repeat, readers=readers,
                                           query=name, count=count)
                                request = payload if boxes else dict(payload, tab_id=str(uuid4()))
                                psutil.cpu_times_percent()
                                with trace_request(row):
                                    start = perf_counter()
                                    response = client.post(path, json=request)
                                    row["seconds"] = perf_counter() - start
                                row["idle_percent"] = psutil.cpu_times_percent().idle
                                rows.append(row)
                                assert response.status_code == 200, response.text
                                check_result(db, name, count, response.json(), expected)
        finally:
            groups = [dict(g, readers=n) for n in (0, 4)
                      for g in summary([r for r in rows if r["readers"] == n])]
            (output / "reads.json").write_text(json.dumps(dict(samples=rows, groups=groups, blocks=blocks), indent=2))
        failures = sum(len(g["failures"]) for g in groups)
        assert not failures, f"{failures} read responses exceeded three seconds"
