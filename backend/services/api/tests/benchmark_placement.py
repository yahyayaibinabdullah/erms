"""Run the placement measurements with tools/run_disposable_acl_tests.py only."""

import json
from pathlib import Path
from threading import Event
from time import perf_counter
from uuid import uuid4

import psycopg

from .. import physical_branches, physical_runs, space_wizard_work as worker
from .test_physical_area import make_branch, placed
from .test_physical_branches import ALLOCATE, rule
from .test_physical_bulk import BASE, ok
from .test_space_setup import setup_site


def test_large_placement(client, monkeypatch):
    output = Path(".runtime") / ("placement-" + uuid4().hex)
    output.mkdir()
    print("Placement report", output, flush=True)
    monkeypatch.setattr(worker, "_tick", lambda stopping: False)
    counts = dict(room=4, bay=10, row=2, shelf=20, slot=48)
    site, role = setup_site(client, ["site", *counts])
    root = site["id"]
    path = f"{BASE}/sites/{root}/wizard"
    key = str(uuid4())
    accepted = client.post(
        path + "/confirm",
        json=dict(children_per_parent=counts, security_level_id=1, hierarchy_version=1),
        headers={"If-Match": "1", "Idempotency-Key": key},
    )
    assert accepted.status_code == 202, accepted.text
    assert worker.process_one(key, Event())
    assert ok(client.get(path + "/status"))["processed"] == 78524
    version = ok(client.get(f"{BASE}/nodes/{root}"))["version"]
    ok(client.post(f"{BASE}/sites/{root}/publish", headers={"If-Match": str(version)}))
    source, branch, slots = make_branch(client, role, "A", orders=range(1, 21))
    boxes = [placed(client, source, slot) for slot in slots]
    area = root
    for i in range(3):
        data = ok(client.get(BASE + "/placement-options", params=dict(parent_id=area, browse=True)))
        area = data["items"][0]["id"]
        if not i:
            room = area
    samples = []
    for label, n, target in (("row", 5, area), ("room", 20, room), ("site", 20, root)):
        group = dict(mode="move", items=[dict(kind="box", id=r["id"]) for r in boxes[:n]])
        request = dict(group, branches=[rule(branch[-1], target)])
        results = []
        probes = (
            ("branches", ALLOCATE, request),
            ("manual", BASE + "/bulk/selection", group),
            ("ranges", f"{BASE}/nodes/{target}/recommendations?layout=true&limit=5", group),
        )
        if label == "site":
            probes += (("no-fit", probes[-1][1], group),)
        for action, url, body in probes:
            if action == "no-fit":
                # Simulate one box above every destination ceiling. Keep the API checks.
                original_demand = physical_runs.demand_rows

                def high_demand(*args):
                    rows = original_demand(*args)
                    rows[0]["ceiling"] = 2147483647
                    return rows

                monkeypatch.setattr(physical_runs, "demand_rows", high_demand)
            for _ in range(3):
                start = perf_counter()
                response = client.post(url, json=body)
                ms = round(1000 * (perf_counter() - start), 2)
                samples.append(dict(scope=label, action=action, count=n, ms=ms, status=response.status_code))
                (output / "times.json").write_text(json.dumps(samples, indent=2))
                print(samples[-1], flush=True)
                data = ok(response)
                if action == "no-fit":
                    assert data == dict(items=[], has_more=False, layout=[])
                elif action == "ranges":
                    assert len(data["layout"]) == 40 and len(data["items"]) == 5
                    assert all(len(set(r["targets"])) == n for r in data["items"])
                    assert data["items"][0]["targets"] == results
                elif action == "manual":
                    assert [r["id"] for r in data["items"]] == [b["id"] for b in boxes[:n]]
                else:
                    ids = [m["destination_id"] for m in data["mappings"]]
                    assert len(set(ids)) == n and (not results or results == ids)
                    results = ids
            original = psycopg.Connection.execute

            def capture(conn, query, params=None, **kwargs):
                if isinstance(query, str) and (
                    query in (physical_branches.PATHS, physical_branches.SLOTS, physical_runs.RUNS)
                    or "SELECT 1 FROM physical_move_holds WHERE" in query
                ):
                    assert conn.info.dbname.startswith("erms_messaging_test_acl_")
                    plan = original(conn, "EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + query, params).fetchone()
                    filename = output / f"{label}-{action}-{len(list(output.glob('*.json')))}.json"
                    filename.write_text(json.dumps(plan["QUERY PLAN"], indent=1))
                return original(conn, query, params, **kwargs)

            with monkeypatch.context() as context:
                context.setattr(psycopg.Connection, "execute", capture)
                ok(client.post(url, json=body))
    assert max(s["ms"] for s in samples) <= 3000, samples
