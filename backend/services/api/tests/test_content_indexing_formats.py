"""Check the format rules in sections 2.6, 8.4 and 9 of the full-text search specification."""
from pathlib import Path

import pytest

from backend.services.api.tests.test_application_settings import db, save
from backend.services.api.text_indexing_maintenance import reconcile, retry_failed
from backend.services.text_indexer.config import MIME_TYPES


MIGRATIONS = Path(__file__).resolve().parents[4] / "database/migrations"
MEDIA = [("clip.mp3", "audio/mpeg"), ("clip.wav", "audio/wav"), ("clip.mp4", "video/mp4")]


@pytest.fixture(autouse=True)
def enable_indexing(client):
    response = save(client, {"FULL_TEXT_SEARCH_ENABLED": True, "CONTENT_INDEXING_SCHEDULING_ENABLED": True})
    assert response.status_code == 200, response.text


def upload(client, record, name, mime, order=1):
    response = client.post(
        f"/api/v1/records/{record['id']}/digital-components/upload",
        data={"component_order": order}, files={"file": (name, b"format test", mime)},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_database_formats_match_worker(client):
    with db() as connection:
        formats = connection.execute("SELECT public.content_indexing_mime_types() AS formats").fetchone()
        assert sorted(formats["formats"]) == sorted(MIME_TYPES)


@pytest.mark.parametrize("name,mime", MEDIA + [("unknown.bin", "application/octet-stream")])
def test_unsupported_upload_manual_reindex_and_health(client, record, name, mime):
    component = upload(client, record, name, mime)
    manual = client.post(f"/api/v1/digital-components/{component['id']}/reindex")
    assert manual.status_code == 409
    assert manual.json()["detail"]["code"] == "content_not_available"
    batch = client.post(f"/api/v1/records/{record['id']}/reindex")
    assert batch.status_code == 202
    assert batch.json()["unsupported_or_no_content"] == 1
    assert batch.json()["queued"] == 0
    health = client.get("/api/v1/text-indexers/health").json()
    assert health["ready_for_search"] and health["blocking_jobs"] == 0
    assert health["metrics"]["queue"] == {} and health["metrics"]["outcomes"] == []
    observed, = client.get("/api/v1/text-indexers/diagnostics").json()["unsupported_formats"]
    assert (observed["mime_type"], observed["count"]) == (mime, 1)
    assert observed["most_recent_at"] is not None


def test_replacement_uses_current_format(client, record):
    component = upload(client, record, *MEDIA[0])
    for name, mime, status in [
        ("clip.mp4", "video/mp4", "unsupported"),
        ("note.txt", "text/plain", "pending"),
        ("clip.wav", "audio/wav", "unsupported"),
        ("note.txt", "text/plain", "pending"),
        ("report.pdf", "application/pdf", "pending"),
    ]:
        response = client.put(
            f"/api/v1/digital-components/{component['id']}/content",
            files={"file": (name, name.encode(), mime)}, headers={"If-Match": str(component["version"])},
        )
        assert response.status_code == 200, response.text
        component = response.json()
        with db() as connection:
            document = connection.execute("SELECT * FROM digital_component_search_documents").fetchone()
            assert (document["status"], document["content_set_id"]) == (status, component["active_content_set_id"])
            jobs = connection.execute("SELECT * FROM content_indexing_jobs").fetchall()
            if status == "unsupported":
                assert jobs == []
            else:
                job, = jobs
                assert job["trigger"] == "replacement"
                assert job["content_set_id"] == component["active_content_set_id"]
                assert job["required_capabilities"]["mime_type"] == mime


def test_replacement_requires_access_to_this_record(client, record):
    component = upload(client, record, *MEDIA[0])
    with db() as connection:
        connection.execute("UPDATE roles SET is_information_governance=false WHERE code='system-administrator'")
        connection.execute("UPDATE records SET inherit_acl_from_parent=false WHERE id=%s", (record["id"],))
        connection.execute("DELETE FROM record_acl_grants WHERE record_id=%s", (record["id"],))
    denied = client.put(
        f"/api/v1/digital-components/{component['id']}/content",
        files={"file": ("note.txt", b"text", "text/plain")}, headers={"If-Match": str(component["version"])},
    )
    assert denied.status_code == 404
    with db() as connection:
        assert connection.execute("SELECT mime_type FROM digital_components").fetchone()["mime_type"] == "audio/mpeg"
        assert not connection.execute("SELECT FROM content_indexing_jobs").fetchall()


def test_backfill_and_retry_skip_unsupported_and_reach_supported_content(client, record):
    first = upload(client, record, *MEDIA[0])
    second = upload(client, record, *MEDIA[1], order=2)
    third = upload(client, record, "note.txt", "text/plain", order=3)
    with db() as connection:
        connection.execute("DELETE FROM content_indexing_jobs")
        connection.execute("DELETE FROM digital_component_search_documents WHERE digital_component_id<>%s", (second["id"],))
        connection.execute("UPDATE digital_component_search_documents SET index_config_version='old',detected_mime_type='text/plain'")
        assert reconcile(connection, 2, True) == {"drifted": 2, "queued": 0}
        assert reconcile(connection, 2, False) == {"drifted": 2, "queued": 0}
        assert reconcile(connection, 2, False) == {"drifted": 1, "queued": 1}
        assert reconcile(connection, 2, False) == {"drifted": 0, "queued": 0}
        connection.execute("UPDATE digital_component_search_documents SET status='failed' WHERE digital_component_id=%s", (first["id"],))
        assert retry_failed(connection, 1, True) == {"examined": 1, "queued": 0}
        assert retry_failed(connection, 1, False) == {"examined": 1, "queued": 0}
        assert retry_failed(connection, 1, False) == {"examined": 0, "queued": 0}
        assert connection.execute("SELECT digital_component_id,trigger FROM content_indexing_jobs").fetchall() == [
            {"digital_component_id": third["id"], "trigger": "backfill"}
        ]
    formats = client.get("/api/v1/text-indexers/diagnostics").json()["unsupported_formats"]
    assert {row["mime_type"]: row["count"] for row in formats} == {"audio/mpeg": 1, "audio/wav": 1}


def test_populated_format_upgrade_preserves_jobs_and_leases(client, record):
    upgrade = (MIGRATIONS / "155_content_indexing_formats.sql").read_text()
    with db() as connection:
        connection.execute((MIGRATIONS / "051_database_indexing_policy.sql").read_text(), prepare=False)
    try:
        for order, (name, mime) in enumerate(MEDIA + [MEDIA[0], MEDIA[2]], 1):
            upload(client, record, name, mime, order)
        supported = upload(client, record, "note.txt", "text/plain", 6)
        leased = upload(client, record, "active.wav", "audio/wav", 7)
        with db() as connection:
            connection.execute(
                """UPDATE content_indexing_jobs SET status='leased',lease_owner='test',
                          lease_token=gen_random_uuid(),lease_expires_at=now()+interval '1 minute',
                          attempt_no=1,lease_generation=1 WHERE digital_component_id=%s""", (leased["id"],),
            )
            before = connection.execute("SELECT * FROM content_indexing_jobs ORDER BY id").fetchall()
            assert len(before) == 7 and all(job["status"] == "queued" for job in before[:6])
            connection.commit()
            connection.execute(upgrade, prepare=False)
            after = connection.execute("SELECT * FROM content_indexing_jobs ORDER BY id").fetchall()
            assert after[5:] == before[5:]
            for old, new in zip(before[:5], after[:5], strict=True):
                assert new["completed_at"] is not None
                assert new == {**old, "status": "unsupported", "completed_at": new["completed_at"],
                               "date_updated": new["completed_at"]}
            assert connection.execute("SELECT count(*) AS n FROM content_indexing_attempts").fetchone()["n"] == 0
            documents = connection.execute("SELECT * FROM digital_component_search_documents ORDER BY digital_component_id").fetchall()
            for document in documents:
                expected = "pending" if document["digital_component_id"] in (supported["id"], leased["id"]) else "unsupported"
                assert document["status"] == expected
            connection.commit()
            connection.execute(upgrade, prepare=False)
            assert connection.execute("SELECT * FROM content_indexing_jobs ORDER BY id").fetchall() == after
            assert connection.execute("SELECT * FROM digital_component_search_documents ORDER BY digital_component_id").fetchall() == documents
    finally:
        with db() as connection:
            connection.execute(upgrade, prepare=False)
