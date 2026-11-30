"""UF-05, UF-06 and UF-09 through creation, preview and field administration."""

import json
from uuid import uuid4

import psycopg
import pytest

from .test_aggregation_file_drop import drop
from .test_code_generator_applicability import typed
from .test_code_generator_database import actor, c, generator
from .test_code_generator_text_sources import add_field
from .test_resource_type_access import ok
from .test_unique_type_values import enable, resources, store


def setup_target(c, kind="record", **settings):
    owner = typed(c, kind)
    field = add_field(c, kind, owner, "Reference", 1)
    enable(c, field)
    target = generator(
        c, kind=kind, primary_field=None, type_id=owner, field_id=field, **settings
    )
    return owner, field, target


@pytest.mark.parametrize("kind", ["record", "aggregation"])
def test_manual_auto_preview_replay_and_no_regeneration(client, c, aggregation, kind):
    owner, field, target = setup_target(c, kind, pattern="Réf-{SERIAL}")
    c.commit()
    path = "/api/v1/" + kind + "s"
    parent = "aggregation_id" if kind == "record" else "parent_aggregation_id"
    body = {parent: aggregation["id"], "type_id": owner, "title": "File"}
    for number in (10, 20):
        value = f" Re\u0301f-{number}\u2002"
        row = ok(
            client.post(
                path,
                json={
                    **body,
                    kind + "_number": str(number),
                    "field_values": {str(field): value},
                },
            ),
            201,
        )
        assert row["field_values"][str(field)] == value
    previews = ok(
        client.post(
            "/api/v1/code-generation/field-previews",
            params={"kind": kind},
            json={
                "type_id": owner,
                "parent_aggregation_id": aggregation["id"],
                "generator_ids": [target["id"]],
                "items": [{}, {"field_values": {str(field): "Réf-30"}}, {}],
            },
        )
    )
    assert previews["items"] == [
        {str(field): {"value": "Réf-40"}},
        {},
        {str(field): {"value": "Réf-50"}},
    ]
    assert not c.execute("SELECT FROM code_generator_counters").fetchall()
    headers = {"Idempotency-Key": str(uuid4())}
    body[kind + "_number"] = "automatic"
    result = ok(client.post(path, json=body, headers=headers), 201)
    assert result["field_values"] == {str(field): "Réf-30"}
    assert ok(client.post(path, json=body, headers=headers), 201) == result
    conflict = client.post(
        path,
        json={
            **body,
            kind + "_number": "explicit",
            "field_values": {str(field): "Réf-30"},
        },
    )
    assert (
        conflict.status_code == 409 and conflict.json()["detail"]["field_id"] == field
    )
    edited = ok(
        client.patch(
            f"{path}/{result['id']}",
            json={"field_values": {str(field): None}},
            headers={"If-Match": str(result["version"])},
        )
    )
    assert str(field) not in edited["field_values"]
    assert (
        c.execute("SELECT last_serial FROM code_generator_counters").fetchone()[
            "last_serial"
        ]
        == 30
    )


def test_serial_free_duplicate_rolls_back_other_counter(client, c, aggregation):
    owner, field, _ = setup_target(c, pattern="Fixed")
    generator(c, pattern="R{SERIAL}")
    c.commit()
    body = {"aggregation_id": aggregation["id"], "type_id": owner, "title": "File"}
    ok(client.post("/api/v1/records", json=body), 201)
    rejected = client.post("/api/v1/records", json=body)
    assert (
        rejected.status_code == 409 and rejected.json()["detail"]["field_id"] == field
    )
    assert c.execute("SELECT last_serial FROM code_generator_counters").fetchall() == [
        {"last_serial": 10}
    ]
    assert c.execute("SELECT count(*) AS n FROM records").fetchone()["n"] == 1


def test_manual_claim_between_lookup_and_insert(client, c, aggregation, monkeypatch):
    from backend.services.api import code_generation_creation as creation

    owner, field, _ = setup_target(c, pattern="R{SERIAL}")
    (holder,) = resources(c, "record", aggregation["id"], owner, count=1)
    c.commit()
    original = creation.allocate_locked
    attempts = []

    def manual_wins(*args, **kwargs):
        result = original(*args, **kwargs)
        attempts.append(result[0])
        if len(attempts) == 1:
            actor(c)
            store(c, holder, field, result[0])
            c.commit()
        return result

    monkeypatch.setattr(creation, "allocate_locked", manual_wins)
    created = ok(
        client.post(
            "/api/v1/records",
            json={
                "record_number": "auto",
                "aggregation_id": aggregation["id"],
                "type_id": owner,
                "title": "Test",
            },
        ),
        201,
    )
    assert attempts == ["R10", "R20"]
    assert created["field_values"] == {str(field): "R20"}
    assert (
        c.execute("SELECT version,last_serial FROM code_generator_counters").fetchone()[
            "last_serial"
        ]
        == 20
    )


@pytest.mark.parametrize(
    "scope,good",
    [
        ("parent_aggregation", "{PARENT_AGGREGATION_NUMBER}-{SERIAL}"),
        (
            "classification",
            "{CLASSIFICATION_SCHEME_CODE}/{CLASSIFICATION_CODE}/{SERIAL}",
        ),
    ],
)
def test_scope_validated_from_both_directions(client, c, scope, good):
    owner = typed(c)
    field = add_field(c, "record", owner, "Ref", 1)
    target = generator(
        c, primary_field=None, type_id=owner, field_id=field, scope=scope, enabled=False
    )
    c.commit()
    url = f"/api/v1/record-types/{owner}"
    field_body = {
        "name": "Ref",
        "max_length": 100,
        "data_type": "text",
        "unique_values": True,
    }
    headers = {"If-Match": str(ok(client.get(url))["version"])}
    denied = client.put(f"{url}/fields/{field}", json=field_body, headers=headers)
    assert (
        denied.status_code == 422 and denied.json()["detail"]["code"] == "unique_scope"
    )
    actor(c, reason="Include scope in generated values")
    c.execute("UPDATE code_generators SET pattern=%s WHERE id=%s", (good, target["id"]))
    c.commit()
    ok(client.put(f"{url}/fields/{field}", json=field_body, headers=headers))
    actor(c, reason="Test configuration guard")
    with (
        pytest.raises(
            psycopg.errors.CheckViolation, match="code_generator_invalid_scope"
        ),
        c.transaction(),
    ):
        c.execute(
            "UPDATE code_generators SET pattern='{SERIAL}',enabled=true WHERE id=%s",
            (target["id"],),
        )


def test_batch_reserves_later_manual_values(client, c, aggregation):
    owner, field, _ = setup_target(c, pattern="R{SERIAL}")
    c.commit()
    headers = {"Idempotency-Key": str(uuid4())}
    data = {
        "type_id": str(owner),
        "record_field_values": json.dumps([{}, {str(field): " R10 "}]),
    }
    assert ok(drop(client, aggregation, data=data, headers=headers), 201)["count"] == 2
    assert ok(drop(client, aggregation, data=data, headers=headers), 201)["count"] == 2
    rows = c.execute(
        "SELECT (value).text_value AS code FROM record_type_values ORDER BY resource_id"
    ).fetchall()
    assert rows == [{"code": "R20"}, {"code": " R10 "}]
    assert (
        c.execute("SELECT last_serial FROM code_generator_counters").fetchone()[
            "last_serial"
        ]
        == 20
    )
