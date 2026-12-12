"""Make published terminal shelves for tests that already select a test actor."""
from uuid import uuid4


def shelves(c,*codes,role=1):
    suffix=uuid4().hex[:9].upper()
    c.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
          SELECT r.profile_id,p.id FROM roles r JOIN privileges p ON p.code IN
          ('aggregation.location.change','spaces.administer','spaces.view') WHERE r.id=%s
          ON CONFLICT DO NOTHING""",(role,))
    if c.execute("SELECT 1 FROM information_schema.columns WHERE table_name='space_hierarchies' AND column_name='code'").fetchone():
        h=c.execute("INSERT INTO space_hierarchies(code,name,levels) VALUES (%s,'Test archive',ARRAY['site','shelf']) RETURNING id",("H"+suffix,)).fetchone()["id"]
    else:
        h=c.execute("INSERT INTO space_hierarchies(levels) VALUES (ARRAY['site','shelf']) RETURNING id").fetchone()["id"]
    security=c.execute("SELECT id FROM security_levels ORDER BY level_number DESC LIMIT 1").fetchone()["id"]
    sid=c.execute("""INSERT INTO spaces(hierarchy_id,space_type,code,name,security_level_id,storage_order)
             VALUES(%s,'site',%s,'Test Site',%s,1) RETURNING id""",(h,'ST'+suffix,security)).fetchone()["id"]
    c.execute("INSERT INTO space_sites(id,address,telephone,contact_user_id,box_usage) VALUES(%s,'Test','123',1,'optional')",(sid,))
    c.execute("""INSERT INTO space_site_grants(site_id,role_id,permission_code)
        SELECT %s,%s,p FROM unnest(ARRAY['spaces.administer','spaces.view','aggregation.location.change']) p""",(sid,role))
    ids=[]
    for index,code in enumerate(codes,1):
        ids.append(c.execute("""INSERT INTO spaces(parent_id,hierarchy_id,space_type,code,name,security_level_id,storage_order)
                 VALUES(%s,%s,'shelf',%s,%s,%s,%s) RETURNING id""",(sid,h,code,code,security,index)).fetchone()["id"])
    c.execute("UPDATE space_sites SET publication='published',published_at=now(),published_by=1 WHERE id=%s",(sid,))
    return [(i,c.execute("SELECT space_full_address(%s) AS address",(i,)).fetchone()["address"]) for i in ids]


def legacy_site(levels, role, *, code=None, hierarchy_id=None):
    """Create a Site on the schema used by a populated upgrade test."""
    import os
    import psycopg
    from psycopg.rows import dict_row
    from ..physical_spaces import SiteCreate, insert_site
    from .test_physical_space_foundation import site_payload

    body = site_payload(role)
    body.update(levels=levels)
    if code:
        body["code"] = code
    with psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row) as c:
        if hierarchy_id is None:
            hierarchy_id = c.execute(
                "INSERT INTO space_hierarchies(code,name,levels) VALUES (%s,%s,%s) RETURNING id",
                ("H"+body["code"],body["name"],levels)).fetchone()["id"]
        profile_id = c.execute("SELECT profile_id FROM roles WHERE id=%s",(role,)).fetchone()["profile_id"]
        sid = insert_site(c,SiteCreate(**body).model_dump(),hierarchy_id,profile_id)
    return dict(id=sid, hierarchy_id=hierarchy_id, version=1)
