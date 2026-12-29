# Group assignment and search measurements, 29 December 2026

See the [functional checks](bulk-selectors-2026-12-29.md) for SPM-05.
The request counts in those checks refer to the two selectors in Chrome.
The search measurements below use the API with a separate data set.

## Conditions

The host had eight CPU cores and ran macOS 15.6.1 on Apple silicon.
PostgreSQL 18.4 had no JIT support. There was no JIT compilation.
The checks used one client. Runs used separate disposable databases on
private PostgreSQL servers. The runners executed in sequence.
The limit was 3,000 ms for each interactive response. The tables use
the nearest rank for p95. A median does not override an individual failure.

## Search

**The timing check failed.** Four of 1,590 requests exceeded three seconds.
The results, permissions, order and paging checks passed. The fixture
contained 51,003 aggregations, 153,009 records and 306,018 text chunks.
The median one-minute host load during measurement was 10.53.

The [search runner](../../tools/check_search_performance.py) used three
repetitions. The table includes both the reader and the user without access.
It separates the Global Search page sizes of 10 and 25 from the full-text
search with 100 rows per page. The result limit was 1,000 where applicable.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All search checks | 1,590 | 91.95 | 492.50 | 3,891.80 |
| Ranked full-text search | 192 | 47.15 | 936.40 | 2,275.00 |
| Records and saved searches | 354 | 105.00 | 932.30 | 3,891.80 |
| Aggregations and saved searches | 354 | 69.35 | 341.40 | 552.40 |
| Child aggregations | 339 | 162.80 | 391.60 | 1,554.80 |
| Contained records | 273 | 88.50 | 151.20 | 726.80 |
| Global Search, first page | 12 | 2,111.15 | 3,506.30 | 3,506.30 |
| Global Search, cached page | 6 | 35.40 | 51.00 | 51.00 |
| Aggregation activity | 18 | 21.63 | 103.05 | 103.05 |
| Audit trail | 42 | 71.84 | 84.05 | 188.70 |

All four slow responses were first pages for the reader.
The repetition numbers start at one in this table.

| Search | Page size | Repetition | Response (ms) | Ranking (ms) |
| --- | ---: | ---: | ---: | ---: |
| Saved record search, broad combined query | 100 | 3 | 3,891.80 | Not recorded |
| Global Search | 10 | 1 | 3,506.30 | 3,474.34 |
| Global Search | 25 | 2 | 3,306.10 | 3,263.39 |
| Global Search | 25 | 3 | 3,209.30 | 3,181.00 |

Ranking used more than 98 percent of each slow Global Search response.
The saved search had no separate stage measurements. These observations
do not establish the cause of the longer ranking times.

The runner returned exit code 1 after the timing check. It removed the
database. The local folder `.runtime/bulk-selectors/search/` contains the
criteria, expected and returned IDs, scores, plans and timing samples.
See `results.json` for all failures, `reader-global-ui-page.json` for
the stage measurements and `reader-tab-cache-results.json` for the
saved search. See `waits-and-host-io.jsonl` for host observations and
`cleanup.json` for the database removal.

## Physical spaces

The [space runner](../../tools/check_space_performance.py) used Chrome
159.0.8154.113. No other test suite ran during the measurements.
The API data set contained 105 Sites with 100 rooms each, 51,003 aggregations
and 153,009 records. The test Site had 105 boxes. The runner checked
110 approver contacts before it set the Site staff count for each profile.
The staff count is the number of users with a role. One client made the
requests.

The [API checks](../../tools/physical_space_performance.py) included
17 group selector cases with three repetitions. The runner checked
the expected IDs, order, page limits, continuation and denied access.
The **Group** rows below show permitted requests unless the row says
**denied**. Each selector page had a limit of five items. The rows for
each case are subsets of the totals.

The [Chrome fixture](../../tools/webui_space_tab_timings.py) used a
separate database for each run. It had 78,524 spaces with 76,800 slots
at one Site and seven spaces at a second Site. The runner selected
Properties, Holdings and Event history three times each at three locations.
Each pair of runs supplied 54 tab selections. The paint and completion
rows use the same selections. The selector requests used the API after
the runner published the large Site. These times exclude page rendering.

The comparison flags a median increase of at least 50 ms and at least
30 percent. Only groups with the same sample count and the same system
and data profile qualify. New selector cases have no earlier baseline.
The tables include only completed responses. The timeout records are
separate.

### Two Site staff

**The check failed.** Both requests for the first destination page
timed out. The API checks on the populated data set and all 54 tab
selections completed within three seconds. The median one-minute host
load during the API test was 7.88.

The comparison used 424 groups from
`.runtime/assignment-redesign/team/summary.json`. Only the room inventory
freeze had a regression. Its median increased from 33.66 to 83.81 ms
(+50.15 ms). Its p95 and maximum were both 116.40 ms for three requests.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API requests on the populated Site fixture | 5,448 | 18.27 | 45.89 | 1,084.42 |
| Group selectors, permitted | 447 | 18.84 | 35.89 | 62.49 |
| Group selectors, denied | 51 | 12.01 | 25.79 | 80.77 |
| Tab selection to paint | 54 | 48.00 | 80.00 | 90.00 |
| Tab selection to completion | 54 | 53.00 | 82.00 | 90.00 |
| Large Site, source slots | 2 | 339.47 | 343.95 | 343.95 |
| Group Sites | 3 | 3.02 | 3.79 | 3.79 |
| Group security | 3 | 3.17 | 3.26 | 3.26 |
| Group empty | 3 | 2.22 | 2.78 | 2.78 |
| Group available | 63 | 32.55 | 40.97 | 44.15 |
| Group level | 66 | 30.97 | 36.42 | 37.63 |
| Group source | 60 | 28.71 | 38.99 | 43.82 |
| Group no match | 3 | 32.58 | 32.91 | 32.91 |
| Group address | 3 | 29.33 | 30.19 | 30.19 |
| Group box search | 96 | 4.92 | 14.88 | 17.85 |
| Group waiting | 63 | 7.05 | 10.58 | 62.49 |
| Group locations | 3 | 5.27 | 5.72 | 5.72 |
| Group shelf | 3 | 18.76 | 19.21 | 19.21 |
| Group no query | 3 | 2.65 | 2.79 | 2.79 |
| Group title | 36 | 18.18 | 20.87 | 21.70 |
| Group number | 3 | 18.51 | 18.84 | 18.84 |
| Group roots | 3 | 19.98 | 23.70 | 23.70 |
| Group children | 33 | 16.73 | 21.44 | 21.61 |

### Stress test with 111 Site staff

**The check failed.** Both requests for the first destination page
timed out again. All 5,448 API checks on the populated data set and all
54 tab selections completed within three seconds. The median one-minute
host load during the API test was 9.46. No median regression met both
thresholds in the 353 comparable groups from
`.runtime/space-performance/reasons-164-reference/summary.json`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API requests on the populated Site fixture | 5,448 | 19.44 | 48.28 | 876.87 |
| Group selectors, permitted | 447 | 25.11 | 40.43 | 162.77 |
| Group selectors, denied | 51 | 8.43 | 16.30 | 16.37 |
| Tab selection to paint | 54 | 47.00 | 94.00 | 101.00 |
| Tab selection to completion | 54 | 54.50 | 94.00 | 101.00 |
| Large Site, source slots | 2 | 339.69 | 365.39 | 365.39 |
| Group Sites | 3 | 3.82 | 4.80 | 4.80 |
| Group security | 3 | 4.33 | 4.51 | 4.51 |
| Group empty | 3 | 3.02 | 4.66 | 4.66 |
| Group available | 63 | 35.02 | 43.95 | 162.77 |
| Group level | 66 | 36.68 | 43.43 | 45.88 |
| Group source | 60 | 29.62 | 34.36 | 38.86 |
| Group no match | 3 | 34.69 | 41.92 | 41.92 |
| Group address | 3 | 38.63 | 83.54 | 83.54 |
| Group box search | 96 | 6.68 | 19.99 | 136.27 |
| Group waiting | 63 | 7.90 | 12.61 | 20.26 |
| Group locations | 3 | 6.01 | 6.41 | 6.41 |
| Group shelf | 3 | 24.85 | 25.11 | 25.11 |
| Group no query | 3 | 3.23 | 3.52 | 3.52 |
| Group title | 36 | 25.08 | 27.89 | 30.87 |
| Group number | 3 | 22.13 | 22.34 | 22.34 |
| Group roots | 3 | 23.39 | 29.62 | 29.62 |
| Group children | 33 | 22.68 | 27.35 | 27.59 |

### Large Site destination failures

The first source page returned the expected five slots in all four runs.
The first destination page requested five slots with security level 1.
Each request used `GET /api/v1/physical-spaces/bulk/spaces`.
The browser test client stopped waiting for a response after 60 seconds.
The server log had no completed response for these requests.
The timeout gives a lower bound. The response time and the correctness
of the destination results are unknown.

| Parent test | Chrome run | Source response (ms) | Destination result |
| --- | --- | ---: | --- |
| Two staff | 1 | 343.95 | Read timeout at 60 s |
| Two staff | 2 | 334.98 | Read timeout at 60 s |
| 111 staff | 1 | 314.00 | Read timeout at 60 s |
| 111 staff | 2 | 365.39 | Read timeout at 60 s |

Both profiles created the same separate Chrome data set. The number of
staff applies only to the populated API test. The four timeouts do not
measure the effect of the number of staff on the destination search.

Each timeout stopped the remaining selector checks in that run. Both
standard commands returned exit code 1. The original summaries record
these failures. For each profile, we checked the browser logs for
successful tab tests and the separate API results for complete samples.
We then used the runner's `measure`, `baseline` and `compare` functions
on these samples. The partial results include the failures and cannot
serve as a new reference.

### Separate destination checks

The standard runs stopped before the last page, full address and empty
result checks. We ran each case once on a new copy of the large Site.
A fourth check used the first page without the security level filter.
Each check used the same Site creation and publication steps. It omitted
the tab measurements. The requests ran in sequence with a page size of
five. The table shows the one-minute host load at the start of the
request and the time the client waited before it reported a timeout.

| Destination query | Host load | Wait (ms) | Result |
| --- | ---: | ---: | --- |
| No match, `absent-space` | 9.38 | 60,002.56 | Read timeout |
| Full address, `AW/RM04/BY10/RW02/SH20/SL48` | 10.00 | 60,003.83 | Read timeout |
| Slots, offset 76,795 | 10.87 | 60,011.18 | Read timeout |
| Slots, offset 0, no security filter | 8.04 | 60,003.85 | Read timeout |

All eight large Site destination requests failed. None returned a page.
There is no median, p95 or maximum for completed destination responses.
The first page timed out with and without a security filter. The source
page for the same type of space returned in less than 366 ms in all
four standard runs. The evidence does not identify the cause of the
delay. No search query, index, timeout, limit or baseline was changed.

### Evidence and cleanup

See these local folders under `.runtime/bulk-selectors/`.

- `team-after/` and `stress/` contain the original `summary.json` and
  the separate `partial.json`. The latter contains the comparison, the
  timeout requests and the completed samples. See `api/space-tree.json`
  for expected IDs, results and timings. The two `tabs-*` folders include
  the request logs, tab samples, source pages and browser errors.
- `additional/` contains one folder per separate destination check.
  Each `supplementary.json` records the request, expected addresses,
  host load, client wait and timeout. The local scripts `extra.py` and
  `probe.py` ran these checks. They did not change the standard runner.
- The two standard space runs used six disposable databases. The separate
  destination checks used four. Search and the repeat placement check
  used one each. All 12 databases had different names. The runners
  removed all 12 and verified that no test database remained before
  they stopped the private servers. The tests did not use `demo6`.
