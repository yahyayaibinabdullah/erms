"""Check a populated upgrade from shared hierarchies to Site levels."""
import os
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

MIGRATION = Path(__file__).resolve().parents[4] / "database/migrations/146_site_owned_levels.sql"


def test_separate_existing_sites(client):
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row) as c:
        if not c.execute("SELECT 1 FROM information_schema.columns WHERE table_name='space_hierarchies' AND column_name='code'").fetchone():
            pytest.skip("Run this test on the schema before migration 146.")
        def hierarchy(code):
            return c.execute("""INSERT INTO space_hierarchies(code,name,levels,deactivated,deactivation_reason)
                VALUES (%s,%s,ARRAY['site','shelf'],true,'Roof repair') RETURNING id""",(code,code)).fetchone()["id"]
        def site(code,h):
            with c.transaction():
                s = c.execute("""INSERT INTO spaces(hierarchy_id,space_type,code,name,storage_order,security_level_id)
                    VALUES (%s,'site',%s,%s,1,1) RETURNING id""",(h,code,code)).fetchone()["id"]
                c.execute("""INSERT INTO space_sites(id,address,telephone,contact_user_id,box_usage)
                    VALUES (%s,'Archive','123',1,'optional')""",(s,))
                c.execute("INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES (%s,1,'spaces.administer')",(s,))
                shelf = c.execute("""INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
                    VALUES (%s,%s,'shelf','SH01','Shelf',1,1) RETURNING id,scan_id""",(h,s)).fetchone()
            return s,shelf
        h = hierarchy("EAST")
        first,_ = site("ONE",h)
        second,shelf = site("TWO",h)
        collision,_ = site("one",hierarchy("WEST"))
        with pytest.raises(psycopg.errors.RaiseException,match="Duplicate Site codes: one"):
            c.execute(MIGRATION.read_text(),prepare=False)
        c.execute("ROLLBACK")
        assert c.execute("SELECT count(*) AS n FROM spaces WHERE hierarchy_id=%s AND space_type='site'",(h,)).fetchone()["n"]==2
        c.execute("UPDATE spaces SET code='THREE' WHERE id=%s",(collision,))
        c.execute(MIGRATION.read_text(),prepare=False)
        assert c.execute("""SELECT count(DISTINCT hierarchy_id) AS n FROM spaces WHERE space_type='site'""").fetchone()["n"]==3
        after=c.execute("""SELECT s.hierarchy_id,s.scan_id,space_full_address(s.id) AS address,root.hierarchy_id AS owner,
                root.deactivated, root.deactivation_reason FROM spaces s JOIN spaces root ON root.id=s.site_id WHERE s.id=%s""",(shelf["id"],)).fetchone()
        assert after["scan_id"]==shelf["scan_id"] and after["hierarchy_id"]==after["owner"]!=h
        assert after["address"]=="TWO/SH01" and after["deactivated"] and after["deactivation_reason"]=="Roof repair"
        assert c.execute("""SELECT after_state->>'full_address' AS address FROM event_history WHERE
                entity_type='space' AND entity_id=%s AND operation='CREATE'""",(shelf["id"],)).fetchone()["address"]=="EAST/TWO/SH01"
        c.execute("UPDATE space_hierarchies SET levels=ARRAY['site','shelf','slot'] WHERE id=%s",(after["owner"],))
        assert c.execute("SELECT h.levels FROM spaces s JOIN space_hierarchies h ON h.id=s.hierarchy_id WHERE s.id=%s",(first,)).fetchone()["levels"]==["site","shelf"]
        with pytest.raises(psycopg.errors.UniqueViolation):
            site("FOUR",h)
