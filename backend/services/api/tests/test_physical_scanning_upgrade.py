"""Upgrade a populated Phase 4 database and print its existing box identifier."""
import os
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
import pytest

from .physical_storage_fixture import shelves
from .test_physical_scanning import label

MIGRATION=Path(__file__).resolve().parents[4]/"database/migrations/140_physical_scanning.sql"


def test_upgrade_occupied_box(client,aggregation):
    with psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row) as db:
        if db.execute("SELECT to_regclass('public.physical_scan_sessions') AS scans").fetchone()["scans"]:
            pytest.skip("Use the populated Phase 4 upgrade fixture.")
        db.execute("SELECT set_config('app.user_id','1',true)")
        (shelf,_),=shelves(db,"Shelf")
        site=db.execute("SELECT site_id FROM spaces WHERE id=%s",(shelf,)).fetchone()["site_id"]
        box=db.execute("INSERT INTO physical_boxes(site_id) VALUES(%s) RETURNING id,scan_id,code",(site,)).fetchone()
        db.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Place upgrade fixture',true)")
        db.execute("UPDATE physical_boxes SET current_space_id=%s,assigned_space_id=%s WHERE id=%s",(shelf,shelf,box["id"]))
        db.execute("UPDATE aggregations SET current_space_id=%s,assigned_space_id=%s,current_box_id=%s,assigned_box_id=%s WHERE id=%s",
            (shelf,shelf,box["id"],box["id"],aggregation["id"]))
        before=db.execute("SELECT * FROM physical_boxes WHERE id=%s",(box["id"],)).fetchone()
        db.commit()
        db.execute(MIGRATION.read_text(),prepare=False)
        assert before==db.execute("SELECT * FROM physical_boxes WHERE id=%s",(box["id"],)).fetchone()
        assert db.execute("SELECT current_box_id,assigned_box_id FROM aggregations WHERE id=%s",(aggregation["id"],)).fetchone()==dict(current_box_id=box["id"],assigned_box_id=box["id"])
    output=label(client,"box",box["id"])
    assert UUID(hex=output["payload"].split("-")[-1])==box["scan_id"] and output["code"]==box["code"]
