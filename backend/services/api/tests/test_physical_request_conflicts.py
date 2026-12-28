"""Exercise transaction conflicts with the disposable PostgreSQL fixture."""

from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import Error
from psycopg.errors import DeadlockDetected, SerializationFailure

from tools.configure_hold_notifications import configure
from .. import physical_request_groups as groups
from .. import physical_request_notifications as notices
from .. import physical_request_transactions as transactions
from .test_physical_request_groups import GROUP, body, items
from .test_physical_loans import ready
from .test_physical_requests import db, detail, login, ok


@pytest.fixture
def worker_tick(monkeypatch):
    # Only this test starts the worker. Keep the normal pool and transaction code.
    tick = notices.delivery_tick
    monkeypatch.setattr(notices, "delivery_tick", lambda: 0)
    return tick


def delivery(client, aggregation, action):
    ids, me, _, _, _ = ready(client, items(client, aggregation)[:2])
    path = GROUP + "/" + str(detail(client, ids[0])["request_id"])
    with db() as c:
        seed = Path("database/seeds/physical-request-notification-producers.sql")
        c.execute(seed.read_text(), prepare=False)
        c.execute("SELECT set_config('app.user_id','1',true)")
        configure(c, 1, "Archive", "physical-request")
    ok(client.post(path + "/handling", json=body(client, ids, "dispatch")))
    fields = {}
    if action == "non_receipt":
        ok(client.post(path + "/handling", json=body(client, ids, "handover", recipient_id=me)))
        fields["reason"] = "Neither folder arrived"
    login(client, "phase7@test.invalid")
    return path + "/recipient", body(client, ids, action, **fields), me


@pytest.mark.parametrize("action", ["acknowledge", "non_receipt"])
@pytest.mark.parametrize("order", ["serial", "worker_first", "recipient_first"])
def test_receipt_and_notice_delivery(client, aggregation, monkeypatch, worker_tick, action, order):
    path, payload, me = delivery(client, aggregation, action)
    ids = [row["id"] for row in payload["lines"]]

    checked = groups.checked
    batches = []
    deliver = notices.deliver_pending

    def record_batch(c):
        batches.append(c.execute("SELECT txid_current() AS id").fetchone()["id"])
        return deliver(c)

    def tick():
        try:
            processed = worker_tick()
        except Error as error:
            pytest.fail(f"Notification worker failed with SQLSTATE {error.sqlstate}: {error}")
        if order == "recipient_first":
            assert processed == 0 and len(batches) == 1
        else:
            assert processed >= 4 and len(batches) == processed + 1
        assert len(set(batches)) == len(batches)

    def interleave(c, key, lines, lock=False):
        if lock and order == "worker_first" and not batches:
            # The command has a snapshot. The worker can still get the item locks.
            tick()
        selected = checked(c, key, lines, lock)
        if lock and order == "recipient_first" and not batches:
            # The worker must leave these items for the recipient.
            tick()
        return selected

    monkeypatch.setattr(notices, "deliver_pending", record_batch)
    monkeypatch.setattr(groups, "checked", interleave)
    # PostgreSQL can serialize the overlap without cancelling the recipient.
    attempt = transactions._attempt
    conflicts = []

    def record_attempt(*args):
        try:
            return attempt(*args)
        except transactions.CONFLICTS as error:
            conflicts.append(error.sqlstate)
            raise

    monkeypatch.setattr(transactions, "_attempt", record_attempt)
    delays = []
    monkeypatch.setattr(transactions, "sleep", delays.append)
    if order == "serial":
        tick()
    result = ok(client.post(path, json=payload))
    assert batches and len(conflicts) <= int(order == "worker_first")
    assert delays == [0.025] * len(conflicts)
    retries = len(conflicts)
    assert ok(client.post(path, json=payload)) == result
    stale = client.post(path, json=dict(payload, command_id=str(uuid4())))
    assert stale.status_code == 412 and stale.json()["detail"]["code"] == "request_changed"
    assert len(delays) == len(conflicts) == retries
    for row in payload["lines"]:
        item = detail(client, row["id"])
        assert item["version"] == row["version"] + 1
        assert item["state"] == ("on_loan" if action == "acknowledge" else "delivery_disputed")
    if order == "recipient_first":
        # Later cycles can send valid notices. The response cancelled obsolete ones.
        assert worker_tick() > 0
        with db() as c:
            assert not c.execute(
                """SELECT 1 FROM physical_request_notices
                   WHERE line_id=ANY(%s) AND kind LIKE 'ack_%%'""", (ids,)
            ).fetchone()
    with db() as c:
        assert c.execute(
            "SELECT count(*) n FROM space_command_receipts WHERE command_id=%s",
            (payload["command_id"],),
        ).fetchone()["n"] == 1
        events = c.execute(
            """SELECT actor_user_id,after_state->>'physical_request_line_id' AS line
               FROM event_history WHERE entity_type='aggregation' AND operation=%s
               AND (after_state->>'physical_request_line_id')::bigint=ANY(%s)""",
            ("PHYSICAL_REQUEST_" + action.upper(), ids),
        ).fetchall()
        assert sorted((int(e["line"]), e["actor_user_id"]) for e in events) == sorted((i, me) for i in ids)
        assert not c.execute(
            """SELECT 1 FROM physical_request_notices WHERE line_id=ANY(%s)
               GROUP BY line_id,version,kind,user_id,occurrence HAVING count(*)>1""", (ids,)
        ).fetchone()


@pytest.mark.parametrize("error", [SerializationFailure, DeadlockDetected])
@pytest.mark.usefixtures("worker_tick")
def test_finalization_conflict_rolls_back_all_items(client, aggregation, monkeypatch, error):
    path, payload, _ = delivery(client, aggregation, "non_receipt")
    real = transactions.consistent_transaction
    delays = []
    attempts = []

    @contextmanager
    def conflict():
        with real() as c:
            attempts.append(c.execute("SELECT txid_current() AS id").fetchone()["id"])
            yield c
            raise error("Test conflict at transaction end")

    monkeypatch.setattr(transactions, "consistent_transaction", conflict)
    monkeypatch.setattr(transactions, "sleep", delays.append)
    response = client.post(path, json=payload)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "request_busy"
    assert len(set(attempts)) == len(attempts) == 4
    assert delays == [0.025, 0.050, 0.100]
    for line in payload["lines"]:
        row = detail(client, line["id"])
        assert row["version"] == line["version"] and row["state"] == "awaiting_acknowledgement"
    with db() as c:
        assert not c.execute(
            "SELECT 1 FROM space_command_receipts WHERE command_id=%s", (payload["command_id"],)
        ).fetchone()
        assert not c.execute("SELECT 1 FROM physical_notice_events WHERE kind='non_receipt'").fetchone()
        assert not c.execute("SELECT 1 FROM physical_request_notices WHERE kind='non_receipt'").fetchone()
    monkeypatch.setattr(transactions, "consistent_transaction", real)
    ok(client.post(path, json=payload))
    login(client, "second@test.invalid")
    assert client.post(path, json=payload).status_code == 403
    assert len(delays) == 3


def test_worker_retries_only_the_failed_batch(monkeypatch, worker_tick):
    actions = []
    delays = []

    def batch(operation, limit):
        actions.append(operation)
        assert limit == (1 if operation in (notices.prepare_pending, notices.deliver_pending) else 5)
        if operation is notices.deliver_pending and actions.count(operation) == 2:
            raise SerializationFailure("Test rollback of the second batch")
        return limit if operation is notices.deliver_pending else 0

    monkeypatch.setattr(notices, "_batch", batch)
    monkeypatch.setattr(transactions, "sleep", delays.append)
    assert worker_tick() == 50
    assert actions == [notices._schedule_alarms, notices._schedule_reviews, notices.prepare_pending] + [notices.deliver_pending] * 51
    assert delays == [0.025]
