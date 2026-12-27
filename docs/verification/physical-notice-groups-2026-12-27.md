# Physical request notifications, 27 December 2026

## Scope

[SPM-09 and SPM-10](../../specs/physical-records-and-space-management.md#grouped-physical-request-notifications)
specify the recipients, the contents of the message and the time of delivery.
[MSG-018 and MSG-019](../../specs/notifications-and-messaging.md#msg-018--production-of-system-notifications)
specify the message service and its configuration. The
[delivery worker](../../backend/services/api/physical_request_notifications.py)
uses the same 28 types, recipient rules and template fields. The
[Inbox](../../frontend/webui/physical_referral.py) shows current details
only to the original recipient with access to the items.

## Verification

The [notification tests](../../backend/services/api/tests/test_physical_notice_batches.py)
check the delivery records and read the messages through the API.

| Requirement | Method and result |
| --- | --- |
| SPM-09, SPM-10, MSG-018, all types | The test put three items in the queue for each of the 28 types. It added a second overdue date. The worker made 29 deliveries. Each delivery had three items. A second run made no deliveries. |
| SPM-10, return | The test used the API to receive 100 items together. It confirmed reshelving in two actions for 60 and 40 items. The recipient got one receipt message and two reshelving messages. History had 100 reshelving events. |
| SPM-10, reminders | The worker processed 100 reminders for the same time in sets of 5, 45 and 50. It sent one message after the last set. |
| SPM-09, recipients | The tests checked that a routine action did not send a copy to the person who did it. The recipient still got a required acknowledgement when the recipient also confirmed delivery. |
| SPM-09, access | The tests removed access before delivery and after delivery. The summary excluded restricted dates and items. It used the next permitted item when the first item was no longer available. It removed the link after loss of all access. |
| MSG-018, MSG-019, retry | One locked item delayed the group. The disabled type kept its pending items. Activation and retry made one delivery. A repeat did not make a second delivery. |
| Upgrade | [Migration 167](../../database/migrations/167_physical_notification_batches.sql) kept the link to one earlier delivery. The worker combined two pending items from the same action. |

The API runs passed 41 distinct checks for requests, decisions, conflicts,
receipt, loans and notifications. Two database release checks passed.
The schema after upgrade through 167 matched the schema for a new database.
All 62 [request interface checks](../../frontend/webui/interaction/tests/test_physical_request_groups.py)
and 44 benchmark and terminology checks passed. The two catalogues had
5,656 active keys. The four new Arabic entries are drafts.

The evidence directory is `.runtime/request-notices-20261227/`.
See `batches.log`, `contract.log`, `loans.log`, `release/`, `ui-final.log`
and `tool-tests.log`. Earlier test setup checks found an incorrect expected
type count and an incorrect asynchronous test setting. The final runs used
the full set of 28 types and the WebUI asynchronous test settings.

The [Chrome checks](../../tools/webui_browser_spaces.py) used two accounts.
In English and Arabic, the recipient opened a referral for one item and
a request for three items. Each link opened the correct view. **Back to
Inbox** returned to the message. Both languages passed the request,
approval, dispatch and return checks. The first Arabic run tried to read
a row that the page had replaced during approval. The test now waits
for the current value in the new row. See `browser/` for the first run
and `browser-retry/` for the full repeat. Both test databases were removed.

## Notification timings

The two functional runs used one request with 100 items. Other functional
tests ran on this host during part of the measurements. These observations
do not measure simultaneous users or the delay until the next worker cycle.
The table gives the time in milliseconds for each call.

| Operation | First run | Second run |
| --- | ---: | ---: |
| Process pending notices after receipt and reshelving | 569.51 | 603.81 |
| Read the Inbox message for 100 items | 110.89 | 50.40 |
| Read the Inbox message for 60 items | 23.00 | 31.65 |
| Read the Inbox message for 40 items | 19.50 | 28.58 |

## SPM-13 space performance

The [space benchmark](../../tools/check_space_performance.py) ran on an
eight-core Mac with macOS 15.6.1, Chrome 159.0.8154.113 and PostgreSQL 18.4.
This build has no LLVM JIT. There was no JIT compilation time. One client
made three repetitions. No other test suite ran at the same time.
The API database had 105 Sites, 51,003 aggregations and 153,009 records.
Two browser runs used the Site with 78,524 spaces and 76,800 slots.

The [reference run](physical-request-pages-2026-12-27.md) used the same
test profile and software versions. Median one-minute host load during
the API test was 12.25 (range 8.97 to 22.92). The reference median was
9.39. The measurements do not establish the cause of a difference.
All times in the tables are in milliseconds.

| Operation | Calls | Median | p95 | Maximum | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Space API | 4,461 | 21.78 | 51.20 | 1,047.33 | 0 |
| Advance booking, all pages | 60 | 50.64 | 80.06 | 140.34 | 0 |
| Advance booking, first page | 3 | 138.33 | 140.34 | 140.34 | 0 |
| Advance booking, pages 2 to 20 | 57 | 50.00 | 73.73 | 80.06 | 0 |
| Browser tab completion | 54 | 68.50 | 106.00 | 117.00 | 0 |

The comparison failed for three of 386 groups. The median for each
increased by at least 50 ms and at least 30 percent. No sample exceeded
three seconds. The runner removed all three databases. See
`spaces/summary.json` for all comparisons and `spaces/api/` for the
measurements and execution plans. The baseline remains at
`.runtime/advance-fix-20261227/spaces/summary.json`.

| Operation | Calls | Reference median | Median | Increase | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Packing preview | 3 | 223.46 | 292.54 | 69.08 | 381.96 | 381.96 |
| Packing save | 3 | 179.95 | 240.51 | 60.56 | 303.96 | 303.96 |
| Select items for receipt acknowledgement | 3 | 29.38 | 97.50 | 68.12 | 114.52 | 114.52 |

### Repeat with the same reference

The second run used the same profile and the same reference. No other
test suite ran with this repeat. The median host load was 8.07 (range
6.91 to 9.48). All calls met the three-second limit. The comparison
failed for three of 386 groups. Only packing preview exceeded the
regression threshold in both runs. The runner removed all three
databases. See `spaces-repeat/summary.json`.

| Operation | Calls | Median | p95 | Maximum | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Space API | 4,461 | 23.56 | 56.08 | 1,089.65 | 0 |
| Advance booking, all pages | 60 | 61.80 | 80.79 | 152.66 | 0 |
| Advance booking, first page | 3 | 135.33 | 152.66 | 152.66 | 0 |
| Advance booking, pages 2 to 20 | 57 | 61.04 | 76.12 | 80.79 | 0 |
| Browser tab completion | 54 | 63.50 | 118.00 | 218.00 | 0 |

| Operation | Calls | Reference median | Median | Increase | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Packing preview | 3 | 223.46 | 303.08 | 79.62 | 316.34 | 316.34 |
| Site import review, 78,525 spaces | 6 | 737.80 | 1,005.78 | 267.98 | 1,089.65 | 1,089.65 |
| Summary for a new acknowledgement request | 3 | 23.13 | 79.57 | 56.44 | 96.32 | 96.32 |

The median for packing save was 188.14 ms. The median for the receipt
selection was 52.84 ms. Both were below the regression threshold on
the repeat. The first run and its failures remain in the record.

## General search

The [general search benchmark](../../tools/check_search_performance.py)
ran separately on the same host. The database had 51,003 aggregations,
153,009 records and 306,018 text chunks. One client made three repetitions
after a 60-second pause. Median one-minute host load was 9.24 (range
7.07 to 13.94). Result and access checks passed. Six responses exceeded
the time limit. The timing check failed. The runner removed the database.

| Operation | Calls | Median | p95 | Maximum | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Global search | 192 | 91.90 | 918.60 | 7,898.90 | 5 |
| Global search page sizes | 18 | 469.15 | 3,304.60 | 3,304.60 | 1 |
| Saved results and filters | 684 | 137.45 | 734.60 | 2,600.00 | 0 |
| Audit trail | 42 | 75.92 | 98.35 | 110.16 | 0 |
| Contained records | 273 | 114.80 | 201.30 | 232.00 | 0 |
| Child aggregations | 339 | 145.70 | 209.80 | 274.30 | 0 |
| Aggregation activity | 18 | 14.18 | 123.56 | 123.56 | 0 |
| All calls | 1,566 | 129.35 | 471.60 | 7,898.90 | 6 |

Each failure occurred on the first page for a reader with access.
The repeat column uses the zero-based index from `search/results.json`.
The page size check did not measure ranking separately.

| Case | Repeat | Total (ms) | Ranking (ms) |
| --- | ---: | ---: | ---: |
| Combined search, 204,012 matches | 0 | 7,898.90 | 7,629.00 |
| Combined search, 204,012 matches | 1 | 7,468.70 | 7,283.50 |
| Combined search, 204,012 matches | 2 | 7,078.10 | 6,839.50 |
| Content search, 153,009 matches | 0 | 3,142.40 | 3,061.20 |
| Content search, 153,009 matches | 2 | 3,033.40 | 2,957.40 |
| Global search, 10 results | 1 | 3,304.60 | — |

The `search/` directory retains the filters, expected counts, ranked
IDs, scores, timings, execution plans and database cleanup record.
Keep these results for a separate search investigation.
