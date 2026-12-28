# Physical request notification worker, 28 December 2026

## Scope

Revision 1.54 applies to SPM-09, SPM-10 and MSG-018. The 28 notification
types keep the [grouping rules](../../specs/physical-records-and-space-management.md#grouped-physical-request-notifications).
One action for one request can include many aggregations. Each eligible
person receives one message of each applicable type. The queue keeps
the item references for permission checks, retries and the Inbox summary.

The [earlier space runs](physical-extension-decisions-2026-12-28.md#performance)
used different databases on the same server as the local application.
PostgreSQL ran out of shared memory for predicate locks. One transaction
was active for at least 227 seconds. The server held 17,408 read entries
for 772 virtual transactions. The lock wait timeout did not stop the
active query. The original server did not record its query plan.

PostgreSQL uses these entries to detect conflicts between serializable
transactions. A long transaction can keep entries for other transactions
after they commit. The server shares this memory across databases. In
the earlier replay, 300 unrelated commits left 302 read entries until
the slow lookup finished. The replay did not exhaust shared memory.

The investigation reproduced a slow plan after an empty queue grew to
89,033 pending rows. PostgreSQL scanned the notices for an earlier member
89,033 times and rejected 3,570,018,048 pairs. The previous query selected
up to five groups. A limit on the result did not limit this work. The
[updated worker](../../backend/services/api/physical_request_notifications.py)
selects one due notice. It uses the group key to lock and check all
members. It plans both queries on each call. It keeps serializable
isolation and uses the existing indexes. The lock memory settings did
not change.

## Regression coverage

| Requirement | Test | Expected result |
| --- | --- | --- |
| SPM-09 and SPM-10 | [All 28 types and return of 100 items](../../backend/services/api/tests/test_physical_notice_batches.py) | One receipt message covers 100 items. Two reshelving operations produce separate messages for 60 and 40 items. A repeat does not duplicate a message. |
| SPM-09 and SPM-10 | [Concurrent updates](../../backend/services/api/tests/test_physical_request_conflicts.py) | Each group has a separate transaction. The worker retries the failed transaction only. A user can acknowledge a delivery or report non-receipt. |
| SPM-10 and MSG-018 | [Busy or delayed member](../../backend/services/api/tests/test_physical_notice_worker.py) | A lock on a line or a notice, or a later attempt time, defers the complete group. Another request can proceed. |
| SPM-10 and MSG-018 | [Worker timeouts](../../backend/services/api/tests/test_physical_notice_worker.py) | Stop a statement at two seconds or the transaction at five seconds. Roll back the delivery and the queue updates. The next cycle delivers one copy. |
| SPM-09 and MSG-018 | [Simultaneous requests and a queue burst](../../backend/services/api/tests/test_physical_notice_worker.py) | Count the attempted submissions and retries separately. Verify that each eligible person gets one delivery for the permitted items in each request. Check the queue index before and after the statistics update. |

## Test conditions

The local host had eight Apple silicon cores, macOS 15.6.1 and PostgreSQL
18.4 without JIT. The [private server](../../tools/isolated_postgres.py)
used a local socket. Each run used a new database. The operating system
load varied. The tests do not establish a production distribution of
users, requests, processing times or notification recipients.

All 42 tests for requests, loans, notifications and conflicts passed
in the last run. The test runner reported two warnings. It removed
the disposable database and stopped the private server.

The large space fixture gives 110 contacts the Site manager role and
a second role to check paging through the approver list. This also
increases the audience for some notifications. The stress test keeps
this large audience separate from the small team test. A recipient
count does not measure the number of simultaneous users.

The [notification rules](../../database/schema.sql) use the people who
participate in the action and the applicable Site roles. For example,
the reminder to acknowledge a delivery goes to the recipient. The
return notice can also go to Site request managers and administrators
who can view the items. A larger Site team can increase the number
of messages even when only one person uses the application.

## Results for simultaneous requests

Four users signed in with separate accounts at one Site. Each user
submitted one request for two different aggregations in each of three
rounds. The worker started with one additional request in the queue.
It checked for work at the start of each round. The test measured
the API from the test client through the database. It excluded login.

| Run | First attempts | Created | Busy | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 12 | 12 | 0 | 110.25 | 321.84 | 321.84 |
| Second | 12 | 11 | 1 | 215.05 | 1262.72 | 1262.72 |
| Third | 12 | 12 | 0 | 127.51 | 302.61 | 302.61 |
| Fourth | 12 | 12 | 0 | 118.83 | 286.71 | 286.71 |

In the second run, one submission failed after four serialization
conflicts at commit. The API returned HTTP 409 with `request_busy`
after 498.36 ms. PostgreSQL did not report a shortage of shared memory.
This test did not establish which transaction caused the conflict.
The test now records a separate retry if the first submission fails
with this error. A separate test forced all four attempts to fail.
It verified rollback, a successful user retry and no duplicate message
when the user repeated the same command.

The one-minute load was 11.31 to 11.94 in the third run and 8.95
in the fourth run. Both runs had the same delivery results.
All 12 requests reached both eligible Site managers. Each manager got
one message per request for both items. The test verified 24 deliveries
for the 24 aggregations in the 12 requests. It counted the setup
request separately. No submission took more than three seconds.

In the third run, the test for an acknowledgement after worker delivery
expected one serialization failure. PostgreSQL accepted the change without
a retry. The test now compares the number of retries with the actual
database conflicts. It permits at most one conflict when the worker
commits first. It still checks the result, history, repeat command,
stale item response and duplicate notices.

## Results for a large queue

The test used one connection for 15 calls on an empty queue. It then
added 100 items for 111 people at nine scheduled times. This produced
99,900 item references in 999 groups. PostgreSQL used the pending notice
index before and after the statistics update. Each lookup returned one
row. Each phase also tested one complete group. Two different people
each got one message for 100 items.

| Run | Statistics | Lookups | Median (ms) | p95 (ms) | Maximum (ms) | One group (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Third | Before update | 10 | 0.654 | 1.860 | 1.860 | 136.452 |
| Third | After update | 10 | 0.581 | 12.317 | 12.317 | 33.847 |
| Fourth | Before update | 10 | 0.730 | 1.321 | 1.321 | 93.571 |
| Fourth | After update | 10 | 0.628 | 14.482 | 14.482 | 37.706 |

The separate replay used the earlier test data with 89,033 pending
references, 1,108 groups and 111 people. The times below cover selection
of one due notice. They exclude message delivery. In each overlap test,
another connection committed 300 transactions. PostgreSQL released all
the observed read locks after each test. The old and new queries select
different numbers of groups. These times do not measure a speed ratio.

| Statistics | Other commits | Lookups | Median (ms) | p95 (ms) | Maximum (ms) | Peak read entries observed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Before update | 0 | 20 | 0.639 | 0.796 | 1.047 | — |
| Before update | 300 | 122 | 0.580 | 0.690 | 7.693 | 10 |
| After update | 0 | 20 | 0.596 | 0.885 | 44.346 | — |
| After update | 300 | 71 | 0.631 | 0.816 | 7.749 | 9 |

## Space performance

The [space benchmark](../physical-space-release.md#space-performance-check-after-each-change)
used one foreground client and background workers. The client sent
one API call at a time. Each API database had 105 Sites, 100 rooms
per Site, 51,003 aggregations and 153,009 records. Chrome 159.0.8154.113
used a separate fixture with 78,524 spaces and 76,800 slots.

An earlier diagnostic with the old worker added monitoring. The host
load ranged from 28.68 to 215.28 with a median of 137.85. Of 4,647
API samples, one exceeded three seconds. The reader opened the Holdings
aggregations page at index 7, repeat index 2, in 3,110.03 ms.
The median was 23.92 ms and the p95 was 90.03 ms. See
`.runtime/extension-decisions/worker-probe/space-tree.json`.

The standard runs kept the baseline in
`.runtime/advanced-space-selector/spaces/summary.json`. The monitoring and
server conditions differed from the earlier diagnostic. Do not use
these runs to estimate a speed increase from the code change alone.

| Run | Check | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Above 3 s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| First | All API calls | 4,647 | 16.55 | 44.20 | 891.53 | 0 |
| First | Complete tab change | 54 | 56.50 | 139 | 277 | 0 |
| Second | All API calls | 4,647 | 15.94 | 41.83 | 1070.05 | 0 |
| Second | Complete tab change | 54 | 58.50 | 108 | 127 | 0 |

The first run failed the comparison for a user without access who
filtered grouped requests. The median increased from 19.12 to 78.90 ms.
The p95 and maximum were 288.05 ms for three samples. The one-minute
load ranged from 8.66 to 14.02 with a median of 10.59. In 1,744
observations the maximum read entry count was 210. At most six virtual
transactions held entries in a sample.

The second run passed all comparisons. The same filter had a median
of 14.78 ms. Its p95 and maximum were 15.21 ms for three samples.
The Site import review for 78,525 spaces took longer than the baseline.
The median increased from 709.92 to 825.82 ms. This increase was below
the 30 percent comparison threshold. The p95 and maximum were
1,070.05 ms for six samples. The one-minute load ranged from 8.06 to
36.34 with a median of 12.19. In 1,739 observations the maximum read
entry count was 230. At most seven virtual transactions held entries
in a sample.

Both runs completed without a shared memory error. The sampler checked
read entries at intervals of approximately 100 ms. It can miss short
peaks. The runner removed all six databases and stopped both private
servers. All ten tests of the benchmark rules passed locally.

## Local evidence

The reports are in `.runtime/notice-worker/` on the test host.

- `workers2.log`, `workers3.log`, `regression.log` and `verified.log`
  contain the four submission runs. The third and fourth runs kept
  the plans and timing samples in `run4/` and `run5/`.
- `replay.log` and `replayed/` contain the separate queue replay.
- `spaces/` and `spaces-repeat/` contain the comparisons in
  `summary.json`, the API measurements in `api/space-tree.json` and
  the lock samples in `api/waits-and-host-io.jsonl`.
