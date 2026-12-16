"""Measure the complete wizard operation on a disposable database."""

import json
import os
import time
from uuid import uuid4

import psycopg
import pytest

from .test_space_setup import BASE, setup_site, wait_for_wizard


@pytest.fixture
def volume_fixture(clean_database):
    yield
    # Create the index only after the measurements. The fixture checks each Site
    # reference when it removes the test spaces. Keep both system spaces.
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        if not c.info.dbname.startswith("erms_messaging_test_acl_"):
            raise RuntimeError("Use the disposable API test runner for the volume check")
        c.execute("CREATE INDEX IF NOT EXISTS volume_cleanup_site_id ON spaces(site_id)")


def test_large_wizard(client, volume_fixture):
    counts = dict(room=4, bay=10, row=2, shelf=20, slot=48)
    site, role = setup_site(client, ["site", *counts])
    path = f"{BASE}/sites/{site['id']}/wizard"
    key = str(uuid4())
    start = time.monotonic()
    reply = client.post(
        path + "/confirm",
        headers={"If-Match": "1", "Idempotency-Key": key},
        json={"children_per_parent": counts, "security_level_id": 1, "hierarchy_version": 1},
    )
    accepted = time.monotonic() - start
    assert reply.status_code == 202, reply.text
    status = wait_for_wizard(client, path, timeout=180)
    duration = time.monotonic() - start
    assert status["processed"] == status["total"] == 78524
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        assert c.execute(
            "SELECT count(*) FROM spaces WHERE site_id=%s AND parent_id IS NOT NULL", (site["id"],)
        ).fetchone() == (78524,)
        assert (
            c.execute(
                """SELECT count(*),count(distinct entity_id),count(distinct after_state->>'full_address'),
                      count(distinct request_id),count(distinct transaction_id),count(distinct actor_user_id),
                      max(after_state->>'full_address')
               FROM event_history WHERE entity_type='space' AND operation='CREATE' AND correlation_id=%s""",
                (key,),
            ).fetchone()
            == (78524, 78524, 78524, 1, 1, 1, site["code"] + "/RM04/BY10/RW02/SH20/SL48")
        )
    print(f"78,524 spaces and events. Acceptance {accepted:.3f}s. Completion {duration:.3f}s.")

    def wait(accepted):
        assert accepted.status_code == 202, accepted.text
        key = accepted.json()["id"]
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            state = client.get(BASE + "/transfers", params={"operation_id": key}).json()["items"][0]
            assert state["state"] != "failed", state
            if state["state"] == "succeeded":
                assert state["total"] == state["processed"] == 78525
                return state
            time.sleep(0.2)
        raise AssertionError(state)

    def headers():
        return {"Prefer": "respond-async", "Idempotency-Key": str(uuid4())}

    start = time.monotonic()
    exported = wait(
        client.post(
            f"{BASE}/sites/{site['id']}/export",
            headers=headers(),
            json={"include_contact": True, "include_security": True},
        )
    )
    result = client.get(f"{BASE}/transfers/{exported['id']}/file")
    assert result.status_code == 200
    files = {"file": ("large.json", result.content, "application/json")}
    print(f"Export and download {len(result.content)} bytes in {time.monotonic()-start:.3f}s.", flush=True)
    opts = {"options": json.dumps({"creating_role_id": role, "site_code": "COPY"})}
    start = time.monotonic()
    view = client.post(BASE + "/imports/preview", files=files, data=opts, params={"offset": 78500})
    assert view.status_code == 200, view.text
    review = view.json()
    assert review["ready"] and review["total"] == 78525 and len(review["spaces"]) == 25, review
    print(f"Review {time.monotonic()-start:.3f}s.", flush=True)
    start = time.monotonic()
    accepted = client.post(
        BASE + "/imports/confirm", files=files, data=dict(opts, token=review["token"]), headers=headers()
    )
    print(f"Import accepted in {time.monotonic()-start:.3f}s.", flush=True)
    copied = wait(accepted)
    print(f"Import completed in {time.monotonic()-start:.3f}s.", flush=True)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        assert c.execute(
            "SELECT publication FROM space_sites WHERE id=%s", (copied["site_id"],)
        ).fetchone() == ("draft",)
        assert (
            c.execute(
                """SELECT count(*),count(distinct after_state->>'full_address'),count(distinct transaction_id),
                      max(after_state->>'full_address')
               FROM event_history WHERE entity_type='space' AND operation='CREATE' AND correlation_id=%s""",
                (copied["id"],),
            ).fetchone()
            == (78525, 78525, 1, "COPY/RM04/BY10/RW02/SH20/SL48")
        )
        assert c.execute(
            "SELECT count(*) FROM space_transfer_chunks WHERE operation_id=%s", (copied["id"],)
        ).fetchone() == (0,)
