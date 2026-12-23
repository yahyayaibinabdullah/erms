# Pack aggregations with one reason

This record covers [revision 1.22](../../specs/physical-records-and-space-management.md#pack-aggregations-from-box-details).
See the [procedure](../physical-space-operations.md#pack-several-aggregations-with-one-reason)
and the [implementation record](../physical-space-implementation.md).

## Functional checks

- The [API checks](../../backend/services/api/tests/test_physical_packing.py)
  packed a parent and a child into a box without a Site. The preview made
  no permanent change. Both history entries had the same reason. A repeated
  confirmation returned the first receipt. The tests rejected a blank reason,
  duplicate IDs, lost access, a changed Site limit and insufficient capacity.
  The destination stayed empty after a failed batch.
- The tests also checked a reservation and a current placement that use
  the same position. The restricted membership test used a scoped manager.
  An administrator retained access after removal of a direct grant. This
  account could not test the denied case. With the scoped account, an ID
  in the priority list did not make a restricted aggregation visible.
- All 80 [editor interaction checks](../../frontend/webui/interaction/tests/test_physical_space_editors.py)
  passed. The batch check selected items from two pages, verified the save
  request and started a new batch with no reason or selection.
- All 18 [Chrome placement checks](../../tools/webui_browser_spaces.py)
  passed in the English and Arabic run. The test selected one item by search
  and one by scanner input. It repeated the scan, checked the two-item list,
  typed one reason, returned to selection, opened the review again and
  cancelled. The first run navigated during language setup after a page
  reload. The test now waits for the language request to finish.
- A separate Chrome run saved two aggregations to a new unplaced box
  through the WebUI and API. Both appeared first in selection order with
  the shared reason. **Pack more** opened an empty selection. The directory
  still showed two aggregations after a page reload. See `save-real/review.png`
  and `save-real/saved.png` in the local evidence directory.
- A separate Chrome check used sample replies at widths of 920 and 390
  pixels in both languages. It checked classification browsing, scan input,
  removal, keyboard focus, the reason and the completion screen. It used
  keyboard events to simulate scanner input.
- The policy inventory and catalogue checks passed. The two catalogues have
  5,304 keys in the same order. There are 44 new packing keys. The plural
  action label replaces the singular label. The Arabic draft for the mixed
  medium now uses the approved term. The previous two generated values are
  in the translation history. The other 5,258 Arabic entries did not change.
  The new and revised drafts still need review.

## Performance

The [measurements](batch-packing-2026-12-20.json) give the sample count,
median, nearest-rank 95th percentile and maximum for each group. All times
are in milliseconds. Each test used one client on macOS 15.6.1, eight logical
CPUs and PostgreSQL 18.4. This build has no JIT compiler. Work memory for
search was 4 MB. The load figures give the minimum, median and maximum of
the one-minute host load. All runs kept the three-second page limit.

### Space management

The [space benchmark](../../tools/check_space_performance.py) used the
[original reference](space-three-reference-2026-12-18.json). It flags a
median increase of at least 50 ms and at least 30 percent. The API fixture
started with 51,003 aggregations and 153,009 records. It had 105 Sites with
100 rooms each. The separate Chrome fixture had 78,524 spaces, including
76,800 slots. Two Chrome sessions measured 54 tab changes. No other test
suite ran during these measurements.

The selector returned four items per page. The test checked access, order
and counts across all pages, including 56 eligible aggregations and the
case with no matches. The receipt test put the last four members first.
The scan test used an exact number. Each save used a different group of
four aggregations in the same unplaced box. The test checked the count and
the order of recent members after each save. The timed save excludes the
review and the subsequent read of the holdings.

#### Run in `spaces/`

Chrome 159.0.8154.108 ran the tab tests. The API host load was
12.36 / 18.29 / 31.3. The test compared 246 groups. The new
packing measurements have no previous reference.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 2,817 | 9.23 | 39.19 | 758.59 |
| All packing checks, including denied access | 213 | 16.51 | 29.07 | 335.08 |
| All eligible aggregations | 42 | 16.96 | 24.94 | 34.12 |
| Child aggregations | 42 | 16.96 | 20.01 | 24.74 |
| Search with no matches | 3 | 7.05 | 8.40 | 8.40 |
| Search by number | 3 | 17.97 | 18.79 | 18.79 |
| Review four aggregations | 3 | 200.43 | 335.08 | 335.08 |
| Holdings after packing | 42 | 16.57 | 21.60 | 29.40 |
| Classification roots | 3 | 24.75 | 32.48 | 32.48 |
| Save four aggregations | 3 | 179.61 | 184.31 | 184.31 |
| Scan by number | 3 | 19.08 | 19.44 | 19.44 |
| Search by title | 42 | 16.45 | 22.23 | 29.07 |
| Site properties | 6 | 77.50 | 84.00 | 84.00 |
| Site holdings | 6 | 64.00 | 134.00 | 134.00 |
| Site history | 6 | 57.00 | 70.00 | 70.00 |

All samples finished in less than three seconds. The test found no regressions.

### General search

The [search benchmark](../../tools/check_search_performance.py) used
51,003 aggregations, 153,009 records, 306,018 text chunks and 175,269
audit events. The existing workload used three repetitions and a 120-second
settling interval. The host load was 5.89 / 9.98 / 62.56. Local visual
checks also used the host during part of this run. No sample exceeded
three seconds. These measurements cover the existing search workload.
They exclude bulk export and large-text stress tests.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Activity | 18 | 11.17 | 72.10 | 72.10 |
| Advanced and filters | 684 | 105.50 | 526.70 | 1,825.70 |
| Aggregation children | 339 | 126.40 | 207.40 | 880.40 |
| All | 1,566 | 100.90 | 419.20 | 2,572.40 |
| Audit | 42 | 77.48 | 106.28 | 121.32 |
| Contained records | 273 | 86.80 | 139.90 | 156.00 |
| Global | 192 | 47.00 | 566.40 | 2,196.30 |
| Global UI | 18 | 429.35 | 2,572.40 | 2,572.40 |

## Evidence and cleanup

The local directory `.runtime/pack-batch-20261220/` contains the logs,
screenshots and full performance reports. See `placement2/` for the
bilingual placement run. See `search/` and each space run's `api/` for
the test criteria, results, plans, timings and host data. Each space run
includes the tab timings and comparison in `summary.json`. The runners
removed all 12 disposable databases, including those for earlier
attempts. No test used a persistent application database.
