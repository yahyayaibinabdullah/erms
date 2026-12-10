"""Check the location review report against the database before the column upgrade."""
import os
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from .test_code_generator_database import actor, generator
from .test_physical_space_foundation import BASE, site_payload
from .test_space_setup import setup_site


REVIEW = Path(__file__).resolve().parents[4] / "database/corrections/physical_location_upgrade_review.sql"


def read_reports():
    reports = []
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row) as db:
        cursor = db.execute(REVIEW.read_text(), prepare=False)
        while True:
            if cursor.description:
                reports.append(cursor.fetchall())
            if not cursor.nextset():
                break
    return reports


def test_location_review_keeps_original_values_and_finds_generator_inputs(client):
    with psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row) as db:
        if not db.execute("SELECT 1 FROM information_schema.columns WHERE table_name='aggregations' AND column_name='current_location'").fetchone():
            pytest.skip("Run this check on the database upgraded through migration 137.")
        actor(db, reason="Create an earlier physical item")
        aggregation=db.execute("""INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,medium)
                            VALUES('AGG-001','Earlier physical unit',1,1,'physical') RETURNING id""").fetchone()
    assert read_reports() == [[{"current_values":0,"assigned_values":0}],[],[]]
    site, role = setup_site(client, ["site", "shelf"])
    other = site_payload(role)
    other.pop("hierarchy")
    other.update(hierarchy_id=site["hierarchy_id"],code="ST02")
    second = client.post(BASE+"/sites", json=other).json()
    shelves = []
    for parent in (site,second):
        response = client.post(f"{BASE}/nodes/{parent['id']}/children",headers={"If-Match":"1"},
                               json={"code":"SH01","name":"Shelf","storage_order":1,"security_level_id":1})
        assert response.status_code == 201, response.text
        shelves.append(response.json())
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as db:
        actor(db, reason="Prepare earlier location values for the upgrade test")
        db.execute("SELECT set_config('app.location_change_authorized','authorized',true)")
        db.execute("""UPDATE aggregations SET assigned_location=%s,current_location='SH01' WHERE id=%s""",
                   (shelves[0]["full_address"], aggregation["id"]))
        db.execute("""INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,
                       medium,security_level_id,current_location)
                       SELECT 'AGG-002','Digital example',classification_id,owning_org_unit_id,
                              'digital',security_level_id,'Former store' FROM aggregations WHERE id=%s""",
                   (aggregation["id"],))
        used = generator(db,kind="aggregation",primary_field="title",enabled=False,
                         pattern="{PRIMARY.CURRENT_LOCATION}/{SERIAL}")
        generator(db,kind="aggregation",primary_field="description",enabled=False,
                  pattern="{{PRIMARY.ASSIGNED_LOCATION}}/{SERIAL}")
    counts, patterns, rows = read_reports()
    assert counts == [{"current_values":2,"assigned_values":1}]
    assert [(p["id"],p["location_inputs"]) for p in patterns] == [(used["id"],["PRIMARY.CURRENT_LOCATION"])]
    match, ambiguous, unmatched = rows
    assert (match["field_name"],match["original_value"],match["candidate_space_id"]) == (
        "assigned_location", shelves[0]["full_address"], shelves[0]["id"])
    assert match["candidate_site_status"] == "draft" and match["aggregation_within_candidate_ceiling"]
    assert ambiguous["candidate_count"] == 2 and ambiguous["candidate_space_id"] is None
    assert ambiguous["original_value"] == "SH01" and ambiguous["locations_differ"]
    assert unmatched["medium"] == "digital" and unmatched["original_value"] == "Former store"
    assert unmatched["candidate_count"] == 0 and unmatched["candidate_space_id"] is None
    assert unmatched["aggregation_within_candidate_ceiling"] is None
    assert read_reports() == [counts,patterns,rows]

    upgrade=(REVIEW.parents[1]/"migrations/138_physical_aggregation_locations.sql").read_text()
    with psycopg.connect(os.environ["DATABASE_URL"],autocommit=True,row_factory=dict_row) as db:
        with pytest.raises(psycopg.errors.RaiseException,match="Review every existing location"):
            db.execute(upgrade,prepare=False)
        db.execute("ROLLBACK")
        assert read_reports()==[counts,patterns,rows]
        db.execute((REVIEW.parent/"physical_location_reviewed_mapping.sql").read_text(),prepare=False)
        db.execute("UPDATE space_sites SET publication='published',published_by=1,published_at=now()")
        for row,destination in zip(rows,(shelves[0]["id"],shelves[1]["id"],None),strict=True):
            db.execute("""INSERT INTO physical_location_upgrade_map
                 (aggregation_id,field_name,original_value,space_id,reviewed_by,review_note)
                 VALUES(%s,%s,%s,%s,1,'Reviewed against the physical item')""",
                 (row["aggregation_id"],row["field_name"],row["original_value"],destination))
        db.execute(upgrade,prepare=False)
        assert db.execute("SELECT aggregation_effective_current_location(%s) AS address",(aggregation["id"],)).fetchone()["address"] is None
        db.execute("SELECT set_config('app.user_id',(SELECT user_id::text FROM user_role_assignments WHERE role_id=%s LIMIT 1),false)",(role,))
        resolved=db.execute("""SELECT current_space_id,assigned_space_id,aggregation_effective_current_location(id) AS current
                  FROM aggregations WHERE id=%s""",(aggregation["id"],)).fetchone()
        assert resolved==dict(current_space_id=shelves[1]["id"],assigned_space_id=shelves[0]["id"],current=shelves[1]["full_address"])
        assert db.execute("SELECT count(*) AS n FROM physical_location_upgrade_map").fetchone()["n"]==3
        assert not db.execute("SELECT FROM information_schema.columns WHERE table_name='aggregations' AND column_name='assigned_location'").fetchall()
