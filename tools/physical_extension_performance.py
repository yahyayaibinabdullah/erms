"""Measure delivery and loan decision summaries and five-item inspection pages."""

from datetime import datetime, timedelta, timezone
from math import ceil
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import psycopg


def prepare(db, login, reader, requester, shelves):
    from backend.services.api import physical_loans as loans
    from backend.services.api import physical_request_groups as groups
    from backend.services.api import physical_requests as requests

    db.execute(
        """SELECT set_config('app.event_source','seeding',true),
        set_config('app.user_id',%s,true),set_config('app.creator_acl_role_id','',true),
        set_config('app.location_change_authorized','authorized',true),
        set_config('app.change_reason','Prepare the extension request',true)""",
        (str(requester),),
    )
    last = db.execute("SELECT max(id) AS id FROM aggregations").fetchone()["id"]
    db.execute(
        """INSERT INTO aggregations(id,aggregation_number,title,classification_id,
        owning_org_unit_id,medium,security_level_id,current_space_id,assigned_space_id)
        SELECT %s+n,'EXT-'||code,'Extension file '||code,classification_id,
        owning_org_unit_id,'physical',security_level_id,shelf,shelf
        FROM aggregations CROSS JOIN (
           SELECT n,lpad(n::text,3,'0') AS code,CASE WHEN n<=50 THEN %s ELSE %s END AS shelf
           FROM generate_series(1,100) n
        ) items WHERE id=1""",
        (last, shelves[-1], shelves[-2]),
    )
    db.execute(
        """INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
        SELECT a.id,'role',r.id,p.id FROM aggregations a CROSS JOIN roles r CROSS JOIN permissions p
        WHERE r.code='PERF' AND a.id BETWEEN %s AND %s AND p.code IN
        ('aggregation.view','aggregation.location.change','aggregation.physical_request.create',
        'aggregation.physical_request.fulfil') ON CONFLICT DO NOTHING""",
        (last + 1, last + 100),
    )
    now = datetime.now(timezone.utc).replace(microsecond=0)
    request = requests.submit_in_transaction(
        requests.Submit(
            command_id=uuid4(),
            aggregation_ids=list(range(last + 1, last + 101)),
            recipient_id=reader,
            purpose="Check the return dates",
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=1),
            return_at=now + timedelta(days=4),
        ),
        db,
    )
    ids = sorted(request["line_ids"])
    db.commit()
    login("reader")
    db.execute("SELECT set_config('app.event_source','seeding',true)")
    later = now + timedelta(days=5)
    for action in ("review", "approve"):
        for row in requests.detail_rows(db, ids):
            due = later if row["id"] >= ids[85] else now + timedelta(days=4)
            command = requests.Decision(
                action=action,
                version=row["version"],
                command_id=uuid4(),
                approved_deadline=due if action == "approve" else None,
            )
            requests.apply_decision(db, row, command, reader)
    # Use the same connection for all fixture changes. Time only the inspection requests.
    for version, action in enumerate(("dispatch", "extend"), 3):
        body = dict(
            command_id=str(uuid4()),
            action=action,
            lines=[dict(id=i, version=version) for i in ids],
        )
        if action == "extend":
            body["reason"] = "The audit needs five more days"
            body["deadline"] = (now + timedelta(days=9)).isoformat()
        result = groups.handle_in_transaction(request["id"], loans.Handling(**body), db)
        assert result["line_ids"] == ids
    db.commit()
    return (
        request["id"],
        ids,
        later.isoformat(),
    )


def exercise(
    client, db, login, reader, requester, shelves, repeats, samples, plans, expectations
):
    from backend.services.api import physical_loans as loans
    from backend.services.api import physical_request_groups as groups

    key, ids, later = prepare(db, login, reader, requester, shelves)
    endpoint = f"/api/v1/physical-requests/groups/{key}/extension-items"
    inspect_pages(
        client,
        db,
        login,
        endpoint.replace("extension-items", "handover-items"),
        "handover",
        "handover",
        ids,
        later,
        repeats,
        samples,
        plans,
        expectations,
    )
    for action, name in (
        ("approve_extension", "extension"),
        ("reject_extension", "reject extension"),
        ("recall", "recall"),
    ):
        if action == "recall":
            login("reader")
            db.execute("SELECT set_config('app.event_source','seeding',true)")
            for version, op in enumerate(("reject_extension", "handover"), 5):
                result = groups.handle_in_transaction(
                    key,
                    loans.Handling(
                        action=op,
                        command_id=uuid4(),
                        reason=(
                            "The next loan starts soon"
                            if op == "reject_extension"
                            else None
                        ),
                        lines=[dict(id=i, version=version) for i in ids],
                        recipient_id=reader if op == "handover" else None,
                    ),
                    db,
                )
                assert result["line_ids"] == ids
            db.commit()
            for version, scope, previews, op, explanation in (
                (7, "mine", ("acknowledge", "non_receipt"), "non_receipt", "Delivery did not arrive"),
                (8, "staff", ("resend_ack", "redeliver"), "resend_ack", "Located at reception"),
                (9, "mine", (), "acknowledge", None),
            ):
                login("reader")
                path = endpoint.rsplit("/", 1)[0]
                params = dict(scope=scope, limit=5, review_offset=0)
                query = f"physical requests {op} selection"
                expectations[f"reader/{query}"] = dict(filter=params, ids=ids[:5], selection=ids)
                for rep in range(repeats):
                    start = perf_counter()
                    response = client.get(path, params=params)
                    samples.append(dict(identity="reader", query=query, page=0, repeat=rep,
                                        seconds=perf_counter() - start))
                    assert response.status_code == 200, response.text
                    rows = response.json()
                    assert [i["id"] for i in rows["items"]] == ids[:5]
                    assert [i["id"] for i in rows["receipt_selection"]] == ids
                    assert all(i["version"] == version and i["selection_total"] == len(ids)
                               for i in rows["receipt_selection"])
                # Get the selection plan outside the timed requests.
                statements = []
                execute = psycopg.Connection.execute

                def capture(conn, sql, params=None, **kwargs):
                    if isinstance(sql, str) and "visible_lines AS MATERIALIZED" in sql:
                        statements.append((sql, params))
                    return execute(conn, sql, params, **kwargs)

                with patch.object(psycopg.Connection, "execute", capture):
                    assert client.get(path, params=params).status_code == 200
                assert len(statements) == 1
                plans[f"reader/{query}"] = [
                    db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, args)
                    .fetchone()["QUERY PLAN"]
                    for sql, args in statements
                ]
                for preview in previews:
                    inspect_pages(client, db, login, path + "/handover-items", preview,
                                  preview, ids, later, repeats, samples, plans, expectations)
                login("reader")
                db.execute("SELECT set_config('app.event_source','seeding',true)")
                fields = dict(command_id=uuid4(), action=op, reason=explanation,
                              lines=[dict(id=i, version=version) for i in ids])
                if scope == "mine":
                    result = groups.recipient_in_transaction(key, groups.Recipient(**fields), db)
                else:
                    result = groups.handle_in_transaction(key, loans.Handling(**fields), db)
                assert result["line_ids"] == ids
                db.commit()
        inspect_pages(
            client,
            db,
            login,
            endpoint,
            action,
            name,
            ids,
            later,
            repeats,
            samples,
            plans,
            expectations,
        )

    login("reader")
    db.execute("SELECT set_config('app.event_source','seeding',true)")
    result = groups.handle_in_transaction(
        key,
        loans.Handling(
            action="return_transit",
            command_id=uuid4(),
            reason="Bring the items back to the Site",
            lines=[dict(id=i, version=10) for i in ids],
        ),
        db,
    )
    assert result["line_ids"] == ids
    db.commit()

    advance_pages(
        client, db, login, requester, key, ids, repeats, samples, plans, expectations
    )

    for action, version in (("receive", 11), ("reshelve", 12)):
        login("reader")
        query = f"physical requests {action} selection"
        params = dict(scope="staff", limit=5, review_offset=0)
        expectations[f"reader/{query}"] = dict(
            filter=params, ids=ids[:5], selection=ids
        )
        for rep in range(repeats):
            start = perf_counter()
            response = client.get(endpoint.rsplit("/", 1)[0], params=params)
            samples.append(
                dict(
                    identity="reader",
                    query=query,
                    page=0,
                    repeat=rep,
                    seconds=perf_counter() - start,
                )
            )
            assert response.status_code == 200, response.text
            members = response.json()
            assert [r["id"] for r in members["items"]] == ids[:5]
            assert [r["id"] for r in members["return_selection"]] == ids
            assert all(
                r["version"] == version and r["selection_total"] == 100
                for r in members["return_selection"]
            )
        inspect_pages(
            client,
            db,
            login,
            endpoint.replace("extension-items", "return-items"),
            action,
            action,
            ids,
            later,
            repeats,
            samples,
            plans,
            expectations,
        )
        if action == "receive":
            login("reader")
            db.execute("SELECT set_config('app.event_source','seeding',true)")
            result = groups.handle_in_transaction(
                key,
                loans.Handling(
                    action=action,
                    command_id=uuid4(),
                    condition="Good",
                    staging_area="Returns desk",
                    lines=[dict(id=i, version=version) for i in ids],
                ),
                db,
            )
            assert result["line_ids"] == ids
            db.commit()


def advance_pages(
    client, db, login, requester, prior, previous, repeats, samples, plans, expectations
):
    """Check the initial staff selection and each subsequent page during return transit."""
    from backend.services.api import physical_requests as requests

    db.execute(
        """SELECT set_config('app.event_source','seeding',true),
        set_config('app.user_id',%s,true)""",
        (str(requester),),
    )
    units = db.execute(
        "SELECT aggregation_id FROM physical_request_lines WHERE request_id=%s ORDER BY id",
        (prior,),
    ).fetchall()
    start = datetime.now(timezone.utc) + timedelta(days=12)
    future = requests.submit_in_transaction(
        requests.Submit(
            command_id=uuid4(),
            aggregation_ids=[u["aggregation_id"] for u in units],
            recipient_id=requester,
            purpose="Check the next booking",
            starts_at=start,
            ends_at=start + timedelta(days=1),
            return_at=start + timedelta(days=4),
        ),
        db,
    )
    db.commit()
    ids = future["line_ids"]
    assert len(ids) == len(previous) == 100
    path = f"/api/v1/physical-requests/groups/{future['id']}"
    for who, status in (("reader", 200), ("denied", 403)):
        login(who)
        for label, item in (("details", ids[-1]), ("link", previous[-1])):
            query = f"physical requests advance {label}"
            expected = 200 if who == "reader" else 404
            url = f"/api/v1/physical-requests/lines/{item}"
            expectations[f"{who}/{query}"] = dict(path=url, status=expected)
            for rep in range(repeats):
                then = perf_counter()
                response = client.get(url)
                samples.append(
                    dict(
                        identity=who,
                        query=query,
                        page=0,
                        repeat=rep,
                        seconds=perf_counter() - then,
                    )
                )
                assert response.status_code == expected, response.text
                if expected == 200:
                    row = response.json()
                    assert row["id"] == item
                    if label == "details":
                        assert row["can_book_ahead"]
                        assert row["outstanding"]["id"] == previous[-1]
                    else:
                        assert (
                            row["request_id"] == prior
                            and row["state"] == "return_in_transit"
                        )
                        assert row["outstanding"] is None
        query = "physical requests advance pages"
        key = f"{who}/{query}"
        first = dict(scope="staff", limit=5, review_offset=0)
        expectations[key] = dict(
            filter=first,
            ids=ids if status == 200 else [],
            status=status,
            earlier=previous if status == 200 else [],
        )
        for offset in range(0, len(ids) if status == 200 else 1, 5):
            params = dict(scope="staff", limit=5, offset=offset) if offset else first
            for rep in range(repeats):
                then = perf_counter()
                response = client.get(path, params=params)
                samples.append(
                    dict(
                        identity=who,
                        query=query,
                        page=offset // 5,
                        repeat=rep,
                        seconds=perf_counter() - then,
                    )
                )
                assert response.status_code == status, response.text
                if status != 200:
                    continue
                data = response.json()
                assert data["review_count"] == data["total"] == 100
                assert [r["id"] for r in data["review_selection"]] == (
                    [] if offset else ids
                )
                assert [r["id"] for r in data["items"]] == ids[offset : offset + 5]
                assert all(
                    r["can_book_ahead"] and not r["in_storage"]
                    for r in data["items"] + data["review_selection"]
                )
                assert [r["outstanding"] for r in data["items"]] == [
                    dict(id=i, request_id=prior, state="return_in_transit")
                    for i in previous[offset : offset + 5]
                ]
        if status != 200:
            continue
        statements = []
        execute = psycopg.Connection.execute

        def capture(conn, sql, params=None, **kwargs):
            if isinstance(sql, str) and any(
                token in sql
                for token in (
                    "visible_lines AS MATERIALIZED",
                    "physical_request_outstanding(",
                    "SELECT s.id,s.request_id,l.state",
                )
            ):
                statements.append((sql, params))
            return execute(conn, sql, params, **kwargs)

        with patch.object(psycopg.Connection, "execute", capture):
            assert client.get(path, params=first).status_code == 200
        assert len(statements) == 3
        plans[key] = [
            db.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, args
            ).fetchone()["QUERY PLAN"]
            for sql, args in statements
        ]


def inspect_pages(
    client,
    db,
    login,
    endpoint,
    action,
    name,
    ids,
    later,
    repeats,
    samples,
    plans,
    expectations,
):
    returns = action in ("receive", "reshelve")
    delivery = endpoint.endswith("/handover-items")
    version = {"acknowledge": 7, "non_receipt": 7, "resend_ack": 8, "redeliver": 8,
               "recall": 10, "receive": 11, "reshelve": 12}.get(action, 5)
    lines = [dict(id=i, version=version) for i in ids]
    cases = (
        ("reader", "summary", {}, []),
        ("reader", "pages", {}, ids),
        (
            "reader",
            "common",
            dict(q="extension file", sort="title", descending=True),
            ids[::-1],
        ),
        ("reader", "group", dict(due_at=later, sort="due_at"), ids[85:]),
        ("reader", "number", dict(q="ext-100", sort="aggregation_number"), ids[-1:]),
        ("reader", "absent", dict(q="no match"), []),
        ("denied", "pages", {}, []),
    )
    if delivery:
        cases = [c for c in cases if c[1] != "group"]
    if action == "receive":
        cases = [c for c in cases if c[1] not in ("group", "summary")]
    if action == "reshelve":
        cases = [
            ("reader", "summary", {}, []),
            ("reader", "first home", dict(group_id=ids[0]), ids[:50]),
            ("reader", "second home", dict(group_id=ids[50]), ids[50:]),
            (
                "reader",
                "common",
                dict(
                    group_id=ids[0], q="extension file", sort="title", descending=True
                ),
                ids[:50][::-1],
            ),
            ("reader", "number", dict(group_id=ids[50], q="ext-100"), ids[50:]),
            *cases[-2:],
        ]
    for who, label, criteria, expected in cases:
        login(who)
        key = f"{who}/physical requests/{name} {label}"
        expectations[key] = dict(ids=expected, filter=criteria, selection=ids)

        def read(page):
            offset = None if label == "summary" and not returns else page * 5
            body = dict(lines=lines, offset=offset, **criteria)
            if action != "handover":
                body["action"] = action
            return client.post(endpoint, json=body)

        for page in range(max(1, ceil(len(expected) / 5))):
            for rep in range(repeats):
                start = perf_counter()
                result = read(page)
                samples.append(
                    dict(
                        identity=who,
                        query=f"physical requests {name} {label}",
                        page=page,
                        repeat=rep,
                        seconds=perf_counter() - start,
                    )
                )
                if who == "denied":
                    assert result.status_code == 404, result.text
                    continue
                assert result.status_code == 200, result.text
                data = result.json()
                if delivery:
                    assert data["total"] == len(expected), data
                    assert len(data["items"]) <= 5
                elif returns:
                    assert data["total"] == len(expected), data
                    assert data["group_total"] == (
                        0
                        if action == "receive" or label == "absent"
                        else 1 if label == "number" else 2
                    ), data
                    if action == "reshelve":
                        assert data["staging_area"] == "Returns desk"
                        groups = sorted(g["ids"] for g in data["groups"])
                        assert groups == (
                            []
                            if label == "absent"
                            else (
                                [ids[50:]]
                                if label == "number"
                                else [ids[:50], ids[50:]]
                            )
                        )
                else:
                    assert [g["n"] for g in data["groups"]] == [85, 15], data
                    assert all(
                        (g["requested_extension"] is None) == (action == "recall")
                        for g in data["groups"]
                    )
                    assert data["group_total"] == 2 and data["total"] == len(
                        expected
                    ), data
                assert [r["id"] for r in data["items"]] == expected[
                    page * 5 : page * 5 + 5
                ], key
        queries = []
        execute = psycopg.Connection.execute

        def capture(conn, query, params=None, **kwargs):
            if (
                isinstance(query, str)
                and (
                    "return_lines AS MATERIALIZED"
                    if returns
                    else (
                        "handover_lines AS MATERIALIZED"
                        if delivery
                        else "extension_lines AS MATERIALIZED"
                    )
                )
                in query
            ):
                queries.append((query, params))
            return execute(conn, query, params, **kwargs)

        with patch.object(psycopg.Connection, "execute", capture):
            read(page)
        assert queries, key
        plans[key] = [
            db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + q, args).fetchone()[
                "QUERY PLAN"
            ]
            for q, args in queries
        ]
