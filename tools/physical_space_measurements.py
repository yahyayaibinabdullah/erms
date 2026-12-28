"""Record the work in each space request. Run the plans after the timed calls."""
from contextlib import ExitStack
from os import getloadavg
from time import perf_counter, time
from unittest.mock import patch
from uuid import uuid4

import psycopg
import psutil
from tools.search_benchmark_support import local_db_cpu, route_setup_time


def maintenance(db):
    db.execute("SELECT pg_stat_clear_snapshot()")
    return db.execute("""SELECT t.relname, analyze_count, autoanalyze_count, autovacuum_count,
            last_analyze::text, last_autoanalyze::text, last_autovacuum::text, reltuples::bigint AS estimate
        FROM pg_stat_user_tables t JOIN pg_class c ON c.oid=t.relid
        WHERE schemaname='public' AND t.relname IN ('spaces','space_sites','space_hierarchies',
            'space_site_grants','physical_boxes','physical_scan_items','aggregations','aggregation_acl_grants')
        ORDER BY t.relname""").fetchall()


def timed_request(call, query, repeat, samples, statements, *, page=0, identity="reader"):
    """Include the first call in the total. Record route setup and SQL time separately."""
    execute = psycopg.Connection.execute
    sample = dict(query=query, identity=identity, page=page, repeat=repeat,
                  load=getloadavg()[0], sql_ms=0, components_ms={})
    markers = {
        "permitted AS MATERIALIZED": "picker",
        "INSERT INTO physical_scan_items(session_id,kind,entity_id,expected": "manifest",
        "readable_items AS (": "inventory page",
        "FROM impact": "impact",
    }

    selection = query.startswith("physical requests ") and (
        query.endswith(" selection") or query.startswith("physical requests groups items")
    )
    measured = {"manifest", "inventory page", "membership"}
    if selection:
        measured.add("details")
    if query == "recommend 40 boxes with 56 members":
        markers = {
            "WITH selected_boxes AS MATERIALIZED": "boxes",
            "WHERE current_box_id=ANY": "members",
            "WITH RECURSIVE candidate_ids AS MATERIALIZED": "permissions",
            "WITH RECURSIVE supplied AS MATERIALIZED": "requirements",
            "WITH RECURSIVE tree AS (": "placement",
        }
        measured.update(markers.values())

    def capture(connection, statement, params=None, **options):
        if isinstance(statement, str) and "FROM pg_stat_activity" in statement:
            return execute(connection, statement, params, **options)
        name = next((v for k, v in markers.items() if isinstance(statement, str) and k in statement), None)
        if name:
            counts = sample.setdefault("statement_counts", {})
            counts[name] = counts.get(name, 0) + 1
        if name in measured:
            before = local_db_cpu(connection)
            sample.setdefault("statement_start", {})[name] = time()
            sample["backend_pid"] = connection.info.backend_pid
        start = perf_counter()
        result = execute(connection, statement, params, **options)
        elapsed = (perf_counter() - start) * 1000
        # A message worker can use a different connection at the same time.
        if not selection or name:
            sample["sql_ms"] += elapsed
        if name in measured:
            after = local_db_cpu(connection)
            if before is not None and after is not None:
                sample.setdefault("database_cpu_ms", {})[name] = (after - before) * 1000
        if name:
            if "AS value FROM impact" in statement:
                name = "digest"
            sample["components_ms"][name] = elapsed
            phase = "first" if page == repeat == 0 else "repeat"
            statements[identity, query, phase, page, name] = statement, params
        return result

    if selection or query.startswith("physical requests advance "):
        markers = {
            "visible_lines AS MATERIALIZED": "membership",
            "WITH request_page AS MATERIALIZED": "details",
            "SELECT s.id,s.request_id,l.state": "prior",
        }
    with ExitStack() as stack:
        stack.enter_context(patch.object(psycopg.Connection, "execute", capture))
        stack.enter_context(route_setup_time(sample))
        if selection:
            sample["available_before"] = psutil.virtual_memory().available
            sample["swap_in_before"] = psutil.swap_memory().sin
        sample["time"] = time()
        start = perf_counter()
        response = call()
        sample["seconds"] = perf_counter() - start
        if selection:
            sample["available_after"] = psutil.virtual_memory().available
            sample["swap_in_after"] = psutil.swap_memory().sin
    samples.append(sample)
    return response


def explain(db, statements, plans):
    """Use the same user and inputs. Roll back each copy of the inventory insert."""
    for (identity, query, phase, page, name), (statement, params) in statements.items():
        with db.transaction(force_rollback=True):
            if name == "manifest":
                key = uuid4()
                db.execute("""INSERT INTO physical_scan_sessions(id,actor_id,site_id,action,mode,subtree,step)
                    SELECT %s,actor_id,site_id,action,mode,subtree,'space'
                    FROM physical_scan_sessions WHERE id=%s""", (key, params["id"]))
                params = dict(params, id=key)
            plan = db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, params)
            key = f"{identity}/{query}/{phase}/{page}/{name}"
            plans[key] = plan.fetchone()["QUERY PLAN"]
    statements.clear()
