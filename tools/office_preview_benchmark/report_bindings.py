"""Check the PDF.js comparison runs and write the timings in milliseconds."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from statistics import median

PAGES = {"docx": 200, "xlsx": 40, "pptx": 60}
METHODS = ("command", "pyuno")


def read(directory, filename):
    return json.loads((directory / filename).read_text())


def peak_exports(jobs):
    # Ignore less than 10 ms of overlap at the measurement boundaries.
    spans = [(j["arrival"] + j["queue"] / 1000, j["end"]) for j in jobs]
    return max(
        sum(start <= t and t + 0.01 < end for start, end in spans) for t, _ in spans
    )


def check(directory, sources, fingerprints, trials):
    state = read(directory, "lifecycle.json")
    assert state["database_dropped"] and state["test_exit_code"] == 0
    browser = read(directory, "browser-results.json")
    assert browser["complete"] and all(c["status"] == "pass" for c in browser["checks"])
    env = read(directory, "source-environment.json")
    host = env["os"].split("-")[0]
    assert host in ("macOS", "Linux"), host
    ready, *jobs = map(
        json.loads, (directory / "office-jobs.jsonl").read_text().splitlines()
    )
    shutdown = read(directory, "office-shutdown.json")
    workers = ready["workers"]
    trials[host, workers] += 1
    trial = trials[host, workers]
    assert (
        len(ready["pids"]) == workers and ready["pids"] == shutdown["stopped_workers"]
    )
    assert shutdown["profiles_removed"]
    assert (directory / "api.log").read_text().count(", pyuno)") == workers
    samples = browser["office_samples"]
    assert len(jobs) == 84 and jobs == [
        job for s in samples for job in s["conversions"]
    ]
    rows = []
    for sample in samples:
        users, repeat = sample["viewers"], sample["repeat"]
        pages, exports = sample["first_pages"], sample["conversions"]
        assert sample["rss_samples"] > 1 and len(exports) == len(pages) == users
        assert len({p["account"] for p in pages}) == users
        assert max(p["start"] for p in pages) < min(p["finish"] for p in pages)
        method = exports[0]["method"]
        assert all(
            j["method"] == method and not j["status"] and not j["retries"]
            for j in exports
        )
        peak = peak_exports(exports)
        assert min(users, workers, 2) <= peak <= min(workers, users)
        for page in pages:
            fmt = page["format"]
            assert page["pages"] == PAGES[fmt]
            (job,) = [j for j in exports if j["format"] == "." + fmt]
            fixture = browser["fixtures"][fmt]
            assert sources.setdefault(fmt, fixture["sha256"]) == fixture["sha256"]
            signature = (
                fixture["page_text_geometry_sha256"],
                *page["page_pixels_sha256"],
            )
            assert all(len(h) == 64 for h in signature)
            assert fingerprints.setdefault((host, fmt), signature) == signature, (
                directory,
                fmt,
                repeat,
                method,
            )
            rows.append(
                dict(
                    platform=host,
                    workers=workers,
                    trial=trial,
                    users=users,
                    round=repeat,
                    method=method,
                    format=fmt,
                    pages=page["pages"],
                    first_ms=page["first_ms"],
                    over_3000_ms=int(page["first_ms"] > 3000),
                    queue_ms=job["queue"],
                    export_ms=job["export"],
                    all_ready_ms=sample["all_ms"],
                    parallel_exports=peak,
                    start_spread_ms=round(
                        max(p["start"] for p in pages) - min(p["start"] for p in pages),
                        1,
                    ),
                )
            )
    expected = Counter(
        (n, r, m, f) for n in (1, 3) for r in range(7) for m in METHODS for f in PAGES
    )
    assert (
        Counter((s["users"], s["round"], s["method"], s["format"]) for s in rows)
        == expected
    )
    return rows


def report(rows):
    print("## Time to the first page")
    print()
    print("Each row has six measured opens per method. All times are in milliseconds.")
    print("With six observations the nearest-rank p95 equals the maximum.")
    print("The last column counts the rounds in which PyUNO was faster.")
    print()
    print(
        "| System and trial | Workers | Users | File | Command median | p95 / max | PyUNO median | p95 / max | Median change | Faster rounds |"
    )
    print("| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    breakdown, batches = [], []
    groups = sorted(
        {(s["platform"], s["workers"], s["trial"], s["users"]) for s in rows}
    )
    for host, workers, trial, users in groups:
        group = [
            s
            for s in rows
            if (s["platform"], s["workers"], s["trial"], s["users"])
            == (host, workers, trial, users)
            and s["round"]
        ]
        for fmt in PAGES:
            label = f"| {host} {trial} | {workers} | {users} | {fmt.upper()} |"
            cells, stages = [], []
            raw = []
            for method in METHODS:
                samples = sorted(
                    (s for s in group if s["format"] == fmt and s["method"] == method),
                    key=lambda s: s["round"],
                )
                times = [s["first_ms"] for s in samples]
                raw.append(times)
                cells.extend([median(times), max(times)])
                stages.extend(
                    [
                        median(s["queue_ms"] for s in samples),
                        median(s["export_ms"] for s in samples),
                    ]
                )
                if users == 3 and fmt == "docx":
                    values = [s["all_ready_ms"] for s in samples]
                    batches.append(
                        f"| {host} {trial} | {workers} | {method} | {median(values):,.1f} | {max(values):,} | "
                        + ", ".join(map(str, values))
                        + " |"
                    )
            wins = sum(b < a for a, b in zip(*raw))
            delta = cells[2] / cells[0] - 1
            print(
                label,
                " | ".join(f"{v:,.1f}" for v in cells),
                f"| {delta:+.1%} | {wins} |",
            )
            breakdown.append(
                label + " " + " | ".join(f"{v:,.2f}" for v in stages) + " |"
            )
    print("""
## Simultaneous opens

The timer starts at the first click. It stops when all three first pages are ready.
Each row has six measured batches. All times are in milliseconds.

| System and trial | Workers | Method | Median | p95 / max | Rounds 1 to 6 |
| --- | ---: | --- | ---: | ---: | --- |""")
    print(*batches, sep="\n")
    print("""
## Conversion times

Each column gives the median in milliseconds for six opens.
Queue time includes the transfer to the worker.
Export time includes the Office import and PDF export.
It excludes workbook preparation, PDF transfer and browser rendering.

| System and trial | Workers | Users | File | Command queue | Command export | PyUNO queue | PyUNO export |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |""")
    print(*breakdown, sep="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    sources, fingerprints = {}, {}
    digests = [read(path, "source-environment.json")["sha256"] for path in args.runs]
    assert all(
        digest == digests[0] for digest in digests
    ), "Run the same code in each trial"
    assert len({read(path, "lifecycle.json")["database"] for path in args.runs}) == len(
        args.runs
    )
    trials = Counter()
    rows = [
        s
        for directory in args.runs
        for s in check(directory, sources, fingerprints, trials)
    ]
    with args.output.open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    report(rows)


if __name__ == "__main__":
    main()
