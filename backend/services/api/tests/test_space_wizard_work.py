"""Check recovery, progress, authorization and notices for one Site."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from threading import Event
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
import pytest

from .. import space_wizard_work as worker
from .. import space_wizard_notifications as notices
from .test_space_setup import BASE, setup_site


@pytest.fixture
def wizard(client, monkeypatch):
    # Run the real worker explicitly at each boundary in these tests.
    monkeypatch.setattr(worker, "_tick", lambda stopping: False)
    site, role = setup_site(client, ["site", "room", "shelf"])
    path = f"{BASE}/sites/{site['id']}/wizard"
    payload = dict(children_per_parent=dict(room=2, shelf=3), security_level_id=1, hierarchy_version=1)
    key = str(uuid4())
    headers = {"If-Match": "1", "Idempotency-Key": key}
    accepted = client.post(path + "/confirm", json=payload, headers=headers)
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["id"] == key and accepted.json()["state"] == "queued"
    return site, role, path, payload, headers


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def test_wizard_refreshes_estimates_after_the_last_batch(client, wizard, monkeypatch):
    from .. import space_setup
    monkeypatch.setattr(space_setup, "SPACE_ANALYZE_THRESHOLD", 8)
    with connect() as c:
        c.execute("ANALYZE public.spaces")
        before = c.execute("SELECT count(*) AS n FROM spaces").fetchone()["n"]
    assert worker.process_one(wizard[-1]["Idempotency-Key"], Event())
    with connect() as c:
        estimate = c.execute("SELECT reltuples FROM pg_class WHERE oid='public.spaces'::regclass").fetchone()
        assert estimate["reltuples"] == before + 8


def test_wizard_receipt_conflicts_and_restart(client, wizard, monkeypatch):
    site, _, path, payload, headers = wizard
    key = headers["Idempotency-Key"]
    node = f"{BASE}/nodes/{site['id']}"
    assert client.get(path + "/status", params={"operation_id": str(uuid4())}).json() is None
    assert (
        client.post(path + "/confirm", json={**payload, "security_level_id": 2}, headers=headers).status_code
        == 409
    )
    assert (
        client.post(
            path + "/confirm", json=payload, headers={**headers, "Idempotency-Key": str(uuid4())}
        ).status_code
        == 409
    )
    assert (
        client.post(
            node + "/children",
            json={"code": "RM", "name": "Room", "security_level_id": 1, "storage_order": 1},
            headers=headers,
        ).status_code
        == 409
    )
    assert client.post(path.removesuffix("wizard") + "publish", headers=headers).status_code == 409
    assert (
        client.put(
            path.removesuffix("wizard") + "hierarchy", headers=headers, json={"levels": ["site", "room"]}
        ).status_code
        == 409
    )
    assert client.delete(node, headers=headers).status_code == 409
    assert client.get(BASE + "/nodes").json()["items"][0]["wizard_pending"]
    original = worker._progress
    mid, release = Event(), Event()
    stop = Event()

    def interrupt(op, level, count):
        original(op, level, count)
        if count:
            mid.set()
            assert release.wait(10)
            raise worker.Interrupted()

    with monkeypatch.context() as patch:
        patch.setattr(worker, "_progress", interrupt)
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(worker.process_one, key, stop)
            try:
                assert mid.wait(10)
                assert not worker.process_one(key, stop)
                status = client.get(path + "/status").json()
                assert (status["state"], status["processed"], status["level"]) == ("running", 2, "shelf")
                assert client.post(path + "/confirm", json=payload, headers=headers).json() == status
                assert client.get(node).json()["wizard"] == status
                assert not client.get(BASE + "/nodes", params={"parent_id": site["id"]}).json()["items"]
            finally:
                release.set()
            with pytest.raises(worker.Interrupted):
                first.result(timeout=10)
    assert not client.get(node).json()["has_children"]
    assert worker.process_one(key, stop)
    assert not worker.process_one(key, stop)
    assert client.get(path + "/status").json()["state"] == "succeeded"
    assert not client.get(BASE + "/nodes").json()["items"][0]["wizard_pending"]
    with connect() as c:
        events = c.execute(
            """SELECT after_state->>'full_address' AS address FROM event_history
                            WHERE correlation_id=%s AND entity_type='space' ORDER BY id""",
            (key,),
        ).fetchall()
        assert len(events) == 8 and events[-1]["address"] == site["code"] + "/RM02/SH03"


def test_wizard_revoked_before_start(client, wizard):
    site, role, path, payload, headers = wizard
    key = headers["Idempotency-Key"]
    with connect() as c:
        c.execute(
            "UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1"
        )
    grants = f"{BASE}/sites/{site['id']}/grants"
    assert client.put(grants + "/1/spaces.administer").status_code == 204
    assert client.delete(grants + f"/{role}/spaces.administer").status_code == 204
    assert client.get(path + "/status").status_code == 404
    assert client.post(path + "/confirm", json=payload, headers=headers).status_code == 404
    assert worker.process_one(key, Event())
    with connect() as c:
        assert (
            c.execute("SELECT error_code FROM space_operations WHERE id=%s", (key,)).fetchone()["error_code"]
            == "access"
        )
        assert not c.execute("SELECT id FROM spaces WHERE parent_id=%s", (site["id"],)).fetchone()
        assert not notices.audience(c, {"operation_id": key})


def test_wizard_failure_retry_and_messages(client, wizard, monkeypatch):
    from tools.configure_hold_notifications import configure

    site, _, path, payload, headers = wizard
    key = headers["Idempotency-Key"]
    seed = Path(__file__).resolve().parents[4] / "database/seeds/space-wizard-notification-producers.sql"
    with connect() as c:
        c.execute(seed.read_text(), prepare=False)
        c.execute("SELECT set_config('app.user_id','1',true)")
        configure(c, 1, "Archive", "space-wizard")
    original = worker._progress

    def fail(op, level, count):
        if count:
            raise RuntimeError("Test an error after one level")
        original(op, level, count)

    with monkeypatch.context() as patch:
        patch.setattr(worker, "_progress", fail)
        assert worker.process_one(key, Event())
    failed = client.get(path + "/status").json()
    assert failed["state"] == "failed" and failed["processed"] == 0 and failed["retry_inputs"] == payload
    assert client.post(path + "/confirm", json=payload, headers=headers).json() == failed
    with connect() as c:
        assert not c.execute("SELECT id FROM spaces WHERE parent_id=%s", (site["id"],)).fetchone()
        assert not c.execute("SELECT id FROM event_history WHERE correlation_id=%s", (key,)).fetchone()
    second = str(uuid4())
    retry = client.post(path + "/confirm", json=payload, headers={**headers, "Idempotency-Key": second})
    assert retry.status_code == 202
    assert worker.process_one(second, Event())
    assert client.get(path + "/status").json()["state"] == "succeeded"
    assert client.get(path + "/status", params={"operation_id": key}).json()["state"] == "failed"
    for _ in range(3):
        notices.delivery_tick()
    with connect() as c:
        messages = c.execute(
            """SELECT producer_code,source_event_id FROM message_request_receipts
                               WHERE source_event_id IN (%s,%s)""",
            (key, second),
        ).fetchall()
        assert sorted((m["producer_code"], m["source_event_id"]) for m in messages) == [
            ("spaces.wizard_failed", key),
            ("spaces.wizard_succeeded", second),
        ]
