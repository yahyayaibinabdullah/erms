"""Check Site transfers with real authorization and transactions."""

from datetime import datetime, timedelta
import json
from zoneinfo import ZoneInfo

from babel.dates import format_datetime
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest

from .. import space_wizard_work as worker
from .. import space_wizard_notifications as notices
from .test_space_setup import BASE, setup_site, sign_in_space_viewer
from .test_site_transfer import db, export, transfer, ok


@pytest.fixture
def site(client, monkeypatch):
    monkeypatch.setattr(worker, "_tick", lambda stopping: False)
    return setup_site(client, ["site", "room", "shelf"])


def queue_export(client, sid, key):
    return client.post(
        f"{BASE}/sites/{sid}/export",
        headers={"Idempotency-Key": key, "Prefer": "respond-async"},
        json=dict(include_security=True, include_contact=True),
    )


def queue_import(client, raw, choices, token, key):
    return client.post(
        BASE + "/imports/confirm",
        headers={"Idempotency-Key": key, "Prefer": "respond-async"},
        files={"file": ("example.json", raw)},
        data=dict(options=json.dumps(choices), token=token),
    )


def status(client, key):
    return ok(client.get(BASE + "/transfers", params={"operation_id": key}))["items"][0]


def test_background_receipts_file_permissions_and_notifications(client, site, monkeypatch):
    from .. import space_setup
    from tools.configure_hold_notifications import configure

    sid, role = site[0]["id"], site[1]
    seed = Path(__file__).resolve().parents[4] / "database/seeds/space-wizard-notification-producers.sql"
    with db() as c:
        c.execute(seed.read_text(), prepare=False)
        c.execute("SELECT set_config('app.user_id','1',true)")
        configure(c, 1, "Archive", "space-wizard")
    key, second, failed = (str(uuid4()) for _ in range(3))
    path = f"{BASE}/transfers/{key}/file"
    accepted = queue_export(client, sid, key)
    assert accepted.status_code == 202 and accepted.json()["state"] == "queued"
    assert client.get(path).status_code == 404
    assert worker.process_one(key, Event())
    assert not worker.process_one(key, Event())
    assert queue_export(client, sid, key).json() == status(client, key)
    assert status(client, key)["downloadable"]
    completed = status(client, key)
    assert completed["name"] == site[0]["name"]
    deadline = datetime.fromisoformat(completed["download_expires_at"])
    assert deadline - datetime.fromisoformat(completed["finished_at"]) == timedelta(hours=24)
    data = client.get(path)
    assert data.status_code == 200 and data.json() == ok(export(client, sid))
    options = {"creating_role_id": role, "site_code": "SECOND"}
    view = ok(transfer(client, data.content, options))
    assert view["ready"]
    assert queue_import(client, data.content, options, view["token"], second).status_code == 202
    assert client.get(f"{BASE}/transfers/{second}/file").status_code == 404
    monkeypatch.setattr(space_setup, "SPACE_ANALYZE_THRESHOLD", 1)
    with db() as c:
        c.execute("ANALYZE public.spaces")
        before = c.execute("SELECT count(*) AS n FROM spaces").fetchone()["n"]
    assert worker.process_one(second, Event())
    with db() as c:
        estimate = c.execute("SELECT reltuples FROM pg_class WHERE oid='public.spaces'::regclass").fetchone()
        assert estimate["reltuples"] == before + len(data.json()["spaces"])
    assert queue_import(client, data.content, options, view["token"], second).json() == status(client, second)
    assert status(client, second)["code"] == "SECOND"
    assert queue_import(client, data.content, options, view["token"], failed).status_code == 202
    assert worker.process_one(failed, Event())
    assert status(client, failed)["error_code"] == "transfer_changed"
    assert ok(client.get(BASE + "/transfers", params={"limit": 2}))["more"]
    assert ok(client.get(BASE + "/transfers", params={"offset": 2}))["items"][0]["id"] == key
    for _ in range(4):
        notices.delivery_tick()
    with db() as c:
        assert c.execute("SELECT count(*) AS n FROM spaces WHERE code='SECOND'").fetchone()["n"] == 1
        assert not c.execute(
            "SELECT 1 FROM space_transfer_chunks WHERE operation_id IN (%s,%s)", (second, failed)
        ).fetchone()
        bodies = c.execute(
            """SELECT l.language_tag,l.body_rich_text FROM message_request_receipts r
               JOIN message_envelope_localizations l ON l.envelope_id=r.result_envelope_id
               WHERE r.producer_code='spaces.export_succeeded' AND r.source_event_id=%s""", (key,)
        ).fetchall()
        assert {row["language_tag"] for row in bodies} == {"en", "ar"}
        for row in bodies:
            assert "Asia/Dubai" in row["body_rich_text"]
            local = format_datetime(deadline.astimezone(ZoneInfo("Asia/Dubai")), locale=row["language_tag"])
            assert local in row["body_rich_text"]
        messages = c.execute(
            "SELECT producer_code FROM message_request_receipts WHERE source_event_id IN (%s,%s,%s)",
            (key, second, failed),
        ).fetchall()
        assert sorted(m["producer_code"] for m in messages) == [
            "spaces.export_succeeded",
            "spaces.import_failed",
            "spaces.import_succeeded",
        ]
        c.execute(
            "UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1"
        )
    grants = f"{BASE}/sites/{sid}/grants"
    assert client.put(grants + "/1/spaces.administer").status_code == 204
    assert client.delete(grants + f"/{role}/spaces.administer").status_code == 204
    assert client.get(path).status_code == 404
    assert client.get(BASE + "/transfers", params={"operation_id": key}).status_code == 404
    assert queue_export(client, sid, str(uuid4())).status_code == 404
    sign_in_space_viewer(client)
    assert client.get(BASE + "/transfers").status_code == 403
    assert client.get(path).status_code == 403
    assert queue_import(client, data.content, options, view["token"], str(uuid4())).status_code == 403


def test_background_upload_and_saved_settings(client, monkeypatch):
    from .test_application_settings_phase4 import save

    assert save(client, {"MAX_UPLOAD_SIZE_BYTES": 512, "CONTENT_SEGMENT_SIZE_BYTES": 256}).status_code == 200
    monkeypatch.setattr(worker, "_tick", lambda stopping: False)
    info, role = setup_site(client, ["site", "room"])
    raw = export(client, info["id"]).content
    assert len(raw) > 512
    assert ok(client.get(BASE + "/transfers"))["max_bytes"] == 512
    assert transfer(client, raw, {"creating_role_id": role}).status_code == 413
    assert queue_import(client, raw, {"creating_role_id": role}, "0" * 64, str(uuid4())).status_code == 413
    assert not ok(client.get(BASE + "/transfers"))["items"]


def test_interrupted_export_and_expiry(client, site):
    key = str(uuid4())
    assert queue_export(client, site[0]["id"], key).status_code == 202
    stop = Event()
    stop.set()
    with pytest.raises(worker.Interrupted):
        worker.process_one(key, stop)
    assert not status(client, key)["downloadable"]
    with db() as c:
        assert not c.execute("SELECT 1 FROM space_transfer_chunks WHERE operation_id=%s", (key,)).fetchone()
    assert worker.process_one(key, Event())
    assert status(client, key)["downloadable"]
    with db() as c:
        c.execute("""UPDATE space_operations SET finished_at=now()-interval '25 hours',
                  download_expires_at=now()-interval '1 hour' WHERE id=%s""", (key,))
    assert not status(client, key)["downloadable"]
    assert client.get(f"{BASE}/transfers/{key}/file").status_code == 404
    with db() as c:
        assert c.execute("SELECT 1 FROM space_transfer_chunks WHERE operation_id=%s", (key,)).fetchone()
        worker.expire_files(c)
        assert not c.execute("SELECT 1 FROM space_transfer_chunks WHERE operation_id=%s", (key,)).fetchone()
        assert c.execute("SELECT 1 FROM event_history WHERE correlation_id=%s", (key,)).fetchone()
    assert not status(client, key)["downloadable"]
    assert client.get(f"{BASE}/transfers/{key}/file").status_code == 404


def test_owner_is_required_even_for_another_site_administrator(client, site):
    from .test_global_privilege_enforcement import _account

    key = str(uuid4())
    sid = site[0]["id"]
    assert queue_export(client, sid, key).status_code == 202
    assert worker.process_one(key, Event())
    _, _, other = _account(client, privileges=("spaces.administer", "spaces.view"))
    client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]
    with db() as c:
        c.execute(
            "INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES(%s,%s,'spaces.administer')",
            (sid, other),
        )
    assert client.get(f"{BASE}/nodes/{sid}").status_code == 200
    assert not ok(client.get(BASE + "/transfers"))["items"]
    assert client.get(BASE + "/transfers", params={"operation_id": key}).status_code == 404
    assert client.get(f"{BASE}/transfers/{key}/file").status_code == 404


def test_export_captures_the_period_only_on_completion(client, monkeypatch):
    from .test_application_settings import items, save

    period = "SITE_EXPORT_DOWNLOAD_PERIOD_HOURS"
    setting = items(client)[period]
    assert setting["category"] == "content" and setting["value"] == setting["default"] == 24
    assert setting["validation"]["minimum"] == 1
    for invalid in (0, -1, 1.5, True, 9223372036854775807):
        assert save(client, {period: invalid}).status_code == 422
    assert save(client, {period: 48}).status_code == 200
    monkeypatch.setattr(worker, "_tick", lambda stopping: False)
    site, _ = setup_site(client, ["site", "room"])
    first, second = str(uuid4()), str(uuid4())
    for key in (first, second):
        accepted = queue_export(client, site["id"], key)
        assert accepted.status_code == 202 and accepted.json()["download_expires_at"] is None

    assert worker.process_one(first, Event())
    original = status(client, first)
    with db() as c:
        c.execute("SELECT set_config('app.user_id','1',true),set_config('app.event_source','api',true)")
        c.execute("""SELECT apply_application_settings(jsonb_build_array(jsonb_build_object(
                   'key',key,'value',1,'expected_version',version)), 'Change the download period')
                   FROM application_settings WHERE key=%s""", (period,))
    assert worker.process_one(second, Event())
    assert original == status(client, first)
    for key, hours in ((first, 48), (second, 1)):
        result = status(client, key)
        assert result["downloadable"]
        assert (datetime.fromisoformat(result["download_expires_at"])
                - datetime.fromisoformat(result["finished_at"])) == timedelta(hours=hours)
