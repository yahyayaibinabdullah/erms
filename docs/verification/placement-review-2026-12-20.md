# Box placement review, 20 December 2026

These checks cover [specification revision 1.23](../../specs/physical-records-and-space-management.md)
and the [manual placement procedure](../physical-space-operations.md#place-a-box-at-the-receiving-store).
The [dialog](../../frontend/webui/box_placement_dialog.py) uses the same
[preview and save operations](../../backend/services/api/physical_placement.py).
No change to the database schema is necessary.

## Functional checks

| Requirement | Check | Evidence |
| --- | --- | --- |
| SPM-03 and SPM-04 | Compare homes before and after the proposed change. Keep existing homes for temporary placement. Assign the destination for permanent placement. Check an absent assigned member. | [Placement tests](../../backend/services/api/tests/test_physical_placement.py) and [editor tests](../../frontend/webui/interaction/tests/test_physical_space_editors.py) |
| SPM-11 | Keep protected addresses hidden. A hidden address must not appear as an empty home. | `test_placement_compares_restricted_and_unassigned_homes` |
| SPM-13 | Show the proposed locations. Show the replacement warning only when a previous home changes. Clear the confirmation on return to the edit step. | `test_box_placement_requires_review_and_physical_confirmation` |
| SPM-13 | Keep confirmation above the action buttons when the worker scrolls. Check the order of the addresses and the checkbox in English and Arabic. | [Chrome placement checks](../../tools/webui_browser_spaces.py) |

All 85 editor tests and all 34 placement and catalogue tests passed.
The database runner removed its disposable database. The first connection
attempt stopped before database creation. The next run had access to local
PostgreSQL. The editor tests used the asynchronous test runner in automatic mode.

The four-member example used sample data and the application dialog.
Each row showed **Not assigned** and the new slot address. The number of
homes to replace was zero. No warning appeared. Chrome checked the layout
at widths of 1,320, 1,024 and 375 pixels in both languages. The checkbox
stayed in the footer. Selecting and clearing it enabled and disabled the
placement button. See the screenshots in `.runtime/place-review-20261220/`.

All 18 checks passed in the English and Arabic Chrome run. In each
language, the worker replaced one reservation. Chrome checked the warning,
the old and new addresses, and the footer before and after scrolling at
375 × 667 pixels. It also checked that the placement button was disabled
before confirmation. After the save, the test opened the updated holdings.
The runner removed the disposable database.

The table gives the times for the individual API requests in that browser
run. Each operation used one preview and one save. These observations
exclude browser rendering. They use the small functional test database.

| Operation | Preview in ms | Save in ms |
| --- | ---: | ---: |
| English, assign a box home | 23.00 | 21.89 |
| English, place permanently | 11.15 | 69.38 |
| Arabic, assign a box home | 12.61 | 14.60 |
| Arabic, place permanently | 11.88 | 43.43 |

## Language checks

The English catalogue and Arabic artifact have the same 5,306 keys in order.
The new keys are `spaces.ui.loc_proposed` and `spaces.ui.loc_new_home`.
The merge preserved the previous 5,304 Arabic entries and their provenance.
The reference, terminology, placeholder and file hash checks passed.
No administrator export was promoted. Both Arabic drafts need human review.

## Performance

The [measurement file](placement-review-2026-12-20.json) includes the
sample counts, medians, 95th percentiles and maxima in milliseconds.
The tests used one client on macOS 15.6.1 with eight logical CPUs.
PostgreSQL 18.4 on this host has no JIT compiler. The load figures give
the minimum, median and maximum of the one-minute host load.

### Space management

The [space benchmark](../../tools/check_space_performance.py) used the
[original reference](space-three-reference-2026-12-18.json). It checked
246 groups for a median increase of at least 50 ms and at least 30 percent.
No group met both conditions. No sample exceeded three seconds.

The API test used 105 Sites with 100 rooms each, 51,003 aggregations and
153,009 records. The host load was 4.96 / 6.63 / 7.43. The slowest API
request was the Site import review. The six-box preview checks a bulk
operation. The individual manual requests appear in the functional checks.

Two separate Chrome 159.0.8154.108 sessions measured 54 tab changes.
Each used a large Site with 78,524 spaces and 76,800 slots. No other
test suite ran during these measurements. The table gives full render
times, including the capacity calculation for Properties.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 2,817 | 8.84 | 34.93 | 710.79 |
| Box details | 3 | 5.22 | 11.32 | 11.32 |
| Box search by address | 39 | 10.44 | 35.72 | 55.24 |
| Box members | 6 | 20.09 | 23.57 | 23.57 |
| Six-box placement preview | 3 | 76.00 | 80.60 | 80.60 |
| Site properties | 6 | 87.50 | 102.00 | 102.00 |
| Site holdings | 6 | 65.00 | 130.00 | 130.00 |
| Site history | 6 | 67.00 | 100.00 | 100.00 |
| Room properties | 6 | 80.50 | 93.00 | 93.00 |
| Room holdings | 6 | 64.00 | 100.00 | 100.00 |
| Room history | 6 | 54.00 | 155.00 | 155.00 |
| Small Site properties | 6 | 68.50 | 80.00 | 80.00 |
| Small Site holdings | 6 | 66.00 | 79.00 | 79.00 |
| Small Site history | 6 | 60.00 | 71.00 | 71.00 |

### General search

The [search benchmark](../../tools/check_search_performance.py) used
three repetitions and a 120-second interval after the data load.
The database contained 51,003 aggregations, 153,009 records, 306,018
text chunks and 175,269 audit events. The host load was 5.71 / 6.98 / 12.42.
The search operations used 4 MB of work memory. The existing workload
passed all result and access checks. No sample exceeded three seconds.
These measurements exclude the separate large-text stress test.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| All search checks | 1,566 | 96.30 | 349.50 | 2,190.00 |
| Activity | 18 | 10.16 | 75.11 | 75.11 |
| Advanced Search and filters | 684 | 106.50 | 490.80 | 1,732.50 |
| Child aggregations | 339 | 110.90 | 141.50 | 170.50 |
| Audit Trail | 42 | 59.26 | 82.27 | 126.81 |
| Contained records | 273 | 83.70 | 142.00 | 164.10 |
| Global Search | 192 | 45.30 | 469.50 | 2,190.00 |
| Global Search pages | 18 | 402.75 | 1,999.20 | 1,999.20 |

## Evidence and cleanup

The local directory `.runtime/place-review-20261220/` contains the
Chrome screenshots and request log in `browser/`, the complete space
report in `spaces/` and the search results and plans in `search/`.
The runners removed all six disposable databases. These comprised one
for API tests, one for the browser workflow, three for the space
benchmark and one for general search.
