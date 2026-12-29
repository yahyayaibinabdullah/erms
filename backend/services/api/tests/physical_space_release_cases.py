"""Run the two parts of the release rehearsal with tools/check_physical_space_release.py."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest

from tools.verify_canonical_schema import dump_schema, normalized_dump
from .physical_storage_fixture import shelves
from .test_physical_bulk import commit, key, payload, reviewed
from .test_physical_loans import accept_delivery, command, send
from .test_physical_location_upgrade_review import read_reports
from .test_physical_placement import register
from .test_physical_requests import (
    ACL,
    BASE as REQUESTS,
    act,
    db,
    detail,
    login,
    prepare,
)
from .test_physical_scanning import Work, label
from .test_physical_space_foundation import (
    BASE,
    manager,
    site_payload,
    _set_aggregation_acl,
)
from .test_site_transfer import export, ok, transfer

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture(scope="session", autouse=True)
def prepare_settings_for_upgrade():
    # The current API checks the settings registry before it can load the legacy fixtures.
    # This settings migration has no dependency on the space tables.
    if os.environ.get("ERMS_TEST_DEFERRED_MIGRATIONS"):
        with db() as conn:
            assert conn.info.dbname.startswith("erms_messaging_test_acl_")
            conn.execute((ROOT / "database/migrations/152_site_export_download_period.sql").read_text(), prepare=False)
            # Install only the independent Settings part. Run the full upgrade with legacy data below.
            migration = (ROOT / "database/migrations/166_physical_delivery_acknowledgement.sql").read_text()
            conn.execute(migration.split("ALTER TABLE public.physical_request_lines", 1)[0] + "COMMIT;", prepare=False)


def write(folder, name, data):
    (folder / name).write_text(
        json.dumps(data, default=str, indent=2, ensure_ascii=False) + "\n"
    )


def schema(folder, side):
    with db() as conn:
        dump = dump_schema(os.environ["DATABASE_URL"], shutil.which("pg_dump"))
        (folder / f"{side}-schema.sql").write_text(normalized_dump(conn, dump))
        catalog = conn.execute(
            """SELECT p.code FROM profiles r JOIN profile_privileges rp ON r.id=rp.profile_id
            JOIN privileges p ON p.id=rp.privilege_id WHERE r.code='SPACE_MANAGER' ORDER BY p.code"""
        ).fetchall()
        missing = conn.execute(
            """SELECT code FROM privileges EXCEPT
               SELECT p.code FROM profiles r JOIN profile_privileges rp ON r.id=rp.profile_id
               JOIN privileges p ON p.id=rp.privilege_id WHERE r.code='ALL_PRIVS'"""
        ).fetchall()
        assert not missing, missing
        fixed = conn.execute(
            "SELECT id,code,space_type FROM spaces WHERE id<0 ORDER BY id"
        ).fetchall()
        versions = conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
        values = dict(privileges=catalog, system_spaces=fixed, versions=versions)
        assert [r["id"] for r in fixed] == [-3, -2] and len(catalog) == 9
        write(folder, f"{side}-catalogue.json", values)
        if side == "destination":
            assert values == json.loads((folder / "source-catalogue.json").read_text())


def publish(client, site_id):
    node = ok(client.get(f"{BASE}/nodes/{site_id}"))
    result = ok(
        client.post(
            f"{BASE}/sites/{site_id}/publish",
            headers={"If-Match": str(node["version"])},
        )
    )
    assert result["publication"] == "published"


def wizard_site(client, role):
    body = site_payload(role)
    body["levels"] = ["site", "room", "slot"]
    site = ok(client.post(BASE + "/sites", json=body))
    path = f"{BASE}/sites/{site['id']}/wizard"
    wizard = ok(client.get(path))
    plan = dict(
        children_per_parent={"room": 1, "slot": 4},
        security_level_id=1,
        hierarchy_version=wizard["hierarchy_version"],
    )
    headers = {"If-Match": str(site["version"]), **key()}
    assert ok(client.post(path + "/preview", json=plan, headers=headers))["totals"] == {
        "room": 1,
        "slot": 4,
    }
    from .test_space_setup import wait_for_wizard

    assert client.post(path + "/confirm", json=plan, headers=headers).status_code == 202
    assert wait_for_wizard(client, path)["processed"] == 5
    publish(client, site["id"])
    return site


def allocate(client, site):
    teams = [[register(client, site) for _ in range(2)] for _ in range(2)]
    proposals = []
    headers = [key(), key()]
    for boxes in teams:
        selection = dict(
            mode="relocate", items=[{"kind": "box", "id": box["id"]} for box in boxes]
        )
        reply = ok(
            client.post(f"{BASE}/nodes/{site['id']}/recommendations", json=selection)
        )
        targets = reply["items"][0]["targets"]
        assert len(targets) == 2
        proposals.append(
            reviewed(
                client, {**payload(boxes, targets), "recommendation_scope": site["id"]}
            )
        )
    assert (
        proposals[0]["mappings"][0]["destination_id"]
        == proposals[1]["mappings"][0]["destination_id"]
    )
    start = Barrier(2)

    def confirm(i):
        start.wait(timeout=10)
        return commit(client, proposals[i], headers[i])

    with ThreadPoolExecutor(2) as pool:
        result = list(pool.map(confirm, range(2)))
    assert sum(r.status_code == 200 for r in result) == 1, [r.text for r in result]
    won = next(i for i, r in enumerate(result) if r.status_code == 200)
    lost = 1 - won
    assert result[lost].status_code in (409, 422)
    with db() as conn:
        assert not conn.execute(
            "SELECT 1 FROM event_history WHERE correlation_id=%s",
            (headers[lost]["Idempotency-Key"],),
        ).fetchone()
        assert not conn.execute(
            "SELECT 1 FROM physical_boxes WHERE id=ANY(%s) AND (current_space_id IS NOT NULL OR assigned_space_id IS NOT NULL)",
            ([b["id"] for b in teams[lost]],),
        ).fetchone()
    return teams[won][0], teams[lost][0], targets[0], headers[won]["Idempotency-Key"]


def scan(client, site, action, labels):
    work = Work(client, site, action)
    for kind, identity in labels:
        work.take(label(client, kind, identity)["payload"])
    if action != "replace":
        work.finish()
    work.take(label(client, "worker")["payload"])
    work.save(work.review()["token"])
    return work.state


def test_source(client, aggregation, tmp_path_factory):
    folder = tmp_path_factory.getbasetemp().parent
    schema(folder, "source")
    item = aggregation["id"]
    loose = ok(
        client.post(
            "/api/v1/aggregations",
            json=dict(
                aggregation_number="LOOSE", title="Loose folder", classification_id=1
            ),
        )
    )["id"]
    me, _, role, _ = prepare(client, [item, loose])
    _set_aggregation_acl(item, role, ACL | {"aggregation.physical_request.fulfil"})
    item_path = f"/api/v1/aggregations/{item}"

    def holding():
        return ok(client.get(item_path))

    loose_path = f"/api/v1/aggregations/{loose}"
    loose_home = ok(client.get(loose_path))["current_space_id"]
    site = wizard_site(client, role)
    box, new_box, home, allocation = allocate(client, site)
    with db() as conn:
        away = conn.execute(
            "SELECT id FROM spaces WHERE site_id=%s AND code='SL04'", (site["id"],)
        ).fetchone()["id"]

    def counts(place):
        node = ok(client.get(f"{BASE}/nodes/{place}"))
        return [node[k] for k in ("occupied", "reserved", "available", "full")]

    ok(
        client.post(
            item_path + "/location",
            headers={"If-Match": str(holding()["version"])},
            json=dict(
                current_box_id=box["id"],
                assigned_box_id=box["id"],
                reason="Pack original folder",
            ),
        )
    )
    assert counts(home) == [1, 1, 0, True]
    movement = scan(client, site, "move", [("space", away), ("box", box["id"])])
    assert (holding()["current_space_id"], holding()["assigned_space_id"]) == (
        away,
        home,
    )
    assert counts(home) == [0, 1, 0, False]
    inventory = scan(
        client,
        site,
        "inventory",
        [("space", away), ("box", box["id"]), ("aggregation", item)],
    )
    assert {(r["kind"], r["outcome"]) for r in inventory["items"]} == {
        ("box", "found"),
        ("aggregation", "found"),
    }
    scan(client, site, "move", [("space", home), ("box", box["id"])])
    replaced = scan(client, site, "replace", [("box", box["id"]), ("box", new_box["id"])])
    assert (holding()["current_box_id"], holding()["assigned_box_id"]) == (
        new_box["id"],
        new_box["id"],
    )
    now = datetime.now(timezone.utc)
    line = ok(
        client.post(
            REQUESTS,
            json=dict(
                command_id=str(uuid4()),
                aggregation_ids=[item],
                recipient_id=me,
                purpose="Inspect the original",
                starts_at=(now - timedelta(hours=1)).isoformat(),
                ends_at=(now + timedelta(hours=1)).isoformat(),
                return_at=(now + timedelta(days=4)).isoformat(),
            ),
        )
    )["line_ids"][0]
    login(client, "second@test.invalid")
    ok(act(client, line, "review"))
    ok(act(client, line, "approve"))
    ok(send(client, line, "pick"))
    dispatch = command(client, line, "dispatch", taken_to="Sessions Courts")
    ok(client.post(REQUESTS + "/handling", json=dispatch))
    assert (
        holding()["current_space_id"] == -3
        and holding()["assigned_box_id"] == new_box["id"]
    )
    assert counts(home) == [1, 1, 0, True]
    ok(send(client, line, "handover", recipient_id=me))
    accept_delivery(client, line)
    loan = detail(client, line)
    deadline = datetime.fromisoformat(loan["due_at"])
    assert deadline - datetime.fromisoformat(loan["dispatched_at"]) == timedelta(days=4)
    extension = deadline + timedelta(days=2)
    ok(send(client, line, "extend", deadline=extension.isoformat()))
    ok(send(client, line, "approve_extension"))
    assert datetime.fromisoformat(detail(client, line)["due_at"]) == extension
    node = ok(client.get(f"{BASE}/nodes/{home}"))
    fields = {
        k: node[k] for k in ("name", "code", "storage_order", "security_level_id")
    }
    ok(
        client.put(
            f"{BASE}/nodes/{home}",
            headers={"If-Match": str(node["version"])},
            json={
                **fields,
                "deactivated": True,
                "deactivation_reason": "Retain existing homes during repairs",
            },
        )
    )
    ok(send(client, line, "return_transit"))
    ok(send(client, line, "receive", condition="Good"))
    reshelve = command(client, line, "reshelve")
    ok(client.post(REQUESTS + "/handling", json=reshelve))
    assert detail(client, line)["state"] == "reshelved"
    assert holding()["current_space_id"] == holding()["assigned_space_id"] == home
    assert holding()["current_box_id"] == new_box["id"] and counts(home) == [
        1,
        1,
        0,
        True,
    ]
    assert ok(client.get(loose_path))["current_space_id"] == loose_home
    package = ok(export(client, site["id"]))
    write(folder, "site.json", package)
    with db() as conn:
        history = {}
        for operation, correlation in (
            ("allocate", allocation),
            ("dispatch", dispatch["command_id"]),
            ("reshelve", reshelve["command_id"]),
        ):
            events = conn.execute(
                "SELECT entity_type,entity_id,operation FROM event_history WHERE correlation_id=%s ORDER BY id",
                (correlation,),
            ).fetchall()
            assert events
            if operation != "allocate":
                assert any(
                    e["entity_type"] == "aggregation" and e["entity_id"] == item
                    for e in events
                )
            history[operation] = {"operation_id": correlation, "events": events}
        for step, session in (("move", movement), ("inventory", inventory), ("replace", replaced)):
            events = conn.execute(
                """SELECT entity_type,entity_id,operation FROM event_history
                   WHERE metadata->>'scan_session_id'=%s
                   AND actor_user_id=%s AND (metadata->>'verified_worker_id')::bigint=%s
                   ORDER BY id""", (session["id"], me, me)
            ).fetchall()
            assert any(e["entity_type"] == "aggregation" and e["entity_id"] == item for e in events), step
            history[step] = {"scan_session_id": session["id"], "events": events}
        identity = conn.execute(
            "SELECT id,scan_id FROM spaces WHERE site_id=%s ORDER BY id", (site["id"],)
        ).fetchall()
        write(
            folder,
            "journey.json",
            dict(
                source_database=conn.info.dbname,
                identities=identity,
                move=movement["id"],
                inventory=inventory["id"],
                line=line,
                home=home,
                old_box=box["id"],
                replacement=new_box["id"],
                loose_home=loose_home,
                history=history,
            ),
        )


def prepare_previous_export(conn, shelf):
    """Install a completed export and the original English and Arabic templates."""
    from psycopg.types.json import Jsonb
    from ..space_wizard_notifications import definitions

    code = "spaces.export_succeeded"
    contract = next(item.contract() for item in definitions() if item.producer_code == code)
    del contract["placeholders"]["expires_at"], contract["placeholders"]["timezone"]
    conn.execute(
        """INSERT INTO system_notification_producers
           (producer_code,feature_code,event_type,required_for_business_commit,contract_version,contract_definition)
           VALUES (%s,'spaces','export_succeeded',false,1,%s)""", (code, Jsonb(contract)),
    )
    templates = {
        "en": ("Site file ready", "<p>Open Physical spaces and select Site transfers to download the file for Site {site_code} within 24 hours.</p>"),
        "ar": ("ملف الموقع جاهز", "<p>افتح المساحات المادية وحدد عمليات نقل المواقع لتنزيل ملف الموقع {site_code} خلال 24 ساعة.</p>"),
    }
    version = uuid4()
    conn.execute(
        """INSERT INTO system_notification_configuration_versions
           (id,producer_code,version,enabled,subject_template,body_template_rich_text,priority,
            audience_mode,resource_presentation,operational_owner,change_reason,created_by_user_id)
           VALUES (%s,%s,1,true,%s,%s,'normal','requester','{}','Test archive',
                   'Install approved space-wizard notification templates',1)""",
        (version, code, *templates["en"]),
    )
    for language, values in templates.items():
        conn.execute(
            """INSERT INTO system_notification_configuration_translations
               (configuration_version_id,language_tag,subject_template,body_template_rich_text,
                review_status,reviewed_by_user_id,reviewed_at)
               VALUES (%s,%s,%s,%s,'published',1,now())""", (version, language, *values),
        )
    conn.execute("UPDATE system_notification_producers SET active_configuration_version_id=%s WHERE producer_code=%s",
                 (version, code))
    conn.execute(
        """INSERT INTO space_operations(id,kind,site_id,requested_by,source,inputs,state,finished_at)
           SELECT gen_random_uuid(),'export',site_id,1,'seeding','{}','succeeded',now()-interval '5 hours'
           FROM spaces WHERE id=%s""", (shelf,),
    )


def check_export_upgrade(conn):
    from ..messaging.notification_configuration import verify_contract

    _, producer = verify_contract(conn, "spaces.export_succeeded")
    templates = json.loads((ROOT / "database/seeds/space-wizard-notification-templates.json").read_text())
    rows = conn.execute("""SELECT language_tag,subject_template,body_template_rich_text
                          FROM system_notification_configuration_translations
                          WHERE configuration_version_id=%s AND review_status='published'""",
                        (producer["active_configuration_version_id"],)).fetchall()
    assert {r["language_tag"]: [r["subject_template"], r["body_template_rich_text"]] for r in rows} == templates["spaces.export_succeeded"]
    assert conn.execute("""SELECT count(*) AS n FROM space_operations WHERE kind='export'
                           AND download_expires_at=finished_at+interval '24 hours'""").fetchone()["n"] == 1


def test_destination(client, tmp_path_factory):
    folder = tmp_path_factory.getbasetemp().parent
    migrations = [
        Path(p) for p in os.environ["ERMS_TEST_DEFERRED_MIGRATIONS"].split(os.pathsep)
    ]
    assert [p.name[:3] for p in migrations] == [str(n) for n in range(135, 171)]
    with db() as conn:
        assert (
            conn.execute("SELECT max(version) AS v FROM schema_migrations WHERE version <> '152_site_export_download_period'")
            .fetchone()["v"]
            .startswith("134_")
        )
        conn.execute(
            "SELECT set_config('app.user_id','1',true),set_config('app.location_change_authorized','authorized',true)"
        )
        item = conn.execute(
            """INSERT INTO aggregations(aggregation_number,title,medium,classification_id,owning_org_unit_id,current_location,assigned_location)
            VALUES('LEGACY','Folder in old register','physical',1,1,'SH01','Old reading room') RETURNING id"""
        ).fetchone()["id"]
    for migration in migrations[:3]:
        with db() as conn:
            conn.execute(migration.read_text(), prepare=False)
    with db() as conn:
        conn.execute("SELECT set_config('app.user_id','1',true)")
        shelves(conn, "SH01")
        [(home, _)] = shelves(conn, "SH01")
    reports = read_reports()
    write(folder, "legacy-review.json", reports)
    assert reports[0] == [dict(current_values=1, assigned_values=1)]
    assert {r["original_value"]: r["candidate_count"] for r in reports[2]} == {
        "SH01": 2,
        "Old reading room": 0,
    }
    with (
        pytest.raises(
            psycopg.errors.RaiseException, match="Review every existing location"
        ),
        db() as conn,
    ):
        conn.execute(migrations[3].read_text(), prepare=False)
    assert read_reports() == reports
    with db() as conn:
        conn.execute(
            (
                ROOT / "database/corrections/physical_location_reviewed_mapping.sql"
            ).read_text()
        )
        for field, old, target, note in (
            ("current_location", "SH01", home, "Checked the shelf and folder label"),
            (
                "assigned_location",
                "Old reading room",
                home,
                "Confirmed the home in the archive register",
            ),
        ):
            conn.execute(
                """INSERT INTO physical_location_upgrade_map(aggregation_id,field_name,original_value,space_id,reviewed_by,review_note)
                VALUES (%s,%s,%s,%s,1,%s)""",
                (item, field, old, target, note),
            )
    for migration in migrations[3:]:
        if migration.name == "152_site_export_download_period.sql":
            continue
        with db() as conn:
            if migration.name == "153_site_export_deadlines.sql":
                prepare_previous_export(conn, home)
                conn.commit()
                conn.execute("SELECT set_config('app.user_id','1',true)")
            conn.execute(migration.read_text(), prepare=False)
    with db() as conn:
        check_export_upgrade(conn)
        with pytest.raises(psycopg.errors.CheckViolation) as rejected, conn.transaction():
            conn.execute("UPDATE aggregations SET medium='digital' WHERE id=%s", (item,))
        assert rejected.value.diag.constraint_name == "aggregation_medium_storage_assigned"
        assert conn.execute(
            "SELECT current_space_id,assigned_space_id FROM aggregations WHERE id=%s",
            (item,),
        ).fetchone() == dict(current_space_id=home, assigned_space_id=home)
        decisions = conn.execute(
            "SELECT * FROM physical_location_upgrade_map WHERE aggregation_id=%s ORDER BY field_name",
            (item,),
        ).fetchall()
        assert len(decisions) == 2 and all(
            r["space_id"] == home and r["reviewed_by"] == 1 for r in decisions
        )
        write(folder, "reviewed-mapping.json", decisions)
    schema(folder, "destination")
    role = manager(client)
    package = json.loads((folder / "site.json").read_text())
    source = json.loads((folder / "journey.json").read_text())
    opts = {"creating_role_id": role}
    preview = ok(transfer(client, package, opts))
    assert preview["ready"] and preview["contact"]["status"] == "matched"
    result = ok(transfer(client, package, opts, token=preview["token"]))
    site = result["site_id"]
    assert result["publication"] == "draft" and result["total"] == len(
        package["spaces"]
    )
    assert client.get(f"{BASE}/sites/{site}/wizard").status_code == 409
    with db() as conn:
        assert conn.info.dbname != source["source_database"]
        imported = conn.execute(
            "SELECT id,scan_id FROM spaces WHERE site_id=%s", (site,)
        ).fetchall()
        assert not {str(r["scan_id"]) for r in imported}.intersection(
            r["scan_id"] for r in source["identities"]
        )
        assert not conn.execute(
            "SELECT id FROM physical_boxes WHERE site_id=%s", (site,)
        ).fetchone()
        assert not conn.execute(
            """SELECT 1 FROM aggregations a JOIN spaces s
               ON s.id IN (a.current_space_id,a.assigned_space_id) WHERE s.site_id=%s""", (site,)
        ).fetchone()
    publish(client, site)
    assert ok(export(client, site)) == package
    write(
        folder,
        "destination.json",
        dict(site_id=site, spaces=len(imported), publication="published"),
    )
