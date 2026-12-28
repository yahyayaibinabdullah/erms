"""Check the online request workflow with two signed-in people."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

from .test_physical_placement import setup_storage, _set_aggregation_acl
from .test_phase7_mutation_authorization import PASSWORD

BASE = "/api/v1/physical-requests"
DATES = dict(
    starts_at="2030-04-01T09:00:00Z",
    ends_at="2030-04-01T10:00:00Z",
    return_at="2030-04-05T12:00:00Z",
)
ACL = {
    "aggregation.view",
    "aggregation.location.change",
    "aggregation.physical_request.create",
}


def db():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def prepare_notices(c):
    from ..physical_request_notifications import prepare_pending

    while prepare_pending(c):
        pass


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def login(c, email):
    c.cookies.clear()
    c.headers.pop("X-CSRF-Token", None)
    ok(c.post("/api/v1/auth/login", json=dict(email=email, password=PASSWORD)))
    c.headers["X-CSRF-Token"] = c.cookies.get("erms_csrf")


def prepare(c, items):
    site, role, (shelf,) = setup_storage(c, slots=False, count=1)
    with db() as conn:
        me = conn.execute(
            "SELECT id FROM users WHERE email='phase7@test.invalid'"
        ).fetchone()["id"]
        other = conn.execute(
            "INSERT INTO users(name,email) VALUES('Second worker','second@test.invalid') RETURNING id"
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)",
            (other, role),
        )
        conn.execute(
            """INSERT INTO user_credentials(user_id,password_hash,must_change_password)
            SELECT %s,password_hash,false FROM user_credentials WHERE user_id=%s""",
            (other, me),
        )
    for item in items:
        _set_aggregation_acl(item, role, ACL)
        path = f"/api/v1/aggregations/{item}"
        v = ok(c.get(path))["version"]
        ok(
            c.post(
                path + "/location",
                headers={"If-Match": str(v)},
                json=dict(
                    current_space_id=shelf,
                    assigned_space_id=shelf,
                    reason="Register storage",
                ),
            )
        )
    return me, other, role, site["id"]


def submit(c, items, recipient):
    return c.post(
        BASE,
        json=dict(
            command_id=str(uuid4()),
            aggregation_ids=items,
            recipient_id=recipient,
            purpose="Inspect originals",
            instructions="Use the reading room",
            **DATES,
        ),
    )


def detail(c, line):
    return ok(c.get(f"{BASE}/lines/{line}"))


def act(c, line, action, **values):
    body = dict(
        command_id=str(uuid4()),
        version=detail(c, line)["version"],
        action=action,
        reason="Request review",
    )
    return c.post(f"{BASE}/lines/{line}/decisions", json={**body, **values})


def test_requests_partial_referral_acceptance_and_reapproval(client, aggregation):
    first = aggregation["id"]
    second = ok(
        client.post(
            "/api/v1/aggregations",
            json=dict(aggregation_number="P6-002", title="Second", classification_id=1),
        )
    )["id"]
    me, other, role, site = prepare(client, [first, second])
    assert [
        r["id"]
        for r in ok(client.get(BASE + "/selectors/items", params=dict(selected=first)))[
            "items"
        ]
    ] == [first]
    assert (
        ok(client.get(BASE + "/selectors/recipients", params=dict(selected=other)))[
            "items"
        ][0]["id"]
        == other
    )
    a, b = ok(submit(client, [first, second], other))["line_ids"]
    proposed = ok(client.get(BASE, params=dict(scope="mine", sort="due_at")))["items"]
    assert [r["id"] for r in proposed] == sorted([a, b])
    for row in proposed:
        assert datetime.fromisoformat(row["return_at"]) == datetime.fromisoformat(
            DATES["return_at"]
        )
        assert row["approved_days"] is row["approved_deadline"] is row["due_at"] is None
        assert not row["overdue"]
    assert (
        ok(client.get(BASE, params=dict(scope="mine", limit=1, offset=1)))["total"] == 2
    )
    ok(act(client, a, "review"))
    assert act(client, a, "approve").status_code == 403
    login(client, "second@test.invalid")
    assert ok(client.get(BASE, params=dict(scope="staff")))["total"] == 2
    alternative = {**DATES, "return_at": "2030-04-06T12:00:00Z"}
    ok(act(client, a, "propose", window=alternative))
    staff = ok(client.get(BASE, params=dict(scope="staff", sort="due_at")))["items"]
    assert [r["return_at"] for r in staff] == [r["return_at"] for r in proposed]
    assert act(client, a, "approve").status_code == 409
    assert act(client, a, "accept").status_code == 403
    login(client, "phase7@test.invalid")
    ok(act(client, a, "accept"))
    accepted = ok(
        client.get(BASE, params=dict(scope="mine", sort="due_at", descending=True))
    )["items"]
    assert accepted[0]["id"] == a
    assert datetime.fromisoformat(accepted[0]["return_at"]) == datetime.fromisoformat(
        alternative["return_at"]
    )
    login(client, "second@test.invalid")
    ok(act(client, a, "refer"))
    assert detail(client, a)["state"] == "awaiting_approval"
    with db() as conn:
        conn.execute(
            "DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code='physical_requests.approve'",
            (site, role),
        )
    assert act(client, a, "approve").status_code == 403
    with db() as conn:
        conn.execute(
            "INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES(%s,%s,'physical_requests.approve')",
            (site, role),
        )
    ok(act(client, a, "approve"))
    approved = detail(client, a)
    assert (
        approved["approved_days"] == 4
        and approved["approved_deadline"] is None
        and approved["approver_id"] == other
    )
    assert detail(client, b)["state"] == "submitted"
    login(client, "phase7@test.invalid")
    assert act(client, a, "amend", recipient_id=me, reason=None).status_code == 422
    ok(act(client, a, "amend", recipient_id=me))
    assert (
        detail(client, a)["state"] == "submitted"
        and detail(client, a)["approved_days"] is None
    )
    ok(act(client, a, "review"))
    assert act(client, a, "approve").status_code == 409
    ok(act(client, a, "refer"))
    with db() as conn:
        conn.execute(
            "UPDATE roles SET is_information_governance=true WHERE id=%s", (role,)
        )
    # A requester with governance clearance can decide directly, but is not an addressee.
    assert (
        act(client, a, "approve", approved_deadline=DATES["return_at"]).status_code
        == 403
    )
    login(client, "second@test.invalid")
    ok(act(client, a, "approve", approved_deadline=DATES["return_at"]))
    assert not detail(client, a)["self_approval"]
    login(client, "phase7@test.invalid")
    ok(act(client, b, "cancel", reason=None))
    assert detail(client,b)["reason"] is None
    with db() as conn:
        prepare_notices(conn)
        assert (
            conn.execute(
                "SELECT user_id FROM physical_request_notices WHERE line_id=%s AND kind='decision' AND version=%s",
                (a, detail(client, a)["version"]),
            ).fetchall()
            == [{"user_id": me}]
        )
        assert conn.execute(
            "SELECT current_space_id=assigned_space_id AS home FROM aggregations WHERE id=%s",
            (first,),
        ).fetchone()["home"]
        with pytest.raises(psycopg.IntegrityError), conn.transaction():
            conn.execute(
                "UPDATE physical_request_lines SET state='rejected' WHERE id=%s", (a,)
            )


def test_competing_decisions(client, aggregation):
    item = aggregation["id"]
    me, other, role, site = prepare(client, [item])
    a, b = [ok(submit(client, [item], me))["line_ids"][0] for _ in range(2)]
    login(client, "second@test.invalid")
    for line in (a, b):
        ok(act(client, line, "review"))
        assert detail(client, line)["competing"]
    barrier = Barrier(2)

    def approve(line):
        barrier.wait()
        return act(client, line, "approve").status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(approve, [a, b])) == [200, 409]
    loser = next(
        key for key in (a, b) if detail(client, key)["state"] == "under_review"
    )
    assert act(client, loser, "queue").status_code == 422
    ok(act(client, loser, "reject"))
    assert detail(client, loser)["state"] == "rejected"


def test_request_access_and_replay(client, aggregation):
    item = aggregation["id"]
    me, other, role, site = prepare(client, [item])
    body = dict(
        command_id=str(uuid4()),
        aggregation_ids=[item],
        recipient_id=me,
        purpose="Original",
        **DATES,
    )
    response = ok(client.post(BASE, json=body))
    assert ok(client.post(BASE, json=body)) == response
    line = response["line_ids"][0]
    with db() as conn:
        conn.execute(
            "DELETE FROM space_site_grants WHERE site_id=%s AND permission_code LIKE 'physical_requests.%%'",
            (site,),
        )
    login(client, "second@test.invalid")
    assert client.get(BASE + f"/lines/{line}").status_code == 404
    assert client.get(BASE, params=dict(scope="staff")).status_code == 403
    assert (
        client.get(BASE, params=dict(scope="staff", sort="due_at")).status_code == 403
    )
    assert ok(client.get(BASE, params=dict(scope="mine", sort="due_at")))["items"] == []
    assert (
        client.post(
            BASE + f"/lines/{line}/decisions",
            json=dict(
                command_id=str(uuid4()), version=1, reason="review", action="review"
            ),
        ).status_code
        == 404
    )
    with db() as conn:
        conn.execute("SELECT set_config('app.user_id',%s,true)", (str(other),))
        assert not conn.execute(
            """SELECT current_user_can_view_event_resource(entity_type,entity_id,before_state,after_state) AS ok
            FROM event_history WHERE operation='PHYSICAL_REQUEST_SUBMIT' AND entity_id=%s ORDER BY id DESC LIMIT 1""",
            (item,),
        ).fetchone()["ok"]
    login(client, "phase7@test.invalid")
    assert detail(client, line)["own"]
    assert client.get(f"{BASE}/lines/{line}/approvers").status_code == 403
    assert submit(client, [item], me).status_code == 201
    assert act(client, line, "review").status_code == 403
    _set_aggregation_acl(item, role, {"aggregation.view"})
    assert (
        ok(client.get(BASE + "/selectors/items", params=dict(selected=item)))["items"]
        == []
    )
    assert submit(client, [item], me).status_code in (403, 404)
    _set_aggregation_acl(item, role, set())
    assert client.get(BASE + f"/lines/{line}").status_code == 404
    assert ok(client.get(BASE))["items"] == []
    assert client.post(BASE, json=body).status_code == 404


def test_notification_deployment_preserves_drafts_and_disabled_versions(client):
    from backend.services.api.messaging import notification_configuration as config
    from tools.configure_hold_notifications import configure, register_physical_requests

    with db() as c:
        c.execute("SELECT set_config('app.user_id','1',true)")
        register_physical_requests(c, 1)
        saved = {}
        for code, draft in (("physical_requests.referred", True), ("physical_requests.submitted", False)):
            payload = config.Configuration(
                expected_version=0,
                enabled=False,
                operational_owner="Local owner",
                audience_mode="participant",
                templates=[
                    config.Template(
                        language_tag=tag,
                        subject_template=subject,
                        body_template_rich_text="<p>{request_id}</p>",
                        review_status="draft" if draft else "published",
                    )
                    for tag, subject in (("en", "Local subject"), ("ar", "موضوع محلي"))
                ],
            )
            version = config.save(c, 1, code, payload, "Use local wording")
            if not draft:
                config.activate(c, 1, code, version["id"], config.Expected(expected_version=1), "Keep disabled")
            saved[code] = (config.state(c, code), version)

        register_physical_requests(c, 1)
        installed = configure(c, 1, "Archive", "physical-request")
        assert len(installed) == 26 and not set(installed).intersection(saved)
        for code, (state, version) in saved.items():
            assert config.state(c, code) == state
            assert config.load_version(c, code, version["id"]) == version


def test_durable_notices_and_retry(client, aggregation):
    from tools.configure_hold_notifications import configure
    from backend.services.api.physical_request_notifications import _process, deliver_pending, prepare_pending

    item = aggregation["id"]
    me, other, _, _ = prepare(client, [item])
    seed = (
        Path(__file__).resolve().parents[4]
        / "database/seeds/physical-request-notification-producers.sql"
    )
    with db() as conn:
        conn.execute(seed.read_text(), prepare=False)
        conn.execute("SELECT set_config('app.user_id','1',true)")
        configure(conn, 1, "Archive", "physical-request")
        assert configure(conn, 1, "Archive", "physical-request") == []
        assert (
            conn.execute(
                """SELECT count(*) AS n FROM system_notification_producers
            WHERE feature_code='physical_requests' AND active_configuration_version_id IS NOT NULL"""
            ).fetchone()["n"]
            == 28
        )
    key = ok(submit(client, [item], me))["line_ids"][0]
    _process(prepare_pending)
    _process(deliver_pending)
    with db() as conn:
        notices = conn.execute(
            "SELECT * FROM physical_request_notices WHERE line_id=%s", (key,)
        ).fetchall()
        assert {n["user_id"] for n in notices} == {other}
        assert all(n["sent_at"] for n in notices)
        receipts = conn.execute(
            """SELECT result_envelope_id FROM message_request_receipts
            WHERE producer_code='physical_requests.submitted' AND source_event_id=ANY(%s)""",
            ([str(n["id"]) for n in notices],),
        ).fetchall()
        assert len(receipts) == len(notices)
        conn.execute(
            "UPDATE physical_request_notices SET sent_at=NULL WHERE line_id=%s", (key,)
        )
    _process(prepare_pending)
    _process(deliver_pending)
    with db() as conn:
        assert (
            conn.execute(
                """SELECT count(*) AS n FROM message_request_receipts WHERE
            producer_code='physical_requests.submitted' AND source_event_id=ANY(%s)""",
                ([str(n["id"]) for n in notices],),
            ).fetchone()["n"]
            == 1
        )


def test_type_use_and_clearance(client, aggregation):
    from .conftest import _allow_generator_fixture_reset, _restore_generator_fixture

    item = aggregation["id"]
    kind = ok(client.post("/api/v1/aggregation-types", json={"name": "Physical file"}))[
        "id"
    ]
    ok(
        client.patch(
            f"/api/v1/aggregations/{item}",
            headers={"If-Match": str(aggregation["version"])},
            json={"type_id": kind},
        )
    )
    try:
        with db() as conn:
            conn.execute(
                """INSERT INTO resource_type_role_grants(kind,type_id,role_id,can_use)
                VALUES('aggregation',%s,NULL,true) ON CONFLICT DO NOTHING""",
                (kind,),
            )
        me, other, role, _ = prepare(client, [item])
        with db() as conn:
            conn.execute(
                "DELETE FROM resource_type_role_grants WHERE kind='aggregation' AND type_id=%s",
                (kind,),
            )
            conn.execute(
                "INSERT INTO resource_type_role_grants(kind,type_id,role_id,can_use) VALUES('aggregation',%s,%s,false)",
                (kind, role),
            )

        def options():
            return ok(client.get(BASE + "/selectors/items", params={"selected": item}))[
                "items"
            ]

        assert options() == []
        assert submit(client, [item], me).status_code in (403, 404)
        with db() as conn:
            conn.execute(
                "UPDATE resource_type_role_grants SET can_use=true WHERE kind='aggregation' AND type_id=%s",
                (kind,),
            )
        assert options() and submit(client, [item], other).status_code == 201
        with db() as conn:
            for kind_of_space in ("site", "shelf"):
                conn.execute(
                    """UPDATE spaces SET security_level_id=(SELECT id FROM security_levels
                    ORDER BY level_number DESC LIMIT 1) WHERE space_type=%s""",
                    (kind_of_space,),
                )
            conn.execute(
                "UPDATE aggregations SET security_level_id=(SELECT id FROM security_levels ORDER BY level_number DESC LIMIT 1) WHERE id=%s",
                (item,),
            )
            conn.execute(
                "UPDATE roles SET security_level_id=(SELECT id FROM security_levels ORDER BY level_number LIMIT 1) WHERE id=%s",
                (role,),
            )
        assert not options()
        assert submit(client, [item], me).status_code in (403, 404)
    finally:
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            _allow_generator_fixture_reset(conn)
            conn.execute("TRUNCATE resource_types CASCADE")
            _restore_generator_fixture(conn)


def test_distinct_physical_units_and_changed_item(client, aggregation):
    root = aggregation["id"]
    children = [
        ok(
            client.post(
                "/api/v1/aggregations",
                json=dict(
                    aggregation_number=k,
                    title=k,
                    parent_aggregation_id=root,
                    medium=aggregation["medium"],
                ),
            )
        )["id"]
        for k in ("Accompanying", "Separate")
    ]
    me, other, role, _ = prepare(client, [root, children[1]])
    _set_aggregation_acl(children[0], role, ACL)
    lines = [
        ok(submit(client, [item], me))["line_ids"][0] for item in [root, *children]
    ]
    login(client, "second@test.invalid")
    for line in lines:
        ok(act(client, line, "review"))
    ok(act(client, lines[0], "approve"))
    assert act(client, lines[1], "approve").status_code == 409
    ok(act(client, lines[2], "approve"))
    login(client, "phase7@test.invalid")
    new = ok(act(client, lines[2], "amend", aggregation_id=root))["id"]
    assert (
        detail(client, new)["state"] == "submitted"
        and detail(client, lines[2])["state"] == "cancelled"
    )


def test_recipient_access_and_stale_review(client, aggregation):
    item = aggregation["id"]
    me, other, role, _ = prepare(client, [item])
    line = ok(submit(client, [item], other))["line_ids"][0]
    with db() as conn:
        conn.execute("DELETE FROM user_role_assignments WHERE user_id=%s", (other,))
    assert submit(client, [item], other).status_code == 404
    assert act(client, line, "review").status_code == 404
    assert (
        detail(client, line)["version"] == 1
        and not detail(client, line)["participants_eligible"]
    )
    ok(act(client, line, "amend", recipient_id=me, reason=None))
    ok(act(client, line, "review"))
    assert act(client, line, "reject", version=1).status_code == 412
    assert act(client, line, "reject", reason=" ").status_code == 422


def test_request_picker_and_selection(client, aggregation):
    key = aggregation["id"]
    child = ok(
        client.post(
            "/api/v1/aggregations",
            json=dict(
                aggregation_number="PICK-123",
                title="Test archives",
                parent_aggregation_id=key,
                description="Find_literal%text",
                medium=aggregation["medium"],
            ),
        )
    )["id"]
    missing = ok(
        client.post(
            "/api/v1/aggregations",
            json=dict(
                aggregation_number="PICK-234",
                title="Test room",
                classification_id=1,
                medium="physical",
            ),
        )
    )["id"]
    me, other, role, _ = prepare(client, [key])
    _set_aggregation_acl(child, role, ACL)
    _set_aggregation_acl(missing, role, ACL)

    def items(**params):
        return ok(
            client.get(
                BASE + "/selectors/items",
                params=dict(include_unavailable=True, **params),
            )
        )["items"]

    assert ok(client.get(BASE))["has_published_site"]
    assert items(q="find_literal%")[0]["id"] == child
    assert items(q="find_literal%")[0]["description"] == "Find_literal%text"
    assert items(q="pick-123")[0]["blocked"] is None
    assert items(q="pick-123", medium=aggregation["medium"])[0]["id"] == child
    different = "mixed" if aggregation["medium"] == "physical" else "physical"
    assert not items(q="pick-123", medium=different)
    assert items(q="TEST ROOM")[0]["blocked"] == "location_required"
    assert items(q="PICK-", limit=1, offset=1)[0]["id"] == missing
    assert items(parent_id=key)[0]["id"] == child
    assert items(classification_id=1, q="PICK-")[0]["id"] == missing
    for q in ("second@", "SECOND@test.invalid", "second", "worker"):
        person = ok(client.get(BASE + "/selectors/recipients", params=dict(q=q)))[
            "items"
        ][0]
        assert person["id"] == other and person["email"] == "second@test.invalid"

    def check(ids):
        return client.post(
            BASE + "/check-selection", json=dict(recipient_id=me, aggregation_ids=ids)
        )

    assert ok(check([key, child]))["eligible"]

    def recipients(**params):
        return ok(
            client.get(
                BASE + "/selectors/recipients",
                params=dict(aggregation_ids=[key, child], **params),
            )
        )

    with db() as conn:
        conn.execute(
            "INSERT INTO users(name,email) VALUES('No access','restricted@test.invalid')"
        )
        expected = conn.execute(
            """SELECT id, user_can_view_aggregation(id,%s)
            AND user_can_view_aggregation(id,%s) AS eligible FROM users
            WHERE status='active' AND account_type='person' ORDER BY eligible DESC,name,id""",
            (key, child),
        ).fetchall()
    assert recipients(q="restricted")["items"][0]["blocked"] == "recipient_blocked"
    assert [r["id"] for r in recipients(limit=100)["items"]] == [
        r["id"] for r in expected
    ]
    assert [r["id"] for r in recipients(limit=100, eligible_only=True)["items"]] == [
        r["id"] for r in expected if r["eligible"]
    ]
    assert recipients(limit=1)["total"] == len(expected)
    assert recipients(limit=1, offset=1)["items"][0]["id"] == expected[1]["id"]
    assert check([missing]).status_code == 404
    _set_aggregation_acl(key, role, set())
    assert not items(selected=key)
    assert not recipients()["items"]
    assert (
        client.get(BASE + "/selectors/items", params=dict(parent_id=key)).status_code
        == 404
    )
    assert check([key]).status_code == 404


@pytest.mark.parametrize("action", ["cancel", "reject"])
def test_fresh_connection_after_referral(client, aggregation, action):
    from backend.services.api.physical_requests import update_line

    me, other, role, site = prepare(client, [aggregation["id"]])
    (line,) = ok(submit(client, [aggregation["id"]], me))["line_ids"]
    ok(act(client, line, "review"))
    ok(act(client, line, "refer", referred_to_id=other))
    # Use a new session. A cached PL/pgSQL plan can hide the unassigned record error.
    with db() as c, c.transaction(force_rollback=True):
        c.execute(
            "select set_config('app.user_id',%s,true)",
            (str(me if action == "cancel" else other),),
        )
        update_line(
            c,
            dict(id=line),
            action,
            "Test",
            state="cancelled" if action == "cancel" else "rejected",
            approver_id=other if action == "reject" else None,
        )
    if action == "reject":
        login(client, "second@test.invalid")
    ok(act(client, line, action, reason="Decision reason"))
    result = detail(client, line)
    assert result["state"] == ("cancelled" if action == "cancel" else "rejected")
    assert result["referral"]["reason"] == "Request review"
    assert result["reason"] == "Decision reason" and result["decided_by"]


def test_referral_pages_and_single_decision(client, aggregation):
    me, other, role, site = prepare(client, [aggregation["id"]])
    with db() as c:
        c.execute(
            """WITH people AS (INSERT INTO users(name,email)
                SELECT 'Archive worker', 'worker'||n||'@test.invalid'
                FROM generate_series(1,25) n RETURNING id)
            INSERT INTO user_role_assignments(user_id,role_id) SELECT id,%s FROM people""",
            (role,),
        )
    (line,) = ok(submit(client, [aggregation["id"]], me))["line_ids"]
    path = f"{BASE}/lines/{line}"
    ok(act(client, line, "review"))
    first, last = [
        ok(client.get(path + "/approvers", params={"offset": offset}))
        for offset in (0, 25)
    ]
    expected = [row["id"] for row in first["items"] + last["items"]]
    assert first["total"] == last["total"] == len(set(expected)) == 26
    assert len(first["items"]) == 25 and me not in expected and other in expected
    ok(act(client, line, "refer", referral_site_id=site))
    pages = [
        ok(client.get(path, params={"referral_offset": offset}))
        for offset in (0, 25)
    ]
    assert [len(p["referral"]["people"]) for p in pages] == [25, 1]
    assert [r["id"] for p in pages for r in p["referral"]["people"]] == expected
    with db() as c:
        prepare_notices(c)
        notices = c.execute(
            """SELECT user_id FROM physical_request_notices
            WHERE line_id=%s AND kind='referred'""",
            (line,),
        ).fetchall()
    assert sorted(r["user_id"] for r in notices) == sorted(expected)
    login(client, "second@test.invalid")
    ok(act(client, line, "approve"))
    assert act(client, line, "reject", version=pages[0]["version"]).status_code == 412
    assert detail(client, line)["state"] == "approved"


def test_referral_choice_and_live_message(client, aggregation):
    from backend.services.api.physical_request_notifications import _process, deliver_pending, prepare_pending
    from tools.configure_hold_notifications import configure

    item = aggregation["id"]
    me, other, role, site = prepare(client, [item])
    (line,) = ok(submit(client, [item], me))["line_ids"]
    path = f"{BASE}/lines/{line}/approvers"
    ok(act(client, line, "review"))
    assert [p["id"] for p in ok(client.get(path))["items"]] == [other]
    assert act(client, line, "refer", referred_to_id=me).status_code == 409
    with db() as c:
        c.execute("UPDATE users SET date_suspended=now() WHERE id=%s", (other,))
    assert ok(client.get(path))["total"] == 0
    assert act(client, line, "refer").status_code == 409
    with db() as c:
        c.execute("UPDATE users SET date_suspended=NULL WHERE id=%s", (other,))
        third = c.execute(
            "INSERT INTO users(name,email) VALUES('Zed','third@test.invalid') RETURNING id"
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)",
            (third, role),
        )
        c.execute(
            (
                Path(__file__).resolve().parents[4]
                / "database/seeds/physical-request-notification-producers.sql"
            ).read_text(),
            prepare=False,
        )
        c.execute("SELECT set_config('app.user_id','1',true)")
        configure(c, 1, "Archive", "physical-request")
    assert (
        ok(client.get(path, params={"limit": 1, "offset": 1}))["items"][0]["id"]
        == third
    )
    assert act(client, line, "refer", referral_site_id=site + 1).status_code == 412
    login(client, "second@test.invalid")
    ok(
        act(
            client,
            line,
            "refer",
            referred_to_id=third,
            reason="Restricted referral text",
        )
    )
    login(client, "phase7@test.invalid")
    data = detail(client, line)
    assert data["referral_count"] == 1 and data["referral"]["people"][0]["id"] == third
    assert data["referred_by"] and data["referral"]["at"]
    _process(prepare_pending)
    _process(deliver_pending)
    with db() as c:
        delivery = c.execute(
            """SELECT d.id FROM message_deliveries d JOIN message_envelopes e ON e.id=d.envelope_id
            WHERE d.recipient_user_id=%s AND e.system_producer_code='physical_requests.referred'""",
            (me,),
        ).fetchone()["id"]
    url = "/api/v1/messages/inbox/" + str(delivery)
    message = ok(client.get(url))
    assert message["physical_request"]["id"] == line
    # Show the new instructions with the live card. Hide only the old navigation text.
    assert not message["physical_request"]["standard_body"]
    assert "approval decision" in message["body_rich_text"] or "قرار بالموافقة" in message["body_rich_text"]
    assert (
        message["physical_request"]["first"] == "Zed"
        and not message["physical_request"]["review"]
    )
    assert "Restricted referral text" not in str(message)
    login(client, "second@test.invalid")
    assert client.get(url).status_code == 404
    assert not detail(client, line)["decide"]
    for action in ("approve", "reject"):
        assert act(client, line, action).status_code == 403
    login(client, "phase7@test.invalid")
    _set_aggregation_acl(item, role, set())
    assert ok(client.get(url))["physical_request"] == {"available": False}
    assert client.get(path).status_code == 404
    assert client.get(f"{BASE}/lines/{line}").status_code == 404
