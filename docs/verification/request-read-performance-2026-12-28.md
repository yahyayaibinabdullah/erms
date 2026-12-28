# Request details and location search, 28 December 2026

This check covers [SPM-09 and SPM-13, revision 1.57](../../specs/physical-records-and-space-management.md#access-checks-for-request-pages)
and [Advanced Search, revision 1.4](../../specs/advanced-search.md#45-physical-space-conditions).
Keep the [earlier comparisons](physical-notice-events-2026-12-28.md).
The API changed. The database schema, catalogue and user interface did not change.
The read-only migration check on demo6 found one entry for migration 169.
No test used demo6.

## Method

The host had eight Apple silicon cores, macOS 15.6.1 and PostgreSQL 18.4.
JIT was unavailable. No JIT compilation occurred. These measurements do
not predict compilation time on a server with LLVM. The runners created
separate databases from the canonical schema. The base data had 51,003
aggregations and 153,009 records. The space tests added 105 Sites with
100 rooms each, 56 aggregation entries in the request test and a separate
100-item loan. The selector had 110 approver contacts. Two Site staff
remained after that test. The browser used a separate Site with 78,524
spaces, including 76,800 slots.

Times are in milliseconds. The limit is 3,000 ms for each bounded
interactive response. The three calls in a small group give the same
p95 and maximum. Use the [release procedure](../physical-space-release.md#space-performance-check-after-each-change)
and the [additional checks](../physical-space-release.md#advance-booking-performance).
Compare the same profiles. Host activity can change between runs.

## Non-receipt and advance booking diagnostic

The diagnostic made 4,890 API calls. The median was 27.62, p95 was 95.19
and the maximum was 1,900.08. None exceeded the limit. The one-minute
host load ranged from 8.89 to 29.48 with a median of 12.43. The receipt
check used one client. It verified the 100 references and versions and
the five visible details for each response. It checked the subsequent
dispute, staff response and acknowledgement.

The diagnostic started before the final plan checks and the addition of
10 to the list of page sizes in the test metadata. It measured ten-item
pages. The final checks passed on all eight saved receipt plans and the
restricted location plan. They also passed on the six receipt plans and
the restricted location plan from the regular comparison. The application
source hashes matched the tested files.

| Estimates for custody and request lines | Calls | API median | API p95 and maximum | Selection median | Details median |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 and 56 | 3 | 63.97 | 77.91 | 17.20 | 31.37 |
| 100 and 156 | 3 | 39.02 | 41.45 | 9.18 | 19.82 |

With the old estimates, the earlier loan lookup previously scanned
custody 500 times. In the revised plans, it did no scans before or
after analysis. The page still reads its own custody data. The following
statement times exclude connection setup. Each pair ran on a new
connection, then on the same connection again. The host and cache can
affect the difference.

| Estimates | Read | New connection, 3 calls, median / p95 / max | Same connection, 3 calls, median / p95 / max |
| --- | --- | ---: | ---: |
| Old | Selection | 22.55 / 173.65 / 173.65 | 12.99 / 15.24 / 15.24 |
| Old | Details | 28.24 / 80.05 / 80.05 | 22.87 / 26.55 / 26.55 |
| Updated | Selection | 15.98 / 17.24 / 17.24 | 8.81 / 9.45 / 9.45 |
| Updated | Details | 23.93 / 25.59 / 25.59 | 20.80 / 21.02 / 21.02 |

For the advance booking, one API client read 20 pages three times per
condition. Eight concurrent database readers repeated the second page
selection in the two load tests. They completed 2,194 and 2,442 reads.
They did not submit additional bookings. The test checked all 100 items,
their earlier loan links and the grant scans.

| Estimated lines | Other readers | First page, 3 calls, median / p95 / max | Later pages, 57 calls, median / p95 / max |
| ---: | ---: | ---: | ---: |
| 156 | 0 | 153.36 / 178.72 / 178.72 | 69.82 / 88.58 / 92.65 |
| 156 | 8 | 320.55 / 361.65 / 361.65 | 112.44 / 178.03 / 243.65 |
| 256 | 0 | 184.91 / 186.50 / 186.50 | 91.03 / 115.95 / 138.99 |
| 256 | 8 | 263.11 / 488.36 / 488.36 | 115.80 / 253.40 / 289.41 |

The first 50-item detail plan used 5,589 shared buffer hits. The earlier
plans used 34,036 to 34,234. The restricted assigned location plan used
92 hits in place of 29,445. It produced zero inherited rows. Previously
it produced 51,059 rows and discarded them all. These counts measure
database work. They do not isolate the effect of host load on latency.

## Space comparison

The reference used the two-person Site profile. The API run made
4,707 calls. The median was 24.49, p95 was 55.35 and the maximum was 1,258.74.
All API and browser measurements met the three-second limit. The one-minute host load
ranged from 7.19 to 11.34 with a median of 9.30.
The reference median load was 10.67. The two earlier runs had median
loads of 15.89 and 12.97.

Two independent Chrome 159.0.8154.113 runs made 54 tab selections. The following
table shows all 54 samples per measurement. No other suite ran during
the browser measurements.

| Browser measurement | Median / p95 / maximum |
| --- | ---: |
| Selected | 13.00 / 25.00 / 30.00 |
| Paint | 47.50 / 81.00 / 92.00 |
| Complete | 58.00 / 81.00 / 92.00 |

### Recurring regressions

| Operation | Calls | Reference median | Earlier medians | Current median / p95 / maximum |
| --- | ---: | ---: | ---: | ---: |
| Non-receipt selection | 3 | 37.76 | 115.98 and 94.33 | 52.21 / 129.22 / 129.22 |
| Request pages of 50 and six items combined | 6 | 67.95 | 128.18 and 234.69 | 46.12 / 62.16 / 62.16 |
| Restricted assigned location outside a room | 3 | 106.60 | 164.93 and 178.52 | 14.98 / 16.18 / 16.18 |

All three groups passed the original comparison rule. Non-receipt still
took 14.45 ms longer at the median than the original reference. The three
calls took 52.21, 48.16 and 129.22 ms. In the last call, the details took
106.23 ms with 27.02 ms of database CPU time. The remaining time does
not identify a specific wait. The earlier loan lookup did no scans.

The combined group retains the original six samples for the comparison.
It mixes full and partial pages. The following table keeps them separate.
The earlier reference medians for the 50-item limit were 114.76 for the
first page and 21.49 for the final six items.

| Profile | Limit | Page | Items | Calls | API median / p95 / max | Selection median | Details median |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| representative | 5 | first | 5 | 3 | 32.16 / 40.55 / 40.55 | 7.51 | 17.75 |
| representative | 5 | later | 5 | 30 | 25.30 / 32.86 / 35.28 | 3.06 | 15.87 |
| representative | 5 | later | 1 | 3 | 21.65 / 22.01 / 22.01 | 2.75 | 13.80 |
| representative | 10 | first | 10 | 3 | 25.73 / 27.01 / 27.01 | 2.78 | 16.34 |
| representative | 10 | later | 10 | 12 | 25.56 / 27.43 / 27.43 | 2.79 | 16.61 |
| representative | 10 | later | 6 | 3 | 22.66 / 23.57 / 23.57 | 2.73 | 14.43 |
| stress | 50 | first | 50 | 3 | 61.45 / 62.16 / 62.16 | 7.72 | 37.73 |
| stress | 50 | later | 6 | 3 | 30.83 / 33.04 / 33.04 | 7.11 | 16.59 |

### Release comparison

The original check flags a median increase of at least 50 ms and at least
30 percent. Of the 406 original groups, 405 passed. The comparison failed for the
box recommendation below.
The four additional groups for permitted and restricted five-item and
ten-item calls have no earlier reference. The time limit still applies.

| Group | Calls | Reference median | Current median / p95 / maximum |
| --- | ---: | ---: | ---: |
| Recommend 40 boxes with 56 members | 3 | 312.30 | 513.84 / 564.47 / 564.47 |

The three box recommendations took 564.47, 513.84 and 512.16 ms. The
median increased by 201.54 ms. The timing alone cannot identify the cause.
The reference and the limits did not change.

## Search

The [standard search test](../../tools/check_search_performance.py) used one
API client, 306,018 text chunks and three repetitions. The one-minute host
load ranged from 8.39 to 14.84. The median was 10.48. All result, order,
score, access and page checks passed. The timing check failed.

| Operation | Calls | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Global Search, 100 results per page | 192 | 76.15 | 1,336.60 | 4,195.60 |
| Global Search, 10 and 25 results per page | 18 | 957.30 | 4,494.10 | 4,494.10 |
| Advanced Search, saved searches and filters | 708 | 132.70 | 819.10 | 3,652.30 |
| Contained records | 273 | 157.20 | 246.60 | 314.20 |
| Child aggregations | 339 | 202.40 | 276.20 | 300.90 |
| Record activity | 18 | 18.83 | 86.36 | 86.36 |
| Audit | 42 | 94.47 | 148.77 | 186.78 |
| All search calls | 1,590 | 141.40 | 618.30 | 4,494.10 |

The following table lists all 11 responses above the limit in call order
for each query. Each was a first page for the permitted user.

| Search | Seconds |
| --- | --- |
| Combined, 100 results per page | 3.2424, 4.1956, 3.6042 |
| Combined, 10 results per page | 3.9376, 3.8607, 4.3303 |
| Combined, 25 results per page | 4.2376, 3.9953, 4.4941 |
| Records, current location is empty | 3.6523, 3.5317 |

The combined query matched 204,012 resources. Ranking took 4.4481 seconds
of the 4.4941-second call. The empty location query still uses the existing
address and null rules. Its separate execution plan had 153,009 candidates.
The plan took 2.78 seconds. The plan time does not replace the API samples.
Both workloads also had [earlier timing failures](search-and-packing-2026-12-27.md).

The base data has no match for the current location hierarchy and assigned
location list cases. Each had 12 calls across both resource types and
both accounts. The hierarchy median, p95 and maximum were 15.20, 31.80
and 31.80. The list times were 16.30, 18.10 and 18.10. The separate
space fixture checks populated locations. The
[API tests](../../backend/services/api/tests/test_tab_search_cache.py)
check saved and direct conditions, nested groups, inaccessible locations,
separate overrides for current and assigned locations and changes to access.

## Verification and cleanup

The original request group and advance booking run passed 28 checks.
The upgrade test stopped at migration 168. The revised test also applies
169 and compares the functions and active custody with the fresh schema.
The original location and search settings run passed 16 checks. The new
test expected a 200 response for creation. The API returned the required
201 response. The corrected test and the upgrade test passed on a fresh
database. The new permission comparison also passed for the requester
and the recipient with different item grants.

A further 56 checks passed. They cover a hidden child location, connection
settings after success and failure, receipt and non-receipt, loan actions
and the benchmark checks. The sets overlap. The configuration authority,
API templates and whitespace checks passed.

The local evidence is under `.runtime/request-read/`. Use
`booking/advance-booking.json` and `booking/space-tree.json` for the
controlled cases. Use `team/summary.json` for the comparison and
`team/api/space-tree.json` for all API samples, expected IDs and plans.
The reference is `.runtime/notice-profiles/team-reference/summary.json`.
The `search/` folder contains the ordered IDs, scores, plans, host
observations and timings. The `results.json` file lists the failures.

The runners removed all nine disposable databases. Four were for
regression tests, one for the booking diagnostic, one for search, one
for the space API and two for the browser checks. Each private server
confirmed that no test database remained before shutdown.
