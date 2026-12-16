"""Run the large Site creation check on a dedicated disposable database."""

import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from .test_site_transfer import BASE, db, manager, ok
from ..site_transfer_format import encode

EXAMPLE_COUNT = 78_525


def test_import_large_site(client):
    role = manager(client)
    path = Path(__file__).resolve().parents[4] / "specs/site-definition-json.md"
    data = json.loads(path.read_text().split("```json\n")[1].split("\n```")[0])
    root, shelf = data["spaces"]
    root["security_code"] = None
    data["security_levels"] = {}
    data["spaces"] = [root] + [
        dict(
            shelf,
            ref=f"Shelf_reference_{i:012}",
            code=f"SH{i}",
            security_code=None,
            storage_order=i,
            translations=None,
            deactivated=False,
            deactivation_reason=None,
        )
        for i in range(1, EXAMPLE_COUNT)
    ]
    options = encode(
        dict(
            creating_role_id=role,
            contact_id=1,
            blank_overrides={n["ref"]: 1 for n in data["spaces"]},
        )
    )
    assert len(options) > 1024 * 1024
    files = {
        "file": ("site.json", encode(data), "application/json"),
        "options": ("choices.json", options, "application/json"),
    }
    checked = ok(
        client.post(
            BASE + "/imports/preview", files=files, params={"offset": EXAMPLE_COUNT - 25}
        )
    )
    assert (
        checked["ready"] and checked["spaces"][-1]["ref"] == data["spaces"][-1]["ref"]
    )
    key = uuid4()
    begin = perf_counter()
    result = ok(
        client.post(
            BASE + "/imports/confirm",
            files=files,
            data={"token": checked["token"]},
            headers={"Idempotency-Key": str(key)},
        )
    )
    print(f"Confirmed {result['total']} spaces in {perf_counter()-begin:.2f} seconds")
    assert result["total"] == EXAMPLE_COUNT and result["publication"] == "draft"
    with db() as c:
        assert (
            c.execute(
                "SELECT count(*) AS n FROM spaces WHERE site_id=%s",
                (result["site_id"],),
            ).fetchone()["n"]
            == EXAMPLE_COUNT
        )
        assert (
            c.execute(
                "SELECT count(*) AS n FROM event_history WHERE correlation_id=%s AND entity_type='space' AND operation='CREATE'",
                (key,),
            ).fetchone()["n"]
            == EXAMPLE_COUNT
        )
