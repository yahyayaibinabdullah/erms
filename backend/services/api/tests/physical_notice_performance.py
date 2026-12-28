"""Measure one receipt for 100 returned items on the disposable API fixture."""

import json
import os
from time import perf_counter
from uuid import uuid4
from unittest.mock import patch

import pytest

from tools.physical_notice_performance import PROFILES, REPEATS
from .. import physical_request_groups as groups
from ..physical_request_notifications import TICK_LIMIT, _process, prepare_pending, deliver_pending
from tools.physical_space_measurements import timed_request
from .test_physical_notice_batches import (
    drain,
    handover_one_hundred,
    manual_delivery,
    messages,
    read,
)
from .test_physical_requests import db, login, ok


def audience(c, requester, role, count):
    """Add only the staff who must receive the notice for this return."""
    c.execute("SELECT set_config('app.event_source','seeding',true)")
    staff = c.execute(
        """INSERT INTO users(name,email)
        SELECT 'Staff '||i,'staff'||i||'@test.invalid' FROM generate_series(1,%s) i
        RETURNING id""",
        (count - 1,),
    ).fetchall()
    people = [row["id"] for row in staff]
    c.execute(
        """INSERT INTO user_role_assignments(user_id,role_id)
        SELECT id,%s FROM unnest(%s::bigint[]) id""",
        (role, people),
    )
    return {requester, *people}


@pytest.mark.usefixtures("manual_delivery")
@pytest.mark.parametrize("repeat", range(1, REPEATS + 1))
@pytest.mark.parametrize("profile,count", [(p, n) for p, sizes in PROFILES.items() for n in sizes])
def test_receipt_audience(client, aggregation, tmp_path, profile, count, repeat):
    me, role, path, ids, apply = handover_one_hundred(client, aggregation)
    login(client, "phase7@test.invalid")
    apply("recipient", "acknowledge", 5)
    apply("recipient", "return_transit", 6)
    login(client, "second@test.invalid")
    assert drain() and not drain()
    with db() as c:
        expected = audience(c, me, role, count)
        assert not c.execute("SELECT 1 FROM physical_request_notices WHERE sent_at IS NULL").fetchone()
        database = c.info.dbname
    payload = dict(
        action="receive", condition="Good", command_id=str(uuid4()),
        lines=[dict(id=i, version=7) for i in ids],
    )
    load = os.getloadavg()[0]
    selection = []
    page = timed_request(
        lambda: client.get(path, params=dict(scope="staff", limit=5, review_offset=0)),
        "physical requests receive selection", 0, selection, {},
    )
    assert [r["id"] for r in ok(page)["return_selection"]] == sorted(ids)
    assert {"membership", "details"} <= selection[0]["components_ms"].keys()
    phases = {}
    real = groups.handle_in_transaction

    def measure(key, command, connection):
        # Use only the disposable server. This setting ends at commit.
        connection.execute("SET LOCAL track_functions='pl'")
        start = perf_counter()
        result = real(key, command, connection)
        total = (perf_counter() - start) * 1000
        stats = connection.execute(
            """SELECT calls,total_time FROM pg_stat_xact_user_functions
               WHERE funcid='capture_physical_notice(bigint,text,timestamptz,bigint[])'::regprocedure"""
        ).fetchone()
        assert stats["calls"] == 100
        phases.update(capture_ms=stats["total_time"], action_ms=total-stats["total_time"])
        return result

    with patch.object(groups, "handle_in_transaction", measure):
        start = perf_counter()
        response = client.post(path + "/handling", json=payload)
        receive_ms = (perf_counter() - start) * 1000
    result = ok(response)
    assert result["line_ids"] == ids
    with db() as c:
        assert c.execute(
            """SELECT count(*) AS events,(SELECT count(*) FROM physical_notice_items) AS items
               FROM physical_notice_events WHERE kind='receive'"""
        ).fetchone() == {"events": 1, "items": 100}
        assert not c.execute("SELECT 1 FROM physical_request_notices WHERE kind='receive'").fetchone()

    start = perf_counter()
    batches = _process(prepare_pending)
    prepare_ms = (perf_counter() - start) * 1000
    assert 0 < batches < TICK_LIMIT
    cycles = []
    start = perf_counter()
    for _ in range(1 + count // TICK_LIMIT):
        cycles.append(_process(deliver_pending))
        if cycles[-1] < TICK_LIMIT:
            break
    delivery_ms = (perf_counter() - start) * 1000
    assert sum(cycles) == count
    worker_ms = prepare_ms + delivery_ms
    assert not drain()
    with db() as c:
        delivered = messages(c, "receive")
        assert len(delivered) == count
        assert {row["person"] for row in delivered} == expected
        rows = c.execute(
            """SELECT user_id,delivery_notice_id,array_agg(line_id ORDER BY line_id) AS lines,
                      bool_and(sent_at IS NOT NULL) AS sent
               FROM physical_request_notices WHERE kind='receive'
               GROUP BY user_id,delivery_notice_id"""
        ).fetchall()
        assert len(rows) == count
        assert all(r["sent"] and r["lines"] == sorted(ids) for r in rows)
        assert {(r["user_id"], str(r["delivery_notice_id"])) for r in rows} == {
            (r["person"], r["source_event_id"]) for r in delivered
        }
    assert ok(client.post(path + "/handling", json=payload)) == result
    assert drain() == 0
    with db() as c:
        assert {r["id"] for r in messages(c, "receive")} == {r["id"] for r in delivered}
    login(client, "phase7@test.invalid")
    receipt = next(row for row in delivered if row["person"] == me)
    start = perf_counter()
    card = read(client, receipt)
    inbox_ms = (perf_counter() - start) * 1000
    assert card["affected_count"] == len(ids) == 100
    sample = dict(
        profile=profile, recipients=count, repeat=repeat, database=database, load=load,
        items=len(ids), messages=len(delivered), references=sum(len(r["lines"]) for r in rows),
        selection_ms=selection[0]["seconds"]*1000, selection=selection[0],
        prepare_ms=prepare_ms, delivery_ms=delivery_ms, batches=batches, **phases,
        cycles=cycles, receive_ms=receive_ms, worker_ms=worker_ms, inbox_ms=inbox_ms,
    )
    (tmp_path / "receipt.json").write_text(json.dumps(sample, indent=2) + "\n")
    print("Receipt", profile, count, repeat, "ms", round(receive_ms, 2), round(worker_ms, 2),
          round(inbox_ms, 2), "cycles", cycles, flush=True)
