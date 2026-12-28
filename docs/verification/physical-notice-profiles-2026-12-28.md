# Physical request notification audiences, 28 December 2026

## Scope

Revision 1.55 covers SPM-09, SPM-10 and MSG-018. The
[specification](../../specs/physical-records-and-space-management.md#notification-test-profiles)
defines three test profiles. The [test](../../backend/services/api/tests/physical_notice_performance.py)
checks one receipt of 100 items with the standard Inbox templates active.
These results do not estimate the distribution of production audiences.

The client submitted one request, approved it, dispatched the items
and confirmed delivery. The recipient acknowledged the delivery and
started the return. The test processed all earlier messages. It added
the other eligible staff before the worker recorded receipt. One client
used the two accounts in sequence. The number of recipients did not
change the number of concurrent clients.

The [runner](../../tools/physical_notice_performance.py) measured the
receipt command through the API. It then ran the delivery worker until
the queue was empty. The worker received no artificial delay between
cycles. The last measurement covered the requester opening the Inbox
message. The timings exclude setup, login and the repeat command.

Each trial checked the set of recipient IDs against actual Inbox
deliveries. It checked the 100 item IDs and the delivery ID for each
person. It repeated the same receipt command and checked for additional
messages. The worker discards the copy for the person who performed
the action. For 111 recipients, it processed 50, 50 and 12 groups in
three cycles. Only 111 of the 112 groups produced messages.

## Conditions

The test host had eight Apple silicon cores, macOS 15.6.1 and PostgreSQL
18.4 without JIT. Each run used a private PostgreSQL server with a local
socket. The [release procedure](../physical-space-release.md#notification-audience-checks)
gives the commands. The local evidence for this change is under
`.runtime/notice-profiles/`. The [earlier queue tests](physical-notice-worker-2026-12-28.md)
remain separate. Those tests include a queue of 99,900 references and
a test with four simultaneous requesters.

## Receipt trials

All 21 functional tests passed. The worker sent 495 messages with
49,500 item references. It sent no duplicates. The test runner reported
two deprecation warnings from the HTTP test client. The timing check
failed for two receipt commands in the extreme stress profile.
The database runner removed the database and stopped the private server.

Each row gives three trials. Times are in milliseconds. The first value
is the median. The second value is both the p95 and the maximum for
these three samples. The host load ranged from 7.01 to 11.33.
The median load was 9.68.

| Profile | Recipients | Receive return | Worker | Open message | Calls above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Representative | 1 | 430.69 / 468.29 | 36.59 / 41.16 | 22.65 / 35.99 | 0 |
| Representative | 3 | 737.78 / 1012.81 | 109.38 / 117.82 | 43.41 / 51.69 | 0 |
| Representative | 5 | 549.14 / 801.59 | 171.42 / 184.44 | 49.59 / 148.82 | 0 |
| Large repository | 10 | 719.48 / 760.90 | 332.73 / 348.42 | 29.81 / 95.43 | 0 |
| Large repository | 15 | 807.50 / 862.09 | 537.04 / 555.82 | 19.39 / 21.32 | 0 |
| Large repository | 20 | 918.94 / 1043.64 | 669.13 / 1124.51 | 25.10 / 29.27 | 0 |
| Extreme stress | 111 | 3437.57 / 4422.36 | 4421.07 / 5081.66 | 24.75 / 27.67 | 2 |

At 111 recipients the receipt command took 2,941.94 ms in round one.
It exceeded the target in round two at 3,437.57 ms and in round three
at 4,422.36 ms. The load was 10.16 and 9.56 for those two samples.
The API recorded the receipt and queued the item references before it
returned. Only then did the test start the delivery worker. Its active
times for the three rounds were 3,570.80, 4,421.07 and 5,081.66 ms.
These totals cover all cycles and many separate transactions. The test
does not measure the delay until the next scheduled cycle.

The initial checks also exercised the existing 100-item return and the
separate reshelving actions for 60 and 40 items. All three checks passed.
The initial receipt commands took 617.34 ms for one recipient and
2,769.56 ms for 111 recipients. The worker took 38.15 and 4,752.08 ms,
respectively. These checks are separate from the 21 trials. See
`smoke.log`, `audiences/tests.log` and `audiences/summary.json`.

## Space and browser checks

The [space runner](../../tools/check_space_performance.py) used the
[standard API and Chrome measurements](../physical-space-release.md#space-performance-check-after-each-change).
One client made the API calls in sequence. The initial fixture had
105 Sites, 100 rooms per Site, 51,003 aggregations and 153,009 records.
Chrome 159.0.8154.113 used a Site with 78,524 spaces and 76,800 slots.
No other suite ran during the browser checks.

For each run, the authorized reader could select all 110 approvers in
both selectors. The denied user could select none. The new fixture
removed the temporary roles from 109 contacts after the paging checks.
The test checked that the reader and one reviewer kept the Site role.
The historical comparison kept the reader and all 110 contacts.
These are Site role assignments. Only the dedicated receipt tests
measure actual Inbox deliveries.

| Fixture | Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Above 3 s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| New reference | API | 4,647 | 18.07 | 45.61 | 1139.69 | 0 |
| New reference | Browser tab change | 54 | 51 | 98 | 124 | 0 |
| Historical comparison | API | 4,647 | 18.09 | 43.94 | 1013.63 | 0 |
| Historical comparison | Browser tab change | 54 | 51.50 | 82 | 101 | 0 |
| New repeat | API | 4,647 | 18.67 | 45.98 | 1116.24 | 0 |
| New repeat | Browser tab change | 54 | 54.50 | 79 | 150 | 0 |

The historical run in `historical/` used the earlier passing report
`.runtime/notice-worker/spaces-repeat/summary.json` with the same
`analyzed-v2` profile. It passed all 406 comparisons.

The `analyzed-v3` run in `team-repeat/` used the reference in
`team-reference/`. One of 406 comparisons failed. The median time to
load the **Receive return** selection increased by 279.14 ms. The
reference median was 41.51 ms. The reference p95 and maximum were
43.78 ms. The repeat took 320.65, 594.78 and 195.73 ms. The repeat
median was 320.65 ms. Its p95 and maximum were 594.78 ms.

The [selection check](../../tools/physical_extension_performance.py)
reads the first five rows and checks the selection for all 100 items.
It does not record receipt. The two runs used the same application
code and Site team size. The measurements do not establish the cause
of the difference. All interactive space samples met the three-second
target. The comparison failure remains in the report.

| Run | Host load range | Median load | Lock samples | Peak read entries observed | Peak virtual transactions observed |
| --- | ---: | ---: | ---: | ---: | ---: |
| New reference | 8.84 to 13.13 | 10.67 | 1,466 | 183 | 8 |
| Historical comparison | 6.98 to 10.04 | 8.47 | 1,690 | 383 | 9 |
| New repeat | 8.94 to 12.88 | 10.30 | 1,563 | 125 | 5 |

Each directory contains `summary.json`, `api/space-tree.json` and
`api/waits-and-host-io.jsonl`. The samples can miss short peaks.
No run reported a shared memory error. The space runner removed all
nine disposable databases and stopped all three private servers.
The initial receipt check and the full receipt run each removed one
additional database. All 21 [benchmark rule tests](../../tools/tests/test_check_space_performance.py)
passed locally. The remote CI job was not run.
