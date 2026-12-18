"""Check badge administration and self-service on the same label registry."""
from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier
from uuid import UUID, uuid4

import psycopg

from .test_global_privilege_enforcement import _account, _bearer
from .test_physical_scanning import Work, label, setup_storage


def path(user_id):
    return f"/api/v1/users/{user_id}/worker-badge"


def switch(client, token):
    client.headers.update(_bearer(token))


def test_issue_reprint_replace_and_history(client):
    admin = client.cookies["erms_session"]
    worker, user_id, _ = _account(client, privileges=())
    switch(client, admin)
    base = path(user_id)
    assert client.get(base).json() == {"issued": False}
    result = client.post(base + "/issue")
    assert result.status_code == 201
    badge = result.json()
    assert badge["issued"] and badge["issued_at"] and "payload" not in badge
    assert client.post(base + "/issue").status_code == 409
    request = {"version": badge["version"]}
    reveal = client.post(base + "/code", json=request)
    assert reveal.headers["cache-control"] == "no-store"
    code = reveal.json()["payload"]
    assert code.startswith("W1-W-") and code.endswith(badge["suffix"])
    assert code[5:] not in client.get(base).text
    printed = client.post(base + "/print", json=request)
    assert printed.json()["payload"] == code and printed.headers["cache-control"] == "no-store"
    assert all(printed.json()[k].startswith("data:image/") for k in ("bars", "qr"))
    switch(client, worker)
    assert label(client, "worker")["payload"] == code
    for action in ("code", "print", "issue", "replace"):
        assert client.post(base + "/" + action, json={**request, "reason": "Lost"}).status_code == 403
    assert client.get(base).status_code == client.get(base + "/history").status_code == 403
    switch(client, admin)
    for reason in (" ", code, str(UUID(code[5:])), "x" * 501):
        assert client.post(base + "/replace", json=dict(request, reason=reason)).status_code == 422
    assert client.get(base).json() == badge
    replaced = client.post(base + "/replace", json=dict(request, reason="  Lost badge  ")).json()
    assert replaced["version"] != request["version"]
    for action in ("code", "print"):
        assert client.post(base + "/" + action, json=request).status_code == 409
    assert client.post(base + "/replace", json=dict(request, reason="Retry")).status_code == 409
    first = client.get(base + "/history?limit=1").json()
    second = client.get(base + "/history?limit=1&offset=1").json()
    assert first["has_more"] and not second["has_more"]
    assert first["items"][0]["operation"] == "WORKER_BADGE_REPLACED"
    assert first["items"][0]["actor_name"] == "Test Administrator"
    assert first["items"][0]["reason"] == "Lost badge"
    assert second["items"][0]["operation"] == "WORKER_BADGE_ISSUED"
    history = client.get(f"/api/v1/users/{user_id}/history")
    assert "WORKER_BADGE_REPLACED" in history.text
    assert str(UUID(code[5:])) not in history.text and code not in history.text
    switch(client, worker)
    assert label(client, "worker")["payload"] != code


def test_scanned_badge_is_invalid_after_replacement(client):
    admin = client.cookies["erms_session"]
    site, _, (slot,) = setup_storage(client, count=1)
    worker = client.cookies["erms_session"]
    w = Work(client, site, "inventory")
    w.take(label(client, "space", slot)["payload"])
    w.finish()
    old = label(client, "worker")["payload"]
    w.take(old)
    token = w.review()["token"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        user_id = c.execute("SELECT entity_id FROM physical_scan_labels WHERE identifier=%s", (UUID(old[5:]),)).fetchone()[0]
    switch(client, admin)
    base = path(user_id)
    assert client.get(base + "/history").json()["items"][0]["operation"] == "WORKER_BADGE_ISSUED"
    version = client.get(base).json()["version"]
    assert client.post(base + "/replace", json=dict(version=version, reason="Lost")).status_code == 200
    switch(client, worker)
    assert w.post("confirm", token=token, command_id=str(uuid4()), reason="Survey").status_code == 404
    w.state = w.post("step", action="resume").json()
    w.finish()
    assert w.add(old).status_code == 404
    w.take(label(client, "worker")["payload"])
    w.save(w.review()["token"])


def test_badge_eligibility_and_prior_labels(client):
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        target = c.execute("SELECT id FROM users WHERE email='admin@test.invalid'").fetchone()[0]
        c.execute("INSERT INTO physical_scan_labels(kind,entity_id) VALUES('worker',%s)", (target,))
        others = c.execute("""INSERT INTO users(name, email, account_type, date_deactivated, date_suspended)
            VALUES ('Inactive','inactive@test.invalid','person',now(),NULL),
                   ('Suspended','suspended@test.invalid','person',NULL,now()),
                   ('Service',NULL,'service',NULL,NULL) RETURNING id""").fetchall()
    for (other,) in others:
        assert client.get(path(other)).status_code == 404
        assert client.post(path(other) + "/issue").status_code == 404
    token, _, _ = _account(client, privileges=("identity.users.administer",))
    switch(client, token)
    badge = client.get(path(target)).json()
    assert badge["issued"] and badge["issued_at"] is None
    assert client.get(path(target) + "/history").status_code == 403
    assert client.post(path(target) + "/print", json=dict(version=badge["version"])).status_code == 200


def test_only_one_issuer_and_one_replacement(client):
    _, user_id, _ = _account(client, privileges=("identity.users.administer", "audit.view"))
    switch(client, client.cookies["erms_session"])
    base = path(user_id)

    def race(action, payload):
        ready = Barrier(2)

        def send(_):
            ready.wait(timeout=10)
            return client.post(base + action, json=payload).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            return sorted(pool.map(send, range(2)))

    assert race("/issue", {}) == [201, 409]
    assert race("/replace", dict(version=client.get(base).json()["version"], reason="Lost")) == [200, 409]
    assert len(client.get(base + "/history").json()["items"]) == 2
