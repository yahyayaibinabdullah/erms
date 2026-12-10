"""Make published terminal shelves for tests that already select a test actor."""
from uuid import uuid4


def shelves(c,*codes,role=1):
    suffix=uuid4().hex[:9].upper()
    c.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
          SELECT r.profile_id,p.id FROM roles r JOIN privileges p ON p.code IN
          ('aggregation.location.change','spaces.administer','spaces.view') WHERE r.id=%s
          ON CONFLICT DO NOTHING""",(role,))
    h=c.execute("INSERT INTO space_hierarchies(code,name,levels) VALUES (%s,'Test archive',ARRAY['site','shelf']) RETURNING id",("H"+suffix,)).fetchone()["id"]
    security=c.execute("SELECT id FROM security_levels ORDER BY level_number DESC LIMIT 1").fetchone()["id"]
    sid=c.execute("""INSERT INTO spaces(hierarchy_id,space_type,code,name,security_level_id,storage_order)
             VALUES(%s,'site','ST01','Test Site',%s,1) RETURNING id""",(h,security)).fetchone()["id"]
    c.execute("INSERT INTO space_sites(id,address,telephone,contact_user_id,box_usage) VALUES(%s,'Test','123',1,'optional')",(sid,))
    c.execute("""INSERT INTO space_site_grants(site_id,role_id,permission_code)
        SELECT %s,%s,p FROM unnest(ARRAY['spaces.administer','spaces.view','aggregation.location.change']) p""",(sid,role))
    ids=[]
    for index,code in enumerate(codes,1):
        ids.append(c.execute("""INSERT INTO spaces(parent_id,hierarchy_id,space_type,code,name,security_level_id,storage_order)
                 VALUES(%s,%s,'shelf',%s,%s,%s,%s) RETURNING id""",(sid,h,code,code,security,index)).fetchone()["id"])
    c.execute("UPDATE space_sites SET publication='published',published_at=now(),published_by=1 WHERE id=%s",(sid,))
    return [(i,c.execute("SELECT space_full_address(%s) AS address",(i,)).fetchone()["address"]) for i in ids]
