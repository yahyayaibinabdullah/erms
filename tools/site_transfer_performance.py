"""Check Site import review pages on the disposable Spaces fixture."""

from time import perf_counter
from unittest.mock import patch

import psycopg


def review_pages(
    client, db, base, password, site, repeats, samples, plans, expectations
):
    from backend.services.api.site_transfer_format import encode

    def login(who):
        client.cookies.clear()
        client.headers.pop("X-CSRF-Token", None)
        result = client.post(
            "/api/v1/auth/login",
            json={"email": who + "@performance.invalid", "password": password},
        )
        result.raise_for_status()
        client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]

    login("reader")
    # Check a full page, the end of the list, and an older operation by ID.
    result = db.execute(
        """INSERT INTO space_operations(id,kind,site_id,requested_by,source,inputs,state,finished_at,requested_at,download_expires_at)
           SELECT gen_random_uuid(),'export',%s,u.id,'seeding','{}','succeeded',now(),now(),now()+interval '2 hours'
           FROM users u CROSS JOIN generate_series(1,105)
           WHERE u.email='reader@performance.invalid' RETURNING id""",
        (site,),
    ).fetchall()
    db.commit()
    expected_ids = sorted([str(r["id"]) for r in result], reverse=True)
    expectations["reader/Site transfers"] = expected_ids
    for start in range(0, 105, 10):
        for rep in range(repeats):
            begin = perf_counter()
            response = client.get(
                base + "/transfers", params={"limit": 10, "offset": start}
            )
            samples.append(
                dict(
                    identity="reader",
                    query="Site transfers",
                    page=start // 10,
                    repeat=rep,
                    seconds=perf_counter() - begin,
                )
            )
            response.raise_for_status()
            page = response.json()
            assert [r["id"] for r in page["items"]] == expected_ids[start : start + 10]
            assert page["more"] == (start + 10 < len(expected_ids))
    for rep in range(repeats):
        begin = perf_counter()
        response = client.get(
            base + "/transfers", params={"operation_id": expected_ids[-1]}
        )
        samples.append(
            dict(
                identity="reader",
                query="Site transfer status",
                page=0,
                repeat=rep,
                seconds=perf_counter() - begin,
            )
        )
        assert [r["id"] for r in response.json()["items"]] == expected_ids[-1:]
    package = client.post(
        f"{base}/sites/{site}/export",
        json={"include_security": True, "include_contact": True},
    )
    package.raise_for_status()
    package = package.json()
    role = db.execute("SELECT id FROM roles WHERE code='SPACE-BENCH'").fetchone()["id"]
    options = encode({"creating_role_id": role, "site_code": "ST-TRANSFER"}).decode()

    def post(raw, start):
        return client.post(
            base + "/imports/preview",
            files={"file": ("site.json", raw, "application/json")},
            data={"options": options},
            params={"limit": 25, "offset": start},
        )

    def measure(data, label, pages):
        raw = encode(data)
        expected = [
            n["ref"]
            for kind in data["levels"]
            for n in sorted(
                (s for s in data["spaces"] if s["type"] == kind),
                key=lambda s: (s["parent"] or "", s["storage_order"], s["ref"]),
            )
        ]
        for start in pages:
            key = f"{label} at {start}"
            expectations[key] = expected[start : start + 25]
            for rep in range(repeats):
                begin = perf_counter()
                reply = post(raw, start)
                samples.append(
                    dict(
                        identity="reader",
                        query=label,
                        page=start // 25,
                        repeat=rep,
                        seconds=perf_counter() - begin,
                        file_bytes=len(raw),
                        spaces=len(expected),
                    )
                )
                reply.raise_for_status()
                view = reply.json()
                assert view["ready"] and view["total"] == len(expected), key
                assert [s["ref"] for s in view["spaces"]] == expectations[key], key

    measure(package, "Site import review", range(0, len(package["spaces"]), 25))
    statements = []
    execute = psycopg.Connection.execute

    def capture(conn, query, params=None, **kwargs):
        if isinstance(query, str) and (
            "unnest(%s::text[]) k(source)" in query
            or "FROM space_operations w LEFT JOIN allowed_sites" in query
        ):
            statements.append((query, params))
        return execute(conn, query, params, **kwargs)

    with patch.object(psycopg.Connection, "execute", capture):
        post(encode(package), 0).raise_for_status()
        client.get(
            base + "/transfers", params={"limit": 10, "offset": 100}
        ).raise_for_status()
        client.get(
            base + "/transfers", params={"operation_id": expected_ids[-1]}
        ).raise_for_status()
    plans["Site import exact reference matches and transfer pages"] = [
        db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + q, params).fetchone()[
            "QUERY PLAN"
        ]
        for q, params in statements
    ]
    original = encode(package)
    # This example has one Site and 78,524 children. Review 25 spaces per page.
    example_count = 78_525
    root, room = package["spaces"][:2]
    package["spaces"] = [root] + [
        dict(room, ref=f"x{i}", code=f"RM{i}", storage_order=i)
        for i in range(1, example_count)
    ]
    measure(package, "Site import review, 78,525 spaces", [0, example_count - 25])
    login("denied")
    assert client.get(base + "/transfers").status_code == 403
    for rep in range(repeats):
        begin = perf_counter()
        response = post(original, 0)
        samples.append(
            dict(
                identity="denied",
                query="Site import review",
                page=0,
                repeat=rep,
                seconds=perf_counter() - begin,
            )
        )
        assert response.status_code == 403
