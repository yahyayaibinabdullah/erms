# Immediate contents and group assignment, 29 December 2026

## Scope

[Revision 1.59](../../specs/physical-records-and-space-management.md) changes
the terminal preview and the manual group assignment controls. See the
[implementation record](../physical-space-implementation.md#revision-159).

Eight focused tests passed. The first Chrome attempt found that the Holdings
header omitted the hierarchy levels. The form now uses the Site information
from the tree. The next run passed. The final run passed all 18 checks in
English and Arabic. It included a 375-pixel viewport, an unsubmitted search
edit across pages, a scroll check, a change of operation, box disclosure,
aggregation details, movement review and confirmation. The server logged a
timer cancellation for a disconnected client. Chrome reported no browser errors.

## Conditions

The Mac had eight CPU cores, macOS 15.6.1 and Chrome 159.0.8154.113.
PostgreSQL 18.4 had no JIT support. There was no JIT compilation.
One API client used 105 Sites, 100 rooms per Site, 51,003 aggregations
and 153,009 records. The API fixture repeated each page three times.
The separate browser fixture included a Site with 78,524 spaces and
76,800 slots. Two Chrome sessions ran in sequence. No other test suite
ran during these measurements.

The limit was 3,000 ms for each interactive response. The comparison
flags a median increase of at least 50 ms and at least 30 percent.
Use the nearest rank for p95. The table shows the whole API run
and selected subsets. The two browser rows cover the same 54 selections.
The picker and immediate contents rows measure API responses for a user
with access. They exclude rendering time. The cases also check denied
access, page order, totals and continuation. New measurements have no
previous median for comparison.

## Stress case with 111 Site staff

The standard command completed the measurements. It returned an error
because the default reference used Chrome 159.0.8154.108. We kept this
result. We used the runner's profile and comparison functions with
`.runtime/space-performance/reasons-164-reference/summary.json` for the
same Chrome version and the same staff profile.

The median one-minute load was 7.5 during API measurement.
The runner compared 353 groups with the reference.
All samples met the three-second limit.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API requests | 4,950 | 16.91 | 38.99 | 757.08 |
| Tab selection to paint | 54 | 52.00 | 94.00 | 119.00 |
| Tab selection to completion | 54 | 60.00 | 99.00 | 119.00 |
| Selected Site | 3 | 13.30 | 17.19 | 17.19 |
| Browse shelves | 54 | 10.12 | 31.12 | 32.29 |
| Room search | 60 | 5.29 | 11.52 | 14.92 |
| Address search | 63 | 7.16 | 14.65 | 31.09 |
| Search with no match | 3 | 5.27 | 5.37 | 5.37 |
| Immediate boxes | 3 | 56.33 | 62.14 | 62.14 |
| Immediate aggregations | 36 | 41.79 | 52.91 | 57.51 |
| Recommend space for 40 boxes | 3 | 73.37 | 87.96 | 87.96 |

No median met both conditions for a regression.

## Representative case with two Site staff

The second run used the documented reference at
`.runtime/notice-profiles/team-reference/summary.json`. The two profiles
have different staff counts. Compare each with its own reference.

The median one-minute load was 7.0 during API measurement.
The runner compared 406 groups with the reference.
All samples met the three-second limit.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API requests | 4,950 | 15.21 | 46.44 | 1759.08 |
| Tab selection to paint | 54 | 59.00 | 174.00 | 272.00 |
| Tab selection to completion | 54 | 67.00 | 190.00 | 272.00 |
| Selected Site | 3 | 6.15 | 6.17 | 6.17 |
| Browse shelves | 54 | 6.21 | 28.65 | 30.28 |
| Room search | 60 | 4.40 | 7.98 | 10.29 |
| Address search | 63 | 6.14 | 15.53 | 28.90 |
| Search with no match | 3 | 5.09 | 5.22 | 5.22 |
| Immediate boxes | 3 | 47.27 | 52.71 | 52.71 |
| Immediate aggregations | 36 | 43.12 | 70.51 | 111.78 |
| Recommend space for 40 boxes | 3 | 58.25 | 61.46 | 61.46 |

No median met both conditions for a regression.

## Evidence and cleanup

The three placement attempts and the two benchmarks used nine separate
disposable databases. The runners removed all nine. The benchmarks used
private PostgreSQL servers. No test used demo6.

- `.runtime/assignment-redesign/placement-3/` contains the final Chrome checks and screenshots.
- `.runtime/space-performance/813efb003a52428dbf207ae2514e9874/` contains the original summary and the comparison in `same-profile.json`.
- `.runtime/assignment-redesign/team/` contains the representative run and its comparison.
- Each benchmark folder contains the API samples, expected results and plans in `api/space-tree.json`, the host observations and both tab reports.
