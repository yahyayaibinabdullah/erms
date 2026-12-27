"""Measure the picklist renderer with synthetic data. This test uses no database."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import math
import os
import platform
from statistics import median
from threading import Barrier, local
from time import perf_counter
from unittest.mock import patch

from pypdf import PdfReader
import zxingcpp

from backend.services.api import office_pool, physical_picklist, picklist_pool
from backend.services.api.document_conversion import _libreoffice_binary


def elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


def rows(size):
    return [
        {
            "item.number": f"PICK-{n:03d}",
            "item.title": ("Purchase order " if n % 2 else "طلب شراء ") + str(n),
            "item.address": "PK/SH01",
            "item.box": "—",
            "item.stop": "1",
            "item.window": "2026-12-25 09:00 – 2026-12-25 12:00",
        }
        for n in range(1, size + 1)
    ]


def check(data, items, worker):
    pdf = PdfReader(BytesIO(data), strict=True)
    numbers = []
    for page in pdf.pages:
        assert 594 < float(page.mediabox.width) < 596
        assert 841 < float(page.mediabox.height) < 843
        for args, op in page.get_contents().operations:
            if op == b"Do" and args[0].startswith("/WathiqCode"):
                image = page.images[args[0]].image
                code = zxingcpp.read_barcode(image.convert("L"))
                assert code and code.format == zxingcpp.BarcodeFormat.Code128
                numbers.append(code.text)
    assert numbers == [item["item.number"] for item in items]
    text = " ".join(" ".join(page.extract_text() for page in pdf.pages).split())
    assert worker in text and text.count("PICK-") == len(items)
    return len(pdf.pages)


def measure(size, rounds, writers, processors):
    with (
        office_pool.launcher_pool(writers, _libreoffice_binary()),
        picklist_pool.launcher_pool(processors),
    ):
        return measure_ready(size, rounds)


def measure_ready(size, rounds):
    """Measure the same requests with pools that have completed startup."""
    if (physical_picklist.DIRECTORY / "picklist.custom.docx").exists():
        raise ValueError(
            "Run this test in a directory with only the standard picklist."
        )
    items = rows(size)
    limits = dict(
        MAX_RENDITION_SIZE_BYTES=104857600, DOCUMENT_CONVERSION_TIMEOUT_SECONDS=60
    )
    current = local()
    process = picklist_pool.run
    export = office_pool.request_export

    def processing(phase, *args):
        start = perf_counter()
        result = process(phase, *args)
        current.sample[phase] = elapsed(start)
        current.sample.update(result[2])
        return result

    def conversion(*args, **kwargs):
        metrics = export(*args, **kwargs)
        current.sample.update(metrics)
        return metrics

    def request(i):
        worker = f"Operator {i:03d}"
        fields = dict(
            request="1",
            count=str(size),
            worker=worker,
            site="Archive",
            recipient="Test recipient",
            zone="Asia/Dubai",
        )
        current.sample = dict(clients=width, trial=trial, worker=worker)
        barrier.wait(timeout=30)
        start = perf_counter()
        data = physical_picklist.render((fields, items), limits)
        current.sample["total"] = elapsed(start)
        return current.sample, data

    samples = []
    with (
        patch.object(picklist_pool, "run", processing),
        patch.object(office_pool, "request_export", conversion),
        ThreadPoolExecutor(max_workers=4) as clients,
    ):
        for width in (1, 2, 4):
            for trial in range(1, rounds + 1):
                barrier = Barrier(width)
                batch = list(clients.map(request, range(1, width + 1)))
                # Check all PDFs after the last request in the group finishes.
                for sample, data in batch:
                    sample["pages"] = check(data, items, sample["worker"])
                    samples.append(sample)
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--items", type=int, default=100, choices=(1, 2, 10, 50, 100))
    args = parser.parse_args()
    writers = int(os.environ.get("LIBREOFFICE_WORKERS", "2"))
    processors = int(os.environ.get("PICKLIST_WORKERS", "2"))
    if min(writers, processors, args.rounds) < 1:
        parser.error("Use at least one worker per pool and one round.")
    samples = measure(args.items, args.rounds, writers, processors)
    summary = {}
    for width in (1, 2, 4):
        values = sorted(j["total"] for j in samples if j["clients"] == width)
        summary[width] = dict(
            count=len(values),
            median=median(values),
            p95=values[math.ceil(len(values) * 0.95) - 1],
            maximum=max(values),
        )
    slow = [s for s in samples if s["total"] > 3000]
    print(
        json.dumps(
            dict(
                platform=platform.platform(),
                items=args.items,
                rounds=args.rounds,
                workers=writers,
                processors=processors,
                samples=samples,
                milliseconds=summary,
                over_target=slow,
            ),
            indent=2,
        )
    )
    return int(bool(slow))


if __name__ == "__main__":
    raise SystemExit(main())
