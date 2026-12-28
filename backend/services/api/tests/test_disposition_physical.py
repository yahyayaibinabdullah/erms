"""Phase 19: canonical disposable database; workflow authorization and confirmations remain required."""
from uuid import uuid4
import pytest
import psycopg
from fastapi import HTTPException
from backend.services.api.disposition import physical,documents,artifacts
from backend.services.api.application_settings import load_snapshot
from backend.services.api.content_storage import stage_governed_upload
from backend.services.api.tests.test_disposition_external import prepared,generate,decision
from backend.services.api.tests.test_disposition_review import db,task,claim
from backend.services.api.tests.test_disposition_membership import actor,job_version
from backend.services.api.tests.test_disposition_artifacts import uploaded

@pytest.fixture(autouse=True)
def renderer(monkeypatch):
    from tools.preview_disposition import preview_pdf
    monkeypatch.setattr(documents.engine,'render',lambda *a:(preview_pdf(),{'renderer':'test'}))
    with db() as c:security=c.execute('SELECT id,prevents_disposition FROM security_levels').fetchall()
    try:yield
    finally:
        with db() as c:
            for row in security:c.execute('UPDATE security_levels SET prevents_disposition=%s WHERE id=%s',(row['prevents_disposition'],row['id']))


def approved(c):
    job,root,mgr,rid=prepared(c);generate(c,job,mgr,rid);result=decision(c,job)
    c.commit();actor(c)
    return job,root,mgr,result


def report(c,job,mgr,key=None):
    return physical.generate_report(c,job_id=job['id'],expected_version=job_version(c,job['id']),command_id=key or uuid4(),acting_role_id=mgr,settings=load_snapshot(c),connection_factory=db)


def confirmation(c,job,mgr,key=None,ref='PHYS/2026/1',successful=True):
    t=task(c,job['id']);key=key or uuid4()
    with stage_governed_upload(uploaded(b'Physical certificate'),load_snapshot(c),connection_factory=db) as staged:
        return physical.confirm(c,task_id=t['id'],expected_version=job_version(c,job['id']),task_version=t['version'],successful=successful,certificate_reference=ref,staged=staged,preview=artifacts.destination_token(artifacts.destination(c,job['id'],'physical_destruction_certificate')),acting_role_id=mgr,command_id=key)


def test_routes_all_hierarchy_and_report_versions_keep_snapshots(client):
    with db() as c:
        job,root,mgr,result=approved(c)
        assert result['workflow_stage']=='physical_destruction'
        assert task(c,job['id'])['task_type']=='physical_destruction'
        first=report(c,job,mgr);c.commit();actor(c)
        old=artifacts.document(c,job['id'],first['id']);assert old['origin']=='generated'
        key=uuid4();second=report(c,job,mgr,key);assert report(c,job,mgr,key)==second
        new=artifacts.document(c,job['id'],second['id'])
        assert old['provenance']['snapshot']['fields']['report.version']==1
        assert new['provenance']['snapshot']['fields']['report.version']==2
        assert new['classification_id']==old['classification_id']
        listed=artifacts.page(c,job['id'],limit=25,offset=0,sort='evidence_version')['items']
        reports=[d for d in listed if d['document_type']=='physical_preparation_report']
        assert [d['evidence_version'] for d in reports]==[2,1] and reports[0]['is_current'] and not reports[1]['is_current']
        assert c.execute("SELECT to_regprocedure('disposition_private.physical_execution_released()') IS NULL yes").fetchone()['yes']


def test_release_gate_missing_confirmation_and_exact_retry(client):
    with db() as c:
        job,root,mgr,_=approved(c);report(c,job,mgr);claim(c,job);c.commit();actor(c)
        c.commit();actor(c)
        with pytest.raises(HTTPException),c.transaction():confirmation(c,job,mgr,successful=False)
        t=task(c,job['id']);version=job_version(c,job['id']);key=uuid4();dest=artifacts.destination_token(artifacts.destination(c,job['id'],'physical_destruction_certificate'))
        args=dict(task_id=t['id'],expected_version=version,task_version=t['version'],successful=True,certificate_reference='REF / ١',preview=dest,acting_role_id=mgr,command_id=key)
        for _ in range(2):
            with stage_governed_upload(uploaded(b'certificate'),load_snapshot(c),connection_factory=db) as staged:out=physical.confirm(c,staged=staged,**args)
        row=c.execute('SELECT * FROM disposition_physical_confirmations WHERE id=%s',(out['id'],)).fetchone()
        assert row['confirmed_by_user_id']==1 and row['confirmation_version']==1 and row['successful']
        assert row['physical_scope']['aggregations'] or row['physical_scope']['records']
        assert c.execute('SELECT count(*) n FROM disposition_physical_confirmations').fetchone()['n']==1
        with pytest.raises(psycopg.Error,match='physical_immutable|protected_operation_required'),c.transaction():c.execute("UPDATE disposition_physical_confirmations SET certificate_reference='wrong'")


def test_physical_task_reassignment_leaves_managers_inbox_but_keeps_job_management(client):
    from backend.services.api.disposition import workflow,workspace
    from backend.services.api.tests.test_disposition_workflow import person,act
    with db() as c:
        job,root,mgr,_=approved(c)
        claim(c,job)
        other=person(c,'Replacement physical operator')
        c.execute('INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)',(other,mgr))
        current=task(c,job['id'])
        assert current['task_type']=='physical_destruction'
        assert workflow.tasks(c,limit=25,offset=0,job_id=job['id'])['total']==1
        act(c,current,'reassign',mgr,other)
        assert workflow.tasks(c,limit=25,offset=0,job_id=job['id'])=={'items':[],'total':0}
        assert 'reassign' in workspace.read(c,job['id'])['actions']
        actor(c,other)
        page=workflow.tasks(c,limit=25,offset=0,job_id=job['id'])
        assert page['total']==1 and page['items'][0]['claimed_by_user_id']==other

@pytest.mark.parametrize('mode,stage',[('digital','digital_destruction'),('physical','physical_destruction'),('mixed','physical_destruction'),('physical_descendant','physical_destruction'),('physical_record','physical_destruction')])
def test_routing_uses_every_item_not_just_roots(client,monkeypatch,mode,stage):
    from backend.services.api.tests.test_disposition_approval import manager,reach_manager,approve
    from backend.services.api.tests.test_disposition_artifacts import configure,root as destination_root
    from backend.services.api.tests import test_disposition_workflow as fixtures
    from backend.services.api.disposition.eligibility import worker_actor,evaluate_root
    def media_ready(c):
        medium=mode if mode in ('digital','physical','mixed') else 'digital'
        root=c.execute("INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,date_opened,medium) VALUES(%s,'Media root',1,1,'1900-01-01',%s) RETURNING id",(str(uuid4()),medium)).fetchone()['id']
        child_medium='physical' if mode=='physical_descendant' else medium
        if mode=='physical_descendant':
            # Legacy import fixture only; current capture disallows this mix.
            c.execute('SET CONSTRAINTS ALL IMMEDIATE');c.execute('ALTER TABLE aggregations DISABLE TRIGGER aggregations_enforce_medium_hierarchy')
        try:child=c.execute("INSERT INTO aggregations(parent_aggregation_id,aggregation_number,title,medium) VALUES(%s,%s,'Descendant',%s) RETURNING id",(root,str(uuid4()),child_medium)).fetchone()['id']
        finally:
            if mode=='physical_descendant':c.execute('SET CONSTRAINTS ALL IMMEDIATE');c.execute('ALTER TABLE aggregations ENABLE TRIGGER aggregations_enforce_medium_hierarchy')
        record_medium='physical' if mode=='physical_record' else child_medium
        if mode=='physical_record':c.execute('SET CONSTRAINTS ALL IMMEDIATE');c.execute('ALTER TABLE records DISABLE TRIGGER records_enforce_medium_hierarchy')
        try:record=c.execute("INSERT INTO records(aggregation_id,record_number,title,medium) VALUES(%s,%s,'Record',%s) RETURNING id",(child,str(uuid4()),record_medium)).fetchone()['id']
        finally:
            if mode=='physical_record':c.execute('SET CONSTRAINTS ALL IMMEDIATE');c.execute('ALTER TABLE records ENABLE TRIGGER records_enforce_medium_hierarchy')
        c.execute('SET CONSTRAINTS ALL DEFERRED')
        c.execute("INSERT INTO aggregation_retention_rules(aggregation_id,current_period_years,intermediate_period_years,final_disposition,justification) VALUES(%s,5,0,'destruction','Isolated medium acceptance')",(root,))
        c.execute("UPDATE aggregations SET date_closed='2020-01-01' WHERE id=%s",(root,));worker_actor(c);evaluate_root(c,root);actor(c)
        return root,child,record
    monkeypatch.setattr(fixtures,'ready',media_ready)
    with db() as c:
        job,root,mgr=manager(c,'simplified');configure(c);destination_root(c)
        reach_manager(c,job,'simplified');rid=approve(c,job,mgr)['round_id'];generate(c,job,mgr,rid)
        out=decision(c,job);assert out['workflow_stage']==stage
        scope=c.execute('SELECT disposition_private.physical_scope(%s) s',(job['id'],)).fetchone()['s']
        if mode.startswith('physical_'):assert not any(x['id']==root for x in scope['aggregations'])
        assert c.execute('SELECT disposition_private.has_digital_material(%s) yes',(job['id'],)).fetchone()['yes']==(mode!='physical')


@pytest.mark.parametrize('kind',['vital','aggregation_link','record_link'])
def test_prework_check_rechecks_blockers_even_on_retried_check(client,kind):
    from backend.services.api.tests.test_disposition_eligibility import link,unit
    with db() as c:
        job,root,mgr,_=approved(c);report(c,job,mgr);claim(c,job);c.commit();actor(c)
        t=task(c,job['id']);args=dict(task_id=t['id'],expected_version=job_version(c,job['id']),task_version=t['version'],acting_role_id=mgr,command_id=uuid4())
        assert physical.check_work(c,**args)['authorized'];c.commit();actor(c)
        if kind=='vital':
            c.execute("SELECT set_config('app.vital_status_change_authorized','authorized',true)")
            c.execute('UPDATE aggregations SET is_vital=true WHERE id=%s',(root,))
        else:
            outside,*_,record=unit(c)
            if kind=='aggregation_link':link(c,'aggregation',root,outside)
            else:
                own=c.execute('SELECT id FROM records WHERE aggregation_id IN (SELECT disposition_private.unit_ids(%s)) LIMIT 1',(root,)).fetchone()['id']
                link(c,'record',own,record)
        c.commit();actor(c)
        with pytest.raises(psycopg.Error,match='physical_blocked'),c.transaction():physical.check_work(c,**args)
        before=c.execute('SELECT count(*) n FROM records').fetchone()['n']
        with pytest.raises(psycopg.Error,match='physical_blocked'),c.transaction():confirmation(c,job,mgr)
        assert c.execute('SELECT count(*) n FROM records').fetchone()['n']==before
        assert not c.execute('SELECT 1 FROM disposition_physical_confirmations').fetchone()


def test_confirmation_correction_preserves_original_and_later_failure_rolls_everything_back(client):
    from backend.services.api.disposition.commands import execute_command
    with db() as c:
        job,root,mgr,_=approved(c);report(c,job,mgr);claim(c,job);c.commit();actor(c)
        before=c.execute('SELECT count(*) n FROM records').fetchone()['n']
        with pytest.raises(RuntimeError),c.transaction():
            confirmation(c,job,mgr);raise RuntimeError('Simulated final outcome failure')
        assert c.execute('SELECT count(*) n FROM records').fetchone()['n']==before
        assert not c.execute('SELECT 1 FROM disposition_physical_confirmations').fetchone()
        out=confirmation(c,job,mgr);c.commit();actor(c)
        original=c.execute('SELECT * FROM disposition_physical_confirmations').fetchone()
        with stage_governed_upload(uploaded(b'Corrected certificate'),load_snapshot(c),connection_factory=db) as staged:
            result=artifacts.correct(c,job_id=job['id'],document_id=out['certificate_document_id'],expected_version=job_version(c,job['id']),command_id=uuid4(),acting_role_id=mgr,reason='Correct an attachment without rewriting physical truth',staged=staged,preview=artifacts.destination(c,job['id'],'physical_destruction_certificate'))
        assert result['evidence_version']==2 and c.execute('SELECT * FROM disposition_physical_confirmations').fetchone()==original
        with pytest.raises(psycopg.Error,match='physical_recovery_required|invalid_stage_transition'),c.transaction():
            execute_command(c,command_id=uuid4(),operation='review_decide',payload={'job_id':job['id'],'decision':'rejected'},acting_role_id=mgr,reason='Must not reopen destroyed physical scope',apply=lambda x:(x.execute("UPDATE disposition_jobs SET workflow_stage='officer_correction' WHERE id=%s",(job['id'],)),{})[1])


def test_duplicate_reference_is_global_and_does_not_save_second_evidence(client):
    with db() as c:
        first,*_=approved(c)
        mgr=c.execute("SELECT id FROM roles WHERE profile_id=(SELECT id FROM profiles WHERE code='INFO_GOV_MGR') ORDER BY id LIMIT 1").fetchone()['id']
        report(c,first,mgr);claim(c,first);c.commit();actor(c);confirmation(c,first,mgr);c.commit();actor(c)
        from backend.services.api.tests.test_disposition_membership import setup,ready,admit
        from backend.services.api.tests.test_disposition_approval import reach_manager,approve
        second=setup(c);new_root,*_=ready(c);admit(c,second['id'],[new_root]);reach_manager(c,second,'simplified');rid=approve(c,second,mgr)['round_id'];generate(c,second,mgr,rid);decision(c,second,number='External 2');c.commit();actor(c)
        report(c,second,mgr);claim(c,second);c.commit();actor(c)
        before=c.execute('SELECT count(*) n FROM records').fetchone()['n']
        with pytest.raises(psycopg.Error,match='physical_reference_used'),c.transaction():confirmation(c,second,mgr)
        assert c.execute('SELECT count(*) n FROM records').fetchone()['n']==before
        assert c.execute('SELECT count(*) n FROM disposition_physical_confirmations').fetchone()['n']==1


def test_concurrent_relationship_commit_is_seen_before_authorizing_work(client):
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue
    from backend.services.api.tests.test_disposition_eligibility import unit,link,wait_for_waiter
    with db() as c:
        job,root,mgr,_=approved(c);report(c,job,mgr);claim(c,job)
        outside,*_=unit(c);t=task(c,job['id']);v=job_version(c,job['id'])
    started=Queue()
    def check():
        with db() as c:
            actor(c);started.put(c.info.backend_pid)
            try:physical.check_work(c,task_id=t['id'],expected_version=v,task_version=t['version'],acting_role_id=mgr,command_id=uuid4())
            except psycopg.Error as error:return error.diag.message_primary
    with ThreadPoolExecutor(max_workers=1) as pool:
        with db() as mutation:
            actor(mutation);link(mutation,'aggregation',root,outside)
            future=pool.submit(check);wait_for_waiter(mutation,started.get(timeout=5));mutation.commit()
        assert future.result(timeout=10)=='disposition_physical_blocked'


def collection_boxes(c,root):
    from .physical_storage_fixture import shelves
    (shelf,address),=shelves(c,'SH01')
    site=c.execute('SELECT site_id FROM spaces WHERE id=%s',(shelf,)).fetchone()['site_id']
    boxes=[c.execute('INSERT INTO physical_boxes(site_id) VALUES(%s) RETURNING id,code',(site,)).fetchone()
           for _ in range(2)]
    c.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Collection test',true)")
    c.execute('UPDATE physical_boxes SET current_space_id=%s,assigned_space_id=%s WHERE site_id=%s',(shelf,shelf,site))
    c.execute('''UPDATE aggregations SET current_space_id=%s,assigned_space_id=%s,current_box_id=%s,assigned_box_id=%s
                 WHERE id=%s''',(shelf,shelf,boxes[0]['id'],boxes[0]['id'],root))
    return site,shelf,address,boxes


def test_report_uses_each_location_source_and_hides_restricted_boxes(client):
    from .test_phase7_mutation_authorization import _grant_principal
    from backend.services.api.disposition.document_snapshots import capture
    _,admin=_grant_principal({'spaces.administer'})
    with db() as c:
        job,root,mgr,_=approved(c)
        site,shelf,address,(home,other)=collection_boxes(c,root)
        child=c.execute('SELECT id FROM aggregations WHERE parent_aggregation_id=%s',(root,)).fetchone()['id']
        c.execute('UPDATE aggregations SET current_space_id=%s,current_box_id=%s WHERE id=%s',(shelf,other['id'],child))
        c.commit();actor(c)
        saved=report(c,job,mgr)
        snapshot=artifacts.document(c,job['id'],saved['id'])['provenance']['snapshot']
        rows=snapshot['aggregations']
        assert len(rows)==3 and all(r['aggregation.current_location']==address for r in rows)
        assert all(r['aggregation.assigned_box']==home['code'] for r in rows)
        assert [r['aggregation.current_box'] for r in rows]==[home['code'],other['code'],other['code']]
        assert rows[0]['aggregation.assigned_note']=='—'
        assert all(address in r['aggregation.assigned_note'] for r in rows[1:])
        c.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Unpack',true)")
        c.execute('UPDATE aggregations SET current_box_id=NULL WHERE id=%s',(child,))
        items=capture(c,job['id'],include_boxes=True)['aggregations']
        assert all(a['current_box'] is None and a['assigned_box']==home['code'] for a in items if a['id']!=root)
        pending=c.execute('INSERT INTO physical_boxes(site_id) VALUES(%s) RETURNING id,code',(site,)).fetchone()
        c.execute('UPDATE aggregations SET current_space_id=NULL,current_box_id=%s WHERE id=%s',(pending['id'],child))
        items=capture(c,job['id'],include_boxes=True)['aggregations']
        assert all(a['current_location']=='Awaiting box placement' and a['current_box']==pending['code']
                   and a['assigned_box']==home['code'] for a in items if a['id']!=root)
        assert artifacts.document(c,job['id'],saved['id'])['provenance']['snapshot']==snapshot
        c.execute("INSERT INTO space_site_grants(site_id,role_id,permission_code) VALUES(%s,%s,'spaces.administer')",(site,admin))
        c.execute('DELETE FROM space_site_grants WHERE site_id=%s AND role_id=1',(site,))
        items=capture(c,job['id'],include_boxes=True)['aggregations']
        assert all(a[k] is None for a in items for k in ('current_box','assigned_box','current_location','assigned_location'))


@pytest.mark.parametrize('change',['address','box'])
def test_location_change_during_render_rejects_stale_report_without_record(client,monkeypatch,change):
    from tools.preview_disposition import preview_pdf
    with db() as c:
        job,root,mgr,_=approved(c)
        if change=='box':
            _,_,_,(_,other_box)=collection_boxes(c,root)
        before=c.execute('SELECT count(*) n FROM records').fetchone()['n'];c.commit();actor(c)
        def render(*args):
            with db() as other:
                actor(other);other.execute("SELECT set_config('app.location_change_authorized','authorized',true)")
                from .physical_storage_fixture import shelves
                if change=='box':
                    other.execute("UPDATE aggregations SET current_box_id=%s WHERE id=%s",(other_box['id'],root))
                else:
                    (shelf,_),=shelves(other,"SH02")
                    other.execute("UPDATE aggregations SET assigned_space_id=%s WHERE id=%s",(shelf,root))
            return preview_pdf(),{}
        monkeypatch.setattr(documents.engine,'render',render)
        with pytest.raises(HTTPException) as error,c.transaction():report(c,job,mgr)
        assert error.value.detail['code']=='disposition_physical_report_stale'
        assert c.execute('SELECT count(*) n FROM records').fetchone()['n']==before
        assert not c.execute("SELECT 1 FROM disposition_job_documents WHERE document_type='physical_preparation_report'").fetchone()


def test_deep_hierarchy_counts_are_nonrecursive_and_nonoverlapping():
    from backend.services.api.disposition.document_snapshots import physical_rows
    aggs=[dict(id=i,parent_aggregation_id=i-1 if i>1 else None,classification_id=1,classification_code='A',classification_title='Class',aggregation_number=str(i),title='Nested',medium='physical',owner='Unit',assigned_location=None,current_location=None) for i in range(1,3001)]
    rows,totals,_=physical_rows({'aggregations':aggs,'records':[{'id':1,'aggregation_id':3000,'medium':'mixed'}]})
    assert len(rows)==3000 and totals['physical_aggregations']==3000 and totals['mixed_records']==1
    root=next(r for r in rows if r['aggregation.identifier']=='1')
    assert root['aggregation.descendants.physical_aggregations']==2999 and root['aggregation.descendants.mixed_records']==1


def test_every_eligible_manager_queue_receives_one_task_and_confirm_closes_siblings(client):
    from backend.services.api.tests.test_disposition_workflow import role
    with db() as c:
        job,root,mgr,rid=prepared(c);other=role(c,'other-physical-manager','INFO_GOV_MGR');generate(c,job,mgr,rid);decision(c,job);c.commit();actor(c)
        tasks=c.execute("SELECT * FROM disposition_tasks WHERE job_id=%s AND task_type='physical_destruction' ORDER BY id",(job['id'],)).fetchall()
        assert {t['destination_role_id'] for t in tasks}=={mgr,other}
        report(c,job,mgr)
        # claim() chooses the newest offered queue; use its actual Manager role.
        claim(c,job);c.commit();actor(c)
        confirmation(c,job,other)
        states=[r['task_state'] for r in c.execute("SELECT task_state FROM disposition_tasks WHERE job_id=%s AND task_type='physical_destruction' ORDER BY id",(job['id'],))]
        assert sorted(states)==['cancelled','completed']
        assert c.execute('SELECT count(*) n FROM disposition_physical_confirmations').fetchone()['n']==1


def test_report_and_certificate_use_different_current_governed_destinations(client):
    from backend.services.api.tests.test_disposition_artifacts import configure,root as destination_root
    with db() as c:
        job,root,mgr,_=approved(c)
        other=c.execute("INSERT INTO classifications(classification_scheme_id,code,title,is_terminal) VALUES(1,'REPORTS','Generated reports',true) RETURNING id").fetchone()['id']
        dest=destination_root(c,other);configure(c,evidence=1,reports=other);c.commit();actor(c)
        report_doc=artifacts.document(c,job['id'],report(c,job,mgr)['id'])
        assert report_doc['classification_id']==other and report_doc['aggregation_id']==dest
        claim(c,job);c.commit();actor(c)
        cert=artifacts.document(c,job['id'],confirmation(c,job,mgr)['certificate_document_id'])
        assert cert['classification_id']==1 and cert['aggregation_id']!=dest and cert['origin']=='uploaded'


def test_http_operational_release_and_missing_file_never_save_evidence(client):
    with db() as c:
        job,root,mgr,_=approved(c);report(c,job,mgr);claim(c,job);t=task(c,job['id']);v=job_version(c,job['id'])
        token=artifacts.destination_token(artifacts.destination(c,job['id'],'physical_destruction_certificate'))
        before=c.execute('SELECT count(*) n FROM records').fetchone()['n']
    path=f"/api/v1/disposition/tasks/{t['id']}/physical-confirmation"
    data={'command_id':str(uuid4()),'acting_role_id':str(mgr),'task_version':str(t['version']),'successful':'true','certificate_reference':'REF','destination_token':token}
    headers={'If-Match':str(v),'X-CSRF-Token':client.cookies.get('erms_csrf')}
    assert client.post(path,data=data,headers=headers).status_code==422
    response=client.post(path,data=data,files={'file':('certificate.pdf',b'Certificate','application/pdf')},headers=headers)
    assert response.status_code==200,response.text
    with db() as c:
        assert c.execute('SELECT count(*) n FROM records').fetchone()['n']==before+1
        assert c.execute('SELECT 1 FROM disposition_physical_confirmations').fetchone()


def test_real_inherited_locations_and_report_totals_are_frozen(client):
    with db() as c:
        job,root,mgr,_=approved(c)
        c.execute("SELECT set_config('app.location_change_authorized','authorized',true)")
        from .physical_storage_fixture import shelves
        (first,home),(second,actual)=shelves(c,"SH01","SH02")
        c.execute("UPDATE aggregations SET assigned_space_id=%s WHERE id=%s",(first,root))
        child=c.execute('SELECT id FROM aggregations WHERE parent_aggregation_id=%s',(root,)).fetchone()['id']
        c.execute("UPDATE aggregations SET current_space_id=%s WHERE id=%s",(second,child));c.commit();actor(c)
        saved=artifacts.document(c,job['id'],report(c,job,mgr)['id']);snapshot=saved['provenance']['snapshot']
        assert all(r['aggregation.assigned_location']==home for r in snapshot['aggregations'])
        assert [r['aggregation.current_location'] for r in snapshot['aggregations']].count(actual)==2
        assert [r['aggregation.current_location'] for r in snapshot['aggregations']].count('الموقع الحالي غير مسجّل / Current location not recorded')==1
        assert snapshot['fields']['totals.mixed_aggregations']==3 and snapshot['fields']['totals.mixed_records']==1


@pytest.mark.parametrize('kind',['hold','record_hold','security'])
def test_current_holds_and_security_block_before_offline_work(client,kind):
    from backend.services.api.tests.test_disposition_eligibility import make_hold
    with db() as c:
        job,root,mgr,_=approved(c);report(c,job,mgr);claim(c,job);c.commit();actor(c)
        if kind=='hold':make_hold(c,'aggregation',root)
        elif kind=='record_hold':
            record=c.execute('SELECT id FROM records WHERE aggregation_id IN (SELECT disposition_private.unit_ids(%s)) LIMIT 1',(root,)).fetchone()['id'];make_hold(c,'record',record)
        else:c.execute('UPDATE security_levels SET prevents_disposition=true WHERE id=(SELECT security_level_id FROM aggregations WHERE id=%s)',(root,))
        c.commit();actor(c);t=task(c,job['id'])
        with pytest.raises(psycopg.Error,match='physical_blocked'),c.transaction():physical.check_work(c,task_id=t['id'],expected_version=job_version(c,job['id']),task_version=t['version'],acting_role_id=mgr,command_id=uuid4())


def test_confirmation_requires_real_manager_and_own_claim(client):
    from backend.services.api.tests.test_disposition_review import officer
    with db() as c:
        job,root,mgr,_=approved(c);report(c,job,mgr);c.commit();actor(c)
        with pytest.raises(HTTPException) as error,c.transaction():confirmation(c,job,officer(c))
        assert error.value.status_code==403
        with pytest.raises(psycopg.Error,match='task_claim_required'),c.transaction():confirmation(c,job,mgr)


@pytest.mark.parametrize("terminate",[False,True])
def test_confirmation_releases_only_the_destroyed_box_members(client,terminate):
    from .physical_storage_fixture import shelves
    from .test_disposition_destruction import request
    from .test_disposition_recovery import terminate as terminate_job
    from backend.services.api.disposition.destruction_worker import run_pass
    with db() as c:
        job,root,mgr,_=approved(c)
        (shelf,_),=shelves(c,"SH01")
        sid=c.execute("SELECT site_id FROM spaces WHERE id=%s",(shelf,)).fetchone()["site_id"]
        box=c.execute("INSERT INTO physical_boxes(site_id) VALUES(%s) RETURNING id,code",(sid,)).fetchone()
        c.execute("SELECT set_config('app.location_change_authorized','authorized',true)")
        c.execute("UPDATE physical_boxes SET current_space_id=%s,assigned_space_id=%s WHERE id=%s",(shelf,shelf,box["id"]))
        other=c.execute("""INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,medium)
                    SELECT %s,'Surviving box member',classification_id,owning_org_unit_id,'mixed' FROM aggregations WHERE id=%s
                    RETURNING id""",(str(uuid4()),root)).fetchone()["id"]
        from backend.services.api.physical_placement import unit_change
        for unit in (root,other):
            version=c.execute("SELECT version FROM aggregations WHERE id=%s",(unit,)).fetchone()["version"]
            unit_change(c,unit,{"current_box_id":box["id"],"assigned_box_id":box["id"]},version,"Storage inspection")
        from backend.services.api import physical_inventory as survey
        from backend.services.api.physical_scan_labels import active_id
        scan=uuid4()
        session=c.execute("""INSERT INTO physical_scan_sessions(id,actor_id,site_id,space_id,verified_worker_id,action,mode,subtree,step)
            VALUES(%s,current_user_id(),%s,%s,current_user_id(),'inventory','move',false,'review') RETURNING *""",
            (scan,sid,shelf)).fetchone()
        survey.manifest(c,session,True)
        issued=active_id(c,"aggregation",root)
        c.execute("SELECT set_config('app.physical_scan_session',%s,true)",(str(scan),))
        survey.save_evidence(c,session)
        from datetime import datetime,timezone,timedelta
        from .test_physical_requests import BASE as requests, act as request_action, ok
        from .test_physical_loans import send as handle_loan
        c.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
            SELECT r.profile_id,p.id FROM roles r CROSS JOIN privileges p WHERE r.id=1 AND p.code IN
              ('physical_requests.create','physical_requests.manage','physical_requests.fulfil') ON CONFLICT DO NOTHING""")
        c.execute("""INSERT INTO space_site_grants(site_id,role_id,permission_code)
            SELECT %s,1,unnest(ARRAY['physical_requests.manage','physical_requests.fulfil']) ON CONFLICT DO NOTHING""",(sid,))
        c.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
            SELECT %s,'role',1,id FROM permissions WHERE code IN ('aggregation.view','aggregation.physical_request.create','aggregation.physical_request.fulfil')
            ON CONFLICT DO NOTHING""",(root,))
        c.commit();actor(c)
        now=datetime.now(timezone.utc)
        submitted=client.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=[root],recipient_id=1,
            purpose="Inspect originals",instructions="Use the reading room",starts_at=(now-timedelta(hours=1)).isoformat(),
            ends_at=(now+timedelta(hours=1)).isoformat(),return_at=(now+timedelta(days=4)).isoformat()))
        assert submitted.status_code==201,submitted.text
        line=submitted.json()["line_ids"][0]
        ok(request_action(client,line,"review"))
        ok(request_action(client,line,"approve"))
        if not terminate:
            ok(handle_loan(client,line,"dispatch",taken_to="Protected delivery address"))
        c.commit();actor(c)
        saved=report(c,job,mgr)
        snapshot=artifacts.document(c,job['id'],saved['id'])['provenance']['snapshot']
        assert len(snapshot['aggregations'])==3
        assert all(item['id']!=other for item in snapshot['source']['aggregations'])
        assert all(row['aggregation.assigned_box']==box['code'] for row in snapshot['aggregations'])
        claim(c,job);c.commit();actor(c)
        key=uuid4()
        confirmation(c,job,mgr,key);c.commit();actor(c)
        assert not client.get(requests+"/selectors/items",params={"selected":root}).json()["items"]
        if terminate:
            assert handle_loan(client,line,"dispatch").status_code==409
        else:
            assert c.execute("SELECT state FROM physical_request_lines WHERE id=%s",(line,)).fetchone()["state"]=="in_transit"
            assert handle_loan(client,line,"receive",condition="Good").status_code==409
        state=c.execute("SELECT current_space_id,assigned_space_id,current_box_id,assigned_box_id FROM aggregations WHERE id=%s",(root,)).fetchone()
        assert all(v is None for v in state.values())
        assert c.execute("SELECT current_box_id,assigned_box_id FROM aggregations WHERE id=%s",(other,)).fetchone()==dict(current_box_id=box["id"],assigned_box_id=box["id"])
        assert c.execute("SELECT current_space_id FROM physical_boxes WHERE id=%s",(box["id"],)).fetchone()["current_space_id"]==shelf
        visible=survey.page(c,session,0,25)["items"]
        assert {r["id"] for r in visible if r["kind"]=="aggregation"}=={other}
        if terminate:
            terminate_job(c,job)
            assert c.execute("SELECT disposition_status FROM aggregations WHERE id=%s",(root,)).fetchone()["disposition_status"]==13
            assert not c.execute("SELECT disposition_private.physical_item_remaining('aggregations',%s) AS remaining",(root,)).fetchone()["remaining"]
            return
        claim(c,job);c.commit();actor(c);request(c,job,mgr);c.commit()
    assert run_pass(db,1)["units_processed"]==1
    with db() as c:
        actor(c)
        assert c.execute("SELECT disposition_status FROM aggregations WHERE id=%s",(root,)).fetchone()["disposition_status"]==10
        assert c.execute("SELECT retired_at IS NOT NULL AS retired FROM physical_scan_labels WHERE identifier=%s",(issued,)).fetchone()["retired"]
        assert not c.execute("SELECT FROM physical_request_lines WHERE id=%s",(line,)).fetchall()
        assert not c.execute("SELECT FROM physical_request_notices WHERE line_id=%s",(line,)).fetchall()
        assert not c.execute("SELECT FROM physical_notice_items WHERE line_id=%s",(line,)).fetchall()
        assert c.execute("SELECT FROM event_history WHERE entity_type='aggregation' AND entity_id=%s AND operation='PHYSICAL_LOAN_OUTSTANDING_AT_DESTRUCTION'",(root,)).fetchone() is not None
        dispatch_event=c.execute("SELECT after_state,metadata FROM authorized_event_history WHERE entity_type='aggregation' AND entity_id=%s AND operation='PHYSICAL_REQUEST_DISPATCH'",(root,)).fetchone()
        assert dispatch_event and "Protected delivery address" not in str(dispatch_event)
        request_event=c.execute("""SELECT after_state,reason,metadata FROM event_history WHERE entity_type='aggregation'
            AND entity_id=%s AND operation='PHYSICAL_REQUEST_SUBMIT'""",(root,)).fetchone()
        assert request_event and 'Use the reading room' not in str(request_event) and 'Inspect originals' not in str(request_event)
        remaining=c.execute("SELECT entity_id FROM physical_scan_items WHERE session_id=%s AND kind='aggregation'",(scan,)).fetchall()
        assert [r["entity_id"] for r in remaining]==[other]
        restored=c.execute("SELECT metadata FROM event_history WHERE entity_type='aggregation' AND entity_id=%s AND operation='INVENTORY_OBSERVATION'",(root,)).fetchone()
        assert restored and "scan_session_id" not in restored["metadata"] and "observed_address" not in restored["metadata"]
        events=c.execute("""SELECT reason,metadata FROM event_history WHERE entity_type='aggregation' AND entity_id=%s
            AND operation='RESOURCE_LOCATION_CHANGED'""",(root,)).fetchall()
        assert events and all(box["code"] not in str(e) and 'Storage inspection' not in str(e) for e in events)
        assert c.execute("SELECT current_box_id FROM aggregations WHERE id=%s",(other,)).fetchone()["current_box_id"]==box["id"]
        visible=c.execute("SELECT metadata FROM authorized_event_history WHERE entity_type='aggregation' AND entity_id=%s AND operation='RESOURCE_LOCATION_CHANGED'",(root,)).fetchall()
        assert visible and all(box["code"] not in str(v) and 'Storage inspection' not in str(v) for v in visible)
        assert c.execute("SELECT after_state FROM authorized_event_history WHERE entity_type='physical_box' AND entity_id=%s AND operation='UPDATE'",(box["id"],)).fetchone()["after_state"]["code"]==box["code"]
        c.execute("SELECT set_config('app.user_id','0',true)")
        denied=c.execute("SELECT after_state,metadata FROM authorized_event_history WHERE (entity_type='aggregation' AND entity_id=%s AND operation='RESOURCE_LOCATION_CHANGED') OR (entity_type='physical_box' AND entity_id=%s)",(root,box["id"])).fetchall()
        assert all(v["after_state"] is None and v["metadata"].get("redacted") for v in denied)
