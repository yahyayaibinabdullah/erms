"""Share a bounded set of picklist processes across one API launcher."""

from contextlib import contextmanager
import json
import logging
import multiprocessing
import os
from pathlib import Path
import signal
import socket
import tempfile
import threading
import time

from .office_pool import remaining

log = logging.getLogger(__name__)
# The launcher owns the private address. It is not a deployment setting.
_ENDPOINT = "_WATHIQ_PICKLIST_SOCKET"


def _execute(phase, data, fields):
    from fastapi import HTTPException
    from .physical_picklist import fill
    from .picklist_barcodes import Barcodes

    if phase == "prepare":
        codes = Barcodes()
        try:
            content = fill(
                data, fields["values"], fields["items"], fields["limit"], codes
            )
        except (
            HTTPException,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ):
            return b"", {}, {"invalid_template": True}
        plan = {"marker": codes.pixels.hex(), "entries": codes.entries}
        return (
            content,
            plan,
            {"barcode_prepare": round(codes.prepare_seconds * 1000, 2)},
        )
    if phase == "finish":
        return Barcodes(**fields).apply(data), {}, {}
    raise ValueError("Invalid picklist phase")


def _send(conn, header, data):
    # Use JSON and the original bytes. Do not accept executable objects or file names.
    # The byte count ends the message. The peer can close after the last byte.
    conn.sendall(json.dumps([len(data), header], ensure_ascii=False).encode() + b"\n")
    conn.sendall(data)


def _receive(conn):
    with conn.makefile("rb") as stream:
        line = stream.readline()
        if not line:
            raise RuntimeError("Picklist process disconnected")
        if not line.endswith(b"\n"):
            raise RuntimeError("Incomplete picklist header")
        frame = json.loads(line)
        if not isinstance(frame, list) or len(frame) != 2:
            raise ValueError("Invalid picklist header")
        size, header = frame
        if type(size) is not int or size < 0:
            raise ValueError("Invalid picklist size")
        data = stream.read(size)
        if len(data) != size:
            raise RuntimeError("Incomplete picklist data")
        return header, data


def run(phase, data, fields, deadline):
    """Run one step. Release the process before the Writer export."""
    remaining(deadline)
    address = os.environ.get(_ENDPOINT)
    if not address:
        # Standalone tools have no API launcher.
        return _execute(phase, data, fields)
    submitted = time.monotonic()
    with socket.socket(socket.AF_UNIX) as conn:
        conn.setblocking(False)
        while True:
            try:
                conn.connect(address)
                break
            except (BlockingIOError, ConnectionRefusedError):
                time.sleep(min(0.025, remaining(deadline)))
        conn.settimeout(remaining(deadline))
        _send(conn, [phase, fields, deadline, submitted], data)
        conn.settimeout(remaining(deadline))
        (plan, metrics), output = _receive(conn)
    remaining(deadline)
    return output, plan, metrics


def _job(conn):
    accepted = time.monotonic()
    stage = "communication during receive"
    try:
        conn.settimeout(5)
        (phase, fields, deadline, submitted), data = _receive(conn)
        # A stalled process must not retain a slot after the request expires.
        signal.setitimer(signal.ITIMER_REAL, remaining(deadline))
        stage = "document processing"
        content, plan, metrics = _execute(phase, data, fields)
        metrics[phase + "_queue"] = round((accepted - submitted) * 1000, 2)
        metrics[phase + "_pid"] = os.getpid()
        stage = "communication during send"
        conn.settimeout(remaining(deadline))
        _send(conn, [plan, metrics], content)
    except Exception as error:
        # The caller receives a closed connection. Never log document or error text.
        log.warning("Picklist %s failed (%s)", stage, type(error).__name__)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def _worker(listener, ready):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    # Load the Word and PDF libraries before the first job.
    from . import physical_picklist, picklist_barcodes  # noqa: F401

    listener.settimeout(0.25)
    ready.set()
    while multiprocessing.parent_process().is_alive():
        try:
            conn, _ = listener.accept()
        except socket.timeout:
            continue
        with conn:
            _job(conn)


def _slot(listener, ready, stopped):
    ctx = multiprocessing.get_context("spawn")
    while not stopped.is_set():
        worker = ctx.Process(
            target=_worker, args=(listener, ready), name="wathiq-picklist"
        )
        worker.start()
        try:
            while worker.is_alive() and not stopped.wait(0.25):
                pass
        finally:
            if worker.is_alive():
                worker.terminate()
            worker.join(3)
            if worker.is_alive():
                worker.kill()
                worker.join()
            worker.close()
        if not stopped.is_set():
            log.warning("Replacing an exited picklist process")
            stopped.wait(0.5)


@contextmanager
def launcher_pool(count):
    """Start exactly one pool per API instance, including with multiple API processes."""
    with (
        tempfile.TemporaryDirectory(prefix="wathiq-pick-", dir="/tmp") as folder,
        socket.socket(socket.AF_UNIX) as listener,
    ):
        address = str(Path(folder) / "jobs")
        listener.bind(address)
        listener.listen(count * 2)
        stopped = threading.Event()
        slots = []
        previous = os.environ.get(_ENDPOINT)
        try:
            deadline = time.monotonic() + 45
            for _ in range(count):
                ready = multiprocessing.get_context("spawn").Event()
                thread = threading.Thread(target=_slot, args=(listener, ready, stopped))
                thread.start()
                slots.append((thread, ready))
            for _, ready in slots:
                if not ready.wait(remaining(deadline)):
                    raise RuntimeError("Picklist processes failed to start")
            os.environ[_ENDPOINT] = address
            log.info("Picklist processors ready (%s)", count)
            yield address
        finally:
            if previous is None:
                os.environ.pop(_ENDPOINT, None)
            else:
                os.environ[_ENDPOINT] = previous
            stopped.set()
            for thread, _ in slots:
                thread.join()
