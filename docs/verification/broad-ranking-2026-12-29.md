# Broad search ranking, 29 December 2026

## Scope

The search checks followed the [space checks](selector-recovery-2026-12-29.md).
The local evidence directory is `.runtime/selector-recovery/`.
Each runner used a new private server and a disposable database.
The host had eight cores and ran macOS 15.6.1 on Apple silicon.
PostgreSQL 18.4 had no JIT support. JIT compilation took no time.
Each gate used one client. Each interactive request had a three-second
limit. The tables use the nearest rank for p95. The ranking comparison
ran after the timed requests. There was no change to application ranking.

## Standard search

The database had 51,003 aggregations, 153,009 records and 306,018 chunks.
The permitted reader matched all 204,012 resources for
`common OR universal`. The result cap was 1,000. The median one-minute
host load was 14.74. All rank, score, order, access and page checks passed.
The timing check failed. The table below retains the 11 slow responses.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All search checks | 1,590 | 129.35 | 674.40 | 5,516.90 |
| Ranked full-text search | 192 | 85.70 | 1,694.20 | 4,301.60 |
| Records and saved searches | 354 | 159.65 | 1,548.60 | 4,471.60 |
| Aggregations and saved searches | 354 | 96.25 | 450.60 | 1,427.80 |
| Child aggregations | 339 | 157.50 | 323.40 | 847.90 |
| Contained records | 273 | 101.10 | 210.80 | 338.60 |
| Global Search, first page | 12 | 3,097.30 | 5,516.90 | 5,516.90 |
| Global Search, cached page | 6 | 70.40 | 129.80 | 129.80 |
| Aggregation activity | 18 | 59.14 | 87.61 | 87.61 |
| Audit trail | 42 | 104.66 | 163.60 | 232.22 |

### Responses above three seconds

Times are in milliseconds. The SQL time is part of the response time.
Database CPU is part of SQL time. The records query includes the first
page. The content-only test did not capture separate SQL times.

| Access | Search | Page size | Run | Response | SQL | Database CPU |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| reader | Global broad combined | 100 | 1 | 3,800.9 | 3,412.9 | 2,737.1 |
| reader | Global broad combined | 100 | 2 | 3,519.4 | 3,390.7 | 2,690.8 |
| reader | Global broad combined | 100 | 3 | 4,301.6 | 4,117.6 | 3,508.0 |
| reader | Record list broad content | 100 | 1 | 4,471.6 | — | — |
| reader | Global global ui first | 10 | 1 | 5,516.9 | 5,371.0 | 3,922.7 |
| reader | Global global ui first | 10 | 2 | 4,807.4 | 4,724.3 | 3,800.5 |
| reader | Global global ui first | 10 | 3 | 5,090.1 | 5,021.6 | 3,871.3 |
| reader | Global global ui first | 25 | 1 | 4,612.3 | 4,480.7 | 3,641.8 |
| reader | Global global ui first | 25 | 2 | 3,997.4 | 3,890.1 | 3,402.1 |
| reader | Global global ui first | 25 | 3 | 3,965.7 | 3,895.0 | 3,474.4 |
| denied | Record list broad combined | 100 | 1 | 3,715.2 | 3,539.7 | 904.0 |

### Why first pages take longer

Each initial request must check access and rank all candidates before it
can select the first ten or 25. The plan checked 153,009 permitted records
and 51,003 aggregations. It scored 306,018 chunks once. It joined the
scores to the permitted files and calculated the maximum for each record.
The ordered list had 1,001 entries, including the check for another match.
Each subsequent page reused that list. The six cached pages took at most
129.8 ms.

The ranking stage accounted for more than 98 percent of each of the six
slow 10-row and 25-row first pages. Each ranking statement used 3.40 to
3.92 seconds of database CPU. The median host load during each of those
statements was between 22.0 and 25.3. During the 100-row ranking samples
it was 8.5 to 9.6. Even then, three combined requests took 3.52 to 4.30
seconds. The observer found file reads and temporary file writes. It saw
no lock waits in those statements. Elapsed time less CPU includes scheduling,
I/O and driver time. These measurements cannot separate each contribution.

The denied record request returned no hits. Its main statement took
3,540 ms with 904 ms of CPU. This is a different delay from the CPU cost
of scoring permitted hits. The saved record query took at most 2.17 seconds
in this run. It used the same ranking path as the ordinary record query.
The earlier 3.89-second saved request had no stage times. This run cannot
assign its delay to a specific stage.

## Paired ranking experiment

The [diagnostic](../../tools/compare_broad_ranking.py) replayed the captured
Global Search statement. The alternative kept the numeric materialization
step and calculated a maximum for each file before the record join.
Both methods used the same database and access rules. Four rounds used
alternating order. The two-reader checks used separate sessions for the
same reader account. Each pair started together. The test compared all
1,001 rows, including scores, order and page details. It checked the
application results separately against the independent reference results.
The comparison times include SQL and row transfer. They exclude the rest
of the HTTP request. They cannot replace the response checks.

### Standard corpus

| Method | Readers | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Median CPU (ms) | Median host load |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 1 | 4 | 3,610.70 | 3,940.60 | 3,940.60 | 2,915.42 | 15.21 |
| Group by file | 1 | 4 | 4,026.43 | 6,622.39 | 6,622.39 | 3,168.98 | 14.88 |
| Current | 2 | 8 | 6,315.34 | 10,008.28 | 10,008.28 | 4,323.54 | 17.30 |
| Group by file | 2 | 8 | 7,630.01 | 8,302.96 | 8,302.96 | 4,511.53 | 17.30 |

| Method | Readers | All elapsed times, in execution order for each method (ms) |
| --- | ---: | --- |
| Current | 1 | 3144.25, 3561.03, 3940.60, 3660.37 |
| Group by file | 1 | 4199.74, 3853.13, 6622.39, 3823.64 |
| Current | 2 | 6505.19, 6483.36, 6009.60, 6018.00, 10003.39, 10008.28, 6147.31, 6139.70 |
| Group by file | 2 | 8302.96, 8299.46, 4922.56, 4873.95, 7907.33, 7894.35, 7365.67, 7327.32 |

Grouping halved the number of scores in the intermediate result. Temporary
writes fell only from 11,537 to 11,228 blocks (90.1 to 87.7 MiB). The extra
grouping increased the elapsed median by 11.5 percent with one reader and
20.8 percent with two. It increased median CPU use in both cases.
With one reader, grouping was slower in all four rounds. With two readers,
each method won two rounds. The median of the four paired percentage
changes was only 0.6 percent. The ratio of overall medians is sensitive
to variable host load and does not establish a fixed penalty. The two plans
ran separately after the timed trials. Do not use one plan time to compare
the two methods.

## Large-text gate

The larger corpus had the same record and aggregation counts. It had
180,630 compressed chunks. Most files had one chunk. The outliers had
10 or 100. The tests used the existing storage policy and a page size of
100. The gate used a local HTTP server.

The median one-minute host load was 14.56. There were 12 responses above three seconds.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All responses | 428 | 164.31 | 960.94 | 7,500.42 |
| First page, reader | 51 | 472.22 | 6,039.30 | 7,500.42 |
| Cached pages | 360 | 149.38 | 447.25 | 778.67 |
| Denied | 17 | 64.87 | 1,423.46 | 1,423.46 |

| Access | Search | Run | Page | Response (ms) |
| --- | --- | ---: | ---: | ---: |
| reader | broad combined | 1 | 1 | 5,288.16 |
| reader | broad word | 1 | 1 | 5,314.26 |
| reader | broad and | 1 | 1 | 6,039.30 |
| reader | broad not | 1 | 1 | 4,350.00 |
| reader | broad phrase | 1 | 1 | 7,481.74 |
| reader | negative phrase | 1 | 1 | 7,500.42 |
| reader | broad not | 2 | 1 | 3,862.95 |
| reader | broad phrase | 2 | 1 | 4,682.13 |
| reader | broad combined | 2 | 1 | 4,264.32 |
| reader | broad and | 2 | 1 | 4,249.76 |
| reader | broad word | 2 | 1 | 3,087.68 |
| reader | negative phrase | 2 | 1 | 3,125.22 |

### Paired ranking on the large-text corpus

| Method | Readers | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Median CPU (ms) | Median host load |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 1 | 4 | 2,365.73 | 2,623.26 | 2,623.26 | 2,288.99 | 9.14 |
| Group by file | 1 | 4 | 2,354.10 | 2,948.79 | 2,948.79 | 2,289.48 | 9.13 |
| Current | 2 | 8 | 2,890.08 | 3,054.14 | 3,054.14 | 2,722.15 | 9.24 |
| Group by file | 2 | 8 | 3,160.44 | 3,879.76 | 3,879.76 | 2,932.20 | 9.44 |

| Method | Readers | All elapsed times, in execution order for each method (ms) |
| --- | ---: | --- |
| Current | 1 | 2607.81, 2123.66, 1883.17, 2623.26 |
| Group by file | 1 | 2022.63, 2015.54, 2685.56, 2948.79 |
| Current | 2 | 2953.64, 3054.14, 2949.59, 2952.32, 2657.68, 2659.85, 2827.97, 2830.58 |
| Group by file | 2 | 3565.48, 3572.60, 3879.76, 3877.99, 2750.38, 2755.39, 2750.91, 2752.69 |

Grouping changed the one-reader median by less than one percent. Each
method won two rounds. With two readers, grouping was slower in three
rounds. The median increased by 9.4 percent. Temporary writes increased
from 10,802 to 11,076 blocks.

The combined HTTP request took 5.29, 4.26 and 2.44 seconds. The ranking
step took 4.74, 3.98 and 2.27 seconds. It used 3.87, 3.81 and 2.20
seconds of database CPU. The median host loads during the three requests
were 14.8, 17.4 and 12.6. The slowest request in the gate used a negative
phrase. Ranking took 7.15 of its 7.50 seconds, including 5.20 seconds of
database CPU. All checks of access, scores, order and pagination passed.

## Decision and follow-up

Keep the current query. Both plans score each chunk once. The extra
grouping step adds a five-batch hash aggregate. The record aggregate
still needs five batches. The extra work does not remove the scans of
the metadata, the access checks or the score calculations. The paired
test shows no consistent improvement. The host adds variability. It
cannot explain all of the CPU time spent on the first pages.

For the next trial, measure the cost of each materialized record set
and the two-batch joins for eligible files and authorized records.
Test smaller intermediate rows and reuse the permitted file mapping.
Keep the score boundary, the current content checks and the checks on
each component. Verify both selective and broad queries, exclusions,
ties, users without access and the complete cached rankings. Keep the
three-second limit. The database must rank all permitted matches before
it applies the cap.

An independent agent checked the final SQL, settings, plans and results.
All 48 diagnostic executions returned the same ordered rows as the control
for their corpus. The standard and large-text runners each removed their
database. See `search/` and `large/` in the evidence directory. Each
contains `results.json`, `environment.json`, `ranking-comparison.json`,
the plans, the expected results and `cleanup.json`.
