# Physical request delivery verification

24 December 2026. [Revision 1.39](../../specs/physical-records-and-space-management.md#confirm-delivery)
applies to the selected items in one delivery. The local evidence directory
is `.runtime/physical-handover-20261224/`.

## Requirement checks

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| SPM-06 and SPM-09. Verify one recipient for the selected dispatch. | The [group view](../../frontend/webui/physical_request_group_views.py) separates deliveries by recipient ID and dispatch time. The [dialog](../../frontend/webui/physical_loan_dialogs.py) sends one recipient ID with all the selected item IDs and versions. | The [interface tests](../../frontend/webui/interaction/tests/test_physical_handover.py) check recipients with the same name, separate dispatches, an empty check box and the confirmation control. |
| SPM-06 and SPM-12. Retain the item scans and worker identity. | The [scan service](../../backend/services/api/physical_loan_scans.py) checks the recipient badge against every line. The [loan service](../../backend/services/api/physical_loans.py) checks the locked items in one transaction. | The [group tests](../../backend/services/api/tests/test_physical_request_groups.py) check a wrong recipient badge, a resumed session, a missing scan, the final worker badge, a retry and two custody records. The [loan tests](../../backend/services/api/tests/test_physical_loans.py) check scan events and manual delivery. |
| SPM-11. Check the full selection before a page or confirmation. | The [inspection route](../../backend/services/api/physical_request_groups.py) checks the request, Site, aggregation, physical unit, state and version. | The group tests check a different request, a repeated ID, an old version, mixed dispatches, a wrong recipient and loss of access to an item outside the search results. |
| SPM-13. Keep the form compact and the selection stable. | The [item list](../../frontend/webui/physical_loan_items.py) shares the extension and return controls. The check box stays outside the item list. | The interface tests cover 1, 2, 3 and 100 items. They check all 20 pages, an empty result, a single match, a retry and confirmation of all 100 selected items. The [benchmark](../../tools/physical_extension_performance.py) checks each page against the expected IDs. |

## Functional checks

The first database run passed all 29 request and loan tests. The
catalogue test identified a missing entry in the list of retired drafts.
The old message was a generated draft. The [preservation check](../../tools/tests/arabic_preservation.py)
now identifies that key. The catalogue test and both new delivery tests
passed in a second database. Each run reported two test client deprecation
warnings. See `api.log` and `api2.log`.

The first interface run passed 250 checks and failed seven. The initial
load could reset a page after a quick click. The dialog now skips this
load after an inspection starts. A retry clears the old error text.
The Arabic tests now set the language for both the page and the test.
After these corrections and the retired draft entry, all 259 checks
passed. This total includes two more badge checks. The inventory matched
621 operations. See `ui.log`, `focused2.log` and `ui2.log`.

## Local catalogue

Only the local `demo6` application database received the catalogue update.
The check compared all 5,608 active English definitions with the database.
The new messages `spaces.ui.req_handover_one` and
`spaces.ui.req_handover_all` have unpublished Arabic drafts.
The sync retired `spaces.ui.req_verify_recipient`. It kept the previous
translations and their publication status. The catalogue checks verified
the order, terminology, parameters, source hashes and retained translation
history. This change needs no migration. The local services restarted and
passed the health check. See `sync.log`. All test databases were separate.

## Browser workflow

A notification covered an Arabic search field in the first browser run.
The test now waits for the notification to close before it clicks the
field. The first run also recorded two browser resize warnings. The
second run had no browser errors. See `browser-intercepted/` and
`browser/`.

The fixed workflow passed in English and Arabic in Chrome 159.0.8154.113.
The [browser checks](../../tools/webui_browser_spaces.py) used a manual
check for one item in English and a badge scan in Arabic. Both languages
also covered a two-item delivery. The worker went back and opened the
form again. The form required a new check. A six-item delivery covered
a selection across pages, a search and confirmation of all six items.

The following times include API work during the functional run. They
exclude the time to draw the page. The test used one browser. Each
language printed one two-item picklist. The standard Site benchmark
uses a separate fixture.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Request groups | 70 | 11.90 | 25.25 | 52.18 |
| Item details | 12 | 22.66 | 43.25 | 43.25 |
| Group details | 98 | 31.70 | 54.69 | 75.29 |
| Group decision | 12 | 66.47 | 112.52 | 112.52 |
| Group handling | 38 | 49.11 | 139.46 | 146.38 |
| Delivery inspection | 8 | 18.21 | 29.16 | 29.16 |
| Picklist | 2 | 24.87 | 29.43 | 29.43 |
| Print preview | 2 | 2,193.43 | 2,210.15 | 2,210.15 |

See `browser/browser-results.json`, `browser/requests.jsonl` and
`browser/lifecycle.json`. The runner removed its disposable database.

Compare the `physical-handover-paged` and `physical-review-paged`
images for the table header, reading direction and controls. The
`physical-handover-one`, `physical-handover-two` and
`physical-handover-search` images show the count and recipient check.
Each image has a copy for each language.

## Physical spaces

The [benchmark](../../tools/check_space_performance.py) used one client on
macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4. LLVM JIT was
unavailable. There was no JIT compilation time.
The API fixture had 105 Sites with 100 rooms each, 51,003
aggregations and 153,009 records. The API checks used three repetitions.
Each of the two runs also used two separate Chrome 159.0.8154.113
fixtures with 78,524 spaces and 76,800 slots each. No other test suite
ran during the browser measurements.

The one-minute load during the API checks in run 1 was 4.43 to 6.92, with a median of 5.21.
The one-minute load during the API checks in run 2 was 6.80 to 16.81, with a median of 13.15.

The [delivery fixture](../../tools/physical_extension_performance.py) used
100 items in one dispatch. It checked all 20 five-item pages in order
and in reverse title order. It checked the summary, a match for the last
number, an empty result and denied access. The expected IDs and order
matched. These measurements include the API response. They exclude
fixture preparation and changes to loan data.

| Operation | Run | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| All space API requests | 1 | 3,924 | 15.87 | 41.60 | 1,153.43 |
| Chrome, complete tab changes | 1 | 54 | 67.50 | 91.00 | 167.00 |
| Confirm delivery | 1 | 132 | 23.73 | 29.00 | 141.89 |
| Confirm delivery · Summary | 1 | 3 | 25.69 | 32.07 | 32.07 |
| Confirm delivery · All pages | 1 | 60 | 23.84 | 29.00 | 33.97 |
| Confirm delivery · Reverse title order | 1 | 60 | 23.77 | 26.66 | 141.89 |
| Confirm delivery · One number | 1 | 3 | 22.71 | 26.56 | 26.56 |
| Confirm delivery · No matches | 1 | 3 | 20.28 | 22.96 | 22.96 |
| Confirm delivery · Denied access | 1 | 3 | 15.31 | 15.85 | 15.85 |
| Advance booking pages | 1 | 60 | 1,007.15 | 1,069.14 | 1,153.43 |
| All space API requests | 2 | 3,924 | 16.80 | 48.26 | 1,160.74 |
| Chrome, complete tab changes | 2 | 54 | 68.00 | 95.00 | 408.00 |
| Confirm delivery | 2 | 132 | 24.27 | 30.03 | 148.64 |
| Confirm delivery · Summary | 2 | 3 | 27.22 | 36.42 | 36.42 |
| Confirm delivery · All pages | 2 | 60 | 24.11 | 30.45 | 148.64 |
| Confirm delivery · Reverse title order | 2 | 60 | 24.45 | 27.73 | 31.02 |
| Confirm delivery · One number | 2 | 3 | 23.60 | 26.99 | 26.99 |
| Confirm delivery · No matches | 2 | 3 | 24.85 | 25.41 | 25.41 |
| Confirm delivery · Denied access | 2 | 3 | 15.35 | 16.67 | 16.67 |
| Advance booking pages | 2 | 60 | 55.12 | 152.24 | 1,160.74 |

The API totals include the checks for each operation. Across both runs,
the 264 delivery checks had a median of 23.94 ms. The 95th percentile
was 29.67 ms. The maximum was 148.64 ms. In both runs, the query plan
for the last unfiltered page showed 100 authorized items and a limit of
five rows. The same check for a user without access returned no rows.

### Comparison

The [original reference](space-three-reference-2026-12-18.json) used
Chrome 159.0.8154.108. The comparison used only the 205 common API
groups. The two full comparisons used Chrome 159.0.8154.113 and 353
common groups. A regression requires a median increase of at least
50 ms and at least 30 percent. The reference files and limits stayed
the same. The new delivery checks have no previous baseline.

| Reference | Run 1 | Run 2 |
| --- | --- | --- |
| Original API reference | Pass | Pass |
| Earlier full reference in `reasons-164-reference` | Pass | Pass |
| [Date proposal run](physical-date-proposals-2026-12-24.md) | Fail on advance booking pages | Pass |

**Run 1 failed the comparison for advance booking pages.** The median
increased from 53.63 ms to 1,007.15 ms. Run 2 had a median of 55.12 ms.
Each run had 60 samples for these pages. In the date proposal run,
14 samples took at least 500 ms. The counts were 32 in run 1 and one
in run 2. The measurements do not establish the cause. The advance
booking query did not change in this revision. Keep the first result
for a separate performance review.

No physical space sample exceeded three seconds in either run.
See `spaces/` and `repeat2/` for the two complete runs. Each directory
contains `summary.json`, the comparison files and `api/space-tree.json`.
The API file includes the expected results, samples and query plans.
The two browser records are in `tabs-1/` and `tabs-2/`.

## General search

The [search benchmark](../../tools/check_search_performance.py) used the
existing workload. It did not include the separate storage stress test.
One client ran three repetitions on macOS 15.6.1 with eight logical CPUs
and PostgreSQL 18.4. LLVM JIT was unavailable. There was no compilation
time. The one-minute load ranged from 8.67 to 41.90. The median was 12.59.

The database contained 51,003 aggregations, 153,009 records, 306,018 text
chunks and 175,276 audit events. The standard page size was 100 and the
result limit was 1,000. The Global Search page checks used 10 and 25
results per page. The 18 samples include the three reader checks for the first page of 25.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 49.70 | 665.90 | 2,619.30 |
| Tab results | 684 | 109.00 | 530.50 | 2,515.10 |
| Audit history | 42 | 63.66 | 104.80 | 186.59 |
| Global Search page | 18 | 425.30 | 7,063.00 | 7,063.00 |
| Global Search, first page of 25, reader | 3 | 2,036.40 | 7,063.00 | 7,063.00 |
| Child aggregations | 339 | 121.70 | 151.80 | 269.10 |
| Contained records | 273 | 90.50 | 153.00 | 197.90 |
| Activity | 18 | 10.34 | 117.16 | 117.16 |
| All search samples | 1,566 | 104.40 | 391.20 | 7,063.00 |

The result checks passed. The timing check failed. One response exceeded
three seconds. The reader searched records and aggregations for
`common OR universal`. The first page returned 25 results. The three
times were 2,015.70, 2,036.40 and 7,063.00 ms, in order.
Keep the third sample for a separate performance review.

See `general/reader-global-ui-page.json` for the result identifiers,
scores and times. The `general/` directory also contains the plans,
expected results, host samples and cleanup record.

## Cleanup

The runners removed all 12 disposable databases. The API tests used two.
The browser workflow used two. Each complete space benchmark used three.
General search used one. The interrupted run used one and stopped during
setup. Its cleanup record is in `repeat/api/cleanup.json`. It supplied
no performance samples. See `cleanup.log` for all 12 removal records.
