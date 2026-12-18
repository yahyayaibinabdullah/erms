# Six-box placement preview, 17 December 2026

This check covers [space eligibility](../../specs/physical-records-and-space-management.md#4-space-attributes-and-eligibility--spm-03),
inherited locations (SPM-04), and bulk movement (SPM-05).

## Cause and change

The API tries the six moves in a transaction. It runs the deferred checks
before it returns the preview and rolls the transaction back. Earlier plans
for the capacity summary did not include those checks.

The physical data changed after PostgreSQL collected statistics. In the
slow plan, the security check read all aggregations for each destination.
The worker badge changes did not add a step to the preview.

[Migration 154](../../database/migrations/154_space_load_validation.sql)
checks the current location and the assigned location first. A shelf with
only a reservation still needs all load checks. If neither location has a
direct match, no child can inherit that shelf. The function returns at
that point. For other shelves, it carries the medium and security level
with the affected units. It keeps the checks for records, physical
disposition, capacity and box policy.

## Empty shelves with old statistics

The diagnostic used the same six empty shelves and the same database for
both functions. It used the previous function in the temporary schema.
The data included 51,003 initial aggregations, 56 packed aggregations and
100 children. It used a sample near the upper end of the earlier estimates
for the number of children. This diagnostic measures table reads.

| Statistics | Function | Sequential scans of aggregations | Aggregation rows read by sequential scans | Record rows read |
| --- | --- | ---: | ---: | ---: |
| Before refresh | Previous | 18 | 306,966 | 0 |
| Before refresh | Migration 154 | 0 | 0 | 0 |
| After refresh | Previous | 18 | 18 | 0 |
| After refresh | Migration 154 | 0 | 0 | 0 |

The [table counters](space-load-row-check-2026-12-17.json) show six full
scans of 51,159 rows, plus 12 other row reads for the old plan.
The new check fetched no table rows through the indexes. It still used
the indexes to check both location columns. These counts apply only to the
load check for the six empty shelves. They exclude the rest of the request.

The [benchmark](../../tools/physical_movement_performance.py) measures
the difference in table counters immediately before and after the checks.
The connection can retain earlier counts across a commit. It repeats the
check after it collects statistics for the populated placement tables.
It then times the same requests as the original benchmark.

## Upgrade and correctness

The [release rehearsal](../../tools/check_physical_space_release.py) compared
a fresh installation with a populated upgrade from migration 134 through
154. Both passed. The normalized schema definitions matched.
The [placement tests](../../backend/services/api/tests/test_physical_placement.py)
check current and assigned shelves separately. They include a child that
inherits both locations and a physical record inside that child.

The first test run passed 78 of 80 cases. The new test needed a correction
to its data. The barcode test needed the SVG converter on the command
path. Both cases passed on a new disposable database after these
corrections. All seven tests for the benchmark runner passed.

## Space performance

The [space benchmark report](space-load-2026-12-17.json) uses the
[original baseline](space-compact-grid-2026-12-16.json). One client ran
on macOS 15.6.1 with eight ARM CPU cores, PostgreSQL 18.4 without JIT,
and Chrome 159.0.8154.59 in English. No other test suite ran during
the measurements.

The API test used 105 Sites, 51,003 initial aggregations and 153,009
records. Each of the two browser runs used a separate database. Each
run included a Site with 78,524 spaces and 76,800 slots, a Room and
a small Site. The runner removed all three databases.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 1,819 | 13.25 | 68.13 | 1,291.96 |
| Six-box placement preview | 3 | 85.77 | 87.34 | 87.34 |
| All browser tabs, complete | 54 | 73.00 | 117.00 | 150.00 |
| Large Site, Properties, first paint | 6 | 64.50 | 100.00 | 100.00 |
| Large Site, Properties, complete | 6 | 104.50 | 150.00 | 150.00 |
| Large Site, Holdings, complete | 6 | 98.00 | 135.00 | 135.00 |
| Large Site, Event history, complete | 6 | 62.50 | 84.00 | 84.00 |

The three preview times were 85.77, 83.53 and 87.34 ms. The
[two previous runs](worker-badges-2026-12-17.md) had medians of 153.29
and 128.19 ms. The new median is still 14.66 ms above the original
71.11 ms baseline. The runner flags a median increase of at least
50 ms and at least 30 percent. None of the 192 comparisons met both
conditions. No sample exceeded three seconds.
