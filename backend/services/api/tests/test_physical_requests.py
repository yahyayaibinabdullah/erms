"""Check the online request workflow with two signed-in people."""

from concurrent.futures import ThreadPoolExecutor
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
    assert (
        ok(client.get(BASE, params=dict(scope="mine", limit=1, offset=1)))["total"] == 2
    )
    ok(act(client, a, "review"))
    assert act(client, a, "approve").status_code == 403
    login(client, "second@test.invalid")
    assert ok(client.get(BASE, params=dict(scope="staff")))["total"] == 2
    ok(act(client, a, "propose", window=DATES))
    assert act(client, a, "approve").status_code == 409
    assert act(client, a, "accept").status_code == 403
    login(client, "phase7@test.invalid")
    ok(act(client, a, "accept"))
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
    ok(act(client, a, "approve", approved_deadline=DATES["return_at"]))
    assert detail(client, a)["self_approval"]
    ok(act(client, b, "cancel"))
    with db() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM physical_request_notices WHERE line_id=%s AND kind='decision' AND version=%s",
                (a, detail(client, a)["version"]),
            ).fetchone()["n"]
            == 2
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
    ok(act(client, loser, "queue"))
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
    assert submit(client,[item],me).status_code==201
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


def test_durable_notices_and_retry(client, aggregation):
    from tools.configure_hold_notifications import configure
    from backend.services.api.physical_request_notifications import deliver_pending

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
    key = ok(submit(client, [item], me))["line_ids"][0]
    with db() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        deliver_pending(conn)
        notices = conn.execute(
            "SELECT * FROM physical_request_notices WHERE line_id=%s", (key,)
        ).fetchall()
        assert {n["user_id"] for n in notices} == {me, other}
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
        deliver_pending(conn)
        assert (
            conn.execute(
                """SELECT count(*) AS n FROM message_request_receipts WHERE
            producer_code='physical_requests.submitted' AND source_event_id=ANY(%s)""",
                ([str(n["id"]) for n in notices],),
            ).fetchone()["n"]
            == 2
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
    ok(act(client, line, "amend", recipient_id=me))
    ok(act(client, line, "review"))
    assert act(client, line, "queue", version=1).status_code == 412
    assert act(client, line, "queue", reason=" ").status_code == 422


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
