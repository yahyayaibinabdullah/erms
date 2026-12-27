"""Check the separate trials and the attribution of stage measurements."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

from tools.controlled_performance import summary
from tools.search_benchmark_support import trace_operations, trace_request


def test_controlled_summary_preserves_each_overrun():
    rows = [
        dict(index=i, query=query, count=count, seconds=seconds, users=users)
        for i, (query, count, seconds, users) in enumerate([
            ("preview", 4, 3, 1), ("preview", 4, 1, 1), ("preview", 4, 3.001, 1),
            ("preview", 4, 4, 2), ("preview", 4, 5, 2), ("save", 4, 2, 1), ("preview", 100, 7, 1),
        ])
    ]
    groups = {(g["query"], g["count"], g["users"]): g for g in summary(rows)}
    assert len(groups) == 4
    assert groups["preview", 4, 1] == dict(query="preview", count=4, users=1, calls=3, median=3,
                                          p95=3.001, maximum=3.001, failures=[2])
    assert groups["preview", 4, 2]["failures"] == [3, 4]
    assert groups["preview", 100, 1]["failures"] == [6]
    assert not groups["save", 4, 1]["failures"]


def test_overlapping_requests_do_not_share_traces():
    gate = Barrier(2)

    def stage(connection):
        gate.wait(timeout=3)
        return connection.info.backend_pid

    module = SimpleNamespace(stage=stage)

    def request(pid):
        details = {}
        with trace_request(details):
            info = SimpleNamespace(backend_pid=pid, host="remote.invalid")
            assert module.stage(SimpleNamespace(info=info)) == pid
        return details

    with trace_operations(module, ["stage"]), ThreadPoolExecutor(max_workers=2) as pool:
        observed = list(pool.map(request, (10, 20)))
    assert module.stage is stage
    for expected, details in zip((10, 20), observed):
        row, = details["stages"]
        assert row["pid"] == expected and row["stage"] == "stage"
        assert row["elapsed_ms"] >= 0 and row["database_cpu_ms"] is None
