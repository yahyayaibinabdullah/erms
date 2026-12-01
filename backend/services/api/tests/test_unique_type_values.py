"""UF-01–04, 07–09: the database is the authority for all typed writers."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import pytest

from .test_resource_type_foundation import add_field, choice, create_type, db


def resources(c, kind, parent, type_id, count=2):
    if kind == "record":
        query = """INSERT INTO records(aggregation_id,type_id,record_number,title)
                   SELECT %s,%s,'UF-R'||n,'Test' FROM generate_series(1,%s) n RETURNING id"""
    else:
        query = """INSERT INTO aggregations(parent_aggregation_id,type_id,aggregation_number,title)
                   SELECT %s,%s,'UF-A'||n,'Test' FROM generate_series(1,%s) n RETURNING id"""
    return [r["id"] for r in c.execute(query, (parent, type_id, count))]


def store(c, resource, field, value):
    c.execute(
        """INSERT INTO resource_type_values(kind,resource_id,type_id,field_id,data_type,text_capacity,value)
                 SELECT kind,%s,type_id,id,data_type,text_capacity,resource_field_decode(data_type,%s)
                 FROM resource_type_fields WHERE id=%s""",
        (resource, Jsonb(value), field),
    )


def enable(c, field, flag=True):
    c.execute(
        "UPDATE resource_type_fields SET unique_values=%s WHERE id=%s", (flag, field)
    )


@pytest.mark.parametrize("kind", ["record", "aggregation"])
def test_all_unique_literals(db, aggregation, kind):
    t = create_type(db, kind)
    a, b = resources(db, kind, aggregation["id"], t)
    cases = [
        (
            "text",
            "\u2009e\u0301" + "界" * 4000,
            "é" + "界" * 4000 + " ",
            "é" + "界" * 3999 + "別",
        ),
        ("integer", 0, 0, 1),
        ("decimal", "1.00", "1.0", "1.01"),
        ("boolean", False, False, True),
        ("date", "2026-11-30", "2026-11-30", "2026-12-01"),
        (
            "datetime",
            "2026-11-30T12:00+04:00",
            "2026-11-30T08:00Z",
            "2026-11-30T08:01Z",
        ),
        ("single_choice", None, None, None),
    ]
    for dtype, first, same, different in cases:
        field = add_field(
            db, t, dtype, kind=kind, limit=5000 if dtype == "text" else None
        )
        if dtype == "single_choice":
            first = same = choice(db, field, "First")
            different = choice(db, field, "Second", 2)
        enable(db, field)
        store(db, a, field, first)
        with pytest.raises(psycopg.errors.ExclusionViolation), db.transaction():
            store(db, b, field, same)
        store(db, b, field, different)
    other = add_field(db, t, "text", "Other", kind=kind, limit=5000)
    enable(db, other)
    store(db, b, other, cases[0][1])
    db.execute("DELETE FROM resource_type_values WHERE field_id=%s", (other,))
    for resource in (a, b):
        store(db, resource, other, " \u2003")
    with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
        db.execute(
            "UPDATE resource_type_fields SET default_value=resource_field_decode('text',%s) WHERE id=%s",
            (Jsonb("constant"), other),
        )


def test_activation_and_release(db, aggregation):
    t = create_type(db, name=f"Unique {uuid4()}")
    a, b = resources(db, "record", aggregation["id"], t)
    field = add_field(db, t, "text", limit=20)
    for resource in (a, b):
        store(db, resource, field, "REF-42")
    with pytest.raises(psycopg.errors.ExclusionViolation), db.transaction():
        enable(db, field)
    assert not db.execute(
        "SELECT unique_values FROM resource_type_fields WHERE id=%s", (field,)
    ).fetchone()["unique_values"]
    db.execute(
        "DELETE FROM resource_type_values WHERE resource_id=%s AND field_id=%s",
        (b, field),
    )
    enable(db, field)
    db.execute(
        "UPDATE resource_type_values SET value=resource_field_decode('text',%s) WHERE field_id=%s",
        (Jsonb("REF-57"), field),
    )
    store(db, b, field, "REF-42")
    enable(db, field, False)
    db.execute(
        "UPDATE resource_type_values SET value=resource_field_decode('text',%s) WHERE field_id=%s",
        (Jsonb("REF-42"), field),
    )
    with pytest.raises(psycopg.errors.ExclusionViolation), db.transaction():
        enable(db, field)


@pytest.mark.parametrize("activating", [False, True])
def test_concurrent_write(db, aggregation, activating):
    t = create_type(db, name=f"Unique {uuid4()}")
    a, b = resources(db, "record", aggregation["id"], t)
    field = add_field(db, t, "text", limit=20)
    if activating:
        store(db, a, field, "REF-42")
    else:
        enable(db, field)
    db.commit()
    if activating:
        enable(db, field)
    else:
        store(db, a, field, "REF-42")
    pending = Queue()

    def competing_write():
        with psycopg.connect(
            os.environ["DATABASE_URL"], row_factory=dict_row
        ) as writer:
            pending.put(writer.info.backend_pid)
            store(writer, b, field, "REF-42")

    with ThreadPoolExecutor(1) as executor:
        future = executor.submit(competing_write)
        pid = pending.get(timeout=5)
        try:
            deadline = monotonic() + 10
            while monotonic() < deadline:
                if db.execute(
                    "SELECT pg_backend_pid()=ANY(pg_blocking_pids(%s)) AS blocked",
                    (pid,),
                ).fetchone()["blocked"]:
                    break
                sleep(0.01)
            else:
                pytest.fail(
                    "second writer did not wait for the uncommitted transaction"
                )
        finally:
            db.commit()
        with pytest.raises(psycopg.errors.ExclusionViolation):
            future.result(timeout=15)
    assert (
        db.execute(
            "SELECT count(*) AS n FROM resource_type_values WHERE field_id=%s", (field,)
        ).fetchone()["n"]
        == 1
    )


def test_populated_upgrade(db, client):
    from .test_code_generator_database import actor, generator

    paths = os.environ.get("ERMS_TEST_DEFERRED_MIGRATIONS", "").split(os.pathsep)
    if not paths[-1].endswith("132_unique_type_field_values.sql"):
        pytest.skip("requires a populated migration 131 baseline")
    root = db.execute(
        """INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id)
                         VALUES ('UPGRADE','Upgrade root',1,1) RETURNING id"""
    ).fetchone()["id"]
    t = create_type(db, name=f"Unique {uuid4()}")
    a, b = resources(db, "record", root, t)
    field = add_field(db, t, "text", limit=20)
    for resource in (a, b):
        store(db, resource, field, "duplicate")
    generated = add_field(db, t, "text", name="Generated reference", limit=100)
    actor(db)
    binding = generator(
        db, primary_field=None, type_id=t, field_id=generated, pattern="REF-{SERIAL}"
    )
    store(db, a, generated, "REF-10")
    db.commit()
    db.execute(Path(paths[-1]).read_text(), prepare=False)
    assert db.execute(
        "SELECT unique_values FROM resource_type_fields WHERE id=%s", (field,)
    ).fetchone() == {"unique_values": False}
    stored = db.execute(
        "SELECT (value).text_value AS text, unique_values FROM resource_type_values WHERE field_id=%s",
        (field,),
    ).fetchall()
    assert stored == [{"text": "duplicate", "unique_values": False}] * 2
    with pytest.raises(psycopg.errors.ExclusionViolation), db.transaction():
        enable(db, field)
    enable(db, generated)
    db.commit()
    response = client.post(
        "/api/v1/records",
        json={
            "aggregation_id": root,
            "type_id": t,
            "record_number": "POST-UPGRADE",
            "title": "Upgraded record",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["field_values"] == {str(generated): "REF-20"}
    assert (
        db.execute(
            "SELECT last_serial FROM code_generator_counters WHERE generator_id=%s",
            (binding["id"],),
        ).fetchone()["last_serial"]
        == 20
    )


def test_hash_collision_preserves_both_values(db, aggregation):
    t = create_type(db, name=f"Collision {uuid4()}")
    a, b = resources(db, "record", aggregation["id"], t)
    field = add_field(db, t, "integer")
    enable(db, field)
    pair = db.execute(
        """SELECT min(n) AS a,max(n) AS b FROM generate_series(1,400000) n
        GROUP BY hash_record(resource_unique_value(%s,ROW(NULL,n,NULL,NULL,NULL,NULL,NULL)::resource_field_literal))
        HAVING count(*)>1 LIMIT 1""",
        (field,),
    ).fetchone()
    assert pair and pair["a"] != pair["b"]
    store(db, a, field, pair["a"])
    store(db, b, field, pair["b"])


def test_text_equality_and_type_boundaries(db):
    # Exercise the canonical database comparator independently of UI language.
    cases = [
        ("00123", "123", False),
        ("١٢٣", "123", False),
        ("AB", "ab", False),
        ("A-B", "AB", False),
        ("A  B", "A B", False),
        ("é", "e", False),
        ("\u00a0é\u0085", "e\u0301", True),
    ]
    for left, right, equal in cases:
        assert (
            db.execute(
                "SELECT resource_unique_text(%s)=resource_unique_text(%s) AS same",
                (left, right),
            ).fetchone()["same"]
            is equal
        )


def test_default_and_audit(db):
    t = create_type(db, name=f"Default {uuid4()}")
    for dtype, value in [("integer", 0), ("boolean", False), ("decimal", "0")]:
        field = add_field(db, t, dtype, default=value)
        with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
            enable(db, field)
        db.execute(
            "UPDATE resource_type_fields SET default_value=NULL WHERE id=%s", (field,)
        )
        enable(db, field)
        event = db.execute(
            """SELECT before_state,after_state FROM event_history
            WHERE entity_type='resource_type_field' AND entity_id=%s ORDER BY id DESC LIMIT 1""",
            (field,),
        ).fetchone()
        assert (
            event["before_state"]["unique_values"] is False
            and event["after_state"]["unique_values"] is True
        )
