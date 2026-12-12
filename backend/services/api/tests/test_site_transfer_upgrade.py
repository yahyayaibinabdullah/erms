"""Upgrade an existing Site without changing its labels, settings, or grants."""

from pathlib import Path

import pytest

from .test_site_transfer import BASE, db, export, ok


def test_existing_site(client):
    folder = Path(__file__).resolve().parents[4] / "database/migrations"
    with db() as c:
        if c.execute(
            """SELECT 1 FROM information_schema.columns WHERE table_name='spaces'
                    AND column_name='translations'"""
        ).fetchone():
            pytest.skip("Run this test with migration 143 deferred.")
        for step in ("141_physical_requests", "142_physical_loans"):
            if not c.execute(
                "SELECT 1 FROM schema_migrations WHERE version=%s", (step,)
            ).fetchone():
                c.execute((folder / (step + ".sql")).read_text(), prepare=False)
    from .physical_storage_fixture import legacy_site
    from .test_physical_space_foundation import manager
    role = manager(client)
    site = legacy_site(["site", "room"], role)
    sid = site["id"]
    with db() as c:

        def snapshot():
            return (
                c.execute(
                    "SELECT id,scan_id,version FROM spaces WHERE id=%s", (sid,)
                ).fetchone(),
                c.execute("SELECT * FROM space_sites WHERE id=%s", (sid,)).fetchone(),
                c.execute(
                    "SELECT * FROM space_site_grants WHERE site_id=%s ORDER BY id",
                    (sid,),
                ).fetchall(),
            )

        before = snapshot()
        c.execute(
            (folder / "143_site_definition_transfer.sql").read_text(), prepare=False
        )
        assert snapshot() == before
    data = ok(export(client, sid))
    assert data["spaces"][0]["translations"] is None
    assert data["levels"] == ["site", "room"]
    assert ok(client.get(f"{BASE}/nodes/{sid}"))["publication"] == "draft"
