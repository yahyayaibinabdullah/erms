"""Measure authorized space tree pages on the disposable search fixture."""
import json
from math import ceil
from statistics import median
from time import perf_counter
from uuid import uuid4
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from tools.physical_space_measurements import explain, maintenance, timed_request


def seed(connection):
    # The shared fixture gives both users ALL_PRIVS. The denied user in these tests
    # needs a role without the global Spaces privileges.
    restricted = connection.execute("""INSERT INTO profiles(code,name)
        VALUES ('SPACE-TEST-NONE','No Spaces privileges') RETURNING id""").fetchone()["id"]
    connection.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
        SELECT %s,pp.privilege_id FROM roles r JOIN profile_privileges pp ON pp.profile_id=r.profile_id
        JOIN privileges p ON p.id=pp.privilege_id WHERE r.code='DENIED'
        AND p.code NOT IN ('spaces.view','spaces.administer','physical_requests.create','physical_requests.manage',
            'physical_requests.approve','physical_requests.fulfil','physical_requests.view_all')""",(restricted,))
    connection.execute("UPDATE roles SET profile_id=%s WHERE code='DENIED'",(restricted,))
    manager = connection.execute("""INSERT INTO roles(code,name,org_unit_id,profile_id,security_level_id)
        SELECT 'SPACE-BENCH','Site manager',r.org_unit_id,p.id,r.security_level_id FROM roles r
        CROSS JOIN profiles p WHERE r.code='PERF' AND p.code='SPACE_MANAGER' RETURNING id""").fetchone()["id"]
    reader = connection.execute("SELECT id FROM users WHERE email='reader@performance.invalid'").fetchone()["id"]
    connection.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES (%s,%s)",(reader,manager))
    connection.execute("""INSERT INTO users(name,email) SELECT 'Archive contact '||n,
        'contact'||n||'@space-performance.invalid' FROM generate_series(1,110) n""")
    sites = connection.execute("""WITH definitions AS (
        INSERT INTO space_hierarchies(levels) SELECT
            CASE WHEN n=105 THEN ARRAY['site','room','slot'] ELSE ARRAY['site','room','shelf'] END
            FROM generate_series(1,105) n RETURNING id
    ), numbered AS (SELECT id,row_number() OVER (ORDER BY id) AS n FROM definitions)
        INSERT INTO spaces(hierarchy_id,space_type,code,name,storage_order,security_level_id)
        SELECT id,'site','ST'||n,'Site '||n,n,1 FROM numbered ORDER BY n RETURNING id,hierarchy_id""").fetchall()
    ids=[s["id"] for s in sites]
    connection.execute("""UPDATE spaces SET translations='{"en":{"name":"Central warehouse"}}'::jsonb
                          WHERE id=%s""",(ids[0],))
    connection.execute("""INSERT INTO space_sites(id,address,telephone,contact_user_id,box_usage)
        SELECT id,'Archive road','1234',%s,CASE WHEN id=%s THEN 'required' ELSE 'optional' END
        FROM unnest(%s::bigint[]) id""",(reader,ids[-1],ids))
    connection.execute("""INSERT INTO space_site_grants(site_id,role_id,permission_code)
        SELECT id,%s,p.code FROM unnest(%s::bigint[]) id CROSS JOIN space_site_permissions p""",(manager,ids))
    connection.execute("""INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
        SELECT site.hierarchy_id,site.id,'room','RM'||n,'Room '||n,n,1 FROM spaces site
        CROSS JOIN generate_series(1,100) n WHERE site.id=ANY(%s)""",(ids,))
    connection.execute("""INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
        SELECT r.hierarchy_id,r.id,'slot','SL'||n,'Slot '||n,n,1 FROM spaces r CROSS JOIN generate_series(1,49) n
        WHERE r.parent_id=%s AND r.storage_order=1""",(ids[-1],))
    connection.execute("SELECT set_config('app.user_id',%s,true),set_config('app.event_source','seeding',true)",
                       (str(reader),))
    connection.execute("""INSERT INTO physical_boxes(site_id,external_reference) SELECT %s,'Manual-'||n FROM generate_series(1,105) n
        UNION ALL SELECT %s,NULL""",(ids[0],ids[1]))
    connection.execute("""INSERT INTO physical_boxes(registering_role_id) SELECT %s FROM generate_series(1,105)""",(manager,))
    room=connection.execute("SELECT min(id) AS id FROM spaces WHERE parent_id=%s",(ids[0],)).fetchone()["id"]
    shelves=connection.execute("""INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
        SELECT %s,%s,'shelf','SH'||n,'Shelf '||n,n,1 FROM generate_series(1,105) n RETURNING id""",(sites[0]["hierarchy_id"],room)).fetchall()
    connection.execute("UPDATE space_sites SET publication='published',published_at=now(),published_by=%s WHERE id=%s",(reader,ids[0]))
    boxes=connection.execute("INSERT INTO physical_boxes(site_id) SELECT %s FROM generate_series(1,52) RETURNING id",(ids[0],)).fetchall()
    connection.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Place benchmark boxes',true)")
    for box,shelf in zip(boxes,shelves):
        connection.execute("UPDATE physical_boxes SET current_space_id=%s,assigned_space_id=%s WHERE id=%s",
                           (shelf["id"],shelf["id"],box["id"]))
    connection.execute("UPDATE space_sites SET box_limit=60,terminal_limit=80 WHERE id=%s",(ids[0],))
    role=connection.execute("SELECT id FROM roles WHERE code='PERF'").fetchone()["id"]
    connection.execute("SELECT set_config('app.creator_acl_role_id',%s,true)",(str(role),))
    box=boxes[0]["id"]
    shelf=shelves[0]["id"]
    root=200001
    connection.execute("""INSERT INTO aggregations(id,aggregation_number,title,classification_id,owning_org_unit_id,medium,
            security_level_id,current_space_id,assigned_space_id,current_box_id,assigned_box_id)
        SELECT %s,'ARCHIVE-000','Case files',classification_id,owning_org_unit_id,'physical',
            security_level_id,%s,%s,%s,%s FROM aggregations WHERE id=1""",(root,shelf,shelf,box,box))
    connection.execute("""INSERT INTO aggregations(id,aggregation_number,title,parent_aggregation_id,owning_org_unit_id,medium,
            security_level_id,current_space_id,assigned_space_id,current_box_id,assigned_box_id,description)
        SELECT %s+n,'ARCHIVE-'||lpad(n::text,3,'0'),'Case file '||n,%s,a.owning_org_unit_id,'physical',
            a.security_level_id,%s,%s,%s,%s,'Folio example' FROM aggregations a CROSS JOIN generate_series(1,55) n WHERE a.id=%s""",
        (root,root,shelf,shelf,box,box,root))
    connection.execute("DELETE FROM aggregation_acl_grants WHERE aggregation_id=%s",(root,))
    connection.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
        SELECT %s,'role',%s,id FROM permissions WHERE resource_type='aggregation' AND code IN ('aggregation.view','aggregation.location.change','aggregation.physical_request.create','aggregation.physical_request.fulfil')
        ON CONFLICT DO NOTHING""",(root,role))
    connection.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
        SELECT a.id,'role',%s,p.id FROM aggregations a CROSS JOIN permissions p
        WHERE a.id BETWEEN %s AND %s AND p.code IN ('aggregation.view','aggregation.location.change','aggregation.physical_request.create','aggregation.physical_request.fulfil')
        ON CONFLICT DO NOTHING""",(role,root,root+55))
    assert connection.execute("SELECT current_user_can_aggregation_operation(%s,'aggregation.location.change','aggregation.location.change') AS permitted",(root,)).fetchone()["permitted"]
    connection.execute("""INSERT INTO physical_scan_sessions(id,actor_id,site_id,action,mode,subtree,step)
        SELECT gen_random_uuid(),%s,%s,'inventory','move',false,'space' FROM generate_series(1,55)""",(reader,ids[0]))
    connection.execute("""INSERT INTO physical_scan_labels(kind,entity_id,identifier)
        SELECT 'box',id,scan_id FROM physical_boxes WHERE id=%s""", (box,))
    connection.commit()


def exercise(url, output, repeats, *, advance_workers=None, retain_approvers=False):
    from backend.services.api.main import app
    from backend.services.api.schemas import SearchRequest
    from backend.services.api.search import canonicalize_search_request
    from backend.services.api.search_cache import _statement
    from backend.services.api.search_execution import search_sql_execution
    from tools.check_search_performance import PASSWORD
    base="/api/v1/physical-spaces"
    samples=[]
    expectations={}
    plans={}
    statements={}
    with psycopg.connect(url,row_factory=dict_row) as db, TestClient(app) as client:
        sites=[r["id"] for r in db.execute("SELECT id FROM spaces WHERE space_type='site' ORDER BY storage_order,id")]
        rooms=[r["id"] for r in db.execute("SELECT id FROM spaces WHERE parent_id=%s ORDER BY storage_order,id",(sites[0],))]
        assert len(sites)==105 and len(rooms)==100
        def ids(statement, params=None):
            return [row["id"] for row in db.execute(statement,params)]
        options = [
            ("contacts",{"q":"Archive contact"},ids("SELECT id FROM users WHERE name LIKE 'Archive contact %' ORDER BY lower(name),id")),
            ("roles",{"q":"SPACE-BENCH","site_id":sites[0]},ids("SELECT id FROM roles WHERE code='SPACE-BENCH'")),
            ("packing-roles",{},ids("SELECT id FROM roles WHERE code IN ('PERF','SPACE-BENCH') ORDER BY lower(name),id")),
            ("creating-roles",{},ids("SELECT id FROM roles WHERE code IN ('PERF','SPACE-BENCH') ORDER BY lower(name),id")),
            ("security",{},ids("SELECT id FROM security_levels ORDER BY lower(name),id")),
            ("contacts",{"q":"No matching name"},[]),
        ]
        grant_roles = ids("SELECT DISTINCT role_id AS id FROM space_site_grants WHERE site_id=%s ORDER BY id", (sites[0],))
        history_ids = ids("""SELECT id FROM event_history WHERE (entity_type IN ('space','space_site') AND entity_id=%s)
            OR (entity_type='space_site_grant' AND after_state->>'site_id'=%s)
            OR (entity_type='physical_box' AND coalesce(after_state,before_state)->>'site_id'=%s)
            OR (entity_type='space_hierarchy' AND entity_id=(SELECT hierarchy_id FROM spaces WHERE id=%s))
            ORDER BY occurred_at DESC,id DESC""",(sites[0],str(sites[0]),str(sites[0]),sites[0]))
        box_ids = ids("SELECT id FROM physical_boxes WHERE site_id=%s AND current_space_id IS NULL ORDER BY id DESC",(sites[0],))
        staged = ids("SELECT id FROM physical_boxes WHERE site_id IS NULL ORDER BY code,id")
        directory = ids("SELECT id FROM physical_boxes ORDER BY code,id")
        assert len(staged) == len(box_ids) == 105
        shelves=ids("SELECT id FROM spaces WHERE parent_id=%s ORDER BY storage_order,id",(rooms[0],))
        slot_parent=ids("SELECT id FROM spaces WHERE parent_id=%s AND storage_order=1",(sites[-1],))[0]
        slots=ids("SELECT id FROM spaces WHERE parent_id=%s ORDER BY storage_order,id",(slot_parent,))
        assert len(slots) == 49
        placed=ids("SELECT id FROM physical_boxes WHERE current_space_id IS NOT NULL ORDER BY id")
        repeated_rooms = ids("""SELECT id FROM spaces WHERE name='Room 99' ORDER BY space_full_address(id),id""")
        box_scan = db.execute("SELECT 'W1-B-'||replace(scan_id::text,'-','') AS label FROM physical_boxes WHERE id=%s",
                              (placed[0],)).fetchone()["label"]
        holdings=ids("SELECT id FROM physical_boxes WHERE current_space_id IS NOT NULL ORDER BY code,id")
        packed=ids("SELECT id FROM aggregations WHERE current_box_id=%s ORDER BY aggregation_number,id",(placed[0],))
        site_holdings = f"/nodes/{sites[0]}/holdings"
        by_address = ids("""SELECT id FROM physical_boxes WHERE current_space_id IS NOT NULL
                            ORDER BY space_full_address(current_space_id),id""")
        # Only the first placed box has members. The staged boxes have no Site limit.
        empty_limited = sorted(set(directory) - set(staged) - {placed[0]}, reverse=True)
        directory_cases = (
            ("Directory code", {"sort":"code"}, directory),
            ("Directory assigned", {"sort":"assigned"},
             ids("SELECT id FROM physical_boxes ORDER BY space_full_address(assigned_space_id) NULLS LAST,id")),
            ("Directory current", {"sort":"current","descending":True},
             ids("SELECT id FROM physical_boxes ORDER BY space_full_address(current_space_id) DESC NULLS LAST,id DESC")),
            ("Directory capacity", {"sort":"capacity","descending":True},
             [placed[0], *empty_limited, *reversed(staged)]),
        )
        terminal = f"/nodes/{shelves[0]}/holdings"
        terminal_boxes = ids("""SELECT id FROM physical_boxes WHERE current_space_id=%s
                              OR assigned_space_id=%s ORDER BY code,id""", (shelves[0], shelves[0]))
        bulk_cases = (
            ("Bulk space search", {"include_branches":True, "kind":"room"}, rooms),
            ("Bulk space address", {"include_branches":True, "q":"ST1/RM1/SH", "site_code":"ST1"}, shelves),
            ("Bulk space empty", {"include_branches":True, "q":"no such address"}, []),
            ("Bulk browse", {"browse":True, "parent_id":rooms[0]}, shelves),
            ("Bulk Site", {"include_branches":True, "selected_id":sites[0]}, sites[:1]),
        )
        group_cases = (
            ("Immediate boxes", terminal, {"view":"boxes","sort":"code"}, terminal_boxes),
            ("Immediate aggregations", terminal, {"view":"aggregations","sort":"code"}, packed),
            ("Holdings boxes", site_holdings, {"view":"boxes"}, holdings),
            ("Holdings by location", site_holdings, {"view":"boxes","sort":"current"}, by_address),
            ("Holdings totals", site_holdings, {"view":"counts"}, []),
            ("Holdings waiting total", f"/sites/{sites[0]}/boxes", {"view":"counts"}, []),
            ("Holdings empty", f"/nodes/{rooms[1]}/holdings", {"view":"boxes"}, []),
            ("Holdings aggregations", site_holdings,
             {"view":"aggregations","sort":"assigned","descending":True}, list(reversed(packed))),
            ("Holdings waiting", f"/sites/{sites[0]}/boxes", {"view":"waiting","sort":"contents"}, list(reversed(box_ids))),
            ("Holdings members", f"/boxes/{placed[0]}/members", {"locations":True}, packed),
        )
        packing_path = f"/boxes/{staged[-1]}/packing-options"
        classification = db.execute("SELECT classification_id FROM aggregations WHERE id=%s",
                                    (packed[0],)).fetchone()["classification_id"]
        packing_cases = (
            ("Packing all", {}, packed),
            ("Packing title", {"q":"case file"}, packed),
            ("Packing number", {"q":"ARCHIVE-055"}, packed[-1:]),
            ("Packing empty", {"q":"absent-packing"}, []),
            ("Packing roots", {"classification_id":classification}, packed[:1]),
            ("Packing children", {"parent_id":packed[0]}, packed[1:]),
        )
        site = sites[0]
        criteria = dict(site_id=site, destination=True, ceiling_id=1)
        picker_cases = (
            ("Group Sites", "/bulk/filters", {"kind":"site"}, [site]),
            ("Group security", "/bulk/filters", {"kind":"security"}, [1]),
            ("Group empty", "/bulk/spaces", {"site_id":site,"destination":True,"q":"  "}, []),
            ("Group available", "/bulk/spaces", dict(criteria,kind="shelf"), shelves),
            ("Group level", "/bulk/spaces", criteria, [site,rooms[0],*shelves]),
            ("Group source", "/bulk/spaces", dict(criteria,destination=False,kind="room"), rooms),
            ("Group no match", "/bulk/spaces", dict(criteria,ceiling_id=999999), []),
            ("Group address", "/bulk/spaces", dict(criteria,q="RM1/SH105"), shelves[-1:]),
            ("Group box search", "/bulk/units", dict(kind="box",site_id=site,q="BX"), sorted(box_ids+placed)),
            ("Group waiting", "/bulk/units", dict(kind="box",site_id=site,waiting=True), sorted(box_ids)),
            ("Group locations", "/bulk/units", dict(kind="box",site_id=site,branch_id=site), [0,rooms[0]]),
            ("Group shelf", "/bulk/units", dict(kind="box",site_id=site,space_id=shelves[0]), placed[:1]),
            ("Group no query", "/bulk/units", dict(kind="aggregation",site_id=site), []),
            ("Group title", "/bulk/units", dict(kind="aggregation",site_id=site,q="case file"), packed),
            ("Group number", "/bulk/units", dict(kind="aggregation",q="ARCHIVE-055"), packed[-1:]),
            ("Group roots", "/bulk/units", dict(kind="aggregation",site_id=site,classification_id=classification), packed[:1]),
            ("Group children", "/bulk/units", dict(kind="aggregation",site_id=site,parent_id=packed[0]), packed[1:]),
        )
        def page_limit(label, endpoint):
            if label.startswith("Group "):
                return 25 if endpoint == "/bulk/filters" else 6 if label == "Group locations" else 5
            if label.startswith(("Immediate ", "Bulk space ")):
                return 5
            if label == "Bulk Site":
                return 1
            if label == "Bulk browse":
                return 6
            if label.startswith("Location picker"):
                return 6
            if label.startswith(("Child selector", "Packing ")):
                return 4
            if label.startswith("Manual "):
                return 6 if endpoint=="/placement-options" else 4
            if label.startswith(("Holdings ", "Directory ")) and label != "Holdings members":
                return 5
            if label in ("slot grid","shelf grid"):
                return 24
            return 25 if endpoint.startswith("/setup-options/") or endpoint.endswith("-options") else 50
        current_boxes = ids("SELECT id FROM physical_boxes WHERE site_id=%s AND replaced_by_id IS NULL ORDER BY code,id",(sites[0],))
        current_boxes = sorted(current_boxes + staged)
        shelf_boxes = ids("SELECT id FROM physical_boxes WHERE current_space_id=%s ORDER BY code,id",(shelves[0],))
        assert len(shelves)==105 and len(placed)==52 and len(packed)==56
        sessions=[str(x) for x in ids("SELECT id FROM physical_scan_sessions ORDER BY created_at DESC,id")]
        survey=sessions[0]
        db.execute("""INSERT INTO physical_scan_items(session_id,kind,entity_id,expected,expected_space_id,outcome)
            SELECT %s::uuid,'aggregation',id,true,current_space_id,'unscanned' FROM aggregations WHERE id=ANY(%s)
            UNION ALL SELECT %s,'box',id,true,current_space_id,'unscanned' FROM physical_boxes WHERE id=ANY(%s)""",
            (survey,packed,survey,placed))
        db.execute("ANALYZE physical_scan_items")
        db.commit()
        observations={"after_load":maintenance(db)}
        for identity in ("reader","denied"):
            client.cookies.clear()
            login=client.post("/api/v1/auth/login",json={"email":identity+"@performance.invalid","password":PASSWORD})
            assert login.status_code==200,login.text
            client.headers["X-CSRF-Token"]=client.cookies["erms_csrf"]
            for label, endpoint, params, expected, status in (
                ("scan recovery",f"/sites/{sites[0]}/scan-sessions",{},sessions,200 if identity=="reader" else 404),
                ("scan inventory",f"/scan-sessions/{survey}",{},sorted(packed)+sorted(placed),200 if identity=="reader" else 404),
                ("root", "/nodes", {}, sites if identity=="reader" else [], 200),
                ("children", "/nodes", {"parent_id":sites[0]}, rooms, 200 if identity=="reader" else 404),
                ("slot grid", "/nodes", {"parent_id":slot_parent}, slots, 200 if identity=="reader" else 404),
                ("shelf grid", "/nodes", {"parent_id":rooms[0]}, shelves, 200 if identity=="reader" else 404),
                ("last_child", "/nodes", {"parent_id":sites[0],"anchor_id":rooms[-1]}, rooms[50:], 200 if identity=="reader" else 404),
                ("last_root", "/nodes", {"anchor_id":sites[-1]}, sites[100:], 200 if identity=="reader" else 404),
                ("leaf", "/nodes", {"parent_id":rooms[1]}, [], 200 if identity=="reader" else 404),
                *((name, url, params, want if identity=="reader" else [], 200)
                  for name,url,params,want in picker_cases),
                *((name, "/placement-options", params, want if identity=="reader" else [], 200)
                  for name,params,want in bulk_cases),
                ("place search","/placement-options",{"q":"ST1/RM1/SH","kind":"shelf","site_code":"ST1"},shelves if identity=="reader" else [],200),
                ("place browse","/placement-options",{"browse":True,"parent_id":rooms[0]},shelves if identity=="reader" else [],200),
                ("place empty","/placement-options",{"q":"no such address"},[],200),
                ("place selected","/placement-options",{"selected_id":shelves[-1]},shelves[-1:] if identity=="reader" else [],200),
                ("replacement choices","/bulk/box-options",{"unplaced":True},sorted(box_ids+staged) if identity=="reader" else [],200),
                ("all box choices","/bulk/box-options",{},sorted(box_ids+staged+placed) if identity=="reader" else [],200),
                ("empty box search","/bulk/box-options",{"q":"no such box"},[],200),
                ("placed boxes","/box-options",{"side":"assigned","q":"ST1/"},placed if identity=="reader" else [],200),
                ("Manual scan","/box-options",{"side":"assigned","q":box_scan},placed[:1] if identity=="reader" else [],200),
                ("Manual partial","/box-options",{"side":"assigned","q":"bx000"},current_boxes if identity=="reader" else [],200),
                ("Manual reference","/box-options",{"side":"current","q":"anual-"},sorted(box_ids) if identity=="reader" else [],200),
                ("Manual unassigned","/box-options",{"side":"assigned","without_home":True},sorted(staged+box_ids) if identity=="reader" else [],200),
                ("Manual branches","/placement-options",{"include_branches":True,"kind":"room"},rooms if identity=="reader" else [],200),
                ("Manual address","/box-options",{"side":"assigned","q":"RM1/SH"},placed if identity=="reader" else [],200),
                ("Manual no match","/box-options",{"side":"assigned","q":"no-such-box"},[],200),
                ("picker Sites","/placement-options",{"side":"current","browse":True},sites[:1] if identity=="reader" else [],200),
                ("box directory","/boxes",{},directory if identity=="reader" else [],200),
                *((label,"/boxes",params,order if identity=="reader" else [],200)
                  for label,params,order in directory_cases),
                ("box prefix","/boxes",{"q":"BX000"},directory if identity=="reader" else [],200),
                ("Location picker Sites","/nodes",{},sites if identity=="reader" else [],200),
                ("Location picker results","/find",{"q":"Room 99","spaces_only":True},repeated_rooms if identity=="reader" else [],200),
                ("Location picker empty","/find",{"q":"BX000","spaces_only":True},[],200),
                ("finder repeated room names","/find",{"q":"Room 99"},repeated_rooms if identity=="reader" else [],200),
                ("finder boxes","/find",{"q":"BX000"},directory if identity=="reader" else [],200),
                ("finder no match","/find",{"q":"not a storage designation"},[],200),
                ("finder box scan","/find",{"q":box_scan},placed[:1],200 if identity=="reader" else 404),
                ("empty box directory","/boxes",{"q":"unknown"},[],200),
                ("staged box","/box-options",{"side":"current","selected_id":staged[0]},staged[:1] if identity=="reader" else [],200),
                ("registration Sites","/box-registration-options",{},sites[:1] if identity=="reader" else [],200),
                ("registration Site search","/box-registration-options",{"q":"Site 1","security_level_id":1},sites[:1] if identity=="reader" else [],200),
                ("translated registration Site","/box-registration-options",{"q":"Central warehouse"},sites[:1] if identity=="reader" else [],200),
                ("shelves by translated Site","/placement-options",{"q":"Central warehouse"},shelves if identity=="reader" else [],200),
                ("no registration Site match","/box-registration-options",{"q":"no such Site"},[],200),
                ("all current boxes","/box-options",{"side":"current","security_level_id":1},current_boxes if identity=="reader" else [],200),
                ("current boxes at shelf","/box-options",{"side":"current","space_id":shelves[0],"aggregation_id":packed[0]},shelf_boxes if identity=="reader" else [],200 if identity=="reader" else 404),
                ("selected box","/box-options",{"side":"current","selected_id":placed[-1]},placed[-1:] if identity=="reader" else [],200),
                ("Site holdings",f"/nodes/{sites[0]}/holdings",{},packed+holdings,200 if identity=="reader" else 404),
                *((name,path,params,want,200 if identity=="reader" else 404)
                  for name,path,params,want in group_cases),
                ("empty holdings",f"/nodes/{rooms[1]}/holdings",{},[],200 if identity=="reader" else 404),
                ("present boxes",f"/nodes/{rooms[0]}/holdings",{},packed+holdings,200 if identity=="reader" else 404),
                ("members",f"/boxes/{placed[0]}/members",{},packed,200 if identity=="reader" else 404),
                ("Packing receipt", f"/boxes/{placed[0]}/members", {"first": packed[-4:][::-1]},
                 packed[-4:][::-1]+packed[:-4], 200 if identity=="reader" else 404),
                *((label, packing_path, params, ids, 200 if identity=="reader" else 404)
                  for label, params, ids in packing_cases),
                ("accompanying",f"/aggregations/{packed[0]}/accompanying-options",{},packed[1:],200 if identity=="reader" else 404),
                ("Child selector",f"/aggregations/{packed[0]}/accompanying-options",{},packed[1:],200 if identity=="reader" else 404),
                ("Child selector empty",f"/aggregations/{packed[1]}/accompanying-options",{},[],200 if identity=="reader" else 404),
                ("boxes",f"/sites/{sites[0]}/boxes",{},box_ids,200 if identity=="reader" else 404),
                ("history",f"/nodes/{sites[0]}/history",{},history_ids,200 if identity=="reader" else 404),
                *((kind+" "+params.get("q",""), "/setup-options/"+kind,params,expected,
                   200 if identity=="reader" else 403) for kind,params,expected in options),
                ("grant roles", f"/sites/{sites[0]}/grants", {"by_role":True}, grant_roles,200 if identity=="reader" else 404),
                ("grants", f"/sites/{sites[0]}/grants", {}, sorted(("spaces.view","spaces.administer",
                     "aggregation.location.change","physical_requests.manage","physical_requests.approve",
                     "physical_requests.fulfil","physical_requests.view_all")),200 if identity=="reader" else 404),
            ):
                expectations[identity+"/"+label]=expected if status==200 else []
                page_size = page_limit(label, endpoint)
                for page in range(max(1,ceil(len(expected)/page_size)) if status==200 else 1):
                    for repeat in range(repeats):
                        criteria={**params,"limit":page_size,"offset":page*page_size}
                        if label=="place search":
                            response=timed_request(lambda: client.get(base+endpoint,params=criteria),
                                label,repeat,samples,statements,page=page,identity=identity)
                            samples[-1]["params"]=criteria
                        else:
                            started=perf_counter()
                            response=client.get(base+endpoint,params=criteria)
                            elapsed=perf_counter()-started
                            samples.append(dict(identity=identity,query=label,page=page,seconds=elapsed,repeat=repeat))
                        assert response.status_code==status,(identity,label,status,response.status_code,response.text)
                        if label.startswith("Group "):
                            samples[-1]["params"] = criteria
                        if status==200:
                            data=response.json()
                            if label=="Group available":
                                assert all(x["available"]>0 and x["security_level_id"]==1 for x in data["items"])
                                assert all(x["slot_box"] is None for x in data["items"])
                            if label=="Group title":
                                assert all(x["current"]["box_id"]==placed[0] for x in data["items"])
                            key={"grants":"permission_code","grant roles":"role_id"}.get(label,"id")
                            actual = [r[key] for r in data["items"]]
                            wanted = expected[page*page_size:(page+1)*page_size]
                            if label == "scan inventory":
                                # Each page must show the outcome totals for the complete visible inventory.
                                assert data["unscanned"] == len(expected) == 108
                                assert data["found"] == data["elsewhere"] == data["count"] == 0
                            if endpoint.endswith(("/history", "/holdings")):
                                assert data["space"]["id"] == int(endpoint.split("/")[2])
                                assert "occupied" not in data["space"]
                            if label.startswith("Immediate "):
                                assert data["totals"] == {"boxes":len(terminal_boxes), "aggregations":len(packed)}
                                if label == "Immediate aggregations":
                                    assert all(item["current"]["box_id"] == placed[0] for item in data["items"])
                            if label in ("Holdings boxes","Holdings by location","Holdings aggregations","Holdings totals"):
                                assert data["totals"] == {"boxes":52,"aggregations":56}
                                assert all(r["current"]["address"] for r in data["items"])
                            if label == "Holdings empty":
                                assert data["totals"] == {"boxes":0,"aggregations":0}
                            if label in ("Holdings waiting","Holdings waiting total"):
                                assert data["total"] == 105
                                assert all(not r["restricted"] and r["member_count"] == 0 for r in data["items"])
                            if label == "Holdings members":
                                assert data["total"] == 56 and not data["restricted"]
                            if endpoint == "/boxes":
                                assert data["total"] == len(expected)
                                for box in data["items"]:
                                    assert not box["restricted"] and box["reserved"] == 0
                                    assert box["occupied"] == (56 if box["id"] == placed[0] else 0)
                                    assert (box["box_limit"] is None) == (box["id"] in staged)
                                    assert box["current_address"] == box["assigned_address"]
                                    assert bool(box["current_name"]) == (box["id"] in placed)
                                    assert bool(box["external_reference"]) == (box["id"] in box_ids)
                            if label in ("slot grid","shelf grid"):
                                assert data["total"] == len(expected)
                            if label == "slot grid":
                                assert all(r["occupied"] is False and r["reserved"] is False for r in data["items"])
                            if endpoint == "/find" or endpoint.endswith(("/accompanying-options","/packing-options")):
                                assert data["total"] == len(expected)
                            if endpoint == packing_path:
                                assert all(row["current_box_code"] == f"BX{placed[0]:06d}" and not row["present"]
                                           for row in data["items"])
                            assert actual == wanted, (identity, label, page, actual, wanted)
                            assert data["has_more"]==((page+1)*page_size<len(expected)), (identity,label,page,len(expected))
            # Restore a saved condition with the maximum number of selected spaces.
            label = "Location addresses"
            expected = sorted(shelves[:100]) if identity == "reader" else []
            expectations[identity+"/"+label] = expected
            for repeat in range(repeats):
                started = perf_counter()
                response = client.get(base+"/addresses", params={"space_id": shelves[:100]})
                samples.append(dict(identity=identity,query=label,page=0,seconds=perf_counter()-started,
                                    repeat=repeat,params={"space_id":shelves[:100]}))
                assert response.status_code == 200, response.text
                assert [row["id"] for row in response.json()["items"]] == expected
            # The same 56 aggregations have a current space and an assigned home.
            location_conditions = {}
            for side, operator, value in (("current","within",rooms[0]), ("assigned","in",shelves[:100]),
                                          ("current","eq",shelves[0]), ("assigned","not_within",rooms[1])):
                label = f"Location {side} {operator}"
                location_conditions[label] = {"field":f"effective_{side}_location","operator":operator,"value":value}
                expected = sorted(packed) if identity == "reader" else []
                expectations[identity+"/"+label] = expected
                for repeat in range(repeats):
                    payload = {"where":location_conditions[label],"tab_id":str(uuid4()),"limit":25}
                    for page in range(max(1,ceil(len(expected)/25))):
                        payload["offset"] = page*25
                        started = perf_counter()
                        response = client.post("/api/v1/aggregations/advanced-search",json=payload)
                        samples.append(dict(identity=identity,query=label,page=page,seconds=perf_counter()-started,
                                            repeat=repeat,params=payload["where"]))
                        assert response.status_code == 200, response.text
                        data = response.json()
                        assert data["total"] == len(expected), (identity,label,data["total"])
                        assert [r["id"] for r in data["items"]] == expected[page*25:page*25+25]
                        payload["search_id"] = data["search_id"]
            for repeat in range(repeats):
                started=perf_counter()
                response=client.get(f"{base}/nodes/{sites[0]}")
                samples.append(dict(identity=identity,query="Site summary",page=0,seconds=perf_counter()-started,repeat=repeat))
                assert response.status_code == (200 if identity=="reader" else 404)
                if identity=="reader":
                    detail=response.json()
                    assert detail["has_children"] and detail["slot_count"]==0 and detail["terminal_count"]==len(shelves)
                for part in ("properties", "capacity"):
                    started = perf_counter()
                    response = client.get(f"{base}/nodes/{sites[0]}", params={"part": part})
                    samples.append(dict(identity=identity, query="Site " + part, page=0,
                                        seconds=perf_counter()-started, repeat=repeat))
                    assert response.status_code == (200 if identity=="reader" else 404)
                    if identity == "reader":
                        counts = {"slot_count", "terminal_count", "occupied", "reserved", "available", "full"}
                        assert response.json() == {k: v for k, v in detail.items()
                                                   if (k in counts) == (part == "capacity")}
            for repeat in range(repeats):
                started = perf_counter()
                response = client.get(f"{base}/sites/{sites[0]}/boxes/{box_ids[-1]}")
                samples.append(dict(identity=identity,query="Box details",page=0,
                                    seconds=perf_counter()-started,repeat=repeat))
                assert response.status_code == (200 if identity=="reader" else 404)
                if identity=="reader":
                    box = response.json()
                    assert box["id"] == box_ids[-1] and box["registration_address"] == "ST1"
                    assert box["current_space_id"] is None and box["assigned_space_id"] is None
            group={"mode":"relocate","items":[{"kind":"box","id":box_ids[0]}]}
            endpoint=f"{base}/nodes/{sites[0]}/recommendations"
            expected=shelves[len(placed):] if identity=="reader" else []
            expectations[identity+"/recommendations"]=expected
            for page in range(max(1,ceil(len(expected)/10))):
                for repeat in range(repeats):
                    started=perf_counter()
                    response=client.post(endpoint,json=group,params={"limit":10,"offset":page*10})
                    samples.append(dict(identity=identity,query="contiguous recommendations",page=page,repeat=repeat,seconds=perf_counter()-started))
                    assert response.status_code==(200 if identity=="reader" else 404),response.text
                    if identity=="reader":
                        data=response.json()
                        assert [r["targets"] for r in data["items"]]==[[n] for n in expected[page*10:page*10+10]]
                        assert data["has_more"]==((page+1)*10<len(expected))
            packed_group={"mode":"relocate","items":[{"kind":"box","id":k} for k in placed[:40]]}
            for repeat in range(repeats):
                response=timed_request(lambda: client.post(endpoint,json=packed_group,params={"limit":10}),
                                       "recommend 40 boxes with 56 members",repeat,samples,statements,identity=identity)
                assert response.status_code==(200 if identity=="reader" else 404),response.text
                if identity=="reader":
                    result=response.json()
                    assert [r["targets"] for r in result["items"]]==[[space]*40 for space in expected[:10]]
            expectations[identity+"/packed recommendations"]={"box_ids":placed[:40] if identity=="reader" else [],"starts":expected}
            for branch,criteria,status,count in (
                ("direct empty",{"source_id":sites[0],"subtree":False,"mode":"home"},409,0),
                ("large subtree",{"source_id":sites[0],"subtree":True,"mode":"home"},422,0),
                ("single shelf",{"source_id":shelves[1],"mode":"move"},200,1)):
                expected_status=status if identity=="reader" else 404
                expectations[identity+"/bulk selection/"+branch]={"status":expected_status,"count":count if identity=="reader" else 0}
                for repeat in range(repeats):
                    started=perf_counter()
                    response=client.post(base+"/bulk/selection",json=criteria)
                    samples.append(dict(identity=identity,query="bulk selection "+branch,page=0,repeat=repeat,seconds=perf_counter()-started))
                    assert response.status_code==expected_status,(branch,response.text)
                    if expected_status==200:
                        assert [r["id"] for r in response.json()["items"]]==[placed[1]]
            # Collect the plans outside the timed requests and use the same actor.
            actor = db.execute("SELECT id FROM users WHERE email=%s", (identity+"@performance.invalid",)).fetchone()
            db.execute("SELECT set_config('app.user_id',%s,true)", (str(actor["id"]),))
            for label, condition in location_conditions.items():
                request = SearchRequest(where=condition, limit=25)
                canonical = canonicalize_search_request(db, "aggregations", request)
                statement, values = _statement("aggregations", request, canonical, None, None, 1000)
                with search_sql_execution(db):
                    plan = db.execute(psycopg.sql.SQL("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) ") + statement, values)
                    plans[identity+"/"+label] = plan.fetchone()["QUERY PLAN"]
                    if identity == "denied" and label == "Location assigned not_within":
                        check_restricted_locations(plans[identity+"/"+label][0]["Plan"])
            assert statements
            explain(db,statements,plans)
            from tools.search_benchmark_support import plan_work
            work = {key: plan_work(plan) for key, plan in plans.items()
                    if key.startswith(identity + "/recommend 40 boxes with 56 members/")}
            (output / f"{identity}-box-work.json").write_text(json.dumps(work, indent=2))
            queries = []
            execute = psycopg.Connection.execute

            def capture(connection, query, params=None, **kwargs):
                if isinstance(query,str) and any(marker in query for marker in (
                        "WITH RECURSIVE allowed AS MATERIALIZED","sides AS MATERIALIZED","visible_boxes AS MATERIALIZED",
                        "box_roles AS MATERIALIZED","eligible AS MATERIALIZED","packing_roles AS MATERIALIZED","FROM physical_scan_sessions","FROM space_sites site LEFT JOIN LATERAL","JOIN space_sites site","SELECT role_id,permission_code","array_agg(g.permission_code","FROM event_history WHERE (entity_type",
                        "SELECT id,name,code FROM (","WITH RECURSIVE ancestors AS","WITH RECURSIVE tree AS","WITH RECURSIVE tree(id) AS","WITH RECURSIVE permitted AS","WITH RECURSIVE subtree","WITH allowed AS MATERIALIZED","WITH RECURSIVE candidate_ids AS MATERIALIZED","WITH RECURSIVE children(id) AS")):
                    queries.append((query,params))
                return execute(connection,query,params,**kwargs)

            with patch.object(psycopg.Connection,"execute",capture):
                client.post(endpoint,json=group,params={"limit":10})
            plans[identity+"/recommendations"]=[db.execute("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) "+query,args).fetchone()["QUERY PLAN"] for query,args in queries]
            for label,address,body in (
                ("packed recommendations",endpoint,packed_group),
                ("source selection",base+"/bulk/selection",{"source_id":sites[0],"mode":"home"})):
                queries.clear()
                with patch.object(psycopg.Connection,"execute",capture):
                    client.post(address,json=body)
                plans[identity+"/"+label]=[db.execute("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) "+query,args).fetchone()["QUERY PLAN"] for query,args in queries]
            for name, endpoint, params in (
                ("scan recovery",f"/sites/{sites[0]}/scan-sessions",{}),
                ("scan inventory",f"/scan-sessions/{survey}",{}),
                ("replacement choices","/bulk/box-options",{"unplaced":True}),
                *((name, url, params) for name,url,params,_ in picker_cases),
                *((name, "/placement-options", params) for name,params,_ in bulk_cases),
                ("place search","/placement-options",{"q":"ST1/RM1/SH","kind":"shelf","site_code":"ST1"}),
                ("place selected","/placement-options",{"selected_id":shelves[-1]}),
                ("placed boxes","/box-options",{"side":"assigned","q":"ST1/"}),
                ("Manual scan","/box-options",{"side":"assigned","q":box_scan}),
                ("Manual partial","/box-options",{"side":"assigned","q":"bx000"}),
                ("Manual reference","/box-options",{"side":"current","q":"anual-"}),
                ("Manual unassigned","/box-options",{"side":"assigned","without_home":True}),
                ("Manual branches","/placement-options",{"include_branches":True,"kind":"room"}),
                ("Manual address","/box-options",{"side":"assigned","q":"RM1/SH"}),
                ("Manual no match","/box-options",{"side":"assigned","q":"no-such-box"}),
                ("box directory","/boxes",{}),
                *((label,"/boxes",params) for label,params,_ in directory_cases),
                ("Location picker results","/find",{"q":"Room 99","spaces_only":True}),
                ("Location picker empty","/find",{"q":"BX000","spaces_only":True}),
                ("Location addresses","/addresses",{"space_id":shelves[:100]}),
                ("finder repeated room names","/find",{"q":"Room 99"}),
                ("finder boxes","/find",{"q":"BX000"}),
                ("finder box scan","/find",{"q":box_scan}),
                ("finder no match","/find",{"q":"not a storage designation"}),
                ("box prefix","/boxes",{"q":"BX000"}),
                ("empty box directory","/boxes",{"q":"unknown"}),
                ("staged box","/box-options",{"side":"current","selected_id":staged[0]}),
                ("registration Sites","/box-registration-options",{}),
                ("registration Site search","/box-registration-options",{"q":"Site 1","security_level_id":1}),
                ("translated registration Site","/box-registration-options",{"q":"Central warehouse"}),
                ("shelves by translated Site","/placement-options",{"q":"Central warehouse"}),
                ("no registration Site match","/box-registration-options",{"q":"no such Site"}),
                ("all current boxes","/box-options",{"side":"current","security_level_id":1}),
                ("picker Sites","/placement-options",{"side":"current","browse":True}),
                ("current boxes at shelf","/box-options",{"side":"current","space_id":shelves[0]}),
                ("Site holdings",f"/nodes/{sites[0]}/holdings",{}),
                *((label,path,params) for label,path,params,_ in group_cases),
                ("empty holdings",f"/nodes/{rooms[1]}/holdings",{}),
                ("present boxes",f"/nodes/{rooms[0]}/holdings",{}),
                ("members",f"/boxes/{placed[0]}/members",{}),
                ("Packing receipt",f"/boxes/{placed[0]}/members",{"first":packed[-4:][::-1]}),
                *((label, packing_path, params) for label, params, _ in packing_cases),
                ("accompanying",f"/aggregations/{packed[0]}/accompanying-options",{}),
                ("Child selector",f"/aggregations/{packed[0]}/accompanying-options",{}),
                ("Child selector empty",f"/aggregations/{packed[1]}/accompanying-options",{}),
                ("root","/nodes",{}), ("children","/nodes",{"parent_id":sites[0]}),
                ("slot grid","/nodes",{"parent_id":slot_parent}),
                ("shelf grid","/nodes",{"parent_id":rooms[0]}),
                ("last_child","/nodes",{"parent_id":sites[0],"anchor_id":rooms[-1]}),
                ("grant roles",f"/sites/{sites[0]}/grants",{"by_role":True}),
                ("grants",f"/sites/{sites[0]}/grants",{}),
                ("history",f"/nodes/{sites[0]}/history",{}),
                ("boxes",f"/sites/{sites[0]}/boxes",{}),
                ("box details",f"/sites/{sites[0]}/boxes/{box_ids[-1]}",{}),
                ("summary",f"/nodes/{sites[0]}",{}),
                ("Site properties",f"/nodes/{sites[0]}",{"part":"properties"}),
                ("Site capacity",f"/nodes/{sites[0]}",{"part":"capacity"}),
                *((kind+" "+params.get("q",""),"/setup-options/"+kind,params) for kind,params,_ in options),
            ):
                queries.clear()
                with patch.object(psycopg.Connection, "execute", capture):
                    client.get(base+endpoint,params={**params,"limit":page_limit(name, endpoint)})
                plans[identity+"/"+name] = [db.execute("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) "+query,
                                                      args).fetchone()["QUERY PLAN"] for query,args in queries]
        from tools.site_transfer_performance import review_pages
        review_pages(client,db,base,PASSWORD,sites[0],repeats,samples,plans,expectations)
        check_referrals = request_pages(client,db,PASSWORD,packed,repeats,samples,plans,expectations)
        observations["before_freeze"]=maintenance(db)
        completed_survey_pages(client,db,base,PASSWORD,sites[0],rooms[0],
            [("aggregation",k) for k in sorted(packed)]+[("box",k) for k in sorted(placed)],
            repeats,samples,plans,expectations)
        from tools.physical_movement_performance import exercise as movement_previews
        movement_previews(client,db,PASSWORD,sites[0],shelves,placed,packed[0],repeats,samples,plans,expectations)
        observations["after_preview"]=maintenance(db)
        badge_pages(client, db, PASSWORD, repeats, samples, plans, expectations)
        repacking_pages(client, db, PASSWORD, staged, box_ids, repeats, samples, plans, expectations)
        staff = check_referrals(advance_workers, retain_approvers)
    from tools.advance_booking_performance import report as booking_report
    booking = booking_report(samples, plans, expectations)
    (output/"advance-booking.json").write_text(json.dumps(booking, indent=2))
    values=sorted(s["seconds"] for s in samples)
    failures=[s for s in samples if s["seconds"]>3]
    (output/"space-tree.json").write_text(json.dumps(dict(
        profile=("Advance booking diagnostic with separate load samples" if advance_workers else
                 "Representative, one client, 4 rows per child or packing selector, 5 per Holdings group, 6 per location selector, 24 per grid, 50 per tree or history page, 5 or 10 per request page, 50 for request stress, 25 per legacy selector or search page"),
        sites=len(sites),rooms_per_site=100,boxes_at_test_site=len(box_ids),
        approver_contacts=110,post_selector_staff=staff,
        expected_results=expectations,samples=samples,sample_count=len(values),median_seconds=median(values),
        p95_seconds=values[ceil(.95*len(values))-1],maximum_seconds=values[-1],over_target=failures,
        maintenance=observations,plans=plans),indent=2))
    assert not failures,"Space requests exceeded three seconds. See space-tree.json."
    if advance_workers:
        assert len(booking) == 4
        for group in booking.values():
            assert len(group["plans"]) == 3
            for plan in group["plans"].values():
                assert plan["actual"] == 100
                assert not any(s["method"] == "Seq Scan" and s["loops"] > 1
                               for s in plan["scans"]), "Repeated grant scan. See advance-booking.json."


def check_restricted_locations(plan):
    """The restricted account has no readable location in this fixture."""
    pending = [plan]
    produced = []
    while pending:
        node = pending.pop()
        if node.get("Subplan Name") == "CTE inherited_places":
            produced.append(node["Actual Rows"])
        pending.extend(node.get("Plans", []))
    assert produced == [0], produced


def packing_branch(db, staged, waiting, prefix="REPACK-"):
    """Create an independent root and one hundred source boxes."""
    reader = db.execute("SELECT id FROM users WHERE email='reader@performance.invalid'").fetchone()["id"]
    role = db.execute("SELECT id FROM roles WHERE code='PERF'").fetchone()["id"]
    # Both test users belong to the same unit. Give only the reader explicit access below.
    db.execute("""SELECT set_config('app.user_id',%s,true),set_config('app.creator_acl_role_id','',true),
                  set_config('app.event_source','seeding',true),set_config('app.location_change_authorized','authorized',true),
                  set_config('app.change_reason','Prepare the child selector checks',true)""", (str(reader),))
    root = db.execute("SELECT max(id)+1 AS id FROM aggregations").fetchone()["id"]
    destination = staged[-1]
    db.execute("""INSERT INTO aggregations(id,aggregation_number,title,classification_id,owning_org_unit_id,
                  medium,security_level_id,current_box_id)
                  SELECT %s,%s,'Repacking',classification_id,owning_org_unit_id,'mixed',
                  security_level_id,%s FROM aggregations WHERE id=1""", (root, prefix+"000", staged[0]))
    # Put 100 children in separate boxes. One more is already at the destination and one inherits.
    sources = staged[:50] + waiting[:50]
    db.execute("""INSERT INTO aggregations(id,aggregation_number,title,parent_aggregation_id,owning_org_unit_id,
                  medium,security_level_id,current_box_id)
                  SELECT a.id+n,%s||lpad(n::text,3,'0'),'Child '||n,a.id,a.owning_org_unit_id,
                    a.medium,a.security_level_id,b FROM aggregations a
                  CROSS JOIN unnest(%s::bigint[]) WITH ORDINALITY AS boxes(b,n) WHERE a.id=%s""",
               (prefix,sources+[destination,None],root))
    db.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
                  SELECT a.id,'role',%s,p.id FROM aggregations a CROSS JOIN permissions p
                  WHERE a.id BETWEEN %s AND %s AND p.code IN ('aggregation.view','aggregation.location.change')
                  ON CONFLICT DO NOTHING""",(role,root,root+102))
    assert db.execute("""SELECT current_user_can_aggregation_operation(
        %s,'aggregation.location.change','aggregation.location.change') AS permitted""",(root,)).fetchone()["permitted"]
    db.commit()
    return root, destination


def repacking_pages(client, db, password, staged, waiting, repeats, samples, plans, expectations):
    """Add a separate branch after the original checks. Test all pages before placement."""
    from uuid import uuid4

    from tools.controlled_performance import timed_packing

    root, destination = packing_branch(db, staged, waiting)
    reader = db.execute("SELECT id FROM users WHERE email='reader@performance.invalid'").fetchone()["id"]
    # Build the expected source order independently of the rows returned by the API.
    sources = staged[:50] + waiting[:50]
    for who in ("reader", "denied"):
        client.cookies.clear()
        client.headers.pop("X-CSRF-Token", None)
        client.post("/api/v1/auth/login",json={"email":who+"@performance.invalid","password":password}).raise_for_status()
        client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]
        for label, parent, ids in (("Repack children", root, list(range(root+1,root+101))),
                                   ("Repack empty", root+1, [])):
            endpoint = f"/api/v1/physical-spaces/aggregations/{parent}/accompanying-options"
            key = who+"/"+label
            expected = ids if who=="reader" else []
            params = {"limit":4, "destination_box_id":destination}
            expectations[key] = dict(path=endpoint,params=params,ids=expected,status=200 if who=="reader" else 404)
            for offset in range(0,max(1,len(expected)),4):
                for repeat in range(repeats):
                    started = perf_counter()
                    result = client.get(endpoint,params={**params,"offset":offset})
                    samples.append(dict(identity=who,query=label,page=offset//4,repeat=repeat,
                                        seconds=perf_counter()-started))
                    assert result.status_code == expectations[key]["status"], (key, offset, result.status_code, result.text)
                    if who == "denied":
                        continue
                    data = result.json()
                    assert data["total"] == len(expected) and data["has_more"] == (offset+4 < len(expected))
                    assert data["origin"]["box_id"] == staged[0]
                    assert [r["id"] for r in data["items"]] == expected[offset:offset+4]
                    for i, row in enumerate(data["items"],offset):
                        assert row["current_box_code"] == f"BX{sources[i]:06d}"
                        assert row["current_address"] == "Awaiting box placement"
            if who == "reader":
                execute = psycopg.Connection.execute
                queries = []
                def capture(connection,query,params=None,**kwargs):
                    if isinstance(query,str) and "eligible AS MATERIALIZED" in query:
                        queries.append((query,params))
                    return execute(connection,query,params,**kwargs)
                with patch.object(psycopg.Connection,"execute",capture):
                    client.get(endpoint,params=params).raise_for_status()
                db.execute("SELECT set_config('app.user_id',%s,true)",(str(reader),))
                (sql, args), = queries
                plans[key] = db.execute("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) "+sql,args).fetchone()["QUERY PLAN"]

        path = f"/api/v1/physical-spaces/boxes/{destination}"
        keys = list(range(root+1,root+5))
        payload = dict(box_version=db.execute("SELECT version FROM physical_boxes WHERE id=%s",
                                              (destination,)).fetchone()["version"],
                       items=db.execute("SELECT id,version FROM aggregations WHERE id=ANY(%s) ORDER BY id",
                                        (keys,)).fetchall())
        for label, method, route, inputs in (
            ("Packing scan", "GET", "/packing-item", {"params":{"label":"REPACK-001"}}),
            ("Packing preview", "POST", "/packing-preview", {"json":payload}),
        ):
            status = 200 if who == "reader" else 404
            expectations[who+"/"+label] = dict(path=path+route, inputs=inputs, status=status,
                                               ids=(keys if method=="POST" else keys[:1]) if status==200 else [])
            for repeat in range(repeats):
                if method == "POST":
                    result = timed_packing(client, path+route, payload, samples, label, repeat, who)
                else:
                    start = perf_counter()
                    result = client.request(method, path+route, **inputs)
                    samples.append(dict(identity=who,query=label,page=0,repeat=repeat,seconds=perf_counter()-start))
                assert result.status_code == status, (who, label, result.text)
                if status == 200:
                    data = result.json()
                    if method == "POST":
                        assert data["count"] == 4 and data["used"] == 1 and data["review_token"]
                    else:
                        assert data["id"] == keys[0] and not data["present"]

        # Use a different batch for each save. A retry would measure a receipt lookup.
        if who == "reader":
            expectations["reader/Packing save"] = []
            for repeat in range(repeats):
                ids = list(range(root+1+4*repeat, root+5+4*repeat))
                batch = dict(box_version=client.get(path).json()["version"],
                             items=db.execute("SELECT id,version FROM aggregations WHERE id=ANY(%s) ORDER BY id",
                                              (ids,)).fetchall())
                preview = client.post(path+"/packing-preview", json=batch)
                preview.raise_for_status()
                assert preview.json()["used"] == 1 + 4*repeat
                batch.update(reason="Prepare for shipment", review_token=preview.json()["review_token"])
                expectations["reader/Packing save"].append(dict(ids=ids, count=4, status=200, path=path+"/pack"))
                result = timed_packing(client, path+"/pack", batch, samples, "Packing save", repeat, who)
                assert result.status_code == 200 and result.json()["count"] == 4, result.text
                receipt = client.get(path+"/members", params=dict(limit=4, first=ids[::-1])).json()
                assert [row["id"] for row in receipt["items"]] == ids[::-1]
                assert receipt["packed_count"] == 1 + 4*(repeat+1)


def badge_pages(client, db, password, repeats, samples, plans, expectations):
    """Check all badge history pages, an empty history, and denied access."""
    ids = {row["email"].split("@")[0]: row["id"] for row in db.execute(
        "SELECT email,id FROM users WHERE email IN ('reader@performance.invalid','denied@performance.invalid')"
    )}
    # The inventory check issued the first badge. Add two full pages and a partial page.
    actor = ids["reader"]
    first = db.execute("""SELECT id FROM event_history WHERE entity_type='user' AND entity_id=%s
                          AND operation='WORKER_BADGE_ISSUED'""", (actor,)).fetchone()["id"]
    db.execute("SELECT set_config('app.user_id',%s,true),set_config('app.event_source','seeding',true)", (str(actor),))
    expected = [first] + [row["id"] for row in db.execute("""
        SELECT append_domain_event('user',%s,'WORKER_BADGE_REPLACED','{}'::jsonb,'Fixture replacement') AS id
        FROM generate_series(1,24)""", (actor,))]
    expected.reverse()
    # Change only the disposable test profile after its other measurements.
    db.execute("""DELETE FROM profile_privileges pp USING profiles p, privileges v
                  WHERE pp.profile_id=p.id AND pp.privilege_id=v.id AND p.code='SPACE-TEST-NONE'
                  AND v.code IN ('identity.users.administer','audit.view')""")
    db.commit()
    for identity in ("reader", "denied"):
        client.cookies.clear()
        client.headers.pop("X-CSRF-Token", None)
        client.post("/api/v1/auth/login", json={"email": identity+"@performance.invalid",
                                                "password": password}).raise_for_status()
        client.headers["X-CSRF-Token"] = client.cookies["erms_csrf"]
        for target, query, events in ((actor, "badge history", expected), (ids["denied"], "empty badge history", [])):
            path = f"/api/v1/users/{target}/worker-badge/history"
            key = identity + "/" + query
            expectations[key] = events if identity == "reader" else {"status": 403}
            for offset in range(0, max(1, len(events)) if identity == "reader" else 1, 10):
                params = {"limit": 10, "offset": offset}
                for repeat in range(repeats):
                    started = perf_counter()
                    response = client.get(path, params=params)
                    samples.append(dict(identity=identity, query=query, page=offset//10, repeat=repeat,
                                        seconds=perf_counter()-started))
                    if identity == "denied":
                        assert response.status_code == 403
                        continue
                    response.raise_for_status()
                    result = response.json()
                    assert [row["id"] for row in result["items"]] == events[offset:offset+10]
                    assert result["has_more"] == (offset+10 < len(events))
                if identity == "reader":
                    from backend.services.api.worker_badges import EVENTS
                    plans[f"{key}/{offset}"] = db.execute(f"""EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON)
                        SELECT id, operation, occurred_at, actor_name, reason FROM event_history
                        WHERE {EVENTS} ORDER BY occurred_at DESC, id DESC LIMIT %s OFFSET %s""",
                        (target, 11, offset)).fetchone()["QUERY PLAN"]


def completed_survey_pages(client,db,base,password,site,room,expected,repeats,samples,plans,expectations):
    from datetime import datetime,timezone
    from uuid import uuid4
    def login(identity):
        client.cookies.clear()
        client.headers.pop("X-CSRF-Token",None)
        r=client.post("/api/v1/auth/login",json={"email":identity+"@performance.invalid","password":password})
        assert r.status_code==200,r.text
        client.headers["X-CSRF-Token"]=client.cookies["erms_csrf"]
    def ok(r):
        assert r.status_code==200,r.text
        return r.json()
    login("reader")
    statements={}
    actor=db.execute("SELECT id FROM users WHERE email='reader@performance.invalid'").fetchone()["id"]
    db.execute("SELECT set_config('app.user_id',%s,true)",(str(actor),))
    space=ok(client.post(f"{base}/labels/space/{room}"))["payload"]
    def scan(code,version):
        return ok(client.post(path+"/input",json=dict(value=code,version=version,event_id=str(uuid4()),
            observed_at=datetime.now(timezone.utc).isoformat())))
    for repeat in range(repeats):
        sid=str(uuid4())
        path=f"{base}/scan-sessions/{sid}"
        state=ok(client.put(f"{base}/sites/{site}/scan-sessions/{sid}",json=dict(action="inventory",subtree=True)))
        state=timed_request(lambda: scan(space,state["version"]),"freeze room inventory",repeat,samples,statements)
        samples[-1]["params"]=dict(site=site,room=room,subtree=True,limit=25)
        assert state["step"]=="items" and not state["limited"] and state["has_more"]
        assert state["unscanned"]==len(expected)==108
        assert [(i["kind"],i["id"]) for i in state["items"]]==expected[:25]
        if repeat+1<repeats:
            ok(client.post(path+"/step",json=dict(action="cancel",version=state["version"])))
    assert {key[-1] for key in statements}=={"manifest","inventory page"}
    explain(db,statements,plans)
    state=ok(client.post(path+"/step",json=dict(action="finish",version=state["version"])))
    badge=ok(client.post(base+"/labels/worker"))["payload"]
    state=scan(badge,state["version"])
    token=ok(client.post(path+"/review",json={"version":state["version"]}))["token"]
    ok(client.post(path+"/confirm",json=dict(token=token,command_id=str(uuid4()),version=state["version"])))
    route=f"{base}/nodes/{room}/inventories/{sid}"
    for identity in ("reader","denied"):
        login(identity)
        expectations[identity+"/completed inventory"]=expected if identity=="reader" else []
        for page in range(ceil(len(expected)/25) if identity=="reader" else 1):
            for repeat in range(repeats):
                started=perf_counter()
                r=client.get(route,params=dict(limit=25,offset=25*page))
                samples.append(dict(identity=identity,query="completed inventory",page=page,repeat=repeat,seconds=perf_counter()-started))
                if identity=="reader":
                    data=ok(r)
                    assert [(i["kind"],i["id"]) for i in data["items"]]==expected[page*25:(page+1)*25]
                    assert data["has_more"]==((page+1)*25<len(expected))
                else:
                    assert r.status_code==404
        actor=db.execute("SELECT id FROM users WHERE email=%s",(identity+"@performance.invalid",)).fetchone()["id"]
        db.execute("SELECT set_config('app.user_id',%s,true)",(str(actor),))
        statements=[]
        execute=psycopg.Connection.execute
        def capture(connection,query,params=None,**opts):
            if isinstance(query,str) and ("readable_items AS (" in query or "WHERE id=%s AND space_id=%s AND action='inventory'" in query):
                statements.append((query,params))
            return execute(connection,query,params,**opts)
        with patch.object(psycopg.Connection,"execute",capture):
            client.get(route,params=dict(limit=25,offset=50))
        plans[identity+"/completed inventory"]=[db.execute("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) "+q,args).fetchone()["QUERY PLAN"] for q,args in statements]


def request_pages(client,db,password,items,repeats,samples,plans,expectations):
    from uuid import uuid4
    path="/api/v1/physical-requests"
    def login(who):
        client.cookies.clear()
        client.headers.pop("X-CSRF-Token",None)
        client.post("/api/v1/auth/login",json=dict(email=who+"@performance.invalid",password=password)).raise_for_status()
        client.headers["X-CSRF-Token"]=client.cookies["erms_csrf"]
        uid=db.execute("SELECT id FROM users WHERE email=%s",(who+"@performance.invalid",)).fetchone()["id"]
        db.execute("SELECT set_config('app.user_id',%s,true)",(str(uid),))
        return uid
    reader=login("reader")
    result=client.post(path,json=dict(command_id=str(uuid4()),aggregation_ids=items,recipient_id=reader,
        purpose="Read the originals",starts_at="2030-01-01T09:00Z",ends_at="2030-01-01T12:00Z",return_at="2030-01-04T09:00Z"))
    assert result.status_code==201,result.text
    group=result.json()["id"]
    events=[r["id"] for r in db.execute("""SELECT id FROM event_history
        WHERE entity_type='aggregation' AND operation='PHYSICAL_REQUEST_SUBMIT'
        AND after_state->>'request_id'=%s ORDER BY id DESC""",(str(group),))]
    assert len(events)==len(items)
    lines=sorted(result.json()["line_ids"],reverse=True)
    people=[r["id"] for r in db.execute("SELECT id FROM users WHERE name ILIKE 'Archive contact %%' ORDER BY name,id")]
    shelves=[row["id"] for row in db.execute("""SELECT s.id FROM spaces s JOIN space_sites st ON st.id=s.site_id
        WHERE st.publication='published' AND s.space_type='shelf' ORDER BY space_full_address(s.id),s.id""")]
    classification=db.execute("SELECT classification_id FROM aggregations WHERE id=%s",(items[0],)).fetchone()["classification_id"]
    for who in ("reader","denied"):
        login(who)
        visible=who=="reader"
        for label,endpoint,criteria,expected,status in (
            ("custodians",f"/lines/{lines[0]}/handling-options/custodians",{"q":"Archive contact"},people if visible else [],200 if visible else 404),
            ("receiving places",f"/lines/{lines[0]}/handling-options/spaces",{},shelves if visible else [],200 if visible else 404),
            ("absent receiving place",f"/lines/{lines[0]}/handling-options/spaces",{"q":"never-present"},[],200 if visible else 404),
            ("loans due back","",{"scope":"staff","state":"on_loan"},[],200 if visible else 403),
            ("items archive","/selectors/items",{"q":"archive"},items if visible else [],200),
            ("items broad","/selectors/items",{},items if visible else [],200),
            ("picker description","/selectors/items",{"q":"folio example","include_unavailable":True},items[1:],200),
            ("picker title","/selectors/items",{"q":"case file","include_unavailable":True},items,200),
            ("picker media","/selectors/items",{"q":"archive","medium":"physical"},items,200),
            ("picker number","/selectors/items",{"q":"ARCHIVE-055","include_unavailable":True},items[-1:],200),
            ("picker roots","/selectors/items",{"classification_id":classification,"include_unavailable":True},items[:1],200),
            ("picker branch","/selectors/items",{"parent_id":items[0],"include_unavailable":True},items[1:],200),
            ("picker username","/selectors/recipients",{"q":"contact"},people,200),
            ("picker blocked recipients","/selectors/recipients",{"q":"contact","aggregation_ids":items},people,200),
            ("picker eligible","/selectors/recipients",{"q":"reader@performance.invalid","aggregation_ids":items,"eligible_only":True},[reader],200),
            ("picker email","/selectors/recipients",{"q":"reader@performance.invalid"},[reader],200),
            ("items absent","/selectors/items",{"q":"physical-absent"},[],200),
            ("recipients","/selectors/recipients",{"q":"Archive contact"},people,200),
            ("groups mine","/groups",{"scope":"mine"},[group] if visible else [],200),
            ("groups staff","/groups",{"scope":"staff","state":"submitted"},[group] if visible else [],200 if visible else 403),
            ("groups filtered","/groups",{"scope":"mine","q":"ARCHIVE-055"},[group] if visible else [],200),
            ("groups purpose","/groups",{"q":"Read the originals","sort":"title"},[group] if visible else [],200),
            ("groups absent","/groups",{"q":"never-present"},[],200),
            ("groups history",f"/groups/{group}/history",{"scope":"mine"},events if visible else [],200 if visible else 404),
            ("groups review five",f"/groups/{group}",{"scope":"staff","review_offset":0},sorted(lines) if visible else [],200 if visible else 403),
            ("groups review ten",f"/groups/{group}",{"scope":"staff"},sorted(lines) if visible else [],200 if visible else 403),
            ("groups items",f"/groups/{group}",{"scope":"mine"},sorted(lines) if visible else [],200 if visible else 404),
            ("groups items five",f"/groups/{group}",{"scope":"mine","review_offset":0},sorted(lines) if visible else [],200 if visible else 404),
            ("groups items ten",f"/groups/{group}",{"scope":"mine"},sorted(lines) if visible else [],200 if visible else 404),
            ("mine","",{"scope":"mine"},lines if visible else [],200),
            ("mine return dates","",{"scope":"mine","sort":"due_at","descending":False},sorted(lines) if visible else [],200),
            ("staff return dates","",{"scope":"staff","sort":"due_at","descending":True},sorted(lines) if visible else [],200 if visible else 403),
            ("staff","",{"scope":"staff","state":"submitted"},lines if visible else [],200 if visible else 403),
            ("staff filtered","",{"scope":"staff","q":"ARCHIVE-055"},lines[:1] if visible else [],200 if visible else 403),
            ("closed","",{"state":"cancelled"},[],200)):
            if not visible and endpoint.startswith("/selectors/"):
                expected,status=[],403
            key=who+"/physical requests/"+label
            expectations[key]=expected
            size=10 if label in ("groups review ten","groups items ten") else 50 if label in ("picker branch","picker roots","groups items") else 5 if label in (
                "picker media","picker eligible","picker blocked recipients","groups review five","groups items five") else 25
            detail_statements = {}
            for page in range(max(1,ceil(len(expected)/size))):
                params=dict(**criteria,offset=page*size,limit=size)
                if label in ("groups review five","groups items five") and page:
                    params.pop("review_offset")
                for rep in range(repeats):
                    if label.startswith("groups items"):
                        response = timed_request(
                            lambda: client.get(path+endpoint,params=params),
                            "physical requests "+label, rep, samples, detail_statements,
                            page=page, identity=who,
                        )
                        samples[-1].update(limit=size, rows=len(expected[page*size:(page+1)*size]),
                                           usage="stress" if size==50 else "representative")
                        if status==200:
                            assert {"membership","details"} <= samples[-1]["components_ms"].keys()
                    else:
                        start=perf_counter()
                        response=client.get(path+endpoint,params=params)
                        samples.append(dict(identity=who,query="physical requests "+label,page=page,repeat=rep,seconds=perf_counter()-start))
                    assert response.status_code==status,(key,response.text)
                    if status==200:
                        data=response.json()
                        assert [r["id"] for r in data["items"]]==expected[page*size:(page+1)*size],key
                        if label.startswith("groups "):
                            assert data["total"]==len(expected),key
                            if label.startswith("groups review"):
                                assert data["review_count"]==len(lines) and data["states"]==["submitted"]
                                selection=sorted(lines) if "review_offset" in params else []
                                assert [r["id"] for r in data["review_selection"]]==selection
                            if endpoint=="/groups" and expected:
                                assert data["items"][0]["item_count"]==len(lines),key
                        if label.startswith("picker "):
                            assert data["total"]==len(expected),key
                        if label=="picker blocked recipients":
                            assert all(r["blocked"]=="recipient_blocked" for r in data["items"])
                        if label.startswith("picker ") and endpoint.endswith("/items"):
                            assert all(not r["blocked"] for r in data["items"])
                            assert data["has_more"] == ((page+1)*size<len(expected))
                        if not endpoint:
                            assert data["total"]==len(expected)
                            for row in data["items"]:
                                assert row["return_at"].startswith("2030-01-04T09:00")
                                assert row["approved_days"] is None and row["approved_deadline"] is None
                                assert row["due_at"] is None and not row["overdue"]
            if detail_statements:
                explain(db, detail_statements, plans)
                continue
            queries=[]
            execute=psycopg.Connection.execute
            def capture(conn,query,params=None,**kwargs):
                if isinstance(query,str) and ("candidate_ids AS" in query or "ORDER BY array_position(%(keys)s" in query or "WITH permitted AS MATERIALIZED" in query or "SELECT id,name,email FROM users WHERE status=" in query):
                    queries.append((query,params))
                return execute(conn,query,params,**kwargs)
            with patch.object(psycopg.Connection,"execute",capture):
                client.get(path+endpoint,params=dict(**criteria,limit=size))
            plans[key]=[db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+q,args).fetchone()["QUERY PLAN"] for q,args in queries]

    def check_referrals(advance_workers, retain_approvers):
        # Keep the standard queues and contacts unchanged until their last measurement.
        login("reader")
        line=lines[0]
        decision=path+f"/lines/{line}/decisions"
        reviewed=client.post(decision,json=dict(action="review",
                                              version=1,command_id=str(uuid4())))
        assert reviewed.status_code==200,reviewed.text
        endpoint=path+f"/lines/{line}/approvers"
        def check_approvers(who,case,expected,status,selection=None):
            def request_page(offset):
                params=dict(limit=25,offset=offset)
                if selection:
                    return client.post(path+f"/groups/{group}/approvers",params=params,json=dict(lines=selection))
                return client.get(endpoint,params=params)
            login(who)
            key=who+"/physical requests/"+case
            expectations[key]=expected
            for page in range(max(1,ceil(len(expected)/25))):
                for rep in range(repeats):
                    start=perf_counter()
                    response=request_page(25*page)
                    samples.append(dict(identity=who,query="physical requests "+case,page=page,
                                        repeat=rep,seconds=perf_counter()-start))
                    assert response.status_code==status,(key,response.text)
                    if status==200:
                        data=response.json()
                        assert data["total"]==len(expected),key
                        assert [p["id"] for p in data["items"]]==expected[page*25:page*25+25],key
            if status==200:
                queries=[]
                execute=psycopg.Connection.execute
                def capture(conn,query,params=None,**kwargs):
                    if isinstance(query,str) and "physical_request_approvers(" in query:
                        queries.append((query,params))
                    return execute(conn,query,params,**kwargs)
                with patch.object(psycopg.Connection,"execute",capture):
                    request_page(0)
                assert queries
                plans[key]=[db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+q,args).fetchone()["QUERY PLAN"]
                            for q,args in queries]
        check_approvers("denied","approvers",[],404)
        check_approvers("reader","no other approver",[],200)
        assert len(people) == 110
        batch=[dict(id=i,version=1) for i in lines[1:4]]

        def start_review():
            result=client.post(path+f"/groups/{group}/decisions",json=dict(action="review",
                command_id=str(uuid4()),lines=batch))
            assert result.status_code==200,result.text

        if not retain_approvers:
            start_review()
        db.execute("SELECT set_config('app.event_source','seeding',true)")
        db.execute("""INSERT INTO user_role_assignments(user_id,role_id)
            SELECT uid,r.id FROM unnest(%s::bigint[]) uid CROSS JOIN roles r
            WHERE r.code IN ('PERF','SPACE-BENCH')""",(people,))
        db.commit()
        check_approvers("reader","approvers",people,200)
        if retain_approvers:
            start_review()
        selection=[dict(id=i["id"],version=2) for i in batch]
        check_approvers("reader","groups approvers",people,200,selection)
        check_approvers("denied","groups approvers",[],404,selection)

        # Use a different reviewer. Keep the queue samples above unchanged.
        from backend.services.api import physical_requests as requests
        reviewer=people[0]
        db.execute("SELECT set_config('app.user_id',%s,true)",(str(reviewer),))
        db.execute("SELECT set_config('app.event_source','seeding',true)")
        # Only the selector needs 110 approvers. Keep the reader and the selected reviewer.
        if not retain_approvers:
            db.execute("""DELETE FROM user_role_assignments a USING roles r
                WHERE a.role_id=r.id AND r.code IN ('PERF','SPACE-BENCH')
                AND a.user_id=ANY(%s)""", (people[1:],))
        staff = {r["user_id"] for r in db.execute("""SELECT a.user_id
            FROM user_role_assignments a JOIN roles r ON r.id=a.role_id
            WHERE r.code='SPACE-BENCH'""")}
        assert staff == ({reader, *people} if retain_approvers else {reader, reviewer})
        keys=sorted(lines)[:50]
        for action in ("review","approve"):
            for row in requests.detail_rows(db,keys):
                command=requests.Decision(action=action,version=row["version"],
                                          command_id=uuid4())
                requests.apply_decision(db,row,command,reviewer)
        db.commit()
        selected=[dict(id=i,version=3) for i in keys]
        endpoint=path+f"/groups/{group}/picklist"
        for who,label,code,status in (
            ("reader","pages",None,200),("reader","number","ARCHIVE-049",200),
            ("reader","absent","missing",422),("denied","pages",None,404),
        ):
            login(who)
            key=who+"/physical requests/picklist "+label
            expected=(keys if code is None else keys[-5:]) if status==200 else []
            expectations[key]=expected
            def page_request(offset):
                return client.post(endpoint,json=dict(lines=selected,code=code,offset=offset))
            for page in range(max(1,len(expected)//5)):
                for rep in range(repeats):
                    start=perf_counter()
                    response=page_request(5*page)
                    samples.append(dict(identity=who,query="physical requests picklist "+label,
                                        page=page,repeat=rep,seconds=perf_counter()-start))
                    assert response.status_code==status,(key,response.text)
                    if status==200:
                        data=response.json()
                        assert data["total"]==50 and data["offset"]==(45 if code else 5*page)
                        assert data["matched"]==(keys[-1] if code else None)
                        assert [r["id"] for r in data["items"]]==expected[page*5:page*5+5],key
            if who=="reader":
                queries=[]
                execute=psycopg.Connection.execute
                def pick_query(conn,query,params=None,**kwargs):
                    if isinstance(query,str) and "pick_units AS MATERIALIZED" in query:
                        queries.append((query,params))
                    return execute(conn,query,params,**kwargs)
                with patch.object(psycopg.Connection,"execute",pick_query):
                    page_request(0)
                assert queries
                plans[key]=[db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+q,args).fetchone()["QUERY PLAN"]
                            for q,args in queries]

        from tools.physical_extension_performance import exercise as extension_pages
        extension_pages(client, db, login, reader, reviewer, shelves, repeats, samples, plans, expectations,
                        advance_workers=advance_workers)
        return len(staff)

    return check_referrals
