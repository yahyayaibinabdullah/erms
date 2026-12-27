"""Check picklist transfers, process limits, job isolation, and recovery."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import multiprocessing
import os
from pathlib import Path
import socket
import time
from unittest.mock import Mock

from docx import Document
import pytest

from .. import physical_picklist as pick, picklist_pool as pool


@pytest.mark.parametrize("payload", [b"", b"abc\x00\n"])
def test_peer_can_close_as_soon_as_the_reply_is_complete(payload):
    header = [{}, {"finish_pid": 1}]
    sender, peer = socket.socketpair()
    with sender, peer:
        peer.settimeout(1)

        def send(data):
            sender.sendall(data)
            if data == payload:
                assert pool._receive(peer) == (header, payload)
                peer.close()

        conn = Mock(spec=socket.socket)
        conn.sendall.side_effect = send
        pool._send(conn, header, payload)
        assert peer.fileno() == -1
        conn.shutdown.assert_not_called()


@pytest.mark.parametrize(
    "message, error",
    [
        (b"", RuntimeError),
        (b"[0, []]", RuntimeError),
        (b"invalid\n", ValueError),
        (b"[1]\n", ValueError),
        (b"[-1, []]\n", ValueError),
        (b"[true, []]\nx", ValueError),
        (b"[4, []]\nabc", RuntimeError),
    ],
)
def test_incomplete_or_invalid_message_fails(message, error):
    sender, receiver = socket.socketpair()
    with receiver:
        with sender:
            sender.sendall(message)
        with pytest.raises(error):
            pool._receive(receiver)


def test_stalled_transfer_times_out():
    sender, receiver = socket.socketpair()
    with sender, receiver:
        receiver.settimeout(0.05)
        sender.sendall(b"[4, []]\nabc")
        with pytest.raises(TimeoutError):
            pool._receive(receiver)


@pytest.mark.parametrize(
    "stage",
    [
        "communication during receive",
        "document processing",
        "communication during send",
    ],
)
def test_worker_reports_only_the_failure_stage_and_error_type(
    stage, monkeypatch, caplog
):
    timer = Mock()
    monkeypatch.setattr(pool.signal, "setitimer", timer)
    execute = Mock(return_value=(b"private result", {}, {}))
    monkeypatch.setattr(pool, "_execute", execute)
    client, worker = socket.socketpair()
    with worker:
        with client:
            if stage == "communication during receive":
                client.sendall(b"[50, []]\nprivate data")
            else:
                now = time.monotonic()
                pool._send(client, ["finish", {}, now + 5, now], b"private data")
                if stage == "document processing":
                    execute.side_effect = OSError("private error")
        pool._job(worker)
    assert execute.call_count == (0 if stage == "communication during receive" else 1)
    assert len(caplog.messages) == 1
    assert caplog.messages[0].startswith(f"Picklist {stage} failed (")
    assert "private" not in caplog.text
    timer.assert_called_with(pool.signal.ITIMER_REAL, 0)


def test_concurrent_transfers_after_interrupted_request():
    def transfer(n):
        payload = bytes([n]) * (16384, 65536, 204800)[n % 3]
        output, _, _ = pool.run(
            "finish", payload, {"entries": []}, time.monotonic() + 10
        )
        assert output == payload

    with pool.launcher_pool(2) as address:
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(address)
            client.sendall(b"[4, []]\nabc")
        with ThreadPoolExecutor(4) as clients:
            list(clients.map(transfer, range(48)))


def prepare(n):
    fields = dict(
        values={k: "Worker " + str(n) for k in pick.HEADER},
        items=[{k: f"PICK-{n:03d}" for k in pick.ITEM}],
        limit=5_000_000,
    )
    data = (pick.DIRECTORY / "picklist.default.docx").read_bytes()
    return pool.run("prepare", data, fields, time.monotonic() + 10)


def test_bounded_private_processors():
    previous = os.environ.get(pool._ENDPOINT)
    with pool.launcher_pool(2) as address:
        assert Path(address).parent.stat().st_mode & 0o077 == 0
        with ThreadPoolExecutor(4) as clients:
            jobs = list(clients.map(prepare, range(8)))
        pids = set()
        markers = set()
        for n, (doc, plan, timing) in enumerate(jobs):
            number = f"PICK-{n:03d}"
            assert [entry[0] for entry in plan["entries"]] == [number]
            assert number in pick.text_of(Document(BytesIO(doc))._element)
            markers.add(plan["marker"])
            pids.add(timing["prepare_pid"])
            assert timing["prepare_queue"] >= 0
        assert 1 <= len(pids) <= 2 and os.getpid() not in pids
        assert len(markers) == len(jobs)
    assert os.environ.get(pool._ENDPOINT) == previous
    assert not Path(address).parent.exists()


def test_release_before_export_and_recover():
    with pool.launcher_pool(1):
        _, _, first = prepare(1)
        # The first job has not sent a PDF. The only slot must still be available.
        _, _, second = prepare(2)
        pid = first["prepare_pid"]
        assert second["prepare_pid"] == pid
        with pytest.raises(TimeoutError):
            pool.run("prepare", b"", {}, time.monotonic() - 1)
        assert pool.run("prepare", b"invalid", {}, time.monotonic() + 5)[2][
            "invalid_template"
        ]
        child = next(
            c
            for c in multiprocessing.active_children()
            if c.name == "wathiq-picklist" and c.pid == pid
        )
        child.kill()
        _, _, fresh = prepare(3)
        assert fresh["prepare_pid"] != pid
