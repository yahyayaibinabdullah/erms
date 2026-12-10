"""Check the Profile selector on the disposable search database."""
import json
import math
import statistics
import time

import psycopg
from fastapi.testclient import TestClient


def exercise_profiles(url, output, repeats):
    from backend.services.api.main import app
    from backend.services.api.user_management import PROFILE_REFERENCE_SQL
    from tools.check_search_performance import PASSWORD

    path = "/api/v1/profiles/reference"
    samples, plans = [], {}
    with psycopg.connect(url) as connection, TestClient(app) as client:
        connection.execute("""
            INSERT INTO profiles(code, name)
            SELECT 'SELECTOR-' || n, 'Selector profile ' || n
              FROM generate_series(100, 174) n
        """)
        connection.commit()
        selected = connection.execute("SELECT id FROM profiles WHERE code='SPACE_MANAGER'").fetchone()[0]
        rows = connection.execute("""
            SELECT id,code FROM profiles
             ORDER BY lower(COALESCE(NULLIF(translations->'en'->>'name',''),name)),lower(code),id
        """).fetchall()
        all_ids = [identity for identity, _ in rows]
        matching = [identity for identity, code in rows if code.startswith("SELECTOR-")]
        assert len(matching) == 75
        assert client.get(path).status_code == 401
        client.post("/api/v1/auth/login", json={"email": "reader@performance.invalid",
                                               "password": PASSWORD}).raise_for_status()
        cases = [("browse", {}, all_ids), ("broad", {"q": "selector-"}, matching),
                 ("selected", {"selected_id": selected}, [selected]),
                 ("code", {"q": "SPACE_MANAGER"}, [selected]), ("empty", {"q": "absent-profile"}, [])]
        for name, criteria, expected in cases:
            for offset in range(0, max(1, len(expected)), 25):
                params = {**criteria, "limit": 25, "offset": offset}
                ids = expected[offset:offset + 25]
                for repeat in range(repeats):
                    started = time.perf_counter()
                    response = client.get(path, params=params)
                    seconds = time.perf_counter() - started
                    response.raise_for_status()
                    actual = [item["id"] for item in response.json()]
                    samples.append(dict(case=name, params=params, repeat=repeat, expected=ids,
                                        received=actual, seconds=seconds))
                    assert actual == ids, (params, actual, ids)
                plans[f"{name}-{offset}"] = connection.execute(
                    "EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + PROFILE_REFERENCE_SQL,
                    dict(ids=[selected] if "selected_id" in criteria else None,
                         q=f"%{criteria['q']}%" if "q" in criteria else None,
                         lang="en", limit=25, offset=offset),
                ).fetchone()[0]
    times = sorted(sample["seconds"] for sample in samples)
    slow = [s for s in samples if s["seconds"] > 3]
    report = dict(profile_count=len(all_ids), samples=samples, count=len(times),
                  median=statistics.median(times), p95=times[math.ceil(.95 * len(times)) - 1],
                  maximum=max(times), above_target=slow)
    (output / "profile-selector-results.json").write_text(json.dumps(report, indent=2))
    (output / "profile-selector-plans.json").write_text(json.dumps(plans, indent=2))
    assert not slow, slow
