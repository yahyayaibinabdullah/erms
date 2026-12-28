"""Check access to a new physical request with old and current table statistics."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import os
from threading import Barrier, Event

import psycopg
from psycopg.rows import dict_row

from tools.physical_space_measurements import explain, timed_request


def connect(db):
    """Use the same disposable database as the API."""
    if not db.info.dbname.startswith("erms_search_perf_"):
        raise ValueError(
            "The advance booking check requires a disposable search database."
        )
    return psycopg.connect(
        os.environ["DATABASE_URL"], dbname=db.info.dbname, row_factory=dict_row
    )


@contextmanager
def statistics_control(db, workers):
    """Keep the pre-insert estimates until the first set of measurements ends."""
    if not workers:
        yield None
        return
    with connect(db) as guard:
        guard.execute("ANALYZE physical_request_lines")
        guard.commit()
        # Defer automatic analysis. The API can still insert and read request lines.
        guard.execute(
            "LOCK TABLE physical_request_lines IN SHARE UPDATE EXCLUSIVE MODE"
        )
        yield guard


@contextmanager
def background_reads(db, workers, statement, expected):
    """Replay the second page query on independent connections under the same actor."""
    sql, params = statement
    actor = db.execute("SELECT current_user_id() AS id").fetchone()["id"]
    ready = Barrier(workers + 1, timeout=30)
    stop = Event()
    counts = [0] * workers

    def read(index):
        try:
            with connect(db) as connection, connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute("SET LOCAL statement_timeout = '10s'")
                cursor.execute(
                    "SELECT set_config('app.user_id',%s,true)", (str(actor),)
                )
                while not stop.is_set():
                    row = cursor.execute(sql, params, prepare=False).fetchone()
                    assert (
                        row["total"] == len(expected) and row["ids"] == expected[5:10]
                    )
                    counts[index] += 1
                    if counts[index] == 1:
                        ready.wait()
        except BaseException:
            ready.abort()
            raise

    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = [pool.submit(read, i) for i in range(workers)]
        try:
            ready.wait()
            yield counts
        finally:
            stop.set()
            for task in tasks:
                task.result()


def measure_pages(
    client,
    db,
    path,
    who,
    status,
    prior,
    ids,
    previous,
    repeats,
    samples,
    plans,
    expectations,
    guard,
    workers,
):
    """Check the complete selection and each five-item page. Keep stress samples separate."""
    first = dict(scope="staff", limit=5, review_offset=0)
    controlled = guard is not None and status == 200
    for phase in (("new", "analyzed") if controlled else ("pages",)):
        if phase == "analyzed":
            guard.execute("ANALYZE physical_request_lines")
            guard.commit()
        estimate = db.execute(
            "SELECT reltuples::bigint AS n FROM pg_class WHERE oid='physical_request_lines'::regclass"
        ).fetchone()["n"]
        second_page = None
        for count in ((0, workers) if controlled else (0,)):
            query = "physical requests advance " + phase + (" loaded" if count else "")
            key = f"{who}/{query}"
            expected = expectations[key] = dict(
                filter=first,
                ids=ids if status == 200 else [],
                status=status,
                earlier=previous if status == 200 else [],
                estimated_lines=estimate,
                background_readers=count,
                path=path,
            )
            load = nullcontext([])
            if count:
                assert second_page is not None
                load = background_reads(db, count, second_page, ids)
            statements = {}
            with load as reads:
                for offset in range(0, len(ids) if status == 200 else 1, 5):
                    params = (
                        dict(scope="staff", limit=5, offset=offset) if offset else first
                    )
                    for rep in range(repeats):
                        response = timed_request(
                            lambda: client.get(path, params=params),
                            query,
                            rep,
                            samples,
                            statements,
                            page=offset // 5,
                            identity=who,
                        )
                        assert response.status_code == status, response.text
                        if status == 200:
                            check_page(response.json(), ids, previous, offset, prior)
                            assert "membership" in samples[-1]["components_ms"]
            expected["background_reads"] = reads
            if status != 200:
                continue
            second_page = statements[who, query, "repeat", 1, "membership"]
            # Record both query shapes and the last page after the timed calls.
            probes = {
                k: v
                for k, v in statements.items()
                if k[3] in (0, 1, 19) and (k[3] or k[2] == "first")
            }
            explain(db, probes, plans)


def check_page(data, ids, previous, offset, prior):
    assert data["review_count"] == data["total"] == 100
    assert [r["id"] for r in data["review_selection"]] == ([] if offset else ids)
    assert [r["id"] for r in data["items"]] == ids[offset : offset + 5]
    assert all(
        r["can_book_ahead"] and not r["in_storage"]
        for r in data["items"] + data["review_selection"]
    )
    assert [r["outstanding"] for r in data["items"]] == [
        dict(id=i, request_id=prior, state="return_in_transit")
        for i in previous[offset : offset + 5]
    ]


def plan_summary(node):
    """Keep the request estimate and each executed grant scan."""
    summary = {"scans": []}

    def visit(step):
        if step.get("Subplan Name") == "CTE candidates":
            summary.update(estimated=step["Plan Rows"], actual=step["Actual Rows"])
        table = step.get("Relation Name")
        if (
            table
            in ("aggregation_acl_grants", "aggregation_child_aggregation_acl_defaults")
            and step["Actual Loops"]
        ):
            summary["scans"].append(
                dict(
                    table=table,
                    method=step["Node Type"],
                    loops=step["Actual Loops"],
                    rows=step["Actual Rows"],
                )
            )
        for child in step.get("Plans", []):
            visit(child)

    visit(node)
    return summary


def report(samples, plans, expectations):
    """Separate the first page with its selection from all subsequent pages."""
    from tools.check_space_performance import stats

    groups = {}
    for sample in samples:
        if (
            sample["identity"] != "reader"
            or not sample["query"].startswith("physical requests advance ")
            or "membership" not in sample.get("components_ms", {})
        ):
            continue
        name = sample["query"]
        groups.setdefault(name, []).append(sample)
    results = {}
    for name, rows in groups.items():
        key = "reader/" + name
        scenario = expectations[key]
        results[name] = result = dict(
            estimated_lines=scenario["estimated_lines"],
            background_readers=scenario["background_readers"],
            background_reads=scenario["background_reads"],
            plans={
                k: plan_summary(plan[0]["Plan"])
                for k, plan in plans.items()
                if k.startswith(key + "/") and k.endswith("/membership")
            },
        )
        for phase, later in (("first", False), ("later", True)):
            part = [row for row in rows if bool(row["page"]) == later]
            result[phase] = dict(
                api_ms=stats([row["seconds"] * 1000 for row in part]),
                membership_ms=stats(
                    [row["components_ms"]["membership"] for row in part]
                ),
                above_limit=[row for row in part if row["seconds"] > 3],
            )
    return results
