# Physical movement and request explanations, 24 December 2026

These checks apply to [revision 1.37](../../specs/physical-records-and-space-management.md#movement-reasons)
and [migration 164](../../database/migrations/164_physical_movement_reasons.sql).

## History and access

The [upgrade test](../../backend/services/api/tests/test_physical_placement.py)
used a disposable database at migration 163. It placed a box and an
aggregation, then saved the complete event rows. After the upgrade, all
these rows were identical. Unauthorized writes and blank explanations for
exceptions failed. A routine move added one event and kept all earlier rows.
The [request tests](../../backend/services/api/tests/test_physical_request_groups.py)
also compared existing request data before and after the trigger changes.

The first physical API run used three old test expectations. The final
focused run passed all 18 cases, including those three. Four upgrade tests
need earlier database versions and skipped on the current schema. They
cover the location review and migrations 139, 140 and 141.

## English and Arabic

The WebUI unit, catalogue and schema checks passed 2,072 tests. All 171
physical interaction tests passed. These checks include first placement,
a change to an existing home, removal with and without inheritance, optional
notes, and the cause of a date change for a group.

The [Chrome checks](../../tools/webui_browser_spaces.py) passed in both
languages. The placement checks included packing, batch review, bulk
assignment and replacement. The scanner checks included confirmation
and recovery. The request checks covered approval, dispatch and return.
Two earlier request runs stopped at dialog controls. The test now waits
for notifications and dialog animations before it clicks a control.

The local evidence is in `.runtime/reasons-164-physical-placement`,
`.runtime/reasons-164-physical-scanning` and `.runtime/reasons-164-request-final`.
All three runs and both earlier request runs removed their databases.
The picklist print request took 12,030.53 ms and 4,279.03 ms in the
earlier runs and 5,641.88 ms in the final run. These times include
document generation. They are separate from page retrieval.

## Space performance

The [standard check](../physical-space-release.md#space-performance-check-after-each-change)
used the large Site and the separate populated API database. The saved
reference used Chrome 159.0.8154.108. The local version was 159.0.8154.113.
The runner rejected that comparison. The initial report is in
`.runtime/space-performance/reasons-164/summary.json`. All 3,792 API
samples and all 54 tab changes took less than three seconds. The runner
removed all three databases.

The next two runs used Chrome 159.0.8154.113 on the same eight-core Mac,
PostgreSQL 18.4 without JIT and one client. Each run used 78,524 spaces
in the large Site. The separate API fixture had 105 Sites, 51,003
aggregations and 153,009 records. The reference used an archive of
`9ad26e64`. The runner removed all six disposable databases.
See `reasons-164-reference` and `reasons-164-comparison` under
`.runtime/space-performance/`. Each directory includes the raw samples,
host load, plans, summary and cleanup records.

| Run | Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | --- | ---: | ---: | ---: | ---: |
| Initial | API | 3,792 | 19.36 | 63.63 | 2,223.73 |
| Initial | Tab change | 54 | 87.5 | 210 | 272 |
| Reference | API | 3,792 | 16.60 | 61.14 | 2,482.33 |
| Reference | Tab change | 54 | 62.5 | 110 | 215 |
| Comparison | API | 3,792 | 16.60 | 58.44 | 1,984.20 |
| Comparison | Tab change | 54 | 63 | 99 | 132 |

The paired comparison failed two median checks. Each group had three
reader samples. No sample exceeded three seconds. The result and access
checks passed. The measurements do not establish the cause of the increase.

| Operation | Reference median (ms) | Comparison median (ms) | Increase (ms) | Comparison maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Site capacity | 34.12 | 135.17 | 101.05 | 137.81 |
| Site summary | 35.99 | 141.77 | 105.78 | 190.79 |

In the initial run, the corresponding medians were 28.95 and 30.46 ms.
A separate comparison of that run with the same Chrome reference found an
increase of 57.72 ms for `physical requests reject extension absent`.
The median of three samples was 78.50 ms. The reference median was 20.78 ms.
The paired run measured 28.99 ms. Keep all three runs for further analysis.
