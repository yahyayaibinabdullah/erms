"""Upgrade an occupied Phase 3 slot without changing its box or its memberships."""
import os
from pathlib import Path

import psycopg
import pytest

from .test_physical_bulk import BASE, key, ok
from .test_physical_placement import register, _set_aggregation_acl

MIGRATION=Path(__file__).resolve().parents[4]/"database/migrations/139_physical_bulk_assignment.sql"


def test_upgrade_an_occupied_slot(client,aggregation):
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        if c.execute("SELECT 1 FROM schema_migrations WHERE version='139_physical_bulk_assignment'").fetchone() or c.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name='physical_boxes' AND column_name='replaced_by_id'").fetchone():
            pytest.skip("Run on the disposable Phase 3 database.")
    from .physical_storage_fixture import legacy_site
    from .test_physical_space_foundation import manager
    role = manager(client)
    site = legacy_site(["site","slot"], role)
    child=client.post(f"{BASE}/nodes/{site['id']}/children",headers={"If-Match":str(site["version"])},
        json=dict(code="SL01",name="Slot",storage_order=1,security_level_id=1))
    assert child.status_code==201,child.text
    slot=child.json()["id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        version=c.execute("SELECT version FROM spaces WHERE id=%s",(site["id"],)).fetchone()[0]
    ok(client.post(f"{BASE}/sites/{site['id']}/publish",headers={"If-Match":str(version)}))
    _set_aggregation_acl(aggregation["id"],role,{"aggregation.view","aggregation.location.change"})
    old=register(client,site)
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("SELECT set_config('app.user_id',(SELECT user_id::text FROM user_role_assignments WHERE role_id=%s LIMIT 1),true),set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Populate the Phase 3 slot',true)",(role,))
        c.execute("UPDATE physical_boxes SET current_space_id=%s,assigned_space_id=%s WHERE id=%s",(slot,slot,old["id"]))
        c.execute("UPDATE aggregations SET current_space_id=%s,assigned_space_id=%s,current_box_id=%s,assigned_box_id=%s WHERE id=%s",
                  (slot,slot,old["id"],old["id"],aggregation["id"]))
    with psycopg.connect(os.environ["DATABASE_URL"],autocommit=True) as c:
        stmt="SELECT id,code,scan_id,version,current_space_id,assigned_space_id FROM physical_boxes WHERE id=%s"
        before=c.execute(stmt,(old["id"],)).fetchone()
        c.execute(MIGRATION.read_text(),prepare=False)
        assert before==c.execute(stmt,(old["id"],)).fetchone()
        assert c.execute("SELECT current_box_id,assigned_box_id FROM aggregations WHERE id=%s",(aggregation["id"],)).fetchone()==(old["id"],old["id"])
    new=register(client,site)
    body={"replacement_id":new["id"],"reason":"Replace this box after the upgrade"}
    path=f"{BASE}/boxes/{old['id']}"
    body["review_token"]=ok(client.post(path+"/replacement-preview",json=body))["review_token"]
    ok(client.post(path+"/replace",json=body,headers=key()))
    assert ok(client.get(path))["replacement"]["code"]==new["code"]
