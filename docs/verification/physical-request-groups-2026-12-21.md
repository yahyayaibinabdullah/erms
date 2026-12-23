# Grouped physical requests, 21 December 2026

See [specification 1.27, sections 8 and 11](../../specs/physical-records-and-space-management.md)
and [Process a request](../physical-space-operations.md#process-a-request).

## Checks by requirement

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-09 | [Queues and decisions](../../backend/services/api/physical_request_groups.py) | [API tests](../../backend/services/api/tests/test_physical_request_groups.py) check a partial decision, a stale selection, a repeat submission and rollback. Check referral to one person and to all common approvers. |
| SPM-09 | [Picklist and handling](../../frontend/webui/physical_loan_dialogs.py) | [Interaction tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) check partial picking and separate dispatches. The API tests check dispatch, receipt, extension, return and reshelving. |
| SPM-10 | [Dates and queue rows](../../frontend/webui/physical_request_views.py) | [Chrome tests](../../tools/webui_browser_spaces.py) check the dates in each queue, the approval form and the link from the Inbox to the item. |
| SPM-11 | [Route policies](../../security/operation-policy-registry.json) and [database checks](../../database/migrations/158_physical_request_groups.sql) | Test loss of access to one item. Check filtered counts. Deny receipt by a user other than the recipient on the recipient route. Keep the worker ID. |
| SPM-12 | [Request history](../../frontend/webui/physical_request_group_views.py) | Check event IDs, order, page boundaries and access in the [populated fixture](../../tools/physical_space_performance.py). Open history after partial dispatch in Chrome. |
| SPM-13 | [Physical requests](../../frontend/webui/physical_request_screen.py) | Use the existing creation wizard. Open one request with three items. Start review for three, approve two, pick two and dispatch two. Confirm receipt in **My requests**. Check the remaining item. |

## Test conditions

Use one new database for each database test run. Remove it after the run.
Use the API environment for the disposable runners and the WebUI environment
for the interaction tests. Use `--asyncio-mode=auto` for the interaction tests.
Run the Chrome tests and the performance checks separately.

The API, request, loan, catalogue and policy tests passed all 41 cases.
The initial interaction run did not enable the asynchronous test mode.
All five interaction tests passed with that mode enabled. The first Chrome
run exposed a missing icon for recipient acknowledgement when the user also
had staff access. The corrected view supports both actions.

The first Arabic queue switch found a stale reference in the browser test.
The same request was first in both queues. The test now waits for the rows
of the selected queue. Chrome 159 passed the English and Arabic runs,
including referral, Inbox navigation, partial dispatch, staff confirmation,
recipient acknowledgement and return. A separate interaction test checks
that the progress bar has no numeric label when the worker picks one of
two items. The count above the bar shows the result.

The first upgrade check found a missing migration history entry. Migration
158 now records its version in the same transaction as the three function
changes. Both disposable databases from this attempt were removed.
The repeat run passed on a fresh database and on a populated database
after migrations 135 through 158. The schema comparison found no differences.
The migration history, privileges and reference data checks passed.
The runner removed both databases.

## Repeat the checks

From the repository root, set `PYTHONPATH=.` for the test processes.
Use the API Python environment for these commands.

1. Run `tools/run_disposable_acl_tests.py` with the request group, request,
   loan and policy test files. Include the Arabic artifact, terminology and
   source coverage checks in `test_localization_catalogue.py`.
2. In the WebUI environment, run `python -m pytest --asyncio-mode=auto
   frontend/webui/interaction/tests/test_physical_request_groups.py
   frontend/webui/interaction/tests/test_physical_request_picker.py`.
3. Run `tools/run_webui_integration.py --fixed-fixture --browser chrome
   --browser-scope physical-requests`.
4. Run `tools/check_physical_space_release.py`. Compare the schema files and
   the migration history.
5. Run `tools/check_search_performance.py` and then
   `tools/check_space_performance.py`. Keep the raw results, page IDs,
   query plans and database removal logs for each run.

## Performance

Use the [measurements](physical-request-groups-2026-12-21.json) for sample
counts, medians, 95th percentiles, maxima and database removal. Times are in
milliseconds. Keep the [original reference](space-three-reference-2026-12-18.json).

The general search check used one client, 51,003 aggregations, 153,009 records
and 306,018 text chunks. The existing workload included allowed and denied
operations. All 1,566 samples passed. The median was 99.8 ms, the 95th percentile
was 378.7 ms and the maximum was 2,423.1 ms. No sample exceeded three seconds.
The host had eight CPUs and ran macOS 15.6.1 on ARM. PostgreSQL 18.4 did
not have LLVM support. JIT compilation time does not apply to this host.

The separate space check used the same host with one client. The populated
fixture had 105 Sites with 100 rooms per Site. The two Chrome runs used
separate databases. Each included a Site with 78,524 spaces and 76,800 slots.
No other test suite ran during the browser measurements.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API operations | 2,931 | 9.87 | 40.23 | 878.41 |
| Grouped request operations in that API run | 69 | 29.80 | 117.33 | 200.55 |
| Chrome tab changes through completion | 54 | 68.50 | 99.00 | 126.00 |

The request had 56 items and 56 submission events. The item check used
pages of 50. The history check used pages of 25. The test selected three
items for referral and checked 110 eligible people in five pages.
The test checked the order, counts, allowed results, denied access and
empty results. Filtering by one aggregation kept all visible items in
the matching request.

No sample exceeded three seconds. None of the 246 comparisons with the
18 December reference triggered a regression. The group operations have
no earlier timing in that reference. The runners removed all test databases.
Keep the raw samples and plans in `.runtime/grouped-requests-impl/general`
and `.runtime/grouped-requests-impl/spaces` on the test host.
