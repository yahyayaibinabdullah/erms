"""Check the space benchmark with saved and synthetic measurements."""

import json

import pytest

from tools import check_space_performance as gate


def clicks():
    return gate.read(gate.DEFAULT_BASELINE)["clicks"]


def test_advance_booking_keeps_first_later_and_load_samples_separate():
    from tools.advance_booking_performance import report

    rows, plans, expected = [], {}, {}
    for count in (0, 4):
        query = "physical requests advance new" + (" loaded" if count else "")
        key = "reader/" + query
        expected[key] = dict(estimated_lines=156, background_readers=count,
                             background_reads=[10] * count)
        for page, seconds in enumerate((0.1, 3.1 if count else 0.02)):
            rows.append(dict(identity="reader", query=query, page=page, seconds=seconds,
                             components_ms={"membership": 12 + page}))
        plans[key + "/repeat/1/membership"] = [{"Plan": {"Plans": [
            {"Subplan Name": "CTE candidates", "Plan Rows": 1, "Actual Rows": 100},
            {"Relation Name": "aggregation_acl_grants", "Node Type": "Seq Scan",
             "Actual Rows": 54000, "Actual Loops": 100},
            {"Relation Name": "aggregation_acl_grants", "Actual Loops": 0},
        ]}}]
    groups = report(rows, plans, expected)
    assert len(groups) == 2
    assert groups["physical requests advance new"]["later"]["above_limit"] == []
    loaded = groups["physical requests advance new loaded"]
    assert loaded["first"]["api_ms"]["median"] == 100
    assert loaded["later"]["membership_ms"]["median"] == 13
    assert loaded["later"]["above_limit"] == rows[-1:]
    plan, = loaded["plans"].values()
    assert (plan["estimated"], plan["actual"]) == (1, 100)
    scan, = plan["scans"]
    assert scan["loops"] == 100


def test_advance_booking_probe_rejects_a_persistent_database():
    from types import SimpleNamespace
    from tools.advance_booking_performance import statistics_control

    db = SimpleNamespace(info=SimpleNamespace(dbname="persistent"))
    with pytest.raises(ValueError, match="disposable"), statistics_control(db, 1):
        pytest.fail("The check must stop before it changes table statistics.")


def test_compare_each_tab_and_each_stage():
    previous, _ = gate.measure(clicks(), [])
    slower = clicks()
    for sample in slower:
        if sample["selection"] == "Site" and sample["tab"] == "properties":
            sample["complete"] += 80
    current, _ = gate.measure(slower, [])
    changes, failures = gate.compare(previous, current)
    assert failures == ["Site/properties/complete median increased by 80.0 ms"]
    assert changes["Site/properties/paint"]["delta_ms"] == 0


def test_report_every_slow_sample_without_averaging_it_away():
    actions = clicks()
    actions[0]["paint"] = 3031
    actions[0]["complete"] = 3040
    requests = [dict(identity="reader", query="shelf grid", seconds=s) for s in (.001, 3, 3.1)]
    stats, slow = gate.measure(actions, requests)
    assert stats["API/reader/shelf grid"] == dict(count=3, median=3000, p95=3100, maximum=3100)
    assert [s["milliseconds"] for s in slow] == [3031, 3040, 3100]


def test_keep_first_request_in_the_gate_and_report_repeat_times():
    requests = [dict(identity="reader", query=name, page=0, repeat=i, seconds=seconds)
                for name in gate.OPERATIONS for i, seconds in enumerate((3.1, .01, .02))]
    groups = gate.phases(requests)
    metrics, failures = gate.measure(clicks(), requests)
    assert len(failures) == len(gate.OPERATIONS)
    for name in gate.OPERATIONS:
        assert groups[name]["first_ms"] == 3100
        assert groups[name]["subsequent"] == dict(count=2, median=15, p95=20, maximum=20)
        assert metrics["API/reader/" + name] == dict(count=3, median=20, p95=3100, maximum=3100)
    with pytest.raises(ValueError, match="Missing first"):
        gate.phases(requests[1:])


def test_reject_missing_clicks_and_mismatched_profiles(tmp_path):
    with pytest.raises(ValueError, match="six clicks"):
        gate.measure(clicks()[:-1], [])
    baseline = tmp_path / "reference.json"
    baseline.write_text(json.dumps({"profile": {"host": "other"}}))
    with pytest.raises(ValueError, match="same system"):
        gate.baseline(baseline, {"host": "local"})


def test_reject_a_failed_request():
    actions = clicks()
    actions[0]["api"][0][2] = 503
    with pytest.raises(ValueError, match="request failed"):
        gate.measure(actions, [])


def test_require_both_a_relative_and_an_absolute_increase():
    for old, new in ((400, 451), (10, 45)):
        _, failures = gate.compare({"tab": gate.stats([old])}, {"tab": gate.stats([new])})
        assert not failures


def test_saved_reference_requires_each_sample_group():
    reference = gate.read(gate.DEFAULT_BASELINE)
    previous = gate.baseline(gate.DEFAULT_BASELINE, reference["profile"])
    changes, failures = gate.compare(previous, reference["metrics"])
    assert not failures
    assert changes.keys() == previous.keys()
    for key in ("API/reader/slot grid", "Site/properties/complete"):
        current = reference["metrics"].copy()
        current[key] = {**current[key], "count": current[key]["count"] - 1}
        assert gate.compare(previous, current)[1] == [f"Missing or changed sample group {key}"]
        del current[key]
        assert gate.compare(previous, current)[1] == [f"Missing or changed sample group {key}"]


def test_command_fails_and_keeps_evidence_for_a_regression(tmp_path, monkeypatch):
    from subprocess import CompletedProcess

    calls = []
    report = gate.read(gate.DEFAULT_BASELINE)
    report["metrics"]["Site/holdings/complete"]["median"] += 100
    output = tmp_path / "evidence"

    def run(command, cwd):
        calls.append(command)
        return CompletedProcess(command, 0)

    monkeypatch.setattr(gate.subprocess, "run", run)
    monkeypatch.setattr(gate, "collect", lambda path: report)
    monkeypatch.setattr(gate.sys, "argv", ["benchmark", "--output", str(output)])
    assert gate.main() == 1
    assert len(calls) == 3
    assert "--space-tree-only" in calls[0]
    assert all("physical-tabs" in c for c in calls[1:])
    saved = gate.read(output / "summary.json")
    assert saved["failures"] == ["Site/holdings/complete median increased by 100.0 ms"]
    assert saved["comparison"]["Site/holdings/complete"]["delta_ms"] == 100
