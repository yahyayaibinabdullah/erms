# Move orders and space selection, 31 December 2026

This report covers [MO revision 1.1](../../specs/physical-move-orders.md),
[SPM revision 1.65](../../specs/physical-records-and-space-management.md)
and the [operating instructions](../physical-space-operations.md#work-with-a-move-order).
The [initial acceptance record](physical-move-orders-2026-12-30.md) retains
the original test results. The [approved design](../../mockups/move-orders/workspace.html)
uses local data. Its example controls are only for review.

## What changed

A worker can find a move without opening each order. The directory uses the
Boxes table layout. It shows the route, responsible worker, progress, status
and last activity. A worker can switch between all permitted orders and
personal orders. A separate filter panel keeps less frequent criteria available.

In the source and destination searches, **Name, code or address** and **Site**
remain visible. **Filters** shows **Space type** and **Security level**.
The badge counts active secondary criteria. Closing the panel keeps their
values. An empty search or a Site alone cannot list the spaces.

| Check | Evidence and result |
| --- | --- |
| T01, MO-01 and MO-11 | [The API scenarios](../../backend/services/api/tests/test_move_acceptance.py) use 1, 2, 12 and 50 workers. Tests cover authorized counts, worker choices, sorting and paging. A user without access saw no restricted order or worker. |
| T01a, MO-01, MO-03 and MO-04 | [Chrome](../../tools/webui_browser_area.py) opened a new order. Opening Filters sent no space search. Security level remained active after collapse. The browser requested five results at offsets 0 and 5 with the same submitted criteria. A fresh search selected a Bay. |
| T02 to T09, MO-02 to MO-08 | [API checks](../../backend/services/api/tests/test_physical_moves.py) and the acceptance suite ran again. Chrome exercised both placement methods, a competing hold and recovery. The earlier record gives the full handling and capacity cases. |
| T10 and T10a, MO-08 to MO-10 | [Interaction checks](../../frontend/webui/interaction/tests/test_move_orders.py) cover the work pages and issue navigation. Chrome picked and placed units, opened the A4 route preview, closed it without changing the order version and checked history. |
| T11 to T13, MO-09 to MO-11 | API tests cover handover, restrictions, idle review and paper controls. The earlier record describes the file and barcode checks. The on-screen route preview uses live trip data. The issued PDF uses the configured Word template. An administrator's custom page layout can differ from the screen preview. |
| T14, MO-12 | See the plan review and measurements below. Hardware checks for the printer and scanner remain deferred. |

The final run passed **38 API tests**, **107 WebUI and interaction tests**
and **7 Chrome checks**. Chrome used one sign-in and three workflow checks
in each language. Checks included the Boxes view, worker menu, narrow layout,
active secondary filter, paging and both placement methods. The API runner
reported two dependency deprecation warnings. The route policy inventory
was the same after regeneration.

See the [English directory](../../specs/assets/physical-move-orders/orders-en.png),
[Arabic filters](../../specs/assets/physical-move-orders/order-filters-ar.png),
[new order](../../specs/assets/physical-move-orders/new-order-en.png),
[pickup page](../../specs/assets/physical-move-orders/work-pick-en.png)
and [Arabic-first route preview](../../specs/assets/physical-move-orders/picklist-preview-ar.png).

## Data access and independent review

The only new queries in this revision are in the
[order service](../../backend/services/api/physical_moves.py).
The independent SQL reviewer asked for two changes. Resolve the Site code
once. Calculate the placement sort key after the access check. Both corrections
passed the second review.

| Review case | Observed work |
| --- | --- |
| Site and worker | One indexed lookup on space_root_code, then a bitmap lookup of orders. The exact worker case used move_order_worker. |
| Broad and placement sort | One access set for 104 visible orders. Five page rows led to five JSON expansions for the page. The small fixture used some sequential joins. Each ran once. |
| Denied | The worker selector excluded all 104 orders. The denied worker case excluded six of six. |
| All 14 final plans | No temporary reads or writes. The PostgreSQL build had no LLVM JIT support. These plans do not establish performance at a larger order volume. |

The checksums for physical_bulk_options.py, physical_placement.py,
physical_bulk.py and physical_runs.py matched the copies before the redesign.
No space search SQL, index, migration or persistent database setting changed
in this revision. The review evidence is in the local run directory
`.runtime/move-ui/final-*.json`. The file `search.before` contains the hashes.

## Catalogue

The local demo6 sync stored 29 missing Arabic drafts. It protected 5,864
existing translations. No draft was published. Both catalogues have 5,893
matching, sorted keys. Checks verified the source hash, nonempty text,
provenance, placeholders and active references. The Arabic terminology check
verified 1,205 uses of all 37 mappings. Publication remains with the administrator.

## Measurements

All times are in milliseconds. The [measurement file](physical-move-ui-2026-12-31.json)
contains the samples and the comparison results. The three-second limit
applies to each response. The p95 column uses the nearest rank. Some rows
below break down the row above them. Do not add those counts.

The Mac had eight logical processors, macOS 15.6.1 on ARM64, Chrome
159.0.8154.113 and PostgreSQL 18.4. The space runner used 4 MB of work
memory. The broader search runner used 16 MB on its private server. The
search fixture had 51,003 aggregations, 153,009 records, 306,018 text chunks
and 175,283 audit events. The broad combined search matched 204,012 objects
before the 1,000-result cap. The global pages held up to 100 results.
The initial one-minute load average was 8.23 for the space suite and 5.57
for search. The suites ran in sequence.

The directory measurement exercised the API with one caller at a time.
The fixture grew from 6 orders for 1 worker to 104 for 50 workers. These
are assigned workers, not concurrent sessions. The test compared returned
identifiers and progress with the saved receipts. It also checked access
after revocation. Order pages held five rows. This is the first measurement
for this directory profile.

| Workload | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Order list and worker choices | 132 | 6.03 | 7.54 | 9.38 |
| Order list only | 113 | 6.01 | 7.54 | 9.38 |
| Worker choices only | 19 | 6.25 | 7.85 | 7.85 |
| Global Search | 192 | 40.00 | 646.50 | 1,625.70 |
| Advanced, saved and list searches | 708 | 79.05 | 353.10 | 1,369.40 |
| Global Search UI page requests | 18 | 485.85 | 1,488.20 | 1,488.20 |
| Activity | 18 | 12.00 | 69.74 | 69.74 |
| Records in an aggregation | 273 | 79.60 | 147.60 | 205.50 |
| Audit trail | 42 | 50.66 | 67.17 | 68.07 |

### Physical space performance

One browser client used a Site with 78,524 spaces, including 76,800 slots.
The separate populated API fixture used 105 Sites and 111 Site staff after
the selector test. The two browser passes used five results per space
search. The request stress profile used 50 rows per page. The normal
request profile used five or ten rows. The browser ran alone.

The initial run completed all measurements. Its default comparison exited
with an error. The stored reference used Chrome 159.0.8154.108. The current
Chrome patch was 113. We kept the original result. The same samples passed
the comparison with 406 shared groups from the 28 December reference and
353 from the earlier matching reference. The comparison flags a median
increase of at least 50 ms and at least 30%. New groups have no historical
comparison. The full repeat used the 28 December reference from the start.
Its initial one-minute load average was 11.38.

| First run | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Space API, all | 5,448 | 19.38 | 50.25 | 984.03 |
| Normal pages and operations | 5,439 | 19.39 | 50.13 | 984.03 |
| Request stress pages | 9 | 17.96 | 55.61 | 55.61 |
| Browser tab changes | 54 | 63.00 | 83.00 | 277.00 |
| Large Site search requests | 14 | 399.98 | 430.40 | 430.40 |

The first two source searches took 314 and 329 ms. Destination searches
took 391 and 402 ms. The Security level searches took 390 and 401 ms.
No first-run space, directory or search sample exceeded three seconds.

| Repeat with matching reference | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Space API, all | 5,448 | 15.57 | 34.65 | 780.63 |
| Normal pages and operations | 5,439 | 15.57 | 34.59 | 780.63 |
| Request stress pages | 9 | 22.71 | 41.20 | 41.20 |
| Browser tab changes | 54 | 57.50 | 84.00 | 95.00 |
| Large Site search requests | 14 | 386.70 | 438.87 | 438.87 |

| Search at the large Site | First pass (ms) | Second pass (ms) |
| --- | ---: | ---: |
| Source | 331.56 | 323.48 |
| Destination | 385.35 | 387.57 |
| Security only | 382.39 | 385.84 |
| Destination without level | 401.47 | 383.88 |
| Last page | 438.87 | 422.95 |
| Address | 400.80 | 429.47 |
| No match | 385.38 | 387.95 |

The repeat compared 406 groups with the same host and data profile.
No group exceeded the regression threshold.
Every response finished within three seconds.
All runners removed their disposable databases. The isolated servers shut down.

## Repeat these checks

Use a new output path for each run. The runners below create and remove
disposable databases. Do not point a test at demo6. Run one measurement
suite at a time. Select a reference with the same Chrome build, PostgreSQL
version, data and host profile. Keep the first report if a comparison fails.

```sh
export PYTHONPATH=.
P=backend/services/api/.venv/bin/python
U=frontend/webui/.venv/bin/python
OUT=$(mktemp -d .runtime/move-checks.XXXXXXXX)

"$P" tools/run_disposable_acl_tests.py \
  backend/services/api/tests/test_move_acceptance.py \
  backend/services/api/tests/test_physical_moves.py
"$U" -m pytest -q --asyncio-mode=auto \
  frontend/webui/interaction/tests/test_bulk_review.py \
  frontend/webui/interaction/tests/test_move_orders.py \
  frontend/webui/tests/test_bulk_space_views.py \
  frontend/webui/tests/test_bulk_movement_plan.py
"$P" tools/isolated_postgres.py "$OUT/browser.log" \
  tools/run_webui_integration.py --fixed-fixture --browser chrome \
  --browser-scope physical-orders --output "$OUT/browser"
"$P" tools/run_disposable_acl_tests.py -p tools.move_directory_timings \
  --move-timings="$OUT/directory.json" \
  backend/services/api/tests/test_move_acceptance.py::test_order_directory_with_one_to_fifty_workers
"$P" tools/isolated_postgres.py --work-mem-mb 16 "$OUT/search.log" \
  tools/check_search_performance.py --output "$OUT/search"
"$P" tools/check_space_performance.py --output "$OUT/space" \
  --baseline .runtime/notice-profiles/historical/summary.json
```

The last reference is local to the test machine. For another machine, see
the [space benchmark procedure](../physical-space-release.md#space-performance-check-after-each-change).
Keep the raw plans, expected results, returned identifiers, ranks, timings
and server logs with the run. This run used `.runtime/move-ui/`. The summary
file records the measurements separately from the raw evidence.

## Specification quality checklist

| Item | Result | Evidence |
| --- | --- | --- |
| 01. Language | Pass | Reviewed the instructions, terms and examples against the simplified language target. This is a writing review, not formal certification. |
| 02. Header | Pass | The header identifies revision 1.1, author, approval, date and SPM 1.65. |
| 03. Structure | Pass | Purpose and scope come first. The 12 sections follow the prescribed order. |
| 04. Terms | Pass | Sections 2 to 5 distinguish a physical unit, capacity, assignment and hold. |
| 05. References | Pass | Checked the 131 local references in the specification, including section targets. |
| 06. Decisions | Pass | Sections 4 to 6 compare the options. The 50-worker scenario and large Site results give measured workloads. |
| 07. Print examples | Pass | Section 7 gives the template fields, samples and the software preview. Hardware checks remain separate. |
| 08. Illustrations | Pass | The reader contains the conceptual diagrams and live captures. Chrome opened the original scenarios and the revised workspace, including its search entry. |
| 09. Code samples | Not applicable | The specification has no implementation code samples. The commands above are for the test operator. |
| 10. Consistency | Pass | The illustrations show example work. The screenshots show the test Sites. Both distinguish the planned destination from the confirmed location. |
| 11. Decisions | Pass | Section 10 retains the authority, idle review and paper rules. No design decision remains open. |
| 12. Traceability | Pass | Section 11 maps the 12 requirements to 14 original checks and two added cases. Both reports identify the checks performed, timing results and deferred hardware work. |
