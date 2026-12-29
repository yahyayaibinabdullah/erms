"""Check space management after a change. Use only the disposable test runners."""
import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
from math import ceil, isfinite
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.isolated_postgres import private_server

DEFAULT_BASELINE = ROOT / "docs/verification/space-three-reference-2026-12-18.json"
LOCATIONS = ("Site", "Room", "Small Site")
TABS = ("properties", "holdings", "history")
OPERATIONS = ("place search", "freeze room inventory", "inherited location preview")


def read(path):
    return json.loads(path.read_text())


def stats(values):
    samples = sorted(values)
    return dict(count=len(samples), median=round(median(samples), 2),
                p95=round(samples[ceil(.95 * len(samples)) - 1], 2), maximum=round(samples[-1], 2))


def measure(clicks, requests):
    expected = Counter({(location, tab): 6 for location in LOCATIONS for tab in TABS})
    if Counter((s["selection"], s["tab"]) for s in clicks) != expected:
        raise ValueError("Expected six clicks per tab at each of the three locations.")
    times = defaultdict(list)
    slow = []

    def add(key, value, sample):
        if not isfinite(value) or value < 0:
            raise ValueError(f"Invalid timing for {key}")
        times[key].append(value)
        if value > 3000:
            slow.append(dict(metric=key, milliseconds=value, sample=sample))

    for s in clicks:
        if not s["retained"] or not s["api"] or any(status != 200 for _, _, status in s["api"]):
            raise ValueError("The browser lost the heading or an API request failed.")
        prefix = s["selection"] + "/" + s["tab"]
        for metric in ("selected", "paint", "complete"):
            add(prefix + "/" + metric, s[metric], s)
        for path, elapsed, _ in s["api"]:
            operation = path.split("?part=")[-1].split("/")[-1]
            add(prefix + "/api/" + operation, elapsed, s)
    for s in requests:
        key = f"API/{s['identity']}/{s['query']}"
        add(key, 1000 * s["seconds"], s)
    return {k: stats(v) for k, v in sorted(times.items())}, slow


def request_pages(samples):
    """Keep each page size, first selection and partial page separate."""
    groups = defaultdict(list)
    for row in samples:
        if row["identity"] != "reader" or not row["query"].startswith("physical requests groups items"):
            continue
        phase = "first" if not row["page"] else "later"
        key = f"{row['usage']}/{row['limit']}/{phase}/{row['rows']}"
        groups[key].append(row)
    return {key: dict(api_ms=stats([r["seconds"]*1000 for r in rows]),
                      **{name + "_ms": stats([r["components_ms"][name] for r in rows])
                         for name in ("membership", "details")})
            for key, rows in sorted(groups.items())}


def compare(previous, current):
    """Check like groups. Keep isolated slow samples in the report."""
    changes, failures = {}, []
    for key, old in previous.items():
        if key not in current or old["count"] != current[key]["count"]:
            failures.append(f"Missing or changed sample group {key}")
            continue
        new = current[key]
        delta = round(new["median"] - old["median"], 2)
        changes[key] = dict(previous_ms=old["median"], delta_ms=delta,
                            p95_delta_ms=round(new["p95"] - old["p95"], 2))
        if delta >= 50 and delta >= old["median"] * .3:
            failures.append(f"{key} median increased by {delta} ms")
    return changes, failures


def phases(requests):
    groups = {}
    for name in OPERATIONS:
        rows = [s for s in requests if s["identity"] == "reader" and s["query"] == name]
        if len(rows) < 2 or rows[0]["page"] or rows[0]["repeat"]:
            raise ValueError(f"Missing first or subsequent requests for {name}.")
        groups[name] = dict(first_ms=round(rows[0]["seconds"] * 1000, 2),
                            subsequent=stats([s["seconds"] * 1000 for s in rows[1:]]), samples=rows)
    return groups


def collect(folder):
    env = read(folder / "api/environment.json")
    api = read(folder / "api/space-tree.json")
    if (env["test_profile"], env["aggregations"], env["records"], api["sites"], api["rooms_per_site"]) != (
            "representative_space_tree", 51003, 153009, 105, 100):
        raise ValueError("The space performance fixture changed. Check the comparison profile.")
    if api["approver_contacts"] != 110 or api["post_selector_staff"] not in (2, 111):
        raise ValueError("Check the approver count and the Site staff after the selector test.")
    profile = dict(host=env["platform"], cpu_count=env["cpu_count"], postgres=env["postgres"].split()[1],
                   jit=env["jit_available"], clients=1, spaces=78524, slots=76800, language="en",
                   aggregations=env["aggregations"], records=env["records"], sites=api["sites"],
                   api_profile="analyzed-v2" if api["post_selector_staff"] == 111 else "analyzed-v3",
                   repeats=env["repeats"])
    clicks, large_pages, cleanup = [], [], [read(folder / "api/cleanup.json")]
    for source in (folder / "tabs-1", folder / "tabs-2"):
        run = read(source / "lifecycle.json")
        report = read(source / "browser-results.json")
        if not report["complete"] or run["test_exit_code"] or run["fixture"] != "fixed-v1":
            raise ValueError("Incomplete Chrome fixture run.")
        if profile.setdefault("chrome", report["version"]) != report["version"]:
            raise ValueError("The Chrome versions differ.")
        cleanup.append(dict(database=run["database"], dropped=run["database_dropped"]))
        clicks.extend(json.loads(line) for line in (source / "tab-clicks.jsonl").read_text().splitlines())
        pages = [json.loads(line) for line in (source / "group-pages.jsonl").read_text().splitlines()]
        if len(pages) != 7:
            raise ValueError("Incomplete large Site selector measurement.")
        large_pages.extend(pages)
    if not all(r["dropped"] for r in cleanup) or len({r["database"] for r in cleanup}) != 3:
        raise ValueError("Check the creation and removal of all three disposable databases.")
    results, slow = measure(clicks, [*api["samples"], *large_pages])
    return dict(profile=profile, unit="ms", metrics=results, over_target=slow, cleanup=cleanup,
                large_site_pages=large_pages,
                post_selector_staff=api["post_selector_staff"],
                clicks=clicks, phases=phases(api["samples"]), maintenance=api["maintenance"],
                request_pages=request_pages(api["samples"]),
                api_samples=api["sample_count"], api_overall=stats(
                    [1000 * r["seconds"] for r in api["samples"]]))


def baseline(path, profile):
    original = read(path)
    if original["profile"] != profile:
        raise ValueError("Use a baseline with the same system and data profile.")
    if original["failures"] or not original["metrics"]:
        raise ValueError("The reference measurements are incomplete or failed.")
    return original["metrics"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".runtime/space-performance" / uuid4().hex)
    parser.add_argument("--root", type=Path, default=ROOT, help="Source checkout to test")
    parser.add_argument("--isolated-service", action="store_true",
                        help="Use the dedicated PostgreSQL service supplied by the CI job.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="Use a previous summary from an equivalent run.")
    mode.add_argument("--reference", action="store_true", help="Measure the unchanged source for comparison.")
    args = parser.parse_args()
    try:
        historical = not args.reference and read(args.baseline)["profile"]["api_profile"] == "analyzed-v2"
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.error(f"Cannot read the space comparison profile from {args.baseline}: {error}")
    output, root = args.output.resolve(), args.root.resolve()
    output.mkdir(parents=True, exist_ok=False)
    print("Space performance evidence", output, flush=True)
    checks = [("api", ["tools/check_search_performance.py", "--space-tree-only"])]
    # Keep earlier measurements reproducible. New reference runs use the small Site team.
    if historical:
        print("Historical comparison with 111 Site staff after the selector test.", flush=True)
        checks[0][1].append("--retain-test-approvers")
    checks.extend((f"tabs-{i}", ["tools/run_webui_integration.py", "--browser", "chrome",
                                "--browser-scope", "physical-tabs"]) for i in (1, 2))
    failed = []
    server = nullcontext() if args.isolated_service else private_server(output / "postgres.log")
    with server as env:
        for name, command in checks:
            result = subprocess.run([sys.executable, *command, "--output", str(output / name)],
                                    cwd=root, env=env)
            if result.returncode:
                failed.append(name)
    report = {}
    try:
        report = collect(output)
        if not args.reference:
            report["baseline"] = str(args.baseline) if args.baseline != DEFAULT_BASELINE else DEFAULT_BASELINE.name
            report["comparison"], flags = compare(baseline(args.baseline, report["profile"]), report["metrics"])
            failed.extend(flags)
        if report["over_target"]:
            failed.append("Individual samples exceeded three seconds.")
        for key, row in report["metrics"].items():
            if key.endswith(("/paint", "/complete")):
                print(key, row)
        print("Spaces API", report["api_overall"])
    except (ValueError, OSError, KeyError) as error:
        failed.append(str(error))
    report["failures"] = failed
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    for failure in failed:
        print(failure, file=sys.stderr)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
