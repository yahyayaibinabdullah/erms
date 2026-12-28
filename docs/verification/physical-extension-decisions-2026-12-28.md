# Loan extension decisions, 28 December 2026

## Authority and workflow

The original check used the referral list and the approval grant for
later changes to the return deadline. A person outside the list could
manage the loan but could not decide its extension. Revision 1.53
separates the [two decisions](../../specs/physical-records-and-space-management.md#loan-extension-decisions).
The [staff guide](../physical-space-operations.md#find-an-extension-request)
gives the procedure for a pending proposal.

| Requirement | Check | Result |
| --- | --- | --- |
| SPM-09 and SPM-10 | [Referred loan](../../backend/services/api/tests/test_physical_notice_batches.py) | The named approver lost both decisions when the Site management grant ended. The preview and the command blocked access. A different manager outside the referral could reject one proposal and approve another. |
| SPM-10 | [Approval and custody](../../backend/services/api/tests/test_physical_loans.py) and [advance booking](../../backend/services/api/tests/test_physical_advance_booking.py) | The checks retained the self-approval exception and the allocation checks. The upgrade kept active custody. |
| MSG-011 | [Inbox and reading pane](../../backend/services/api/tests/test_physical_notice_batches.py) | The message required action only for a current proposal and an authorized reader. One decision left the other proposal open. A later proposal did not activate the old message. |
| SPM-09 and MSG-011 | [Interface](../../frontend/webui/interaction/tests/test_physical_extension.py) | The checks covered both languages, the proposed deadline, the current Site role and the link to the staff decision. |

## Installation and regression tests

The [release check](../../tools/check_physical_space_release.py) compared
a fresh installation with an upgrade from migration 134 through
[168](../../database/migrations/168_physical_extension_managers.sql).
The schema definitions matched. The check counted 2,214 statements
and 455 functions. Both databases were removed.

The first API run passed 52 tests. Two tests used earlier assumptions.
The notification test now uses a pending extension. The custody test
now applies the current loan guard. Both passed on repeat runs. All
54 different API tests passed across the runs. Two focused tests also
passed on the upgrade from 167. The interface runs covered 165 different
tests. The local evidence is in `.runtime/extension-decisions/`.

The [Chrome test](../../tools/webui_browser_spaces.py) passed in English
and Arabic. It checked the indicator in both queues, the staff filter,
the proposed deadline and the decision authority. The check included
dispatch, receipt, extension decisions and return. No API call in this
run took more than three seconds. The test database was removed.

The catalogue check covered 5,663 keys. The four new Arabic entries
are drafts. The terminology check covered 1,180 uses of 37 terms.
The previous translations and their source information stayed the same.

## Performance

The tests used an eight-core Apple silicon host with macOS 15.6.1,
PostgreSQL 18.4 and Chrome 159.0.8154.113. PostgreSQL did not have JIT
support. The page limit was three seconds. The space comparison used
`.runtime/advanced-space-selector/spaces/summary.json` as the reference.
Each run used a separate database for the API and each Chrome test.

### First space run

The API test failed during a handover preview. PostgreSQL reported
an error for the preview and for the notice worker. It ran out of
shared memory for predicate locks. The recorded one-minute load
ranged from 11.24 to 203.12 with a median of 138.41. The load data
do not establish the cause of the lock shortage.

The API test stopped before it wrote the complete sample file.
No API comparison is available for this run. The 54 Chrome tab
changes had a median of 70 ms, a p95 of 132 ms and a maximum of
167 ms. All three databases were removed. The evidence is in
`spaces/`, including `api/failure.json` and `pg-errors.txt`.

### Second space run

The same preview failed again. The one-minute load ranged from
6.34 to 27.47 with a median of 9.26. The server held 17,408 read
locks for 772 virtual transactions. The notice worker had an open
transaction for at least 227 seconds. It was selecting notice groups.
The test operator cancelled only that statement in the test database
after the preview failed. The API comparison was incomplete.
The 54 tab changes had a median of 70.5 ms, a p95 of 119 ms and a
maximum of 130 ms. The runner removed all three databases.
See `spaces-retry/`.

### Isolated space run

The next run used a separate temporary PostgreSQL server on the same
host. It used a private local socket. The server kept the same limit
of 64 predicate locks per transaction and 100 connections. The test
made no changes to the shared server. The one-minute load ranged from
7.32 to 10.35 with a median of 8.86. The isolated result does not
establish that the lock problem on the shared server is resolved.

One client used three repetitions. The API fixture contained 105 Sites,
51,003 aggregations and 153,009 records. The Chrome fixture included
a Site with 78,524 spaces and 76,800 slots. The filter measurements
are part of the API total. They cover all pending requests, a specific
item and status, no match and denied access. The test request had
100 items. See `spaces-private/api/space-tree.json` for the expected
results, plans and times.

| Check | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| All API calls | 4,647 | 16.25 | 37.95 | 738.88 | 0 |
| Extension filter | 12 | 22.60 | 36.20 | 36.20 | 0 |
| Complete tab change | 54 | 52.00 | 99.00 | 125.00 | 0 |

The comparison reported no regressions in 402 reference groups.
Four new filter groups had no previous measurements. The test removed
all three databases. See `spaces-private/summary.json`. The host load
and server isolation differed between trials. Do not use the results
to attribute a speed change to the code.

### Concurrent request diagnostic

The separate [advance booking check](../physical-space-release.md#advance-booking-performance)
used the same API fixture on a temporary server. One reader opened
20 pages of five items three times. Each load test added eight readers.
The first pair of tests used the statistics from before insertion.
The second pair used updated statistics. The one-minute load ranged
from 6.04 to 17.98 with a median of 7.55. No sample exceeded three
seconds. The runner removed the database. See `advance/space-tree.json`.

| Check | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API calls in this diagnostic | 4,827 | 16.15 | 47.98 | 783.63 |
| Extension filter | 12 | 25.15 | 101.53 | 101.53 |
| Request pages with earlier statistics | 60 | 36.76 | 49.48 | 89.30 |
| Earlier statistics with eight other readers | 60 | 92.10 | 163.83 | 254.13 |
| Request pages with updated statistics | 60 | 38.38 | 54.53 | 96.30 |
| Updated statistics with eight other readers | 60 | 84.43 | 127.20 | 261.95 |

### Search and access checks

The [search check](../../tools/check_search_performance.py) used a separate
temporary server. One client used the authorized and denied accounts.
The fixture had 51,003 aggregations, 153,009 records and 306,018 text
chunks. The test used three repetitions. The one-minute load ranged
from 7.71 to 16.61 with a median of 11.22. All 1,590 samples passed.
The median was 88.70 ms, the p95 was 417.20 ms and the maximum was
2,305.60 ms. No sample exceeded three seconds. The runner removed
the database. See `search/` for the criteria, expected and actual
results, plans, sample times and cleanup record.
