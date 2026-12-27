# Physical requests and the shared calendar, 25 December 2026

Both recipient actions passed the database and browser checks. The
first space run failed the median comparison for 13 operations. The
repeat passed against the same baseline. All general search samples
passed. Three picklist print previews in the separate browser tests
took more than three seconds.

## Requirements and implementation

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-09 and SPM-10. Protect the recipient's action. | The [notice worker](../../backend/services/api/physical_request_notifications.py) skips locked request lines. It commits alarms, reviews and deliveries in separate batches of up to five. Each stage processes up to 50 entries per cycle. | The [conflict tests](../../backend/services/api/tests/test_physical_request_conflicts.py) exercise both orders of work and a serial run. They check batch boundaries and the 50-entry limit. |
| SPM-09, SPM-10 and SPM-13. Preserve one result per command and one event per item. | The [transaction handler](../../backend/services/api/physical_request_transactions.py) starts a fresh transaction with the [original actor and audit context](../../backend/services/api/database.py). The [recipient action](../../backend/services/api/physical_request_groups.py) checks the same input and item versions. | The tests cover both recipient actions, replay, actual version changes, access denial, rollback of both items and failure at the end of a transaction. The [form tests](../../frontend/webui/interaction/tests/test_physical_handover.py) verify the busy message, retained input and command identifier in English and Arabic. |
| SPM-10 and application configuration sections 5.1 and 5.8. Separate shared time settings from delivery intervals. | The [registry](../../backend/services/api/application_settings_registry.py) assigns the four calendar values to General. The [Settings page](../../frontend/webui/application_settings.py) links to General from Physical requests. | The [API](../../backend/services/api/tests/test_application_settings.py), [interaction](../../frontend/webui/interaction/tests/test_application_settings.py) and [browser tests](../../tools/webui_browser_spaces.py) check the saved values, failed and successful saves, retained drafts, direct links and the absence of extra Settings reads. |

## Concurrent actions

The worker could send a notice while a recipient response cleared pending
notices. PostgreSQL could cancel the recipient transaction with SQLSTATE
`40001`. The old error suggested that the request had changed.

For each of **Acknowledge receipt** and **Report non-receipt**, the test
uses two items and a separate database connection for the worker.

| Order | Observed result |
| --- | --- |
| Worker finishes before the command. | The command succeeds without a retry. |
| Worker commits after the command starts and before it locks the items. | The command succeeds after one automatic retry. |
| Recipient holds the item locks. | The worker skips both items. The command succeeds without a retry. A later cycle sends only notices that still apply. |

The six cases returned HTTP 200. Replay of the same command returned
the same result. Each item version increased once. The tests found one
command receipt and one action event for each item. A new command with
the old versions returned HTTP 412.

The test also forced a serialization failure and a deadlock at transaction
exit. In each case the four attempts used different transactions. The
delays were 25, 50 and 100 ms. No item change, non-receipt notice or
command receipt survived the four rollbacks. The API returned HTTP 409
with `request_busy`. The same input succeeded after the conflict ended.
A different user could not replay that command.

## Verification runs

- The first seven conflict checks passed in isolation. The first broad
  run passed 110 of 111 tests. One forced overlap returned HTTP 500.
  The test allowed the periodic worker and the controlled worker to run
  at the same time. The log did not identify the database error code.
  The test now controls when the real worker runs on its own connection.
  The complete repeat passed all 111 tests.
- After the change to skip busy items, 31 tests passed for requests,
  loans, receipt and concurrent actions. This run includes the nine
  current conflict tests. The counts overlap.
- All 361 WebUI, language and tool tests passed. The API policy
  inventory matched all 621 operations. The configuration check passed
  for 138 settings. The 37 API environment settings matched the template.
- The first Chrome run passed the English journey. The Arabic run
  stopped at the collapsed history control after dispatch. The browser
  sent no history request. The test now waits for the dialog to finish
  opening before it clicks. The history assertion stays in place.
- A second run read an element while Chrome removed the outgoing
  Settings tab. The check now waits for both calendar fields to leave
  the previous tab. The final run passed the complete English and
  Arabic workflows with the periodic worker active. The ten recipient
  calls returned HTTP 200. The median was 108.80 ms. The 95th
  percentile and maximum were 285.03 ms. Neither language had an
  HTTP 409 or 500 response. The test used a 2,100-second process
  timeout for the complete journey. The timing limits did not change.

## Local deployment and catalogue

The local stack restarted with the updated API, worker and WebUI.
The `demo6` database already had migration 166. No migration was necessary.
The saved calendar remains Monday through Thursday, 08:00 to 15:00 in
Asia/Dubai. The reminder is four working hours after staff confirmation.
The Site administrator alert is after one working day. The Records Manager
alert is after two working days. All seven values and versions stayed the
same. A calendar change does not move pending reminders.

The [English catalogue](../../frontend/webui/i18n/messages.en.json) and
[Arabic artifact](../../frontend/webui/i18n/messages.ar.generated.json)
have 5,651 active keys in the same order. The checks for references,
coverage, placeholders, terminology, provenance and hashes passed.

| Key | Change |
| --- | --- |
| `settings.general.calendar` | Added the heading in General. |
| `settings.physical_requests.edit_calendar` | Added the link to General. |
| `spaces.ui.request_busy` | Added the temporary conflict message. |
| `settings.field.working_days.description` | Changed the help for the shared calendar. |

The sync on `demo6` added three Arabic drafts and updated one generated
draft. The four drafts need review before publication. No key was removed.
No administrator export was promoted. Other translations stayed the same.

## Settings navigation and physical requests

Chrome 159.0.8154.113 passed the independent Settings and navigation
tests in English and Arabic. One client ran the tests. The tests checked
the time zone, controls and units at 1,440 pixels. They opened
the lists, checked the labels and focused each interval field. Switching
tabs did not require another Settings request. The fixture used UTC. The workflow also checked both tabs at a width of 390 pixels.
See `navigation/browser-results.json` and `navigation/requests.jsonl`.

The table shows API response times. It excludes drawing time. The first
row measures successful Settings reads in the separate navigation test.
The other rows include the physical request attempts in both languages.
These functional checks are separate from the space and search measurements.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Settings reads | 16 | 28.78 | 62.05 | 62.05 |
| Request groups | 157 | 25.99 | 106.99 | 339.90 |
| Item details | 22 | 43.58 | 91.80 | 113.62 |
| Group details | 201 | 53.82 | 125.88 | 256.26 |
| Group decision | 20 | 101.37 | 390.08 | 480.74 |
| Group handling | 67 | 88.50 | 440.07 | 1,059.94 |
| Recipient response | 16 | 95.35 | 285.03 | 285.03 |
| Delivery inspection | 18 | 30.77 | 63.98 | 63.98 |
| Picklist | 4 | 44.44 | 71.40 | 71.40 |
| Print preview | 4 | 7,071.54 | 12,862.72 | 12,862.72 |

The following functional calls exceeded three seconds.

- The `browser` call to `/api/v1/physical-requests/groups/3/picklist/print` took 7,938.40 ms (HTTP 200).
- The `browser-final` call to `/api/v1/physical-requests/groups/3/picklist/print` took 12,862.72 ms (HTTP 200).
- The `browser-final` call to `/api/v1/physical-requests/groups/13/picklist/print` took 6,204.68 ms (HTTP 200).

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

In run 1, the one-minute load ranged from 8.80 to 16.34 with a median of 12.23.
In run 2, the one-minute load ranged from 7.70 to 13.36 with a median of 9.31.

Times are in milliseconds. The inspection cases are subsets of the totals.
The sample count applies to each run.

| Operation | Count | First median | First p95 | First maximum | Repeat median | Repeat p95 | Repeat maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All space API requests | 4,461 | 24.77 | 79.74 | 1,852.90 | 19.93 | 46.41 | 1,558.01 |
| Chrome, complete tab changes | 54 | 63.00 | 90.00 | 110.00 | 63.50 | 95.00 | 97.00 |
| Confirm delivery | 132 | 49.66 | 85.96 | 383.63 | 27.26 | 35.40 | 42.75 |
| Confirm delivery · Summary | 3 | 71.40 | 75.93 | 75.93 | 26.48 | 29.32 | 29.32 |
| Confirm delivery · All item pages | 60 | 58.36 | 136.05 | 383.63 | 29.66 | 36.32 | 42.75 |
| Confirm delivery · Common title in reverse order | 60 | 45.33 | 52.34 | 55.05 | 25.76 | 31.88 | 37.88 |
| Confirm delivery · One item number | 3 | 33.99 | 34.94 | 34.94 | 29.88 | 29.89 | 29.89 |
| Confirm delivery · No matches | 3 | 31.35 | 34.90 | 34.90 | 25.34 | 28.13 | 28.13 |
| Confirm delivery · Denied access | 3 | 22.76 | 24.14 | 24.14 | 18.86 | 22.73 | 22.73 |
| Acknowledge receipt | 135 | 25.21 | 37.32 | 138.53 | 29.54 | 41.30 | 52.07 |
| Acknowledge receipt · Initial selection | 3 | 90.47 | 138.53 | 138.53 | 43.91 | 45.25 | 45.25 |
| Acknowledge receipt · Summary | 3 | 34.14 | 34.21 | 34.21 | 24.09 | 26.37 | 26.37 |
| Acknowledge receipt · All item pages | 60 | 27.24 | 37.32 | 47.27 | 30.08 | 40.93 | 52.07 |
| Acknowledge receipt · Common title in reverse order | 60 | 24.15 | 28.81 | 34.26 | 29.36 | 37.43 | 47.48 |
| Acknowledge receipt · One item number | 3 | 21.54 | 24.70 | 24.70 | 22.20 | 26.65 | 26.65 |
| Acknowledge receipt · No matches | 3 | 22.08 | 23.19 | 23.19 | 19.66 | 22.60 | 22.60 |
| Acknowledge receipt · Denied access | 3 | 15.03 | 17.11 | 17.11 | 19.25 | 20.08 | 20.08 |
| Report non-receipt | 135 | 24.84 | 34.20 | 123.10 | 26.87 | 41.23 | 80.93 |
| Report non-receipt · Initial selection | 3 | 66.01 | 75.18 | 75.18 | 57.53 | 72.37 | 72.37 |
| Report non-receipt · Summary | 3 | 23.34 | 24.07 | 24.07 | 23.43 | 28.12 | 28.12 |
| Report non-receipt · All item pages | 60 | 26.77 | 34.18 | 41.59 | 25.55 | 36.50 | 80.93 |
| Report non-receipt · Common title in reverse order | 60 | 23.40 | 26.72 | 27.83 | 28.56 | 32.73 | 46.79 |
| Report non-receipt · One item number | 3 | 29.34 | 123.10 | 123.10 | 24.88 | 27.28 | 27.28 |
| Report non-receipt · No matches | 3 | 18.16 | 20.31 | 20.31 | 22.51 | 26.54 | 26.54 |
| Report non-receipt · Denied access | 3 | 15.10 | 15.30 | 15.30 | 15.85 | 16.82 | 16.82 |
| Request acknowledgement again | 135 | 25.40 | 33.42 | 47.51 | 26.45 | 36.72 | 73.78 |
| Request acknowledgement again · Initial selection | 3 | 45.92 | 47.51 | 47.51 | 68.77 | 73.78 | 73.78 |
| Request acknowledgement again · Summary | 3 | 25.00 | 28.56 | 28.56 | 27.31 | 28.16 | 28.16 |
| Request acknowledgement again · All item pages | 60 | 24.64 | 28.00 | 34.73 | 26.35 | 30.39 | 42.05 |
| Request acknowledgement again · Common title in reverse order | 60 | 27.92 | 33.38 | 34.54 | 25.87 | 31.91 | 60.35 |
| Request acknowledgement again · One item number | 3 | 22.19 | 25.20 | 25.20 | 29.38 | 36.72 | 36.72 |
| Request acknowledgement again · No matches | 3 | 21.15 | 23.77 | 23.77 | 29.67 | 29.73 | 29.73 |
| Request acknowledgement again · Denied access | 3 | 15.86 | 17.11 | 17.11 | 22.17 | 24.16 | 24.16 |
| Arrange redelivery or recovery | 132 | 24.36 | 28.28 | 34.76 | 25.63 | 32.01 | 40.09 |
| Arrange redelivery or recovery · Summary | 3 | 22.29 | 25.94 | 25.94 | 31.65 | 31.66 | 31.66 |
| Arrange redelivery or recovery · All item pages | 60 | 23.91 | 26.85 | 29.33 | 27.72 | 32.51 | 40.09 |
| Arrange redelivery or recovery · Common title in reverse order | 60 | 25.15 | 28.35 | 34.76 | 24.14 | 30.96 | 35.86 |
| Arrange redelivery or recovery · One item number | 3 | 24.67 | 24.89 | 24.89 | 25.64 | 25.91 | 25.91 |
| Arrange redelivery or recovery · No matches | 3 | 23.05 | 23.10 | 23.10 | 21.86 | 22.10 | 22.10 |
| Arrange redelivery or recovery · Denied access | 3 | 16.24 | 17.10 | 17.10 | 14.28 | 15.40 | 15.40 |
| Advance booking | 75 | 51.02 | 1,212.84 | 1,309.06 | 59.64 | 1,390.29 | 1,558.01 |
| Advance booking · All item pages | 60 | 54.33 | 1,212.84 | 1,309.06 | 61.01 | 1,390.29 | 1,558.01 |
| Advance booking · Denied access | 3 | 26.64 | 27.83 | 27.83 | 25.78 | 30.68 | 30.68 |
| Grouped requests | 129 | 78.85 | 124.69 | 308.67 | 37.85 | 63.79 | 130.73 |
| Picklists | 39 | 83.48 | 108.63 | 117.72 | 33.83 | 43.46 | 47.93 |
| Approve extension | 141 | 27.51 | 41.34 | 58.49 | 25.37 | 32.16 | 44.88 |
| Approve extension · Summary | 3 | 38.39 | 38.52 | 38.52 | 26.41 | 30.81 | 30.81 |
| Approve extension · All item pages | 60 | 31.43 | 43.02 | 58.49 | 26.73 | 35.49 | 42.95 |
| Approve extension · Common title in reverse order | 60 | 25.58 | 30.01 | 35.25 | 24.62 | 30.61 | 44.88 |
| Approve extension · One deadline | 9 | 24.41 | 27.77 | 27.77 | 24.91 | 41.55 | 41.55 |
| Approve extension · One item number | 3 | 27.46 | 28.59 | 28.59 | 22.62 | 25.22 | 25.22 |
| Approve extension · No matches | 3 | 24.39 | 24.76 | 24.76 | 21.81 | 22.09 | 22.09 |
| Approve extension · Denied access | 3 | 6.51 | 8.48 | 8.48 | 4.63 | 5.59 | 5.59 |
| Request return | 141 | 23.96 | 30.14 | 36.77 | 30.01 | 41.55 | 155.58 |
| Request return · Summary | 3 | 26.55 | 31.87 | 31.87 | 38.43 | 82.58 | 82.58 |
| Request return · All item pages | 60 | 21.96 | 31.31 | 36.77 | 30.56 | 43.05 | 45.31 |
| Request return · Common title in reverse order | 60 | 24.50 | 28.05 | 31.43 | 28.53 | 39.87 | 155.58 |
| Request return · One deadline | 9 | 25.16 | 26.71 | 26.71 | 30.17 | 36.48 | 36.48 |
| Request return · One item number | 3 | 27.11 | 31.63 | 31.63 | 30.70 | 34.94 | 34.94 |
| Request return · No matches | 3 | 20.99 | 22.13 | 22.13 | 29.06 | 31.87 | 31.87 |
| Request return · Denied access | 3 | 4.57 | 5.52 | 5.52 | 10.61 | 10.79 | 10.79 |
| Reject extension | 141 | 26.93 | 39.66 | 58.38 | 24.81 | 31.98 | 34.50 |
| Reject extension · Summary | 3 | 33.19 | 35.03 | 35.03 | 25.56 | 28.57 | 28.57 |
| Reject extension · All item pages | 60 | 32.89 | 40.17 | 48.56 | 23.50 | 29.36 | 34.50 |
| Reject extension · Common title in reverse order | 60 | 25.28 | 29.65 | 33.97 | 26.29 | 32.87 | 33.36 |
| Reject extension · One deadline | 9 | 24.30 | 58.38 | 58.38 | 24.60 | 27.06 | 27.06 |
| Reject extension · One item number | 3 | 26.89 | 27.46 | 27.46 | 22.43 | 24.66 | 24.66 |
| Reject extension · No matches | 3 | 27.18 | 27.43 | 27.43 | 20.15 | 22.83 | 22.83 |
| Reject extension · Denied access | 3 | 21.85 | 22.07 | 22.07 | 4.86 | 6.07 | 6.07 |
| Receive return | 132 | 28.11 | 31.31 | 39.52 | 29.63 | 40.33 | 43.64 |
| Receive return · Initial selection | 3 | 38.32 | 39.52 | 39.52 | 39.96 | 42.66 | 42.66 |
| Receive return · All item pages | 60 | 29.14 | 31.31 | 32.78 | 30.78 | 40.33 | 41.97 |
| Receive return · Common title in reverse order | 60 | 26.88 | 30.26 | 30.51 | 26.32 | 36.07 | 43.64 |
| Receive return · One item number | 3 | 24.31 | 29.47 | 29.47 | 30.40 | 30.43 | 30.43 |
| Receive return · No matches | 3 | 20.44 | 24.34 | 24.34 | 21.31 | 22.82 | 22.82 |
| Receive return · Denied access | 3 | 16.68 | 21.08 | 21.08 | 15.34 | 16.34 | 16.34 |
| Confirm reshelving | 132 | 35.30 | 43.56 | 50.07 | 41.53 | 50.77 | 65.15 |
| Confirm reshelving · Initial selection | 3 | 41.30 | 50.07 | 50.07 | 53.87 | 57.08 | 57.08 |
| Confirm reshelving · Summary | 3 | 34.11 | 38.43 | 38.43 | 36.74 | 40.60 | 40.60 |
| Confirm reshelving · Common title in reverse order | 30 | 39.92 | 44.92 | 45.42 | 40.10 | 50.77 | 54.06 |
| Confirm reshelving · First home | 30 | 36.69 | 41.94 | 43.13 | 43.73 | 49.71 | 65.15 |
| Confirm reshelving · Second home | 30 | 33.07 | 37.49 | 41.50 | 45.18 | 52.01 | 54.66 |
| Confirm reshelving · One item number | 30 | 32.71 | 37.93 | 40.65 | 37.12 | 41.64 | 41.89 |
| Confirm reshelving · No matches | 3 | 36.43 | 40.02 | 40.02 | 35.59 | 45.22 | 45.22 |
| Confirm reshelving · Denied access | 3 | 18.66 | 21.82 | 21.82 | 21.01 | 21.88 | 21.88 |

### Comparison with the retained references

The test flags a median increase of at least 50 ms and at least 30%.
The original [18 December reference](space-three-reference-2026-12-18.json)
used a different Chrome version. Only the matching API groups apply.
The other references used the same browser and test profile.
Both runs used the last passing delivery location baseline in
`.runtime/physical-delivery-location-20261224/repeat/summary.json`.
The additional comparisons are for information. The equivalent reference
is in `.runtime/space-performance/reasons-164-reference/`. The earlier
and previous references are in `.runtime/physical-request-settings-20261224/`
under `spaces/` and `repeat/`, respectively. Each row identifies a
regression against the specified reference.

#### Run 1

Every sample was within three seconds.

The passing reference had 359 matching groups and 13 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/denied/physical requests loans due back | 3 | 22.80 | 76.11 | 53.31 | 76.69 | 76.69 |
| API/reader/Packing preview | 3 | 189.42 | 451.45 | 262.03 | 526.34 | 526.34 |
| API/reader/Packing save | 3 | 153.75 | 399.75 | 246.00 | 455.14 | 455.14 |
| API/reader/Site import review, 78,525 spaces | 6 | 712.91 | 1,676.95 | 964.04 | 1,852.90 | 1,852.90 |
| API/reader/history | 15 | 50.08 | 101.22 | 51.14 | 162.07 | 162.07 |
| API/reader/inherited location preview | 3 | 42.44 | 100.17 | 57.73 | 946.44 | 946.44 |
| API/reader/physical requests absent receiving place | 3 | 72.64 | 185.11 | 112.47 | 191.98 | 191.98 |
| API/reader/physical requests groups items | 6 | 80.21 | 182.81 | 102.60 | 308.67 | 308.67 |
| API/reader/physical requests picklist number | 3 | 30.05 | 87.13 | 57.08 | 89.70 | 89.70 |
| API/reader/physical requests picklist pages | 30 | 32.88 | 86.71 | 53.83 | 108.63 | 117.72 |
| API/reader/physical requests receiving places | 15 | 74.40 | 182.67 | 108.27 | 215.54 | 215.54 |
| API/reader/recommend 40 boxes with 56 members | 3 | 333.11 | 562.10 | 228.99 | 636.54 | 636.54 |
| API/reader/six-box placement preview | 3 | 73.02 | 179.79 | 106.77 | 181.04 | 181.04 |

The original reference had 205 matching groups and 8 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/denied/physical requests loans due back | 3 | 25.89 | 76.11 | 50.22 | 76.69 | 76.69 |
| API/reader/Site import review, 78,525 spaces | 6 | 740.36 | 1,676.95 | 936.59 | 1,852.90 | 1,852.90 |
| API/reader/history | 15 | 49.69 | 101.22 | 51.53 | 162.07 | 162.07 |
| API/reader/physical requests absent receiving place | 3 | 68.68 | 185.11 | 116.43 | 191.98 | 191.98 |
| API/reader/physical requests receiving places | 15 | 72.21 | 182.67 | 110.46 | 215.54 | 215.54 |
| API/reader/placed boxes | 9 | 23.95 | 74.46 | 50.51 | 153.67 | 153.67 |
| API/reader/recommend 40 boxes with 56 members | 3 | 312.15 | 562.10 | 249.95 | 636.54 | 636.54 |
| API/reader/six-box placement preview | 3 | 78.20 | 179.79 | 101.59 | 181.04 | 181.04 |

The equivalent reference had 353 matching groups and 11 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Packing preview | 3 | 195.32 | 451.45 | 256.13 | 526.34 | 526.34 |
| API/reader/Packing save | 3 | 178.52 | 399.75 | 221.23 | 455.14 | 455.14 |
| API/reader/Site import review, 78,525 spaces | 6 | 720.38 | 1,676.95 | 956.57 | 1,852.90 | 1,852.90 |
| API/reader/physical requests absent receiving place | 3 | 73.85 | 185.11 | 111.26 | 191.98 | 191.98 |
| API/reader/physical requests groups items | 6 | 76.47 | 182.81 | 106.34 | 308.67 | 308.67 |
| API/reader/physical requests groups review five | 36 | 35.44 | 86.49 | 51.05 | 261.85 | 301.64 |
| API/reader/physical requests groups review ten | 18 | 40.97 | 94.59 | 53.62 | 121.96 | 121.96 |
| API/reader/physical requests picklist number | 3 | 29.82 | 87.13 | 57.31 | 89.70 | 89.70 |
| API/reader/physical requests receiving places | 15 | 75.57 | 182.67 | 107.10 | 215.54 | 215.54 |
| API/reader/recommend 40 boxes with 56 members | 3 | 296.07 | 562.10 | 266.03 | 636.54 | 636.54 |
| API/reader/six-box placement preview | 3 | 90.89 | 179.79 | 88.90 | 181.04 | 181.04 |

The earlier reference had 386 matching groups and 7 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Packing preview | 3 | 228.64 | 451.45 | 222.81 | 526.34 | 526.34 |
| API/reader/Packing save | 3 | 280.27 | 399.75 | 119.48 | 455.14 | 455.14 |
| API/reader/Site import review, 78,525 spaces | 6 | 1,112.27 | 1,676.95 | 564.68 | 1,852.90 | 1,852.90 |
| API/reader/physical requests groups items | 6 | 109.85 | 182.81 | 72.96 | 308.67 | 308.67 |
| API/reader/physical requests receiving places | 15 | 102.29 | 182.67 | 80.38 | 215.54 | 215.54 |
| API/reader/recommend 40 boxes with 56 members | 3 | 403.33 | 562.10 | 158.77 | 636.54 | 636.54 |
| API/reader/six-box placement preview | 3 | 117.57 | 179.79 | 62.22 | 181.04 | 181.04 |

The previous reference had 386 matching groups and 15 flagged increases.

| Operation | Samples | Earlier median | Current median | Increase | Current p95 | Current maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/denied/physical requests loans due back | 3 | 25.99 | 76.11 | 50.12 | 76.69 | 76.69 |
| API/reader/Packing preview | 3 | 183.80 | 451.45 | 267.65 | 526.34 | 526.34 |
| API/reader/Packing save | 3 | 187.62 | 399.75 | 212.13 | 455.14 | 455.14 |
| API/reader/Site import review, 78,525 spaces | 6 | 696.46 | 1,676.95 | 980.49 | 1,852.90 | 1,852.90 |
| API/reader/history | 15 | 49.52 | 101.22 | 51.70 | 162.07 | 162.07 |
| API/reader/inherited location preview | 3 | 41.48 | 100.17 | 58.69 | 946.44 | 946.44 |
| API/reader/physical requests absent receiving place | 3 | 82.25 | 185.11 | 102.86 | 191.98 | 191.98 |
| API/reader/physical requests groups items | 6 | 71.39 | 182.81 | 111.42 | 308.67 | 308.67 |
| API/reader/physical requests groups review five | 36 | 35.66 | 86.49 | 50.83 | 261.85 | 301.64 |
| API/reader/physical requests groups review ten | 18 | 40.13 | 94.59 | 54.46 | 121.96 | 121.96 |
| API/reader/physical requests picklist number | 3 | 30.13 | 87.13 | 57.00 | 89.70 | 89.70 |
| API/reader/physical requests picklist pages | 30 | 35.24 | 86.71 | 51.47 | 108.63 | 117.72 |
| API/reader/physical requests receiving places | 15 | 75.70 | 182.67 | 106.97 | 215.54 | 215.54 |
| API/reader/recommend 40 boxes with 56 members | 3 | 337.57 | 562.10 | 224.53 | 636.54 | 636.54 |
| API/reader/six-box placement preview | 3 | 75.79 | 179.79 | 104.00 | 181.04 | 181.04 |

#### Run 2

Every sample was within three seconds.

The passing reference had 359 matching groups and 0 flagged increases.

The original reference had 205 matching groups and 0 flagged increases.

The equivalent reference had 353 matching groups and 0 flagged increases.

The earlier reference had 386 matching groups and 0 flagged increases.

The previous reference had 386 matching groups and 0 flagged increases.

The cause of the timing differences remains unconfirmed. Keep both runs.

The local reports are in `.runtime/physical-request-recovery-20261225/`.

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
9.09 to 31.98. The median was 13.59. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 46.75 | 464.50 | 2,273.60 |
| Tab results | 684 | 108.15 | 505.40 | 1,873.10 |
| Audit history | 42 | 58.59 | 76.73 | 158.73 |
| Global Search page | 18 | 380.80 | 2,006.40 | 2,006.40 |
| Child aggregations | 339 | 112.10 | 143.00 | 159.70 |
| Contained records | 273 | 86.70 | 143.00 | 149.90 |
| Activity | 18 | 10.95 | 105.88 | 105.88 |
| All search samples | 1,566 | 98.45 | 362.40 | 2,273.60 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

## Cleanup

The runner logs and `cleanup.log` confirm removal of all 15 disposable
databases for the API, browser and benchmark runs. The test suites used
no persistent databases.
