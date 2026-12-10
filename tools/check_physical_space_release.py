"""Rehearse Site transfer from a fresh installation to a populated upgrade."""

import argparse
import difflib
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "570ba07032fd36b3681c0c9c1ed5aad1d03cae0d"
CASES = "backend/services/api/tests/physical_space_release_cases.py"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / ".runtime/physical-space-release" / uuid4().hex,
    )
    output = parser.parse_args().output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(ROOT))
    from tools.canonical_schema import assert_canonical

    definitions = assert_canonical((ROOT / "database/schema.sql").read_text())
    migrations = [
        next((ROOT / "database/migrations").glob(f"{n}_*.sql")) for n in range(135, 145)
    ]
    upgrade = [
        f"--baseline-ref={BASELINE}",
        *["--migration=" + str(p) for p in migrations],
        "--seed-required-reference-data",
        "--install-historical-baseline",
        "--defer-migrations-to-test",
    ]
    runs = {}
    for case, setup in (("source", []), ("destination", upgrade)):
        cmd = [
            sys.executable,
            "tools/run_disposable_acl_tests.py",
            *setup,
            CASES + "::test_" + case,
            "--basetemp=" + str(output / ("fixtures-" + case)),
            "--tb=short",
            "-s",
        ]
        log = output / (case + ".log")
        print("Running", case, "with evidence in", log, flush=True)
        with log.open("w") as stream:
            result = subprocess.run(
                cmd, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT
            )
        lines = log.read_text().splitlines()
        created = [
            s.split()[-1] for s in lines if s.startswith("Created disposable database ")
        ]
        dropped = [
            s.split()[-1] for s in lines if s.startswith("Dropped disposable database ")
        ]
        runs[case] = {
            "databases": created,
            "removed": dropped,
            "exit_code": result.returncode,
        }
        (output / "run.json").write_text(
            json.dumps(dict(baseline=BASELINE, definitions=definitions, runs=runs), indent=2) + "\n"
        )
        if result.returncode or len(created) != 1 or created != dropped:
            raise SystemExit("Check the run and database cleanup in " + str(log))
    assert runs["source"]["databases"] != runs["destination"]["databases"]
    fresh = (output / "source-schema.sql").read_text().splitlines(keepends=True)
    upgraded = (output / "destination-schema.sql").read_text().splitlines(keepends=True)
    delta = "".join(
        difflib.unified_diff(fresh, upgraded, fromfile="fresh", tofile="upgraded")
    )
    (output / "schema.diff").write_text(delta)
    if delta:
        raise SystemExit(
            "The schema comparison found differences. See "
            + str(output / "schema.diff")
        )
    print("Both databases passed. Schema definitions match.", flush=True)


if __name__ == "__main__":
    main()
