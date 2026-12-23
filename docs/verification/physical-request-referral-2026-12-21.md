# Physical request referrals and decisions, 21 December 2026

See [specification 1.25, section 8](../../specs/physical-records-and-space-management.md),
[the operating instructions](../physical-space-operations.md#refer-an-item-for-approval)
and [notification setup](../../database/seeds/README.md#physical-request-notifications).

## Functional checks

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-09 | [Decision guard](../../database/migrations/156_physical_request_cancellation.sql) | Cancel and reject an item that awaits approval. Use a new connection for each action. Check the saved decision and the original referral reason. |
| SPM-09 and SPM-11 | [Referral and access checks](../../database/migrations/157_physical_request_referrals.sql) | [Request cases](../../backend/services/api/tests/test_physical_requests.py) cover the requester exclusion, no eligible person, one person, a group, stale decisions and loss of Site authority. |
| SPM-10 | [Inbox summary](../../backend/services/api/physical_request_notifications.py) | Check activation of all 22 types, repeat activation, retry delivery, open a specific item and remove access. Keep the referral reason out of the message. |
| SPM-13 | [Referral dialog](../../frontend/webui/physical_referral.py) and [request details](../../frontend/webui/physical_request_screen.py) | [Chrome workflow](../../tools/webui_browser_spaces.py) checks the selected person, group referral, reason entry, decision, item details and navigation in both directions. |
| SPM-13 | [Approver list](../../backend/services/api/physical_requests.py) | [Large fixture](../../tools/physical_space_performance.py) checks access denial, an empty list and 110 eligible people in five pages. Check each ID, order and count. |

The first API run used a test account with a generated status column.
The corrected test sets the suspension date. A fresh database and an upgrade
from migration 155 both passed the focused checks. The upgraded database
used migrations 156 and 157 in order. All four function bodies in migration
157 match the definitions in the canonical schema.

The final request, loan and catalogue run passed all 50 tests. The group
case checked 26 people across two pages and rejected a second decision.
The [release rehearsal](../../tools/check_physical_space_release.py) compared
a new database with a populated database after migrations 135 through 157.
Both workflows passed. The schema comparison found no differences.
The API policy inventory matched the registered routes. Both catalogues
have 5,376 active keys in the same order. Review the 53 new Arabic drafts
before publication.

The first Chrome run looked for an item action on the confirmation form.
The next run assumed that the first Inbox row was the most recent delivery.
Several messages from the same transaction can have the same time. The
test now uses the confirmation control and the mailbox sequence. A third
run measured the Arabic calendar while the dialog was opening. The test
now waits for the animation to finish and checks the same dimensions.
The final run passed in English and Arabic. Chrome opened the correct
request from the Inbox and returned to the original delivery. The local
directory `.runtime/referral/ui4/` contains both sets of screen images,
the request log and the database cleanup record.

## Search performance

The [general search check](../../tools/check_search_performance.py) ran with
one client on macOS 15.6.1, eight CPU cores and PostgreSQL 18.4. JIT was
unavailable. The one-minute host load ranged from 7.26 to 11.80 with a median
of 8.94. The fixture had 51,003 aggregations, 153,009 records, 306,018 text
chunks and 175,269 audit events. The runner checked authorized and denied
access, ranking, counts and paging. All checks passed. For 1,566 responses
the median was 94.95 ms, p95 was 350.50 ms and the maximum was 2,609 ms.
No sample exceeded three seconds. The runner removed the database.

The local directory `.runtime/referral/general/` contains the search criteria,
expected results, samples, execution plans and cleanup record.

## Space performance

The [space benchmark](../../tools/check_space_performance.py) ran with one
client on the same host. The one-minute host load for the API run ranged
from 5.84 to 7.82. The median was 6.62. The API fixture included 105 Sites,
100 rooms per Site, 51,003 aggregations and 153,009 records. The approver
test used 25 people per page and three requests per page. It ran after the
existing measurements to preserve their role assignments.

Both separate browser runs used Chrome 159.0.8154.108. Each run used a Site
with 78,524 spaces and 76,800 slots. No other test suite ran at the same
time. The browser measured Properties, Holdings and Event history for the
large Site, a room and a small Site.

All times are in milliseconds. The [original reference](space-three-reference-2026-12-18.json)
has 246 groups. A median increase of at least 50 ms and at least 30 percent
fails the comparison. All 246 comparisons passed. The new approver lists
have no reference value. No individual response exceeded three seconds.

| Operation | Samples | Reference median | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| All space API responses | 2862 | — | 8.87 | 36.59 | 718.26 |
| Eligible approvers | 15 | — | 11.99 | 12.94 | 12.94 |
| No other approver | 3 | — | 13.01 | 17.24 | 17.24 |
| Denied access to approvers | 3 | — | 5.49 | 5.73 | 5.73 |
| My requests | 9 | 21.73 | 22.69 | 68.77 | 68.77 |
| Staff queue | 9 | 19.19 | 23.37 | 28.71 | 28.71 |
| All browser selections | 54 | — | 61.00 | 93.00 | 111.00 |
| Room history | 6 | 49.0 | 53.00 | 64.00 | 64.00 |
| Room holdings | 6 | 54.5 | 61.50 | 68.00 | 68.00 |
| Room properties | 6 | 98.0 | 76.50 | 91.00 | 91.00 |
| Site history | 6 | 66.0 | 60.00 | 71.00 | 71.00 |
| Site holdings | 6 | 86.5 | 72.00 | 111.00 | 111.00 |
| Site properties | 6 | 89.0 | 81.00 | 94.00 | 94.00 |
| Small Site history | 6 | 58.5 | 58.00 | 60.00 | 60.00 |
| Small Site holdings | 6 | 72.0 | 60.00 | 74.00 | 74.00 |
| Small Site properties | 6 | 64.5 | 62.00 | 76.00 | 76.00 |

See the [measurement summary](physical-request-referral-2026-12-21.json).
The local directory `.runtime/referral/spaces/` contains all samples, the
expected results, plans and both browser logs. The runner removed the API
database and both browser databases.

The logs in `.runtime/referral/` and `.runtime/referral/release/` identify
14 disposable databases across all runs, including the earlier attempts.
Each creation has a matching removal.
