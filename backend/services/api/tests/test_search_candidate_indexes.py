"""Index upgrade parity and uncommon configuration matching; disposable runner only."""
import os
from pathlib import Path

import psycopg
from psycopg import sql
import pytest

from .test_full_text_search_phase3 import _grant_phase3_privileges, _publish_component, _upload


def test_search_index_upgrade_preserves_data_and_matches_canonical_schema(client, record):
    names = ['digital_components_filename_vector_gin', 'component_search_other_config_idx',
             'record_search_other_config_idx', 'aggregation_search_other_config_idx']
    with psycopg.connect(os.environ['DATABASE_URL']) as c:
        before = c.execute('SELECT indexname,indexdef FROM pg_indexes WHERE indexname=ANY(%s) ORDER BY indexname', (names,)).fetchall()
        assert len(before) == len(names)
        document = c.execute('SELECT * FROM record_search_documents WHERE record_id=%s', (record['id'],)).fetchone()
        for name in names:
            c.execute(sql.SQL('DROP INDEX {}').format(sql.Identifier(name)))
        c.execute("DELETE FROM schema_migrations WHERE version='109_search_candidate_indexes'")
        c.commit()
        migration = Path(__file__).resolve().parents[4] / 'database/migrations/109_search_candidate_indexes.sql'
        c.execute(migration.read_text(), prepare=False)
        after = c.execute('SELECT indexname,indexdef FROM pg_indexes WHERE indexname=ANY(%s) ORDER BY indexname', (names,)).fetchall()
        assert before == after
        assert c.execute('SELECT * FROM record_search_documents WHERE record_id=%s', (record['id'],)).fetchone() == document


def test_schema_verifier_folds_equivalent_config_arrays_but_keeps_predicate_differences(client):
    from psycopg.rows import dict_row
    from tools.verify_canonical_schema import normalized_index_predicate
    with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row) as c:
        def normalized(predicate):
            return normalized_index_predicate(c,'public','digital_component_search_chunks',predicate)
        current="text_search_config NOT IN ('simple'::regconfig,'english'::regconfig,'arabic'::regconfig)"
        dumped="text_search_config::oid <> ALL (ARRAY['simple'::regconfig::oid,'english'::regconfig::oid,'arabic'::regconfig::oid])"
        assert normalized(current)==normalized(dumped)
        assert normalized(current)!=normalized(current.replace("'arabic'","'french'"))
        assert normalized(current)!=normalized(current.replace('NOT IN','IN'))


@pytest.mark.parametrize('configuration,text,query', [
    ('pg_catalog.english', 'approvals', 'approval'),
    ('pg_catalog.arabic', 'وثيقة', 'وثيقة'),
    ('pg_catalog.french', 'archives', 'archives'),
])
def test_metadata_fallback_keeps_each_installed_configuration(client, record, configuration, text, query):
    from .test_application_settings import save
    assert save(client, {'FULL_TEXT_SEARCH_ENABLED': True}).status_code == 200
    _grant_phase3_privileges()
    with psycopg.connect(os.environ['DATABASE_URL']) as c:
        c.execute('UPDATE record_search_documents SET text_search_config=%s::regconfig,search_vector=to_tsvector(%s::regconfig,%s) WHERE record_id=%s',
                  (configuration, configuration, text, record['id']))
    response = client.post('/api/v1/full-text-search', json={
        'result_types': ['records'], 'record_where': {'full_text': {'query': query, 'sources': ['metadata']}}})
    assert response.status_code == 200, response.text
    assert [item['record']['id'] for item in response.json()['items']] == [record['id']]


def test_metadata_hit_keeps_rank_from_nonmatching_component_chunk(client, record):
    # Cover-density ranking can be positive for a chunk that fails a negated
    # query. Scoring only GIN-matching chunks would silently change the ranking.
    from .test_application_settings import save
    assert save(client, {'FULL_TEXT_SEARCH_ENABLED': True}).status_code == 200
    _grant_phase3_privileges()
    component = _upload(client, record)
    _publish_component(component, 'cat dog', configuration='pg_catalog.simple')
    with psycopg.connect(os.environ['DATABASE_URL']) as c:
        c.execute("UPDATE records SET title='cat' WHERE id=%s", (record['id'],))
        expected, chunk_matches = c.execute("""
            SELECT (ts_rank_cd(metadata.search_vector, q.value) +
                    ts_rank_cd(chunk.search_vector, q.value))::float8,
                   chunk.search_vector @@ q.value
            FROM record_search_documents metadata
            JOIN digital_component_search_chunks chunk ON chunk.digital_component_id=%s
            CROSS JOIN (SELECT websearch_to_tsquery('simple','cat -dog') AS value) q
            WHERE metadata.record_id=%s
        """, (component['id'], record['id'])).fetchone()
        assert not chunk_matches
    response = client.post('/api/v1/full-text-search', json={
        'result_types': ['records'], 'record_where': {'full_text': {'query': 'cat -dog'}}})
    assert response.status_code == 200, response.text
    assert response.json()['items'][0]['score'] == expected


@pytest.mark.parametrize('query,chunks,matches', [
    ('alphaprobe betaprobe', ['alphaprobe betaprobe'], True),
    ('alphaprobe betaprobe', ['alphaprobe', 'betaprobe'], False),
    ('alphaprobe -betaprobe', ['alphaprobe betaprobe'], False),
    ('alphaprobe -betaprobe', ['alphaprobe', 'betaprobe'], True),
    ('"alphaprobe betaprobe"', ['alphaprobe betaprobe'], True),
    ('"alphaprobe betaprobe"', ['alphaprobe', 'betaprobe'], False),
])
def test_documented_chunk_local_matching_is_shared(client, record, query, chunks, matches):
    """FTS-66: retain the explicitly approved multi-chunk limitations.

    A minus word inside a full-text string is local to its matching vector;
    these cases do not change outer JSON Boolean predicate semantics.
    """
    from .test_application_settings import save
    from uuid import uuid4
    assert save(client, {'FULL_TEXT_SEARCH_ENABLED': True}).status_code == 200
    _grant_phase3_privileges()
    component = _upload(client, record)
    _publish_component(component, chunks[0], configuration='pg_catalog.simple')
    with psycopg.connect(os.environ['DATABASE_URL']) as c:
        for number, text in enumerate(chunks[1:], 1):
            c.execute('''INSERT INTO digital_component_search_chunks
                (digital_component_id,chunk_no,extracted_text,search_vector,text_search_config)
                VALUES (%s,%s,%s,to_tsvector('simple',%s),'simple')''',
                (component['id'], number, text, text))
    leaf = {'full_text': {'query': query, 'sources': ['components']}}
    for endpoint, request in [
        ('/api/v1/full-text-search', {'record_where': leaf, 'result_types': ['records']}),
        ('/api/v1/records/advanced-search', {'where': leaf}),
        ('/api/v1/records/search', {'where': leaf}),
    ]:
        response = client.post(endpoint, json={**request, 'tab_id': str(uuid4())})
        assert response.status_code == 200, response.text
        items = response.json()['items']
        assert bool(items) is matches, (endpoint, query, chunks, response.text)
        if matches:
            actual = items[0]['record']['id'] if endpoint.endswith('full-text-search') else items[0]['id']
            assert actual == record['id']


def test_component_ranking_reuses_only_equivalent_scores(client, record):
    """Compare the global score with all chunks, including name-only hits."""
    from .test_application_settings import save
    assert save(client, {'FULL_TEXT_SEARCH_ENABLED': True}).status_code == 200
    _grant_phase3_privileges()
    first = _upload(client, record, "filenameprobe summary.txt")
    second = _upload(client, record, "second.txt", order=2)
    _publish_component(first, "cat", configuration="pg_catalog.simple")
    _publish_component(second, "cat cat cat dog", configuration="pg_catalog.simple")
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        for number, config, text in [(1, "simple", "cat cat"), (2, "french", "archives"),
                                     (3, "arabic", "وثيقة"), (4, "english", "approved")]:
            c.execute("""INSERT INTO digital_component_search_chunks
                (digital_component_id,chunk_no,extracted_text,search_vector,text_search_config)
                VALUES (%s,%s,%s,to_tsvector(%s::regconfig,%s),%s::regconfig)""",
                (first["id"], number, text, config, text, config))
        c.commit()
        for term in ("filenameprobe", "cat", "cat -dog", "archives", "وثيقة", "approved"):
            score = c.execute("""SELECT max(ts_rank_cd(search_vector,
                websearch_to_tsquery(text_search_config,%s)))::float8
                FROM digital_component_search_chunks WHERE digital_component_id=ANY(%s)""",
                (term, [first["id"], second["id"]])).fetchone()[0]
            result = client.post("/api/v1/full-text-search", json={
                "result_types": ["records"],
                "record_where": {"full_text": {"query": term, "sources": ["components"]}},
            })
            assert result.status_code == 200, result.text
            assert [(r["record"]["id"], r["score"]) for r in result.json()["items"]] == [(record["id"], score)], term
            # Check both sources with a second file and different dictionaries.
            combined = c.execute("""SELECT (ts_rank_cd(search_vector,
                websearch_to_tsquery(text_search_config,%s)) + %s::real)::float8
                FROM record_search_documents WHERE record_id=%s""",
                (term, score, record["id"])).fetchone()[0]
            response = client.post("/api/v1/full-text-search", json={
                "record_where": {"full_text": {"query": term}}, "result_types": ["records"],
            })
            assert response.status_code == 200, response.text
            assert [(r["record"]["id"], r["score"]) for r in response.json()["items"]] == [
                (record["id"], combined)
            ], term


def test_combined_ranking_keeps_hits_without_chunks(client, record):
    """A file name or the metadata alone can identify a visible record."""
    from .test_application_settings import save
    assert save(client, {'FULL_TEXT_SEARCH_ENABLED': True}).status_code == 200
    _grant_phase3_privileges()
    component = _upload(client, record, "onlyfilenameprobe.txt")
    _publish_component(component, "temporaryprobe", configuration="pg_catalog.simple")
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("DELETE FROM digital_component_search_chunks WHERE digital_component_id=%s", (component['id'],))
    response = client.post("/api/v1/full-text-search", json={
        "record_where": {"full_text": {"query": "onlyfilenameprobe.txt"}},
        "result_types": ["records"],
    })
    assert response.status_code == 200, response.text
    assert [(r['record']['id'], r['score']) for r in response.json()['items']] == [(record['id'], 0)]
