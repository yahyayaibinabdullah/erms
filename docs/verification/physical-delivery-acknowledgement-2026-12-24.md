# Delivery acknowledgement and dispute checks

24 December 2026. [Revision 1.41](../../specs/physical-records-and-space-management.md#recipient-acknowledgement-and-disputes)
separates the staff delivery record from the recipient's decision.
Use the local evidence in `.runtime/physical-acknowledgement-20261224/`.

## Requirement checks

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| SPM-09. Keep custody until the recipient acknowledges delivery. | [Staff commands](../../backend/services/api/physical_loans.py) record delivery. [Recipient commands](../../backend/services/api/physical_request_groups.py) check identity, items, dispatch and versions. | [Loan tests](../../backend/services/api/tests/test_physical_loans.py) and [receipt tests](../../backend/services/api/tests/test_physical_receipt.py) cover direct acknowledgement, staff confirmation, partial receipt and stale selections. |
| SPM-09. Investigate missing items. | [Database guards](../../database/migrations/166_physical_delivery_acknowledgement.sql) enforce the two decisions and keep the history. | The receipt tests cover denied access, required findings, a second request for acknowledgement and return to transit. |
| SPM-10. Notify the recipient and escalate outstanding reports. | The [notification worker](../../backend/services/api/physical_request_notifications.py) checks the current audience. The [Settings registry](../../backend/services/api/application_settings_registry.py) checks the working calendar. | The receipt tests check the default and changed calendar, invalid intervals, the weekend, both changes to daylight saving time, notice recipients and a repeat run. |
| SPM-13. Use one response for the selected items. | The [forms](../../frontend/webui/physical_loan_dialogs.py) and [item preview](../../frontend/webui/physical_loan_items.py) use the existing delivery controls. | The [interface tests](../../frontend/webui/interaction/tests/test_physical_handover.py) and [browser checks](../../tools/webui_browser_spaces.py) cover English and Arabic. |

## Installation and automated tests

All 14 installation checks passed. See `installer.log`. The first upgrade
fixture attempted a loan extension before receipt. The revised fixture
records a recipient response first. Both the populated upgrade and the new
installation passed. The schema comparison found no difference in 2,210
statements and 454 functions. See `release2/run.json` and `upgrade.log`.

The database checks cover 89 distinct tests. The first run used old
counts and compared migration 164 with the latest function. The next run
passed 87 tests. A Settings test had left an old validation function in
the disposable database. The fixture now restores both functions. All
41 Settings and receipt tests passed together after this correction.
See `api2.log` and `api3.log`. The client reported two deprecation warnings.
The three receipt tests in `api4.log` passed. They include an additional
case for direct acknowledgement by the person who dispatched the items.

All 353 interface, locale and tool checks passed. The policy inventory
matched 621 operations. The catalogues contain 5,643 active keys each.
The change adds 31 pairs. The checks verified the previous Arabic text,
review data, placeholders, terminology, hashes and key order. See `ui4.log`.

### Browser workflow

The fixed workflow passed in English and Arabic in Chrome 159.0.8154.113.
The [browser checks](../../tools/webui_browser_spaces.py) used a manual
check for one item in English and a badge scan in Arabic. Both languages
also covered a two-item delivery. The worker went back and opened the
form again. The form required a new check. A six-item delivery covered
a selection across pages, a search and confirmation of all six items.
The recipient reported non-receipt for two items. The manager recorded
the findings and requested acknowledgement again. The recipient then
acknowledged both items. Both languages covered the open working day
and hour lists in Settings.

In the first run, direct acknowledgement of two items returned HTTP 409.
The run stopped. See `browser-first/requests.jsonl`. The cause remains
unconfirmed. The separate API test and the next browser run passed this
step. In the six-item check, the account held all roles. The individual
notices temporarily covered part of the dialog. See
`browser/physical-acknowledge-6-en.png`.

In the first run, the print preview for request 3 took 4,383.14 ms.
The second run also exceeded three seconds for that preview.

The following times include API work during the functional run. They
exclude the time to draw the page. The test used one browser. Each
language printed one two-item picklist. The standard Site benchmark
uses a separate fixture.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Request groups | 92 | 14.68 | 32.71 | 50.84 |
| Item details | 12 | 24.65 | 58.91 | 58.91 |
| Group details | 124 | 31.45 | 52.81 | 141.22 |
| Group decision | 12 | 60.83 | 96.90 | 96.90 |
| Group handling | 40 | 47.50 | 157.33 | 184.76 |
| Recipient response | 10 | 60.14 | 90.52 | 90.52 |
| Delivery inspection | 12 | 15.79 | 19.18 | 19.18 |
| Picklist | 2 | 28.96 | 36.68 | 36.68 |
| Print preview | 2 | 2,662.80 | 3,062.36 | 3,062.36 |

The call to `/api/v1/physical-requests/groups/3/picklist/print` took 3,062.36 ms (HTTP 200).

See `browser/browser-results.json`, `browser/requests.jsonl` and
`browser/lifecycle.json`. The runner removed its disposable database.

## Physical spaces

The API fixture used 105 Sites with 100 rooms each. The browser fixture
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

In run 1, the one-minute load ranged from 7.68
to 35.52 with a median of 25.96.
In run 2, the one-minute load ranged from 8.56
to 17.97 with a median of 12.20.

Times are in milliseconds. The inspection cases are subsets of the totals.
The sample count applies to each run.

| Operation | Count | First median | First p95 | First maximum | Repeat median | Repeat p95 | Repeat maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All space API requests | 4,461 | 19.46 | 49.33 | 1,635.89 | 28.83 | 95.71 | 2,484.23 |
| Chrome, complete tab changes | 54 | 65.50 | 85.00 | 103.00 | 65.00 | 97.00 | 98.00 |
| Confirm delivery | 132 | 27.69 | 37.34 | 43.51 | 49.86 | 73.93 | 207.14 |
| Confirm delivery · Summary | 3 | 38.46 | 43.51 | 43.51 | 66.74 | 125.01 | 125.01 |
| Confirm delivery · All item pages | 60 | 28.63 | 36.71 | 39.03 | 46.69 | 66.57 | 207.14 |
| Confirm delivery · Common title in reverse order | 60 | 26.88 | 31.28 | 38.30 | 53.49 | 73.93 | 181.79 |
| Confirm delivery · One item number | 3 | 28.60 | 29.22 | 29.22 | 45.96 | 46.43 | 46.43 |
| Confirm delivery · No matches | 3 | 28.55 | 30.67 | 30.67 | 51.29 | 52.16 | 52.16 |
| Confirm delivery · Denied access | 3 | 20.85 | 21.78 | 21.78 | 61.44 | 64.63 | 64.63 |
| Acknowledge receipt | 135 | 24.58 | 32.53 | 103.86 | 53.85 | 87.08 | 236.99 |
| Acknowledge receipt · Initial selection | 3 | 68.57 | 103.86 | 103.86 | 54.17 | 55.91 | 55.91 |
| Acknowledge receipt · Summary | 3 | 29.38 | 29.61 | 29.61 | 41.72 | 42.03 | 42.03 |
| Acknowledge receipt · All item pages | 60 | 25.27 | 32.12 | 41.77 | 62.15 | 87.42 | 236.99 |
| Acknowledge receipt · Common title in reverse order | 60 | 23.80 | 27.18 | 35.19 | 48.19 | 82.72 | 94.11 |
| Acknowledge receipt · One item number | 3 | 24.67 | 25.47 | 25.47 | 51.53 | 53.93 | 53.93 |
| Acknowledge receipt · No matches | 3 | 23.51 | 24.32 | 24.32 | 40.83 | 49.59 | 49.59 |
| Acknowledge receipt · Denied access | 3 | 19.68 | 26.79 | 26.79 | 43.60 | 53.05 | 53.05 |
| Report non-receipt | 135 | 27.20 | 37.61 | 323.07 | 57.65 | 129.62 | 234.83 |
| Report non-receipt · Initial selection | 3 | 64.47 | 71.89 | 71.89 | 173.59 | 228.74 | 228.74 |
| Report non-receipt · Summary | 3 | 31.70 | 32.09 | 32.09 | 71.71 | 120.34 | 120.34 |
| Report non-receipt · All item pages | 60 | 31.03 | 35.93 | 144.29 | 55.37 | 90.82 | 117.88 |
| Report non-receipt · Common title in reverse order | 60 | 23.81 | 32.88 | 323.07 | 56.47 | 129.62 | 234.83 |
| Report non-receipt · One item number | 3 | 21.96 | 22.73 | 22.73 | 75.78 | 78.64 | 78.64 |
| Report non-receipt · No matches | 3 | 21.11 | 27.20 | 27.20 | 65.00 | 193.88 | 193.88 |
| Report non-receipt · Denied access | 3 | 18.63 | 19.00 | 19.00 | 60.10 | 65.98 | 65.98 |
| Request acknowledgement again | 135 | 31.11 | 57.29 | 148.91 | 51.09 | 90.73 | 183.23 |
| Request acknowledgement again · Initial selection | 3 | 69.26 | 73.02 | 73.02 | 131.62 | 156.65 | 156.65 |
| Request acknowledgement again · Summary | 3 | 42.77 | 43.96 | 43.96 | 46.50 | 49.45 | 49.45 |
| Request acknowledgement again · All item pages | 60 | 40.02 | 57.29 | 148.91 | 51.70 | 70.24 | 87.13 |
| Request acknowledgement again · Common title in reverse order | 60 | 26.77 | 32.25 | 36.28 | 50.99 | 90.73 | 183.23 |
| Request acknowledgement again · One item number | 3 | 26.54 | 26.75 | 26.75 | 42.87 | 43.66 | 43.66 |
| Request acknowledgement again · No matches | 3 | 27.40 | 27.51 | 27.51 | 41.94 | 47.54 | 47.54 |
| Request acknowledgement again · Denied access | 3 | 22.90 | 23.19 | 23.19 | 27.02 | 30.17 | 30.17 |
| Arrange redelivery or recovery | 132 | 26.99 | 37.15 | 44.80 | 45.39 | 64.90 | 131.64 |
| Arrange redelivery or recovery · Summary | 3 | 39.22 | 43.09 | 43.09 | 60.08 | 64.90 | 64.90 |
| Arrange redelivery or recovery · All item pages | 60 | 31.25 | 37.66 | 44.80 | 51.93 | 72.56 | 131.64 |
| Arrange redelivery or recovery · Common title in reverse order | 60 | 25.17 | 28.19 | 30.08 | 41.97 | 54.56 | 63.07 |
| Arrange redelivery or recovery · One item number | 3 | 24.39 | 25.78 | 25.78 | 40.85 | 42.81 | 42.81 |
| Arrange redelivery or recovery · No matches | 3 | 24.38 | 25.25 | 25.25 | 38.51 | 39.16 | 39.16 |
| Arrange redelivery or recovery · Denied access | 3 | 19.30 | 20.15 | 20.15 | 24.53 | 27.86 | 27.86 |
| Advance booking | 75 | 57.04 | 1,546.15 | 1,635.89 | 177.01 | 2,402.25 | 2,484.23 |
| Advance booking · All item pages | 60 | 58.71 | 1,546.15 | 1,635.89 | 1,346.45 | 2,402.25 | 2,484.23 |
| Advance booking · Denied access | 3 | 35.28 | 36.01 | 36.01 | 51.94 | 59.75 | 59.75 |
| Grouped requests | 129 | 34.75 | 69.99 | 113.58 | 54.25 | 90.45 | 202.55 |
| Picklists | 39 | 44.99 | 71.50 | 71.72 | 135.93 | 192.93 | 199.64 |
| Approve extension | 141 | 27.01 | 36.71 | 73.37 | 63.45 | 121.35 | 352.81 |
| Approve extension · Summary | 3 | 33.98 | 36.31 | 36.31 | 73.52 | 107.69 | 107.69 |
| Approve extension · All item pages | 60 | 32.21 | 36.85 | 39.02 | 62.86 | 100.34 | 173.28 |
| Approve extension · Common title in reverse order | 60 | 24.91 | 30.24 | 73.37 | 62.85 | 113.58 | 180.71 |
| Approve extension · One deadline | 9 | 22.75 | 29.02 | 29.02 | 65.76 | 93.56 | 93.56 |
| Approve extension · One item number | 3 | 23.19 | 24.58 | 24.58 | 118.38 | 352.81 | 352.81 |
| Approve extension · No matches | 3 | 21.52 | 21.60 | 21.60 | 108.00 | 148.57 | 148.57 |
| Approve extension · Denied access | 3 | 5.30 | 8.23 | 8.23 | 29.74 | 60.20 | 60.20 |
| Request return | 141 | 25.17 | 34.79 | 39.94 | 32.98 | 45.57 | 64.91 |
| Request return · Summary | 3 | 34.04 | 36.64 | 36.64 | 36.14 | 43.48 | 43.48 |
| Request return · All item pages | 60 | 25.45 | 32.94 | 39.94 | 36.36 | 47.66 | 62.23 |
| Request return · Common title in reverse order | 60 | 23.56 | 28.77 | 38.53 | 30.90 | 41.39 | 64.91 |
| Request return · One deadline | 9 | 29.79 | 34.79 | 34.79 | 29.73 | 37.02 | 37.02 |
| Request return · One item number | 3 | 38.26 | 39.21 | 39.21 | 32.17 | 32.37 | 32.37 |
| Request return · No matches | 3 | 30.64 | 34.58 | 34.58 | 30.81 | 31.02 | 31.02 |
| Request return · Denied access | 3 | 7.83 | 12.91 | 12.91 | 8.21 | 10.24 | 10.24 |
| Reject extension | 141 | 26.57 | 39.52 | 45.32 | 55.67 | 88.54 | 279.41 |
| Reject extension · Summary | 3 | 30.39 | 34.36 | 34.36 | 62.94 | 63.31 | 63.31 |
| Reject extension · All item pages | 60 | 32.65 | 43.66 | 45.32 | 53.13 | 82.14 | 105.37 |
| Reject extension · Common title in reverse order | 60 | 25.14 | 28.16 | 35.15 | 57.29 | 113.43 | 279.41 |
| Reject extension · One deadline | 9 | 23.82 | 33.99 | 33.99 | 67.37 | 78.31 | 78.31 |
| Reject extension · One item number | 3 | 25.00 | 25.66 | 25.66 | 55.22 | 55.67 | 55.67 |
| Reject extension · No matches | 3 | 21.50 | 24.13 | 24.13 | 52.79 | 54.71 | 54.71 |
| Reject extension · Denied access | 3 | 5.41 | 6.10 | 6.10 | 13.51 | 20.98 | 20.98 |
| Receive return | 132 | 26.86 | 43.90 | 60.76 | 35.87 | 62.40 | 93.89 |
| Receive return · Initial selection | 3 | 60.70 | 60.76 | 60.76 | 80.33 | 93.89 | 93.89 |
| Receive return · All item pages | 60 | 29.48 | 42.97 | 50.99 | 34.72 | 47.57 | 71.16 |
| Receive return · Common title in reverse order | 60 | 25.20 | 31.00 | 46.01 | 37.92 | 54.59 | 81.54 |
| Receive return · One item number | 3 | 27.03 | 29.01 | 29.01 | 30.51 | 32.33 | 32.33 |
| Receive return · No matches | 3 | 23.73 | 26.66 | 26.66 | 24.46 | 25.58 | 25.58 |
| Receive return · Denied access | 3 | 22.58 | 24.79 | 24.79 | 16.79 | 19.66 | 19.66 |
| Confirm reshelving | 132 | 43.00 | 53.19 | 72.36 | 78.98 | 131.28 | 169.51 |
| Confirm reshelving · Initial selection | 3 | 42.87 | 45.83 | 45.83 | 86.93 | 95.89 | 95.89 |
| Confirm reshelving · Summary | 3 | 40.16 | 44.53 | 44.53 | 137.49 | 139.95 | 139.95 |
| Confirm reshelving · Common title in reverse order | 30 | 40.44 | 43.98 | 50.91 | 79.99 | 92.38 | 106.92 |
| Confirm reshelving · First home | 30 | 50.29 | 66.23 | 72.36 | 91.42 | 155.67 | 169.51 |
| Confirm reshelving · Second home | 30 | 41.86 | 49.21 | 49.46 | 75.34 | 104.89 | 108.42 |
| Confirm reshelving · One item number | 30 | 42.53 | 50.18 | 54.20 | 73.91 | 88.81 | 98.58 |
| Confirm reshelving · No matches | 3 | 48.82 | 48.85 | 48.85 | 73.40 | 84.36 | 84.36 |
| Confirm reshelving · Denied access | 3 | 31.21 | 33.85 | 33.85 | 39.47 | 40.22 | 40.22 |

### Comparison with the retained references

The test flags a median increase of at least 50 ms and at least 30%.
The original [18 December reference](space-three-reference-2026-12-18.json)
used a different Chrome version. Only the matching API groups apply.
The other references used the same browser and test profile. The local
reference paths are `.runtime/space-performance/reasons-164-reference/`
and `.runtime/physical-delivery-location-20261224/repeat/`.
Use the latter for the release decision. There is no previous measurement
for the new actions.

#### Run 1

Every sample was within three seconds.

The original reference had 205 matching groups and 0 flagged increases.

The equivalent reference had 353 matching groups and 1 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Packing save | 3 | 178.52 | 243.09 | 64.57 | 264.66 | 264.66 |

The previous reference had 359 matching groups and 1 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Packing save | 3 | 153.75 | 243.09 | 89.34 | 264.66 | 264.66 |

#### Run 2

Every sample was within three seconds.

The original reference had 205 matching groups and 3 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Site import review, 78,525 spaces | 6 | 740.36 | 1,155.91 | 415.55 | 1,441.97 | 1,441.97 |
| API/reader/physical requests receiving places | 15 | 72.21 | 141.70 | 69.49 | 164.80 | 164.80 |
| API/reader/six-box placement preview | 3 | 78.20 | 193.97 | 115.77 | 379.71 | 379.71 |

The equivalent reference had 353 matching groups and 13 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/denied/physical requests picklist pages | 3 | 19.63 | 96.13 | 76.50 | 146.89 | 146.89 |
| API/reader/Packing preview | 3 | 195.32 | 436.83 | 241.51 | 534.02 | 534.02 |
| API/reader/Packing save | 3 | 178.52 | 426.53 | 248.01 | 675.38 | 675.38 |
| API/reader/Site import review, 78,525 spaces | 6 | 720.38 | 1,155.91 | 435.53 | 1,441.97 | 1,441.97 |
| API/reader/inherited location preview | 3 | 52.05 | 135.63 | 83.58 | 1,200.45 | 1,200.45 |
| API/reader/physical requests extension absent | 3 | 20.05 | 108.00 | 87.95 | 148.57 | 148.57 |
| API/reader/physical requests extension number | 3 | 23.97 | 118.38 | 94.41 | 352.81 | 352.81 |
| API/reader/physical requests picklist absent | 3 | 26.55 | 125.73 | 99.18 | 144.74 | 144.74 |
| API/reader/physical requests picklist number | 3 | 29.82 | 144.09 | 114.27 | 162.36 | 162.36 |
| API/reader/physical requests picklist pages | 30 | 36.83 | 136.05 | 99.22 | 192.93 | 199.64 |
| API/reader/physical requests receiving places | 15 | 75.57 | 141.70 | 66.13 | 164.80 | 164.80 |
| API/reader/physical requests reshelve summary | 3 | 46.44 | 137.49 | 91.05 | 139.95 | 139.95 |
| API/reader/six-box placement preview | 3 | 90.89 | 193.97 | 103.08 | 379.71 | 379.71 |

The previous reference had 359 matching groups and 14 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/denied/physical requests picklist pages | 3 | 19.52 | 96.13 | 76.61 | 146.89 | 146.89 |
| API/reader/Packing preview | 3 | 189.42 | 436.83 | 247.41 | 534.02 | 534.02 |
| API/reader/Packing save | 3 | 153.75 | 426.53 | 272.78 | 675.38 | 675.38 |
| API/reader/Site import review, 78,525 spaces | 6 | 712.91 | 1,155.91 | 443.00 | 1,441.97 | 1,441.97 |
| API/reader/inherited location preview | 3 | 42.44 | 135.63 | 93.19 | 1,200.45 | 1,200.45 |
| API/reader/physical requests advance pages | 60 | 58.95 | 1,346.45 | 1,287.50 | 2,402.25 | 2,484.23 |
| API/reader/physical requests extension absent | 3 | 18.39 | 108.00 | 89.61 | 148.57 | 148.57 |
| API/reader/physical requests extension number | 3 | 23.01 | 118.38 | 95.37 | 352.81 | 352.81 |
| API/reader/physical requests picklist absent | 3 | 25.78 | 125.73 | 99.95 | 144.74 | 144.74 |
| API/reader/physical requests picklist number | 3 | 30.05 | 144.09 | 114.04 | 162.36 | 162.36 |
| API/reader/physical requests picklist pages | 30 | 32.88 | 136.05 | 103.17 | 192.93 | 199.64 |
| API/reader/physical requests receiving places | 15 | 74.40 | 141.70 | 67.30 | 164.80 | 164.80 |
| API/reader/physical requests reshelve summary | 3 | 43.09 | 137.49 | 94.40 | 139.95 | 139.95 |
| API/reader/six-box placement preview | 3 | 73.02 | 193.97 | 120.95 | 379.71 | 379.71 |

The largest increase in the repeat was for advance booking pages.
Of the 60 requests, 34 exceeded one second. The first run had 18 such
samples. The previous delivery run had six. The captured plans apply
to the first page. They do not explain the later slow samples.
The cause of the timing differences remains unconfirmed. Keep both runs.

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
7.02 to 19.57. The median was 10.09. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 71.60 | 553.80 | 4,140.70 |
| Tab results | 684 | 138.95 | 713.50 | 2,706.40 |
| Audit history | 42 | 65.96 | 93.90 | 123.27 |
| Global Search page | 18 | 550.05 | 3,036.10 | 3,036.10 |
| Child aggregations | 339 | 159.00 | 233.50 | 408.90 |
| Contained records | 273 | 195.10 | 421.90 | 1,488.70 |
| Activity | 18 | 15.86 | 114.69 | 114.69 |
| All search samples | 1,566 | 145.80 | 517.90 | 4,140.70 |

The timing check failed. The following 4 samples exceeded three seconds.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| results | — | broad_combined | 1 | 1 | 3,952.60 |
| results | — | broad_combined | 1 | 2 | 4,140.70 |
| results | — | broad_combined | 1 | 3 | 3,189.40 |
| reader-global-ui-page | — | global_ui_first | 1 | 3 | 3,036.10 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

## Cleanup

The runner logs and `cleanup.log` confirm removal of 17 disposable
databases for the API, upgrade, browser and benchmark runs. The installer
tests used their own temporary databases and cleanup procedures.
The test suites did not use `demo6`.

## Local upgrade

Migration 166 preserved the six request items and four custody rows in
`demo6`. This includes two existing loans. All 22 previous physical request
notification versions stayed active. The upgrade added six active versions.
The working calendar uses Asia/Dubai, Monday through Thursday, from 08:00
to 15:00. Catalogue synchronization added 31 unpublished Arabic drafts.
It left all other translations unchanged. The local services reported
ready after the restart. See `deploy.log`.
