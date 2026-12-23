# Advance approval of physical requests

See [SPM-09 and SPM-10, revision 1.35](../../specs/physical-records-and-space-management.md#advance-approval-during-an-earlier-loan).
The local evidence folder is `.runtime/advance-booking-20261223/`.
Keep the previous reports and performance reference for comparison.

## Rule coverage

| Rule | Implementation | Evidence |
| --- | --- | --- |
| Approve a later booking for the same physical unit. | The [database check](../../database/migrations/162_physical_advance_booking.sql), [item service](../../backend/services/api/physical_requests.py) and [group service](../../backend/services/api/physical_request_groups.py) check the earlier loan. | [Booking tests](../../backend/services/api/tests/test_physical_advance_booking.py) check adjacent periods, an overlap, an extension, a pending proposal, outward transit, a loan, return transit and self-approval. |
| Keep picking and dispatch separate from approval. | The [loan service](../../backend/services/api/physical_loans.py), [scan service](../../backend/services/api/physical_loan_scans.py) and database check keep physical custody with the earlier loan. | The booking tests check manual commands, scan sessions, picklists, printing, receipt, reshelving and early dispatch. The database rejects a direct attempt to pick before reshelving. |
| Explain the wait. Limit the link to users with access. | The [request view](../../frontend/webui/physical_request_views.py) uses one access check for the page and a new item read for navigation. | The booking tests remove the Site grants. The link and earlier identifiers disappear from both item and group responses. The earlier item returns HTTP 404. |
| Show that the requester accepted the dates. | The [single item panel](../../frontend/webui/physical_referral.py) and [group view](../../frontend/webui/physical_request_group_views.py) show acceptance while the decision is pending. | [Interaction tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) verify English and Arabic text, the link and the count of eligible decisions. |

## Installation and functional checks

The first four booking tests passed. The wider run passed 42 API, database
and translation tests. It includes the four booking tests. The final run
passed all five booking tests. It checked the queue and group before
and after reshelving. It also checked a new decision after receipt.
The service refused approval until the worker confirmed reshelving.
The combined runs covered 43 different tests. The interface and terminology
run passed 213 tests. See `booking.log`, `api.log`, `booking-final.log`
and `ui.log`.

The migration test kept an active loan and compared all request and custody
columns before and after the upgrade. The [release rehearsal](../../tools/check_physical_space_release.py)
used a fresh installation and a separate populated upgrade through migration
162. Both checks passed. The schema comparison found no differences. See
`release/run.json` and `release/schema.diff`. The runners removed all three
test databases and both rehearsal databases.

The demo6 upgrade from 161 kept all four request lines and both custody rows.
A new connection verified the migration, the functions and the active trigger.
No test used demo6. Synchronization added seven missing Arabic drafts.
All 5,589 active definitions matched the English catalogue. No existing
translation changed. No draft was published. See `applied.log` and `sync.log`.

The catalogue check compared all original definitions, Arabic entries,
provenance, key order and file hashes. All entries passed the terminology,
blank text and placeholder checks. The policy inventory matched all 620
operations. See `static.log`.

### Browser workflow

The fixed workflow passed in English and Arabic in Chrome 159.0.8154.113.
The English run used manual handling. The Arabic run used scans.
Each run checked an accepted proposal while the first loan was in return
transit. Both the requester and staff views showed approval for the
qualified reviewer. The link opened the earlier return. The earlier item
offered receipt. Cancelling the review kept the later request open.

The following times include API work during the functional run. They
exclude the time to draw the page. The test used one browser. Each
language printed one two-item picklist. The standard Site benchmark
uses a separate fixture.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Request groups | 56 | 18.13 | 84.06 | 93.53 |
| Item details | 10 | 28.30 | 66.30 | 66.30 |
| Group details | 74 | 38.55 | 63.05 | 120.46 |
| Group decision | 6 | 84.97 | 146.73 | 146.73 |
| Group handling | 32 | 63.42 | 165.76 | 384.32 |
| Picklist | 2 | 26.23 | 27.94 | 27.94 |
| Print preview | 2 | 3,912.03 | 4,927.18 | 4,927.18 |

The English print preview took 4,927.18 ms. This was the only call above
three seconds in the functional run. The Arabic preview took 2,896.87 ms.
Both returned HTTP 200. These times include Word to PDF conversion.
The page benchmark excludes document generation.

See `browser/browser-results.json`, `browser/requests.jsonl` and
`browser/lifecycle.json`. The runner removed its disposable database.
The WebUI log records a timer cancellation after a client disconnected.
Both languages completed the workflow.

## Physical spaces

The API fixture used 105 Sites with 100 rooms each. The browser fixture
used a separate Site with 78,524 spaces and 76,800 slots. One client ran
three API repetitions. The API host had a one-minute load from 9.85
to 23.61 with a median of 13.18. The two browser runs used
Chrome 159.0.8154.113 with no other test suite on the host.
The API checks include the time for an authenticated request and its
response. The decision cases measure inspection. They exclude the setup
and the changes to loan data.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,792 | 14.61 | 43.79 | 1,135.85 |
| Chrome, complete tab changes | 54 | 66.50 | 84.00 | 98.00 |
| Advance booking | 75 | 51.54 | 1,067.66 | 1,135.85 |
| Advance booking · All item pages | 60 | 52.47 | 1,067.66 | 1,135.85 |
| Advance booking · Denied access | 3 | 25.55 | 30.81 | 30.81 |
| Grouped requests | 129 | 34.80 | 64.65 | 151.89 |
| Picklists | 39 | 35.24 | 45.95 | 49.18 |
| Approve extension | 141 | 23.42 | 31.90 | 156.46 |
| Approve extension · Summary | 3 | 40.82 | 57.97 | 57.97 |
| Approve extension · All item pages | 60 | 23.29 | 31.68 | 156.46 |
| Approve extension · Common title in reverse order | 60 | 23.36 | 30.23 | 32.24 |
| Approve extension · One deadline | 9 | 23.38 | 29.74 | 29.74 |
| Approve extension · One item number | 3 | 24.67 | 26.50 | 26.50 |
| Approve extension · No matches | 3 | 20.58 | 23.45 | 23.45 |
| Approve extension · Denied access | 3 | 8.80 | 9.98 | 9.98 |
| Request return | 141 | 26.45 | 37.12 | 126.32 |
| Request return · Summary | 3 | 33.87 | 44.91 | 44.91 |
| Request return · All item pages | 60 | 27.41 | 33.31 | 36.01 |
| Request return · Common title in reverse order | 60 | 26.35 | 40.49 | 126.32 |
| Request return · One deadline | 9 | 24.95 | 29.18 | 29.18 |
| Request return · One item number | 3 | 26.55 | 37.12 | 37.12 |
| Request return · No matches | 3 | 21.34 | 43.94 | 43.94 |
| Request return · Denied access | 3 | 4.97 | 5.26 | 5.26 |
| Reject extension | 141 | 23.31 | 28.79 | 38.99 |
| Reject extension · Summary | 3 | 29.26 | 34.96 | 34.96 |
| Reject extension · All item pages | 60 | 23.18 | 28.48 | 29.71 |
| Reject extension · Common title in reverse order | 60 | 23.17 | 27.56 | 38.99 |
| Reject extension · One deadline | 9 | 27.13 | 31.17 | 31.17 |
| Reject extension · One item number | 3 | 23.57 | 23.85 | 23.85 |
| Reject extension · No matches | 3 | 19.97 | 22.90 | 22.90 |
| Reject extension · Denied access | 3 | 5.41 | 5.52 | 5.52 |
| Receive return | 132 | 26.19 | 33.65 | 64.73 |
| Receive return · Initial selection | 3 | 38.72 | 49.18 | 49.18 |
| Receive return · All item pages | 60 | 26.40 | 32.57 | 35.83 |
| Receive return · Common title in reverse order | 60 | 26.30 | 33.04 | 64.73 |
| Receive return · One item number | 3 | 26.09 | 30.48 | 30.48 |
| Receive return · No matches | 3 | 21.72 | 23.38 | 23.38 |
| Receive return · Denied access | 3 | 15.81 | 18.66 | 18.66 |
| Confirm reshelving | 132 | 36.17 | 47.92 | 119.33 |
| Confirm reshelving · Initial selection | 3 | 41.93 | 42.03 | 42.03 |
| Confirm reshelving · Summary | 3 | 34.02 | 38.31 | 38.31 |
| Confirm reshelving · Common title in reverse order | 30 | 36.36 | 55.28 | 119.33 |
| Confirm reshelving · First home | 30 | 38.35 | 42.78 | 47.92 |
| Confirm reshelving · Second home | 30 | 35.32 | 40.47 | 70.34 |
| Confirm reshelving · One item number | 30 | 34.75 | 60.73 | 83.08 |
| Confirm reshelving · No matches | 3 | 37.11 | 42.03 | 42.03 |
| Confirm reshelving · Denied access | 3 | 19.71 | 19.87 | 19.87 |
| Advance booking · New item · With access | 3 | 34.26 | 38.08 | 38.08 |
| Advance booking · Earlier item · With access | 3 | 12.53 | 12.56 | 12.56 |
| Advance booking · New item · Without access | 3 | 4.39 | 5.35 | 5.35 |
| Advance booking · Earlier item · Without access | 3 | 4.56 | 4.78 | 4.78 |
| Advance booking · First page and selection | 3 | 145.34 | 152.92 | 152.92 |
| Advance booking · Subsequent pages | 57 | 52.28 | 1,074.31 | 1,135.85 |

The table includes subsets of the API totals. The Site API fixture
started with 51,003 aggregations and 153,009 records. For the advance
booking case, all 100 physical units were in return transit. The next
delivery window started 12 days after setup. The first page included
five items and the selection of 100 items. Each of the next 19 pages
included five items. The test compared every item ID and earlier link
with the expected values. It checked the permitted and denied item
reads. The denied user could not read the staff selection.

See `spaces/api/space-tree.json` for the expected results, measurements
and execution plans. The host used PostgreSQL 18.4 with no LLVM JIT.
There was no JIT compilation time. No other test suite ran during
the browser measurements.

The first page check recorded plans for the selection, details and earlier
links. The queries took 55.37, 7.66 and 16.87 ms. The selection
used the allocation and active custody indexes for the 100 units. The page
used those indexes for five units. One access query returned five earlier
links. Seven page samples on pages 2 to 4 took more than one second.
All samples met the three-second target. The maximum was 1,135.85 ms.

The standard comparison failed its profile check. The
[original reference](space-three-reference-2026-12-18.json) used Chrome
159.0.8154.108. The current run used 159.0.8154.113. All other profile
fields matched. The reference and the limits did not change.

Separate comparisons used the same comparison function. It reports a
regression for a median increase of at least 50 ms and at least 30 percent.
None of the 205 comparable API groups from the original reference had a
regression. That comparison excluded browser measurements. The
[previous run](physical-request-explanations-2026-12-23.md) used the same
Chrome version and data profile. None of the 347 common groups had a
regression. The six new groups have no previous measurement.

See `spaces/summary.json`, `spaces/original-comparison.json` and
`spaces/previous-comparison.json`. These comparisons do not change the
standard command result. The runner removed all three databases.

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
10.15 to 26.93. The median was 14.92. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,276 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 52.25 | 709.00 | 2,597.90 |
| Tab results | 684 | 174.45 | 926.40 | 4,296.30 |
| Audit history | 42 | 76.34 | 100.06 | 105.48 |
| Global Search page | 18 | 511.80 | 2,770.50 | 2,770.50 |
| Child aggregations | 339 | 148.10 | 217.60 | 366.90 |
| Contained records | 273 | 123.70 | 296.20 | 557.00 |
| Activity | 18 | 12.25 | 118.15 | 118.15 |
| All search samples | 1,566 | 148.70 | 573.50 | 4,296.30 |

The timing check failed. The following 6 samples exceeded three seconds.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| reader-tab-cache-results | records | broad_combined | 1 | 1 | 3,882.90 |
| reader-tab-cache-results | records | saved_broad_combined | 1 | 1 | 3,962.10 |
| reader-tab-cache-results | records | saved_broad_combined | 1 | 2 | 4,296.30 |
| reader-tab-cache-results | records | saved_broad_combined | 1 | 3 | 4,126.40 |
| reader-tab-cache-results | records | broad_grouped | 1 | 1 | 3,198.10 |
| reader-tab-cache-results | records | broad_field_sort | 1 | 1 | 3,399.10 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. All correctness checks completed. The
six failures apply to response time. Keep the results for a separate
search investigation. No search logic or performance limit changed.

## Cleanup

The run records confirm the removal of all ten disposable databases.
See `cleanup.log` for the individual names. The browser logs and the
database lifecycle records refer to the same browser databases.
