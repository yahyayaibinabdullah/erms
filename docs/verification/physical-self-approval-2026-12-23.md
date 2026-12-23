# Approval of a physical request or loan extension by the requester

See [revision 1.36, rule 7](../../specs/physical-records-and-space-management.md#explanations-for-physical-requests).
The local evidence folder is `.runtime/self-approval-20261223/`.

## Rule coverage

| Rule | Implementation | Verification |
| --- | --- | --- |
| SPM-09 and SPM-10. Omit the explanation for approval by the requester. | The [request form](../../frontend/webui/physical_request_screen.py), [group review](../../frontend/webui/physical_request_review.py) and [loan form](../../frontend/webui/physical_loan_dialogs.py) use the [same notice](../../frontend/webui/physical_request_views.py). | The [review tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) check the return terms and a retry. The [extension tests](../../frontend/webui/interaction/tests/test_physical_extension.py) check one, two and 100 items. They check the notice, other approvers, inspection, failure and retry. |
| SPM-11. Keep the authority checks. | The [request service](../../backend/services/api/physical_requests.py) and [loan service](../../backend/services/api/physical_loans.py) check the requester and the effective role. | The [group tests](../../backend/services/api/tests/test_physical_request_groups.py) check refusal before the grant and approval after the grant. The [booking tests](../../backend/services/api/tests/test_physical_advance_booking.py) check an individual request with a fixed deadline. |
| SPM-12. Keep the actor, terms and decision for each item. | The [schema](../../database/schema.sql) records the approver and the self-approval flag. [Migration 163](../../database/migrations/163_physical_self_approval.sql) replaces the explanation check. | The group tests repeat the command and check one approval event for each item. They check the actor, requester, flag, null explanation and new deadline. They also check that the upgrade keeps previous explanations. |

## Installation and functional checks

The [release rehearsal](../../tools/check_physical_space_release.py) used
a new installation and a separate populated upgrade through migration 163.
Both passed. The two schema definitions matched. The runner removed both
databases. See `release/run.json` and `release/schema.diff`.

All 213 interface and terminology tests passed. The catalogue check verified
5,590 active entries in each language. It compared the key order, hashes,
placeholders, terminology and all retained translations and their origin.
The policy inventory matched all 620 operations. See `ui.log` and `static.log`.

All 43 API, database and translation tests passed. The test client
gave two library deprecation warnings. The runner removed its database.
See `api.log`.

## Upgrade on demo6

Migration 163 kept all columns in the four request lines and the two
custody rows. A new connection checked the migration record, the line
and loan checks and the active explanation trigger. No test used demo6.
The managed local services restarted with the new catalogue.

The synchronization added `spaces.ui.req_self_request` and
`spaces.ui.req_self_extension`. It marked `spaces.ui.req_why_self` as
deprecated. All 5,590 active definitions matched the English catalogue.
The two new Arabic translations are drafts for review. All 5,783 previous
Arabic entries kept their wording and publication status. See `applied.log`,
`sync.log` and `restart.log`.

## Functional test with a browser

The fixed workflow passed in English and Arabic in Chrome 159.0.8154.113.
The English run used manual handling. The Arabic run used scans.
The [browser checks](../../tools/webui_browser_spaces.py) opened the
single request form and confirmed decisions in the review panel.
They checked that each form showed one notice without an explanation
field. They approved two extensions after a return to the details.
Rejection and early return still required an explanation. The checks
also verified the new deadlines and a later booking.

The following times include API work during the functional run. They
exclude the time to draw the page. The test used one browser. Each
language opened the print preview for one two-item picklist. The standard Site benchmark
uses a separate fixture.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Request groups | 56 | 15.84 | 33.19 | 39.15 |
| Item details | 12 | 22.91 | 51.78 | 51.78 |
| Group details | 76 | 35.73 | 59.21 | 73.23 |
| Group decision | 6 | 65.34 | 149.45 | 149.45 |
| Group handling | 32 | 48.38 | 104.87 | 106.74 |
| Picklist | 2 | 23.20 | 27.22 | 27.22 |
| Print preview | 2 | 2,679.26 | 2,999.60 | 2,999.60 |


See `browser/browser-results.json`, `browser/requests.jsonl` and
`browser/lifecycle.json`. The runner removed its disposable database.

## Physical spaces

The API fixture used 105 Sites with 100 rooms each. The browser fixture
used a separate Site with 78,524 spaces and 76,800 slots. One client ran
three API repetitions. The API host had a one-minute load from 14.04
to 21.48 with a median of 18.67. The two browser runs used
Chrome 159.0.8154.113 with no other test suite on the host.
The API checks include the time for an authenticated request and its
response. The decision cases measure inspection. They exclude the setup
and the changes to loan data.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,792 | 16.61 | 44.49 | 1,096.37 |
| Chrome, complete tab changes | 54 | 66.00 | 102.00 | 132.00 |
| Advance booking | 75 | 53.37 | 1,044.82 | 1,096.37 |
| Advance booking · All item pages | 60 | 57.34 | 1,044.82 | 1,096.37 |
| Advance booking · Denied access | 3 | 26.15 | 32.03 | 32.03 |
| Grouped requests | 129 | 34.83 | 61.71 | 127.32 |
| Picklists | 39 | 35.57 | 52.18 | 68.99 |
| Approve extension | 141 | 22.81 | 30.82 | 52.81 |
| Approve extension · Summary | 3 | 28.14 | 47.47 | 47.47 |
| Approve extension · All item pages | 60 | 23.02 | 32.56 | 52.81 |
| Approve extension · Common title in reverse order | 60 | 23.05 | 29.07 | 31.29 |
| Approve extension · One deadline | 9 | 21.77 | 26.30 | 26.30 |
| Approve extension · One item number | 3 | 21.86 | 25.11 | 25.11 |
| Approve extension · No matches | 3 | 21.11 | 21.12 | 21.12 |
| Approve extension · Denied access | 3 | 4.64 | 5.44 | 5.44 |
| Request return | 141 | 25.05 | 33.40 | 45.87 |
| Request return · Summary | 3 | 27.81 | 39.52 | 39.52 |
| Request return · All item pages | 60 | 25.12 | 34.54 | 45.87 |
| Request return · Common title in reverse order | 60 | 24.77 | 32.23 | 38.69 |
| Request return · One deadline | 9 | 27.84 | 33.15 | 33.15 |
| Request return · One item number | 3 | 23.96 | 28.05 | 28.05 |
| Request return · No matches | 3 | 19.16 | 21.77 | 21.77 |
| Request return · Denied access | 3 | 5.49 | 5.54 | 5.54 |
| Reject extension | 141 | 23.78 | 35.09 | 61.60 |
| Reject extension · Summary | 3 | 25.43 | 30.14 | 30.14 |
| Reject extension · All item pages | 60 | 23.86 | 36.41 | 61.60 |
| Reject extension · Common title in reverse order | 60 | 24.19 | 32.18 | 44.15 |
| Reject extension · One deadline | 9 | 22.42 | 28.59 | 28.59 |
| Reject extension · One item number | 3 | 25.25 | 35.09 | 35.09 |
| Reject extension · No matches | 3 | 18.75 | 23.40 | 23.40 |
| Reject extension · Denied access | 3 | 5.66 | 18.28 | 18.28 |
| Receive return | 132 | 25.68 | 33.47 | 50.77 |
| Receive return · Initial selection | 3 | 39.29 | 42.41 | 42.41 |
| Receive return · All item pages | 60 | 26.92 | 32.77 | 50.77 |
| Receive return · Common title in reverse order | 60 | 25.13 | 31.02 | 38.81 |
| Receive return · One item number | 3 | 23.70 | 27.68 | 27.68 |
| Receive return · No matches | 3 | 21.44 | 24.02 | 24.02 |
| Receive return · Denied access | 3 | 15.55 | 15.95 | 15.95 |
| Confirm reshelving | 132 | 36.68 | 45.62 | 54.05 |
| Confirm reshelving · Initial selection | 3 | 39.42 | 45.70 | 45.70 |
| Confirm reshelving · Summary | 3 | 33.45 | 39.16 | 39.16 |
| Confirm reshelving · Common title in reverse order | 30 | 37.37 | 44.38 | 46.48 |
| Confirm reshelving · First home | 30 | 38.92 | 50.65 | 54.05 |
| Confirm reshelving · Second home | 30 | 35.49 | 45.62 | 48.17 |
| Confirm reshelving · One item number | 30 | 34.43 | 42.06 | 52.05 |
| Confirm reshelving · No matches | 3 | 33.04 | 39.05 | 39.05 |
| Confirm reshelving · Denied access | 3 | 20.79 | 23.47 | 23.47 |

The table includes subsets of the API totals. The API fixture contained
51,003 aggregations and 153,009 records. The host used macOS 15.6.1 on
ARM64, eight logical CPUs and PostgreSQL 18.4. LLVM JIT was unavailable.
There was no JIT compilation time. No API sample or browser tab change
exceeded the three-second limit. The longest API request was for a page
of a later booking. The extension test included all 20 pages of a
100-item selection in each of three runs.

### Comparison with earlier runs

The standard runner failed its profile check. The
[original reference](space-three-reference-2026-12-18.json) used Chrome
159.0.8154.108. This run used 159.0.8154.113. All other profile fields
matched. The reference and limits did not change.

The [comparison function](../../tools/check_space_performance.py) reports
a regression when the median increases by at least 50 ms and at least
30 percent. A separate check found no regression in the 205 comparable
API groups in the original reference. It excluded browser results.
The [previous run](physical-advance-booking-2026-12-23.md) had the same
browser and data profile as this run. The comparison found no regression
in any of the 353 groups.

See `spaces/summary.json`, `spaces/original-comparison.json` and
`spaces/previous-comparison.json`. The API evidence in
`spaces/api/space-tree.json` includes the results and query plans.
The runners removed the API database and both browser databases.

## General search

One client ran three repetitions on macOS 15.6.1 ARM64 with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
13.12 to 41.35. The median was 31.83. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,276 audit
events. The default page size was 100. Global Search used pages of 10 and 25 items.
The result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 47.30 | 693.50 | 2,302.20 |
| Tab results | 684 | 107.85 | 491.00 | 1,900.80 |
| Audit history | 42 | 68.69 | 97.61 | 162.73 |
| Global Search page | 18 | 439.80 | 3,664.40 | 3,664.40 |
| Child aggregations | 339 | 128.30 | 179.80 | 209.20 |
| Contained records | 273 | 90.20 | 139.90 | 159.30 |
| Activity | 18 | 13.19 | 83.40 | 83.40 |
| All search samples | 1,566 | 103.40 | 373.10 | 3,664.40 |

The timing check failed. One of 1,566 samples exceeded three seconds.
The first page of 25 Global Search results took 3,664.40 ms on the first
run. The next two runs took 2,766.70 ms and 2,417.20 ms. The check found
no result errors. Keep this sample for separate investigation.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| reader-global-ui-page | Global Search | `global_ui_first` | 1 | 1 | 3,664.40 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

## Database cleanup

The runners created eight separate test databases and removed all eight.
See `cleanup.log` for the names. No test used a persistent database.
