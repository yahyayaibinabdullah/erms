# Physical request access and advance booking, 27 December 2026

## Scope

[Revision 1.50](../../specs/physical-records-and-space-management.md#access-checks-for-request-pages)
covers the item pages in a single request. The [group endpoint](../../backend/services/api/physical_request_groups.py)
keeps the complete set of visible items for the header, revision and
selection. The [access query](../../backend/services/api/dashboard_visibility.py)
resolves each source of direct and inherited grants. It uses the source
IDs to restrict the two grant lookups. The access rules and the order
of the items stay the same. Searches across requests use the existing query.

The [previous comparison](office-preview-deployment-2026-12-27.md#physical-space-performance)
recorded 17 calls above three seconds and ten median increases.
All 17 calls were on pages 2 to 10 of a 100-item request.
A diagnostic replay before the change measured the same page 2 query
before and after automatic analysis. PostgreSQL estimated one item
before analysis. It found 100 items. It scanned 54,413 direct grants and
2,652 child defaults 100 times. The join discarded 5,260,500 combinations.
After analysis, the estimate was 100. Each scan ran once.

The median time for the membership query in that replay fell from
988.2 ms to 16.8 ms. The original run had higher host load. Its logs
cannot give the exact cause of each slow call. See the local evidence in
`.runtime/advance-check-20261227/`. Keep the original results.

## Verification

| Requirement | Check |
| --- | --- |
| SPM-09, current view and fulfilment rights | [Permission comparisons](../../backend/services/api/tests/test_dashboard_set_visibility.py) check direct grants, inherited grants, child defaults, roles, clearance and the current identity. |
| SPM-09, selection and page scope | [API checks](../../backend/services/api/tests/test_physical_request_groups.py) remove access between pages. They check the next item, selection, count, revision, empty page and denial. |
| SPM-09, earlier loan | [Booking checks](../../backend/services/api/tests/test_physical_advance_booking.py) cover booking periods, custody, reshelving and restricted links. |
| SPM-13, page cost | [Timed calls](../../tools/advance_booking_performance.py) check the first selection and all pages. The [release procedure](../physical-space-release.md#advance-booking-performance) separates ordinary measurements from concurrent work. |

## Test conditions

The test host was an eight-core Mac with macOS 15.6.1 and PostgreSQL 18.4.
The PostgreSQL build had no LLVM JIT. There was no JIT compilation time.
The test runners used new disposable databases. The evidence directory
is `.runtime/advance-fix-20261227/`. Each benchmark retains its settings,
source hashes, requests, plans, timings and cleanup record.

The [general search test](../../tools/check_search_performance.py) used
51,003 aggregations, 153,009 records and 306,018 chunks. It ran three
repetitions after a 60-second pause. The median one-minute host load
during the API measurements was 9.99. Two focused API tests overlapped
the end of the pause and the start of this run. The search test passed
the result and timing checks. See `search/` for the expected and returned
IDs, scores and order. All times in the tables are in milliseconds.

| General search test | Calls | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Global search | 192 | 51.20 | 481.00 | 2,650.00 |
| Global search page sizes | 18 | 409.60 | 2,442.80 | 2,442.80 |
| Saved results and filters | 684 | 109.75 | 522.60 | 2,214.40 |
| Audit trail | 42 | 58.30 | 82.28 | 174.93 |
| Contained records | 273 | 107.20 | 142.30 | 166.20 |
| Child aggregations | 339 | 119.20 | 175.00 | 461.10 |
| Aggregation activity | 18 | 10.47 | 83.59 | 83.59 |
| All | 1,566 | 105.05 | 369.70 | 2,650.00 |

## Functional checks

All 35 API tests and all 10 benchmark tests passed. The route inventory
matched all 621 registered operations. The first focused run found a test
difference. A missing grant can produce SQL null. The canonical function
returns false. Neither value permits fulfilment. The final check compares
the decisions with `IS TRUE`, as required for admission to a selection.
The API kept its existing permission rules. The runner removed both
functional test databases. See `access.log`, `api.log` and `runner.log`.

Use the API test environment from the repository root.

```sh
export PYTHONPATH=.
backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py \
  backend/services/api/tests/test_physical_request_groups.py \
  backend/services/api/tests/test_physical_advance_booking.py \
  backend/services/api/tests/test_physical_receipt.py \
  backend/services/api/tests/test_dashboard_set_visibility.py
backend/services/api/.venv/bin/python -m pytest -q tools/tests/test_check_space_performance.py
backend/services/api/.venv/bin/python tools/check_search_performance.py --repeats 3 --settle-seconds 60
```

## Controlled statistics and load check

The [separate diagnostic](../physical-space-release.md#advance-booking-performance)
used 105 Sites, 51,003 aggregations and 153,009 records. One staff API client
read 20 five-item pages three times in each case. Each first page included
the 100-item review selection. The request had an earlier loan in return
transit. The check verified item IDs, totals, eligibility and earlier loan
links on every page. It checked a denied caller separately.

The functional suite ran during fixture preparation and the early part of
this diagnostic. It finished before the four booking measurements.
The median one-minute host load ranged from 19.22 to 24.70 during those
measurements. Zero readers means no added load. The host still had other
work. Each load check used eight additional database connections to read
page 2 with the same actor. These readers checked the count and IDs.
Their queries are separate from the timed API calls.

| Request statistics | Added readers | Background reads | API calls | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Before insert | 0 | 0 | 60 | 43.96 | 60.67 | 92.84 |
| Before insert | 8 | 2,913 | 60 | 103.90 | 180.47 | 253.95 |
| After update | 0 | 0 | 60 | 60.96 | 112.10 | 202.15 |
| After update | 8 | 2,811 | 60 | 91.45 | 181.38 | 316.19 |

All 240 booking page calls met the limit. The median was 75.84 ms.
The p95 was 162.92 ms. The maximum was 316.19 ms.
The next table separates the first page from the later pages.
The last column gives the median time for the membership query alone.

| Statistics | Readers | Pages | Calls | Median | p95 | Maximum | Query median |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| Before insert | 0 | 1 | 3 | 92.50 | 92.84 | 92.84 | 44.03 |
| Before insert | 0 | 2–20 | 57 | 43.95 | 56.15 | 60.67 | 6.20 |
| Before insert | 8 | 1 | 3 | 233.99 | 253.95 | 253.95 | 103.97 |
| Before insert | 8 | 2–20 | 57 | 103.50 | 166.27 | 180.47 | 12.94 |
| After update | 0 | 1 | 3 | 110.69 | 112.31 | 112.31 | 56.54 |
| After update | 0 | 2–20 | 57 | 60.52 | 112.10 | 202.15 | 8.11 |
| After update | 8 | 1 | 3 | 221.11 | 316.19 | 316.19 | 88.14 |
| After update | 8 | 2–20 | 57 | 87.94 | 147.23 | 236.18 | 12.50 |

The old table estimate was 156 lines. The updated estimate was 256.
The estimate for the request changed from one item to 100. The actual
count stayed at 100. In all 12 membership plans, one index scan read
400 direct grant rows. One bitmap heap scan returned no child defaults.
Page 2 used 1,422 shared buffer hits with old statistics and 809 with
current statistics. Each plan had zero shared block reads and zero
temporary block writes. The pre-change slow plan used 67,010 buffer hits.

The complete diagnostic ran 4,641 API calls, including the four cases.
The median was 25.37 ms, the p95 was 86.69 ms and the maximum was
1,486.58 ms. No call exceeded three seconds. The database was removed.
See `controlled/advance-booking.json` and `controlled/space-tree.json`.
Keep these results separate from the release comparison.

## Release comparison

The [space benchmark](../../tools/check_space_performance.py) used the
passing 26 December reference from the original comparison. It matched
the host, database, data profile, client count, repetitions and Chrome
159.0.8154.113. The default reference used Chrome 159.0.8154.108.
The runner kept both references unchanged.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_space_performance.py \
  --baseline .runtime/picklist-processing-20261226/spaces/summary.json \
  --output .runtime/advance-fix-20261227/spaces
```

Use a new output directory to repeat the check. See `spaces/summary.json`
for all comparisons and the three database removal records. See
`spaces/api/advance-booking.json` for the access plans and query times.
No other test suite ran with this release comparison. The API used
105 Sites, 51,003 aggregations and 153,009 records. Two Chrome runs used
the Site with 78,524 spaces and 76,800 slots. One client ran three
repetitions. The median one-minute host load during API measurements
was 9.39. The range was 6.95 to 14.05. Host load differed between runs.
Use the execution plans to assess the cause of the improvement.

| Operation | Calls | Median | p95 | Maximum | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| All space API requests | 4,461 | 19.33 | 43.37 | 816.29 | 0 |
| Advance booking, all pages | 60 | 44.99 | 73.93 | 99.57 | 0 |
| Advance booking, first page | 3 | 96.04 | 99.57 | 99.57 | 0 |
| Advance booking, pages 2 to 20 | 57 | 44.56 | 68.52 | 73.93 | 0 |
| Browser tab completion | 54 | 69.50 | 97.00 | 129.00 | 0 |

All 386 comparisons passed. The following table includes each previously
flagged group. The reference and original columns give medians.
The last three columns give the release measurements.

| Operation | Calls | Reference | Original | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Receive return, denied access | 3 | 17.31 | 72.15 | 14.56 | 15.90 | 15.90 |
| Acknowledge receipt, selection | 3 | 45.75 | 138.08 | 29.38 | 34.16 | 34.16 |
| Advance booking, pages | 60 | 81.92 | 233.34 | 44.99 | 73.93 | 99.57 |
| Extension, deadline group | 9 | 23.37 | 85.84 | 23.96 | 31.00 | 31.00 |
| Delivery, aggregation number | 3 | 25.95 | 108.29 | 22.84 | 25.99 | 25.99 |
| Report non-receipt, selection | 3 | 53.87 | 129.55 | 37.11 | 40.75 | 40.75 |
| Receive return, selection | 3 | 61.11 | 117.70 | 28.54 | 32.24 | 32.24 |
| Resend acknowledgement, selection | 3 | 53.13 | 144.01 | 49.53 | 82.73 | 82.73 |
| Confirm reshelving, selection | 3 | 58.71 | 119.36 | 39.23 | 40.56 | 40.56 |
| Confirm reshelving, summary | 3 | 43.62 | 165.52 | 39.15 | 39.85 | 39.85 |

The first page and pages 2 and 20 each had one direct grant index scan.
PostgreSQL still estimated one item. The median time for the membership
query on later pages was 6.30 ms. The five selection checks use this
same request endpoint. The other operations needed no separate change.
No release or search timing exceeded three seconds. All seven disposable
databases from the functional checks and benchmarks were removed.
