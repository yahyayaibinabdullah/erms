# Physical request notification events, 28 December 2026

## Scope

Revision 1.56 covers SPM-09 and SPM-10. Messaging revision 1.25 covers
MSG-011 and MSG-018. See the [grouping rules](../../specs/physical-records-and-space-management.md#grouped-physical-request-notifications)
and [release checks](../physical-space-release.md#notification-worker-checks).

[Migration 169](../../database/migrations/169_physical_notice_events.sql)
keeps earlier delivery IDs and pending groups. The new triggers store the
event, the affected lines and access facts with the action. The
[worker](../../backend/services/api/physical_request_notifications.py)
prepares the references after commit. A receipt for 100 items at one
Site creates one event and 100 item entries. It also records the access
facts for the possible recipients. With 111 eligible people, the worker
can create 11,100 references. Each person gets one message for the
100 items. The references support access checks and links.

## Regression checks

| Check | Result |
| --- | --- |
| [Event capture](../../backend/services/api/tests/test_physical_notice_events.py) | All 28 types used the queue. Three items per type produced 28 events and 84 entries. The test checked the exceptions for people who did the action. |
| Eligibility | A later Site role and a later item grant added no references. Revocation before delivery removed the affected item. |
| Recovery | A rollback left the work available. A locked item prevented early delivery. The complete group went out once after release. |
| Upgrade | The migration kept one sent reference and two pending references. The worker delivered the pending group once. |
| [Delivery](../../backend/services/api/tests/test_physical_notice_batches.py) | The test checked all 28 producers. A single receipt covered 100 items. Separate confirmations for 60 and 40 items produced separate messages. |
| [Worker](../../backend/services/api/tests/test_physical_notice_worker.py) | The worker recovered from statement and transaction time limits. The queue test checked the pending index for 99,900 references in 999 groups. |
| [Conflict recovery](../../backend/services/api/tests/test_physical_request_conflicts.py) | Acknowledgement and non-receipt checks passed with both orders of concurrent access. The retry test kept completed batches. |

## Measurement method

The [audience test](../../backend/services/api/tests/physical_notice_performance.py)
uses one API client. It records a single return of 100 items in each
trial. The role assignments change the number of eligible recipients.
They do not increase the number of simultaneous users. Each profile
runs three times per recipient count. The test checks all recipients,
all item IDs, the result of a repeated command and the Inbox summary.
It starts the worker after the receipt. Active worker times exclude the
delay before each scheduled cycle.

The selection call reads five rows and checks the full selection of
100 items. It does not save the receipt. The full receipt time includes
the command, database commit, timing probes and response. The test
measures event capture inside the command with transaction statistics
on the disposable server. The remaining command time excludes capture.
The worker times cover preparation and delivery separately. The
three-second target applies to selection, confirmation and Inbox
opening. A total for many worker transactions measures throughput.

## Notification measurements

All 21 trials passed on macOS 15.6.1 with eight Apple silicon cores
and PostgreSQL 18.4. JIT was unavailable. The one-minute host load
ranged from 9.84 to 14.23. The median load was 11.75. The earlier
[profile run](physical-notice-profiles-2026-12-28.md) had a median load
of 9.68. The runs used the same item and recipient counts. They ran
at different times. The current run also includes the new timing probes.
These results do not separate the effect of the code from host conditions.

Each entry shows the median and maximum in milliseconds. For each row
there are three trials. The p95 equals the maximum. The first table
shows the complete interactive calls and the active worker total.

| Profile | People | Load selection | Confirm receipt | Open Inbox message | Worker total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Representative | 1 | 23.66 / 25.83 | 300.53 / 329.65 | 32.87 / 34.66 | 15.68 / 20.55 |
| Representative | 3 | 25.90 / 26.50 | 280.63 / 284.40 | 19.44 / 46.77 | 31.78 / 32.59 |
| Representative | 5 | 23.28 / 27.90 | 294.67 / 298.86 | 22.19 / 69.65 | 48.77 / 52.54 |
| Large repository | 10 | 26.75 / 28.31 | 284.24 / 317.23 | 21.20 / 32.61 | 121.29 / 121.73 |
| Large repository | 15 | 24.68 / 46.53 | 280.34 / 394.13 | 20.64 / 22.22 | 181.87 / 191.04 |
| Large repository | 20 | 26.37 / 31.18 | 308.90 / 319.51 | 19.97 / 30.21 | 248.96 / 253.15 |
| Extreme stress | 111 | 27.07 / 27.85 | 284.98 / 307.37 | 33.32 / 118.43 | 2124.41 / 2264.56 |

The second table shows the parts of the command and worker.

| Profile | People | Other command work | Event capture | Preparation | Delivery |
| --- | ---: | ---: | ---: | ---: | ---: |
| Representative | 1 | 271.40 / 281.73 | 12.85 / 13.88 | 4.09 / 4.84 | 10.84 / 16.64 |
| Representative | 3 | 264.34 / 265.71 | 12.48 / 14.13 | 7.51 / 7.87 | 24.72 / 24.83 |
| Representative | 5 | 253.45 / 277.55 | 12.15 / 12.97 | 9.56 / 13.60 | 38.94 / 39.20 |
| Large repository | 10 | 266.07 / 296.42 | 13.62 / 15.69 | 20.32 / 21.70 | 101.42 / 101.80 |
| Large repository | 15 | 264.01 / 360.83 | 12.49 / 24.61 | 29.33 / 30.29 | 153.11 / 161.71 |
| Large repository | 20 | 275.12 / 297.38 | 12.76 / 16.85 | 38.32 / 43.66 | 212.46 / 214.83 |
| Extreme stress | 111 | 266.35 / 286.89 | 14.28 / 16.52 | 255.43 / 322.28 | 1869.07 / 1942.28 |

All 63 interactive calls met the three-second target. No trial lost
an item or sent a duplicate. The worker sent 495 messages and associated
49,500 item references with them. For 111 recipients, each run used
13 preparation batches and three delivery cycles of 50, 50 and 11 groups.
The earlier run processed an extra group for the person who did the action.

At 111 recipients, the three receipt times were 284.98, 280.46 and
307.37 ms. The earlier median was 3,437.57 ms. The new median was
284.98 ms. The time to prepare and deliver the larger audience remains
visible in the worker measurements. The caller does not wait for it.

Before the first trial, PostgreSQL recorded four worker lock timeouts
during fixture setup. The worker deferred the work. No lock timeout
occurred during the timed trials. The test runner recorded two client
deprecation warnings and removed the disposable database.

## Space measurements

All three complete runs used one client and three API repetitions. The
large Site had 78,524 spaces and 76,800 slots. The populated API
fixture had 105 Sites, 100 rooms per Site, 51,003 aggregations and
153,009 records. The selector had 110 contacts in each run. The
historical run kept 111 Site staff after the selector check. The
two representative runs kept two each. Each run used two separate Chrome sessions
in sequence with the fixed English test data.

The first attempt to produce the report for two staff failed. The
advance booking report included two new selection measurements that have
no booking estimates. The [report](../../tools/advance_booking_performance.py)
now selects only advance booking samples. The [regression test](../../tools/tests/test_check_space_performance.py)
includes the two other selections. The original attempt produced no API
report. Its 54 browser changes had a median of 58 ms, a p95 of 81 ms
and a maximum of 124 ms. All three disposable databases were removed.
The table uses complete runs only.

The historical command rejected the default reference because it used
Chrome 159.0.8154.108. The measured version was 159.0.8154.113.
The comparison used the same measurements with two earlier references
at that version. Both matched all profile fields. The existing comparison
function passed all 406 groups for each reference. The earlier references
are in `.runtime/notice-worker/spaces-repeat/` and
`.runtime/notice-profiles/historical/`. The original result and both
comparison files remain in `.runtime/deferred-notices/historical/`.
No threshold or reference changed.

| Site staff | Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Above 3 s |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 111 | API | 4,647 | 16.64 | 45.09 | 852.53 | 0 |
| 111 | Chrome tab change | 54 | 56.00 | 95.00 | 101.00 | 0 |
| 111 | Receive return selection | 3 | 36.33 | 40.33 | 40.33 | 0 |
| 111 | Reshelving selection | 3 | 37.33 | 38.16 | 38.16 | 0 |
| 2, first | API | 4,647 | 20.79 | 80.88 | 1,772.87 | 0 |
| 2, first | Chrome tab change | 54 | 57.50 | 94.00 | 106.00 | 0 |
| 2, first | Receive return selection | 3 | 56.90 | 57.25 | 57.25 | 0 |
| 2, first | Reshelving selection | 3 | 60.36 | 60.65 | 60.65 | 0 |
| 2, repeat | API | 4,647 | 31.15 | 86.71 | 1,672.94 | 0 |
| 2, repeat | Chrome tab change | 54 | 61.50 | 126.00 | 143.00 | 0 |
| 2, repeat | Receive return selection | 3 | 75.10 | 84.22 | 84.22 | 0 |
| 2, repeat | Reshelving selection | 3 | 77.02 | 84.47 | 84.47 | 0 |

The selection rows are part of the API totals. The longest call was
a Site import review. No interactive sample exceeded three seconds.
All result, access, ordering and paging checks passed.

### Two staff at the Site

The two-person test used the unchanged `analyzed-v3` reference in
`.runtime/notice-profiles/team-reference/summary.json`. The host, client,
browser version, database version, JIT availability and data profile
matched. The load varied between runs.

The first comparison after the reporting fix stopped at the user's
request during browser setup. Its API run completed. The 4,647 calls
had a median of 17.32 ms, a p95 of 42.61 ms and a maximum of 1,432.92 ms.
No call exceeded three seconds. The separate comparison of the 365 API
groups found one failure. The median for the non-receipt selection rose
from 37.76 to 121.76 ms. The p95 and maximum were 159.79 ms. No browser
measurements from that run enter the complete comparison.

The first complete comparison passed 398 of 406 groups. A repeat with
the same code and reference passed 390 of 406. Both passed all 41 browser
groups. Of the 365 API groups, eight failed in the first run and 16 in
the repeat. Three failed in both runs. Each failure exceeded the
[regression threshold](../physical-space-release.md#space-performance-check-after-each-change).
An increase in the median of at least 50 ms and at least 30 percent
fails this check. The three-second limit is a separate check.

The table lists all 21 groups that failed in one or both complete runs.
Each pair gives the median and the maximum in milliseconds. The p95
equals the maximum for these sample counts. **Bold** indicates a failed
comparison. Restricted users received the expected access decision.

| Operation | Calls per run | Reference median | First run | Repeat |
| --- | ---: | ---: | ---: | ---: |
| Assigned location in a list of 100 shelves, restricted user | 3 | 124.36 | 124.21 / 128.22 | **264.15 / 313.07** |
| Assigned location outside a room, restricted user | 3 | 106.60 | **164.93 / 188.04** | **178.52 / 178.54** |
| Exact current location, restricted user | 3 | 113.66 | 116.66 / 128.64 | **180.97 / 191.11** |
| Review, five items per page, restricted user | 3 | 26.68 | 65.13 / 85.21 | **111.46 / 146.13** |
| Loans due back, restricted user | 3 | 24.93 | **75.60 / 139.80** | 72.04 / 90.13 |
| Assigned location outside a room | 9 | 163.79 | 170.59 / 280.71 | **233.06 / 366.49** |
| Exact current location | 9 | 193.35 | 198.14 / 367.94 | **271.14 / 343.69** |
| Current location within a room | 9 | 175.80 | 160.14 / 526.13 | **272.60 / 639.66** |
| Packing preview | 3 | 62.22 | 66.20 / 133.79 | **121.20 / 137.30** |
| Site import review, 78,525 spaces | 6 | 1,025.86 | 1,193.66 / 1,772.87 | **1,509.77 / 1,672.94** |
| Completed inventory | 15 | 49.29 | **127.08 / 416.84** | 87.85 / 108.41 |
| Inherited location preview | 3 | 52.31 | 69.28 / 102.90 | **132.89 / 156.62** |
| Receiving place search with no match | 3 | 81.29 | **315.18 / 430.22** | 125.98 / 126.92 |
| Advance booking details | 3 | 31.96 | **115.09 / 129.42** | 67.47 / 72.61 |
| Approvers for a grouped request | 15 | 42.53 | 83.53 / 151.59 | **92.53 / 143.17** |
| Items in a grouped request | 6 | 67.95 | **128.18 / 235.03** | **234.69 / 627.81** |
| Review, ten items per page | 18 | 38.14 | 58.11 / 60.66 | **110.72 / 179.34** |
| Selection for a report of non-receipt | 3 | 37.76 | **115.98 / 138.23** | **94.33 / 169.37** |
| Receiving places | 15 | 78.55 | **195.97 / 329.62** | 126.09 / 186.50 |
| Summary for a repeat acknowledgement request | 3 | 24.25 | 46.96 / 53.38 | **75.25 / 88.64** |
| Placement preview for six boxes | 3 | 80.03 | 104.93 / 119.79 | **173.06 / 274.30** |

The restricted user's search for assigned locations outside a room,
the grouped request item list and the non-receipt selection failed in
both complete runs. Only the non-receipt selection also failed in the
interrupted run. Its median rose from 37.76 ms to 121.76 ms in the
interrupted run, 115.98 ms in the first complete run and 94.33 ms
in the repeat. This call loads the selection before the recipient
submits a report. Investigate this read separately from message delivery.

### Receive return selection

The first complete run took 57.25, 55.93 and 56.90 ms. The median was
15.39 ms above the 41.51 ms reference. The interrupted run had a median
of 44.52 ms. The repeat took 84.22, 72.05 and 75.10 ms.
None of these runs reproduced the earlier
[320.65 ms median](physical-notice-profiles-2026-12-28.md).
The previous report lacks the query and CPU times for those samples.
These tests cannot determine the cause of the earlier delay.

For the first complete run, the item membership query took a median of
18.01 ms. The item details query took 25.36 ms. The corresponding
database CPU times were 17.77 and 25.04 ms. Available memory was at
least 4.36 GB at the start of each call. No swap reads occurred during
these three calls. In the repeat, the median times for the same queries
were 21.06 and 30.64 ms. Database CPU times were 20.56 and 28.84 ms.
No swap reads occurred during the repeat selection calls. The runner
saved the plans for both queries after the measurements.

### Host and database observations

The load values are one-minute load averages. The last two columns
show observed peaks for predicate locks and the virtual transactions
that held them. The samples can miss short peaks.

| Run | Samples | Load range | Median load | Lock entries | Transactions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Historical, 111 staff | 1,493 | 8.36 to 11.19 | 9.76 | 281 | 6 |
| Interrupted, two staff | 1,397 | 6.47 to 9.53 | 7.92 | 97 | 5 |
| First complete run, two staff | 2,352 | 13.64 to 20.02 | 15.89 | 365 | 15 |
| Repeat, two staff | 2,679 | 9.94 to 17.35 | 12.97 | 142 | 7 |

The two-person reference had a median load of 10.67 and a range of
8.84 to 13.13. The first complete run exceeded that range. The repeat had
a lower median load and more failed comparisons.
The timings do not establish how much of the change came from host load.
No run reported shared memory exhaustion.

## Final verification

All 78 benchmark and canonical schema checks passed. All 10 worker and
physical destruction checks passed. These include the two outcomes for
a box that contains both affected and unaffected aggregations. The tests
checked the removal of pending item references after destruction.
The API test client gave two deprecation warnings.

Four users submitted three rounds of requests while the worker ran.
All 12 first attempts succeeded. The median was 153.15 ms. The p95
and maximum were 335.42 ms. No user retry was necessary.

The queue test used 99,900 references in 999 groups. It checked the
pending index before and after the statistics update. The time to
deliver one group was 142.73 ms before the update and 34.56 ms after it.
Each of these delivery times is a single sample.

| Queue selection | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Before the statistics update | 10 | 1.48 | 3.24 | 3.24 |
| After the statistics update | 10 | 1.27 | 18.85 | 18.85 |

The local evidence is under `.runtime/deferred-notices/`. The
`team-resumed/` and `team-recheck/` directories contain the complete
reports, plans, host measurements and browser results. The file
`verification-comparison.csv` lists all groups. The `team/` directory
keeps the interrupted run and `comparison-api-only.json`. See
`audiences/summary.json`, `unit-final.log` and `worker-final.log`
for the other results.

The resumed checks removed all seven disposable databases and stopped
three private PostgreSQL servers. The earlier interrupted run removed
its two databases. No test used demo6. The remote CI job did not run.
