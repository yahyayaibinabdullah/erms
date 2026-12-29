"""Deterministic full-text correctness and latency gate; owns and drops its database."""
from pathlib import Path
import argparse
import functools
import hashlib
import json
import os
import platform
import signal
import sys
import time
import traceback
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.initialize_database import initialize

PASSWORD = "Disposable-Search-Performance-123!"
AGGREGATIONS = 51003
RECORDS = 153009
CASES = [
    # Time the broadest first request before any search/oracle warms this corpus.
    ("broad_combined", "common OR universal", 204012, None),
    ("empty", "zzabsent", 0, None),
    ("rare", "needle", 50, None),
    ("phrase", '"gold archive"', 160, None),
    ("and", "gold archive", 160, None),
    ("or", "needle OR copper", 450, None),
    ("exclude", "gold -draft", 80, None),
    ("arabic", "وثيقة", 200, None),
    ("filename", "filenameprobe", 23, None),
    ("content", "contentprobe", 73, None),
    ("structured", "common", 474, "metadata"),
    ("broad_metadata", "common", 204012, "metadata"),
    ("broad_content", "universal", 153009, "components"),
]


def seed(c, *, include_chunks=True, typed=False, structured_types=False):
    from backend.services.api.authentication import hash_password
    c.execute("SELECT set_config('app.event_source','seeding',true)")
    unit = c.execute("INSERT INTO org_units(code,name) VALUES('PERF','Performance') RETURNING id").fetchone()['id']
    profile = c.execute("SELECT id FROM profiles WHERE code='ALL_PRIVS'").fetchone()['id']
    level = c.execute("SELECT id FROM security_levels ORDER BY level_number LIMIT 1").fetchone()['id']
    role = c.execute("""INSERT INTO roles(code,name,org_unit_id,profile_id,security_level_id)
        VALUES('PERF','Performance reader',%s,%s,%s) RETURNING id""", (unit, profile, level)).fetchone()['id']
    denied_role = c.execute("""INSERT INTO roles(code,name,org_unit_id,profile_id,security_level_id)
        VALUES('DENIED','No resource grants',%s,%s,%s) RETURNING id""", (unit, profile, level)).fetchone()['id']
    for name in ('reader', 'denied'):
        user = c.execute("INSERT INTO users(name,email) VALUES(%s,%s) RETURNING id",
                         (name, name+'@performance.invalid')).fetchone()['id']
        c.execute("INSERT INTO user_credentials(user_id,password_hash,must_change_password) VALUES(%s,%s,false)",
                  (user, hash_password(PASSWORD)))
        c.execute("INSERT INTO user_role_assignments(user_id,role_id) VALUES(%s,%s)",
                  (user, role if name == 'reader' else denied_role))
    scheme=c.execute("INSERT INTO classification_schemes(code,title,date_published) VALUES('PERF','Performance',CURRENT_TIMESTAMP) RETURNING id").fetchone()['id']
    classification=c.execute("INSERT INTO classifications(classification_scheme_id,code,title,is_terminal) VALUES(%s,'PERF','Performance',true) RETURNING id",(scheme,)).fetchone()['id']
    c.execute("INSERT INTO classification_retention_rules(classification_id,current_period_years,intermediate_period_years,final_disposition) VALUES(%s,5,0,'destruction')",(classification,))
    c.commit()
    # Bulk synthetic fixture only. Explicitly supply derived vectors, ACLs, and
    # active content identities. Normal triggers are restored before all requests.
    c.execute("SET LOCAL session_replication_role='replica'")
    c.execute("""UPDATE application_settings SET value=CASE key
        WHEN 'FULL_TEXT_SEARCH_ENABLED' THEN 'true'::jsonb
        WHEN 'SEARCH_RESULT_LIMIT' THEN '1000'::jsonb
        WHEN 'SEARCH_RATE_LIMIT_PER_MINUTE' THEN '100000'::jsonb END
        WHERE key IN ('FULL_TEXT_SEARCH_ENABLED','SEARCH_RESULT_LIMIT','SEARCH_RATE_LIMIT_PER_MINUTE')""")
    for table, number, count, divisor in [('aggregations','aggregation_number',AGGREGATIONS,3),('records','record_number',RECORDS,1)]:
        parent = ",aggregation_id" if table == 'records' else ',inherit_acl_from_parent,classification_id,parent_aggregation_id'
        # Keep a populated branch whose contents exceed the filtered search cap.
        values = ",CASE WHEN n<=1100 THEN 1 ELSE (n-1)/3+1 END" if table == 'records' else f',false,CASE WHEN n BETWEEN 2 AND 1101 THEN NULL ELSE {classification} END,CASE WHEN n BETWEEN 2 AND 1101 THEN 1 END'
        c.execute(sql.SQL("""INSERT INTO {} (id,{},title,description,owning_org_unit_id,security_level_id,medium{})
            SELECT n, 'PERF-' || n, repeat('common ',1+n%%3) ||
                CASE WHEN n<=%s THEN 'needle ' ELSE '' END ||
                CASE WHEN n>%s AND n<=%s THEN 'copper ' ELSE '' END ||
                CASE WHEN n<=%s THEN 'gold archive ' ELSE '' END ||
                CASE WHEN n<=%s THEN 'draft ' ELSE '' END ||
                CASE WHEN n<=%s THEN 'وثيقة ' ELSE '' END,
                repeat('ordinary description evidence ', 12), %s,%s,'digital' {}
            FROM generate_series(1,%s) n""").format(sql.Identifier(table),sql.Identifier(number),sql.SQL(parent),sql.SQL(values)),
            (37 if divisor==1 else 13, 120//divisor, 420//divisor,120//divisor,60//divisor,150//divisor,unit,level,count))
        # Legacy chronology deliberately differs from system creation time;
        # equal historical timestamps exercise ID ties on multiple pages.
        historical_date = 'date_originated' if table == 'records' else 'date_opened'
        c.execute(sql.SQL("UPDATE {} SET {}='2001-01-01'::timestamptz + (id % 3) * interval '1 day'").format(
            sql.Identifier(table), sql.Identifier(historical_date)))
        kind = 'record' if table=='records' else 'aggregation'
        if typed:
            # Every third row remains untyped. Equal-access runs retain the exact
            # legacy oracle while exercising two different type grants per kind.
            type_ids = [c.execute(
                "INSERT INTO resource_types(kind,name) VALUES (%s,%s) RETURNING id",
                (kind, label),
            ).fetchone()["id"] for label in ("General", "Restricted")]
            c.execute("""INSERT INTO resource_type_role_grants(kind,type_id,role_id,can_use)
                         SELECT %s,id,%s,false FROM unnest(%s::bigint[]) id""",
                      (kind, role, type_ids))
            c.execute(sql.SQL("UPDATE {} SET type_id=CASE id%%3 WHEN 1 THEN %s::bigint ELSE %s::bigint END WHERE id%%3<>0")
                      .format(sql.Identifier(table)), type_ids)
        c.execute(sql.SQL("""INSERT INTO event_history(entity_type,entity_id,operation,occurred_at,
              actor_user_id,actor_name,actor_type,source,after_state)
            SELECT %s,resource.id,'CREATE','2024-01-01T00:00:00Z',
                   CASE WHEN resource.id%%13<>0 THEN creator.id END,'Creator at the time of filing',
                   CASE WHEN resource.id%%13<>0 THEN 'user' ELSE 'automated_process' END,'seeding',jsonb_build_object('id',{})
              FROM {} resource
              CROSS JOIN (SELECT users.id FROM users WHERE email='reader@performance.invalid') creator
             WHERE resource.id%%7<>0""").format(sql.Identifier('resource', 'id'), sql.Identifier(table)), (kind,))
        c.execute(sql.SQL("""INSERT INTO {} ({},search_vector,text_search_config,index_config_version)
            SELECT id,setweight(to_tsvector('simple',{}),'A') || setweight(to_tsvector('simple',title),'A')
                || setweight(to_tsvector('simple',description),'B'), 'simple','perf-v1' FROM {}""").format(
                sql.Identifier(kind+'_search_documents'),sql.Identifier(kind+'_id'),sql.Identifier(number),sql.Identifier(table)))
    for table in ('aggregation_acl_grants','aggregation_child_record_acl_defaults'):
        codes = ['aggregation.view'] if table=='aggregation_acl_grants' else ['record.view','record.component.list','record.component.view']
        c.execute(sql.SQL("""INSERT INTO {}(aggregation_id,principal_type,role_id,permission_id)
            SELECT a.id,'role',%s,p.id FROM aggregations a CROSS JOIN permissions p WHERE p.code=ANY(%s)""").format(sql.Identifier(table)),(role,codes))
    c.execute("""INSERT INTO digital_components
        (id,record_id,component_order,file_name,mime_type,size_in_bytes,checksum_algo,checksum_value,active_content_set_id,content_status)
        SELECT id,id,1,CASE WHEN id<=23 THEN 'filenameprobe evidence.txt' ELSE 'evidence.txt' END,
        'text/plain',4096,'sha256',repeat('a',64),id,'available' FROM records""")
    c.execute("""INSERT INTO digital_component_content_sets(id,digital_component_id,status,size_in_bytes,segment_count,checksum_algo,checksum_value)
        SELECT id,id,'active',4096,1,'sha256',repeat('a',64) FROM records""")
    c.execute("""INSERT INTO digital_component_search_documents(digital_component_id,record_id,content_set_id,
        content_checksum_algo,content_checksum_value,status,extraction_config_version,index_config_version,indexed_at)
        SELECT id,id,id,'sha256',repeat('a',64),'indexed','perf-v1','perf-v1',CURRENT_TIMESTAMP FROM records""")
    # The richer-text fixture supplies its own chunks. Avoid first writing
    # and then discarding this corpus (and its WAL) during that fixture's setup.
    if include_chunks:
        c.execute("""WITH templates AS MATERIALIZED (
        SELECT language,probe,text,config,to_tsvector(config,text) AS vector
        FROM generate_series(0,2) language CROSS JOIN (VALUES (true),(false)) p(probe)
        CROSS JOIN LATERAL (SELECT
          (repeat('universal ',1+language) || CASE WHEN probe THEN 'contentprobe ' ELSE '' END ||
           repeat('document evidence review archive retention department information ',20)) AS text,
          CASE language WHEN 0 THEN 'simple'::regconfig WHEN 1 THEN 'english'::regconfig ELSE 'arabic'::regconfig END AS config) t
    ) INSERT INTO digital_component_search_chunks(digital_component_id,chunk_no,extracted_text,search_vector,text_search_config)
        SELECT id,n,text || ' bucket' || id%1000,vector || to_tsvector('simple','bucket' || id%1000),config
        FROM records CROSS JOIN generate_series(0,1) n CROSS JOIN templates
        WHERE language=id%3 AND probe=(id<=73 AND n=0)""")
    c.commit()
    if structured_types:
        from tools.structured_type_search_performance import seed as seed_structured
        seed_structured(c)
    # Finish the bulk-load maintenance, as the dashboard benchmark does. With
    # checksums enabled, leaving fresh rows unvacuumed made the first SELECT
    # generate hundreds of MB of hint-bit full-page WAL images. No search or
    # oracle is run here, and safety settings remain unchanged.
    c.autocommit = True
    try:
        c.execute('VACUUM ANALYZE')
    finally:
        c.autocommit = False


def oracle(c, query, sources, maximum_id=None, kind=None, order_by_id=False):
    # Independent flat SQL over the seeded evidence, no production search helpers
    # or ACL shortcuts. The reader has explicit grants on every fixture container.
    rows = c.execute("""WITH q AS MATERIALIZED (
        SELECT websearch_to_tsquery('simple',%s) s,websearch_to_tsquery('english',%s) e,
               websearch_to_tsquery('arabic',%s) a
    ), file_scores AS (
        SELECT record_id AS id,
            bool_or(k.search_vector @@ CASE k.text_search_config WHEN 'simple'::regconfig THEN q.s
                WHEN 'english'::regconfig THEN q.e ELSE q.a END) AS matched,
            max(ts_rank_cd(k.search_vector,CASE k.text_search_config WHEN 'simple'::regconfig THEN q.s
                WHEN 'english'::regconfig THEN q.e ELSE q.a END)) AS score
        FROM digital_components dc JOIN digital_component_search_chunks k ON k.digital_component_id=dc.id CROSS JOIN q
        GROUP BY record_id
    ), hits AS (
        SELECT 'aggregation' AS type,d.aggregation_id AS id,ts_rank_cd(d.search_vector,q.s)::float8 AS score
        FROM aggregation_search_documents d CROSS JOIN q WHERE %s AND d.search_vector@@q.s
        UNION ALL
        SELECT 'record',d.record_id,
            ((CASE WHEN %s THEN ts_rank_cd(d.search_vector,q.s) ELSE 0 END)::real +
             (CASE WHEN %s THEN f.score ELSE 0 END)::real)::float8
        FROM record_search_documents d JOIN file_scores f ON f.id=d.record_id
        JOIN digital_components dc ON dc.record_id=d.record_id CROSS JOIN q
        WHERE (%s AND d.search_vector@@q.s)
           OR (%s AND (f.matched OR to_tsvector('simple',dc.file_name)@@q.s))
    ) SELECT *,count(*) OVER() AS total FROM hits WHERE (%s::bigint IS NULL OR id<=%s)
        AND (%s::text IS NULL OR type=%s)
      ORDER BY CASE WHEN %s THEN id END,score DESC,type,id LIMIT 1001""",
        (query,query,query,sources!='components',sources!='components',sources!='metadata',sources!='components',sources!='metadata',maximum_id,maximum_id,kind,kind,order_by_id)).fetchall()
    return rows


def exercise(output, repeats, *, type_text=False, code_generators=False, upgraded_reader_check=None,
             compare_file_scores=False, ranking_baseline=None):
    """The populated-upgrade rehearsal reuses the three broad cases and the reader session."""
    from fastapi.testclient import TestClient
    from backend.services.api.main import app
    from backend.services.api import search
    from backend.services.api.schemas import GlobalSearchRequest
    from tools.search_benchmark_support import local_db_cpu, route_setup_time
    results = []
    failures = []
    # Content-free timings only: no disk I/O inside a request and no extra SQL.
    # Keep initial ranking separate from cached-page checks/enrichment so a
    # threshold failure identifies which part needs an execution-plan review.
    stages = {}
    diagnostics = {}
    plans = {}

    class SearchProbe:
        """Keep the first ranking and page queries for a plan after the timed calls."""
        def __init__(self, connection, stage):
            self.connection, self.stage = connection, stage

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def execute(self, statement, params=None, **options):
            if not isinstance(statement, sql.Composable):
                return self.connection.execute(statement, params, **options)
            if diagnostics.get("plan"):
                plans.setdefault(self.stage, (statement, params))
            before = local_db_cpu(self.connection)
            start = time.time()
            result = self.connection.execute(statement, params, **options)
            details = dict(time=start, elapsed_ms=(time.time()-start)*1000, pid=self.connection.info.backend_pid)
            after = local_db_cpu(self.connection)
            if before is not None and after is not None:
                details["database_cpu_ms"] = (after-before)*1000
            diagnostics[self.stage] = details
            return result

    def timed(name):
        original = getattr(search, name)
        @functools.wraps(original)
        def measured(*args, **kwargs):
            if diagnostics.get("trace") and name in ("_rank_global_search", "page_details"):
                args = (SearchProbe(args[0], name), *args[1:])
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                stages[name] = stages.get(name, 0) + time.perf_counter() - started
        return measured
    for name in ('_rank_global_search', '_save_global_search', '_read_global_search',
                 '_global_search_page', 'page_details'):
        setattr(search, name, timed(name))
    with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row) as c, TestClient(app) as client:
        for identity in ('reader','denied'):
            client.cookies.clear()
            login=client.post('/api/v1/auth/login',json={'email':identity+'@performance.invalid','password':PASSWORD})
            assert login.status_code==200,login.text
            client.headers['X-CSRF-Token']=client.cookies['erms_csrf']
            for label,query,count,sources in CASES:
                if upgraded_reader_check is not None and not label.startswith('broad_'):
                    continue
                expected=None
                leaf={'full_text':{'query':query}}
                if sources:leaf['full_text']['sources']=[sources]
                payload={'record_where':leaf,'result_types':['records'],'limit':100,'include_totals':True}
                if sources!='components':
                    payload.update(aggregation_where={'full_text':{'query':query,'sources':['metadata']}},result_types=['records','aggregations'])
                maximum_id = 237 if label == 'structured' else None
                if maximum_id is not None:
                    for branch in ('record_where','aggregation_where'):
                        payload[branch]={'and':[payload[branch], {'field':'id','operator':'lte','value':maximum_id}]}
                samples=[]
                for repeat in range(repeats):
                    request={**payload,'tab_id':str(uuid4())}
                    received=[]
                    while True:
                        stages.clear()
                        diagnostics.clear()
                        if label.startswith('broad_') and not received:
                            diagnostics["trace"] = True
                            diagnostics["plan"] = label == 'broad_combined' and identity == 'reader'
                        with route_setup_time(diagnostics):
                            diagnostics["time"] = time.time()
                            start=time.perf_counter()
                            response=client.post('/api/v1/full-text-search',json=request)
                            elapsed=time.perf_counter()-start
                        assert response.status_code==200,(label,response.status_code,response.text)
                        body=response.json()
                        if expected is None:
                            expected=oracle(c,query,sources,maximum_id) if identity=='reader' else []
                            assert (expected[0]['total'] if expected else 0)==(count if identity=='reader' else 0),(label,'fixture count')
                            expected=expected[:1000]
                            (output/f'{identity}-{label}-expected.json').write_text(json.dumps({
                                'request': payload, 'matching_count': count if identity=='reader' else 0,
                                'ranked_hits': expected}, indent=2))
                        sample={'repeat':repeat,'page':len(received)//100+1,'seconds':round(elapsed,4),
                                'diagnostics':dict(diagnostics),
                                'stages_seconds': {key:round(value,4) for key,value in stages.items()}}
                        samples.append(sample)
                        if elapsed>3:failures.append({'identity':identity,'case':label,**sample})
                        received.extend({'type':i['type'],'id':i[i['type']]['id'],'score':i['score']} for i in body['items'])
                        if sample['page']==1:
                            assert sum(body['totals'].values())==len(expected)
                            assert body['truncated']==(count>1000 and identity=='reader')
                            cached=c.execute("SELECT hits FROM search_results_cache WHERE search_id=%s",(body['search_id'],)).fetchone()['hits']
                            assert cached==[{k:e[k] for k in ('type','id','score')} for e in expected],(identity,label,'ranked cache')
                        if not body['next_cursor']:break
                        request={**request,'cursor':body['next_cursor'],'include_totals':False}
                    assert received==[{k:e[k] for k in ('type','id','score')} for e in expected],(identity,label,'page sequence')
                    (output/f'{identity}-{label}-{repeat}-received.json').write_text(json.dumps(received,indent=2))
                result={'identity':identity,'case':label,'matches':count if identity=='reader' else 0,
                        'returned':len(expected),'samples':samples,'maximum_seconds':max(s['seconds'] for s in samples)}
                results.append(result);print(json.dumps({k:v for k,v in result.items() if k!='samples'}),flush=True)
                (output/'results.json').write_text(json.dumps({'results':results,'failures':failures},indent=2))
                # Plans are outside timing, captured for the same production SQL.
                if identity=='reader':
                    uid=c.execute("SELECT id FROM users WHERE email='reader@performance.invalid'").fetchone()['id']
                    c.execute("SELECT set_config('app.user_id',%s,true)",(str(uid),))
                    parsed=GlobalSearchRequest(**payload)
                    if label == 'broad_combined':
                        from contextlib import nullcontext
                        from backend.services.api.search_execution import global_ranking_io, search_sql_execution
                        for stage, (stmt, args) in plans.items():
                            io = global_ranking_io(c) if stage == '_rank_global_search' else nullcontext()
                            with search_sql_execution(c), io:
                                statement = sql.SQL('EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON) ') + stmt
                                plan = c.execute(statement, args, prepare=False).fetchone()['QUERY PLAN']
                            from tools.search_benchmark_support import plan_work
                            (output/f'{label}-{stage}-plan.json').write_text(json.dumps(plan))
                            (output/f'{label}-{stage}-work.json').write_text(json.dumps(plan_work(plan)))
                    for resource,expression in [('records',parsed.record_where),('aggregations',parsed.aggregation_where)]:
                        if expression is None:continue
                        stmt,args=search._global_ranking_statement(c,resource,expression,1001)
                        from backend.services.api.search_execution import global_ranking_io, search_sql_execution
                        with search_sql_execution(c), global_ranking_io(c):
                            plan=c.execute(sql.SQL('EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) ')+stmt,args).fetchone()['QUERY PLAN']
                        (output/f'{label}-{resource}-plan.json').write_text(json.dumps(plan,indent=2))
                        def indexes(node):
                            return {node.get('Index Name')} | set().union(*(indexes(p) for p in node.get('Plans', [])))
                        used = indexes(plan[0]['Plan'])
                        if label == 'rare':
                            assert ('record_search_documents_vector_gin' if resource=='records' else
                                    'aggregation_search_documents_vector_gin') in used, (label,resource,'missing GIN path')
                        if label == 'filename' and resource == 'records':
                            assert 'digital_components_filename_vector_gin' in used
                        if label == 'content' and resource == 'records':
                            assert 'component_search_chunks_vector_gin' in used
                    c.commit()
            if upgraded_reader_check is not None:
                if identity == 'reader':
                    upgraded_reader_check(client, c, repeats)
                continue
            from tools.search_aggregation_activity_performance import exercise as exercise_aggregation_activity
            failures.extend(exercise_aggregation_activity(client, c, output, repeats, identity))
            from tools.search_cache_performance import exercise as exercise_tab_cache
            from tools.search_cache_performance import exercise_contained_records, exercise_child_aggregations
            from tools.search_cache_performance import exercise_global_ui_pages
            failures.extend(exercise_tab_cache(client, c, output, repeats, identity, oracle))
            failures.extend(exercise_contained_records(client, c, output, repeats, identity))
            failures.extend(exercise_child_aggregations(client, c, output, repeats, identity))
            failures.extend(exercise_global_ui_pages(client, output, repeats, identity, stages, diagnostics))
            from tools.audit_search_performance import exercise as exercise_audit
            failures.extend(exercise_audit(client, c, output, repeats, identity))
        (output/'results.json').write_text(json.dumps({'results':results,'failures':failures},indent=2))
        if type_text:
            from tools.type_text_search_performance import exercise as exercise_type_text
            exercise_type_text(client, c, output, repeats)
        if code_generators:
            from tools.code_generation_ordering_performance import seed as seed_code_order, exercise as exercise_code_order
            definitions = seed_code_order(c, output)
            failures.extend(exercise_code_order(client, c, output, repeats, definitions))
            (output/'results.json').write_text(json.dumps({'results':results,'failures':failures},indent=2))
        if ranking_baseline:
            from tools.compare_ranking_revisions import compare as compare_revisions
            compare_revisions(output, os.environ['DATABASE_URL'], ranking_baseline, client)
        if compare_file_scores:
            from tools.compare_broad_ranking import compare
            stmt, args = plans['_rank_global_search']
            compare(output, os.environ['DATABASE_URL'], stmt.as_string(c), args)
        assert not failures, f'{len(failures)} responses exceeded their time limit; see {output}/results.json'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'.runtime'/'search-performance'/uuid4().hex)
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--ranking-baseline', type=Path,
                        help='Load trusted earlier API modules for the paired Global Search check')
    parser.add_argument('--compare-file-scores', action='store_true',
                        help='After the search gate, compare broad ranking with per-file grouping')
    parser.add_argument('--read-contention', action='store_true',
                        help='Compare search or box recommendations with zero and four competing readers')
    parser.add_argument('--controlled', action='store_true',
                        help='Run separate one-user and two-user search or packing trials')
    parser.add_argument('--vector-storage', choices=('current', 'uncompressed'), default='current',
                        help='Disposable-only storage comparison; application schema is unchanged')
    parser.add_argument('--settle-seconds',type=int,default=0,
                        help='Explicit idle interval after fixture maintenance, before any search; recorded in evidence')
    parser.add_argument('--type-text', action='store_true', help='Populate and verify resource text fields, rankings and current-page access')
    parser.add_argument('--typed-search-only', action='store_true', help='Measure typed structured searches, saved searches and selectors')
    parser.add_argument('--type-visibility-only',action='store_true',help='Exercise broad lists, revocation, governance and writes on the typed fixture')
    parser.add_argument('--resource-types',action='store_true',help='Seed mixed typed/untyped resources with equivalent reader access')
    parser.add_argument('--code-generators',action='store_true',help='Also measure attached-code natural sorting, typed keys and saved paging')
    parser.add_argument('--code-generators-only',action='store_true',help='Measure only natural-code flows on the complete large document fixture')
    parser.add_argument('--counter-pages-only', action='store_true',
                        help='Measure saved generator counter pages and parent label permissions on the large document fixture')
    parser.add_argument('--classification-tree-only',action='store_true',help='Measure actual 50-item classification-tree requests with representative branch distribution')
    parser.add_argument('--mailbox-only',action='store_true',
                        help='Measure Inbox, Outbox and Drafts against the same document corpus')
    parser.add_argument('--mailbox-page-size', type=int, default=25,
                        help='Page size for the mailbox workload (1–50)')
    parser.add_argument('--type-ui', action='store_true', help='Run the structured type benchmark and the WebUI catalogue request shapes')
    parser.add_argument('--classification-schemes-only', action='store_true',
                        help='Measure localized scheme type-ahead and ordering on the document fixture')
    parser.add_argument('--audit-only', action='store_true',
                        help='Measure Audit Trail paging and redaction on the large document fixture')
    parser.add_argument('--space-tree-only', action='store_true',
                        help='Measure Site, space, and Site grant pages on the large document fixture')
    parser.add_argument('--retain-test-approvers', action='store_true',
                        help='Keep all 110 approver grants to repeat the earlier analyzed-v2 space load')
    parser.add_argument('--advance-booking-workers', type=int, choices=range(1, 9),
                        help='Run the separate statistics and load checks with this many background readers')
    parser.add_argument('--role-profiles-only', action='store_true',
                        help='Measure the Profile selector on the large document fixture')
    args=parser.parse_args()
    if (args.compare_file_scores or args.ranking_baseline) and (args.controlled or args.read_contention or
                                     any(v for k, v in vars(args).items() if k.endswith('_only'))):
        parser.error('Ranking comparisons require the full search workload')
    if args.controlled and args.read_contention:
        parser.error('Select one controlled workload')
    if args.retain_test_approvers and (not args.space_tree_only or args.advance_booking_workers or args.controlled or args.read_contention):
        parser.error('--retain-test-approvers requires the standard --space-tree-only check')
    if args.advance_booking_workers and not args.space_tree_only:
        parser.error('--advance-booking-workers requires --space-tree-only')
    if args.role_profiles_only and any(value for key, value in vars(args).items()
                                       if key.endswith('_only') and key != 'role_profiles_only'):
        parser.error('--role-profiles-only is a separate workload')
    if args.space_tree_only and any((args.counter_pages_only,args.classification_tree_only,args.audit_only,
            args.mailbox_only,args.type_ui,args.type_text,args.typed_search_only,args.type_visibility_only,
            args.resource_types,args.classification_schemes_only,args.code_generators,args.code_generators_only)):
        parser.error('--space-tree-only is a separate workload')
    args.code_generators |= args.code_generators_only
    if args.counter_pages_only and any((args.classification_tree_only, args.audit_only, args.mailbox_only,
            args.type_ui, args.type_text, args.typed_search_only, args.type_visibility_only, args.resource_types,
            args.classification_schemes_only, args.code_generators)):
        parser.error('--counter-pages-only is a separate workload')
    if args.classification_tree_only and any((args.audit_only,args.mailbox_only,args.type_ui,
            args.type_text,args.typed_search_only,args.type_visibility_only,args.classification_schemes_only,args.code_generators)):
        parser.error('--classification-tree-only is a separate workload')
    if args.audit_only and any((args.mailbox_only, args.type_ui, args.type_text, args.typed_search_only,
                               args.type_visibility_only, args.resource_types, args.classification_schemes_only,args.code_generators)):
        parser.error('--audit-only cannot be combined with another workload')
    if args.classification_schemes_only and any((args.mailbox_only, args.type_ui, args.type_text,
                                                args.typed_search_only, args.type_visibility_only,
                                                args.resource_types,args.code_generators)):
        parser.error('--classification-schemes-only cannot be combined with another workload')
    args.typed_search_only |= args.type_ui
    args.resource_types |= args.type_text
    args.resource_types |= args.code_generators
    args.resource_types |= args.classification_tree_only
    if args.code_generators and any((args.mailbox_only,args.type_ui,args.typed_search_only,args.type_visibility_only)):
        parser.error('--code-generators cannot be combined with a different isolated workload')
    if args.type_visibility_only or args.typed_search_only:
        args.resource_types=True
    if (args.controlled or args.read_contention) and any((args.counter_pages_only, args.classification_tree_only, args.audit_only,
            args.mailbox_only, args.type_ui, args.type_text, args.typed_search_only, args.type_visibility_only,
            args.resource_types, args.classification_schemes_only, args.code_generators, args.role_profiles_only,
            args.advance_booking_workers is not None)):
        parser.error('A controlled workload supports only the standard search or --space-tree-only fixture')
    if args.repeats<1:parser.error('repeats must be positive')
    if not 0<=args.settle_seconds<=300:parser.error('settle-seconds must be between 0 and 300')
    if not 1 <= args.mailbox_page_size <= 50:
        parser.error('mailbox-page-size must be between 1 and 50')
    args.output.mkdir(parents=True,exist_ok=False)
    source_hashes = {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in (
        'tools/compare_broad_ranking.py', 'tools/compare_ranking_revisions.py',
        'tools/controlled_performance.py', 'tools/read_performance.py',
        'tools/check_search_performance.py', 'tools/audit_search_performance.py', 'backend/services/api/search.py',
        'backend/services/api/type_search.py', 'backend/services/api/saved_searches.py',
        'backend/services/api/code_ordering.py', 'backend/services/api/code_generation_store.py',
        'backend/services/api/crud.py','backend/services/api/browse.py',
        'backend/services/api/disposition/report_presentation.py',
        'tools/structured_type_search_performance.py', 'tools/type_text_search_performance.py',
        'backend/services/api/search_page.py', 'backend/services/api/search_cache.py',
        'backend/services/api/search_projections.py',
        'backend/services/api/search_execution.py',
        'tools/search_cache_performance.py', 'tools/search_storage_experiment.py',
        'tools/search_benchmark_support.py',
        'backend/services/api/authentication.py',
        'backend/services/api/main.py',
        'backend/services/api/dashboard_visibility.py', 'database/schema.sql',
        'backend/services/api/recent_activity.py', 'tools/search_aggregation_activity_performance.py',
        'backend/services/api/creator_attribution.py', 'backend/services/api/application_settings_registry.py',
        'database/seeds/000_required_reference_data.sql',
        *(['tools/role_profile_performance.py', 'backend/services/api/user_management.py']
          if args.role_profiles_only else []),
        *(['tools/physical_space_performance.py', 'tools/physical_space_measurements.py', 'tools/physical_movement_performance.py', 'tools/site_transfer_performance.py', 'backend/services/api/site_transfer.py', 'backend/services/api/site_transfer_format.py', 'backend/services/api/physical_spaces.py', 'backend/services/api/physical_placement.py',
            'backend/services/api/physical_scanning.py', 'backend/services/api/physical_inventory.py',
            'backend/services/api/physical_packing.py', 'backend/services/api/physical_bulk.py', 'backend/services/api/physical_runs.py',
            'backend/services/api/physical_holdings.py', 'backend/services/api/physical_request_groups.py',
            'backend/services/api/physical_requests.py', 'backend/services/api/physical_loan_scans.py',
            'backend/services/api/physical_loans.py', 'tools/physical_extension_performance.py',
            'backend/services/api/physical_request_notifications.py',
            'tools/advance_booking_performance.py']
          if args.space_tree_only else []),
        *(['tools/code_generation_ordering_performance.py'] if args.code_generators else []),
        *(['tools/code_generator_counter_performance.py', 'backend/services/api/code_generator_routes.py']
          if args.counter_pages_only else []),
        *(['tools/classification_tree_performance.py','frontend/webui/aggregation_browser.py',
           'frontend/webui/api_client.py'] if args.classification_tree_only else []),
        *(['backend/services/api/browse.py', 'backend/services/api/entity_localization.py',
           'tools/classification_scheme_browse_performance.py'] if args.classification_schemes_only else []),
        *(['tools/type_ui_performance.py', 'backend/services/api/resource_types.py',
           'frontend/webui/type_controls.py', 'frontend/webui/type_administration.py',
           'frontend/webui/advanced_search.py'] if args.type_ui else []),
        *(['tools/search_mailbox_performance.py', 'backend/services/api/messaging/text_filters.py',
           'backend/services/api/messaging/reading.py', 'backend/services/api/messaging/drafts.py',
           'backend/services/api/messaging/routes.py'] if args.mailbox_only else []))}
    config={**dotenv_values(ROOT/'.env'),**os.environ}
    name='erms_search_perf_'+uuid4().hex
    admin=make_conninfo(config['DATABASE_URL'],dbname='postgres')
    url=make_conninfo(config['DATABASE_URL'],dbname=name)
    created=False
    from tools.search_benchmark_support import HostMonitor, BufferedOutput
    monitor = HostMonitor(args.output)
    monitor.thread.start()
    def interrupted(*_):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupted)
    try:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        created=True;print('Created disposable database '+name,flush=True)
        os.environ.update({k:str(v) for k,v in config.items() if v is not None})
        os.environ.update(DATABASE_URL=url,AUTH_COOKIE_SECURE='false')
        with psycopg.connect(url,row_factory=dict_row) as c:
            initialize(c)
            if args.mailbox_only:
                c.execute((ROOT/'database/seeds/messaging.sql').read_text(), prepare=False)
            from tools.search_storage_experiment import configure, inspect
            configure(c, args.vector_storage)
            include_chunks = not (args.audit_only or args.classification_tree_only or args.counter_pages_only or args.space_tree_only or args.role_profiles_only)
            seed(c, include_chunks=include_chunks,
                 typed=args.resource_types, structured_types=args.typed_search_only)
            if args.space_tree_only:
                from tools.physical_space_performance import seed as seed_spaces
                seed_spaces(c)
                c.execute('ANALYZE')
                c.commit()
            if args.classification_tree_only:
                from tools.classification_tree_performance import seed as seed_tree
                seed_tree(c,args.output)
            if args.classification_schemes_only:
                from tools.classification_scheme_browse_performance import seed as seed_scheme_browse
                seed_scheme_browse(c)
            if args.type_text:
                from tools.type_text_search_performance import seed_type_text
                seed_type_text(c,args.output)
            if args.mailbox_only:
                from tools.search_mailbox_performance import seed_mailboxes
                seed_mailboxes(c)
            assert c.execute('SELECT count(*) AS n FROM aggregations').fetchone()['n']>50000
            assert c.execute('SELECT count(*) AS n FROM records').fetchone()['n']>150000
            from backend.services.api.search_execution import global_ranking_io, search_sql_execution
            with search_sql_execution(c):
                search_settings=c.execute("SELECT current_setting('jit') AS jit,current_setting('work_mem') AS work_mem").fetchone()
                with global_ranking_io(c):
                    ranking_memory=c.execute('SHOW work_mem').fetchone()['work_mem']
            (args.output/'environment.json').write_text(json.dumps({
                'database':name,'postgres':c.execute('SELECT version() AS v').fetchone()['v'],
                'platform':platform.platform(),'aggregations':AGGREGATIONS,'records':RECORDS,
                'audit_events':c.execute('SELECT count(*) AS n FROM event_history').fetchone()['n'],
                'mixed_resource_types':args.resource_types,'components':RECORDS,
                'code_generators':args.code_generators,'code_generators_only':args.code_generators_only,
                'chunks':RECORDS*2 if include_chunks else 0,'repeats':args.repeats,
                'counter_pages':args.counter_pages_only,
                'classification_tree':args.classification_tree_only,
                'advance_booking_workers':args.advance_booking_workers,
                'test_profile':('box_read_contention' if args.read_contention and args.space_tree_only else
                                'search_read_contention' if args.read_contention else
                                'controlled_packing' if args.controlled and args.space_tree_only else
                                'controlled_search' if args.controlled else
                                'advance_booking_diagnostic' if args.advance_booking_workers else
                                'role_profile_selector' if args.role_profiles_only else
                                'representative_space_tree' if args.space_tree_only else
                                'representative_classification_tree' if args.classification_tree_only else 'existing_workload'),
                'threshold_seconds':3,'page_size':(25 if args.role_profiles_only else [25,50,100] if args.counter_pages_only else [4,5,6,10,24,25,50] if args.space_tree_only else 50 if args.classification_tree_only else args.mailbox_page_size if args.mailbox_only else
                                                50 if args.classification_schemes_only or args.audit_only else 100),
                'result_cap':None if args.counter_pages_only or args.mailbox_only or args.classification_schemes_only or args.classification_tree_only or args.space_tree_only or args.role_profiles_only else 1000,
                'classification_scheme_browse':args.classification_schemes_only,
                'audit_trail':args.audit_only,
                'mailbox_rows_per_folder':2400 if args.mailbox_only else None,
                'source_sha256':source_hashes,
                'compare_file_scores':args.compare_file_scores,
                'storage_experiment':inspect(c, args.vector_storage),
                'work_mem':c.execute('SHOW work_mem').fetchone()['work_mem'],
                'shared_buffers':c.execute('SHOW shared_buffers').fetchone()['shared_buffers'],
                'global_ranking_work_mem':ranking_memory,
                'search_execution':search_settings,
                'jit_default':c.execute('SHOW jit').fetchone()['jit'],
                'jit_available':c.execute('SELECT pg_jit_available() AS value').fetchone()['value'],
                'search_jit':('browse preserves the pooled connection setting' if args.counter_pages_only or args.classification_schemes_only or args.classification_tree_only or args.space_tree_only
                              else 'disabled only within search execution; previous setting restored'),
                'data_checksums':c.execute('SHOW data_checksums').fetchone()['data_checksums'],
                'wal_log_hints':c.execute('SHOW wal_log_hints').fetchone()['wal_log_hints'],
                'fixture_maintenance':('VACUUM ANALYZE after bulk load. ANALYZE after space, scan item and descendant loads.'
                                       if args.space_tree_only else 'VACUUM ANALYZE after bulk load; no search warm-up'),
                'post_load_idle_seconds':args.settle_seconds,
                'diagnostics':'Artifact writes buffered until all requests finish; oracle and EXPLAIN remain between timed requests',
                'cpu_count':os.cpu_count()},indent=2))
        print('Fixture ready',flush=True)
        if args.settle_seconds:
            print(f'Idling {args.settle_seconds} seconds after bulk-load maintenance; no search warm-up',flush=True)
            time.sleep(args.settle_seconds)
        buffered = BufferedOutput(args.output)
        try:
            if args.read_contention:
                from tools.read_performance import exercise_reads
                from tools.search_benchmark_support import sample_waits_and_io
                with sample_waits_and_io(buffered, url):
                    exercise_reads(url, buffered, args.repeats, boxes=args.space_tree_only)
            elif args.controlled:
                from tools.controlled_performance import exercise_controlled
                from tools.search_benchmark_support import sample_waits_and_io
                with sample_waits_and_io(buffered, url):
                    exercise_controlled(url, buffered, args.repeats, packing=args.space_tree_only)
            elif args.role_profiles_only:
                from tools.role_profile_performance import exercise_profiles
                exercise_profiles(url, buffered, args.repeats)
            elif args.space_tree_only:
                from tools.physical_space_performance import exercise as exercise_spaces
                from tools.search_benchmark_support import sample_waits_and_io
                with sample_waits_and_io(buffered, url, predicate_locks=True):
                    exercise_spaces(url, buffered, args.repeats, advance_workers=args.advance_booking_workers,
                                    retain_approvers=args.retain_test_approvers)
            elif args.counter_pages_only:
                from tools.code_generator_counter_performance import exercise as exercise_counter_pages
                exercise_counter_pages(url, buffered, args.repeats)
            elif args.classification_tree_only:
                from tools.classification_tree_performance import exercise_owned
                exercise_owned(url,buffered,args.repeats)
            elif args.code_generators_only:
                from tools.code_generation_ordering_performance import exercise_owned
                exercise_owned(url,buffered,args.repeats)
            elif args.audit_only:
                from tools.audit_search_performance import exercise_audit_only
                exercise_audit_only(url, buffered, args.repeats)
            elif args.mailbox_only:
                from tools.search_mailbox_performance import exercise_mailboxes
                exercise_mailboxes(buffered, args.repeats, args.mailbox_page_size)
            elif args.classification_schemes_only:
                from tools.classification_scheme_browse_performance import exercise as exercise_scheme_browse
                exercise_scheme_browse(url, buffered, args.repeats)
            elif args.typed_search_only:
                from tools.structured_type_search_performance import exercise as exercise_structured
                exercise_structured(url, buffered, args.repeats, type_ui=args.type_ui)
            elif args.type_visibility_only:
                from tools.resource_type_visibility_performance import exercise as exercise_visibility
                exercise_visibility(url,buffered,args.repeats)
            else:
                from tools.search_benchmark_support import sample_waits_and_io
                with sample_waits_and_io(buffered, url):
                    exercise(buffered,args.repeats,type_text=args.type_text,code_generators=args.code_generators,
                             compare_file_scores=args.compare_file_scores,
                             ranking_baseline=args.ranking_baseline)
        finally:
            buffered.flush()
    except BaseException as error:
        (args.output/'failure.json').write_text(json.dumps({
            'type':type(error).__name__, 'message':str(error),
            'traceback':traceback.format_exc()},indent=2))
        raise
    finally:
        try:
            if created:
                with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
                (args.output/'cleanup.json').write_text(json.dumps({'database':name,'dropped':True}))
                print('Dropped disposable database '+name,flush=True)
        finally:
            monitor.close()


if __name__=='__main__':main()
