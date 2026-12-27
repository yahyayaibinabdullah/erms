"""Compare a single session with two simultaneous sessions on the same fixture."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from math import ceil
import os
from statistics import median
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from fastapi.testclient import TestClient

from tools.search_benchmark_support import trace_operations, trace_request


PACKING = ("pack", "destination", "packing_inventory", "check_sources", "lock_group",
           "move_packed_units", "packed_impact", "store_movement")
SEARCH = ("_rank_global_search", "_save_global_search", "_read_global_search",
          "_global_search_page", "page_details")


def measure(client, url, payload, sample, *, barrier=None):
    if barrier:
        barrier.wait(timeout=90)
    headers = {"Idempotency-Key": str(uuid4())} if url.endswith("/pack") else {}
    with trace_request(sample):
        start = perf_counter()
        response = client.post(url, json=payload, headers=headers)
        sample.update(seconds=perf_counter()-start, status=response.status_code)
    return response


def timed_packing(client, url, payload, samples, label, repeat, identity):
    from backend.services.api import physical_packing
    row = dict(identity=identity, query=label, page=0, repeat=repeat, count=len(payload["items"]))
    samples.append(row)
    with trace_operations(physical_packing, PACKING):
        return measure(client, url, payload, row)


def summary(rows):
    groups = sorted({(r["users"], r["query"], r["count"]) for r in rows})
    result = []
    for users, query, count in groups:
        samples = [r for r in rows if (r["users"], r["query"], r["count"]) == (users, query, count)]
        times = sorted(r["seconds"] for r in samples)
        result.append(dict(users=users, query=query, count=count, calls=len(times), median=median(times),
                           p95=times[ceil(.95*len(times))-1], maximum=times[-1],
                           failures=[r["index"] for r in samples if r["seconds"] > 3]))
    return result


def branches(db, users, count):
    """Give each session a different root and two private unplaced destination boxes."""
    from tools.physical_space_performance import packing_branch
    result = []
    for worker in range(users):
        db.execute("""SELECT set_config('app.event_source','seeding',true),
            set_config('app.user_id',(SELECT id::text FROM users WHERE name='reader'),true)""")
        boxes = db.execute("""INSERT INTO physical_boxes(registering_role_id)
            SELECT (SELECT registering_role_id FROM physical_boxes WHERE site_id IS NULL ORDER BY id LIMIT 1)
            FROM generate_series(1,102) RETURNING id""").fetchall()
        ids = [b["id"] for b in boxes]
        root, _ = packing_branch(db, ids, ids[50:100], f"P{users}-{worker}-{count}-")
        result.append((list(range(root+1, root+count+1)), ids[-2:]))
    return result


def run_trials(clients, db, rows, repeats, packing, output):
    from tools.check_search_performance import CASES, oracle
    expected = {}
    for users in (1, 2):
        with ThreadPoolExecutor(max_workers=users) as pool:
            def submit(label, count, repeat, calls):
                gate = Barrier(users)
                futures = []
                for worker, (path, payload) in enumerate(calls):
                    row = dict(index=len(rows), query=label, count=count, users=users, worker=worker, repeat=repeat)
                    rows.append(row)
                    futures.append(pool.submit(measure, clients[worker], path, payload, row, barrier=gate))
                results = [f.result() for f in futures]
                for response in results:
                    assert response.status_code == 200, (label, response.text)
                return [r.json() for r in results]

            if packing:
                for count in (1, 4, 10, 50, 100):
                    groups = branches(db, users, count)
                    for repeat in range(repeats):
                        calls = []
                        for ids, targets in groups:
                            box = targets[repeat % 2]
                            path = f"/api/v1/physical-spaces/boxes/{box}"
                            version = db.execute("SELECT version FROM physical_boxes WHERE id=%s", (box,)).fetchone()
                            items = db.execute("SELECT id,version FROM aggregations WHERE id=ANY(%s) ORDER BY id",
                                               (ids,)).fetchall()
                            calls.append((path, dict(box_version=version["version"], items=items)))
                        db.commit()
                        preview = submit("Packing preview", count, repeat,
                                         [(path+"/packing-preview", body) for path, body in calls])
                        for (ids, targets), result in zip(groups, preview):
                            assert result["count"] == count and result["review_token"] and result["affected_count"] == 0
                            assert not db.execute("SELECT FROM aggregations WHERE id=ANY(%s) AND current_box_id=%s",
                                                  (ids, targets[repeat % 2])).fetchone()
                        saved = submit("Packing save", count, repeat, [
                            (path+"/pack", dict(body, review_token=result["review_token"]))
                            for (path, body), result in zip(calls, preview)])
                        for (ids, targets), result in zip(groups, saved):
                            assert result["count"] == count
                            actual = db.execute("""SELECT id FROM aggregations
                                WHERE id=ANY(%s) AND current_box_id=%s ORDER BY id""", (ids, targets[repeat % 2]))
                            assert [r["id"] for r in actual] == ids
                        db.commit()
                continue
            for label, term, total, source in CASES:
                if not label.startswith("broad_"):
                    continue
                leaf = {"full_text": {"query": term}}
                if source:
                    leaf["full_text"]["sources"] = [source]
                request = dict(record_where=leaf, result_types=["records"], include_totals=True, limit=100)
                if source != "components":
                    request.update(aggregation_where={"full_text": {"query": term, "sources": ["metadata"]}},
                                   result_types=["records", "aggregations"])
                for repeat in range(repeats):
                    results = submit(label, 100, repeat, [("/api/v1/full-text-search", dict(request, tab_id=str(uuid4())))
                                                         for _ in range(users)])
                    if label not in expected:
                        hits = oracle(db, term, source)
                        assert hits[0]["total"] == total
                        expected[label] = [{k: h[k] for k in ("type", "id", "score")} for h in hits[:1000]]
                        (output / f"{label}-expected.json").write_text(json.dumps(
                            dict(request=request, total=total, hits=expected[label])))
                    for body in results:
                        cache = db.execute("SELECT hits FROM search_results_cache WHERE search_id=%s",
                                           (body["search_id"],)).fetchone()
                        assert cache["hits"] == expected[label]
                        assert body["truncated"] and sum(body["totals"].values()) == 1000
                        assert [(i["type"], i[i["type"]]["id"], i["score"]) for i in body["items"]] == [
                            (h["type"], h["id"], h["score"]) for h in expected[label][:100]]
                    db.commit()


def exercise_controlled(url, output, repeats, *, packing):
    """Use only the disposable runner. Keep all samples, including the first call."""
    from backend.services.api import physical_packing, search
    from backend.services.api.main import app
    from tools.check_search_performance import PASSWORD
    rows = []
    with psycopg.connect(url, row_factory=dict_row) as db, ExitStack() as stack:
        assert db.info.dbname.startswith("erms_search_perf_") and url == os.environ["DATABASE_URL"]
        db.execute("SELECT set_config('app.event_source','seeding',true)")
        db.execute("""INSERT INTO users(name,email) VALUES ('second','second@performance.invalid')""")
        db.execute("""INSERT INTO user_credentials(user_id,password_hash,must_change_password)
            SELECT second.id,c.password_hash,false FROM users second CROSS JOIN user_credentials c
            JOIN users first_user ON first_user.id=c.user_id WHERE first_user.email='reader@performance.invalid'
            AND second.email='second@performance.invalid'""")
        db.execute("""INSERT INTO user_role_assignments(user_id,role_id)
            SELECT u.id,r.id FROM users u CROSS JOIN roles r WHERE u.email='second@performance.invalid' AND r.code IN ('PERF','SPACE-BENCH')""")
        db.commit()
        # One application owns the pool and the background workers. Use two
        # cookie jars on the same event loop.
        first = stack.enter_context(TestClient(app))
        second = TestClient(app)
        second.portal = first.portal
        stack.callback(second.close)
        clients = [first, second]
        for client, identity in zip(clients, ("reader", "second")):
            client.post("/api/v1/auth/login", json=dict(email=identity+"@performance.invalid",
                                                        password=PASSWORD)).raise_for_status()
            client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]
        module, names = (physical_packing, PACKING) if packing else (search, SEARCH)
        try:
            with trace_operations(module, names):
                run_trials(clients, db, rows, repeats, packing, output)
        finally:
            groups = summary([r for r in rows if "seconds" in r])
            (output / "controlled.json").write_text(json.dumps(dict(samples=rows, groups=groups), indent=2))
        failures = sum(len(g["failures"]) for g in groups)
        assert not failures, f"{failures} controlled requests exceeded three seconds"
