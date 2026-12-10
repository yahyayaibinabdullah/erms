"""Keep an existing scanner label and placement when the database gains requests."""

from pathlib import Path

import pytest

from .test_physical_requests import BASE, db, ok, prepare, submit
from .test_physical_scanning import label


def test_upgrade_from_populated_phase_five(client, aggregation):
    with db() as conn:
        if conn.execute("SELECT to_regclass('physical_requests') AS table").fetchone()[
            "table"
        ]:
            pytest.skip("Run with the Phase 5 baseline and defer migration 141.")
    item = aggregation["id"]
    me, worker, _, _ = prepare(client, [item])
    before = label(client, "aggregation", item)
    path = f"/api/v1/aggregations/{item}"
    position = ok(client.get(path))
    migration = (
        Path(__file__).resolve().parents[4]
        / "database/migrations/141_physical_requests.sql"
    )
    with db() as conn:
        conn.execute(migration.read_text(), prepare=False)
    assert label(client, "aggregation", item)["payload"] == before["payload"]
    after = ok(client.get(path))
    assert (
        after["assigned_space_id"]
        == position["assigned_space_id"]
        == after["current_space_id"]
    )
    key = ok(submit(client, [item], me))["line_ids"][0]
    # This request exists before the loan migration.
    from ..physical_requests import update_line

    with db() as conn:
        conn.execute("SELECT set_config('app.user_id',%s,true)", (str(worker),))
        update_line(
            conn,
            {"id": key},
            "review",
            "Check availability",
            state="under_review",
            manager_id=worker,
        )
        term = conn.execute(
            "SELECT ends_at+interval '4 days' AS deadline FROM physical_request_lines WHERE id=%s",
            (key,),
        ).fetchone()
        update_line(
            conn,
            {"id": key},
            "approve",
            "Approve the item",
            state="approved",
            approved_days=4,
            allocation_end=term["deadline"],
            approver_id=worker,
            self_approval=False,
        )
    with db() as conn:
        conn.execute(
            (migration.parent / "142_physical_loans.sql").read_text(), prepare=False
        )
    saved = ok(client.get(f"{BASE}/lines/{key}"))
    assert (
        saved["state"] == "approved"
        and saved["due_at"] is None
        and saved["approved_days"] == 4
    )
    assert saved["home_id"] == position["assigned_space_id"]
    assert label(client, "aggregation", item)["payload"] == before["payload"]
