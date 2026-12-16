"""Check Site transfer through the signed-in API on disposable databases."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from .test_physical_space_foundation import BASE, manager, sign_in_space_viewer
from .test_physical_placement import move_box
from .test_space_setup import setup_site
from ..application_settings_registry import REGISTRY

MAX_BYTES = REGISTRY["MAX_UPLOAD_SIZE_BYTES"].default


def db():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def export(client, site, security=True, contact=True):
    return client.post(
        f"{BASE}/sites/{site}/export",
        json=dict(include_security=security, include_contact=contact),
    )


def transfer(client, package, choices, *, token=None, key=None, **params):
    values = dict(options=json.dumps(choices))
    if token is not None:
        values["token"] = token
    return client.post(
        BASE + "/imports/" + ("preview" if token is None else "confirm"),
        data=values,
        params=params,
        files={
            "file": (
                "site.json",
                package if isinstance(package, bytes) else json.dumps(package).encode(),
                "application/json",
            )
        },
        headers={"Idempotency-Key": str(key or uuid4())},
    )


def build(client):
    site, role = setup_site(client, ["site", "room", "shelf"])
    sid = site["id"]

    def add(parent, code):
        path = f"{BASE}/nodes/{parent}"
        version = ok(client.get(path))["version"]
        return ok(
            client.post(
                path + "/children",
                headers={"If-Match": str(version)},
                json={
                    "name": code,
                    "code": code,
                    "security_level_id": 1,
                    "storage_order": 2,
                },
            )
        )["id"]

    room = add(sid, "RM01")
    shelf = add(room, "SH01")
    unused = add(room, "SH02")
    with db() as c:
        c.execute(
            "UPDATE spaces SET translations=%s::jsonb WHERE id=%s",
            (json.dumps({"ar": {"name": "الرف"}}), shelf),
        )
        c.execute(
            "UPDATE spaces SET deactivated=true,deactivation_reason='Repairs' WHERE id=%s",
            (unused,),
        )
        c.execute(
            "UPDATE space_sites SET loan_days=6,reminder_days_before=ARRAY[5,2,0] WHERE id=%s",
            (sid,),
        )
    ok(
        client.post(
            f"{BASE}/sites/{sid}/publish",
            headers={"If-Match": str(ok(client.get(f"{BASE}/nodes/{sid}"))["version"])},
        )
    )
    box = ok(
        client.post(
            f"{BASE}/sites/{sid}/boxes", headers={"Idempotency-Key": str(uuid4())}
        )
    )
    ok(move_box(client, box, current_space_id=shelf, assigned_space_id=shelf))
    return sid, role


def test_export_choices_mapping_and_retry(client):
    sid, role = build(client)
    supplied = ok(export(client, sid))
    email = supplied["settings"]["contact_email"]
    code = next(iter(supplied["security_levels"]))
    for levels in (False, True):
        for contact in (False, True):
            data = ok(export(client, sid, levels, contact))
            entry = ok(client.get(f"{BASE}/nodes/{sid}/history", params={"limit": 1}))["items"][0]
            assert entry["operation"] == "SITE_DEFINITION_EXPORTED"
            assert entry["export_options"] == {"include_security": levels, "include_contact": contact}
            assert len(data["spaces"]) == 4
            assert data["settings"]["contact_email"] == (email if contact else None)
            assert data["security_levels"] == (
                supplied["security_levels"] if levels else {}
            )
            assert all(
                n["security_code"] == (code if levels else None) for n in data["spaces"]
            )
            assert all(
                k not in n
                for n in data["spaces"]
                for k in ("scan_id", "id", "holdings", "site_id")
            )
    data = ok(export(client, sid, False, False))
    opts = {"creating_role_id": role}
    view = ok(transfer(client, data, opts))
    assert {i["code"] for i in view["issues"]} == {
        "site_conflict",
        "contact_required",
        "security_required",
    }
    assert view["contact"]["status"] == view["security"][0]["status"] == "blank"
    opts.update(site_code="ST02", contact_id=1, blank_security_id=1)
    view = ok(transfer(client, data, opts, offset=1, limit=1))
    assert view["ready"] and len(view["spaces"]) == 1
    key = uuid4()
    result = ok(transfer(client, data, opts, token=view["token"], key=key))
    assert ok(transfer(client, data, opts, token=view["token"], key=key)) == result
    assert result["site_id"] != sid
    assert result["publication"] == "draft"
    assert client.get(f"{BASE}/sites/{result['site_id']}/wizard").status_code == 409
    with db() as c:
        audit = c.execute(
            "SELECT metadata FROM event_history WHERE correlation_id=%s AND operation='SITE_DEFINITION_IMPORTED'",
            (key,),
        ).fetchone()
        assert set(audit["metadata"]["spaces"]) == {n["ref"] for n in data["spaces"]}
        assert (
            c.execute(
                "SELECT count(*) AS n FROM physical_boxes WHERE site_id=%s",
                (result["site_id"],),
            ).fetchone()["n"]
            == 0
        )
        assert (
            c.execute(
                "SELECT count(*) AS n FROM event_history WHERE correlation_id=%s AND entity_type='space' AND operation='CREATE'",
                (key,),
            ).fetchone()["n"]
            == 4
        )
    assert ok(export(client, result["site_id"]))["settings"]["contact_email"] == email


def test_recheck_denials_validation_and_rollback(client):
    viewer_role = sign_in_space_viewer(client)
    assert export(client, 1).status_code in (403, 404)
    assert transfer(client, {}, {"creating_role_id": viewer_role}).status_code == 403
    sid, role = build(client)
    data = ok(export(client, sid))
    opts = dict(creating_role_id=role, site_code="NEW-SITE")
    assert transfer(client, data, {**opts, "creating_role_id": 1}).status_code == 403
    assert (
        transfer(
            client, data, {**opts, "creating_role_id": 1}, token="0" * 64
        ).status_code
        == 403
    )
    for raw in [b"{", b'{"version":1,"version":1}', b"\xff", b" " * (MAX_BYTES + 1)]:
        assert transfer(client, raw, opts).status_code in (413, 422)
    for mutate in [
        lambda d: d.update(version=3),
        lambda d: d.update(boxes=[]),
        lambda d: d["spaces"][1].update(parent=d["spaces"][2]["ref"]),
        lambda d: d["spaces"][1].update(type="missing"),
        lambda d: d["spaces"][1].update(storage_order=-1),
        lambda d: d["spaces"][-1].update(code=d["spaces"][-2]["code"]),
    ]:
        damaged = copy.deepcopy(data)
        mutate(damaged)
        assert transfer(client, damaged, opts).status_code == 422
    data["settings"]["contact_email"] = "missing@test.invalid"
    old = next(iter(data["security_levels"]))
    rank = data["security_levels"].pop(old)
    data["security_levels"]["UNMATCHED"] = rank
    for n in data["spaces"]:
        n["security_code"] = "UNMATCHED"
    view = ok(transfer(client, data, opts))
    assert view["contact"]["status"] == view["security"][0]["status"] == "missing"
    opts.update(contact_id=1, security={"UNMATCHED": 1})
    view = ok(transfer(client, data, opts))
    assert view["ready"]
    with db() as c:
        c.execute("UPDATE security_levels SET name=name||' revised' WHERE id=1")
    assert transfer(client, data, opts, token=view["token"]).status_code == 409
    view = ok(transfer(client, data, opts))
    assert view["ready"]
    key = uuid4()
    with db() as c:
        c.execute(
            """CREATE FUNCTION test_fail_import() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'Test rollback' USING ERRCODE='23514'; END $$"""
        )
        c.execute(
            """CREATE TRIGGER test_fail_import BEFORE INSERT ON spaces FOR EACH ROW
            WHEN (NEW.code='SH02') EXECUTE FUNCTION test_fail_import()"""
        )
    try:
        assert (
            transfer(client, data, opts, token=view["token"], key=key).status_code
            >= 400
        )
    finally:
        with db() as c:
            c.execute("DROP TRIGGER test_fail_import ON spaces")
            c.execute("DROP FUNCTION test_fail_import()")
            assert not c.execute(
                "SELECT id FROM spaces WHERE code='NEW-SITE'"
            ).fetchone()
            assert not c.execute(
                "SELECT id FROM event_history WHERE correlation_id=%s", (key,)
            ).fetchone()
    ok(transfer(client, data, opts, token=view["token"], key=key))
    grants = f"{BASE}/sites/{sid}/grants"
    with db() as c:
        c.execute(
            "UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='SPACE_MANAGER') WHERE id=1"
        )
    assert client.put(grants + "/1/spaces.administer").status_code == 204
    assert client.delete(grants + f"/{role}/spaces.administer").status_code == 204
    assert export(client, sid).status_code == 404
    assert export(client, -2).status_code == 404


def test_two_instances(client, tmp_path):
    exchange = os.getenv("WATHIQ_TEST_SITE_EXCHANGE")
    if exchange:
        folder = Path(exchange)
        original = json.loads((folder / "source.json").read_text())
        ids = json.loads((folder / "identities.json").read_text())
        with db() as c:
            assert (
                c.execute("SELECT current_database() AS db").fetchone()["db"]
                != ids["database"]
            )
            c.execute("ALTER TABLE spaces ALTER COLUMN id RESTART WITH 10001")
            # The same external identities have different primary keys in this instance.
            email = original["settings"]["contact_email"]
            code, rank = next(iter(original["security_levels"].items()))
            c.execute(
                "UPDATE users SET email='different@destination.invalid' WHERE lower(email)=lower(%s)",
                (email,),
            )
            contact = c.execute(
                "INSERT INTO users(name,email) VALUES ('Destination contact',%s) RETURNING id",
                (email,),
            ).fetchone()["id"]
            c.execute(
                """UPDATE security_levels SET code='PRIOR-CODE',level_number=(SELECT max(level_number)+1 FROM security_levels)
                WHERE lower(code)=lower(%s)""",
                (code,),
            )
            level = c.execute(
                "INSERT INTO security_levels(name,code,level_number) VALUES ('Destination level',%s,%s) RETURNING id",
                (code, rank),
            ).fetchone()["id"]
            assert contact != 1 and level != 1
        role = manager(client)
        opts = dict(creating_role_id=role)
        view = ok(transfer(client, original, opts))
        assert view["ready"]
        assert (
            view["contact"]["target"]["id"] == contact
            and view["security"][0]["target"]["id"] == level
        )
        result = ok(transfer(client, original, opts, token=view["token"]))
        assert ok(export(client, result["site_id"])) == original
        with db() as c:
            imported = c.execute(
                "SELECT id,scan_id FROM spaces WHERE site_id=%s", (result["site_id"],)
            ).fetchall()
            assert not {str(r["scan_id"]) for r in imported}.intersection(ids["labels"])
            assert all(r["id"] not in ids["ids"] for r in imported)
            assert (
                c.execute("SELECT count(*) AS n FROM spaces WHERE id<0").fetchone()["n"]
                == 2
            )
            assert not c.execute(
                "SELECT id FROM physical_boxes WHERE site_id=%s", (result["site_id"],)
            ).fetchone()
            leaf = c.execute(
                "SELECT id FROM spaces WHERE site_id=%s AND code='SH01'",
                (result["site_id"],),
            ).fetchone()["id"]
        assert ok(client.get(f"{BASE}/nodes/{leaf}"))["publication"] == "draft"
        box = ok(
            client.post(
                f"{BASE}/sites/{result['site_id']}/boxes",
                headers={"Idempotency-Key": str(uuid4())},
            )
        )
        assert move_box(
            client, box, current_space_id=leaf, assigned_space_id=leaf
        ).status_code in (409, 422)
        assert client.get(f"{BASE}/sites/{result['site_id']}/wizard").status_code == 409
        return
    sid, _ = build(client)
    data = ok(export(client, sid))
    (tmp_path / "source.json").write_text(json.dumps(data))
    with db() as c:
        rows = c.execute(
            "SELECT id,scan_id FROM spaces WHERE site_id=%s", (sid,)
        ).fetchall()
        (tmp_path / "identities.json").write_text(
            json.dumps(
                dict(
                    ids=[r["id"] for r in rows],
                    labels=[str(r["scan_id"]) for r in rows],
                    database=c.execute("SELECT current_database() AS db").fetchone()[
                        "db"
                    ],
                )
            )
        )
    subprocess.run(
        [
            sys.executable,
            "tools/run_disposable_acl_tests.py",
            __file__ + "::test_two_instances",
            "--tb=short",
        ],
        env={**os.environ, "WATHIQ_TEST_SITE_EXCHANGE": str(tmp_path)},
        check=True,
    )


def test_codes_security_order_and_concurrent_confirmation(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from ..site_transfer import resolve

    sid, role = build(client)
    data = ok(export(client, sid))
    original = data["spaces"][0]["security_code"]
    data["settings"]["contact_email"] = data["settings"]["contact_email"].upper()
    with db() as c:
        higher = c.execute(
            """INSERT INTO security_levels(level_number,code,name)
            SELECT max(level_number)+1,'TRANSFER-HIGH','High' FROM security_levels RETURNING id,level_number"""
        ).fetchone()
    data["spaces"][0]["security_code"] = "HIGHER"
    data["security_levels"]["HIGHER"] = higher["level_number"]
    opts = {"creating_role_id": role, "site_code": "ST-NEW", "security": {"HIGHER": 1}}
    assert "rank" in {i["code"] for i in ok(transfer(client, data, opts))["issues"]}
    opts["security"]["HIGHER"] = higher["id"]
    view = ok(transfer(client, data, opts))
    assert view["ready"] and view["contact"]["status"] == "matched"
    gate = Barrier(2)

    def confirm():
        gate.wait()
        return transfer(client, data, opts, token=view["token"]).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(
            f.result() for f in [pool.submit(confirm), pool.submit(confirm)]
        )
    assert statuses == [201, 409]
    with db() as c:
        assert (
            c.execute(
                "SELECT count(*) AS n FROM spaces WHERE space_type='site' AND code='ST-NEW'"
            ).fetchone()["n"]
            == 1
        )
    assert transfer(client, data, opts, token=view["token"]).status_code == 409
    matches = {original: [{"id": 1}, {"id": 2}]}
    assert resolve(original, matches, None, {}) == dict(
        source=original, status="ambiguous", target=None
    )
    assert resolve(original, matches, 2, {2: {"id": 2}})["target"] == {"id": 2}


def test_blank_levels_per_space_and_file_contract(client):
    from ..site_transfer_format import Package, Tree, decode, encode

    sample_path = Path(__file__).resolve().parents[4] / "specs/site-definition-json.md"
    raw = sample_path.read_text().split("```json\n", 1)[1].split("\n```", 1)[0].encode()
    assert Tree(decode(raw, Package), "example").counts == {"site": 1, "shelf": 1}
    sid, role = build(client)
    data = ok(export(client, sid, False, True))
    opts = dict(
        creating_role_id=role,
        site_code="CUSTOM",
        blank_overrides={s["ref"]: 1 for s in data["spaces"]},
    )
    with db() as c:
        higher = c.execute(
            """INSERT INTO security_levels(name,code,level_number)
            SELECT 'Import ceiling','IMPORT-CEILING',max(level_number)+1 FROM security_levels RETURNING id"""
        ).fetchone()["id"]
    leaf = data["spaces"][-1]["ref"]
    opts["blank_overrides"][leaf] = higher
    ceiling = ok(transfer(client, data, opts))
    assert (
        not ceiling["ready"] and {"code": "ceiling", "ref": leaf} in ceiling["issues"]
    )
    opts["blank_overrides"] = {data["site"]: higher}
    opts["blank_security_id"] = 1
    view = ok(transfer(client, data, opts))
    assert view["ready"] and view["security"][0]["status"] == "blank"
    import_result = ok(transfer(client, data, opts, token=view["token"]))
    with db() as c:
        nodes = c.execute(
            "SELECT space_type,security_level_id FROM spaces WHERE site_id=%s",
            (import_result["site_id"],),
        ).fetchall()
        assert len(nodes) == 4
        assert all(
            n["security_level_id"] == (higher if n["space_type"] == "site" else 1)
            for n in nodes
        )
    bad = encode(data).replace(b"Central Archives", b"Bad\\u0000name")
    assert transfer(client, bad, opts).status_code == 422
    bad = encode(data).replace(b"Central Archives", b"Bad\\ud800name")
    assert transfer(client, bad, opts).status_code == 422


def test_import_version_one_as_independent_site(client):
    sid, role = build(client)
    data = ok(export(client, sid))
    assert data["version"] == 2 and "hierarchy" not in data
    data.update(version=1, hierarchy=dict(ref="old", code="OLD", name="Shared archive",
        levels=data.pop("levels"), translations=None, deactivated=True, deactivation_reason="Closed store"))
    options = dict(creating_role_id=role, site_code="NEW")
    view = ok(transfer(client, data, options))
    assert view["ready"] and view["spaces"][0]["address"] == "NEW" and view["spaces"][0]["deactivated"]
    result = ok(transfer(client, data, options, token=view["token"]))
    imported = ok(client.get(f"{BASE}/nodes/{result['site_id']}"))
    source = ok(client.get(f"{BASE}/nodes/{sid}"))
    assert imported["levels"] == source["levels"]
    assert imported["hierarchy_id"] != source["hierarchy_id"]
    assert imported["publication"] == "draft" and imported["deactivation_reason"] == "Closed store"
    assert not source["deactivated"]
