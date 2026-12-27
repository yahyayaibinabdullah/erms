# Settings for physical requests, 24–25 December 2026

Revision 1.42 covers the delivery notices in SPM-10. See the
[Settings contract](../../specs/administration-settings.md#working-calendar-for-delivery-acknowledgement)
and [configuration section 5.8](../../specs/application-configuration.md#58-physical-requests).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Separate the six settings from General. | The [registry](../../backend/services/api/application_settings_registry.py) assigns the existing keys to Physical requests. | The [Settings API tests](../../backend/services/api/tests/test_application_settings.py) check the category and access rules. The [interaction tests](../../frontend/webui/interaction/tests/test_application_settings.py) check direct links to both sections. |
| Show one calendar for all Sites. | The [Settings page](../../frontend/webui/application_settings.py) uses the saved default working time zone. General retains the editable field. | The English and Arabic tests check unsaved edits, failed saves, successful saves, retained drafts and the number of requests. |
| Identify each missing acknowledgement notice and its unit. | The Settings page gives each interval its own label. | The [browser tests](../../tools/webui_browser_spaces.py) check weekday choices, hours, the three labels and field placement. |
| Keep the schedule and existing permission checks. | The same six keys supply the existing scheduling function. No change to the database or worker was necessary. | The [receipt tests](../../backend/services/api/tests/test_physical_receipt.py) cover defaults, changes, invalid intervals, nonworking days, daylight saving time and notice recipients. |

## Checks

The Settings and receipt API tests passed (42). The interface, catalogue
and tool tests passed (357). The configuration checks found one authority
for each of 138 settings. The API environment templates agree. The policy
inventory matches all 621 operations. No route or privilege changed.

## Catalogue and local upgrade

The local `demo6` database already had migration 166. No further migration
was necessary. The local stack reported ready after restart. The six
values and versions were unchanged. The saved time zone was Asia/Dubai.
The calendar used Monday through Thursday, 08:00 to 15:00. The intervals
were four working hours, one working day and two working days.

The English and Arabic catalogues each have 5,648 active entries. The
merge added five messages and revised five labels. The seed filled the
five missing translations. A separate run of the same reconciliation
function used only the five changed entries and their exact former drafts.
This excluded six unrelated matches for earlier corrections. The check
compared all other Arabic values and review states before and after the
update. The ten drafts require review and publication. See `apply.log`.

## Browser attempts

The first browser check read the surrounding text of the time zone control.
Chrome showed UTC in the input value. The test now reads that value.
The next run passed the English workflow but checked the outgoing General
tab during the Arabic transition. The test now waits for that panel to
close. The English print preview of request 3 in that run took 4,913.67 ms.
The test runner removed the database after each attempt. See
`browser-first/` and `browser-transition/`.

The local evidence directory is
`.runtime/physical-request-settings-20261224/`.

The first run to finish the Settings checks in both languages reached
the 900-second limit for the full suite during an Arabic receipt screenshot.
The test runner removed its database. The preview times above three
seconds were 4,625.32 ms for request 3 and 3,168.84 ms for request 11.
See `browser-timeout/`. The next run used a local copy of the launcher
with 2,100 seconds for the full suite. All page checks, test cases and
performance limits stayed the same.

A later run passed the Settings checks in both languages. The Arabic
workflow stopped when the recipient reported non-receipt of two items in
request 13. PostgreSQL cancelled the transaction during the removal of
pending notices. It reported a read/write conflict at 23:43:40 on 24
December 2026 (Asia/Dubai). The [transaction handler](../../backend/services/api/database.py)
returned HTTP 409. See `conflict.log` and `browser-dispute/requests.jsonl`.
The log does not identify the other operation. The runner removed the
database. This change does not alter the receipt transaction.

The next workflow attempt stopped when the recipient acknowledged two
items in English in request 3. PostgreSQL cancelled the update on a
read/write conflict in `notify_physical_loan` at 00:08:22 on 25 December
2026 (Asia/Dubai). The recipient action returned HTTP 409. The test did
not reach the next step. See `conflict-ack.log` and
`browser-ack/requests.jsonl`. The print preview took 4,188.61 ms. The
runner removed the database. The complete loan workflow remains unverified
in this change. Both failures occurred after the Settings checks.

The first navigation attempt used desktop and narrow widths in one run.
The English calendar checks passed. Chrome then reported two
`ResizeObserver` errors on a change of width. See `navigation-resize/`.
The navigation suite now keeps its fixed desktop width. The physical
request suite checks the fields at both widths. No console error filter
was added. The narrow screens showed all six fields without horizontal
overflow. The tab strip can require horizontal scrolling after resize.

### Settings navigation and physical requests

Chrome 159.0.8154.113 passed all 22 independent Settings and navigation
checks in English and Arabic. One client ran the tests. The tests checked
the time zone, controls and units at 1,440 pixels. They opened
the lists, checked the labels and focused each interval field. Switching
tabs did not require another Settings request. The fixture used UTC.
See `navigation/browser-results.json` and `navigation/requests.jsonl`.

The table shows API response times. It excludes drawing time. The first
row measures successful Settings reads in the separate navigation test.
The other rows include the five physical request attempts above, with
both HTTP 409 responses. The print preview values above identify every
sample that exceeded three seconds in those attempts. These functional
checks are separate from the space and search measurements.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Settings reads | 16 | 25.11 | 62.88 | 62.88 |
| Request groups | 230 | 16.20 | 43.72 | 546.92 |
| Item details | 32 | 30.49 | 59.00 | 100.40 |
| Group details | 291 | 37.40 | 67.26 | 141.85 |
| Group decision | 29 | 84.03 | 191.47 | 451.16 |
| Group handling | 99 | 58.71 | 179.03 | 293.30 |
| Recipient response | 24 | 58.23 | 102.16 | 109.67 |
| Delivery inspection | 24 | 20.21 | 30.64 | 43.41 |
| Picklist | 6 | 32.18 | 51.47 | 51.47 |
| Print preview | 6 | 3,678.72 | 4,913.67 | 4,913.67 |

## Physical spaces

The API fixture used 105 Sites with 100 rooms each, 51,003 aggregations
and 153,009 records. The browser fixture
used a separate Site with 78,524 spaces and 76,800 slots. One client ran
three repetitions for the inspection pages. The host had eight logical
CPUs and PostgreSQL 18.4 without LLVM JIT. Both runs used Chrome
159.0.8154.113. No other test suite ran during the browser measurements.

Each run used 100 items from one dispatch. The inspection tests include
the request summary, every page of five, descending title order, one
number, no matches and denied access. Selection tests check the item
identifiers and versions. The timings exclude fixture creation and setup
changes. See the [test cases](../../tools/physical_extension_performance.py).
The two local reports are in `spaces/` and `repeat/`. Each includes
`summary.json`, `api/space-tree.json`, two tab runs and cleanup records.

In run 1, the one-minute load ranged from 5.82 to 26.73 with a median of 10.54.
In run 2, the one-minute load ranged from 5.77 to 10.22 with a median of 7.68.

Times are in milliseconds. The inspection cases are subsets of the totals.
The sample count applies to each run.

| Operation | Count | First median | First p95 | First maximum | Repeat median | Repeat p95 | Repeat maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All space API requests | 4,461 | 25.53 | 55.32 | 1,685.02 | 19.13 | 42.80 | 1,433.63 |
| Chrome, complete tab changes | 54 | 63.00 | 103.00 | 167.00 | 62.00 | 90.00 | 159.00 |
| Confirm delivery | 132 | 33.64 | 45.74 | 79.00 | 28.15 | 46.82 | 187.99 |
| Confirm delivery · Summary | 3 | 39.10 | 42.16 | 42.16 | 48.36 | 51.35 | 51.35 |
| Confirm delivery · All item pages | 60 | 31.17 | 38.38 | 47.81 | 26.38 | 33.82 | 99.45 |
| Confirm delivery · Common title in reverse order | 60 | 37.40 | 49.51 | 79.00 | 29.61 | 46.82 | 187.99 |
| Confirm delivery · One item number | 3 | 41.42 | 41.82 | 41.82 | 27.50 | 28.16 | 28.16 |
| Confirm delivery · No matches | 3 | 32.55 | 32.71 | 32.71 | 20.87 | 23.28 | 23.28 |
| Confirm delivery · Denied access | 3 | 25.97 | 26.29 | 26.29 | 15.27 | 15.90 | 15.90 |
| Acknowledge receipt | 135 | 31.37 | 43.08 | 51.81 | 23.18 | 33.40 | 45.52 |
| Acknowledge receipt · Initial selection | 3 | 45.82 | 51.81 | 51.81 | 42.20 | 45.52 | 45.52 |
| Acknowledge receipt · Summary | 3 | 28.57 | 28.79 | 28.79 | 27.68 | 28.34 | 28.34 |
| Acknowledge receipt · All item pages | 60 | 34.16 | 42.69 | 45.03 | 23.46 | 31.53 | 42.23 |
| Acknowledge receipt · Common title in reverse order | 60 | 30.25 | 37.46 | 50.41 | 23.10 | 28.49 | 34.63 |
| Acknowledge receipt · One item number | 3 | 25.91 | 26.10 | 26.10 | 22.84 | 23.18 | 23.18 |
| Acknowledge receipt · No matches | 3 | 25.13 | 25.15 | 25.15 | 20.67 | 21.79 | 21.79 |
| Acknowledge receipt · Denied access | 3 | 17.73 | 20.58 | 20.58 | 17.36 | 18.87 | 18.87 |
| Report non-receipt | 135 | 34.94 | 45.84 | 59.57 | 27.15 | 34.91 | 51.71 |
| Report non-receipt · Initial selection | 3 | 52.72 | 59.57 | 59.57 | 51.23 | 51.71 | 51.71 |
| Report non-receipt · Summary | 3 | 29.26 | 29.82 | 29.82 | 28.63 | 29.28 | 29.28 |
| Report non-receipt · All item pages | 60 | 38.04 | 45.84 | 48.71 | 27.81 | 33.56 | 39.50 |
| Report non-receipt · Common title in reverse order | 60 | 33.77 | 37.42 | 45.54 | 26.48 | 32.59 | 35.07 |
| Report non-receipt · One item number | 3 | 33.08 | 37.24 | 37.24 | 21.36 | 24.40 | 24.40 |
| Report non-receipt · No matches | 3 | 29.68 | 29.93 | 29.93 | 19.32 | 21.92 | 21.92 |
| Report non-receipt · Denied access | 3 | 22.53 | 24.07 | 24.07 | 16.66 | 16.99 | 16.99 |
| Request acknowledgement again | 135 | 32.17 | 44.39 | 102.04 | 26.81 | 38.94 | 75.52 |
| Request acknowledgement again · Initial selection | 3 | 83.83 | 102.04 | 102.04 | 49.90 | 75.52 | 75.52 |
| Request acknowledgement again · Summary | 3 | 40.14 | 40.17 | 40.17 | 24.28 | 29.00 | 29.00 |
| Request acknowledgement again · All item pages | 60 | 32.59 | 41.49 | 43.09 | 27.82 | 35.25 | 52.64 |
| Request acknowledgement again · Common title in reverse order | 60 | 29.38 | 44.39 | 53.48 | 25.71 | 32.31 | 46.72 |
| Request acknowledgement again · One item number | 3 | 41.33 | 43.37 | 43.37 | 29.15 | 29.31 | 29.31 |
| Request acknowledgement again · No matches | 3 | 38.05 | 39.22 | 39.22 | 19.79 | 22.05 | 22.05 |
| Request acknowledgement again · Denied access | 3 | 24.28 | 25.91 | 25.91 | 14.92 | 15.32 | 15.32 |
| Arrange redelivery or recovery | 132 | 32.67 | 42.49 | 47.69 | 26.46 | 33.92 | 127.05 |
| Arrange redelivery or recovery · Summary | 3 | 35.76 | 38.15 | 38.15 | 22.97 | 25.65 | 25.65 |
| Arrange redelivery or recovery · All item pages | 60 | 31.57 | 41.14 | 47.69 | 26.18 | 33.64 | 127.05 |
| Arrange redelivery or recovery · Common title in reverse order | 60 | 33.21 | 43.31 | 45.27 | 27.18 | 33.92 | 38.20 |
| Arrange redelivery or recovery · One item number | 3 | 37.77 | 38.29 | 38.29 | 22.56 | 25.85 | 25.85 |
| Arrange redelivery or recovery · No matches | 3 | 38.85 | 40.08 | 40.08 | 20.39 | 24.24 | 24.24 |
| Arrange redelivery or recovery · Denied access | 3 | 24.58 | 26.83 | 26.83 | 15.01 | 18.14 | 18.14 |
| Advance booking | 75 | 55.32 | 1,539.99 | 1,685.02 | 107.96 | 1,296.82 | 1,433.63 |
| Advance booking · All item pages | 60 | 56.45 | 1,539.99 | 1,685.02 | 1,045.63 | 1,296.82 | 1,433.63 |
| Advance booking · Denied access | 3 | 35.08 | 35.48 | 35.48 | 30.69 | 31.11 | 31.11 |
| Grouped requests | 129 | 44.36 | 87.90 | 195.53 | 35.17 | 66.64 | 111.89 |
| Picklists | 39 | 63.84 | 126.57 | 224.73 | 34.03 | 45.86 | 47.32 |
| Approve extension | 141 | 33.59 | 42.41 | 55.36 | 26.13 | 38.48 | 52.12 |
| Approve extension · Summary | 3 | 49.90 | 53.55 | 53.55 | 26.78 | 27.98 | 27.98 |
| Approve extension · All item pages | 60 | 31.02 | 42.06 | 47.97 | 24.94 | 30.23 | 38.48 |
| Approve extension · Common title in reverse order | 60 | 36.53 | 40.56 | 55.36 | 28.40 | 41.52 | 52.12 |
| Approve extension · One deadline | 9 | 34.93 | 37.84 | 37.84 | 24.19 | 30.82 | 30.82 |
| Approve extension · One item number | 3 | 28.36 | 28.67 | 28.67 | 23.40 | 26.26 | 26.26 |
| Approve extension · No matches | 3 | 24.07 | 24.44 | 24.44 | 21.72 | 24.43 | 24.43 |
| Approve extension · Denied access | 3 | 5.85 | 7.16 | 7.16 | 5.93 | 8.78 | 8.78 |
| Request return | 141 | 32.37 | 40.24 | 145.42 | 24.24 | 30.21 | 45.29 |
| Request return · Summary | 3 | 29.43 | 31.01 | 31.01 | 33.79 | 45.29 | 45.29 |
| Request return · All item pages | 60 | 34.24 | 42.51 | 53.20 | 23.81 | 29.66 | 34.93 |
| Request return · Common title in reverse order | 60 | 31.51 | 39.45 | 145.42 | 24.69 | 29.61 | 33.44 |
| Request return · One deadline | 9 | 27.08 | 39.00 | 39.00 | 26.89 | 30.10 | 30.10 |
| Request return · One item number | 3 | 36.05 | 37.50 | 37.50 | 23.38 | 24.09 | 24.09 |
| Request return · No matches | 3 | 30.27 | 31.38 | 31.38 | 22.91 | 25.77 | 25.77 |
| Request return · Denied access | 3 | 6.44 | 7.70 | 7.70 | 5.01 | 5.87 | 5.87 |
| Reject extension | 141 | 32.31 | 44.72 | 53.69 | 25.84 | 31.60 | 41.26 |
| Reject extension · Summary | 3 | 29.44 | 35.23 | 35.23 | 27.18 | 30.61 | 30.61 |
| Reject extension · All item pages | 60 | 27.69 | 36.94 | 41.73 | 26.13 | 31.88 | 41.26 |
| Reject extension · Common title in reverse order | 60 | 37.68 | 45.88 | 53.69 | 26.60 | 31.60 | 38.07 |
| Reject extension · One deadline | 9 | 32.43 | 35.77 | 35.77 | 24.90 | 31.18 | 31.18 |
| Reject extension · One item number | 3 | 28.41 | 29.52 | 29.52 | 25.79 | 25.85 | 25.85 |
| Reject extension · No matches | 3 | 23.48 | 26.62 | 26.62 | 18.80 | 21.00 | 21.00 |
| Reject extension · Denied access | 3 | 5.12 | 22.01 | 22.01 | 6.42 | 10.49 | 10.49 |
| Receive return | 132 | 30.56 | 48.12 | 58.55 | 26.43 | 37.09 | 52.81 |
| Receive return · Initial selection | 3 | 49.92 | 52.26 | 52.26 | 50.98 | 52.81 | 52.81 |
| Receive return · All item pages | 60 | 30.82 | 42.01 | 58.55 | 28.75 | 35.35 | 45.80 |
| Receive return · Common title in reverse order | 60 | 29.71 | 45.61 | 51.38 | 25.83 | 31.71 | 42.93 |
| Receive return · One item number | 3 | 30.13 | 30.26 | 30.26 | 26.48 | 29.69 | 29.69 |
| Receive return · No matches | 3 | 26.15 | 26.65 | 26.65 | 20.75 | 23.60 | 23.60 |
| Receive return · Denied access | 3 | 18.03 | 18.82 | 18.82 | 15.47 | 17.14 | 17.14 |
| Confirm reshelving | 132 | 35.83 | 45.52 | 52.75 | 37.82 | 45.47 | 49.10 |
| Confirm reshelving · Initial selection | 3 | 43.66 | 52.75 | 52.75 | 38.15 | 40.26 | 40.26 |
| Confirm reshelving · Summary | 3 | 38.54 | 43.22 | 43.22 | 33.20 | 37.13 | 37.13 |
| Confirm reshelving · Common title in reverse order | 30 | 35.50 | 37.01 | 38.31 | 37.59 | 44.84 | 47.30 |
| Confirm reshelving · First home | 30 | 42.67 | 47.70 | 47.77 | 38.27 | 42.91 | 49.10 |
| Confirm reshelving · Second home | 30 | 35.92 | 40.23 | 42.68 | 40.92 | 46.37 | 46.89 |
| Confirm reshelving · One item number | 30 | 32.66 | 37.16 | 42.77 | 33.16 | 45.62 | 46.19 |
| Confirm reshelving · No matches | 3 | 36.18 | 36.82 | 36.82 | 32.78 | 43.24 | 43.24 |
| Confirm reshelving · Denied access | 3 | 22.20 | 23.27 | 23.27 | 23.37 | 29.53 | 29.53 |

### Comparison with the retained references

The test flags a median increase of at least 50 ms and at least 30%.
The original [18 December reference](space-three-reference-2026-12-18.json)
used a different Chrome version. Only the matching API groups apply.
The other references used the same browser and test profile. The local
reference paths are `.runtime/space-performance/reasons-164-reference/`
and `.runtime/physical-acknowledgement-20261224/repeat/`.
The earlier run used `.runtime/physical-acknowledgement-20261224/spaces/`.
The first run named the previous acknowledgement repeat as the baseline.
That run had failed its own comparison. The runner rejected it after
collection. The repeat used the last passing delivery location baseline
at `.runtime/physical-delivery-location-20261224/repeat/summary.json`.
Use the passing baseline for the release decision. The separate
comparisons with both acknowledgement runs are for information only.
Each row below identifies a regression against the specified reference.

#### Run 1

Every sample was within three seconds.

The passing reference had 359 matching groups and 5 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Manual scan | 3 | 35.81 | 88.72 | 52.91 | 97.53 | 97.53 |
| API/reader/Packing save | 3 | 153.75 | 280.27 | 126.52 | 289.17 | 289.17 |
| API/reader/Site import review, 78,525 spaces | 6 | 712.91 | 1,112.27 | 399.36 | 1,288.43 | 1,288.43 |
| API/reader/physical requests absent receiving place | 3 | 72.64 | 138.53 | 65.89 | 143.16 | 143.16 |
| API/reader/placed boxes | 9 | 26.12 | 77.14 | 51.02 | 202.16 | 202.16 |

The original reference had 205 matching groups and 3 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Site import review, 78,525 spaces | 6 | 740.36 | 1,112.27 | 371.91 | 1,288.43 | 1,288.43 |
| API/reader/physical requests absent receiving place | 3 | 68.68 | 138.53 | 69.85 | 143.16 | 143.16 |
| API/reader/placed boxes | 9 | 23.95 | 77.14 | 53.19 | 202.16 | 202.16 |

The equivalent reference had 353 matching groups and 5 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Manual scan | 3 | 37.51 | 88.72 | 51.21 | 97.53 | 97.53 |
| API/reader/Packing save | 3 | 178.52 | 280.27 | 101.75 | 289.17 | 289.17 |
| API/reader/Site import review, 78,525 spaces | 6 | 720.38 | 1,112.27 | 391.89 | 1,288.43 | 1,288.43 |
| API/reader/physical requests absent receiving place | 3 | 73.85 | 138.53 | 64.68 | 143.16 | 143.16 |
| API/reader/recommend 40 boxes with 56 members | 3 | 296.07 | 403.33 | 107.26 | 429.23 | 429.23 |

The earlier reference had 386 matching groups and 4 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Manual scan | 3 | 33.51 | 88.72 | 55.21 | 97.53 | 97.53 |
| API/reader/Site import review, 78,525 spaces | 6 | 678.47 | 1,112.27 | 433.80 | 1,288.43 | 1,288.43 |
| API/reader/physical requests absent receiving place | 3 | 70.96 | 138.53 | 67.57 | 143.16 | 143.16 |
| API/reader/placed boxes | 9 | 27.00 | 77.14 | 50.14 | 202.16 | 202.16 |

The previous reference had 386 matching groups and 0 flagged increases.

#### Run 2

Every sample was within three seconds.

The passing reference had 359 matching groups and 1 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/physical requests advance pages | 60 | 58.95 | 1,045.63 | 986.68 | 1,296.82 | 1,433.63 |

The original reference had 205 matching groups and 0 flagged increases.

The equivalent reference had 353 matching groups and 0 flagged increases.

The earlier reference had 386 matching groups and 1 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/physical requests advance pages | 60 | 58.71 | 1,045.63 | 986.92 | 1,296.82 | 1,433.63 |

The previous reference had 386 matching groups and 0 flagged increases.

The repeat failed the comparison for advance booking pages. The cause of
the timing differences remains unconfirmed. Keep both runs.

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
6.49 to 15.66. The median was 7.99. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 47.90 | 517.30 | 2,775.00 |
| Tab results | 684 | 106.20 | 493.80 | 1,776.50 |
| Audit history | 42 | 61.03 | 81.10 | 168.17 |
| Global Search page | 18 | 393.65 | 2,002.50 | 2,002.50 |
| Child aggregations | 339 | 114.40 | 146.70 | 382.50 |
| Contained records | 273 | 88.90 | 144.50 | 163.60 |
| Activity | 18 | 9.34 | 77.59 | 77.59 |
| All search samples | 1,566 | 99.85 | 357.50 | 2,775.00 |

All general search samples were within three seconds. The runner removed
the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

## Cleanup

The runner logs and `cleanup.log` confirm removal of the 15 disposable
databases for the API, browser and benchmark runs. The test suites used
no persistent databases.
