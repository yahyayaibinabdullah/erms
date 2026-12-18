"""Measure an inherited location preview, bulk placement review, and scanner item input."""

from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4
from unittest.mock import patch

import psycopg
from tools.physical_space_measurements import explain, timed_request


def check_empty_shelves(db, destinations):
    """Measure only the load checks. The connection can still have earlier counts."""
    assert len(set(destinations)) == 6

    def counters():
        return db.execute(
            """SELECT relname, seq_scan, seq_tup_read, idx_tup_fetch
               FROM pg_stat_xact_user_tables
               WHERE schemaname='public' AND relname IN ('aggregations','records')
               ORDER BY relname"""
        ).fetchall()

    with db.transaction():
        assert db.execute("SHOW track_counts").fetchone()["track_counts"] == "on"
        before = counters()
        db.execute(
            """SELECT public.physical_check_space_load(id)
               FROM unnest(%s::bigint[]) AS shelf(id)""",
            (destinations,),
        ).fetchall()
        reads = counters()
    for start, stop in zip(before, reads, strict=True):
        assert start["relname"] == stop["relname"]
        for key in ("seq_scan", "seq_tup_read", "idx_tup_fetch"):
            stop[key] -= start[key]
    assert [row["relname"] for row in reads] == ["aggregations", "records"]
    assert all(row["seq_scan"] == row["seq_tup_read"] == row["idx_tup_fetch"] == 0 for row in reads), reads
    return reads


def exercise(
    client, db, password, site, shelves, boxes, root, repeats, samples, plans, expectations
):
    base = "/api/v1/physical-spaces"
    actor = db.execute(
        "SELECT id FROM users WHERE email='reader@performance.invalid'"
    ).fetchone()["id"]
    role = db.execute("SELECT id FROM roles WHERE code='PERF'").fetchone()["id"]
    db.execute(
        "SELECT set_config('app.user_id',%s,true),set_config('app.creator_acl_role_id',%s,true)",
        (str(actor), str(role)),
    )
    children = sorted(
        r["id"]
        for r in db.execute(
            """INSERT INTO aggregations(id,aggregation_number,title,parent_aggregation_id,
        owning_org_unit_id,medium,security_level_id)
        SELECT (SELECT max(id) FROM aggregations)+n,'INHERIT-'||n,'Folder '||n,a.id,a.owning_org_unit_id,'physical',a.security_level_id
        FROM aggregations a CROSS JOIN generate_series(1,100) n WHERE a.id=%s RETURNING id""",
            (root,),
        )
    )
    db.commit()
    destinations = shelves[-6:]
    before = check_empty_shelves(db, destinations)
    # Update the statistics after the addition of the 100 children.
    db.execute("""ANALYZE public.aggregations, public.physical_boxes, public.spaces,
                  public.space_sites, public.space_hierarchies, public.aggregation_acl_grants,
                  public.physical_scan_items, public.physical_scan_sessions""")
    db.commit()
    expectations["empty shelf validation"] = {
        "destinations": destinations,
        "before_analyze": before,
        "after_analyze": check_empty_shelves(db, destinations),
    }
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    client.post(
        "/api/v1/auth/login",
        json={"email": "reader@performance.invalid", "password": password},
    ).raise_for_status()
    client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]

    db.execute("SELECT set_config('app.user_id',%s,true)", (str(actor),))
    captured = {}
    statements = {}
    markers = {
        "six-box placement preview": "FROM terminals t LEFT JOIN LATERAL",
        "one box scan": "totals AS (",
    }

    def timed(path, payload, query, repeat):
        original = psycopg.Connection.execute

        def capture(connection, statement, params=None, **kwargs):
            if isinstance(statement, str) and markers[query] in statement:
                captured[query] = (statement, params)
            return original(connection, statement, params, **kwargs)

        with patch.object(psycopg.Connection, "execute", capture):
            start = perf_counter()
            response = client.post(path, json=payload)
            elapsed = perf_counter() - start
        samples.append(
            dict(
                query=query,
                identity="reader",
                page=0,
                repeat=repeat,
                seconds=elapsed,
            )
        )
        assert response.status_code == 200, response.text
        return response.json()

    selected = boxes[1:7]
    mappings = [
        dict(kind="box", id=box, destination_id=shelf)
        for box, shelf in zip(selected, destinations, strict=True)
    ]
    group = dict(
        mode="relocate",
        items=[{"kind": "box", "id": box} for box in selected],
        mappings=mappings,
        reason="Review six boxes",
    )

    def scan_label(kind, identity):
        result = client.post(f"{base}/labels/{kind}/{identity}")
        result.raise_for_status()
        return result.json()["payload"]

    space_label = scan_label("space", shelves[1])
    box_label = scan_label("box", selected[0])
    expectations["inherited location preview"] = {
        "total": 100,
        "first_page": children[:50],
    }
    expectations["six-box placement preview"] = selected
    expectations["one box scan"] = [selected[0]]
    for repeat in range(repeats):
        payload = dict(current_space_id=shelves[-1], current_box_id=None)
        response = timed_request(
            lambda: client.post(f"/api/v1/aggregations/{root}/location-preview", json=payload),
            "inherited location preview", repeat, samples, statements)
        samples[-1]["params"] = dict(aggregation_id=root, **payload)
        response.raise_for_status()
        review = response.json()
        assert (
            review["affected_descendant_count"] == len(children)
            and review["preview_truncated"]
        )
        assert [row["entity_id"] for row in review["affected_descendants"]] == children[
            :50
        ]
        group_review = timed(
            base + "/bulk/preview", group, "six-box placement preview", repeat
        )
        assert sorted(
            row["id"] for row in group_review["items"] if row["kind"] == "box"
        ) == sorted(selected)
        session = uuid4()
        path = f"{base}/scan-sessions/{session}"
        state = client.put(
            f"{base}/sites/{site}/scan-sessions/{session}", json={"action": "inventory"}
        )
        state.raise_for_status()

        def input_value(label, version):
            return dict(
                value=label,
                version=version,
                event_id=str(uuid4()),
                observed_at=datetime.now(timezone.utc).isoformat(),
            )

        space = client.post(
            path + "/input", json=input_value(space_label, state.json()["version"])
        )
        space.raise_for_status()
        result = timed(
            path + "/input",
            input_value(box_label, space.json()["version"]),
            "one box scan",
            repeat,
        )
        assert result["count"] == 1 and any(
            row["id"] == selected[0] and row["kind"] == "box" and row["outcome"] == "found"
            for row in result["items"]
        )
    assert any(key[-1] == "impact" for key in statements)
    explain(db, statements, plans)
    for name in markers:
        statement, params = captured[name]
        plan = db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, params)
        plans["reader/" + name] = [plan.fetchone()["QUERY PLAN"]]
