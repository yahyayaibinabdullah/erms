# Box recommendations and search, 28 December 2026

## Scope and checks

- [Space management 1.58](../../specs/physical-records-and-space-management.md) covers the box list, movement rights and capacity. See `physical_bulk.py`, `physical_runs.py`, `physical_packing.py`, `test_physical_bulk.py` and `test_physical_packing.py`.
- [Advanced Search 1.5](../../specs/advanced-search.md) covers empty and nonempty locations. See `search_projections.py`, `search_cache.py`, `search.py` and `test_tab_search_cache.py`. The cases include a hidden override, a box that awaits placement and a saved page.
- [Full-text search 0.49](../../specs/full-text-search.md) covers the metadata and file scores. See `search.py` and `test_search_candidate_indexes.py`. The tests check multiple files, an exclusion, different languages and a file name match.
- The [search procedure](../search-performance.md#competing-database-reads) and [space procedure](../physical-space-release.md#space-performance-check-after-each-change) apply. See `tools/read_performance.py` and `tools/tests/test_controlled_performance.py`.

## Conditions

The host had eight Apple silicon cores, macOS 15.6.1 and PostgreSQL 18.4.
JIT was unavailable. There was no JIT compilation. This result does not
measure compilation on a server with LLVM. Each test used a new database
from the canonical schema. The read-only check on demo6 found migration
169. This change does not require a migration. No test used demo6.

Times are in milliseconds. The limit is 3,000 ms per interactive request.
The p95 uses the nearest rank. For three samples it equals the maximum.
The runs used the same host at different times. The background load varied.
Do not attribute all differences between runs to a code change.

The [previous check](request-read-performance-2026-12-28.md) had 11 slow
responses. Nine were first pages for `common OR universal`. Two were first
pages for records with an empty current location. The 40-box median was
513.84 ms. The original two-person Site reference median was 312.30 ms.

The search checks used one API client and separate permitted and denied
accounts. The base data had 51,003 aggregations and 153,009 records.
The standard fixture had 306,018 chunks. The large-text fixture had
180,630 chunks. It had 151,470 files with one chunk, 1,386 with ten and
153 with 100. Both checks used a 60-second pause after the load and no
search warm-up. They retained the first request. The maximum saved list
size was 1,000. Each check used independent expected results.

## First measurements

The first version attached the record ID to the chunk before it calculated
the score. This avoided a second join. It also increased the width of the
file map from eight bytes to 16 bytes. The large-text plan used two hash
batches. PostgreSQL wrote 53,104 temporary blocks for the ranking query.
The first large-text ranking took 3,472.56 ms and used 2,716.12 ms of
database CPU time. The slow standard ranking took 3,261.33 ms and used
2,642.04 ms of database CPU time. These samples failed the time limit.

The revised query reduces each vector to a numeric score before it joins
the file ID to the record ID. It uses the exact permitted file count and
document count to detect full coverage. A partial set still requires a
membership check. The final join uses the permitted file map in all cases.
The metadata calculation for a file-only hit still applies. The search
limit, result order, permissions and storage policy did not change.

### First standard run

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| All samples | 1,590 | 101.45 | 504.40 | 3,341.20 | 1 |
| Global | 192 | 47.15 | 1,109.10 | 2,284.20 | 0 |
| Audit | 42 | 68.31 | 91.63 | 101.86 | 0 |
| Global UI | 18 | 837.75 | 3,341.20 | 3,341.20 | 1 |
| Tab | 708 | 97.40 | 545.30 | 1,974.90 | 0 |
| contained-records | 273 | 99.90 | 185.20 | 258.30 | 0 |
| child-aggregations | 339 | 137.40 | 189.40 | 329.20 | 0 |
| Activity | 18 | 16.78 | 70.45 | 70.45 | 0 |
| Combined, 100 (first page) | 3 | 2,204.70 | 2,284.20 | 2,284.20 | 0 |
| Combined, 10 (first page) | 3 | 2,983.60 | 3,341.20 | 3,341.20 | 1 |
| Combined, 25 (first page) | 3 | 2,361.80 | 2,398.70 | 2,398.70 | 0 |
| Empty current location, 100 (first page) | 3 | 484.80 | 545.30 | 545.30 | 0 |

The one-minute host load ranged from 7.79 to 12.96. The median was 9.90.

All samples above three seconds follow. Repetition numbers start at one.

- reader global_ui_first, limit 10, repeat 2 — 3,341.20 ms

### First large-text run

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| All samples | 428 | 69.22 | 828.59 | 3,783.43 | 1 |
| Reader | 411 | 66.55 | 783.98 | 3,783.43 | 1 |
| Denied | 17 | 71.90 | 1,517.88 | 1,517.88 | 0 |
| Combined (first page) | 3 | 2,892.33 | 3,783.43 | 3,783.43 | 1 |

The one-minute host load ranged from 10.02 to 21.20. The median was 13.09.

All samples above three seconds follow. Repetition numbers start at one.

- reader broad_combined, repeat 1, page 1 — 3,783.43 ms

## Final large-text run

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| All samples | 428 | 65.53 | 785.94 | 2,840.70 | 0 |
| Reader | 411 | 64.90 | 775.84 | 2,840.70 | 0 |
| Denied | 17 | 66.16 | 1,427.17 | 1,427.17 | 0 |
| Combined (first page) | 3 | 2,075.81 | 2,840.70 | 2,840.70 | 0 |

The one-minute host load ranged from 4.91 to 7.71. The median was 5.88.

The first ranking statement read 9,511 and wrote 10,794 temporary
blocks. The first version read 51,820 and wrote 53,104. Both returned
the same expected results. The first ranking time decreased from
3,472.56 to 2,578.96 ms. Database CPU time decreased from 2,716.12
to 1,976.52 ms. The host load also decreased.

The first ranking plan scored 180,630 chunks for 153,009 eligible
files. It used 153,009 record and 51,003 aggregation metadata hits.
None of the chunk, file or metadata score stages ran more than once
in any of the 68 captured plans. The separate plan checks also passed
for the partial match with an exclusion and the selective phrases.

## Controlled reads

One API client used a new tab for each first page. It checked the returned
page and all 1,000 saved IDs and scores. For boxes, it checked ten ordered
sets of 40 destinations. One box held all 56 members. The other 39 boxes
were empty. The test reversed the order of the load conditions on each
repetition. It kept all samples. The expected search results were computed
before the timed calls. There was no 60-second pause in these short tests.

The four extra read-only sessions repeatedly calculated the sum of all
aggregation IDs. This test measures competition for resources. It does
not represent four staff members. The same three-second limit applies.

### Boxes

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| 40 boxes, 0 readers | 3 | 87.80 | 184.73 | 184.73 | 0 |
| 40 boxes, 4 readers | 3 | 132.57 | 205.55 | 205.55 | 0 |

The one-minute host load ranged from 10.57 to 11.06. The median was 11.06.

### Search

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| Combined, 10, 0 readers | 3 | 1,825.70 | 1,941.73 | 1,941.73 | 0 |
| Combined, 25, 0 readers | 3 | 1,870.58 | 2,257.05 | 2,257.05 | 0 |
| Combined, 100, 0 readers | 3 | 1,900.14 | 1,952.20 | 1,952.20 | 0 |
| Empty location, 100, 0 readers | 3 | 582.74 | 1,532.06 | 1,532.06 | 0 |
| Combined, 10, 4 readers | 3 | 2,667.35 | 2,712.66 | 2,712.66 | 0 |
| Combined, 25, 4 readers | 3 | 2,870.01 | 3,314.29 | 3,314.29 | 1 |
| Combined, 100, 4 readers | 3 | 2,617.36 | 3,008.24 | 3,008.24 | 1 |
| Empty location, 100, 4 readers | 3 | 777.44 | 984.88 | 984.88 | 0 |

The one-minute host load ranged from 7.24 to 8.80. The median was 8.40.

All samples above three seconds follow. Repetition numbers start at one.

- combined 25, repeat 3, readers 4, index 21 — 3,314.29 ms
- combined 100, repeat 3, readers 4, index 22 — 3,008.24 ms

Median host idle time during the nine combined requests decreased from
44.2% to 2.5% with the four readers. Median ranking time increased from
1,841.14 to 2,637.61 ms. Median database CPU time for ranking increased
from 1,755.39 to 2,297.27 ms. The two slow calls spent 3,277.4 and
2,907.5 ms in ranking. The load affected both CPU time and elapsed time.
It does not explain all changes between different releases.

## Final standard search run

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| All samples | 1,590 | 85.30 | 339.80 | 2,709.90 | 0 |
| Global | 192 | 42.15 | 735.60 | 2,666.10 | 0 |
| Audit | 42 | 52.75 | 83.93 | 91.07 | 0 |
| Global UI | 18 | 616.45 | 2,709.90 | 2,709.90 | 0 |
| Tab | 708 | 77.50 | 460.50 | 1,682.30 | 0 |
| contained-records | 273 | 77.90 | 136.30 | 150.90 | 0 |
| child-aggregations | 339 | 111.80 | 149.40 | 222.10 | 0 |
| Activity | 18 | 9.29 | 80.04 | 80.04 | 0 |
| Combined, 100 (first page) | 3 | 2,167.70 | 2,666.10 | 2,666.10 | 0 |
| Combined, 10 (first page) | 3 | 1,987.30 | 2,044.80 | 2,044.80 | 0 |
| Combined, 25 (first page) | 3 | 2,090.10 | 2,709.90 | 2,709.90 | 0 |
| Empty current location, 100 (first page) | 3 | 478.70 | 494.70 | 494.70 | 0 |

The one-minute host load ranged from 6.02 to 9.50. The median was 7.54.

All 1,590 responses passed the correctness and time checks. The four
first-page rows are subsets of the other rows. The combined query
matched 204,012 resources. The ranking plan scored 306,018 chunks once.
It returned the highest score for each of 153,009 eligible records.
The matching metadata supplied the metadata scores for these records.
The separate file-only metadata calculation returned zero rows.

Across the nine broad first pages, median time in the ranking statement
was 2,011.67 ms. Median database CPU time was 1,884.45 ms. The earlier
release run measured 3,897.20 and 3,586.37 ms. Median host load was 10.48
in the earlier run and 7.54 in this run.

The following plans ran separately from the timed API calls. Each row
shows the root counters. Do not add the work of a parent to its children.

| Query and version | Temporary blocks read | Temporary blocks written | Shared buffer hits |
|---|---:|---:|---:|
| Combined ranking, earlier release | 10,371 | 11,915 | 166,758 |
| Combined ranking, first attempt | 17,752 | 19,371 | 166,631 |
| Combined ranking, final | 9,921 | 11,539 | 166,738 |
| Empty current location, earlier release | 3,910 | 4,941 | 1,841,626 |
| Empty current location, final | 1,990 | 3,018 | 618,247 |

The empty-location plan resolved the visible location set once. It had
no visible locations in this fixture. It checked all 153,009 candidate
records before it selected the page. This fixture does not measure a
fully occupied hierarchy. The separate space run uses populated Sites.

## Space release checks

The API test used 105 Sites with 100 rooms each. The normal Site team
had two staff members after the selector test. The 40-box selection
included one box with 56 members and 39 empty boxes. Each release run
used one API client and two separate Chrome sessions. Each browser
fixture had a Site with 78,524 spaces. No other test suite ran during
the browser checks. The three browser rows measure the same 54 actions.
The API recommendation rows are subsets of the API samples.

The comparison uses the original two-person reference in
`.runtime/notice-profiles/team-reference/summary.json`. It flags a
median increase of at least 50 ms and at least 30 percent. The
individual three-second limit also applies to every group.

### First release run

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| Space API | 4,707 | 15.75 | 40.90 | 839.94 | 0 |
| Browser selected | 54 | 15.00 | 25.00 | 60.00 | 0 |
| Browser paint | 54 | 49.00 | 86.00 | 227.00 | 0 |
| Browser complete | 54 | 55.00 | 86.00 | 227.00 | 0 |
| API/denied/contiguous recommendations | 3 | 2.97 | 3.10 | 3.10 | 0 |
| API/denied/recommend 40 boxes with 56 members | 3 | 2.94 | 3.30 | 3.30 | 0 |
| API/reader/contiguous recommendations | 18 | 13.48 | 16.29 | 16.29 | 0 |
| API/reader/recommend 40 boxes with 56 members | 3 | 59.82 | 64.64 | 64.64 | 0 |

The one-minute host load ranged from 9.64 to 89.51. The median was 20.53.

The release check compared 406 groups. It flagged 1 group.

| Group | Calls | Reference median | Median | p95 | Maximum |
|---|---:|---:|---:|---:|---:|
| API/reader/physical requests acknowledge selection | 3 | 42.56 | 93.00 | 104.72 | 104.72 |

The reference median for 40 boxes was 312.30 ms. The previous run had
a median of 513.84 ms. This run returned the expected destinations
in 64.64, 59.75 and 59.82 ms. Each call used one statement each for
boxes, members, movement rights, requirements and placement. These five
plans wrote no temporary blocks in the first or repeat samples.

The comparison failed for the acknowledgement selection. The three
calls took 32.96, 93.00 and 104.72 ms. The details statement took
16.64, 67.02 and 67.74 ms. Database CPU time for that statement was
16.22, 19.06 and 24.28 ms. Host load was 52.96 for all three calls.
The monitor had gaps of up to 937 seconds elsewhere in the run. The
measurements do not identify a cause for these gaps. The extra elapsed
time in the last two calls is consistent with contention. It does not
prove the cause. Keep this result separate from the repeat.

### Repeat with the same reference

| Operation | Calls | Median | p95 | Maximum | Over 3 s |
|---|---:|---:|---:|---:|---:|
| Space API | 4,707 | 16.14 | 38.14 | 954.70 | 0 |
| Browser selected | 54 | 16.00 | 23.00 | 30.00 | 0 |
| Browser paint | 54 | 54.00 | 81.00 | 89.00 | 0 |
| Browser complete | 54 | 62.00 | 89.00 | 98.00 | 0 |
| API/denied/contiguous recommendations | 3 | 3.40 | 3.69 | 3.69 | 0 |
| API/denied/recommend 40 boxes with 56 members | 3 | 3.10 | 3.13 | 3.13 | 0 |
| API/reader/contiguous recommendations | 18 | 15.18 | 22.03 | 22.03 | 0 |
| API/reader/recommend 40 boxes with 56 members | 3 | 62.51 | 70.03 | 70.03 | 0 |

The one-minute host load ranged from 6.28 to 12.31. The median was 8.81.

The release check compared 406 groups. It flagged 0 groups.

The repeat passed all 406 comparison groups. The largest gap in the
monitor was 0.28 seconds. The acknowledgement selection took 44.01,
41.31 and 38.36 ms. Its median was 41.31 ms. Its p95 and maximum were
44.01 ms. The details statement took 19.98, 19.51 and 19.18 ms.
The earlier regression did not recur.

The three 40-box calls took 70.03, 60.06 and 62.51 ms. The five
measured statements each ran once per call. The first and repeat plans
wrote no temporary blocks. The original requirements plan wrote 2,947
temporary blocks. The new plans use the affected aggregation IDs to
select the required columns and the related records.

## Verification and cleanup

The first packing and bulk check passed 18 tests. Two new tests initially
failed because the Site setup changed the test account. After correction,
the focused run passed all 37 tests. The final regression run passed all
121 tests. It also checked a hidden child in a second box. These test
sets overlap. Do not add their counts. The configuration authority,
API template and whitespace checks passed.

Each of the two space checks used three disposable databases. The other
ten runs used one database each. The runners removed all 16 databases,
including the databases for the failed runs. All private servers stopped.
The tests did not change the release reference or demo6.

The final standard, large-text and repeat space checks passed. The
controlled stress test failed for two combined calls. No sample was
excluded from its check.

### Local evidence

The local directory `.runtime/bounded-reads/` contains the following files.
Keep this directory with the release evidence.

- `search/` and `search-final/` contain the expected IDs and scores, all timings, execution plans and work summaries.
- `large/` and `large-final/` contain the vector distribution, compression data, exact match checks and captured ranking plans.
- `box-load/` and `search-load/` contain `read-cases.json` and `reads.json`. They identify the competing readers, CPU samples and timings for each call.
- `team/` and `team-repeat/` contain `summary.json`, `api/space-tree.json`, `api/reader-box-work.json` and the two Chrome reports.
- The logs for `box-tests`, `focused`, `focused2` and `regressions` identify the test results and cleanup. Each benchmark also has a log and a cleanup record.
