# Notification installation checks, 21 December 2026

## Installation and delivery

MSG-018, MSG-019, disposition section 10 and SPM-10 use one
[category list](../../backend/services/api/messaging/notification_catalogue.py).
The [installer](../../tools/initialize_database.py) registers all approved types.
The [administrator command](../../backend/services/api/manage_auth.py) and the
[upgrade utility](../../tools/configure_notifications.py) use the same
[activation service](../../backend/services/api/messaging/notification_defaults.py).
See the [operator instructions](../../database/seeds/README.md#notification-installation).

All 68 installation and schema checks passed on the final run.
The [installation tests](../../tools/tests/test_fresh_database_install.py)
checked the direct and SQL paths. They checked all 35 contracts and the
inactive default. They compared all 70 published templates with the source
files. They checked separate and combined options, repeated installation
options, an upgrade with missing types and preservation of local changes.
A contract error during activation of two categories left no account or
configuration. The first test run checked the contract before it restored
its test value. The corrected test checks rollback first. It then restores
the value and checks all contracts before a second activation attempt.

All 26 API checks passed. The test client gave two deprecation warnings.
The [task test](../../backend/services/api/tests/test_disposition_task_notifications.py)
activated all five disposition types. It created a task and checked the job
number and the next action in both languages. The [request tests](../../backend/services/api/tests/test_physical_requests.py)
checked administrator drafts, disabled configurations, delivery retries,
the referral text, item access and the link data. Other checks covered
reminders, legal holds, Site operations, authentication and API policies.

The [Chrome checks](../../tools/webui_browser_spaces.py) passed for the
installed Physical requests workflow in English and Arabic. The test
checked a referral to one approver and a referral to all eligible people.
It opened the item from the Inbox and checked the return to the message.
The test also covered approval, dispatch and return. The test used a new
database and removed it after both language checks.

## Space performance

The [benchmark](../../tools/check_space_performance.py) ran with one client.
The host had eight CPU cores, macOS 15.6.1 and PostgreSQL 18.4.
PostgreSQL JIT was unavailable. The one-minute host load during the API run
was 10.26 to 23.49. The median was 14.85. The populated fixture had
105 Sites, 100 rooms per Site, 51,003 aggregations and 153,009 records.
Two separate Chrome 159.0.8154.108 runs used 78,524 spaces and 76,800 slots.
No other test suite ran during these measurements.

All 246 groups passed the comparison with the [original reference](space-three-reference-2026-12-18.json).
No sample exceeded three seconds. The [measurement report](notification-categories-2026-12-21.json)
includes the individual operations, browser samples and cleanup.
The unit is milliseconds. A dash indicates no reference median.

| Operation | Samples | Reference median | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| All API requests | 2862 | — | 8.87 | 36.37 | 735.16 |
| My requests | 9 | 21.73 | 20.91 | 98.79 | 98.79 |
| Staff queue | 9 | 19.19 | 24.76 | 29.53 | 29.53 |
| Eligible approvers | 15 | — | 10.98 | 12.65 | 12.65 |
| All browser selections | 54 | — | 65.50 | 83.00 | 98.00 |
| Room history | 6 | 49.0 | 47.50 | 50.00 | 50.00 |
| Room holdings | 6 | 54.5 | 62.50 | 82.00 | 82.00 |
| Room properties | 6 | 98.0 | 69.00 | 80.00 | 80.00 |
| Site history | 6 | 66.0 | 67.00 | 86.00 | 86.00 |
| Site holdings | 6 | 86.5 | 64.50 | 98.00 | 98.00 |
| Site properties | 6 | 89.0 | 80.00 | 82.00 | 82.00 |
| Small Site history | 6 | 58.5 | 58.50 | 65.00 | 65.00 |
| Small Site holdings | 6 | 72.0 | 66.50 | 81.00 | 81.00 |
| Small Site properties | 6 | 64.5 | 65.50 | 83.00 | 83.00 |

## Database cleanup

The first and final installation runs each created and removed 12 disposable
databases. The API checks created and removed one database. The benchmark
created and removed three databases. The request browser test created and
removed one more database. The names in the creation and removal
logs matched. No test used a persistent database.
