# Worker badge checks, 17 December 2026

See [SPM-06](../../specs/physical-records-and-space-management.md#worker-badge-administration--spm-06),
[User details](../../specs/organization-structure-browser.md#103-actions), and the
[operator procedure](../physical-space-operations.md#issue-print-or-replace-a-worker-badge).

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Issue and reprint one active identifier | [Label register](../../backend/services/api/physical_scan_labels.py) | [Badge API tests](../../backend/services/api/tests/test_worker_badges.py) check first issue, reprint, self-service, prior labels, and concurrent requests. |
| Enforce access and replace the badge | [User badge routes](../../backend/services/api/worker_badges.py) | The API tests check allowed and denied requests, inactive people, service accounts, the replacement reason, and an outdated version. |
| Reject an old badge during confirmation | [Scanner](../../backend/services/api/physical_scanning.py) | The badge tests replace a badge after review. The worker must use the new badge. [Scanner tests](../../backend/services/api/tests/test_physical_scanning.py) check the signed-in worker. |
| Show an illustrated section with a masked code | [User details](../../frontend/webui/organization_users.py) and [badge controls](../../frontend/webui/worker_badges.py) | [Chrome checks](../../tools/webui_browser_organization.py) cover both languages, code visibility, cancellation, replacement, print, and a second visit. |
| Show recent events without badge codes | [Event labels](../../frontend/webui/event_labels.py) and the user history route | API tests check event order, reason, actor, privacy, and independent audit access. The [populated fixture](../../tools/physical_space_performance.py) checks all pages. |

## Functional checks

The disposable API run passed 23 checks for badges, scanning, route policies,
and the catalogues. The runner removed the database. The WebUI passed 19
label and organization checks. The two illustrated states and the shared
barcode drawing match the approved SVG source.

Chrome 159 passed sign-in and both badge checks. The runner checked
the two illustrations, English and Arabic confirmation titles, and
the reason field at desktop and narrow widths. It checked that a second
visit masked the new code. It intercepted the browser print command
and checked all four copies, both symbols, the identifier, and the text
direction. No physical printer or scanner took part. The final evidence
is in `.runtime/worker-badge-ui-6/`. Chrome recorded four known resize
notifications during window changes and no other browser errors.
The browser runners removed all six disposable databases, including the
ones used to correct the illustration path, translations, and test timing.

The English and Arabic catalogues contain the same 5,196 keys in the same
order. The change adds 25 badge messages and two event labels. The Arabic
drafts require review. The catalogue checks cover terminology, placeholders,
source text, and the artifact hash. No translation was published.

## Physical space performance

The [population check](../../tools/physical_space_performance.py) used a
single client, 105 Sites, 51,003 aggregations, and 153,009 records. It checked
the order and identity of 25 badge events across pages of 10, 10, and 5.
It also checked an empty history and denied requests for both people. The
badge rows below are subsets of the first row. The local report includes
the four execution plans and each request time.

| Sample group | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Space API | 1,819 | 9.75 | 67.72 | 1,615.66 |
| Badge history | 9 | 6.57 | 13.34 | 13.34 |
| Badge history, access denied | 3 | 5.33 | 7.49 | 7.49 |
| Empty badge history | 3 | 5.68 | 5.75 | 5.75 |
| Empty badge history, access denied | 3 | 4.93 | 9.80 | 9.80 |
| Browser tabs, complete | 54 | 67.00 | 112.00 | 138.00 |
| Six-box placement preview | 3 | 153.29 | 158.62 | 158.62 |

The [first space run](space-worker-badge-2026-12-17-1.json) failed the
[original baseline](space-compact-grid-2026-12-16.json) comparison for one
group. The six-box preview median increased from 71.11 ms to 153.29 ms
(+82.18 ms). No space sample exceeded three seconds. The benchmark used
Chrome 159 and a Site with 78,524 spaces and 76,800 slots. It also checked
a room and a small Site. All three databases were removed.

The [repeat run](space-worker-badge-2026-12-17-2.json) used the same
baseline, fixture sizes, and thresholds. The six-box preview was again
the only regression (+57.08 ms). Neither run establishes its cause.
The benchmark measures that preview before it adds the badge history
fixture. No request or click exceeded three seconds. The runner removed
all three databases. Both runs used the host described below. No other
test suite ran during the browser measurements.

| Repeat sample group | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Space API | 1,819 | 9.18 | 57.86 | 755.49 |
| Badge history | 9 | 4.62 | 6.08 | 6.08 |
| Badge history, access denied | 3 | 2.95 | 4.09 | 4.09 |
| Empty badge history | 3 | 4.08 | 4.30 | 4.30 |
| Empty badge history, access denied | 3 | 2.48 | 2.89 | 2.89 |
| Browser tabs, complete | 54 | 67.50 | 130.00 | 172.00 |
| Six-box placement preview | 3 | 128.19 | 139.45 | 139.45 |

## General search check

The general search timing check failed. Six first-page requests exceeded
three seconds. The query was `common OR universal` across records and
aggregations. Each first request used a new tab identifier. The result
checks passed. Keep the timings for a separate search investigation.

| Sample group | Samples | Median (s) | p95 (s) | Maximum (s) | Samples above three seconds (s) |
| --- | ---: | ---: | ---: | ---: | --- |
| General search, lists, and audit pages | 936 | 0.1393 | 0.7338 | 6.8879 | 4.1744, 4.2685, 4.3770, 4.4106, 5.4406, 6.8879 |
| Global Search, reader, 10 results | 3 | 4.4106 | 5.4406 | 5.4406 | 4.3770, 4.4106, 5.4406 |
| Global Search, reader, 25 results | 3 | 4.2685 | 6.8879 | 6.8879 | 4.1744, 4.2685, 6.8879 |

The last two rows are subsets of the first row. The single client used
51,003 aggregations, 153,009 records, and 306,018 chunks. The host ran
macOS 15.6.1 on eight Arm CPUs with PostgreSQL 18.4. JIT was unavailable.
Some badge checks ran on the same host during this search run. Do not use
these times for an isolated comparison. The runner dropped the database.
The local report in `.runtime/worker-badge-search-1217/` includes result
IDs, scores, individual times, plans, and the cleanup record.

## Reproduction

Run each command from the repository root. Keep other tests idle for the
space measurements. Each database runner creates and removes its own
disposable database.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py backend/services/api/tests/test_worker_badges.py backend/services/api/tests/test_physical_scanning.py
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_webui_integration.py --fixed-fixture --browser chrome --browser-scope worker-badges
PYTHONPATH=. frontend/webui/.venv/bin/python -m pytest --asyncio-mode=auto -q frontend/webui/tests/test_physical_label_print.py frontend/webui/interaction/tests/test_organization_tree.py
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_space_performance.py
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_search_performance.py
```
