# Placement, inventory and movement checks

18 December 2026

## Changes

* **Benchmark.** The [runner](../../tools/check_space_performance.py)
  uses statistics from the populated test data. It reports the first
  request and the subsequent requests separately. The comparison still
  includes all requests. It records host load, database maintenance,
  wait samples and route setup. It saves the parameters and collects
  execution plans after the timed requests.
* **Place search.** The [location selector](../../backend/services/api/physical_placement.py)
  selects the permitted Sites and their hierarchy levels first. Each child
  has the same hierarchy as its parent. The database enforces this rule.
  The selector applies the filters and storage order before it selects a page.
  It uses the same claim calculation as Storage capacity. It checks each
  location with an explicit claim once. It counts a claim for both locations
  only once at the same shelf. A box can occupy a slot or reserve it.
  A restricted claim hides the available count. An unlimited shelf has no
  numeric limit.
* **Freeze room inventory.** The [inventory query](../../backend/services/api/physical_inventory.py)
  checks only places with a current claim for inherited contents. It selects
  the boxes in the room for the snapshot. It selects boxes by ID for the scan
  list. Each statement checks each applicable Site once for box access.
  Both box locations must pass the check. A box without a location requires
  access to its Site or, before registration at a Site, its registering role.
  The scan list checks access again on each request. Aggregation access and
  the checks on historical evidence remain separate.
* **Inherited location preview.** The [movement preview](../../backend/services/api/physical_placement.py)
  calculates the changes and view permissions once. The first 50 visible
  entries and the visible count use that result. The review token includes
  every change, including a change outside the page or without view access.
  The order and inputs to the digest stay the same. Confirmation checks the
  token again under the existing locks and rejects a move of protected items.

These changes require the new API code. They require no database migration,
new setting, permission change or change to the data in demo6.

## Correctness

The [new tests](../../backend/services/api/tests/test_physical_space_batches.py)
compare the selector with the database capacity function. They check a box
with two locations, a hidden claim, a shelf with no limit, a claim at the
same shelf twice and access after revocation at the other Site. They also
compare the review token with the previous calculation for visible and
hidden children. The [benchmark tests](../../tools/tests/test_check_space_performance.py)
check that the first call remains in the timing test.

The first run had four selector failures. PostgreSQL rejected a direct
conversion from Boolean to bigint. The corrected expression uses an integer.
All 84 tests passed after the correction. The selection included placement,
the scanner, bulk changes, box registration, space permissions and the
benchmark tests. After the last change to the Site filter, all 15 selected
checks passed. The authorization registry matched the registered routes.
All test databases were removed.

## Measurement method

The tests used one client at a time on a shared Mac with eight logical CPUs,
macOS 15.6.1 and PostgreSQL 18.4. PostgreSQL had no LLVM JIT support.
The API times include authentication, database work and response generation.
The measurements use milliseconds and the nearest rank for the 95th percentile.
They do not include network transit to a remote server.

The [release procedure](../physical-space-release.md#space-performance-check-after-each-change)
describes the disposable databases, statistics updates, thresholds and
browser checks. The API fixture starts with 51,003 aggregations and 153,009
records. It has 105 Sites, 100 rooms per Site and 263 boxes. The test adds
56 packed aggregations and then 100 children before the movement preview.

| Operation | Request and result |
| --- | --- |
| Place search | Find shelves with Site code `ST1` and text `ST1/RM1/SH`. Check all 105 shelves in five pages of up to 25. |
| Freeze room inventory | Scan the room with its 105 shelves. Check the 52 boxes and 56 aggregations. Include the first 25 results. |
| Inherited location preview | Change the current location of the parent. Check the first 50 of the 100 affected children and the total. |

## Comparison on one database

The [paired measurements](space-three-replay-2026-12-18.json) used four
separate API processes in this order. The first used the previous code,
the next two used the new code, and the last used the previous code.
All processes used the same stored data after the addition of the 100
children. Each process used six rounds and reversed the request order
on alternate rounds. Each inventory used a new scan session.

All 168 responses passed the checks. Response hashes matched for each page
and operation. The comparison included the preview token. For inventory it
compared the visible items, count, page flag, step, access flag and address.
It excluded the session ID. Each time includes the measurement probes.
This comparison reduces the effect of changes in host load between runs.

| Operation | Version | Samples | Median | 95th percentile | Maximum | Median after first call per process |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Place search | Before | 60 | 71.03 | 103.66 | 223.09 | 70.72 |
| Place search | After | 60 | 13.26 | 39.67 | 157.56 | 12.98 |
| Freeze room inventory | Before | 12 | 95.11 | 127.21 | 127.21 | 92.80 |
| Freeze room inventory | After | 12 | 53.02 | 100.78 | 100.78 | 52.16 |
| Inherited location preview | Before | 12 | 66.58 | 369.88 | 369.88 | 66.22 |
| Inherited location preview | After | 12 | 42.49 | 308.07 | 308.07 | 39.82 |

## Standard space benchmark

The [reference](space-three-reference-2026-12-18.json) and the
[final run](space-three-2026-12-18.json) use the updated statistics and
the same requests. They include all first calls. Each run made 1,821
API requests. The median one-minute host load during the API test was
8.3 before the changes and 46.6 after them. Compare the results on one
database above when you assess the effect of the code change.

| Operation | Version | Samples | First | Median | 95th percentile | Maximum | Median of subsequent calls |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Place search | Before | 15 | 137.30 | 72.30 | 137.30 | 137.30 | 72.17 |
| Place search | After | 15 | 47.40 | 9.58 | 47.40 | 47.40 | 9.56 |
| Freeze room inventory | Before | 3 | 148.53 | 116.33 | 148.53 | 148.53 | 114.20 |
| Freeze room inventory | After | 3 | 324.84 | 57.36 | 324.84 | 324.84 | 55.61 |
| Inherited location preview | Before | 3 | 412.32 | 86.00 | 412.32 | 412.32 | 76.68 |
| Inherited location preview | After | 3 | 341.07 | 125.61 | 341.07 | 341.07 | 85.44 |

The final API median was 7.46 ms, the 95th percentile was 45.11 ms and the
maximum was 830.08 ms. No API sample exceeded three seconds. The preview
median increased by 39.61 ms. This is less than the 50 ms increase required
for a comparison failure. The first freeze took 324.84 ms. The next two
freezes took 57.36 and 53.87 ms. The longer first freeze and the increase
in the preview median did not repeat in the comparison on one database.

The plan checks used the first request parameters after measurement.

* The shelf selector scanned the spaces table 104 times for selection
  and 26 times for capacity before the change. The final plan scanned
  the table once. The capacity calculation used the selected page.
* The first inventory page used the primary key to select the 52 boxes.
  The snapshot and the first page each checked one Site for the box set.
  Both kept the separate aggregation grants.
* The preview produced the 100 affected rows once. The old plan read the
  aggregations and grants for the page and again for the digest. The new
  plan reads them once. The first request also included 248.84 ms of route
  setup before the change and 213.79 ms after the change.

The wait samples show no database wait event during the first freeze or
the second preview in the final run. The monitor samples every 100 ms.
This does not exclude shorter waits or a scheduling delay. The reference
SQL timer could include the wait monitor's own queries. The final SQL timer
excludes them. This affects the diagnostic SQL total only. The request
times in the table use the complete elapsed time in both runs.

### Browser measurements

Each version used two fresh databases for Chrome 159.0.8154.108.
Each database had a Site with 78,524 spaces and 76,800 slots.
The test opened Properties, Holdings and Event history at the Site,
one Room and a small control Site. No other test suite ran at the same
time. Each version had six clicks per tab at each location.

| Measurement | Version | Clicks | Median | 95th percentile | Maximum |
| --- | --- | ---: | ---: | ---: | ---: |
| First paint | Before | 54 | 59 | 118 | 162 |
| First paint | After | 54 | 50 | 153 | 288 |
| Complete tab | Before | 54 | 68 | 118 | 162 |
| Complete tab | After | 54 | 59 | 166 | 288 |

The completion median decreased for all nine groups. The slowest clicks
took longer in the final run. No browser or API group failed the standard
comparison. No sample exceeded three seconds. Each run removed its API
database and both browser databases.

## Original API workload

The [original workload comparison](space-three-legacy-2026-12-18.json)
uses the [earlier reference](space-wizard-action-reference-2026-12-18.json).
It keeps the earlier data preparation, request order and sample counts.
The plan collector recognizes the combined preview query. A first attempt
stopped because the collector could not find the old SQL text. The next
run showed that the first selector change still scanned the spaces table
104 times. PostgreSQL joined all hierarchies that ended at Shelf. The final
query reads the levels from the selected Site before it selects shelves.

The final run had 1,819 samples. The median was 10.62 ms, the 95th percentile
was 64.36 ms and the maximum was 847.21 ms. Four groups failed the comparison.
The median one-minute host load was 40.0. The reference had a load of 7.7.
These conditions and the single freeze sample limit the conclusions from
this comparison. The finder SQL did not change.

The table shows the three operations from the [first test](space-box-metadata-2026-12-18.json)
and the [repeat test](space-box-metadata-repeat-2026-12-18.json) before
the changes. It includes the final run with the same request counts.
Each value is a median in milliseconds. Each freeze has only one sample.

| Operation | Samples per run | First test | Repeat test | Final run |
| --- | ---: | ---: | ---: | ---: |
| Place search | 15 | 131.96 | 137.01 | 10.20 |
| Freeze room inventory | 1 | 214.96 | 233.58 | 262.35 |
| Inherited location preview | 3 | 141.42 | 135.14 | 72.75 |

The four failures below use the original reference.

| Failed group | Samples | Reference median | Final median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Finder, repeated room names | 9 | 42.96 | 152.01 | 273.23 | 273.23 |
| Finder, boxes | 18 | 46.36 | 131.52 | 192.51 | 192.51 |
| Finder, no match | 3 | 45.33 | 131.50 | 132.34 | 132.34 |
| Freeze room inventory | 1 | 125.18 | 262.35 | 262.35 | 262.35 |

## General search

The [general search check](space-three-search-2026-12-18.json) passed all
result checks and failed the time limit twice. The first page of
`common OR universal` across metadata and file text took 3,408.0 ms and
3,487.6 ms on the first two submissions. The query matched 204,012 items.
The test checked the first 1,000 results in pages of 100. Across 1,566
responses the median was 140.10 ms, the 95th percentile was 381.90 ms and
the maximum was 3,487.60 ms. The fixture had 306,018 text chunks.
The test waited 120 seconds after maintenance. The correctness suite
finished during the first part of this run. The median one-minute host
load was 19.9. These measurements do not establish the cause of the
two delays. No general search SQL changed.

## Local evidence

The `.runtime/space-three-before/` and `.runtime/space-three-after/`
directories contain the requests, plans, host samples and browser logs.
The `.runtime/space-three-legacy-3/` directory contains the original
workload and the comparison on one database. The general search data
is in `.runtime/space-three-search/`. The runners removed the disposable
databases, including those from the failed attempts. The local evidence
directories are outside version control.
