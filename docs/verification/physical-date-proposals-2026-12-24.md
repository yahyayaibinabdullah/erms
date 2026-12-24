# Physical request delivery windows and proposals

24 December 2026. [Revision 1.38](../../specs/physical-records-and-space-management.md#delivery-window-and-date-proposals)
applies to SPM-09, SPM-10 and SPM-12. The local evidence directory is
`.runtime/physical-dates-20261224/`.

## Requirement checks

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| SPM-09. Check a new delivery window before review and at submission. | The [wizard](../../frontend/webui/physical_request_wizard.py) compares instants in UTC. The [database](../../database/schema.sql) checks the end on each insert. | The [API tests](../../backend/services/api/tests/test_physical_request_groups.py) reject equal instants with different offsets and a closed window. They check a retry and compare the database value with the queues and details. The [loan tests](../../backend/services/api/tests/test_physical_loans.py) submit during an open window. |
| SPM-09. Check review authority for each item. | The [request service](../../backend/services/api/physical_requests.py) uses the Site grant on each line. The [group service](../../backend/services/api/physical_request_groups.py) runs the same decisions in one transaction. | The group tests check a stale selection, an invalid start, worker access without review permission and a direct proposal. They check that a requester cannot accept a suggestion. They also check that approval waits for acceptance. |
| SPM-09. Identify who must act. | The [date dialog](../../frontend/webui/physical_dispatch_dates.py) identifies the recipients. The [item](../../frontend/webui/physical_request_screen.py) and [group](../../frontend/webui/physical_request_group_views.py) use the same instructions. | The [interface tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) check both languages, mixed review access, one instruction for two items, and the available actions. They also check Dubai midnight, New York clock changes and fractional seconds. |
| SPM-10 and SPM-12. Keep the history and prevent duplicate notices. | [Migration 165](../../database/migrations/165_physical_request_dates_review.sql) records both events. Only the final proposal sends a change notice for a combined action. | The group tests check both versions, the original cause, one notice for the requester, a repeated command and approval after acceptance. The [upgrade test](../../backend/services/api/tests/test_physical_advance_booking.py) compares the functions and existing custody rows. |

## Functional results

The [release rehearsal](../../tools/check_physical_space_release.py) checked
a clean installation and a populated upgrade through 165. Both passed.
The schemas matched across 2,208 statements and 452 functions.
See `release/run.json` and `release/schema.diff`.

The first API run had 44 passes and one failure. The response used
`+00:00` for a UTC instant. The corrected service uses `Z` for window
and proposal fields. All 46 API, database and catalogue tests then passed
in two new databases. Each run reported two test client deprecation
warnings. See `api.log`, `api2.log` and `api3.log`.

All 247 interface and terminology tests passed. The catalogue checks
verified 5,607 active keys in both languages, their order, hashes, terms,
placeholders and retained wording and origin. The policy inventory matched
all 620 operations. See `ui2.log`.

## Local upgrade

The local database used migration 163. The upgrade applied migrations
164 and 165 in one transaction. A new connection verified all five
function definitions, the active triggers, six request lines and two
custody records. All request and custody values stayed the same.
The managed local services restarted and passed the health check.
No test used the local application database.

The catalogue included 11 new messages. The synchronization filled 17
unpublished English source copies in the Arabic catalogue. The first
check expected only 11 changes. The event history identified six other
source copies for the Advanced Search date and time controls. All 17
translations are drafts. No reviewed or published wording changed.
The second synchronization changed no rows. See `upgrade.log`, `sync.log`
and `sync-verify.log`.

## Browser workflow

The fixed workflow passed in English and Arabic in Chrome 159.0.8154.113.
The English run used manual handling. The Arabic run used scans.
The [browser checks](../../tools/webui_browser_spaces.py) entered the same
start and end in the wizard. They checked the error and corrected the end.
A worker with review authority sent a proposal for two items. The tests
checked the saved action and the next step in **My requests**.
See the `physical-invalid-window`, `physical-window-change` and
`physical-request-proposal` images for both languages in `browser/`.

The following times include API work during the functional run. They
exclude the time to draw the page. The test used one browser. Each
language printed one two-item picklist. The standard Site benchmark
uses a separate fixture.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Request groups | 64 | 18.28 | 40.54 | 49.24 |
| Item details | 12 | 31.35 | 80.89 | 80.89 |
| Group details | 82 | 38.97 | 74.31 | 158.34 |
| Group decision | 10 | 88.01 | 122.82 | 122.82 |
| Group handling | 32 | 51.24 | 138.54 | 155.09 |
| Picklist | 2 | 24.80 | 25.06 | 25.06 |
| Print preview | 2 | 4,572.99 | 5,030.39 | 5,030.39 |

The call to `/api/v1/physical-requests/groups/3/picklist/print` took 5,030.39 ms (HTTP 200).
The call to `/api/v1/physical-requests/groups/10/picklist/print` took 4,115.59 ms (HTTP 200).

See `browser/browser-results.json`, `browser/requests.jsonl` and
`browser/lifecycle.json`. The runner removed its disposable database.

## Physical spaces

The API fixture used 105 Sites with 100 rooms each. The browser fixture
used a separate Site with 78,524 spaces and 76,800 slots. One client ran
three API repetitions. The API host had a one-minute load from 4.44
to 12.75 with a median of 6.83. The two browser runs used
Chrome 159.0.8154.113 with no other test suite on the host.
The API checks include the time for an authenticated request and its
response. The decision cases measure inspection. They exclude the setup
and the changes to loan data.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,792 | 15.38 | 43.79 | 1,225.30 |
| Chrome, complete tab changes | 54 | 65.00 | 122.00 | 197.00 |
| Advance booking | 75 | 50.69 | 1,067.03 | 1,225.30 |
| Advance booking · All item pages | 60 | 53.63 | 1,067.03 | 1,225.30 |
| Advance booking · Denied access | 3 | 26.51 | 32.61 | 32.61 |
| Grouped requests | 129 | 34.27 | 64.58 | 164.25 |
| Picklists | 39 | 35.24 | 40.11 | 46.04 |
| Approve extension | 141 | 24.06 | 36.40 | 130.64 |
| Approve extension · Summary | 3 | 34.15 | 53.35 | 53.35 |
| Approve extension · All item pages | 60 | 25.00 | 36.40 | 68.58 |
| Approve extension · Common title in reverse order | 60 | 23.73 | 35.55 | 130.64 |
| Approve extension · One deadline | 9 | 20.60 | 26.74 | 26.74 |
| Approve extension · One item number | 3 | 23.64 | 28.06 | 28.06 |
| Approve extension · No matches | 3 | 18.34 | 21.08 | 21.08 |
| Approve extension · Denied access | 3 | 6.11 | 11.06 | 11.06 |
| Request return | 141 | 24.66 | 36.01 | 48.80 |
| Request return · Summary | 3 | 41.29 | 45.48 | 45.48 |
| Request return · All item pages | 60 | 24.60 | 41.96 | 48.80 |
| Request return · Common title in reverse order | 60 | 25.21 | 32.05 | 35.68 |
| Request return · One deadline | 9 | 24.48 | 28.01 | 28.01 |
| Request return · One item number | 3 | 24.34 | 28.16 | 28.16 |
| Request return · No matches | 3 | 19.46 | 21.90 | 21.90 |
| Request return · Denied access | 3 | 4.81 | 6.26 | 6.26 |
| Reject extension | 141 | 22.68 | 32.12 | 43.79 |
| Reject extension · Summary | 3 | 25.94 | 31.04 | 31.04 |
| Reject extension · All item pages | 60 | 22.23 | 28.10 | 43.79 |
| Reject extension · Common title in reverse order | 60 | 23.70 | 33.99 | 40.01 |
| Reject extension · One deadline | 9 | 21.65 | 27.35 | 27.35 |
| Reject extension · One item number | 3 | 21.47 | 25.41 | 25.41 |
| Reject extension · No matches | 3 | 19.68 | 21.31 | 21.31 |
| Reject extension · Denied access | 3 | 4.75 | 5.97 | 5.97 |
| Receive return | 132 | 25.15 | 32.53 | 45.12 |
| Receive return · Initial selection | 3 | 43.14 | 45.12 | 45.12 |
| Receive return · All item pages | 60 | 26.72 | 31.46 | 36.32 |
| Receive return · Common title in reverse order | 60 | 24.28 | 29.16 | 34.79 |
| Receive return · One item number | 3 | 24.41 | 30.43 | 30.43 |
| Receive return · No matches | 3 | 20.32 | 24.57 | 24.57 |
| Receive return · Denied access | 3 | 17.13 | 18.55 | 18.55 |
| Confirm reshelving | 132 | 36.24 | 47.88 | 160.89 |
| Confirm reshelving · Initial selection | 3 | 41.74 | 47.88 | 47.88 |
| Confirm reshelving · Summary | 3 | 33.48 | 36.19 | 36.19 |
| Confirm reshelving · Common title in reverse order | 30 | 36.56 | 77.89 | 160.89 |
| Confirm reshelving · First home | 30 | 37.26 | 44.17 | 51.31 |
| Confirm reshelving · Second home | 30 | 35.10 | 41.75 | 62.69 |
| Confirm reshelving · One item number | 30 | 35.70 | 41.10 | 49.39 |
| Confirm reshelving · No matches | 3 | 38.26 | 39.60 | 39.60 |
| Confirm reshelving · Denied access | 3 | 18.40 | 21.21 | 21.21 |

The table includes subsets of the API totals.

The [space performance check](../../tools/check_space_performance.py) passed.
No sample exceeded three seconds. The API database contained 51,003
aggregations and 153,009 records. The host had eight logical CPUs and
PostgreSQL 18.4 without LLVM JIT. There was no JIT compilation time.

The [original reference](space-three-reference-2026-12-18.json) used
Chrome 159.0.8154.108. The comparison used only the 205 common API groups
from that reference. The full comparison used the existing reference for
Chrome 159.0.8154.113 in `.runtime/space-performance/reasons-164-reference/`.
It checked 353 groups. A separate comparison with `reasons-164-comparison`
also checked 353 groups. No median increased by both 50 ms and 30 percent
in any comparison. The original reference stayed unchanged.

The runner removed all three databases. See `spaces/summary.json`,
`spaces/api/space-tree.json`, the three comparison files in `spaces/`
and the two sets of browser measurements in `spaces/tabs-1/` and
`spaces/tabs-2/`.

## General search

One client ran three repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
6.04 to 13.58. The median was 8.40. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,276 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 48.80 | 551.00 | 2,251.10 |
| Tab results | 684 | 111.25 | 493.30 | 1,901.90 |
| Audit history | 42 | 63.74 | 83.73 | 96.44 |
| Global Search page | 18 | 398.20 | 2,039.00 | 2,039.00 |
| Child aggregations | 339 | 117.80 | 155.70 | 210.20 |
| Contained records | 273 | 90.80 | 151.00 | 224.50 |
| Activity | 18 | 10.98 | 99.37 | 99.37 |
| All search samples | 1,566 | 102.15 | 389.90 | 2,251.10 |

All 1,566 samples passed the timing check. The runner removed the
disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

## Cleanup

All 10 disposable databases were removed. The runs used two for the
release rehearsal, three for the API tests, one for the request browser
workflow, three for the space benchmark and one for general search.
See `cleanup.log` and the individual run logs. The two print previews
in the browser workflow were the only calls over three seconds. Keep
these samples for a separate performance review.
