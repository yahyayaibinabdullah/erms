# Delivery location checks

24 December 2026. [Revision 1.40](../../specs/physical-records-and-space-management.md#confirm-delivery)
applies to dispatch and confirmation of delivery. The local evidence
directory is `.runtime/physical-delivery-location-20261224/`.

## Requirement checks

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| SPM-04 and SPM-09. Separate the delivery location from the recipient and instructions. | The [dispatch form](../../frontend/webui/physical_loan_dialogs.py) accepts an optional destination. The [item view](../../frontend/webui/physical_request_screen.py) identifies the delivery location during transit and the loan. | The [loan tests](../../backend/services/api/tests/test_physical_loans.py) check the location after manual delivery, including inherited custody. |
| SPM-09 and SPM-13. Show the recorded place and let the worker correct it at handover. | The pencil opens a field in the summary. The confirmation command includes a correction only if the worker enters a different place. | The [interface tests](../../frontend/webui/interaction/tests/test_physical_handover.py) cover an existing or absent location, cancellation, spaces only and a correction. A 100-item check keeps the edit across 20 pages and two searches. |
| SPM-06 and SPM-12. Keep custody unchanged during a scan. | The [scan service](../../backend/services/api/physical_loan_scans.py) checks the physical units and badges. The [loan command](../../backend/services/api/physical_loans.py) applies the place and custody transfer together. | The [group tests](../../backend/services/api/tests/test_physical_request_groups.py) resume a scan, reject a duplicate, a missing item and incorrect badges, and check the original place before confirmation. They verify the new Arabic location, worker and recipient on both items after a retry. |

## Local checks

All 30 database tests passed. The test client reported two deprecation
warnings. The runner removed its disposable database. See `api.log`.

All 296 interface, locale and tool tests passed. The inventory matched
621 operations. The focused delivery checks also passed. The larger
suite includes these checks. The initial commands needed the asynchronous
test mode and the WebUI interpreter for the catalogue checker. See
`focused2.log` and `ui2.log`.

## Local catalogue

The English catalogue and the Arabic artifact contain the same 5,612
active keys in the same order. The checks verified source hashes, Arabic
terminology, placeholders, wording and provenance. All 5,608 previous
entries stayed the same.

The sync checked the local database name before the update. Only
`demo6` received the catalogue update. The four new messages in
`spaces.ui` are `req_delivery_location`, `req_edit_delivery_location`,
`req_cancel_location_edit` and `req_keep_delivery_location`. All four
Arabic translations are drafts for review. All other Arabic rows kept
their text and publication status. This revision needs no migration.
The managed stack restarted and passed its health check. See `sync.log`.

## Browser workflow

The first run stopped at a case-sensitive test for the label in the item
details. The screenshot showed the correct value and an uppercase label.
The test now ignores letter case for that label. It still checks the exact
location in both the interface and the custody record. The runner removed
the first database. See `browser-first/failure-2.png`.


The complete workflow passed in English and Arabic in Chrome 159.0.8154.113.
The [browser checks](../../tools/webui_browser_spaces.py) used a manual
check for one item in English and a badge scan in Arabic. Both languages
also covered a two-item delivery. The worker went back and opened the
form again. The form required a new check. A six-item delivery covered
a selection across pages, a search and confirmation of all six items.

In English the worker changed “Reading room” to “Desk 4”. In Arabic
the worker changed “قاعة المطالعة” to “المكتب ٤”. The two-item test
cancelled the edit and checked that both items kept “Building 8”.
The six-item test checked the empty location. The browser measured
the fields at desktop width and at 390 × 844 pixels. The local
`browser/delivery-location-*.png` files show the dispatch field,
the summary, the edit control and the direction of the text.

The following times include API work during the functional run. They
exclude the time to draw the page. The test used one browser. Each
language printed one two-item picklist. The standard Site benchmark
uses a separate fixture.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Request groups | 70 | 47.88 | 164.25 | 326.94 |
| Item details | 12 | 88.13 | 738.34 | 738.34 |
| Group details | 98 | 73.63 | 163.55 | 213.84 |
| Group decision | 12 | 197.02 | 759.85 | 759.85 |
| Group handling | 38 | 149.37 | 377.00 | 482.07 |
| Delivery inspection | 8 | 36.05 | 80.26 | 80.26 |
| Start a scan session | 5 | 69.78 | 81.49 | 81.49 |
| Scan a label | 12 | 46.11 | 84.45 | 84.45 |
| Finish item scans | 5 | 37.60 | 156.54 | 156.54 |
| Picklist | 2 | 109.40 | 125.12 | 125.12 |
| Print preview | 2 | 10,386.50 | 10,562.16 | 10,562.16 |

The scan times cover picking, dispatch, delivery, receipt and reshelving.
Only the two print conversions exceeded three seconds in this workflow.
The call to `/api/v1/physical-requests/groups/3/picklist/print` took 10,562.16 ms (HTTP 200).
The call to `/api/v1/physical-requests/groups/11/picklist/print` took 10,210.84 ms (HTTP 200).

See `browser/browser-results.json`, `browser/requests.jsonl` and
`browser/lifecycle.json`. The runner removed its disposable database.

## Physical spaces

The [Site benchmark](../../tools/check_space_performance.py) ran twice
on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4. LLVM JIT
was unavailable. There was no JIT compilation time. Each run used one
client and three API repetitions. The API fixture had 105 Sites with
100 rooms each, 51,003 aggregations and 153,009 records. The one-minute
host load ranged from 5.69 to 15.94 in run 1 and from 4.37 to 6.38 in
run 2. The medians were 7.00 and 5.14.

Each run used two separate Chrome 159.0.8154.113 fixtures. Each fixture
had a Site with 78,524 spaces and 76,800 slots. No other test suite ran
during the browser measurements. The API measurements include the
authenticated request and response. The delivery samples measure
inspection of a 100-item selection. They exclude setup and custody changes.

| Operation | Run | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| All space API requests | 1 | 3,924 | 17.99 | 50.38 | 1,582.73 |
| All space API requests | 2 | 3,924 | 16.62 | 45.02 | 1,294.18 |
| Chrome, complete tab changes | 1 | 54 | 64.00 | 100.00 | 120.00 |
| Chrome, complete tab changes | 2 | 54 | 63.00 | 121.00 | 134.00 |
| Confirm delivery | 1 | 132 | 30.57 | 37.10 | 74.41 |
| Confirm delivery | 2 | 132 | 25.14 | 31.86 | 133.28 |
| Confirm delivery · Summary | 1 | 3 | 32.65 | 34.50 | 34.50 |
| Confirm delivery · Summary | 2 | 3 | 29.29 | 45.15 | 45.15 |
| Confirm delivery · All item pages | 1 | 60 | 30.20 | 37.49 | 49.13 |
| Confirm delivery · All item pages | 2 | 60 | 27.26 | 32.53 | 133.28 |
| Confirm delivery · Common title in reverse order | 1 | 60 | 31.17 | 35.94 | 74.41 |
| Confirm delivery · Common title in reverse order | 2 | 60 | 23.86 | 26.94 | 30.00 |
| Confirm delivery · One item number | 1 | 3 | 25.93 | 30.92 | 30.92 |
| Confirm delivery · One item number | 2 | 3 | 23.68 | 26.74 | 26.74 |
| Confirm delivery · No matches | 1 | 3 | 21.47 | 23.02 | 23.02 |
| Confirm delivery · No matches | 2 | 3 | 20.36 | 22.34 | 22.34 |
| Confirm delivery · Denied access | 1 | 3 | 15.01 | 15.66 | 15.66 |
| Confirm delivery · Denied access | 2 | 3 | 15.30 | 18.33 | 18.33 |
| Advance booking | 1 | 75 | 101.93 | 1,518.59 | 1,582.73 |
| Advance booking | 2 | 75 | 51.90 | 1,099.13 | 1,294.18 |
| Advance booking · All item pages | 1 | 60 | 1,134.14 | 1,518.59 | 1,582.73 |
| Advance booking · All item pages | 2 | 60 | 58.95 | 1,099.13 | 1,294.18 |
| Advance booking · Denied access | 1 | 3 | 32.04 | 34.51 | 34.51 |
| Advance booking · Denied access | 2 | 3 | 24.27 | 29.93 | 29.93 |
| Grouped requests | 1 | 129 | 36.69 | 76.70 | 116.21 |
| Grouped requests | 2 | 129 | 35.84 | 76.67 | 131.14 |
| Picklists | 1 | 39 | 37.34 | 44.89 | 45.97 |
| Picklists | 2 | 39 | 32.43 | 38.23 | 38.87 |
| Approve extension | 1 | 141 | 27.04 | 34.34 | 39.58 |
| Approve extension | 2 | 141 | 23.19 | 28.68 | 38.79 |
| Request return | 1 | 141 | 27.00 | 35.39 | 65.15 |
| Request return | 2 | 141 | 24.54 | 29.64 | 36.40 |
| Reject extension | 1 | 141 | 26.27 | 34.13 | 130.79 |
| Reject extension | 2 | 141 | 23.87 | 27.29 | 33.69 |
| Receive return | 1 | 132 | 29.47 | 48.91 | 100.90 |
| Receive return | 2 | 132 | 26.06 | 31.36 | 40.93 |
| Confirm reshelving | 1 | 132 | 44.47 | 56.91 | 191.14 |
| Confirm reshelving | 2 | 132 | 40.35 | 47.02 | 76.88 |

The operation rows include subsets of the API total. Across both runs,
the 264 delivery checks had a median of 27.38 ms, a 95th percentile
of 35.82 ms and a maximum of 133.28 ms. Each run checked the identifiers
on all 20 pages. The last page plan limited the reader to five items.
The same plan step returned zero items for a user without access.

### Comparison with the retained measurements

A median increase of at least 50 ms and at least 30 percent fails the
comparison. The [original reference](space-three-reference-2026-12-18.json)
used Chrome 159.0.8154.108. Only the common API groups apply to this
reference. Both full comparisons used Chrome 159.0.8154.113.

| Reference | Common groups | Run 1 | Run 2 |
| --- | ---: | --- | --- |
| Original API reference | 205 | Pass | Pass |
| Earlier full reference in `reasons-164-reference` | 353 | Pass | Pass |
| [Previous delivery run](physical-delivery-verification-2026-12-24.md), second measurement | 359 | Fail on advance booking pages | Pass |

**Run 1 failed the comparison for advance booking pages.** The median
increased from 55.12 ms to 1,134.14 ms. The increase was 1,079.02 ms.
Run 2 used the same code, settings and reference. Its median was 58.95 ms.
Of 60 samples per run, 35 took at least 500 ms in run 1 and six in run 2.
One sample took at least 500 ms in the previous delivery run. These
measurements do not establish the cause. Keep the first failure for
separate review. No Site sample exceeded three seconds.

The `spaces/` and `repeat/` directories contain the two reports.
Each directory includes `summary.json`, all three comparison files,
the expected results, sample times and plans in `api/space-tree.json`
and the two browser runs. The reference files and thresholds did not change.

## General search

One client ran three repetitions on macOS 15.6.1 with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
4.54 to 9.63. The median was 6.59. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,276 audit
events. The standard page size was 100. The result limit was 1,000.
The Global Search interface checks used pages of 10 and 25 results.
The [search benchmark](../../tools/check_search_performance.py) used the
existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 61.95 | 508.70 | 3,652.20 |
| Tab results | 684 | 122.40 | 562.30 | 2,475.20 |
| Audit history | 42 | 58.62 | 81.50 | 150.36 |
| Global Search page | 18 | 416.90 | 2,172.50 | 2,172.50 |
| Child aggregations | 339 | 116.00 | 159.00 | 179.80 |
| Contained records | 273 | 97.60 | 151.50 | 192.70 |
| Activity | 18 | 12.86 | 109.68 | 109.68 |
| All search samples | 1,566 | 110.40 | 431.40 | 3,652.20 |

The result checks passed. **The timing check failed.** The first
page of the reader's combined search for `common OR universal`
exceeded three seconds. The search found 204,012 matches across
records and aggregations. The first page contained 100 results.
The three first-page times were 3,652.20, 2,819.50 and 2,382.90 ms,
in order. The first response included 3,428.50 ms for ranking.
Keep this sample for a separate performance review.

See `general/results.json` for the `broad_combined` case and timing
details. The `general/` directory contains the criteria, expected
counts, identifiers, scores, plans, host samples and cleanup record.
This revision did not change the search code.

## Cleanup

The runners removed all ten disposable databases. They used one for
the service tests, two for the functional browser runs, six for the
Site measurements and one for general search. See `cleanup.log` for the
removal records. No test used the local application database.
