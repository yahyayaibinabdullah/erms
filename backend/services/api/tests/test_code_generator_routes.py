"""CG-01/02/09/11/12/14 administration through the authenticated API."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import time

import psycopg
from psycopg.rows import dict_row
import pytest

from .test_code_generator_database import actor
from .conftest import _allow_generator_fixture_reset, _restore_generator_fixture


PATH = "/api/v1/code-generators"
ROOT = Path(__file__).resolve().parents[4]


def db():
    return psycopg.connect(os.environ["DATABASE_URL"],row_factory=dict_row)


@pytest.fixture(autouse=True)
def catalogue_cleanup():
    yield
    with db() as c:
        _allow_generator_fixture_reset(c)
        c.execute("TRUNCATE resource_types CASCADE")
        _restore_generator_fixture(c)


def configuration(**changes):
    return {"name":"Finance document numbers","kind":"record","primary_field":"record_number",
        "pattern":"FIN/{SERIAL}","start":"10","increment":"10","max_code_length":200,**changes}


def create(client, **changes):
    response = client.post(PATH,json=configuration(**changes))
    assert response.status_code == 201,response.text
    return response.json()


def edit(client, row, **changes):
    body = {key:row[key] for key in configuration()}
    body.update(changes)
    return client.put(f"{PATH}/{row['id']}",json=body,
        headers={"If-Match":str(row["version"]),"X-Change-Reason":"Clarify the numbering configuration"})


def simulation(**changes):
    first = {"parent_aggregation_number":"A","classification_code":"3110","classification_scheme_code":"WTH",
             "org_unit_code":"FIN","role_code":"FIN-OFFICER"}
    second = {**first,"parent_aggregation_number":"B","classification_code":"4110","org_unit_code":"HR","role_code":"HR-OFFICER"}
    return {"configuration":configuration(),"sample_date":"2026-11-26","context_a":first,"context_b":second,**changes}


def measured_get(client,path,parameters,monkeypatch,name, *, query_prefix="WITH matching"):
    queries=[]
    original=psycopg.Cursor.execute

    def execute(cursor,query,params=None,*args,**kwargs):
        statement=query.as_string(cursor.connection) if hasattr(query,"as_string") else query
        if isinstance(statement,str) and statement.lstrip().startswith(query_prefix):
            queries.append((statement,params))
        return original(cursor,query,params,*args,**kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(psycopg.Cursor,"execute",execute)
        started=time.perf_counter()
        response=client.get(path,params=parameters)
        elapsed=time.perf_counter()-started
    assert response.status_code==200,response.text
    assert len(queries)==1
    statement,params=queries[0]
    with db() as c:
        plan=c.execute("EXPLAIN (ANALYZE,BUFFERS,SETTINGS,FORMAT JSON) "+statement,params).fetchone()["QUERY PLAN"]
        directory=ROOT/".runtime/custom-code-generators/administration-metrics"
        directory.mkdir(parents=True,exist_ok=True)
        (directory/f"{c.info.dbname}-{name}.json").write_text(json.dumps({"path":path,"parameters":parameters,
            "complete_http_seconds":elapsed,"expected_total":response.json()["total"],"returned":len(response.json()["items"]),
            "sql":statement,"sql_parameters":params,"plan":plan},indent=2,default=str)+"\n")
    assert elapsed<=3,(name,elapsed)
    return response


def test_create_optional_reason_read_name_and_versioned_rename_keep_counter(client):
    row = create(client,start="900719925474099312345",increment="10")
    assert row["start"] == "900719925474099312345" and row["version"] == 1
    assert client.get(f"{PATH}/{row['id']}").json() == row
    with db() as c:
        event = c.execute("SELECT reason,after_state FROM event_history WHERE entity_type='code_generator'").fetchone()
        assert event["reason"] is None and event["after_state"]["name"] == row["name"]
        actor(c)
        c.execute("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket,last_serial)
                     VALUES(%s,'generator',0,'never','0001-01-01',%s)""",(row["id"],row["start"]))
    body = configuration(name="Finance numbers renamed",start=row["start"])
    for reason in (None,"","  "):
        headers = {"If-Match":"1"}
        if reason is not None:
            headers["X-Change-Reason"] = reason
        response = client.put(f"{PATH}/{row['id']}",json=body,headers=headers)
        assert response.status_code==422,response.text
        assert response.json()["detail"]["code"]=="code_generator_reason_required"
    renamed = edit(client,row,name=body["name"])
    assert renamed.status_code==200,renamed.text
    assert renamed.json()["id"]==row["id"] and renamed.json()["version"]==2
    assert edit(client,row,name="Stale rename").status_code==412
    with db() as c:
        assert str(c.execute("SELECT last_serial FROM code_generator_counters").fetchone()["last_serial"])==row["start"]
        events = c.execute("SELECT before_state,after_state FROM event_history WHERE entity_type='code_generator' ORDER BY id").fetchall()
        assert len(events)==2 and events[0]["after_state"]["name"]==row["name"]
        assert events[1]["before_state"]["name"]==row["name"] and events[1]["after_state"]["name"]==body["name"]


def test_optional_create_reason_is_preserved_and_mutations_require_version(client):
    response = client.post(PATH,json=configuration(),headers={"X-Change-Reason":"Initial imported series"})
    assert response.status_code==201,response.text
    row=response.json()
    assert client.put(f"{PATH}/{row['id']}",json=configuration()).status_code==428
    assert client.delete(f"{PATH}/{row['id']}",headers={"X-Change-Reason":"Retire unused definition"}).status_code==428
    with db() as c:
        assert c.execute("SELECT reason FROM event_history WHERE entity_type='code_generator'").fetchone()["reason"]=="Initial imported series"


@pytest.mark.parametrize("change",[
    {"name":" \t\u00a0"},{"name":None},{"primary_field":"security_level_id"},
    {"start":1.0},{"increment":"0"},{"padding_width":True},{"max_code_length":None},
    {"pattern":"{UNKNOWN}/{SERIAL}"},{"scope":"org_unit"},
    {"reset_frequency":"monthly","pattern":"{YYYY}/{SERIAL}"},
])
def test_invalid_definitions_are_localized_without_writes(client,change):
    response=client.post(PATH,json=configuration(**change))
    assert response.status_code==422,response.text
    detail=response.json()["detail"]
    assert detail["message_key"].startswith("code_generation.error.")
    assert detail["parameters"] == ({"placeholder":"{UNKNOWN}"} if change.get("pattern") == "{UNKNOWN}/{SERIAL}" else {})
    with db() as c:
        assert c.execute("SELECT count(*) AS n FROM code_generators").fetchone()["n"]==0
        assert c.execute("SELECT count(*) AS n FROM event_history WHERE entity_type='code_generator'").fetchone()["n"]==0


def test_overlap_disable_enable_and_permanent_retirement(client):
    first=create(client)
    rejected=client.post(PATH,json=configuration(name="Overlapping definition"))
    assert rejected.status_code==409,rejected.text
    assert rejected.json()["detail"]["code"]=="code_generator_overlap"
    second=create(client,name="Disabled alternative",enabled=False)
    assert edit(client,second,enabled=True).status_code==409
    disabled=edit(client,first,enabled=False)
    assert disabled.status_code==200,disabled.text
    assert edit(client,second,enabled=True).status_code==200
    retired=client.post(f"{PATH}/{first['id']}/retire",headers={"If-Match":"2","X-Change-Reason":"Close the old numbering series"})
    assert retired.status_code==200,retired.text
    assert retired.json()["primary_field"] == "record_number" and retired.json()["enabled"] is False
    assert client.delete(f"{PATH}/{first['id']}",headers={"If-Match":"3","X-Change-Reason":"Delete unused definition"}).status_code==409
    assert client.get(f"{PATH}/{first['id']}").json()['status']=='retired'
    assert edit(client,retired.json(),enabled=True,primary_field='record_number').status_code==409


@pytest.mark.parametrize("scenario,settings,expected",[
    ("same_scope",{},[10,20,30,40,50]),
    ("year_transition",{"pattern":"{YYYY}/{SERIAL}","reset_frequency":"yearly"},[10,20,30,10,20]),
    ("month_transition",{"pattern":"{DATE}/{SERIAL}","reset_frequency":"monthly"},[10,20,30,10,20]),
    ("different_scopes",{"pattern":"{ORG_UNIT_CODE}/{SERIAL}","scope":"org_unit"},[10,20,10,30,20]),
    ("combined",{"pattern":"{ORG_UNIT_CODE}/{YYYY}/{MM}/{SERIAL}","scope":"org_unit","reset_frequency":"monthly"},[10,20,10,10,10]),
])
def test_preview_uses_unsaved_configuration_and_exact_five_isolated_values(client,scenario,settings,expected):
    body=simulation(configuration=configuration(**settings),scenario=scenario)
    result=client.post(f"{PATH}/preview",json=body)
    assert result.status_code==200,result.text
    items=result.json()["items"]
    assert len(items)==5 and [int(v["serial"]) for v in items]==expected
    assert all(v["value"] and v["date"] and v["scope_kind"] for v in items)
    if scenario in {"year_transition","month_transition"}:
        assert items[3]["reset"] is True
    assert result.json()["working_timezone"]=="Asia/Dubai"
    assert client.post(f"{PATH}/preview",json=body).json()==result.json()
    with db() as c:
        for table in ("code_generators","code_generator_counters","resource_creation_requests"):
            assert c.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]==0
        assert c.execute("SELECT count(*) AS n FROM event_history WHERE entity_type='code_generator'").fetchone()["n"]==0


def test_preview_rejects_missing_sample_context_and_length_overflow(client):
    body=simulation(configuration=configuration(pattern="{ROLE_CODE}/{SERIAL}"),context_a={})
    response=client.post(f"{PATH}/preview",json=body)
    assert response.status_code==422,response.text
    assert response.json()["detail"]["code"]=="code_generator_missing_context"
    body=simulation(configuration=configuration(pattern="{ORG_UNIT_CODE}/{SERIAL}",max_code_length=6),context_a={"org_unit_code":"FINANCE"})
    response=client.post(f"{PATH}/preview",json=body)
    assert response.status_code==422,response.text
    assert response.json()["detail"]["code"]=="code_generator_length_exceeded"
    assert response.json()["detail"]["parameters"]=={}


def test_independent_number_patterns_are_advisory_and_preview_excludes_itself(client):
    from .test_code_generator_database import resource_type
    with db() as c:
        actor(c)
        first_type=resource_type(c,'First series')
        second_type=resource_type(c,'Second series')
    first=create(client,type_id=first_type)
    assert first['warnings']==[]
    own=simulation(configuration=configuration(type_id=first_type),generator_id=first['id'])
    assert client.post(f'{PATH}/preview',json=own).json()['warnings']==[]
    independent=simulation(configuration=configuration(type_id=second_type))
    preview=client.post(f'{PATH}/preview',json=independent)
    assert preview.status_code==200,preview.text
    assert preview.json()['warnings']==['independent_number_pattern']
    second=create(client,type_id=second_type)
    assert second['warnings']==['independent_number_pattern']
    assert client.get(f"{PATH}/{first['id']}").json()['warnings']==['independent_number_pattern']
    assert edit(client,second,enabled=False).json()['warnings']==[]
    assert client.get(f"{PATH}/{first['id']}").json()['warnings']==[]
    unrelated=simulation(configuration=configuration(primary_field='title'))
    assert client.post(f'{PATH}/preview',json=unrelated).json()['warnings']==[]
    with db() as c:
        assert c.execute('SELECT count(*) AS n FROM code_generator_counters').fetchone()['n']==0


def test_counter_peek_unused_version_zero_adjustment_and_protected_retirement(client):
    row=create(client)
    path=f"{PATH}/{row['id']}/counter"
    state=client.get(path).json()
    assert state["next_number"]=="10" and state["version"]==0
    with db() as c:
        assert c.execute("SELECT count(*) AS n FROM code_generator_counters").fetchone()["n"]==0
    assert client.post(path+"/advance",json={"next_number":"501"},headers={"X-Change-Reason":"Imported series"}).status_code==428
    assert client.post(path+"/advance",json={"next_number":"501"},headers={"If-Match":"0"}).status_code==422
    response=client.post(path+"/advance",json={"next_number":"501"},headers={"If-Match":'W/"0"',"X-Change-Reason":"Imported series"})
    assert response.status_code==200,response.text
    assert response.json()["next_number"]=="501" and response.json()["version"]==1
    assert client.post(path+"/advance",json={"next_number":"601"},headers={"If-Match":"0","X-Change-Reason":"Stale import"}).status_code==412
    assert client.post(path+"/advance",json={"next_number":"500"},headers={"If-Match":"1","X-Change-Reason":"Wrong direction"}).status_code==422
    assert client.delete(f"{PATH}/{row['id']}",headers={"If-Match":"1","X-Change-Reason":"Try deletion"}).status_code==409
    assert client.post(f"{PATH}/{row['id']}/retire",headers={"If-Match":"1","X-Change-Reason":"Retire binding"}).status_code==200
    assert client.get(path).json()["next_number"]=="501"


def test_every_administration_route_denies_a_signed_in_nonadministrator(client):
    row=create(client)
    with db() as c:
        c.execute("UPDATE roles SET profile_id=(SELECT id FROM profiles WHERE code='INFO_GOV_OFFICER') WHERE id=1")
    calls=[("GET",PATH+"/effective?kind=record",None),("GET",PATH,None),("GET",f"{PATH}/{row['id']}",None),("POST",PATH,configuration()),
        ("PUT",f"{PATH}/{row['id']}",configuration()),("DELETE",f"{PATH}/{row['id']}",None),
        ("POST",f"{PATH}/{row['id']}/retire",None),("POST",f"{PATH}/preview",simulation()),
        ("GET",f"{PATH}/targets/primary?kind=record",None),("GET",f"{PATH}/targets/types?kind=record",None),
        ("GET",f"{PATH}/targets/fields?kind=record&type_id=1",None),
        ("GET",f"{PATH}/targets/types?kind=record&descending=true",None),
        ("GET",f"{PATH}/targets/fields?kind=record&type_id=1&descending=true",None),
        ("GET",f"{PATH}/{row['id']}/counters",None),
        ("GET",f"{PATH}/{row['id']}/counter?include_code=true",None),
        ("GET",f"{PATH}/{row['id']}/counter",None),("POST",f"{PATH}/{row['id']}/counter/advance",{"next_number":"501"})]
    for method,path,body in calls:
        response=client.request(method,path,json=body,headers={"If-Match":"1","X-Change-Reason":"Denied operation"})
        assert response.status_code==403,(method,path,response.text)


def test_definition_listing_filters_sorting_and_pages_remain_bounded(client,monkeypatch):
    with db() as c:
        actor(c)
        with c.cursor() as cursor:
            cursor.executemany("""INSERT INTO code_generators(name,kind,primary_field,pattern,max_code_length,enabled)
                VALUES(%s,'record','record_number','{SERIAL}',40,false)""",[(f"Series {i:03}",) for i in range(127)])
    assert client.get(PATH+"?limit=101").status_code==422
    seen=[]
    for offset in (0,50,100):
        parameters={"limit":50,"offset":offset,"q":"Series","enabled":"false"}
        page=measured_get(client,PATH,parameters,monkeypatch,"definitions") if offset==0 else client.get(PATH,params=parameters)
        assert page.status_code==200,page.text
        assert page.json()["total"]==127
        seen.extend(row["name"] for row in page.json()["items"])
    assert seen==[f"Series {i:03}" for i in range(127)]
    assert client.get(PATH,params={"q":"absent"}).json()=={"items":[],"total":0}
    assert client.get(PATH,params={"offset":150}).json()=={"items":[],"total":127}
    descending=client.get(PATH,params={"descending":"true","limit":2}).json()["items"]
    assert [item["name"] for item in descending]==["Series 126","Series 125"]


@pytest.mark.parametrize("location", ["assigned_location", "current_location"])
@pytest.mark.parametrize("enabled", [True, False])
def test_locations_are_ineligible_for_create_edit_preview_and_creation_intent(client, aggregation, location, enabled):
    row = create(client, kind="aggregation", primary_field="description")
    changes = {"kind": "aggregation", "primary_field": location, "enabled": enabled}
    for response in (
        client.post(PATH, json=configuration(**changes)),
        edit(client, row, **changes),
        client.post(PATH + "/preview", json=simulation(configuration=configuration(**changes))),
    ):
        assert response.status_code == 422, response.text
        detail = response.json()["detail"]
        assert (detail["code"], detail["field"]) == ("code_generator_invalid_target", "primary_field")
    assert client.get(f"{PATH}/{row['id']}").json() == row
    effective = client.get(PATH + "/effective", params={"kind": "aggregation"})
    assert {item["primary_field"] for item in effective.json()["items"]} == {"aggregation_number", "title", "description"}
    creation = client.post("/api/v1/aggregations", json={
        "classification_id": aggregation["classification_id"], "aggregation_number": "MANUAL", "title": "Files",
        location: "Room A", "generation_intent": {location: {"source": "generator", "generator_id": row["id"]}},
    })
    assert creation.status_code == 422, creation.text
    assert creation.json()["detail"]["field"] == "generation_intent"


def test_settings_administrator_can_select_definitions_without_business_or_type_edit_access(client, record):
    primary=client.get(PATH+"/targets/primary",params={"kind":"record"})
    assert primary.status_code==200,primary.text
    assert {item["key"] for item in primary.json()["items"]}=={"record_number","title","description"}
    assert set(primary.json()["source_keys"]) == {"record_number", "title", "description"}
    catalogue = client.get(PATH+"/targets/primary",params={"kind":"aggregation"}).json()
    assert {item["key"] for item in catalogue["items"]} == {"aggregation_number", "title", "description"}
    assert set(catalogue["source_keys"]) == {
        "aggregation_number","title","description","assigned_location","current_location"}
    with db() as c:
        actor(c)
        type_id=c.execute("INSERT INTO resource_types(kind,name) VALUES('record','Contract') RETURNING id").fetchone()["id"]
        text=c.execute("""INSERT INTO resource_type_fields(kind,type_id,name,display_order,data_type,max_length)
            VALUES('record',%s,'Contract number',1,'text',50) RETURNING id""",(type_id,)).fetchone()["id"]
        integer=c.execute("""INSERT INTO resource_type_fields(kind,type_id,name,display_order,data_type)
            VALUES('record',%s,'Year count',2,'integer') RETURNING id""",(type_id,)).fetchone()["id"]
        profile=c.execute("INSERT INTO profiles(code,name) VALUES('GENERATOR_SETTINGS_TEST','Generator settings only') RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO profile_privileges(profile_id,privilege_id) SELECT %s,id FROM privileges WHERE code='app.settings.manage'",(profile,))
        c.execute("UPDATE roles SET profile_id=%s WHERE id=1",(profile,))
    types=client.get(PATH+"/targets/types",params={"kind":"record","q":"Contract","descending":True})
    assert types.status_code==200,types.text
    assert types.json()["items"][0]["id"]==type_id
    fields=client.get(PATH+"/targets/fields",params={"kind":"record","type_id":type_id,"descending":True})
    assert fields.status_code==200,fields.text
    assert [f["id"] for f in fields.json()["items"]]==[text]
    row=create(client,primary_field=None,type_id=type_id,field_id=text,max_code_length=50)
    assert row["target_snapshot"]["field_name"]=="Contract number"
    assert client.get("/api/v1/event-history",params={"entity_type":"code_generator","entity_id":row["id"]}).status_code==403
    assert client.post(PATH,json=configuration(primary_field=None,type_id=type_id,field_id=integer)).status_code==422
    protected = create(client, primary_field="title", pattern="{PARENT_AGGREGATION_NUMBER}-{SERIAL}")
    denied = client.get(f"{PATH}/{protected['id']}/counter",params={
        'include_code':True,'parent_aggregation_id':record['aggregation_id']})
    assert denied.status_code==404,denied.text
    assert client.get(f"/api/v1/records/{record['id']}").status_code==404
    assert client.put(f"/api/v1/record-types/{type_id}",json={"name":"Unauthorized rename"},headers={"If-Match":"1"}).status_code==403


def test_type_and_field_selectors_page_past_one_hundred_and_keep_selected_values(client,monkeypatch):
    with db() as c:
        actor(c)
        with c.cursor() as cursor:
            cursor.executemany("INSERT INTO resource_types(kind,name) VALUES('record',%s)",[(f"Type {i:03}",) for i in range(125)])
        ids=c.execute("SELECT id FROM resource_types WHERE kind='record' ORDER BY name COLLATE \"C\",id").fetchall()
        chosen=ids[-1]["id"]
        with c.cursor() as cursor:
            cursor.executemany("""INSERT INTO resource_type_fields(kind,type_id,name,display_order,data_type,max_length)
                VALUES('record',%s,%s,%s,'text',60)""",[(chosen,f"Field {i:03}",i+1) for i in range(125)])
    for url,params in (("/targets/types",{"kind":"record"}),("/targets/fields",{"kind":"record","type_id":chosen})):
        values=[]
        for offset in (0,50,100):
            parameters={**params,"limit":50,"offset":offset}
            response=measured_get(client,PATH+url,parameters,monkeypatch,url.split("/")[-1]) if offset==0 else client.get(PATH+url,params=parameters)
            assert response.status_code==200,response.text
            assert response.json()["total"]==125
            values.extend(response.json()["items"])
        assert len({item["id"] for item in values})==125
        reverse=[]
        for repeat in range(3):
            response=measured_get(client,PATH+url,{**params,"limit":50,"offset":0,"descending":True},
                                 monkeypatch,f"{url.split('/')[-1]}-descending-{repeat}")
            assert [v["id"] for v in response.json()["items"]]==[v["id"] for v in values[::-1][:50]]
            if repeat==0:reverse.extend(response.json()["items"])
        for offset in (50,100):
            response=client.get(PATH+url,params={**params,"limit":50,"offset":offset,"descending":True})
            assert response.status_code==200,response.text
            reverse.extend(response.json()["items"])
        assert [v["id"] for v in reverse]==[v["id"] for v in values[::-1]]
        pinned=client.get(PATH+url,params={**params,"selected":values[0]["id"],"descending":True,"limit":2})
        assert [v["id"] for v in pinned.json()["items"]]==[values[0]["id"],values[-1]["id"]]
        assert client.get(PATH+url,params={**params,"q":"absent"}).json()=={"items":[],"total":0}
        selected=client.get(PATH+url,params={**params,"q":"absent","selected":values[-1]["id"],"limit":1})
        assert selected.status_code==200,selected.text
        assert [item["id"] for item in selected.json()["items"]]==[values[-1]["id"]]


def test_adjustment_is_specific_to_scope_and_full_month(client):
    row=create(client,scope="org_unit",pattern="{ORG_UNIT_CODE}/{YYYY}/{MM}/{SERIAL}",reset_frequency="monthly")
    path=f"{PATH}/{row['id']}/counter"
    key={"scope_kind":"org_unit","scope_id":7,"reset_frequency":"monthly","period_bucket":"2026-01-01"}
    response=client.post(path+"/advance",json={**key,"next_number":"501"},
        headers={"If-Match":"0","X-Change-Reason":"Continue January import"})
    assert response.status_code==200,response.text
    assert client.get(path,params=key).json()["next_number"]=="501"
    for other in ({**key,"scope_id":8},{**key,"period_bucket":"2027-01-01"}):
        result=client.get(path,params=other)
        assert result.status_code==200,result.text
        assert result.json()["next_number"]=="10" and result.json()["version"]==0
    assert client.get(path,params={**key,"period_bucket":"2026-01-02"}).status_code==422
    saved=client.get(f"{PATH}/{row['id']}/counters",params={"scope_kind":"org_unit"})
    assert saved.status_code==200,saved.text
    assert saved.json()["total"]==1 and saved.json()["items"][0]["next_number"]=="501"
    assert client.get(f"{PATH}/{row['id']}/counters",params={"scope_id":8}).json()=={"items":[],"total":0}
    with db() as c:
        assert c.execute("SELECT count(*) AS n FROM code_generator_counters").fetchone()["n"]==1


def test_counter_code_uses_real_scope_date_and_role_without_allocating(client, aggregation):
    generator = create(client, scope="classification", reset_frequency="yearly", padding_width=4,
        pattern="{{HR}}/{CLASSIFICATION_SCHEME_CODE}/{CLASSIFICATION_CODE}/{PARENT_AGGREGATION_NUMBER}/"
                "{ORG_UNIT_CODE}/{ROLE_CODE}/{YYYY}-{YY}-{MM}-{DD}/{DATE}/{SERIAL}")
    url = f"{PATH}/{generator['id']}/counter"
    key = dict(include_code=True, scope_kind="classification", scope_id=aggregation['classification_id'],
               reset_frequency="yearly", period_bucket="2004-01-01")
    incomplete = client.get(url,params=key)
    assert incomplete.status_code == 200, incomplete.text
    assert incomplete.json()['preview'] == {'fields':['parent_aggregation','role'],'code':None}
    params = {**key, 'parent_aggregation_id':aggregation['id'], 'role_id':1}
    result = client.get(url,params=params)
    assert result.status_code == 200, result.text
    with db() as c:
        data = c.execute("""SELECT s.code AS scheme,cl.code AS classification,u.code AS unit,r.code AS role
            FROM classifications cl JOIN classification_schemes s ON s.id=cl.classification_scheme_id
            JOIN roles r ON r.id=1 JOIN org_units u ON u.id=r.org_unit_id WHERE cl.id=%s""",
            (aggregation['classification_id'],)).fetchone()
        assert c.execute("SELECT count(*) AS n FROM code_generator_counters").fetchone()['n'] == 0
    assert result.json()['preview'] == dict(fields=['parent_aggregation','role'], date='2004-01-01',
        code=f"{{HR}}/{data['scheme']}/{data['classification']}/AGG-001/{data['unit']}/{data['role']}/2004-04-01-01/20040101/0010")
    mismatch = client.get(url,params={**params, 'scope_id':aggregation['classification_id']+1})
    assert mismatch.json()['preview']['issue'] == 'context_mismatch'


def test_classification_code_preview_needs_only_classification_and_year(client, aggregation):
    generator = create(client,kind='aggregation',primary_field='aggregation_number',scope='classification',
        pattern='{CLASSIFICATION_SCHEME_CODE}/{CLASSIFICATION_CODE}/{YYYY}/{SERIAL}',reset_frequency='yearly',
        start='1',padding_width=4)
    result=client.get(f"{PATH}/{generator['id']}/counter",params={'include_code':True,'scope_kind':'classification',
        'scope_id':aggregation['classification_id'],'reset_frequency':'yearly','period_bucket':'2026-01-01'})
    assert result.status_code==200,result.text
    assert result.json()['preview']=={'fields':[],'code':'TEST/TEST-01/2026/0001'}


def test_next_code_skips_occupied_number_and_refreshes_after_adjustment(client, record):
    generator = create(client, pattern='REC-{SERIAL}', start='1', increment='10', padding_width=3)
    url = f"{PATH}/{generator['id']}/counter"
    result = client.get(url,params={'include_code':True}).json()
    assert result['next_number']=='1' and result['preview']=={'code':'REC-011','fields':[],'available_serial':'11'}
    changed=client.post(url+'/advance',json={'next_number':'501'},
        headers={'If-Match':'0','X-Change-Reason':'Continue imported serials'})
    assert changed.status_code==200,changed.text
    assert client.get(url,params={'include_code':True}).json()['preview']['code']=='REC-501'


def test_audit_failure_rolls_back_api_creation_edit_and_adjustment(client):
    row=create(client)
    with db() as c:
        c.execute("""CREATE FUNCTION generator_route_audit_failure() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'generator audit fixture failure'; END $$""")
        c.execute("""CREATE TRIGGER generator_route_audit_failure BEFORE INSERT ON event_history
            FOR EACH ROW WHEN(NEW.entity_type='code_generator') EXECUTE FUNCTION generator_route_audit_failure()""")
    try:
        assert client.post(PATH,json=configuration(primary_field="title")).status_code>=400
        assert edit(client,row,name="Must roll back").status_code>=400
        assert client.post(f"{PATH}/{row['id']}/counter/advance",json={"next_number":"501"},
            headers={"If-Match":"0","X-Change-Reason":"Must roll back"}).status_code>=400
        assert client.get(f"{PATH}/{row['id']}").json()==row
        with db() as c:
            assert c.execute("SELECT count(*) AS n FROM code_generators").fetchone()["n"]==1
            assert c.execute("SELECT count(*) AS n FROM code_generator_counters").fetchone()["n"]==0
            assert c.execute("SELECT count(*) AS n FROM event_history WHERE entity_type='code_generator'").fetchone()["n"]==1
    finally:
        with db() as c:
            c.execute("DROP TRIGGER generator_route_audit_failure ON event_history")
            c.execute("DROP FUNCTION generator_route_audit_failure()")


def test_two_simultaneous_api_edits_cannot_overwrite_one_version(client):
    row=create(client)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures=[executor.submit(edit,client,row,name=name) for name in ("First rename","Second rename")]
        responses=[future.result(timeout=15) for future in futures]
    assert sorted(response.status_code for response in responses)==[200,412]
    with db() as c:
        assert c.execute("SELECT count(*) AS n FROM event_history WHERE entity_type='code_generator'").fetchone()["n"]==2


def test_counter_listing_reaches_every_saved_scope_with_server_pagination(client,monkeypatch):
    row=create(client,scope="org_unit",pattern="{ORG_UNIT_CODE}/{SERIAL}")
    with db() as c:
        actor(c)
        with c.cursor() as cursor:
            cursor.executemany("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket,last_serial)
                VALUES(%s,'org_unit',%s,'never','0001-01-01',10)""",[(row["id"],i) for i in range(1,126)])
    path=f"{PATH}/{row['id']}/counters"
    scopes=[]
    for offset in (0,50,100):
        parameters={"limit":50,"offset":offset}
        response=measured_get(client,path,parameters,monkeypatch,"counters") if offset==0 else client.get(path,params=parameters)
        assert response.status_code==200,response.text
        assert response.json()["total"]==125
        scopes.extend(item["scope_id"] for item in response.json()["items"])
        assert all(item["next_number"]=="20" for item in response.json()["items"])
    assert scopes==list(range(1,126))


def test_saved_counter_page_looks_up_only_its_distinct_parent_labels(client, aggregation, monkeypatch):
    child = client.post("/api/v1/aggregations", json={
        "parent_aggregation_id": aggregation["id"], "aggregation_number": "CHILD", "title": "Child files",
    })
    assert child.status_code == 201, child.text
    parents = [aggregation, child.json()]
    row = create(client, scope="parent_aggregation", pattern="{PARENT_AGGREGATION_NUMBER}/{YYYY}/{SERIAL}",
                 reset_frequency="yearly")
    with db() as c:
        actor(c)
        # One older organizational-unit series and two years for each parent.
        # The same numeric ID can identify a unit and a parent.
        c.execute("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket)
                     VALUES (%s,'org_unit',%s,'never','0001-01-01')""", (row["id"], aggregation["owning_org_unit_id"]))
        c.cursor().executemany("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket)
            VALUES (%s,'parent_aggregation',%s,'yearly',%s)""",
            [(row["id"], parent["id"], f"{year}-01-01") for parent in parents for year in (2025, 2026)])
        missing_id = child.json()["id"] + 100
        c.execute("""INSERT INTO code_generator_counters(generator_id,scope_kind,scope_id,reset_frequency,period_bucket)
                     VALUES (%s,'parent_aggregation',%s,'yearly','2025-01-01')""", (row["id"], missing_id))

    parent_lookups = []
    original = psycopg.Cursor.execute

    def capture(cursor, query, params=None, *args, **kwargs):
        if isinstance(query, str) and "authorized_aggregations" in query:
            parent_lookups.append(params)
        return original(cursor, query, params, *args, **kwargs)

    monkeypatch.setattr(psycopg.Cursor, "execute", capture)
    path = f"{PATH}/{row['id']}/counters"
    for params in ({"limit": 1}, {"offset": 6}, {"scope_kind": "classification"}):
        response = client.get(path, params=params)
        assert response.status_code == 200, response.text
        assert all("parent_aggregation" not in item for item in response.json()["items"])
    assert parent_lookups == []

    response = client.get(path, params={"limit": 4})
    assert response.status_code == 200, response.text
    page = response.json()
    assert page["total"] == 6
    unit, first, again, second = page["items"]
    assert "org_unit" in unit and "parent_aggregation" not in unit
    for item, parent in zip((first, again, second), (parents[0], parents[0], parents[1])):
        assert item["parent_aggregation"] == {"aggregation_number": parent["aggregation_number"], "title": parent["title"]}
    assert [item["period_bucket"] for item in (first, again, second)] == ["2025-01-01", "2026-01-01", "2025-01-01"]
    assert parent_lookups == [([parent["id"] for parent in parents],)]
    last = client.get(path, params={"offset": 5}).json()["items"]
    assert len(last) == 1 and last[0]["scope_id"] == missing_id and "parent_aggregation" not in last[0]


def test_saved_classification_counters_show_localized_identity_and_keep_missing_scopes(client):
    row = create(client, scope="classification", reset_frequency="yearly", start="2",
                 pattern="{CLASSIFICATION_SCHEME_CODE}-{CLASSIFICATION_CODE}/{YYYY}/{SERIAL}")
    with db() as c:
        actor(c, reason="Prepare saved classifications")
        c.execute("""UPDATE classifications SET translations='{"ar":{"title":"التصنيف التجريبي"}}'
                     WHERE id=1""")
        c.execute("""INSERT INTO code_generator_counters
            (generator_id,scope_kind,scope_id,reset_frequency,period_bucket,last_serial)
            SELECT %s,'classification',id,'yearly','2026-01-01',2 FROM (VALUES (1),(45)) scopes(id)""",
            (row["id"],))
    path = f"{PATH}/{row['id']}/counters"
    saved = client.get(path).json()
    assert saved["total"] == 2
    known, missing = saved["items"]
    assert known["classification"] == {"scheme_code":"TEST","code":"TEST-01","title":"Test Classification"}
    assert known["last_serial"] == "2" and known["period_bucket"] == "2026-01-01"
    assert missing["scope_id"] == 45 and "classification" not in missing
    preference = client.get("/api/v1/preferences").json()
    changed = client.put("/api/v1/preferences", headers={"If-Match":str(preference["version"])},
                         json={"language_tag":"ar","working_timezone":"Asia/Dubai"})
    assert changed.status_code == 200, changed.text
    assert client.get(path).json()["items"][0]["classification"]["title"] == "التصنيف التجريبي"


def test_retired_parent_counters_check_current_view_access_and_unit_names_follow_language(client, aggregation):
    def saved_counter(scope, placeholder, identity):
        generator = create(client, name=f"{scope} series", scope=scope, pattern=placeholder+"/{SERIAL}")
        path = f"{PATH}/{generator['id']}"
        advanced = client.post(path+"/counter/advance",
            json={"scope_kind":scope, "scope_id":identity, "next_number":"50"},
            headers={"If-Match":"0", "X-Change-Reason":"Continue existing series"})
        assert advanced.status_code == 200, advanced.text
        retired = client.post(path+"/retire", headers={"If-Match":"1","X-Change-Reason":"Replace series"})
        assert retired.status_code == 200, retired.text
        return path+"/counters"

    parent_path = saved_counter("parent_aggregation", "{PARENT_AGGREGATION_NUMBER}", aggregation["id"])
    unit_path = saved_counter("org_unit", "{ORG_UNIT_CODE}", aggregation["owning_org_unit_id"])
    assert client.get(parent_path).json()["items"][0]["parent_aggregation"] == {
        "aggregation_number": aggregation["aggregation_number"], "title": aggregation["title"]}
    assert client.get(unit_path).json()["items"][0]["org_unit"] == {"code":"test-root", "name":"Test Root"}
    with db() as c:
        actor(c, reason="Verify currently permitted counter labels")
        c.execute("""UPDATE org_units SET translations='{"ar":{"name":"وحدة الاختبار"}}' WHERE id=%s""",
                  (aggregation["owning_org_unit_id"],))
        profile = c.execute("""INSERT INTO profiles(code,name) VALUES('COUNTER_SETTINGS','Counter settings')
                               RETURNING id""").fetchone()["id"]
        c.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
                     SELECT %s,id FROM privileges WHERE code='app.settings.manage'""", (profile,))
        c.execute("UPDATE roles SET profile_id=%s WHERE id=1", (profile,))
    preference = client.get("/api/v1/preferences").json()
    changed = client.put("/api/v1/preferences", headers={"If-Match":str(preference["version"])},
                         json={"language_tag":"ar","working_timezone":"Asia/Dubai"})
    assert changed.status_code == 200, changed.text
    assert client.get(unit_path).json()["items"][0]["org_unit"] == {"code":"test-root", "name":"وحدة الاختبار"}
    assert client.get(f"/api/v1/aggregations/{aggregation['id']}").status_code == 404
    hidden = client.get(parent_path)
    assert hidden.status_code == 200 and hidden.json()["total"] == 1
    assert "parent_aggregation" not in hidden.json()["items"][0]
    assert aggregation["title"] not in hidden.text and aggregation["aggregation_number"] not in hidden.text


@pytest.mark.parametrize("kind", ["record", "aggregation"])
@pytest.mark.parametrize("operation", ["delete", "change_type"])
def test_retirement_protects_fields_and_preserves_history(client, kind, operation):
    types = f"/api/v1/{kind}-types"
    owner = client.post(types, json={"name": "Employee file"}).json()
    fields = f"{types}/{owner['id']}/fields"
    field = client.post(fields, json={"name": "Employee code", "data_type": "text", "max_length": 40},
                        headers={"If-Match": str(owner["version"])}).json()
    path = f"{fields}/{field['id']}"
    headers = {"If-Match": str(field["type_version"]), "X-Change-Reason": "Change field definition"}
    target = dict(kind=kind, field_id=field["id"], type_id=owner["id"], primary_field=None, max_code_length=40)
    first = create(client, name="Current numbering", **target)
    second = create(client, name="Previous numbering", enabled=False, **target)

    def change():
        if operation == "delete":
            return client.delete(path, headers=headers)
        return client.put(path, json={"name": "Employee code", "data_type": "integer"}, headers=headers)

    def retire(row):
        return client.post(f"{PATH}/{row['id']}/retire",
                           headers={"If-Match": str(row["version"]), "X-Change-Reason": "Series closed"})

    blocked = change()
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["detail"]["parameters"] == {
        "field": "Employee code", "generators": "Current numbering, Previous numbering"}
    endpoint = f"{PATH}/{first['id']}/retire"
    assert client.post(endpoint, headers={"If-Match": "1"}).status_code == 422
    assert client.post(endpoint, headers={"If-Match": "2", "X-Change-Reason": "Stale"}).status_code == 412
    assert retire(first).json()["status"] == "retired"
    assert change().json()["detail"]["parameters"]["generators"] == second["name"]
    assert retire(second).json()["status"] == "retired"
    replacement = create(client, name="Replacement", **target)
    assert change().json()["detail"]["parameters"]["generators"] == "Replacement"
    assert retire(replacement).status_code == 200
    changed = change()
    assert changed.status_code in {200, 204}, changed.text
    assert client.get(PATH, params={"retired": True}).json()["total"] == 3
    assert client.get(PATH, params={"enabled": False}).json()["total"] == 0
    for row in (first, second):
        saved = client.get(f"{PATH}/{row['id']}").json()
        assert saved["target_snapshot"] == row["target_snapshot"]
        assert saved["pattern"] == row["pattern"] and saved["status"] == "retired"
        advance = client.post(f"{PATH}/{row['id']}/counter/advance", json={"next_number": "200"},
                              headers={"If-Match": "0", "X-Change-Reason": "Already retired"})
        assert advance.status_code == 409, advance.text
    with db() as c:
        for row in (first, second):
            events = c.execute("""SELECT * FROM event_history WHERE entity_type='code_generator'
                                  AND entity_id=%s ORDER BY id""", (row["id"],)).fetchall()
            assert len(events) == 2
            event = events[-1]
            assert event["before_state"]["status"] == row["status"]
            assert event["after_state"]["status"] == "retired" and event["reason"] == "Series closed"
            assert event["actor_user_id"] and "status" in event["changed_fields"]
        assert c.execute("""SELECT operation FROM event_history WHERE entity_type='resource_type_field'
                            AND entity_id=%s ORDER BY id DESC LIMIT 1""", (field["id"],)).fetchone()["operation"] == (
            "DELETE" if operation == "delete" else "UPDATE")


def test_replacement_skips_issued_record_number_and_preserves_retired_counter(client, aggregation):
    original = create(client)
    def make_record(title):
        result = client.post("/api/v1/records", json={"aggregation_id": aggregation["id"], "title": title})
        assert result.status_code == 201, result.text
        return result.json()

    first = make_record("First employee")
    assert first["record_number"] == "FIN/10"
    retired = client.post(f"{PATH}/{original['id']}/retire",
                          headers={"If-Match": "1", "X-Change-Reason": "Replace series"})
    assert retired.status_code == 200, retired.text
    replacement = create(client, name="Replacement series")
    assert make_record("Second employee")["record_number"] == "FIN/20"
    assert client.get(f"/api/v1/records/{first['id']}").json()["record_number"] == "FIN/10"
    old = client.get(f"{PATH}/{original['id']}/counters").json()["items"]
    new = client.get(f"{PATH}/{replacement['id']}/counters").json()["items"]
    assert [r["last_serial"] for r in old] == ["10"]
    assert [r["last_serial"] for r in new] == ["20"]
