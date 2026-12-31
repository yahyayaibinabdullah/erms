# Group placement verification, 31 December 2026

This record covers [MO revision 1.2](../../specs/physical-move-orders.md#plan-the-destination-of-each-box)
and [SPM revision 1.66](../../specs/physical-records-and-space-management.md#6-bulk-relocation-and-reassignment--spm-05).
See the [implementation](../physical-space-implementation.md#revision-166),
[operator steps](../physical-space-operations.md#choose-destinations-for-five-boxes)
and [release checks](../physical-space-release.md#group-placement-and-branch-checks).
The previous [workspace report](physical-move-ui-2026-12-31.md) and
[move order report](physical-move-orders-2026-12-30.md) retain earlier evidence.

## Result

Chrome passed all 11 workflow checks. The first completed space run
flagged seven slower searches. The broader search suite recorded 11
responses over three seconds. Neither issue recurred on the repeat.
No change to the application or the limits separated the runs.
See the [timing tables](#performance-after-the-checkpoint) and
[specification checklist](#specification-quality-checklist).

## Coverage

| Check | Evidence | Result |
| --- | --- | --- |
| T04a. One range per group | [Range service](../../backend/services/api/physical_runs.py) and [API tests](../../backend/services/api/tests/test_physical_branches.py) | The first map has 40 cells when there is room. Check the last page, reservations, restricted contents and complete ranges. The browser selected the second alternative for one box. It also showed five distinct destinations in one proposal. |
| T04b. Exact destinations | [Editor](../../frontend/webui/physical_bulk_destinations.py), [draft tests](../../frontend/webui/tests/test_bulk_space_views.py) and [Chrome checks](../../tools/webui_browser_area.py) | Chrome disabled SL02 for the first box. Selecting SL06 and going back kept the earlier plan. A test restored all 20 exact choices under one branch. Changing a range to a manual plan removes the range constraint only on acceptance. |
| T04c. Branches | [Allocation](../../backend/services/api/physical_branches.py) and [branch tests](../../backend/services/api/tests/test_physical_branches.py) | A broad and a nested rule can share candidates. The plan honors a fixed choice, rejects ambiguous or missing rules and keeps all units in their own branches. Check denied access, insufficient capacity, a held box and a destination taken after review. No preview moves a box or holds a slot. |
| T01a, T07, T08. Existing paths | [Browser scenario](../../tools/webui_browser_area.py) | The scenario also tests the two area strategies, release conflict, pickup, placement, filters and history. See the run log below. |

The API, movement and acceptance suites passed 64 tests. The focused rerun
passed 17 tests after the last security precheck. These 17 repeat part of
the first suite. The four WebUI modules passed 110 tests. This includes
the default Site when no target was selected. The default-Site fallback
has a component check. The Chrome placement cases start with a selected Bay.

The [range](../../mockups/move-orders/placement.html#contiguous),
[per-item](../../mockups/move-orders/placement.html#peritem) and
[branch](../../mockups/move-orders/placement.html#branches) examples passed
the local Chrome checks with 1, 5, 10 and 20 boxes. The checks covered
paging, a failed fit, manual corrections, branch limits, the automatic
action, review, Arabic and narrow layouts. The interactive examples use
sample data. See the [live screens](../../specs/physical-move-orders.md#screens-in-the-application)
for the English and Arabic fixture results.

## Catalogue and access

The ordered English and Arabic catalogues have 5,926 matching keys.
The reference and terminology checks passed. The latter covered 1,205
uses of all 37 approved mappings. The previous entries and their metadata
matched the Git base. The hash, new draft status, text and parameters
matched. The missing-only synchronization on demo6 stored 33 Arabic drafts.
It protected 5,893 entries. No entry failed or needed generation. The
administrator can review the drafts before publication. No migration ran.

The new read route declares the existing location change rule. The
[policy inventory](../../security/operation-policy-registry.json) includes
the route. API calls with a revoked source or destination grant failed.
The checksums for the two space search modules
[physical_bulk_options](../../backend/services/api/physical_bulk_options.py)
and [physical_placement](../../backend/services/api/physical_placement.py)
did not change.

## Placement performance

The [placement test](../../backend/services/api/tests/benchmark_placement.py)
used a private PostgreSQL 18.4 instance with 16 MB of work memory. It created
78,524 spaces under one Site, including 76,800 slots. It used boxes from a
second Site. Each request had one caller. A representative Row had 960 slots.
The Room and Site probes stress the size of the candidate set. The manual
measurement reads the group for editing. It excludes user interaction.
The range request asks for five choices with a map. All values are in ms.
With three observations, the nearest-rank p95 is the maximum.

| Scope | Boxes | Action | Requests | Median | p95 | Maximum |
| --- | --- | --- | --- | --- | --- | --- |
| Row | 5 | Edit group | 3 | 6.05 | 6.37 | 6.37 |
| Row | 5 | Ranges | 3 | 19.60 | 20.19 | 20.19 |
| Row | 5 | Allocate slots | 3 | 10.59 | 12.88 | 12.88 |
| Room | 20 | Edit group | 3 | 22.67 | 27.03 | 27.03 |
| Room | 20 | Ranges | 3 | 159.95 | 288.82 | 288.82 |
| Room | 20 | Allocate slots | 3 | 97.82 | 158.90 | 158.90 |
| Site | 20 | Edit group | 3 | 12.43 | 12.91 | 12.91 |
| Site | 20 | Ranges | 3 | 682.42 | 708.73 | 708.73 |
| Site | 20 | Allocate slots | 3 | 329.29 | 339.06 | 339.06 |
| Site | 20 | No complete range | 3 | 919.12 | 1,005.83 | 1,005.83 |

All 30 final placement requests passed the three-second limit. The no-fit test
injected one security requirement above all fixture levels. It used the
actual route and query. It is a diagnostic case. These results do not
measure deep offsets, 100 boxes with different security requirements or
multiple simultaneous planners. The one-minute load averages at the
start and end were 22.12 and 25.28. Other verification work was active.

The first complete timing run failed six times. Room ranges took
3,697.54, 3,889.63 and 3,823.69 ms. Site ranges took 14,991.25,
15,194.96 and 15,006.57 ms. Do not compare the timings as a controlled
host experiment. The plans show the change in database work.

### Independent SQL review

The independent reviewer checked correctness, permissions, holds,
transaction boundaries and all 19 final execution plans. The review
identified the first-page map boundary, a restricted occupancy disclosure,
a held carrier and a change to retry digests. The fixes clamp the window,
mask inaccessible contents, reject protected carriers and omit a false
flag when serializing existing plans. The reviewer accepted the final
statements and the additional no-fit check.

The first Site plan tried the packing function at 76,800 starting points.
Ordering the segments in physical sequence lets the first page stop
after six valid windows. The sixth tells the caller that another page
exists. The window width follows actual demand. The final plan took
681.67 ms. The failed fit examined all 76,800 candidates in 1,132.43 ms
and skipped the map. Branch allocation took 323.32 ms. These are separate
instrumented statements. The API measurements exclude plan collection.
The storage traversal still needs to determine the order and claims of
the complete area. There is temporary I/O for the large range sort.
Each Site range plan read 11,593 temporary blocks and wrote 11,595.
The other 17 plans reported no temporary reads or writes. The local
PostgreSQL build had no LLVM JIT support. These results do not measure
compilation time on a JIT-enabled build.

## Runs before the checkpoint

The Chrome run just before the checkpoint passed 10 of 11
checks. The placement and recovery checks passed in both languages. During
the last Arabic check the test client requested the selected security
level. The request log recorded HTTP 200 after 20,002.67 ms. The client
had already timed out. This was the only response above three seconds in
437 requests. The median was 18.74 ms and the p95 was 147.66 ms. The
runner removed its disposable database.

The next space run started with a one-minute load average of 56.44 on
eight logical processors. The observed load reached 155.50. The host
also ran compiler processes and a virtual machine. The evidence does
not establish the cause of the timeout or the delay. The space run
stopped at the requested checkpoint before it wrote a complete sample
set. Exclude this run from comparisons.

The interrupted runner reported one database still present at shutdown.
It did not complete the individual database drop. The private server
stopped at 13:22:06 local time. The whole temporary cluster was removed.
The shutdown log and the checkpoint confirm the cleanup. The queued
suites had not started.

## Chrome verification after the checkpoint

All 11 checks passed. Chrome 159.0.8154.113 used a new fixed fixture and
one signed-in session. It saved 60 captures and reported no failed
steps. The one-minute load average went from 8.56 to 7.34. The runner
dropped the database and stopped its private server.

| Scenario | English | Arabic | Evidence |
| --- | --- | --- | --- |
| Sign in | Pass | Same session | The caller used the Settings drawer. |
| Select a Bay and use both area strategies | Pass | Pass | Preserve relative positions and recommend available spaces led to the expected addresses. |
| Plan five boxes | Pass | Pass | Five separate slots in the mapped Shelf. See the [English](../../specs/assets/physical-move-orders/placement-allocated-en.png) and [Arabic](../../specs/assets/physical-move-orders/placement-allocated-ar.png) views. |
| Choose a range, change one slot and allocate by branch | Pass | Pass | A single box used one slot. A changed choice applied to the intended item. |
| Competing hold and recovery | Pass | Pass | Both deliberate conflicts returned HTTP 409. The conflict did not expose the other order code. The original location was intact before recovery. |
| Find the order and inspect its history | Pass | Pass | The test exercised filters, five-row paging, the worker selector, the narrow screen and the completed order. |

The four allocation calls took 15.53, 13.63, 15.43 and 14.50 ms.
The security lookup took 7.45 ms in English and 7.02 ms in Arabic.
The previous timeout did not recur. For all 447 logged requests, the
median was 7.44 ms and the p95 was 41.48 ms. The maximum was 404.66 ms
for the service health check. These measurements include fixture calls.
They do not measure the time to paint a screen.

The ten new 1,440 × 1,000 captures matched the content of the ten
placement dialogs in section 6. A pixel comparison found differences in
the page header behind the dialogs and one background pixel outside the
English slot picker. The captures in the specification remain current.

The browser path used the selected Bay. Its scope was `physical-orders`.
This run did not repeat the entire hierarchy matrix. The default Site
case has a component test. Printer, scanner and CI checks were outside
this run.

## Performance after the checkpoint

The [measurement file](physical-placement-2026-12-31.json) contains timings
in milliseconds, old failures and the comparison results. The p95 uses
the nearest rank. The limit is three seconds for each bounded request.
Some table rows split a total into parts. Do not add the parts to that
total.

The Mac ran macOS 15.6.1 on ARM64 with eight logical processors. The
database version was PostgreSQL 18.4. The runs used separate disposable
databases. Each suite finished before the next one started. The regular
space benchmark used 4 MB of work memory. The broader search benchmark
used 16 MB on its private server. No persistent setting changed.

### Move order directory

One client exercised the [order and worker pages](../../backend/services/api/tests/test_move_acceptance.py).
The data grew from six orders for one worker to 104 orders for 50 workers.
Each order page had up to five rows. The worker count describes the data.
The test sent requests one at a time. It checked the order identifiers,
worker choices, progress, filters, counts and the effect of access revocation.
The one-minute load average was 6.82 at the start and 6.99 at the end.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| All directory requests | 132 | 6.87 | 7.99 | 10.11 |
| Order pages | 113 | 7.08 | 7.99 | 9.80 |
| Worker choices | 19 | 5.93 | 10.11 | 10.11 |

### Physical spaces

Each [space run](../../tools/check_space_performance.py) used the same
reference from 10:33 on 31 December. It had the same build of Chrome,
PostgreSQL version, data profile and client count. The comparison covers
465 groups. It flags a median increase of at least 50 ms **and** at least
30%. A group can fail this comparison even when all requests finish in
three seconds.

The API fixture had 105 Sites with 100 Rooms each. It retained 111 Site
staff after the selector check to match the historical workload. A single
client ran three repetitions. The usual physical request pages had five
or ten rows. The stress pages had 50 rows. The two Chrome passes each
used a separate 78,524-space Site with 76,800 slots. Each search requested
five rows. The runner compared the returned addresses and their order
with the expected list.

| Workload | Samples per run | First median | First p95 | First max | Repeat median | Repeat p95 | Repeat max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Space API, all | 5,448 | 16.51 | 36.65 | 888.88 | 17.87 | 42.12 | 876.34 |
| Usual requests | 5,439 | 16.51 | 36.55 | 888.88 | 17.86 | 42.28 | 876.34 |
| Stress pages | 9 | 20.60 | 40.23 | 40.23 | 23.34 | 40.77 | 40.77 |
| Tab changes | 54 | 60.50 | 81.00 | 114.00 | 60.50 | 74.00 | 83.00 |
| Large Site searches | 14 | 569.52 | 794.45 | 794.45 | 386.99 | 414.86 | 414.86 |

No response exceeded three seconds in either completed run. The first
comparison failed seven groups. The repeat passed all 465. Each group
below has two observations per run. The larger value in each pair is
also its p95. The increase is the first run median minus the reference
median. All values are in milliseconds.

| Five-row query | Reference median | Run 1, pass 1 | Run 1, pass 2 | Run 1 median | Increase | Run 2, pass 1 | Run 2, pass 2 | Run 2 median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Source | 327.52 | 328.70 | 661.58 | 495.14 | +167.62 | 309.29 | 324.63 | 316.96 |
| Destination | 386.46 | 412.40 | 671.75 | 542.07 | +155.61 | 388.36 | 398.45 | 393.40 |
| Security only | 384.11 | 411.89 | 672.47 | 542.18 | +158.07 | 377.81 | 396.93 | 387.37 |
| Destination without level | 392.67 | 424.56 | 684.49 | 554.52 | +161.85 | 377.85 | 389.26 | 383.55 |
| Last page | 430.91 | 477.46 | 794.45 | 635.95 | +205.04 | 411.57 | 414.86 | 413.21 |
| Address | 415.13 | 408.10 | 727.01 | 567.55 | +152.42 | 381.84 | 388.50 | 385.17 |
| No match | 386.66 | 419.13 | 776.40 | 597.76 | +211.10 | 385.62 | 372.86 | 379.24 |

For all seven queries, the second pass of the first run took longer
than its first pass. The repeat used the same code and threshold. The one-minute load
average at the start and end was 7.34 and 8.88 for the first run. It
was 6.91 and 5.02 for the second run. During the API checks the median
load was 8.36 and 6.33 respectively. During the second run the observed
load for the Chrome passes ranged from 5.02 to 7.08. The first run did
not log a separate load series during its Chrome passes. Two samples
per query cannot identify a cause.

The following checks belong to the populated API fixture. The contiguous
recommendations here use the standard workload. The earlier 30 placement
samples used a separate large Site with groups of 5 or 20 boxes.

| API check | Samples per run | First median | First p95 | First max | Repeat median | Repeat p95 | Repeat max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Contiguous recommendations | 18 | 12.05 | 19.99 | 19.99 | 11.84 | 16.35 | 16.35 |
| Recommend 40 boxes with 56 members | 3 | 46.45 | 51.41 | 51.41 | 65.87 | 68.37 | 68.37 |
| Freeze Room inventory | 3 | 23.77 | 27.95 | 27.95 | 28.97 | 38.49 | 38.49 |

### Broader search

The [search suite](../../tools/check_search_performance.py) used one
client, an authorized reader and a caller without access. It repeated
the cases three times. The fixture had 51,003 aggregations, 153,009
records, 306,018 text chunks and 175,283 audit events. The broad combined
query matched 204,012 objects. The result cap was 1,000 with up to 100
results on each Global Search page. The runner verified the expected
identifiers, scores, ordering and page boundaries where applicable.

| Workload | Samples per run | First median | First p95 | First max | Repeat median | Repeat p95 | Repeat max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Global Search | 192 | 97.45 | 1,115.00 | 3,898.00 | 40.00 | 702.10 | 1,597.90 |
| Advanced, saved and list searches | 708 | 219.70 | 917.70 | 6,685.00 | 89.10 | 403.60 | 1,715.80 |
| Global Search UI pages | 18 | 548.90 | 1,807.70 | 1,807.70 | 556.55 | 1,966.50 | 1,966.50 |
| Activity | 18 | 16.63 | 170.50 | 170.50 | 9.08 | 72.38 | 72.38 |
| Records in an aggregation | 273 | 115.90 | 232.60 | 258.30 | 92.20 | 189.80 | 296.20 |
| Child aggregations | 339 | 134.80 | 184.80 | 269.80 | 135.00 | 215.10 | 292.60 |
| Audit trail | 42 | 59.05 | 86.18 | 98.36 | 57.36 | 84.36 | 130.64 |

The first run failed the time limit on 11 of 1,590 responses. All 11 were
first pages for the authorized reader. The repeat passed all 1,590.
The longest response on the repeat was 1,966.50 ms for a Global Search
UI page. The first run remains a failed timing check. **Bold values**
below show every response above 3,000 ms in the two search runs.

| First page | Run 1, sample 1 | Sample 2 | Sample 3 | Run 2, sample 1 | Sample 2 | Sample 3 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Global, combined | **3,898.00** | **3,506.00** | **3,370.50** | 1,597.90 | 1,535.00 | 1,551.00 |
| Records, combined | **3,310.30** | 2,582.00 | 2,843.60 | 1,429.20 | 1,388.00 | 1,292.80 |
| Records, saved combined | 2,799.20 | 2,762.20 | **3,039.50** | 1,224.00 | 1,715.80 | 1,262.20 |
| Records, grouped | **3,034.40** | **3,074.70** | **3,019.00** | 1,224.80 | 1,183.70 | 1,188.90 |
| Records, content | **5,175.30** | **4,972.10** | **6,685.00** | 1,135.00 | 1,088.60 | 1,095.40 |

Both runs passed the correctness and access checks. The comparison covered
246 pairs of files with 74,160 returned rows per run, including repetitions.
The identifiers, sequence, types where present and scores matched exactly.

The median one-minute load average was 19.46 during the first search run
and 7.99 during the repeat. The observed peaks were 47.20 and 10.44.
A host sample during the first run showed a busy virtual machine and
compiler processes. The same searches ran with the same code, data,
thresholds and database settings. The timings are consistent with
contention. These runs cannot prove that contention alone caused the
slow responses. A controlled load test would be necessary to measure
its contribution. No search tuning was part of this verification.

## Cleanup and retained evidence

The resumed checks created and dropped ten distinct disposable databases.
The browser workflow used one. Each space run used three. Each search run
used one. The order directory used one. All five private servers stopped.
The tests did not use demo6. The API runner reported a dependency warning
about the Starlette TestClient.

The measurement file contains each timing series, comparisons, failures
and the cleanup identifiers. The full local logs and plans are under
`.runtime/placement-ui/`. The first space run in the tables is the first
**completed** run after the checkpoint.

| Local evidence | Contents |
| --- | --- |
| `orders-125742` and `orders-143410` | The earlier timeout and the successful Chrome run. Each folder includes the captures and request trace. |
| `space-final.log` and `space-final/postgres.log` | The interrupted run and the server shutdown before the checkpoint. |
| `space-repeat` and `space-confirm` | The first completed run and its repeat. Each includes the complete API cases, plans, two sets of Chrome results, cleanup and baseline comparison. |
| `orders-timing.json` and `orders-timing.log` | Worker and order filters, identifiers, counts, paging and database removal. |
| `search` and `search-confirm` | Expected and returned identifiers and scores, access cases, measurements, host activity, cleanup and 63 plan files per run. |
| `.runtime/placement-375e412549d64eab9cae588871a073ee` and `.runtime/placement-efe0a30329f54fb58cd370d9536cc086` | Separate directories at the project root for the earlier and final placement measurements. |

## Repeat these checks

Use a new output directory. The runners create disposable databases. Run
one suite at a time. Select the same Chrome build, data profile and host
for a baseline comparison. The baseline below is the local file from the
[earlier workspace run](physical-move-ui-2026-12-31.md#physical-space-performance).
The 16 MB setting applies only to the private search server.
Use the [placement procedure](../physical-space-release.md#group-placement-and-branch-checks)
to repeat the separate range and allocation measurements.

```sh
export PYTHONPATH=.
P=backend/services/api/.venv/bin/python
OUT=$(mktemp -d .runtime/placement-checks.XXXXXXXX)
BASE=.runtime/move-ui/space-final/summary.json

"$P" tools/isolated_postgres.py "$OUT/browser-pg.log" \
  tools/run_webui_integration.py --fixed-fixture --browser chrome \
  --browser-scope physical-orders --output "$OUT/orders"
"$P" tools/check_space_performance.py --baseline "$BASE" \
  --output "$OUT/space-repeat"
"$P" tools/isolated_postgres.py --work-mem-mb 16 "$OUT/search-pg.log" \
  tools/check_search_performance.py --output "$OUT/search"
"$P" tools/run_disposable_acl_tests.py -p tools.move_directory_timings \
  --move-timings="$OUT/orders-timing.json" \
  backend/services/api/tests/test_move_acceptance.py::test_order_directory_with_one_to_fifty_workers
```

## Specification quality checklist

| Check | Result | Evidence |
| --- | --- | --- |
| 01. Language | Pass | The instructions use short steps, active verbs and specific examples. This was an editorial review against the 70% STE target. |
| 02. Header | Pass | The header identifies MO 1.2, SPM 1.66, the author, the date and the approval. |
| 03. Structure | Pass | Purpose and scope come first. All 12 sections are in order. |
| 04. Terms and units | Pass | Sections 2, 4 and 5 distinguish the unit that moves, a capacity claim, a slot and a hold. The worker counts a box once. |
| 05. References | Pass | The link check verified 158 references, including the local section links. The reader had no missing heading targets. |
| 06. Decisions | Pass | Sections 4 to 6 explain how to choose a range, an exact address or a branch. The examples cover competing holds and incomplete fits. The measurements cover 5 and 20 boxes and a Site with 76,800 slots. |
| 07. Paper examples | Pass | Section 7 keeps the template, route examples and paper controls. See the earlier acceptance report for preview checks. This change did not alter the printed form. |
| 08. Visuals | Pass | The rendered reader included 27 tables and 20 embedded images. Chrome checked 22 example pages. At 1,350 pixels, the reader fit the viewport. Section 6 links to ten English and Arabic captures. |
| 09. Code samples | Not applicable | The specification has no implementation code samples. The commands in this report are for test operators. |
| 10. Consistency | Pass | The examples move five boxes between Rooms. The browser uses two Bays to test the same rules. The figures show when the destination is still a plan. |
| 11. Approval | Pass | Section 10 records the three approved dialogs and automatic allocation. No product decision is open. |
| 12. Traceability | Pass | Section 11 maps MO-01 to MO-12 to 19 checks. T04a to T04c cover this revision. The prior reports retain the earlier results. This report records the measured cases and limits. |
