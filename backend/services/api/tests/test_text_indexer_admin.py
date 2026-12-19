from datetime import datetime, timedelta, timezone
import os

import psycopg
from psycopg.rows import dict_row
from fastapi.testclient import TestClient


def _payload(suffix: str = "one") -> dict:
    return {
        "name": f"Production indexer {suffix}",
        "external_id": f"production-indexer-{suffix}",
        "credential_name": f"Initial key {suffix}",
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=90)).isoformat(),
    }


def test_dedicated_privilege_is_seeded_only_to_approved_builtin_profiles(client: TestClient):
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as connection:
        profiles = {
            row["code"] for row in connection.execute(
                """SELECT profile.code
                     FROM profiles profile
                     JOIN profile_privileges membership ON membership.profile_id=profile.id
                     JOIN privileges privilege ON privilege.id=membership.privilege_id
                    WHERE privilege.code='identity.text_indexers.administer'
                      AND profile.is_system"""
            ).fetchall()
        }
        service_privileges = {
            row["code"] for row in connection.execute(
                """SELECT privilege.code
                     FROM profiles profile
                     JOIN profile_privileges membership ON membership.profile_id=profile.id
                     JOIN privileges privilege ON privilege.id=membership.privilege_id
                    WHERE profile.code='TEXT_INDEXER_SERVICE'"""
            ).fetchall()
        }
    assert profiles == {"ALL_PRIVS", "SYS_ADMIN"}
    assert service_privileges == {"content.index.execute"}


def test_create_is_atomic_assigns_only_protected_role_and_reveals_key_once(client: TestClient):
    response = client.post("/api/v1/text-indexers", json=_payload())
    assert response.status_code == 201, response.text
    created = response.json()
    account = created["text_indexer"]
    credential = created["credential"]
    assert account["account_type"] == "service"
    assert account["status"] == "active"
    assert account["credential_count"] == 1
    assert account["active_credential_count"] == 1
    assert credential["api_key"].startswith(f"wti_{credential['credential_identifier']}.")

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as connection:
        assignments = connection.execute(
            """SELECT role.code,role.is_system,profile.code AS profile_code
                 FROM user_role_assignments assignment
                 JOIN roles role ON role.id=assignment.role_id
                 JOIN profiles profile ON profile.id=role.profile_id
                WHERE assignment.user_id=%s""",
            (account["id"],),
        ).fetchall()
        stored = connection.execute(
            "SELECT secret_hash FROM service_account_credentials WHERE service_user_id=%s",
            (account["id"],),
        ).fetchone()
    assert [dict(row) for row in assignments] == [{
        "code": "text-indexer-service", "is_system": True,
        "profile_code": "TEXT_INDEXER_SERVICE",
    }]
    assert credential["api_key"] not in stored["secret_hash"]

    detail = client.get(f"/api/v1/text-indexers/{account['id']}")
    assert detail.status_code == 200
    assert "api_key" not in detail.text
    assert "credentials" not in detail.json()
    page = client.get(
        f"/api/v1/text-indexers/{account['id']}/credentials",
        params={"history": "all", "limit": 5, "offset": 0},
    )
    assert page.status_code == 200, page.text
    assert page.json()["total"] == 1
    assert page.json()["retention_days"] == 365
    assert page.json()["items"][0]["credential_identifier"] == credential["credential_identifier"]


def test_credential_history_is_server_paginated_and_filterable(client: TestClient):
    account = client.post("/api/v1/text-indexers", json=_payload()).json()["text_indexer"]
    for number in range(6):
        response = client.post(
            f"/api/v1/text-indexers/{account['id']}/credentials",
            json={
                "name": f"Key {number}",
                "expires_at": (datetime.now(timezone.utc) + timedelta(days=90)).isoformat(),
            },
        )
        assert response.status_code == 201, response.text
    first = client.get(
        f"/api/v1/text-indexers/{account['id']}/credentials",
        params={"limit": 5, "offset": 0},
    ).json()
    second = client.get(
        f"/api/v1/text-indexers/{account['id']}/credentials",
        params={"limit": 5, "offset": 5},
    ).json()
    assert first["total"] == second["total"] == 7
    assert len(first["items"]) == 5
    assert len(second["items"]) == 2
    revoked = first["items"][0]
    assert client.post(
        f"/api/v1/text-indexers/{account['id']}/credentials/{revoked['id']}/revoke"
    ).status_code == 204
    history = client.get(
        f"/api/v1/text-indexers/{account['id']}/credentials",
        params={"history": "history", "limit": 5},
    ).json()
    usable = client.get(
        f"/api/v1/text-indexers/{account['id']}/credentials",
        params={"history": "usable", "limit": 5},
    ).json()
    assert history["total"] == 1
    assert history["items"][0]["status"] == "revoked"
    assert usable["total"] == 6


def test_builtin_text_indexer_role_is_visible_on_request_and_read_only(client: TestClient):
    ordinary = client.get("/api/v1/roles")
    assert ordinary.status_code == 200
    assert "text-indexer-service" not in {role["code"] for role in ordinary.json()}

    visible = client.get("/api/v1/roles", params={"include_system": True})
    assert visible.status_code == 200
    builtin = next(role for role in visible.json() if role["code"] == "text-indexer-service")
    assert builtin["is_system"] is True
    summary = client.get(
        f"/api/v1/browse/organization/roles/{builtin['id']}/summary"
    )
    assert summary.status_code == 200
    assert summary.json()["is_system"] is True
    headers = {"If-Match": str(builtin["version"])}
    assert client.patch(
        f"/api/v1/roles/{builtin['id']}", headers=headers,
        json={"name": "Attempted mutation"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/roles/{builtin['id']}/deactivate", headers=headers,
    ).status_code == 409
    assert client.get(
        f"/api/v1/roles/{builtin['id']}/deletion-preflight"
    ).status_code == 409
    assert client.delete(
        f"/api/v1/roles/{builtin['id']}", headers=headers,
    ).status_code == 409


def test_multiple_identities_and_duplicate_external_id_rollback(client: TestClient):
    first = client.post("/api/v1/text-indexers", json=_payload("blue"))
    second = client.post("/api/v1/text-indexers", json=_payload("green"))
    assert first.status_code == second.status_code == 201
    duplicate = client.post("/api/v1/text-indexers", json={**_payload("duplicate"), "external_id": "production-indexer-blue"})
    assert duplicate.status_code == 409
    listed = client.get("/api/v1/text-indexers")
    assert {item["external_id"] for item in listed.json()} == {
        "production-indexer-blue", "production-indexer-green",
    }
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as connection:
        assert connection.execute(
            "SELECT count(*) AS value FROM users WHERE name='Production indexer duplicate'"
        ).fetchone()["value"] == 0


def test_generic_workflows_cannot_mutate_text_indexer_or_assignment(client: TestClient):
    account = client.post("/api/v1/text-indexers", json=_payload()).json()["text_indexer"]
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as connection:
        assignment = connection.execute(
            "SELECT id,version FROM user_role_assignments WHERE user_id=%s", (account["id"],)
        ).fetchone()
    assert client.patch(
        f"/api/v1/users/{account['id']}",
        headers={"If-Match": str(account["version"])}, json={"name": "Bypass"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/users/{account['id']}/suspend",
        headers={"If-Match": str(account["version"])},
    ).status_code == 409
    assert client.delete(
        f"/api/v1/user-role-assignments/{assignment['id']}",
        headers={"If-Match": str(assignment["version"])},
    ).status_code == 409

    suspended = client.post(
        f"/api/v1/text-indexers/{account['id']}/suspend",
        headers={"If-Match": str(account["version"])},
    )
    assert suspended.status_code == 200, suspended.text
    assert suspended.json()["status"] == "suspended"
    activated = client.post(
        f"/api/v1/text-indexers/{account['id']}/unsuspend",
        headers={"If-Match": str(suspended.json()["version"])},
    )
    assert activated.status_code == 200
    assert activated.json()["status"] == "active"


def test_dedicated_routes_reject_user_without_dedicated_privilege(client: TestClient):
    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        profile_id = connection.execute(
            "INSERT INTO profiles(code,name) VALUES ('USERS_ONLY','Users only') RETURNING id"
        ).fetchone()[0]
        privilege_id = connection.execute(
            "SELECT id FROM privileges WHERE code='identity.users.administer'"
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO profile_privileges(profile_id,privilege_id) VALUES (%s,%s)",
            (profile_id, privilege_id),
        )
        connection.execute(
            "UPDATE roles SET profile_id=%s WHERE code='system-administrator'", (profile_id,)
        )
    assert client.get("/api/v1/text-indexers").status_code == 403
    assert client.get("/api/v1/text-indexers/health").status_code == 403
    assert client.get("/api/v1/text-indexers/diagnostics").status_code == 403
    for view in ("waiting", "blocking"):
        assert client.get("/api/v1/text-indexers/jobs", params={"view": view}).status_code == 403
    assert client.post(
        "/api/v1/text-indexers/backfill", json={"batch_size": 1},
    ).status_code == 403
    assert client.post(
        "/api/v1/text-indexers/retry-failed", json={"batch_size": 1},
    ).status_code == 403
    assert client.post("/api/v1/text-indexers", json=_payload()).status_code == 403


def test_health_is_privacy_safe_and_backfill_is_bounded_and_idempotent(
    client: TestClient, record: dict,
):
    uploaded = client.post(
        f"/api/v1/records/{record['id']}/digital-components/upload",
        data={"component_order": 1},
        files={"file": ("legacy.txt", b"legacy searchable evidence", "text/plain")},
    )
    assert uploaded.status_code == 201, uploaded.text
    component_id = uploaded.json()["id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        connection.execute(
            "DELETE FROM content_indexing_jobs WHERE digital_component_id=%s",
            (component_id,),
        )
        connection.execute(
            "DELETE FROM digital_component_search_documents WHERE digital_component_id=%s",
            (component_id,),
        )

    health = client.get("/api/v1/text-indexers/health")
    assert health.status_code == 200, health.text
    snapshot = health.json()
    assert snapshot["status"] == "attention_required"
    assert snapshot["drifted_documents"] == 1
    assert set(snapshot) == {
        "status", "observed_at", "ready_for_search", "drifted_documents",
        "blocking_jobs", "failed_documents", "historical_failed_jobs",
        "stale_documents", "active_workers", "metrics",
    }
    assert "secret" not in health.text.lower()
    assert "extracted_text" not in health.text

    assert client.post(
        "/api/v1/text-indexers/backfill", json={"batch_size": 0},
    ).status_code == 422
    assert client.post(
        "/api/v1/text-indexers/backfill", json={"batch_size": 501},
    ).status_code == 422
    first = client.post(
        "/api/v1/text-indexers/backfill", json={"batch_size": 1},
    )
    assert first.status_code == 200, first.text
    assert first.json() == {"batch_size": 1, "drifted": 1, "queued": 1}
    second = client.post(
        "/api/v1/text-indexers/backfill", json={"batch_size": 1},
    )
    assert second.status_code == 200, second.text
    assert second.json() == {"batch_size": 1, "drifted": 0, "queued": 0}

    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        connection.execute(
            """UPDATE content_indexing_jobs
                  SET status='failed',completed_at=CURRENT_TIMESTAMP
                WHERE digital_component_id=%s AND status='queued'""",
            (component_id,),
        )
        connection.execute(
            """UPDATE digital_component_search_documents
                  SET status='failed',last_error_code='extractor_unavailable',
                      last_error_summary='test failure'
                WHERE digital_component_id=%s""",
            (component_id,),
        )

    failed_health = client.get("/api/v1/text-indexers/health").json()
    assert failed_health["failed_documents"] == 1
    assert failed_health["historical_failed_jobs"] == 1
    assert failed_health["ready_for_search"] is False
    diagnostics = client.get(
        "/api/v1/text-indexers/diagnostics", params={"limit": 10, "offset": 0},
    )
    assert diagnostics.status_code == 200, diagnostics.text
    diagnostic = diagnostics.json()
    assert diagnostic["failure_groups"] == [{
        "error_code": "extractor_unavailable", "mime_type": "text/plain", "count": 1,
        "oldest_failure_at": None, "newest_failure_at": None,
    }]
    assert diagnostic["failures"]["total"] == 1
    assert diagnostic["failures"]["limit"] == 10
    assert diagnostic["failures"]["offset"] == 0
    failed_item = diagnostic["failures"]["items"][0]
    assert failed_item["digital_component_id"] == component_id
    assert failed_item["record_id"] == record["id"]
    assert failed_item["component_name"] == "legacy.txt"
    assert failed_item["error_code"] == "extractor_unavailable"
    assert failed_item["last_error_summary"] == "test failure"
    assert failed_item["can_open"] is True
    assert diagnostic["unsupported_formats"] == []
    assert "extracted_text" not in diagnostics.text
    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        restricted_profile = connection.execute(
            """INSERT INTO profiles(code,name)
               VALUES ('TEXT_INDEXER_ADMIN_ONLY','Text indexer administrator only')
               RETURNING id"""
        ).fetchone()[0]
        connection.execute(
            """INSERT INTO profile_privileges(profile_id,privilege_id)
               SELECT %s,id FROM privileges
                WHERE code='identity.text_indexers.administer'""",
            (restricted_profile,),
        )
        connection.execute(
            "UPDATE roles SET profile_id=%s WHERE code='system-administrator'",
            (restricted_profile,),
        )
    restricted = client.get("/api/v1/text-indexers/diagnostics").json()
    restricted_item = restricted["failures"]["items"][0]
    assert restricted_item["can_open"] is False
    assert restricted_item["record_number"] is None
    assert restricted_item["record_title"] is None
    assert restricted_item["component_name"] is None
    assert client.post(
        "/api/v1/text-indexers/retry-failed", json={"batch_size": 0},
    ).status_code == 422
    assert client.post(
        "/api/v1/text-indexers/retry-failed", json={"batch_size": 501},
    ).status_code == 422
    retry = client.post(
        "/api/v1/text-indexers/retry-failed", json={"batch_size": 1},
    )
    assert retry.status_code == 200, retry.text
    assert retry.json() == {"batch_size": 1, "examined": 1, "queued": 1}
    assert client.post(
        "/api/v1/text-indexers/retry-failed", json={"batch_size": 1},
    ).json() == {"batch_size": 1, "examined": 0, "queued": 0}
    recovered_health = client.get("/api/v1/text-indexers/health").json()
    assert recovered_health["failed_documents"] == 0
    assert recovered_health["historical_failed_jobs"] == 1
    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        connection.execute(
            """UPDATE digital_component_search_documents
                  SET status='unsupported',detected_mime_type='application/x-legacy'
                WHERE digital_component_id=%s""",
            (component_id,),
        )
    unsupported = client.get("/api/v1/text-indexers/diagnostics").json()
    assert unsupported["failures"]["total"] == 0
    observed, = unsupported["unsupported_formats"]
    assert observed["mime_type"] == "application/x-legacy"
    assert observed["count"] == 1
    assert datetime.fromisoformat(observed["most_recent_at"]).tzinfo is not None


def _queue_files(client, record, count):
    from backend.services.api.tests.test_application_settings import save
    assert save(client, {"CONTENT_INDEXING_SCHEDULING_ENABLED": True, "FULL_TEXT_SEARCH_ENABLED": True}).status_code == 200
    for index in range(count):
        response = client.post(
            f"/api/v1/records/{record['id']}/digital-components/upload",
            data={"component_order": index + 1},
            files={"file": (f"private-{index}.txt", b"private content", "text/plain")},
        )
        assert response.status_code == 201, response.text


def test_job_views_match_health_and_page_with_ties(client, record):
    url = "/api/v1/text-indexers/jobs"
    for params in ({}, {"view": "failed"}, {"view": "waiting", "offset": -1},
                   {"view": "blocking", "limit": 101}, {"view": "waiting", "limit": 0}):
        assert client.get(url, params=params).status_code == 422
    assert client.get(url, params={"view": "waiting"}).json()["items"] == []
    _queue_files(client, record, 13)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        ids = [r[0] for r in c.execute("SELECT id FROM content_indexing_jobs ORDER BY id")]
        c.execute("UPDATE content_indexing_jobs SET queued_at=now()-interval '29 days'")
        c.execute("""UPDATE content_indexing_jobs SET status='leased',lease_generation=1,attempt_no=1,
                     lease_owner='private-worker',lease_token=gen_random_uuid(),
                     lease_expires_at=now()+CASE WHEN id=%s THEN interval '1 day' ELSE interval '-1 day' END
                     WHERE id=ANY(%s)""", (ids[1],ids[1:3]))
        c.execute("UPDATE content_indexing_jobs SET status='unsupported' WHERE id=%s", (ids[-1],))
        c.execute("UPDATE content_indexing_jobs SET not_before=now()+interval '1 day' WHERE id=%s", (ids[3],))
    health = client.get("/api/v1/text-indexers/health").json()
    assert health["blocking_jobs"] == 12
    for view, expected in (("waiting", ids[:1]+ids[3:-1]), ("blocking", ids[:-1])):
        rows = []
        for offset in range(0, 15, 3):
            response = client.get(url, params={"view": view, "offset": offset, "limit": 3})
            assert response.status_code == 200, response.text
            page = response.json()
            assert page["total"] == len(expected) and len(page["items"]) <= 3
            assert page["waiting"] == 10 and page["processing"] == 2
            assert page["active_workers"] == 0
            rows.extend(page["items"])
            for secret in ("lease_token", "private-worker", "checksum", "private content", "capabilities"):
                assert secret not in response.text
        assert [row["job_id"] for row in rows] == expected
        assert rows[0]["component_name"] == "private-0.txt"
        assert rows[0]["record_number"] == record["record_number"]
        assert rows[0]["digital_component_id"] and rows[0]["age_seconds"] >= 29*86400
        assert rows[0]["reason"] == "no_workers"
    assert [job["reason"] for job in rows[1:4]] == ["processing", "expired", "scheduled"]
    assert rows[1]["attempt_no"] == 1
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("UPDATE content_indexing_jobs SET status='succeeded' WHERE status='queued'")
    assert client.get(url, params={"view":"waiting"}).json()["total"] == 0
    assert client.get(url, params={"view":"blocking"}).json()["total"] == 2


def test_job_visibility_requires_both_record_and_component_view(client, record):
    _queue_files(client, record, 1)
    url = "/api/v1/text-indexers/jobs"
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("UPDATE roles SET is_information_governance=false WHERE code='system-administrator'")
        c.execute("UPDATE records SET inherit_acl_from_parent=false WHERE id=%s", (record["id"],))
        c.execute("DELETE FROM record_acl_grants WHERE record_id=%s", (record["id"],))
    for permission in ("record.view", "record.component.list", "record.component.view"):
        for view in ("waiting", "blocking"):
            response = client.get(url, params={"view":view})
            assert response.status_code == 200
            item, = response.json()["items"]
            assert item["component_name"] is item["record_number"] is item["digital_component_id"] is None
            assert item["mime_type"] == "text/plain"
            assert "private-" not in response.text and record["record_number"] not in response.text
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            c.execute("""INSERT INTO record_acl_grants(record_id,principal_type,role_id,permission_id)
                         SELECT %s,'role',r.id,p.id FROM roles r CROSS JOIN permissions p
                          WHERE r.code='system-administrator' AND p.code=%s""",(record["id"],permission))
    assert client.get(url, params={"view":"waiting"}).json()["items"][0]["component_name"] == "private-0.txt"


def test_job_eligibility_uses_live_capabilities_and_all_versions(client, record):
    _queue_files(client, record, 1)
    url = "/api/v1/text-indexers/jobs?view=waiting"
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("""INSERT INTO text_indexing_workers(service_user_id,worker_id,contract_version,
                     extractor_version,extraction_config_version,index_config_version,capabilities,active_until)
                     SELECT 1,'private-worker','1',extractor_version,extraction_config_version,index_config_version,
                            '{"instance_nonce":"private-nonce","supported_mime_types":["image/png"]}',now()+interval '1 hour'
                     FROM content_indexing_jobs""")
    response = client.get(url)
    assert "private" not in response.text.replace("private-0.txt", "")
    assert response.json()["items"][0]["reason"] == "format"
    for mismatch in ("extractor", "extraction", "index", None):
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            c.execute("""UPDATE text_indexing_workers SET capabilities='{"supported_mime_types":["*"]}',
                         extractor_version=CASE WHEN %s THEN 'wrong' ELSE j.extractor_version END,
                         extraction_config_version=CASE WHEN %s THEN 'wrong' ELSE j.extraction_config_version END,
                         index_config_version=CASE WHEN %s THEN 'wrong' ELSE j.index_config_version END
                         FROM content_indexing_jobs j""",
                      (mismatch == "extractor", mismatch == "extraction", mismatch == "index"))
        item = client.get(url).json()["items"][0]
        assert item["eligible_workers"] == (0 if mismatch else 1)
        assert item["reason"] == ("version" if mismatch else "waiting")
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("""UPDATE text_indexing_workers SET capabilities='{"supported_mime_types":["text/plain"]}'""")
    assert client.get(url).json()["items"][0]["eligible_workers"] == 1
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("UPDATE text_indexing_workers SET active_until=now()-interval '1 minute'")
    assert client.get(url).json()["items"][0]["reason"] == "no_workers"
