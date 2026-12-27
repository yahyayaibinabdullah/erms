"""Compare Java UNO and embedded PyUNO with synthetic picklists. Use no database."""

import argparse
import json
import os
import platform
from time import perf_counter
from unittest.mock import patch

from backend.services.api import office_pool, picklist_pool
from backend.services.api.document_conversion import _libreoffice_binary
from tools.check_picklist_processing import elapsed, measure_ready


def java_supervisor(control, count, binary):
    # Exercise the same startup fallback as an installation without PyUNO.
    with patch.object(office_pool.Resident, "start_embedded", side_effect=RuntimeError):
        office_pool.supervise(control, count, binary)


def measure(method, block, size, rounds):
    samples = measure_ready(size, rounds)
    expected = "pyuno" if method == "pyuno" else "persistent"
    if any(s["method"] != expected or s["retries"] for s in samples):
        raise RuntimeError("An export used a fallback or a retry")
    print(
        json.dumps(
            dict(
                block=block,
                binding=method,
                size=size,
                load=os.getloadavg()[0],
                samples=samples,
            )
        ),
        flush=True,
    )
    return sum(s["total"] > 3000 for s in samples)


def alternate(binary, writers, sizes, rounds):
    """Keep both pools ready. Give only one pool work at a time."""
    slow = 0
    production = office_pool.supervise
    with (
        patch.object(office_pool, "supervise", java_supervisor),
        office_pool.launcher_pool(writers, binary),
    ):
        java = office_pool.endpoint()
        with (
            patch.object(office_pool, "supervise", production),
            office_pool.launcher_pool(writers, binary),
        ):
            pools = [("java", java), ("pyuno", office_pool.endpoint())]
            for block in range(1, rounds + 1):
                for size in sizes:
                    for method, address in pools:
                        with patch.object(
                            office_pool, "endpoint", return_value=address
                        ):
                            slow += measure(method, block, size, 1)
                pools.reverse()
    return int(bool(slow))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sizes",
        nargs="+",
        type=int,
        choices=(1, 2, 10, 50, 100),
        default=[1, 2, 10, 50, 100],
    )
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument(
        "--alternate",
        action="store_true",
        help="Keep both Office pools ready and alternate the first method for each round.",
    )
    args = parser.parse_args()
    writers = int(os.environ.get("LIBREOFFICE_WORKERS", "2"))
    processors = int(os.environ.get("PICKLIST_WORKERS", "2"))
    if min(writers, processors, args.rounds) < 1:
        parser.error("Use at least one worker per pool and one round.")
    binary = _libreoffice_binary()
    slow = 0
    print(
        json.dumps(
            dict(
                platform=platform.platform(),
                alternate=args.alternate,
                processors=processors,
                writers=writers,
                rounds=args.rounds,
                sizes=args.sizes,
            )
        ),
        flush=True,
    )
    with picklist_pool.launcher_pool(processors):
        if args.alternate:
            return alternate(binary, writers, args.sizes, args.rounds)
        # Reverse the order for the second pair. Start a fresh Office pool each time.
        for block, method in enumerate(("java", "pyuno", "pyuno", "java"), 1):
            supervisor = java_supervisor if method == "java" else office_pool.supervise
            start = perf_counter()
            with (
                patch.object(office_pool, "supervise", supervisor),
                office_pool.launcher_pool(writers, binary),
            ):
                print(
                    json.dumps(dict(block=block, binding=method, ready=elapsed(start))),
                    flush=True,
                )
                for size in args.sizes if block <= 2 else reversed(args.sizes):
                    slow += measure(method, block, size, args.rounds)
    return int(bool(slow))


if __name__ == "__main__":
    raise SystemExit(main())
