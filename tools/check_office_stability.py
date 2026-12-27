"""Check mixed conversions and recovery with private Office workers. Use no database."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import signal
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
from unittest.mock import patch

from docx import Document
from pypdf import PdfReader

from backend.services.api import (
    document_conversion,
    office_pool,
    physical_picklist,
    picklist_pool,
)
from tools.check_picklist_processing import check, rows

LIMITS = dict(
    MAX_RENDITION_SIZE_BYTES=104857600, DOCUMENT_CONVERSION_TIMEOUT_SECONDS=30
)


def report(**values):
    print(json.dumps(values), flush=True)


def memory(pid):
    status = Path(f"/proc/{pid}/status")
    if status.exists():
        return int(status.read_text().split("VmRSS:")[1].split()[0])
    return int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)]))


def word(token):
    doc = Document()
    doc.add_paragraph(token)
    data = BytesIO()
    doc.save(data)
    return data.getvalue()


def ordinary(index):
    token = f"View{index:07d}"
    extension = ("docx", "csv", "html", "txt", "rtf")[index % 5]
    if extension == "docx":
        data = word(token)
    elif extension == "rtf":
        data = ("{\\rtf1\\ansi " + token + "}").encode()
    elif extension == "html":
        data = f"<html><body>{token}</body></html>".encode()
    else:
        data = (token + "\n").encode()
    pdf, method = document_conversion.pdf_rendition(
        data, "sample." + extension, "application/octet-stream", settings=LIMITS
    )
    pages = PdfReader(BytesIO(pdf), strict=True).pages
    assert method == "libreoffice" and len(pages) == 1
    text = "".join(pages[0].extract_text().split())
    # Calc prints a sheet name and a page number with the only cell.
    if extension == "csv":
        text = text.removeprefix("sourcePage1")
    assert text == token, (extension, token, text)
    return extension


def picklist(index):
    worker = f"Operator {index:07d}"
    items = rows((1, 2, 10, 50, 100)[index % 5])
    fields = dict(
        request="1",
        count=str(len(items)),
        worker=worker,
        site="Archive",
        recipient="Test recipient",
        zone="Asia/Dubai",
    )
    pdf = physical_picklist.render((fields, items), LIMITS)
    check(pdf, items, worker)
    return len(items)


def soak(binary, seconds):
    calls = Counter()
    original = office_pool.request_export

    def observed(*args, **kwargs):
        result = original(*args, **kwargs)
        expected = (
            "pyuno"
            if kwargs.get("writer_pdf")
            or args[1].suffix in office_pool.Resident.preview_filters
            else "command"
        )
        assert result["method"] == expected and not result["retries"], result
        return result

    with (
        office_pool.launcher_pool(1, binary),
        picklist_pool.launcher_pool(1),
        patch.object(office_pool, "request_export", observed),
        ThreadPoolExecutor(2) as clients,
    ):
        root = Path(office_pool.endpoint()).parent
        pid_file = root / "0/pid"
        pid = int(pid_file.read_text())
        start = time.monotonic()
        index = 0
        next_sample = 0
        codes = 0
        while True:
            elapsed = time.monotonic() - start
            assert int(pid_file.read_text()) == pid
            if elapsed >= next_sample or elapsed >= seconds:
                report(
                    elapsed=round(elapsed, 2),
                    pid=pid,
                    rss_kib=memory(pid),
                    calls=calls,
                    barcodes=codes,
                )
                next_sample += 30
            if elapsed >= seconds:
                break
            a = clients.submit(ordinary, index)
            b = clients.submit(picklist, index)
            calls[a.result()] += 1
            codes += b.result()
            calls["picklists"] += 1
            index += 1
    assert not root.exists()
    report(soak="passed", profiles_removed=True)


@contextmanager
def slot(binary, root, *, embedded=True):
    # Use the service slot in a local thread. Only this test owns the process handle.
    resident = office_pool.Resident(root / "worker", binary)
    stopped, ready = Event(), Event()
    with socket.socket(socket.AF_UNIX) as listener:
        address = str(root / "jobs")
        listener.bind(address)
        listener.listen(8)
        listener.settimeout(0.1)
        thread = Thread(
            target=office_pool.serve_slot, args=(listener, resident, stopped, ready)
        )
        thread.start()
        try:
            assert ready.wait(35) and resident.process is not None
            assert (resident.channel is not None) == embedded
            yield address, resident
        finally:
            stopped.set()
            thread.join()
    assert not resident.root.exists()


def recovery(binary):
    with TemporaryDirectory(dir="/tmp") as directory:
        root = Path(directory)
        with slot(binary, root) as (address, resident):

            def export(name, timeout=20, retries=0, *, picklist=True):
                source = root / (name + ".docx")
                source.write_bytes(word(name))
                result = office_pool.request_export(
                    address, source, root, timeout, writer_pdf=picklist
                )
                assert (
                    result["method"] == "pyuno" and result["retries"] == retries
                ), result
                pdf = PdfReader(source.with_suffix(".pdf"))
                assert pdf.pages[0].extract_text().strip() == name
                return resident.process.pid

            def interrupt(sig):
                # Interrupt only the process group that the test started for this slot.
                process = resident.process
                assert process.poll() is None and os.getpgid(process.pid) == process.pid
                os.killpg(process.pid, sig)

            def fault(sig):
                wait = resident.wait_writer

                def once(expected, deadline):
                    resident.wait_writer = wait
                    assert expected == b"K"
                    interrupt(sig)
                    wait(expected, deadline)

                resident.wait_writer = once

            old = export("Before")
            fault(signal.SIGKILL)
            new = export("Crash", retries=1)
            assert new != old
            report(crash="one retry", old=old, new=new)
            old = new
            fault(signal.SIGKILL)
            new = export("ViewerCrash", retries=1, picklist=False)
            assert new != old
            report(viewer_crash="one retry", old=old, new=new)
            interrupt(signal.SIGKILL)
            until = time.monotonic() + 20
            while not (
                resident.process
                and resident.process.pid != new
                and resident.channel
                and (resident.root / "viewer.pdf").exists()
            ):
                time.sleep(min(0.1, office_pool.remaining(until)))
            old = export("AfterIdle")
            assert old != new
            report(idle="replaced", new=old)
            fault(signal.SIGSTOP)
            try:
                export("Stall", timeout=1)
            except (TimeoutError, RuntimeError):
                pass
            else:
                raise AssertionError("Stalled export completed")
            new = export("AfterTimeout")
            assert old != new and not (root / "Stall.pdf").exists()
            report(timeout="replaced", new=new)
            # Drop the caller before the response. A later job must have its own result.
            abandoned = root / "abandoned.docx"
            abandoned.write_bytes(word("Abandoned"))
            with socket.socket(socket.AF_UNIX) as client:
                client.connect(address)
                socket.send_fds(client, [b"J"], [])
                client.sendall(
                    json.dumps(
                        [str(abandoned), str(root), time.monotonic() + 20, True]
                    ).encode()
                )
            assert export("AfterClose") == new
            assert abandoned.with_suffix(".pdf").is_file()
            with patch.object(office_pool, "endpoint", return_value=address):
                assert ordinary(0) == "docx"
            report(disconnect="isolated", ordinary="passed")
    report(recovery="passed", profiles_removed=True)


def mixed_previews(binary, folder):
    """Compare individual conversions with three viewers and a picklist."""
    pages = {"docx": 200, "xlsx": 40, "pptx": 60}

    def convert(ext):
        source = folder / f"benchmark.{ext}"
        data, method = document_conversion.pdf_rendition(
            source.read_bytes(),
            source.name,
            "application/octet-stream",
            settings=LIMITS,
        )
        assert method == (
            "xlsx-fit-to-page+libreoffice" if ext == "xlsx" else "libreoffice"
        )
        pdf = PdfReader(BytesIO(data), strict=True)
        assert len(pdf.pages) == pages[ext], (ext, len(pdf.pages))
        content = [(tuple(p.mediabox), p.rotation, p.extract_text()) for p in pdf.pages]
        assert all(text.strip() for _, _, text in content)
        return content

    with (
        office_pool.launcher_pool(3, binary),
        picklist_pool.launcher_pool(1),
        ThreadPoolExecutor(4) as clients,
    ):
        root = Path(office_pool.endpoint()).parent
        identifiers = {p.read_bytes() for p in root.glob("*/pid")}
        assert len(identifiers) == 3
        control = {ext: convert(ext) for ext in pages}
        for i in range(3):
            jobs = {ext: clients.submit(convert, ext) for ext in pages}
            printed = clients.submit(picklist, 4 + i * 5)
            for ext, job in jobs.items():
                assert job.result() == control[ext], ext
            assert printed.result() == 100
            assert {p.read_bytes() for p in root.glob("*/pid")} == identifiers
            report(round=i + 1, pages=pages, simultaneous_picklist=100)
    assert not root.exists()
    report(mixed="passed", profiles_removed=True)

    # Simulate a missing provider. Run the real command converter on a clean profile.
    with (
        TemporaryDirectory(dir="/tmp") as folder_name,
        patch.object(
            office_pool.Resident, "start_embedded", side_effect=OSError("no provider")
        ),
        patch.object(office_pool, "writer_command", return_value=None),
        slot(binary, Path(folder_name), embedded=False) as (address, resident),
        patch.object(office_pool, "endpoint", return_value=address),
    ):
        assert resident.writer is None
        pid = resident.process.pid
        for ext in pages:
            assert convert(ext) == control[ext], ext
            assert resident.process.pid == pid
    report(command_fallback="passed", pages=pages, profiles_removed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument(
        "--office-fixtures", type=Path, help="Use the three PDF.js benchmark fixtures"
    )
    args = parser.parse_args()
    if args.seconds < 0:
        parser.error("Use a nonnegative duration")
    binary = document_conversion._libreoffice_binary()
    report(system=platform.platform(), seconds=args.seconds)
    if (physical_picklist.DIRECTORY / "picklist.custom.docx").exists():
        raise RuntimeError("Use an isolated copy with the standard template")
    if args.office_fixtures:
        mixed_previews(binary, args.office_fixtures)
    recovery(binary)
    if args.seconds:
        soak(binary, args.seconds)


if __name__ == "__main__":
    main()
