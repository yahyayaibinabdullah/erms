"""Measure the directory pages that the T01 acceptance test verifies."""

import json
import math
import statistics
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def pytest_addoption(parser):
    parser.addoption("--move-timings", help="New file for the move order page timings.")


@pytest.fixture(autouse=True)
def measure_pages(request, monkeypatch):
    output = request.config.getoption("move_timings")
    if not output or request.node.name != "test_order_directory_with_one_to_fifty_workers":
        yield
        return
    samples = []
    get = TestClient.get

    def measured(client, url, **kwargs):
        if not url.endswith("/physical-spaces/moves"):
            return get(client, url, **kwargs)
        start = time.perf_counter()
        response = get(client, url, **kwargs)
        elapsed = round((time.perf_counter() - start) * 1000, 3)
        data = response.json()
        params = kwargs.get("params", {})
        samples.append(
            dict(
                ms=elapsed,
                params=params,
                status=response.status_code,
                counts=data.get("counts"),
                ids=[row["id"] for row in data.get("items", [])],
            )
        )
        return response

    monkeypatch.setattr(TestClient, "get", measured)
    yield
    values = sorted(s["ms"] for s in samples)
    assert values, "The test did not read any directory pages."
    slow = [s for s in samples if s["ms"] > 3000]
    report = dict(
        samples=samples,
        over_target=slow,
        count=len(values),
        median=statistics.median(values),
        p95=values[math.ceil(len(values) * 0.95) - 1],
        maximum=values[-1],
    )
    with Path(output).open("x") as file:
        json.dump(report, file, indent=2)
    assert not slow, slow
