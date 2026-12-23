# Physical request review, 21 December 2026

See [revision 1.28, sections 8 and 11.2](../../specs/physical-records-and-space-management.md)
and [Process a request](../physical-space-operations.md#process-a-request).

## Functional checks

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-09 | [Request details](../../frontend/webui/physical_request_group_views.py) and [decision form](../../frontend/webui/physical_request_review.py) | [Interaction tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) check the reason, five or ten items per page, selection across pages and cancellation with 50 items. |
| SPM-11 and SPM-12 | [Group routes](../../backend/services/api/physical_request_groups.py) | [API tests](../../backend/services/api/tests/test_physical_request_groups.py) check access, stale versions, rollback, history and repeated confirmation. |
| SPM-13 | [Request pages](../../backend/services/api/physical_request_groups.py) | The [performance check](../../tools/physical_space_performance.py) verifies IDs, order, access and the selection on the first page. |

The request, loan, catalogue and policy tests passed 74 cases across runs.
The first run had three failures. A test expected date validation for a
user who could not approve the request. The corrected test checks denial
first. It checks the invalid date with an authorized reviewer. Two catalogue
tests used a database created before the last message changes. The new runs
passed all eight group tests and all five selected catalogue tests.
All 22 WebUI interaction tests passed.

The [Chrome workflow](../../tools/webui_browser_spaces.py) passed in English
and Arabic. The tests use one, three and ten items. They check cancellation,
partial approval, selection on another page, the reason, referral, new dates,
picking, dispatch and return. Earlier runs stopped when the tests used
controls from the previous view or measured a view during a change.
The tests now wait for the applicable controls and selected counts. Use
`.runtime/review-flow/browser7` for the final log and screen images.
The runners removed the disposable databases after each attempt.

The catalogues include 37 new English messages and their Arabic drafts.
Review the drafts before publication. No database migration is necessary.

## Performance

Use one client and three repetitions. The host had eight logical CPUs and
ran macOS 15.6.1 on ARM. PostgreSQL 18.4 had no LLVM support. JIT compilation
time does not apply. The search fixture had 51,003 aggregations, 153,009
records, 306,018 text chunks and 175,276 audit events. The median one-minute
host load was 12.63. Some WebUI interaction tests ran during that check.

The separate space API fixture had 105 Sites with 100 rooms per Site.
The median one-minute host load was 9.56. The request had 56 items.
The first five-item page included the selection. Later pages requested
only the page details. Each Chrome run used a separate database with one
Site of 78,524 spaces and 76,800 slots. No other test suite ran during
these measurements.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| General search, existing workload | 1,566 | 99.5 | 383.8 | 2,876.0 |
| All space API operations | 2,991 | 9.17 | 39.87 | 758.88 |
| Grouped requests, all operations | 129 | 34.68 | 70.08 | 209.10 |
| Five items per page, authorized | 36 | 34.93 | 68.15 | 83.84 |
| Ten items per page, authorized | 18 | 39.06 | 44.48 | 44.48 |
| Five items per page, denied | 3 | 29.86 | 32.25 | 32.25 |
| Ten items per page, denied | 3 | 29.56 | 30.38 | 30.38 |
| Chrome tab changes through completion | 54 | 65.50 | 91.00 | 94.00 |

No sample exceeded three seconds. None of the 246 comparisons with the
[original reference](space-three-reference-2026-12-18.json) indicated a
regression. The new page sizes have no measurement in that reference.
The runners removed all four performance databases. The raw measurements,
plans and removal logs are in `.runtime/review-flow/general` and
`.runtime/review-flow/spaces` on the test host.
