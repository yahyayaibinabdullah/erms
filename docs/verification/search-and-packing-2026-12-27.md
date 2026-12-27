# Global Search and packing, 27 December 2026

## Scope

The [search specification](../../specs/full-text-search.md#reuse-of-work-in-one-submission)
and [SPM-04](../../specs/physical-records-and-space-management.md#pack-aggregations-from-box-details)
define the rules. The [test procedure](../search-performance.md#controlled-search-and-packing-checks)
gives the commands. The [previous report](physical-notice-groups-2026-12-27.md)
retains the six search failures and the two packing comparisons.

Use the reports in `.runtime/ranking-and-packing-20261227/` for the raw data.
The tests ran in sequence on a shared eight-core Mac with macOS 15.6.1 and
PostgreSQL 18.4. The server did not have LLVM JIT. There was no compilation
time. The tests did not change server settings, indexes or vector storage.
A single client ran each standard test. There was no other benchmark on
the host. Other applications remained active. Load is the one-minute
host load during the measurement interval. It does not measure database CPU.

## Implementation and checks

| Requirement | Change | Check |
| --- | --- | --- |
| Combined search | [Visibility](../../backend/services/api/dashboard_visibility.py) joins the resolved grant once for two independent permissions. [Ranking](../../backend/services/api/search.py) retains the numeric metadata score with a match. It checks the metadata of a file-only hit separately. | [Access](../../backend/services/api/tests/test_dashboard_set_visibility.py), [ranking](../../backend/services/api/tests/test_search_candidate_indexes.py) and the independent SQL results for the permitted and denied users. |
| Component search | Use the maximum matching score only when the term is positive and each parser returns at most one node. Retain the other calculation for phrases and exclusions. Check active content and permission before using a score. | Compare the full calculation with name-only, multi-file, multi-chunk, Arabic, English, French and negative cases. Check the rare queries for index use. |
| Packing | [Packing](../../backend/services/api/physical_packing.py) reads the movement fields for the set. It checks the selection again under lock. [Placement](../../backend/services/api/physical_placement.py) shares the descendant results within one movement. It returns only the ID for an intermediate update. | [Packing tests](../../backend/services/api/tests/test_physical_packing.py) cover retries, stale and restricted contents, inherited moves, rollback, capacity, reservations and movement events. |
| Evidence | The [stage timers](../../tools/search_benchmark_support.py) retain elapsed time and local backend CPU. The observer records waits, available memory and disk counters separately. | [Tool tests](../../tools/tests/test_controlled_performance.py) check that simultaneous requests do not share measurements. |
| Concurrency | [Controlled trials](../../tools/controlled_performance.py) start the two calls together. Each user has a separate session. | Compare the saved ranking with independent SQL. Check the membership before and after each save. |

## First search trial

The initial combined query joined the chunk vectors directly to the
permitted files. PostgreSQL carried 434 bytes per row into the grouping
operation. Its plan used 122,048 kB on disk for that operation. The
record branch read 31,634 temporary blocks and wrote 44,234. The
previous branch read 9,105 and wrote 10,986. The first combined call
took 5.3427 seconds. The ranking statement took 5.049 seconds and used
4.508 seconds of database CPU. Some samples showed temporary file writes
or data reads. None of the three statements showed a sampled lock wait.
The evidence identifies extra work in the query. Host load alone cannot
explain the difference.

The first trial passed the correctness checks. It failed the timing check.
It had 1,566 calls, a median of 124.90 ms, a p95 of 457.10 ms and a maximum
of 5,342.70 ms. Median load was 10.79. The following table gives every
call above three seconds. All were first pages for the permitted reader.

| Query | Seconds in call order |
| --- | --- |
| Combined, 100 rows | 5.3427, 4.9151, 4.3550 |
| Combined, 10 rows | 4.0530, 3.9962, 3.6626 |
| Combined, 25 rows | 3.0954, 3.3673, 3.0790 |
| Records, combined | 3.1301, 3.2052 |
| Records, location is null | 3.0695 |

The final query keeps the file ID and a numeric score at the boundary
before grouping. It retains the small indexed scan and the bulk scan.
It does not carry vectors into the grouping operation. The first trial
remains in `search/`. The final trial uses `search-final/`.

## Large documents

The large-text fixture used 51,003 aggregations and 153,009 records.
It had 151,470 files with one chunk, 1,386 with ten and 153 with 100.
All 428 calls met the limit. The median was 113.11 ms, p95 was
1,463.73 ms and the maximum was 2,640.11 ms. Median load was 7.51.
The three combined first pages took 2.6401, 2.3568 and 2.2498 seconds.
The content word took 1.7865, 1.5807 and 1.6363 seconds. The runner
checked the result IDs, scores and page sequence. It also checked the
number of executions of the score operations. See `large/` for the
plans, stage times and storage data.

## Final standard search

The fixture had 51,003 aggregations, 153,009 records and 306,018 chunks.
The combined and metadata criteria matched 204,012 resources each. The
content term matched 153,009 records. The saved cap was 1,000. All
1,566 calls met the three-second limit. The median was 94.20 ms, p95 was
377.30 ms and the maximum was 2,150.60 ms. The 222 received-result files
matched the previous release files byte for byte. The runner checked
each permitted and denied ranking and the page sequence.

| Reader, first page | Calls | Median, ms | p95, ms | Maximum, ms |
| --- | ---: | ---: | ---: | ---: |
| Combined, 100 rows | 3 | 1,854.70 | 2,150.60 | 2,150.60 |
| Combined, 25 rows | 3 | 1,880.50 | 1,892.30 | 1,892.30 |
| Combined, 10 rows | 3 | 1,884.10 | 1,908.20 | 1,908.20 |
| Metadata, 100 rows | 3 | 748.50 | 763.80 | 763.80 |
| Content, 100 rows | 3 | 1,195.80 | 1,236.70 | 1,236.70 |

The content plan read all 306,018 chunks once. The second full scan
did not run. The final combined record plan read 10,136 temporary blocks
and wrote 11,627. This removed most of the extra writes in the first
trial. It still wrote 641 more blocks than the previous release plan.
The three 100-row combined ranking statements used 1.825, 1.721 and
1.732 seconds of database CPU. The previous release used 5.390, 5.476
and 5.429 seconds. Median host load in the final run was 4.54, compared
with 10.79 in the first trial. These results do not isolate the effect
of the code from the change in host conditions.

## Regression tests

The first search checks passed 43 tests. The wider run passed 105 tests.
Two new checks failed during setup or comparison. The movement worker
could not create a new child. The test now adds that child separately.
The test filename needed a separate word for the filename-only match.
Both checks then passed on a new database. The wider set has 107
distinct passing checks across the two runs. The 12 tool tests passed.
The runners removed the three regression databases.

## Controlled search

The runner made 27 calls. Median host load was 4.90.
Each user made three calls per operation and size. Times are in milliseconds.
Each first page requested 100 results from the standard data set.

| Operation | Users | Size | Calls | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Combined | 1 | 100 | 3 | 2,025.05 | 2,098.61 | 2,098.61 |
| Content | 1 | 100 | 3 | 1,232.40 | 1,346.63 | 1,346.63 |
| Metadata | 1 | 100 | 3 | 777.28 | 815.16 | 815.16 |
| Combined | 2 | 100 | 6 | 2,383.53 | 2,516.57 | 2,516.57 |
| Content | 2 | 100 | 6 | 1,374.11 | 1,451.15 | 1,451.15 |
| Metadata | 2 | 100 | 6 | 804.44 | 863.19 | 863.19 |

All calls met the time limit.

## Controlled packing

The runner made 90 calls. Median host load was 4.95.
Each user made three calls per operation and size. Times are in milliseconds.
Each pair used different source boxes, roots and destinations. The trial used
boxes that had no Site limit to cover the full transaction limit of 100.

| Operation | Users | Size | Calls | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Packing preview | 1 | 1 | 3 | 55.28 | 91.63 | 91.63 |
| Packing save | 1 | 1 | 3 | 44.84 | 75.65 | 75.65 |
| Packing preview | 1 | 4 | 3 | 46.35 | 46.59 | 46.59 |
| Packing save | 1 | 4 | 3 | 33.59 | 38.11 | 38.11 |
| Packing preview | 1 | 10 | 3 | 57.86 | 64.62 | 64.62 |
| Packing save | 1 | 10 | 3 | 50.79 | 65.95 | 65.95 |
| Packing preview | 1 | 50 | 3 | 178.07 | 219.98 | 219.98 |
| Packing save | 1 | 50 | 3 | 178.37 | 190.50 | 190.50 |
| Packing preview | 1 | 100 | 3 | 317.56 | 363.69 | 363.69 |
| Packing save | 1 | 100 | 3 | 345.98 | 346.75 | 346.75 |
| Packing preview | 2 | 1 | 6 | 31.78 | 39.63 | 39.63 |
| Packing save | 2 | 1 | 6 | 23.60 | 27.30 | 27.30 |
| Packing preview | 2 | 4 | 6 | 47.28 | 54.52 | 54.52 |
| Packing save | 2 | 4 | 6 | 37.11 | 44.65 | 44.65 |
| Packing preview | 2 | 10 | 6 | 62.05 | 70.11 | 70.11 |
| Packing save | 2 | 10 | 6 | 53.81 | 55.25 | 55.25 |
| Packing preview | 2 | 50 | 6 | 198.42 | 204.79 | 204.79 |
| Packing save | 2 | 50 | 6 | 186.25 | 314.61 | 314.61 |
| Packing preview | 2 | 100 | 6 | 330.12 | 353.24 | 353.24 |
| Packing save | 2 | 100 | 6 | 325.46 | 345.27 | 345.27 |

All calls met the time limit.

## Space release check

The first attempt stopped before the packing measurements. The test
could not find its expected list of source boxes after the fixture
changed. The corrected test checks the expected order separately.
The runner repeated the complete procedure. See `spaces/` for the
incomplete attempt and `spaces-final/` for the completed comparison.

The API fixture had 105 Sites, 51,003 initial aggregations and 153,009
records. The two browser runs used the separate Site with 78,524 spaces
and 76,800 slots. Median load during the API measurements was 5.24.
All 386 groups matched the [reference profile](physical-request-pages-2026-12-27.md).
No median increased by both 50 ms and 30 percent. No response exceeded
three seconds. All times in the table are in milliseconds.

| Measurement | Calls | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Space API | 4,461 | 17.87 | 38.00 | 677.41 |
| Browser, complete | 54 | 62.50 | 87.00 | 97.00 |
| Four-item preview, permitted user | 3 | 57.16 | 70.98 | 70.98 |
| Four-item save, permitted user | 3 | 37.51 | 38.22 | 38.22 |

The four-item calls are part of the API total. The reference medians
were 223.46 ms for preview and 179.95 ms for save. The two previous
release attempts gave 292.54 and 303.08 ms for preview and 240.51
and 188.14 ms for save. The new trials did not replace those results.

## Cleanup and limits

The runners removed all 14 disposable databases. These include the
three regression databases, two standard search databases, the
large-text database, the two controlled databases and the six space
databases. No test used a persistent application database. No migration,
catalogue update or change to the server configuration is necessary.

The paired requests overlapped. All 117 controlled calls had stage
measurements and local database CPU times. The two-user trials measure
independent work on this host. They do not predict the capacity of a
production server or measure two workers changing the same box.
