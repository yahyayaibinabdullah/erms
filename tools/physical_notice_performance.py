"""Measure grouped receipt notifications separately from the space page comparisons."""

import argparse
from contextlib import nullcontext
import json
from math import isfinite
import os
from pathlib import Path
import platform
import subprocess
import sys
from uuid import uuid4

import psycopg
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_space_performance import stats
from tools.isolated_postgres import private_server

PROFILES = {
    "representative": (1, 3, 5),
    "large_repository": (10, 15, 20),
    "extreme_stress": (111,),
}
REPEATS = 3
MEASURES = (
    "selection_ms", "action_ms", "capture_ms", "receive_ms",
    "prepare_ms", "delivery_ms", "worker_ms", "inbox_ms",
)


def summarize(samples, profiles):
    """Reject a missing trial, a duplicate trial or a different audience."""
    expected = {
        (name, size, repeat)
        for name in profiles for size in PROFILES[name] for repeat in range(1, REPEATS + 1)
    }
    actual = {(row["profile"], row["recipients"], row["repeat"]) for row in samples}
    if len(samples) != len(expected) or actual != expected:
        raise ValueError("Missing, repeated or unexpected notification sample.")
    for row in samples:
        n = row["recipients"]
        if (row["items"], row["messages"], row["references"]) != (100, n, 100 * n):
            raise ValueError("Unexpected receipt or item count.")
        if any(not isfinite(row[key]) or row[key] < 0 for key in MEASURES):
            raise ValueError("Invalid notification timing.")
    groups = {}
    for name in profiles:
        groups[name] = {}
        for n in PROFILES[name]:
            trials = [s for s in samples if s["profile"] == name and s["recipients"] == n]
            groups[name][str(n)] = {key: stats([row[key] for row in trials]) for key in MEASURES}
    return groups


def run(output, profiles, env):
    """Use the disposable API runner. Check cleanup on the same server."""
    selector = "backend/services/api/tests/physical_notice_performance.py::test_receipt_audience"
    cases = [f"{selector}[{name}-{size}-{rep}]" for rep in range(1, REPEATS + 1)
             for name in profiles for size in PROFILES[name]]
    admin_url = make_conninfo(env["DATABASE_URL"], dbname="postgres")
    with psycopg.connect(admin_url, autocommit=True) as admin:
        postgres, jit = admin.execute("SELECT version(),pg_jit_available()").fetchone()
    with (output / "tests.log").open("w") as log:
        result = subprocess.run(
            [sys.executable, "tools/run_disposable_acl_tests.py", *cases,
             "-s", "--tb=short", "--basetemp", str(output / "trials")],
            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
    samples = [json.loads(path.read_text()) for path in (output / "trials").glob("*/receipt.json")
               if not path.parent.is_symlink()]
    samples.sort(key=lambda s: (s["repeat"], s["recipients"]))
    failures = []
    if result.returncode:
        failures.append("The receipt tests failed. See tests.log.")
    databases = {s["database"] for s in samples}
    with psycopg.connect(admin_url, autocommit=True) as admin:
        dropped = len(databases) == 1 and not admin.execute(
            "SELECT 1 FROM pg_database WHERE datname=ANY(%s)", (list(databases),)
        ).fetchone()
    if not dropped:
        failures.append("Cannot verify removal of the disposable database.")
    groups = {}
    try:
        groups = summarize(samples, profiles)
    except ValueError as error:
        failures.append(str(error))
    # Check each foreground call. A worker measurement includes all delivery cycles.
    over = [dict(sample=row, operation=key) for row in samples
            for key in ("selection_ms", "receive_ms", "inbox_ms") if row[key] > 3000]
    if over:
        failures.append("One or more foreground calls exceeded three seconds.")
    return dict(host=platform.platform(), cpu_count=os.cpu_count(), postgres=postgres,
                jit=jit, clients=1, items=100, repeats=REPEATS, profiles=groups, samples=samples,
                over_target=over, cleanup=dict(databases=sorted(databases), dropped=dropped),
                failures=failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".runtime/physical-notices" / uuid4().hex)
    parser.add_argument("--profile", choices=PROFILES, help="Run only this profile.")
    parser.add_argument("--isolated-service", action="store_true",
                        help="Use the dedicated PostgreSQL service supplied by the CI job.")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    print("Receipt performance evidence", output, flush=True)
    profiles = [args.profile] if args.profile else list(PROFILES)
    server = nullcontext(os.environ) if args.isolated_service else private_server(output / "postgres.log")
    with server as env:
        report = run(output, profiles, env)
        (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, rows in report["profiles"].items():
        for n, metrics in rows.items():
            print(name, n, metrics)
    for failure in report["failures"]:
        print(failure, file=sys.stderr)
    return int(bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
