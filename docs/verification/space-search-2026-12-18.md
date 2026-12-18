# Finder, inventory and Global Search performance

18 December 2026

The [measurement file](space-search-2026-12-18.json) gives the sample count,
median, 95th percentile and maximum in milliseconds. It lists each response
above three seconds. The tests use the nearest rank for the 95th percentile.
Each run used one client and a new disposable database on the same shared Mac.
The Mac had eight logical CPUs, macOS 15.6.1 and PostgreSQL 18.4.
LLVM JIT was unavailable. There was no JIT compilation time.
The tests ran in sequence. Other applications continued to run.
A difference in host load can affect elapsed times.

## Finder after a large load

The [Hierarchy wizard](../../backend/services/api/space_wizard_work.py)
and [Site import](../../backend/services/api/site_transfer.py) call
[the statistics update](../../backend/services/api/space_setup.py)
once after they verify the number of spaces. The threshold is 1,000 new
spaces. This threshold controls database maintenance only.

The controlled check held automatic analysis off the test tables with
transaction locks. The test released the lock on the spaces table and
called the same update as the application. The caller, data, page size
and API process stayed the same. Each page had three requests and a
limit of 50 items. The test verified every ID, its order and the total
on every page. It also checked a caller without access.

| Finder query | Matches | Requests per condition | Median before | Median after | p95 before | p95 after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Room 99 | 105 | 9 | 129.94 | 31.49 | 173.32 | 34.16 |
| BX000 | 263 | 18 | 128.20 | 31.92 | 175.38 | 34.23 |
| No match | 0 | 3 | 122.95 | 27.11 | 127.02 | 28.85 |

The estimate for the spaces table changed from 2 rows to 10,761 rows.
The old nested loop discarded 2,829,565 pairs. The new plan used a hash
join. Shared buffer hits for the box query decreased from 64,920 to 1,498.
The standard space benchmark already updates statistics before it starts
the timers. Its results measure performance with current statistics.

## Inventory

The [inventory queries](../../backend/services/api/physical_inventory.py)
use the [shared permission query](../../backend/services/api/dashboard_visibility.py).
They resolve the inherited sources first. The grant lookups use the IDs
of those sources. The checks for ownership, roles, clearance and both
box locations still apply.

The controlled check alternated the two query versions on the same
database. It changed their order on each round. Each version took a
new snapshot of 52 boxes and 56 aggregations and returned 25 items.
The snapshot count and the first page agreed in all 10 pairs.

| Inventory measurement | Before median | After median | Before p95 and maximum | After p95 and maximum |
| --- | ---: | ---: | ---: | ---: |
| API time | 42.85 | 24.55 | 46.18 | 29.96 |
| Database CPU time | 37.75 | 19.04 | 40.09 | 22.14 |

The old snapshot and page plans each read 52,052 aggregation grants.
The new plans used the existing grant index. The snapshot still read
51,059 rows in the separate physical claims check. The time for the
first scan includes work that the repeated scans can reuse.

## Global Search

The API matches the [fixed Global Search route](../../backend/services/api/main.py)
before it prepares unrelated routers. [Ranking](../../backend/services/api/search.py)
keeps the eligible record IDs and metadata scores in one batch for
combined searches. This removes a second join to the authorized records.
Each user still needs the same access before a file can affect
Global Search. The result limit stays at 1,000.

The [page query](../../backend/services/api/search_page.py) selects
the parsed query for the text configuration of each chunk. It limits
the grant lookup to the permission sources for the page and its parents.
The test includes file names, component text, metadata and restricted
resources.

### Standard search fixture

The fixture had 51,003 aggregations, 153,009 records, 306,018 chunks
and 175,269 audit events. Both runs used the same 120-second pause after
maintenance. There was no search warm-up. The median one-minute host load
was 19.9 before the change and 7.5 after it. These results include the
effect of the different loads.

The query `common OR universal` matched 204,012 items for the reader.
The first two first-page requests exceeded the limit in the earlier run.
The three times changed from 3,408.0, 3,487.6 and 2,386.3 ms to
2,241.2, 1,919.7 and 2,031.1 ms in run order.

| Measurement | Samples per run | Median before | Median after | Maximum before | Maximum after |
| --- | ---: | ---: | ---: | ---: | ---: |
| First page, 100 results | 3 | 3,408.0 | 2,031.1 | 3,487.6 | 2,241.2 |
| Ranking for the first page | 3 | 2,449.4 | 1,966.5 | 2,808.5 | 2,123.6 |
| Details for the first page | 3 | 197.6 | 25.6 | 945.4 | 56.0 |
| Subsequent pages, 100 results | 27 | 152.8 | 46.6 | 300.6 | 99.0 |
| First page, 10 results | 3 | 2,211.7 | 1,969.8 | 2,338.8 | 1,995.5 |
| First page, 25 results | 3 | 2,172.1 | 1,867.8 | 2,884.5 | 1,906.0 |
| All requests | 1,566 | 140.1 | 99.8 | 3,487.6 | 2,544.41 |

The route setup probe measured 261.17 ms in a separate earlier replay
and zero in the new run. The zero applies only to the setup of included
routers during this request. The first page plan read the chunk index
100 times. The earlier plan read it 3,000 times. The new plan used the
grant indexes for the aggregation and the default record grants.

The ranking plans produced all 306,018 chunk scores in one batch.
The final combined plan wrote 11,299 temporary blocks. The earlier replay
wrote 11,655. The plans were collected after the timers. They cannot
identify the cause of a delay in a particular earlier request.

All 1,566 responses passed. The 95th percentile decreased from 381.9
to 351.8 ms. All 222 saved sequences of IDs and scores matched the earlier
run. Two groups were slower in the separate audit check for a user without
access. The first page for records increased from 79.96 to 158.03 ms
at the median across three requests. The later pages increased from
68.37 to 127.16 ms across six requests. The second request at offset
50 took 2,544.41 ms. The timings do not establish a cause.

### Rejected ranking change

The first implementation kept the file ID and record ID in the hash table
for the join to the text chunks. The new table needed two batches.
The general search plan wrote 19,177 temporary blocks. The earlier replay
wrote 11,655. All 1,566 general search requests passed in that trial.
The larger text test exposed a regression. The first broad combined search
took 3,102.41 ms. Its file join wrote 43,047 temporary blocks. The final
version uses the file ID alone for this check. It joins the record ID
after it has reduced the text vector to a numeric score. The file join
then wrote one temporary block. The database memory settings did not change.

### Larger text fixture

The benchmark used 153,009 files and 180,630 chunks. There were
151,470 files with one chunk, 1,386 with ten and 153 with 100.
All chunk vectors used MAIN storage with LZ4 compression. The client used
the local HTTP server. All runs had a 60-second pause after maintenance,
three rounds, a page size of 100 and a result limit of 1,000. The median
one-minute host loads were 6.3 before the change, 6.8 in the rejected
trial and 7.8 in the final run.

| Request | Samples per run | Median before | Median after | Maximum before | Maximum after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Broad combined | 3 | 2,195.51 | 2,349.64 | 2,571.90 | 2,685.22 |
| Broad metadata | 3 | 816.23 | 727.68 | 1,475.66 | 748.33 |
| Broad word | 3 | 2,000.35 | 1,858.86 | 2,016.07 | 2,031.51 |
| Broad phrase | 3 | 2,187.76 | 2,006.43 | 4,813.78 | 2,103.52 |
| Broad AND | 3 | 2,114.69 | 2,020.18 | 2,198.23 | 2,071.06 |
| Broad NOT | 3 | 1,427.36 | 1,397.83 | 1,459.96 | 1,429.46 |
| All requests | 428 | 182.53 | 68.02 | 4,813.78 | 2,685.22 |

Before the change, page one of the third broad phrase search took
4,813.78 ms. Ranking took 4,550.74 ms of that time. In the final run,
all 428 responses passed. The 95th percentile decreased from 724.30
to 687.10 ms. All 51 saved rankings matched the earlier run.

The first page of the broad combined search was slower at the median.
The three times changed from 2,571.90, 2,195.51 and 2,114.60 ms to
2,349.64, 2,685.22 and 2,048.97 ms. The second run took 2,526.6 ms
in ranking. The median time for page details decreased from 221.4 to
142.9 ms. The monitor recorded file reads and temporary file writes.
These samples cannot establish a single cause for the timing difference.
The complete plan wrote 10,554 temporary blocks. The earlier plan wrote
10,910. The score producers ran at most once in each of the 17 plans.

## Standard space benchmark

The [previous run](space-three-2026-12-18.json) and the new run had the
same data profile. The median one-minute host load during the API suite
was 46.6 before and 7.5 after. The controlled tests above give a closer
comparison of the effect of the changes. All 1,821 API requests and 54
browser tab changes passed. No operation reached the regression threshold
against the previous run or the [original reference](space-three-reference-2026-12-18.json).

| API operation | Requests per run | Median before | Median after | p95 before | p95 after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Room 99 | 9 | 28.32 | 28.48 | 37.01 | 34.44 |
| BX000 | 18 | 28.07 | 30.66 | 30.15 | 36.89 |
| No match | 3 | 30.20 | 36.45 | 30.42 | 36.52 |
| First inventory freeze | 1 | 324.84 | 49.74 | 324.84 | 49.74 |
| Repeat inventory freezes | 2 | 55.61 | 37.01 | 57.36 | 39.35 |
| All inventory freezes | 3 | 57.36 | 39.35 | 324.84 | 49.74 |
| All space API requests | 1,821 | 7.46 | 8.14 | 45.11 | 40.07 |

The median snapshot time decreased from 32.45 to 23.65 ms. The median
query time for the first inventory page decreased from 16.97 to 7.55 ms.
The first freeze stays in the comparison. The maximum API response
decreased from 830.08 to 750.31 ms.

The separate Chrome fixture had a Site with 78,524 spaces and 76,800 slots.
Each cell gives the median time to complete a tab change across six visits
before and after the change. The tests used Chrome 159.0.8154.108 in English.

| Selection | Properties (ms) | Holdings (ms) | Event history (ms) |
| --- | ---: | ---: | ---: |
| Large Site | 79 → 88.5 | 85.5 → 62.5 | 52 → 65 |
| Room | 82.5 → 87.5 | 51.5 → 63 | 41 → 46 |
| Small Site | 58 → 66.5 | 60 → 64.5 | 48.5 → 66 |

## Verification and deployment

All 110 selected tests passed. The two warnings concerned deprecated
test client APIs. The [permission checks](../../backend/services/api/tests/test_dashboard_set_visibility.py)
compare the inventory and page queries with the canonical functions.
The [page tests](../../backend/services/api/tests/test_global_search_page_batch.py)
cover the order, scores and evidence for a file hit when the record has
no metadata search document. The [wizard tests](../../backend/services/api/tests/test_space_wizard_work.py)
and [import tests](../../backend/services/api/tests/test_site_transfer_work.py)
verify the table estimate after a successful operation.
The API authorization registry matched the registered routes.

The standard space run used the final space code. The later revision
changed only the file and metadata ranking query. Both search suites
ran again after this revision. The measurement file keeps the discarded
trial under `first_attempt`. The runners removed all 11 disposable databases,
including those from the runs above the time limit.

The local evidence is in `.runtime/six-impl/`. The `finder` directory
contains the paired check. The `space-after` directory contains the API
and browser reports. The `search-final` and `large-final` directories
contain the final timings, expected results, plans and cleanup records.
The directories `search-after` and `large-after` retain the rejected trial.
The earlier general search and space results remain in
`.runtime/space-three-search/` and `.runtime/space-three-after/`.
The large text baseline is in `.runtime/six-impl/large-before/`.

The read-only check of demo6 found an estimate of 78,527 rows for
`public.spaces` and four changes since analysis. The database role had
maintenance access. All four grant indexes were present. No migration
or data change was necessary. Load the updated API code to use the changes.
