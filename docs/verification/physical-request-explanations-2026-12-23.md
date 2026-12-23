# Explanations for physical requests

See [specification revision 1.34, section 8](../../specs/physical-records-and-space-management.md#explanations-for-physical-requests).
Local evidence is in `.runtime/request-reasons-20261223/`. The previous
reports and the performance reference stay unchanged.

## Requirements and checks

| Rules | Implementation | Verification |
| --- | --- | --- |
| 1 to 3, 8, 12 to 14 | The [request wizard](../../frontend/webui/physical_request_wizard.py) keeps the purpose. The [request screen](../../frontend/webui/physical_request_screen.py) checks ownership and approval state. | [Wizard tests](../../frontend/webui/interaction/tests/test_physical_request_picker.py) check both amendment states. [Request tests](../../backend/services/api/tests/test_physical_requests.py) check a recipient change, an approved change and withdrawal. |
| 4 to 7, 9 to 11 | The [review form](../../frontend/webui/physical_request_review.py) and [date form](../../frontend/webui/physical_dispatch_dates.py) ask one question when applicable. The [decision service](../../backend/services/api/physical_requests.py) checks authority and the answer. | [Group tests](../../backend/services/api/tests/test_physical_request_groups.py) check partial decisions, refusal without a cause, date agreement, referral, reapproval, actor checks and rollback. [Interface tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) check edits, retry and paging. |
| 15 to 20 | The [loan form](../../frontend/webui/physical_loan_dialogs.py) keeps the picklist, custody checks and the next action for failed delivery. | [Loan tests](../../backend/services/api/tests/test_physical_loans.py) check manual and scanned custody, a failed delivery, location changes and the events. The [browser check](../../tools/webui_browser_spaces.py) includes printing, partial dispatch and acknowledgement. |
| 21 to 26 | [Loan actions](../../backend/services/api/physical_loans.py) and [recipient commands](../../backend/services/api/physical_request_groups.py) check the actor and time. | [Deadline tests](../../frontend/webui/interaction/tests/test_physical_extension.py) check approval, rejection, the exact deadline and mixed dates. The group tests check a rollback when one item is early and another is overdue. |
| 27 and 28 | The [receipt and reshelving forms](../../frontend/webui/physical_returns.py) keep separate confirmations. | [Return tests](../../frontend/webui/interaction/tests/test_physical_returns.py) cover one, two and 100 items. They check condition, staging, verified homes, partial selection and retry. |

## Installation and data

The fresh installation uses the [canonical schema](../../database/schema.sql).
The upgrade check starts with three submitted items. In a transaction on
a disposable database, it restores the previous column constraint and
removes the new check. It applies [migration 161](../../database/migrations/161_physical_request_explanations.sql)
and compares all request line columns. It checks the migration entry and
the active trigger. A separate test checks that the database rejects a
staff cancellation without an explanation.

The upgrade from 160 on demo6 kept four request lines and four existing
explanations. The version sum and total explanation length did not change.
A new connection verified the migration entry, column and trigger function.
See `applied.log`. No test used demo6.

Both catalogues contain 5,582 active keys in the same order. The reference
check passed. The change added 13 keys and retired 16. The synchronization
on demo6 added 13 missing Arabic drafts. It preserved the other translations.
No draft was published. The translation check reported 21 existing
terminology exceptions in published administrator text. The same entries
were present before this change. All retained Arabic entries and their
sources are unchanged. The 13 added translations passed validation.
The file hashes agree. See `terms.log`.
The active English text and new Arabic values match the local files. See `catalogue.log` and `sync.log`.

## Functional checks

The first API run passed 50 tests. One boxed dispatch returned HTTP 409
with `stale_version`. That response can indicate concurrent changes or
a database deadlock. The log does not distinguish the two causes. The
same test passed unchanged in a fresh database. The second run also
passed the populated upgrade and four catalogue checks. Both runners
removed their databases. See `api.log` and `upgrade.log`.

The first interface run found a test item without a request state.
The test now supplies the state and checks both a submitted item and
an approved item. The second run passed all 160 tests.

The new checks cover routine approval on retry, a missed delivery window,
an expired return deadline and a selection with different causes. The first
expanded run checked for a field before the approval form appeared. The
test now waits for the confirmation button before it checks the fields.

The final interface run passed all 167 tests. The final database run
passed the four checks for the upgrade, boxed dispatch, decision authority
and extension and recall rules. The boxed dispatch test passed twice
after the first failure. Across the runs, 56 different API, database,
policy and catalogue tests passed. See `interface-final.log` and
`api-final.log`. All eight disposable databases used for the tests and
benchmarks have matching creation and removal records.

### Browser workflow

The physical request workflow passed in English and Arabic with Chrome
159.0.8154.113. The English run used manual selection. The Arabic run used
label scans. Both runs checked the review, approval, picklist, dispatch,
receipt and separate reshelving steps. They also checked the selection
across pages, acknowledgement, self-approval, rejection of an extension
and early recall. The browser runner removed its disposable database.
See `browser/browser-results.json` and `browser/lifecycle.json`.

The WebUI log has a warning about a JavaScript call after a browser client
closed. The log does not identify the action. The check completed both
workflows. See `browser/webui.log`.

These observations are from one browser and the fixed integration fixture.
They include the API requests during the workflow. They exclude the time
to display the page. The separate benchmark uses a larger fixture.

| Group request | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Decisions | 10 | 58.28 | 124.52 | 124.52 |
| Handling | 32 | 45.44 | 109.57 | 126.83 |
| Recipient actions | 2 | 48.46 | 49.29 | 49.29 |
| Return items | 4 | 20.06 | 26.10 | 26.10 |
| Generate the printable picklist | 2 | 4,137.89 | 5,156.36 | 5,156.36 |

Both document requests exceeded three seconds. The English request took
5,156.36 ms. The Arabic request took 3,119.42 ms. Both produced the
bilingual preview. No other API response in this run exceeded three
seconds. See `browser/requests.jsonl`.

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
6.44 to 11.32. The median was 8.62. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,276 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 45.20 | 469.70 | 2,076.70 |
| Tab results | 684 | 104.55 | 473.30 | 1,843.40 |
| Audit history | 42 | 56.83 | 77.91 | 78.59 |
| Global Search page | 18 | 397.20 | 1,925.90 | 1,925.90 |
| Child aggregations | 339 | 109.70 | 139.90 | 152.90 |
| Contained records | 273 | 84.00 | 138.10 | 152.50 |
| Activity | 18 | 8.90 | 66.94 | 66.94 |
| All search samples | 1,566 | 95.35 | 350.70 | 2,076.70 |

All 1,566 samples met the three-second target. The result checks passed.
The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

## Physical spaces

The API fixture used 105 Sites with 100 rooms each. The browser fixture
used a separate Site with 78,524 spaces and 76,800 slots. One client ran
three API repetitions. The API host had a one-minute load from 5.88
to 11.74 with a median of 10.10. The two browser runs used
Chrome 159.0.8154.113 with no other test suite on the host.
The API checks include the time for an authenticated request and its
response. The decision cases measure inspection. They exclude the setup
and the changes to loan data.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,717 | 15.48 | 38.90 | 705.47 |
| Chrome, complete tab changes | 54 | 62.00 | 93.00 | 109.00 |
| Grouped requests | 129 | 34.31 | 63.58 | 219.77 |
| Picklists | 39 | 34.57 | 44.98 | 51.60 |
| Approve extension | 141 | 23.65 | 29.13 | 123.51 |
| Approve extension · Summary | 3 | 28.46 | 40.02 | 40.02 |
| Approve extension · All item pages | 60 | 23.69 | 28.93 | 30.27 |
| Approve extension · Common title in reverse order | 60 | 24.07 | 32.63 | 123.51 |
| Approve extension · One deadline | 9 | 22.37 | 27.74 | 27.74 |
| Approve extension · One item number | 3 | 22.76 | 23.78 | 23.78 |
| Approve extension · No matches | 3 | 19.44 | 21.91 | 21.91 |
| Approve extension · Denied access | 3 | 5.11 | 5.52 | 5.52 |
| Request return | 141 | 23.86 | 30.49 | 39.82 |
| Request return · Summary | 3 | 24.94 | 29.81 | 29.81 |
| Request return · All item pages | 60 | 24.72 | 31.19 | 39.82 |
| Request return · Common title in reverse order | 60 | 23.67 | 29.05 | 35.12 |
| Request return · One deadline | 9 | 23.94 | 34.14 | 34.14 |
| Request return · One item number | 3 | 23.76 | 27.92 | 27.92 |
| Request return · No matches | 3 | 19.14 | 21.73 | 21.73 |
| Request return · Denied access | 3 | 5.14 | 5.79 | 5.79 |
| Reject extension | 141 | 22.99 | 28.53 | 32.64 |
| Reject extension · Summary | 3 | 26.40 | 31.88 | 31.88 |
| Reject extension · All item pages | 60 | 23.24 | 28.69 | 31.64 |
| Reject extension · Common title in reverse order | 60 | 22.81 | 27.52 | 32.64 |
| Reject extension · One deadline | 9 | 22.31 | 25.71 | 25.71 |
| Reject extension · One item number | 3 | 23.66 | 26.57 | 26.57 |
| Reject extension · No matches | 3 | 21.09 | 21.60 | 21.60 |
| Reject extension · Denied access | 3 | 4.02 | 5.68 | 5.68 |
| Receive return | 132 | 24.99 | 33.58 | 92.48 |
| Receive return · Initial selection | 3 | 54.39 | 92.48 | 92.48 |
| Receive return · All item pages | 60 | 25.85 | 32.93 | 46.27 |
| Receive return · Common title in reverse order | 60 | 24.83 | 29.25 | 35.16 |
| Receive return · One item number | 3 | 23.10 | 26.48 | 26.48 |
| Receive return · No matches | 3 | 20.99 | 24.49 | 24.49 |
| Receive return · Denied access | 3 | 15.14 | 23.77 | 23.77 |
| Confirm reshelving | 132 | 35.94 | 42.45 | 56.03 |
| Confirm reshelving · Initial selection | 3 | 39.35 | 47.69 | 47.69 |
| Confirm reshelving · Summary | 3 | 38.25 | 42.45 | 42.45 |
| Confirm reshelving · Common title in reverse order | 30 | 37.05 | 42.96 | 43.46 |
| Confirm reshelving · First home | 30 | 38.69 | 42.32 | 49.88 |
| Confirm reshelving · Second home | 30 | 34.99 | 38.01 | 42.69 |
| Confirm reshelving · One item number | 30 | 33.98 | 39.98 | 56.03 |
| Confirm reshelving · No matches | 3 | 33.19 | 38.14 | 38.14 |
| Confirm reshelving · Denied access | 3 | 19.43 | 20.31 | 20.31 |

The table includes subsets of the API totals.

All samples met the three-second target. The checks for results, order,
access and page contents passed. The standard command returned a failure
at the comparison step. The [original reference](space-three-reference-2026-12-18.json)
used Chrome 159.0.8154.108. This run used 159.0.8154.113. The other
profile fields matched. The reference and thresholds did not change.

The separate comparison used the same comparison function and counts.
A regression requires a median increase of at least 50 ms and at least
30 percent. The 205 comparable API groups in the original reference
had no regressions. The browser measurements were excluded from that
comparison. The preceding receipt and reshelving run used the same
browser and data profile. None of its 347 common groups crossed the
threshold. These comparisons do not change the standard command result.

See `spaces/summary.json`, `spaces/original-comparison.json` and
`spaces/previous-comparison.json`. The preceding results are in
`.runtime/receipt-reshelving-20261222/spaces/`. The runner removed
the API database and both browser databases. All three cleanup records
show success.
