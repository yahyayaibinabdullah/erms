# Picklist and changes to delivery dates, 22 December 2026

See [revision 1.29, sections 8 and 11.2](../../specs/physical-records-and-space-management.md),
[Process a request](../physical-space-operations.md#process-a-request)
and the [Word template instructions](../../templates/physical-requests/README.md).

## Functional checks

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Arabic application name in section 21.1 of the [terminology reference](../../specs/internationalization-and-user-preferences.md#211-approved-arabic-terminology-reference) | The Word template shows **وثق** above **Wathiq**. | `test_picklist_document_scan_and_scope` checks the name. Both A4 pages showed the name. The scanner read all 10 barcodes. |
| SPM-09 and SPM-11 | [Request decisions](../../backend/services/api/physical_requests.py) and [migration 159](../../database/migrations/159_physical_request_dates.sql) | [Group tests](../../backend/services/api/tests/test_physical_request_groups.py) check stale versions, a worker suggestion for two items, rollback, access, history, acceptance and new approval. |
| SPM-10 | [Dispatch checks](../../backend/services/api/physical_loans.py) and [date controls](../../frontend/webui/physical_dispatch_dates.py) | [Loan tests](../../backend/services/api/tests/test_physical_loans.py) and [interaction tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) check the start, end and fixed deadline. |
| SPM-12 | [Word renderer](../../backend/services/api/physical_picklist.py) and [preview](../../frontend/webui/physical_picklist.py) | The group tests check the PDF, an administrator's change, an unknown field, a duplicate item, a stale version and access loss. |
| SPM-13 | [Picklist route](../../backend/services/api/physical_request_groups.py) | The [space fixture](../../tools/physical_space_performance.py) checks the order of 50 items, five items per page, a match on the last page, no match and denied access. |

The migration and fresh installation checks passed. The definitions matched
for 2,205 statements and 450 functions. The runner removed both databases.
Use `.runtime/picklist-159/upgrade2` for the comparison.

The request, loan, access policy and catalogue tests covered 76 cases.
The first run passed 75. One test supplied the same argument twice before it
could send a duplicate item. The corrected test passed. The last three
specific tests passed after the access and timing checks changed.
All 26 interface and return date tests passed. They include a worker's
date submission in both languages with one reason for two items. See
`api1.log`, `doc2.log`, `target1.log` and `ui5.log` in `.runtime/picklist-159`.

The first browser run stopped on a queue cell during a refresh. The check
now finds the current cell. The [Chrome workflow](../../tools/webui_browser_spaces.py)
passed in English and Arabic. It opened the preview, checked that both items
stayed selected and opened the date form. It also checked dispatch and return.
See `.runtime/picklist-159/browser2`. The API and browser runners removed
their disposable databases.

The two-item PDF requests took 4.169 s and 2.610 s. These times include
Word conversion. The interactive page limit applies to list operations.
The ten-item print sample used two portrait A4 pages. A software reader
decoded all ten Code 128 numbers from the rendered pages at 200 dpi.
The check did not use a physical printer or a handheld scanner.

## Performance

The host ran macOS 15.6.1 on ARM with eight logical CPUs and PostgreSQL
18.4. LLVM was unavailable. JIT compilation time does not apply. The
representative API checks used one client and three repetitions.
The search fixture used 51,003 aggregations, 153,009 records, 306,018 text
chunks and 175,276 audit events. The median one-minute host load was 11.52.
The search run overlapped development work. No search sample exceeded 3 s.
The runner removed the database. Keep the query criteria, expected results,
timings and plans in `.runtime/picklist-159/general`.

| Search operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 45.7 | 781.7 | 2,971.3 |
| Tab results | 684 | 101.5 | 498.4 | 2,128.3 |
| Audit history | 42 | 56.4 | 91.7 | 363.2 |
| Global Search page | 18 | 567.5 | 2,517.9 | 2,517.9 |
| Child aggregations | 339 | 107.8 | 141.0 | 162.9 |
| Contained records | 273 | 81.3 | 138.0 | 175.6 |
| Activity | 18 | 12.0 | 104.0 | 104.0 |
| All search samples | 1,566 | 93.8 | 363.2 | 2,971.3 |

The separate space API fixture used 105 Sites with 100 rooms per Site.
The median one-minute host load was 17.00. The request had 56 items.
The worker selected 50 approved items. Each of the ten picklist pages
contained five items in storage order. A scan of `ARCHIVE-049` returned
the last page. The tests checked the item IDs, count, scan result, an
unknown number and denied access. The execution plans show one evaluation
of the effective roles and one authorization set for the 50 items.
The runner kept the criteria, ordered IDs, timings and plans in
`.runtime/picklist-159/spaces/api/space-tree.json`.

| Space operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,030 | 9.29 | 38.04 | 689.03 |
| Grouped request pages | 129 | 33.56 | 57.06 | 111.45 |
| All picklist checks | 39 | 32.98 | 47.33 | 47.84 |
| Picklist pages | 30 | 33.74 | 47.33 | 47.84 |
| Scan the last number | 3 | 39.05 | 43.16 | 43.16 |
| Number with no match | 3 | 28.17 | 28.18 | 28.18 |
| Denied picklist | 3 | 19.54 | 21.38 | 21.38 |

No space API sample exceeded 3 s. The [original reference](space-three-reference-2026-12-18.json)
contains 205 comparable API groups. None crossed the regression limit.
The picklist operations have no previous samples in that reference.

Each of the two Chrome runs used a new database with a Site of 78,524
spaces and 76,800 slots. No other test suite ran during these measurements.

| Browser operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Select a tab | 54 | 16.50 | 30 | 51 |
| First display | 54 | 52.50 | 87 | 133 |
| Complete display | 54 | 63.50 | 95 | 133 |

Both browser runs completed. No timed sample exceeded 3 s. The combined
benchmark returned a failure because the Chrome versions differed. The
reference used 159.0.8154.108. Both current runs used 159.0.8154.113.
All other profile values matched. Compare only the API groups with the
original thresholds. A browser regression comparison needs the same
Chrome version. Keep the original reference and the complete new
`.runtime/picklist-159/spaces/summary.json` report. The runners removed
all four performance databases.
