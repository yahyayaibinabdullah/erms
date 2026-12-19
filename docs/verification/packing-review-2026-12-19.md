# One review for packing an aggregation

This report covers [SPM-04, revision 1.21](../../specs/physical-records-and-space-management.md#pack-an-aggregation-in-a-box-that-awaits-placement).
The [measurements](packing-review-2026-12-19.json) contain the sample count,
median, nearest-rank 95th percentile and maximum in milliseconds.
The local evidence directory is `.runtime/packing-review-20261219/`.

## Functional checks

All 79 [editor interaction tests](../../frontend/webui/interaction/tests/test_physical_space_editors.py)
passed. The new case opens the picker at the current unplaced box. It checks
that the current and full boxes have no selection button. The worker selects
the empty box and leaves a child in a separate box. The test checks the
proposed count, the child's box, the affected record count and a blank reason.
After **Back**, the same field retains the text. Only **Save** sends the
change. It uses the second review token.

Three tests initially read the proposed values before the selection handler
finished. A second check found the button inside the closed dialog. The
tests now wait for the change to the box value and check that the dialog
has closed. The final results are in `ui-final.log`.

All 37 API, policy and translation checks passed. They include the
[placement tests](../../backend/services/api/tests/test_physical_placement.py)
and the arrival scan for a transport box. The runner removed the disposable
database. See `api.log`.

All 18 [Chrome checks](../../tools/webui_browser_spaces.py) passed with the
physical placement fixture. The worker registered a box and selected it.
The browser checked the active control after each character in English and
Arabic. It checked the reason again after **Back** and a new review.
The request log shows one location write per aggregation. Both writes
returned HTTP 200. The aggregation and its record showed the saved box.
The runner removed the disposable database. See `placement/browser-results.json`,
`placement/requests.jsonl` and `placement/lifecycle.json`.

A separate Chrome check used the WebUI with sample API responses. It moved
the parent from `BX000002` to `BX000004` with two selected children from
`BX000003`. It tested character entry, an edit inside the text, cursor
position, expansion of the records, **Back** and a second review. The check
passed at 920 and 390 pixels in English and Arabic. See `browser.log`.

The catalogues have 5,260 active keys in the same order. Seven new Arabic
drafts need review. Six keys for the old packing step have retired. The
other entries and their origin information did not change. The draft
generator reports the same 14 findings on 13 existing keys as before this
change. All seven new keys pass its checks. See `catalogue-audit.json`.

## Space performance

The [space test](../../tools/check_space_performance.py) used one client on
macOS 15.6.1 with eight logical CPUs, Chrome 159.0.8154.108 and PostgreSQL 18.4.
This build of PostgreSQL has no JIT compiler. The API fixture started with
51,003 aggregations and 153,009 records. It included 105 Sites with 100 rooms
each. The separate browser fixture had a Site with 78,524 spaces, including
76,800 slots. Each benchmark ran separately. Each space run used three API
repetitions and two Chrome sessions with 54 tab changes in total.

The first run used `spaces/`. The second used `spaces-repeat/`.
Both used the [original reference](space-three-reference-2026-12-18.json)
and the same limits. Each run made 246 comparisons. The test flags
a median increase of at least 50 ms and at least 30 percent. It also checks
each sample against three seconds. Keep both results.

### Packing and tab times

Each group of three numbers gives the median, p95 and maximum in ms.
The [earlier run](unplaced-children-2026-12-19.json) used the same fixture
before this change. The packing selector cases use four children per page.
The positive case has 100 eligible children and two excluded children.
The API checks the identities and order of all 25 pages. These times
measure the requests. They exclude the time a worker takes to choose a box
or type a reason.

| Operation | Samples per run | Earlier | First | Repeat |
| --- | ---: | ---: | ---: | ---: |
| Current boxes | 33 | 9.69 / 40.88 / 42.75 | 17.53 / 73.74 / 76.30 | 9.50 / 48.64 / 48.77 |
| Box choices | 33 | 5.31 / 12.59 / 19.98 | 11.21 / 16.69 / 20.79 | 3.78 / 4.74 / 4.86 |
| Box prefix | 18 | 11.29 / 20.03 / 20.03 | 11.19 / 33.84 / 33.84 | 6.89 / 20.61 / 20.61 |
| Selected box | 3 | 11.71 / 12.30 / 12.30 | 17.39 / 21.33 / 21.33 | 13.43 / 13.95 / 13.95 |
| Eligible children in unplaced boxes | 75 | 23.24 / 28.54 / 44.78 | 71.86 / 160.82 / 254.03 | 23.97 / 28.23 / 35.30 |
| No eligible children | 3 | 14.92 / 17.82 / 17.82 | 25.76 / 31.11 / 31.11 | 12.46 / 13.03 / 13.03 |
| Access denied, children | 3 | 5.06 / 5.74 / 5.74 | 14.55 / 17.01 / 17.01 | 4.02 / 5.64 / 5.64 |
| Access denied, empty list | 3 | 5.82 / 6.27 / 6.27 | 16.09 / 18.40 / 18.40 | 4.69 / 4.88 / 4.88 |
| Inherited location preview | 3 | 57.81 / 597.32 / 597.32 | 131.80 / 1,676.42 / 1,676.42 | 56.97 / 444.56 / 444.56 |
| Six-box placement preview | 3 | 107.95 / 219.71 / 219.71 | 273.48 / 339.67 / 339.67 | 94.70 / 99.55 / 99.55 |
| Large Site, Properties first display | 6 | 53.00 / 94.00 / 94.00 | 63.50 / 81.00 / 81.00 | 57.50 / 68.00 / 68.00 |
| Large Site, Properties complete | 6 | 81.00 / 111.00 / 111.00 | 116.50 / 442.00 / 442.00 | 79.00 / 95.00 / 95.00 |
| Large Site, Holdings complete | 6 | 64.00 / 80.00 / 80.00 | 92.00 / 429.00 / 429.00 | 51.00 / 70.00 / 70.00 |
| Large Site, Event history complete | 6 | 65.50 / 146.00 / 146.00 | 105.50 / 292.00 / 292.00 | 54.50 / 148.00 / 148.00 |
| All space API calls | 2,604 | 9.09 / 37.81 / 980.98 | 15.93 / 100.53 / 2,143.48 | 8.99 / 47.08 / 964.03 |

### Host conditions

Load values give the minimum, median and maximum one-minute load during the
API test. CPU values give the median sum of the process percentages in the
host samples. Each logical CPU has 100 percent. The measurements show
different host conditions. They cannot identify the cause of a change
in response time.

| Run | One-minute load | Sampled CPU total |
| --- | ---: | ---: |
| Earlier | 94.81 / 100.99 / 106.84 | 511.1% |
| First | 26.25 / 33.16 / 45.66 | 691.4% |
| Repeat | 8.08 / 9.45 / 12.04 | 441.2% |

### All regression flags

The first run failed the comparison for 19 API groups. The repeat
passed all 246 comparisons. No browser group failed in either run.
The table gives medians in ms. The measurement file gives all sample counts,
p95 values and maxima. Each `summary.json` contains the individual tab times
and comparisons. Each `api/space-tree.json` contains the API samples,
expected results, plans and maintenance information.

| Role and operation | Reference | First | Repeat | Flagged in |
| --- | ---: | ---: | ---: | --- |
| denied · empty badge history | 3.47 | 56.02 | 6.00 | First |
| denied · physical requests loans due back | 25.89 | 120.01 | 33.82 | First |
| denied · physical requests staff | 24.35 | 98.12 | 41.25 | First |
| denied · physical requests staff filtered | 29.08 | 96.31 | 36.85 | First |
| reader · Site import review, 78,525 spaces | 740.36 | 1,599.21 | 832.32 | First |
| reader · completed inventory | 55.33 | 122.59 | 61.15 | First |
| reader · history | 49.69 | 102.54 | 55.95 | First |
| reader · physical requests absent receiving place | 68.68 | 325.71 | 81.53 | First |
| reader · physical requests items archive | 17.63 | 154.52 | 23.00 | First |
| reader · physical requests mine | 21.73 | 105.38 | 19.52 | First |
| reader · physical requests picker blocked recipients | 21.00 | 76.11 | 24.48 | First |
| reader · physical requests picker description | 21.06 | 76.09 | 23.68 | First |
| reader · physical requests picker eligible | 31.79 | 92.32 | 32.97 | First |
| reader · physical requests picker roots | 21.26 | 151.33 | 25.96 | First |
| reader · physical requests receiving places | 72.21 | 169.73 | 83.48 | First |
| reader · physical requests staff filtered | 21.96 | 112.72 | 31.56 | First |
| reader · present boxes | 47.97 | 100.53 | 63.41 | First |
| reader · recommend 40 boxes with 56 members | 312.15 | 789.24 | 387.96 | First |
| reader · six-box placement preview | 78.20 | 273.48 | 94.70 | First |

All individual space samples were below three seconds in both runs.

The runners removed all six disposable space databases.

## General search

The [general search test](../../tools/check_search_performance.py) ran
the existing workload with one client, three repetitions and a 120-second
idle period after the load. It used 51,003 aggregations, 153,009 records,
306,018 text chunks and 175,269 audit events. The host and database versions
were the same as for the space test. The minimum, median and maximum
one-minute loads were 10.96 / 42.21 / 109.34 on the first run and
7.06 / 14.75 / 39.67 on the repeat. Times are in ms.
The columns give the median, p95 and maximum for each run.

| Operation | Samples per run | First | Repeat |
| --- | ---: | ---: | ---: |
| Activity | 18 | 13.73 / 199.54 / 199.54 | 15.41 / 132.08 / 132.08 |
| Advanced and filters | 684 | 174.40 / 960.80 / 4,556.90 | 166.95 / 903.40 / 3,790.80 |
| Aggregation children | 339 | 137.50 / 194.00 / 213.90 | 141.10 / 202.10 / 219.60 |
| All | 1,566 | 134.30 / 563.60 / 5,074.40 | 139.15 / 532.50 / 4,423.10 |
| Audit | 42 | 72.74 / 110.65 / 213.19 | 74.12 / 103.13 / 168.01 |
| Contained records | 273 | 115.60 / 205.00 / 263.30 | 118.80 / 212.90 / 258.40 |
| Global | 192 | 93.20 / 1,619.70 / 5,074.40 | 75.70 / 634.80 / 4,423.10 |
| Global UI | 18 | 473.05 / 2,629.60 / 2,629.60 | 488.75 / 3,168.80 / 3,168.80 |

### Search samples above three seconds

Both runs failed the three-second check. The number of slow responses
decreased from 19 to 8. The broad combined search still exceeded three
seconds on all three first pages for the reader. The repeat also had
a slow response for the first Global Search page with a limit of 10.
All result checks passed. Keep these measurements for a separate search
investigation. This change does not modify search queries or limits.

First run, 19 of 1,566 samples above the limit.

| Identity | Scope | Case | Page or offset | Repetition | Time in seconds |
| --- | --- | --- | --- | ---: | ---: |
| reader | Global | `broad_combined` | Page 1 | 1 | 5.0744 |
| reader | Global | `broad_combined` | Page 1 | 2 | 4.3478 |
| reader | Global | `broad_combined` | Page 1 | 3 | 4.1962 |
| reader | Global | `broad_content` | Page 1 | 1 | 4.1748 |
| reader | Global | `broad_content` | Page 1 | 2 | 3.5764 |
| reader | Global | `broad_content` | Page 1 | 3 | 3.4158 |
| reader | records | `broad_combined` | Offset 0 | 1 | 3.8942 |
| reader | records | `broad_combined` | Offset 0 | 2 | 4.4790 |
| reader | records | `broad_combined` | Offset 0 | 3 | 3.6475 |
| reader | records | `saved_broad_combined` | Offset 0 | 1 | 3.1206 |
| reader | records | `saved_broad_combined` | Offset 0 | 2 | 3.4980 |
| reader | records | `saved_broad_combined` | Offset 0 | 3 | 3.6587 |
| reader | records | `broad_grouped` | Offset 0 | 1 | 4.1966 |
| reader | records | `broad_grouped` | Offset 0 | 2 | 3.4681 |
| reader | records | `broad_grouped` | Offset 0 | 3 | 3.3230 |
| reader | records | `broad_content` | Offset 0 | 1 | 4.5569 |
| reader | records | `broad_content` | Offset 0 | 2 | 3.9862 |
| reader | records | `broad_content` | Offset 0 | 3 | 3.5043 |
| reader | records | `location_null` | Offset 0 | 3 | 3.0520 |

Repeat run, 8 of 1,566 samples above the limit.

| Identity | Scope | Case | Page or offset | Repetition | Time in seconds |
| --- | --- | --- | --- | ---: | ---: |
| reader | Global | `broad_combined` | Page 1 | 1 | 3.7435 |
| reader | Global | `broad_combined` | Page 1 | 2 | 4.4231 |
| reader | Global | `broad_combined` | Page 1 | 3 | 3.6017 |
| reader | records | `broad_combined` | Offset 0 | 1 | 3.7908 |
| reader | records | `saved_broad_combined` | Offset 0 | 2 | 3.0849 |
| reader | records | `saved_broad_combined` | Offset 0 | 3 | 3.5509 |
| reader | records | `location_null` | Offset 0 | 1 | 3.0636 |
| reader | Global | `global_ui_first` | Page 1, limit 10 | 3 | 3.1688 |

See `search/` and `search-repeat/` for the criteria, expected counts,
ordered results, scores, times, execution plans and cleanup records.
The runners removed both disposable databases.
