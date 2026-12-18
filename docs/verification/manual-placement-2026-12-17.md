# Manual placement checks, 17 December 2026

These checks apply to revision 1.13 of the
[physical storage specification](../../specs/physical-records-and-space-management.md).
Use the [operator procedure](../physical-space-operations.md#pack-before-the-storage-address-is-known)
to repeat the steps with test data.

## Functional checks

| Requirement | Check | Evidence |
| --- | --- | --- |
| SPM-06. Packing | Pack before the Site or home is known. Retain an existing reservation. Permit partial code, reference and address searches. | [Placement API tests](../../backend/services/api/tests/test_physical_placement.py) |
| SPM-06. Placement | Keep the home during temporary placement. Require physical confirmation. Permit permanent placement at the same address. Change only the assigned location of an absent member. | `test_manual_receipt_and_permanent_home` and `test_permanent_placement_preserves_absent_current_location` |
| SPM-11 and SPM-12. Access and history | Check the registering role, Site access, restricted contents, concurrent packing, movement history and rejection of a stale review. | [Placement API tests](../../backend/services/api/tests/test_physical_placement.py) |
| SPM-13. Interaction | Pack from the assigned picker. Keep the assigned fields. Use the submitted filter for paging. Check both placement choices before save. Reserve a box's own slot and block a different box's slot. | [Editor tests](../../frontend/webui/interaction/tests/test_physical_space_editors.py) |
| SPM-13. Creation | Mark the location as missing and select **Use location**. Keep the value when switching the medium to digital and back to mixed. | [Creation form tests](../../tools/webui_browser_resource_types.py) in English and Arabic |

The placement API and catalogue run passed 28 tests. The interaction run
passed 57 tests. The English and Arabic catalogues have 5,119 matching keys
in the same order. The English catalogue `messages.en.json` and the Arabic
catalogue `messages.ar.generated.json` add 54 keys with the prefix
`spaces.ui.loc_`. They retire `spaces.ui.search_box_address` and
`spaces.ui.picker_filters`. The 54 new Arabic drafts passed the draft checks.
They require review before publication. No administrator export was promoted.
The change needs no schema migration.

An additional check applied the draft generator rules to the whole Arabic
catalogue. It flagged the same 13 existing keys before and after the change.
These include 12 published translations and one draft. The change preserves
their text and provenance.

## Browser checks

Chrome 159.0.8154.59 passed all 16 [placement checks](../../tools/webui_browser_spaces.py)
and seven creation checks. Each run used English and Arabic. The API and browser
runners removed their disposable databases, including those from earlier attempts.
Use `tools/run_webui_integration.py` with `--browser chrome` and a separate
`--browser-scope` for each run. Use `physical-placement` and `creation-buttons`.

| Screen | English | Arabic |
| --- | --- | --- |
| Current location, Site and rooms | [Browse rooms](manual-placement-2026-12-17/location-rooms-en-current.png) | [Browse rooms](manual-placement-2026-12-17/location-rooms-ar-current.png) |
| Assigned location, partial box code | [Boxes without a home](manual-placement-2026-12-17/location-boxes-en.png) | [Second page](manual-placement-2026-12-17/location-boxes-ar.png) |
| Place box | [Permanent placement](manual-placement-2026-12-17/place-box-en.png) | [Permanent placement](manual-placement-2026-12-17/place-box-ar.png) |
| Previous homes and confirmation | [Review placement](manual-placement-2026-12-17/placement-review-en.png) | [Review placement](manual-placement-2026-12-17/placement-review-ar.png) |

The first Arabic layout put the shelf icon after its label. The rows inherited
the language direction. A global rule also reversed the rows. The dialogs use
the existing `detail-action-row` class on NiceGUI rows and tab content. The
browser check compares the positions of the heading controls, tabs, illustration
and labels. It also checks the field layout and the open space type menu.

## Location selector performance

The [space benchmark](../../tools/check_space_performance.py) used one client
on macOS 15.6.1, ARM64, eight CPUs, PostgreSQL 18.4 without JIT. The populated
API database had 105 Sites with 100 rooms each, 51,003 aggregations and 153,009
records. The checks used four boxes or six spaces per page. Each request ran
three times. The runner compared the IDs in order on every page. It also ran
each query with a user who had no access. That user received no results.

The table gives authorized requests in milliseconds. No sample exceeded 3 seconds.

| Search | Matches | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Complete active box identifier | 1 | 3 | 33.19 | 34.68 | 34.68 |
| Partial code `bx000` | 262 | 198 | 9.75 | 22.27 | 32.67 |
| Partial external reference `anual-` | 105 | 81 | 9.27 | 10.71 | 14.32 |
| Boxes without a home | 210 | 159 | 9.44 | 15.79 | 40.05 |
| Room filter with intermediate levels | 100 | 51 | 61.64 | 79.87 | 104.59 |
| Partial assigned address `RM1/SH` | 52 | 39 | 19.40 | 32.58 | 44.76 |
| Unknown box | 0 | 3 | 7.80 | 7.98 | 7.98 |

The 534 authorized requests and 21 denied requests gave 555 samples.
The median was 9.73 ms, p95 was 61.03 ms and the maximum was 104.59 ms.
The local evidence in `.runtime/manual-space-1217-1/api/space-tree.json`
includes all samples, expected IDs and execution plans. The earlier placed
box check now uses the address prefix `ST1/` to select the same 52 boxes.
An empty assigned search also lists boxes that have no home.

## Large Site and movement checks

The [space benchmark report](space-placement-2026-12-17.json) uses the
[compact grid reference](space-compact-grid-2026-12-16.json). Two separate
Chrome runs each used a Site with 78,524 spaces, including 76,800 slots.
The runner opened each tab six times at each location across the two runs.
It used the large Site, a room and a small Site. No other test suite ran
during the browser checks. The table gives times in milliseconds.

| Check | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 56 | 63 | 63 |
| Large Site, Properties with capacity | 6 | 93.5 | 113 | 113 |
| Large Site, Holdings | 6 | 98.5 | 114 | 114 |
| Large Site, Event history | 6 | 57.5 | 104 | 104 |
| All tab selections | 54 | 63.5 | 114 | 117 |
| All space API requests | 1,801 | 9.62 | 73.49 | 939.14 |
| Inherited location preview | 3 | 136.43 | 517.67 | 517.67 |

One API comparison failed. The median for the inherited location preview
increased by 57.65 ms from 78.78 ms. The three samples were 517.67, 116.95
and 136.43 ms. This check moves the parent in a preview. It verifies the
count of 100 affected descendants and the first 50 IDs. The movement dialog
calls this API at review. The preview calculation did not change. The
measurements do not identify the cause of the increase. All correctness
and browser comparisons passed. No sample exceeded three seconds.
The runner removed all three disposable databases.

The [repeat run](space-placement-repeat-2026-12-17.json) used fresh databases
with the same host, profile, code and reference. The inherited location preview
took 396.58, 69.98 and 107.15 ms. The median remained 28.37 ms above the
reference. This increase was below the 50 ms threshold. All comparisons passed.
No sample exceeded three seconds. The runner removed all three databases.

| Repeat check | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 52.5 | 66 | 66 |
| Large Site, Properties with capacity | 6 | 100 | 179 | 179 |
| Large Site, Holdings | 6 | 98 | 247 | 247 |
| Large Site, Event history | 6 | 64.5 | 132 | 132 |
| All tab selections | 54 | 71 | 179 | 247 |
| All space API requests | 1,801 | 10.94 | 70.29 | 1,129.43 |
| Location selectors | 555 | 11.25 | 62.02 | 158.19 |
| Inherited location preview | 3 | 107.15 | 396.58 | 396.58 |

## Separate search benchmark

The general search check failed the three-second limit. The following table
includes every slow response. Times are in seconds. The first row combines
the measured Global Search, records, aggregations and audit search pages.
The other rows identify the three groups that exceeded the limit.

| Sample group | Samples | Median | p95 | Maximum | Above 3 s |
| --- | ---: | ---: | ---: | ---: | --- |
| Combined search pages | 936 | 0.1442 | 0.7172 | 4.5648 | 3.0393, 3.1822, 3.3593, 3.6968, 4.5648 |
| Global Search, `broad_combined`, page 1 | 3 | 3.6968 | 4.5648 | 4.5648 | 3.3593, 3.6968, 4.5648 |
| Records, `saved_broad_combined`, offset 0 | 3 | 2.5446 | 3.0393 | 3.0393 | 3.0393 |
| Records, `broad_grouped`, offset 0 | 3 | 2.6497 | 3.1822 | 3.1822 | 3.1822 |

The [search runner](../../tools/check_search_performance.py) used one client,
three repetitions, 51,003 aggregations, 153,009 records and 306,018 chunks.
The host ran macOS 15.6.1 on ARM64 with eight CPUs and PostgreSQL 18.4.
JIT was unavailable. Other test work used this host during the run.
The five failures were timing failures. No search correctness check failed.
Keep these results for a separate search investigation. The local report in
`.runtime/manual-location-search-1217/` contains the expected results, plans,
measurements and confirmation that the runner removed the database.
