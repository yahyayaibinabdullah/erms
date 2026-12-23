# Physical request notification installation, 21 December 2026

See [SPM-10](../../specs/physical-records-and-space-management.md#82-due-dates-and-notifications--spm-10),
[MSG-018 and MSG-019](../../specs/notifications-and-messaging.md#msg-018--production-of-system-notifications)
and the [deployment commands](../../database/seeds/README.md#physical-request-notifications).

## Installation and upgrade checks

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-10 and MSG-018 | [Fresh installer](../../tools/initialize_database.py) | Check the exact 22 codes, privileges and inactive state. Test Python and the SQL output. Inject a failure before the version receipt and retry. |
| SPM-10 and MSG-019 | [First administrator setup](../../backend/services/api/manage_auth.py) | Test both options. Reject a blank owner. Change the last contract and check that the account, configurations and events roll back. Retry with the correct contract. |
| MSG-019 | [Standard templates](../../backend/services/api/messaging/notification_defaults.py) | Compare all 44 published translations with the supplied text. Check the reviewer, owner, event source, administrator ID and setup correlation ID. Check that setup sends no message. |
| SPM-10 and MSG-019 | [Upgrade command](../../tools/configure_hold_notifications.py) | Refuse unauthorized registration. Restore a missing type. Repeat registration and activation. Keep the existing versions, owner, drafts, disabled settings and custom text. |
| SPM-09 and SPM-13 | [Referral](../../frontend/webui/physical_referral.py) and [Request details](../../frontend/webui/physical_request_screen.py) | Use the [browser fixture](../../tools/run_webui_integration.py) without a second registration step. Check both languages and the link from the Inbox. |

The [installer tests](../../tools/tests/test_fresh_database_install.py) use
new databases for each case. The first upgrade comparison found no data
check for migration 144. The [new check](../../database/tests/migration_checks/144_all_privs_spaces.after.sql)
verifies all seven Spaces privileges for `ALL_PRIVS`. The canonical schema
test also found an optional table creation clause for the location map.
The fresh schema now creates this table directly. The upgrade keeps its
existing check for a table that already contains mappings.

All 62 installation, schema and verification tests passed on the final run.
The comparison checked all upgrade receipts and the final object definitions
on a new database and an upgraded database. The first connection attempt
had no access to the local PostgreSQL service. It created no database.

All 16 focused API tests passed. They cover administrator setup, permissions,
notification versions, publication, [physical requests](../../backend/services/api/tests/test_physical_requests.py),
delivery retry, loss of access, loans, holds and the hierarchy wizard.
The test client emitted two deprecation warnings.

## Referral and Request details

The [Chrome checks](../../tools/webui_browser_spaces.py) passed in English
and Arabic. The test selected one approver and entered a reason. It then
sent a separate referral to all eligible approvers. Request details showed
both recipients and the reason. The Inbox action opened the correct item.
The test also checked approval, dispatch and return.

The local directory `.runtime/request-notification-install/ui/` contains
the browser log, screenshots and cleanup record. See the images named
`physical-request-referral-en.png` and `physical-request-referred-en.png`.
The Arabic images have the suffix `-ar.png`.

## General search

The [search check](../../tools/check_search_performance.py) used one client
on macOS 15.6.1 with eight CPU cores and PostgreSQL 18.4. JIT was unavailable.
The one-minute host load ranged from 9.85 to 39.60 with a median of 23.83.
The fixture had 51,003 aggregations, 153,009 records, 306,018 text chunks
and 175,276 audit events. The runner checked access, counts, ranking and
paging. All checks passed. For 1,566 responses, the median was 97.50 ms,
p95 was 365.10 ms and the maximum was 2,558.90 ms. No response exceeded
three seconds. The runner removed the database.

The local directory `.runtime/request-notification-install/general/` contains
the criteria, expected results, timings, plans and cleanup record.

## Spaces

The [Spaces benchmark](../../tools/check_space_performance.py) used one
client on the same host. The one-minute host load during the API run
ranged from 37.59 to 69.22 with a median of 47.68. The API fixture had
105 Sites, 100 rooms per Site, 51,003 aggregations and 153,009 records.
The eligible approver list contained 110 people in five pages. Each page
had a limit of 25 people. The runner checked each page three times.

Two separate runs used Chrome 159.0.8154.108. Each run used a Site with
78,524 spaces and 76,800 slots. No other test suite ran at the same time.
The checks used the [original reference](space-three-reference-2026-12-18.json).
An increase of at least 50 ms and at least 30 percent in the median fails
the comparison. All 246 comparisons passed. No sample exceeded three
seconds. The approver lists have no reference value.

All times are in milliseconds.

| Operation | Samples | Reference median | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| All Spaces API responses | 2862 | — | 9.46 | 40.86 | 709.57 |
| My requests | 9 | 21.73 | 22.93 | 184.19 | 184.19 |
| Staff queue | 9 | 19.19 | 17.40 | 27.17 | 27.17 |
| Eligible approvers | 15 | — | 13.23 | 22.77 | 22.77 |
| No other approver | 3 | — | 16.03 | 25.13 | 25.13 |
| Denied access to approvers | 3 | — | 5.71 | 5.88 | 5.88 |
| All browser selections | 54 | — | 64.00 | 122.00 | 259.00 |
| Room history | 6 | 49.00 | 48.50 | 51.00 | 51.00 |
| Room holdings | 6 | 54.50 | 63.50 | 122.00 | 122.00 |
| Room properties | 6 | 98.00 | 80.50 | 92.00 | 92.00 |
| Site history | 6 | 66.00 | 58.50 | 87.00 | 87.00 |
| Site holdings | 6 | 86.50 | 66.00 | 125.00 | 125.00 |
| Site properties | 6 | 89.00 | 80.00 | 114.00 | 114.00 |
| Small Site history | 6 | 58.50 | 54.50 | 113.00 | 113.00 |
| Small Site holdings | 6 | 72.00 | 67.50 | 259.00 | 259.00 |
| Small Site properties | 6 | 64.50 | 64.00 | 70.00 | 70.00 |

See the [measurement summary](physical-request-installation-2026-12-21.json).
The local directory `.runtime/request-notification-install/spaces/` contains
the samples, expected results, plans and browser logs. The runner removed
the API database and both browser databases.

## Database cleanup

The logs in `.runtime/request-notification-install/` show 27 unique
disposable databases across all runs, including the earlier attempts.
Each creation has a matching removal. No test used a persistent database.
