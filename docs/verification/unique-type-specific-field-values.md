# Unique type-specific values — implementation and verification

[Approved specification](../../specs/unique-type-specific-field-values.md) · [Implementation plan](../../specs/unique-type-specific-field-values-implementation-plan.md)

## Database foundation

Migration 132 adds an off-by-default setting to each field. A cascading foreign key carries it to that field’s stored values in the same transaction. Enabling Unique checks existing rows while PostgreSQL coordinates concurrent writes. Each resource-kind partition enforces equality of the stable field ID and the typed value. The hash exclusion index accommodates long text and rechecks full-value equality on a hash match. A regression finds two different values with the same PostgreSQL index hash and saves both.

The pre-change baseline passed 10 existing foundation and generator cases. The corrected fresh-schema run passed 13 checks, including activation racing a write and two writers competing for a value. A separate populated migration 131 database retained both copies of an existing duplicate after upgrade and rejected enabling Unique on that field. The six canonical installation and incremental upgrade checks passed, including comparison of the fresh and upgraded schema dumps. During verification, the existing foundation suite caught an incorrect SQL error class for a missing field ID. The trigger now returns the expected foreign-key violation. The runner removed the disposable databases.

[Database regression cases](../../backend/services/api/tests/test_unique_type_values.py) · [Fresh and populated installation checks](../../tools/tests/test_fresh_database_install.py)

## Administration and resource writes

The same field editor and API handle both resource kinds. A duplicate resource value returns HTTP 409 with the field ID and its translated label. The error lookup projects the field definition only. Field-definition changes use the existing optimistic version and history event. Resource writes and field-value changes share a transaction so a conflict preserves the previous assignment. The five focused API cases verified manual creation and edit, rollback, a hidden holder, denied administration, draft preservation separate-file batch rollback, retention on closure, and release after an authorized clear. The final run also checked Arabic field names, stale definition edits, and a failed confirmed reassignment between two populated types. The focused WebUI and Arabic terminology run passed 73 checks.

[API regression cases](../../backend/services/api/tests/test_unique_type_api.py)

## Generated values

UF-05, UF-06 and UF-09 use the database comparison applied to manual values. The allocator probes complete candidates in increasingly large groups, up to 1,024 per query, using the configured increment. It accounts for explicit values anywhere in the same batch. Only the final write establishes ownership. A race with a manual writer rolls back the automatic attempt, including its counter change, before retrying. Fixed patterns and duplicate manual inputs report a field conflict. The same scope checks apply when defining a generator and when enabling Unique on an existing target.

Seven focused integration cases passed. They covered both resource kinds, read-only previews, Unicode-equivalent manual values, consecutive occupied serials, a manual claim on a separate connection between allocation and insert, file-drop ordering, failed creation, counter rollback and idempotent replay. Both configuration directions were exercised for parent and classification scopes. An upgrade of a populated migration 131 database also preserved an existing generator and correctly skipped its pre-upgrade manual value. [Generator regression cases](../../backend/services/api/tests/test_unique_type_generators.py)

## Integrated verification

The integrated fresh-database suite passed **354** generator, resource-type, uniqueness and file-drop cases. Six upgrade-only cases were deselected in that run. Migration 132 was tested separately against populated migration 131 data. The existing installation suite passed all six checks against the final schema, including fresh/upgraded dump equivalence.

Chrome passed 16 scenarios with the real WebUI and API in English and Arabic. The checks exercised the Unique checkbox, incompatible defaults, duplicate feedback, correction, typed details, record drafts and confirmed reassignment for both resource kinds. The defaulted-field creation case has its own type so it can exercise static defaults independently of the unique-field cases. [Browser scenarios](../../tools/webui_browser_resource_types.py)

The structured and full-text resource-type regressions passed 15 cases. They exercised type-specific sorting and paging, saved-search access after a grant change, full-text freshness and two concurrent metadata writers. Five new catalogue entries have English source messages and Arabic drafts. Catalogue order, hashes and placeholders were verified. All 4,376 prior Arabic entries retained their text and provenance. The browser tests used translations published only within their disposable fixture.

### Populated writes

Local Apple Silicon, macOS 15.6.1, PostgreSQL 18.4 without LLVM JIT. Each resource kind began with 6,000 resources holding distinct manually entered values. The tests timed complete in-process API requests, including transaction completion. The stress workload used three rounds of eight simultaneous requests targeting one type, parent and counter through the same signed-in test client. Other local verification ran on the host during this measurement. The small sample sizes and shared host limit comparisons between runs.

| Operation | Samples per kind | Record median / p95 / max (s) | Aggregation median / p95 / max (s) |
| --- | ---: | --- | --- |
| Enable Unique on populated data | 3 | 0.225 / 0.262 / 0.262 | 0.263 / 0.438 / 0.438 |
| Disable Unique | 2 | 0.155 / 0.155 / 0.155 | 0.167 / 0.201 / 0.201 |
| Manual creation, Unique off | 5 | 0.072 / 0.731 / 0.731 | 0.223 / 0.953 / 0.953 |
| Manual creation, Unique on | 5 | 0.041 / 0.072 / 0.072 | 0.099 / 0.102 / 0.102 |
| Automatic creation after 2,000 occupied values | 3 | 0.099 / 0.123 / 0.123 | 0.158 / 0.250 / 0.250 |
| Eight simultaneous creators | 24 | 0.552 / 1.895 / 3.177 | 0.401 / 1.033 / 1.193 |

Throughput in the concurrent rounds was 4.06 records/s and 9.25 aggregations/s. All 48 creations received the expected distinct values. The final counter was 6,027 for each kind. One record creation took 3.177 s. All other feature samples finished within three seconds. The three-second interactive search budget applies separately to list and search requests.

A separate observer sampled active backends every 20 ms during measurement. It observed a blocked backend in 287 record backend-samples and 291 aggregation backend-samples. Tuple and transaction-ID waits predominated. These are observations across workers, not counts of separate blocking incidents. The samples do not establish the cause of the slowest request. [All samples, host and waits](unique-type-values-performance.json) · [Reproducible workload](../../backend/services/api/tests/measure_unique_type_values.py)

### Final three-second search gate

**Phase 4 complete · 30 November 2026.** Functional verification passed. The user accepted the seven first-page Global Search requests that exceeded three seconds for `common OR universal`. The query matched all 204,012 resources visible to the test user, and the slowest first page took 3.6966 s. This acceptance applies to the recorded run. Future changes remain subject to the three-second search target.

The final run began after the integrated suite exited and dropped its database. Both runs used the same mixed-type fixture of 51,003 aggregations, 153,009 records and 306,018 chunks on the local PostgreSQL 18.4 host. Both used three rounds, a 1,000-hit cap and 30 seconds after maintenance without search warm-up. The host remained shared. The earlier run overlapped regression testing and serves as a preliminary measurement only.

| Run | HTTP responses | Median | p95 | Maximum | Over 3 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Preliminary, with concurrent regressions | 1,566 | 0.208 s | 0.645 s | 7.334 s | 22 |
| Final, after the other test runners exited | 1,566 | 0.158 s | 0.482 s | 3.697 s | 7 |

All seven final overruns were first-page Global Search requests for `common OR universal` across records and aggregations. The table gives every measured first-page time for this query under the three page sizes. Bold indicates an overrun.

| Requested page size | Round 1 | Round 2 | Round 3 |
| --- | ---: | ---: | ---: |
| 100 | **3.3764 s** | 2.2476 s | 2.1391 s |
| 10 | **3.4381 s** | **3.4839 s** | **3.1296 s** |
| 25 | **3.3356 s** | **3.0634 s** | **3.6966 s** |

The final broad metadata-only first pages took 0.822–0.945 s and content-only first pages took 1.607–1.769 s. All 684 tab-cache requests, including Advanced Search, saved searches and field sorting, finished within the target, with a maximum of 2.268 s. Both runs passed result counts, ranking, paging and access checks. Their nonzero exits came from recorded response times. The change in timings between runs does not establish a cause or attribute the remaining overruns to uniqueness enforcement.

Both search databases were dropped. The compressed report contains each sample, each overrun, per-workload latency distributions, host settings and cleanup. The complete plans, ranked IDs, scores, host monitoring and submitted criteria remain in the two local run directories. [Search measurements](unique-type-values-search.json.gz) · [Search gate](../../tools/check_search_performance.py)

### Reproducing the feature checks

Run from the repository root with the local API virtual environment. Each database runner below owns and drops its disposable databases. The populated rehearsal uses the last schema revision before migration 132.

```sh
backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py \
  backend/services/api/tests/test_unique_type_values.py \
  backend/services/api/tests/test_unique_type_api.py \
  backend/services/api/tests/test_unique_type_generators.py -k 'not populated_upgrade'

backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py \
  --baseline-ref=84d84604 --migration=database/migrations/132_unique_type_field_values.sql \
  --seed-required-reference-data --defer-migrations-to-test \
  backend/services/api/tests/test_unique_type_values.py::test_populated_upgrade

backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py \
  backend/services/api/tests/measure_unique_type_values.py -s

PYTHONPATH=. backend/services/api/.venv/bin/python -m pytest -q tools/tests/test_fresh_database_install.py
```
