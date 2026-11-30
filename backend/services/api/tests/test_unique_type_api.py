"""Type definition, field privacy, correction and resource lifecycle through the API."""

import json

import pytest

from .test_aggregation_file_drop import drop
from .test_code_generator_creation_baseline import (
    assert_staged_document,
    stage_document,
)
from .test_code_generator_database import c
from .test_phase7_mutation_authorization import (
    _grant_principal,
    _login_as_phase7,
    _set_aggregation_acl,
    _set_record_acl,
)
from .test_resource_type_access import catalogue, ok


def definition(client, kind):
    root = f"/api/v1/{kind}-types"
    t = ok(client.post(root, json={"name": "Unique references"}), 201)
    url = f"{root}/{t['id']}"
    headers = {"If-Match": str(t["version"])}
    body = {
        "name": "Reference",
        "translations": {"ar": {"name": "المرجع"}},
        "data_type": "text",
        "max_length": 128,
        "unique_values": True,
    }
    assert (
        client.post(
            url + "/fields", headers=headers, json={**body, "default": "collision"}
        ).status_code
        == 422
    )
    f = ok(client.post(url + "/fields", headers=headers, json=body), 201)
    assert f["unique_values"]
    return t["id"], f["id"], url, body


@pytest.mark.parametrize("kind", ["record", "aggregation"])
def test_type_admin_and_resource_lifecycle(client, aggregation, catalogue, kind):
    t, f, url, field = definition(client, kind)
    path = f"/api/v1/{kind}s"
    parent_key = "aggregation_id" if kind == "record" else "parent_aggregation_id"

    def create(number, value):
        return client.post(
            path,
            json={
                parent_key: aggregation["id"],
                kind + "_number": number,
                "title": number,
                "type_id": t,
                "field_values": {str(f): value},
            },
        )

    def edit(row, **body):
        return client.patch(
            f"{path}/{row['id']}", headers={"If-Match": str(row["version"])}, json=body
        )

    def configure(**settings):
        version = ok(client.get(url))["version"]
        return client.put(
            f"{url}/fields/{f}",
            headers={"If-Match": str(version)},
            json={**field, **settings},
        )

    a = ok(create("A", "REF-42"), 201)
    a = ok(edit(a, title="Edited"))
    failure = create("B", " REF-42 ")
    assert failure.status_code == 409, failure.text
    assert failure.json()["detail"] == {
        "code": "type_value_taken",
        "field_id": f,
        "message_key": "resource_types.ui.unique_taken",
        "parameters": {"field": "Reference"},
    }
    ok(
        client.put(
            "/api/v1/preferences",
            headers={"If-Match": "0"},
            json={"language_tag": "ar", "working_timezone": "Asia/Dubai"},
        )
    )
    translated = create("B", "REF-42")
    assert translated.status_code == 409
    assert translated.json()["detail"]["parameters"] == {"field": "المرجع"}
    version = ok(client.get(url))["version"]
    assert (
        client.put(
            f"{url}/fields/{f}",
            headers={"If-Match": str(version - 1)},
            json={**field, "unique_values": False},
        ).status_code
        == 412
    )
    b = ok(create("B", "REF-57"), 201)
    assert edit(a, field_values={str(f): "REF-57"}).status_code == 409
    assert ok(client.get(f"{path}/{a['id']}"))["field_values"] == {str(f): "REF-42"}
    assert edit(a, type_id=None).status_code == 409
    a = ok(edit(a, type_id=None, confirm_type_change=True))
    b = ok(edit(b, field_values={str(f): "REF-42"}))
    assert edit(a, type_id=t, field_values={str(f): "REF-42"}).status_code == 409
    assert ok(client.get(f"{path}/{a['id']}"))["type_id"] is None
    other = ok(client.post(f"/api/v1/{kind}-types", json={"name": "Second type"}), 201)
    other_field = ok(
        client.post(
            f"/api/v1/{kind}-types/{other['id']}/fields",
            headers={"If-Match": str(other["version"])},
            json=field,
        ),
        201,
    )
    a = ok(
        edit(a, type_id=other["id"], field_values={str(other_field["id"]): "REF-42"})
    )
    assert (
        edit(
            a, type_id=t, confirm_type_change=True, field_values={str(f): "REF-42"}
        ).status_code
        == 409
    )
    after = ok(client.get(f"{path}/{a['id']}"))
    assert after["type_id"] == other["id"] and after["field_values"] == {
        str(other_field["id"]): "REF-42"
    }
    ok(configure(unique_values=False))
    ok(edit(a, type_id=t, confirm_type_change=True, field_values={str(f): "REF-42"}))
    failed = configure(unique_values=True)
    assert (
        failed.status_code == 409
        and failed.json()["detail"]["code"] == "unique_existing"
    )
    assert not ok(client.get(url + "/fields"))[0]["unique_values"]


def test_hidden_holder_and_denied_definition_edit(
    client, record, aggregation, catalogue
):
    t, f, url, field = definition(client, "record")
    hidden = ok(
        client.post(
            "/api/v1/records",
            json={
                "aggregation_id": aggregation["id"],
                "record_number": "HIDDEN",
                "title": "Private case",
                "type_id": t,
                "field_values": {str(f): "held"},
            },
        ),
        201,
    )
    _, role = _grant_principal({"record.view", "record.modify", "aggregation.view"})
    _set_record_acl(record["id"], role, {"record.view", "record.modify_metadata"})
    _set_record_acl(hidden["id"], role, set())
    _set_aggregation_acl(aggregation["id"], role, {"aggregation.view"})
    ok(
        client.put(
            url + "/role-grants/" + str(role),
            headers={"If-Match": str(ok(client.get(url))["version"])},
            json={"can_see": True, "can_use": True},
        )
    )
    _login_as_phase7(client)
    assert client.get(f"/api/v1/records/{hidden['id']}").status_code == 404
    assert (
        client.put(
            f"{url}/fields/{f}", headers={"If-Match": "1"}, json=field
        ).status_code
        == 403
    )
    path = f"/api/v1/records/{record['id']}"
    response = client.patch(
        path,
        headers={"If-Match": str(ok(client.get(path))["version"])},
        json={"type_id": t, "field_values": {str(f): "held"}},
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == {
        "code": "type_value_taken",
        "field_id": f,
        "message_key": "resource_types.ui.unique_taken",
        "parameters": {"field": "Reference"},
    }


def test_draft_and_file_batch_atomicity(client, aggregation, catalogue, c):
    t, f, _, _ = definition(client, "record")
    inputs = {"type_id": t, "field_values": {str(f): "held"}}
    fields = {"aggregation_id": aggregation["id"], "title": "Keep this draft", **inputs}
    ok(client.post("/api/v1/records", json={**fields, "record_number": "H"}), 201)
    draft = ok(
        client.post(
            "/api/v1/record-drafts",
            json={
                "aggregation_id": aggregation["id"],
                "title": "Keep this draft",
                "record_number": "D",
            },
        ),
        201,
    )
    component = stage_document(client, draft["id"], b"Preserve original bytes")
    path = f"/api/v1/record-drafts/{draft['id']}"
    response = client.post(path + "/commit", json=inputs)
    assert response.status_code == 409, response.text
    assert ok(client.get(path))["title"] == draft["title"]
    assert_staged_document(client, draft["id"], component, b"Preserve original bytes")
    response = drop(
        client,
        aggregation,
        data={"type_id": str(t), "field_values": json.dumps({str(f): "batch"})},
    )
    assert response.status_code == 409, response.text
    assert c.execute("SELECT count(*) AS n FROM records").fetchone()["n"] == 1


def test_closed_resource_holds_value_until_removed(client, aggregation, catalogue):
    t, f, _, _ = definition(client, "aggregation")
    body = {
        "type_id": t,
        "field_values": {str(f): "retained"},
        "title": "First",
        "classification_id": 1,
        "aggregation_number": "UF-FIRST",
    }
    first = ok(client.post("/api/v1/aggregations", json=body), 201)
    path = f"/api/v1/aggregations/{first['id']}"
    closed = ok(
        client.patch(
            path,
            headers={"If-Match": str(first["version"])},
            json={"date_closed": first["date_created"]},
        )
    )
    second = {**body, "aggregation_number": "UF-SECOND"}
    failure = client.post("/api/v1/aggregations", json=second)
    assert failure.status_code == 409 and failure.json()["detail"]["field_id"] == f
    # Reopen and clear under the ordinary lifecycle and confirmation rules.
    opened = ok(
        client.patch(
            path,
            headers={
                "If-Match": str(closed["version"]),
                "X-Change-Reason": "Correct the reference",
            },
            json={"date_closed": None},
        )
    )
    ok(
        client.patch(
            path,
            headers={"If-Match": str(opened["version"])},
            json={"field_values": {str(f): None}},
        )
    )
    ok(client.post("/api/v1/aggregations", json=second), 201)
