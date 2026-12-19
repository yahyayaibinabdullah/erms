# Child movements and aggregation labels

18 December 2026

See [SPM-04 and SPM-06](../physical-space-implementation.md#child-movements-and-aggregation-labels-on-18-december-2026)
and the [operator procedure](../physical-space-operations.md#move-selected-child-aggregations).
The [measurements](child-movement-2026-12-18.json) include the sample count,
median, 95th percentile and maximum for each operation. The local evidence
directory is `.runtime/child-movement-review/`.

## Functional checks

The placement and scanning API suites passed 43 tests. The tests checked
that a user with view access alone could not select a child. A request with
a stale version left the parent in its original space. A valid move changed
the parent and the selected child. The other child stayed in the original
space. The label response was identical before and after box placement.

The WebUI suites passed 75 tests. A separate Chrome check used the actual
dialogs with sample data. It covered English and Arabic, narrow and wide
windows, selection on two pages, cancellation, review and the unplaced box.
Both shelf names and addresses were visible. The address kept its
left-to-right order.

The Chrome `physical-placement` run passed all 16 checks against the
local API in English and Arabic. It covered the movement review at
desktop width and at 375 pixels, the return to the form, packing, box
placement, inherited locations and box replacement. The runner removed
its disposable database. See `placement/lifecycle.json` and
`placement/browser-results.json` in the local evidence directory.

Chrome produced one A4 page with four copies in each language. ZXing read
all eight QR codes and all eight Code 128 barcodes from the two rendered
pages. All codes gave the same identifier. This check used PDF output.
It did not use a physical printer or scanner.

The catalogues have 5,212 keys in the same order. The change added 16 keys
and changed `spaces.ui.accompanying`. The 17 Arabic drafts need review.
The three catalogue tests passed. They checked the source hash, coverage,
placeholders, terminology and the protection of published translations.
The API and catalogue test runners removed their disposable databases.

## Physical spaces

The [space benchmark](../physical-space-release.md#space-performance-check-after-each-change)
used a populated API fixture with 105 Sites, 51,003 aggregations and
153,009 records. One client made 1,872 requests. The median was 12.51 ms.
The 95th percentile was 58.30 ms. The maximum was 1,023.25 ms. The host
had eight CPUs and PostgreSQL 18.4 without JIT support. The one-minute
load average ranged from 9.13 to 18.47 with a median of 11.67.

The reader requested all 14 pages of 55 children three times. The last
page contained three children. The database plan showed one set of 55
authorized rows. The count and the page used that set. The first page
returned four rows. The empty case returned zero. The table gives times
in milliseconds.

| Child selector | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Four per page | 42 | 30.11 | 37.66 | 44.11 |
| Empty | 3 | 8.96 | 10.44 | 10.44 |
| Access denied | 3 | 3.21 | 3.67 | 3.67 |
| Empty, access denied | 3 | 3.42 | 3.46 | 3.46 |
| Earlier page size of 25 | 9 | 33.18 | 39.98 | 39.98 |
| Earlier page size of 25, access denied | 3 | 3.41 | 3.50 | 3.50 |

The earlier 25-item request had a median of 19.09 ms in the
[reference run](space-three-reference-2026-12-18.json). This run added
the location-change check and the total. The median increased by 14.09 ms.
The reference has no four-item group. The local `spaces/api/space-tree.json`
file contains the expected IDs, timings and database plans.

Two Chrome runs checked the three detail tabs for a Site with 78,524
spaces, one room and a small Site. The 54 tab checks passed. The table
gives times in milliseconds for the large Site. Each row has six samples.
The completion time includes the capacity figures on Properties.

| Tab | Median to first display | Median to completion | p95 to completion | Maximum to completion |
| --- | ---: | ---: | ---: | ---: |
| Properties | 55.5 | 83.5 | 110 | 110 |
| Holdings | 61.5 | 61.5 | 108 | 108 |
| Event history | 59.5 | 59.5 | 122 | 122 |

No space measurement exceeded three seconds. No median increase reached
both 50 ms and 30 percent. The runner removed all three space databases.
The local `spaces/summary.json` file has the comparison and each tab check.

## General search

The shared access check has a new option for child movement. The general
search queries do not use this option. The existing workload ran three
times with one client after 120 seconds of idle time. The fixture included
51,003 aggregations, 153,009 records and 306,018 chunks. The host used
macOS 15.6.1, eight CPUs and PostgreSQL 18.4 without JIT support. The
one-minute load average ranged from 7.12 to 45.15 with a median of 20.41.
Other local work ran during this check. This run cannot isolate the effect
of host load.

The result checks passed. Ten of 1,566 samples exceeded three seconds.
The timing check failed. The median was 211.1 ms. The 95th percentile
was 930.8 ms. The maximum was 5,483.6 ms. All overruns were first pages
for the permitted reader. The table gives times in milliseconds.

| Request | Samples | Median | p95 | Maximum | Each sample above 3,000 ms |
| --- | ---: | ---: | ---: | ---: | --- |
| Records, combined search | 3 | 2,638.3 | 5,483.6 | 5,483.6 | 5,483.6 |
| Records, content search | 3 | 2,854.3 | 4,324.1 | 4,324.1 | 4,324.1 |
| Records, no location | 3 | 3,398.1 | 3,409.1 | 3,409.1 | 3,398.1 and 3,409.1 |
| Global Search, 10 results | 3 | 4,384.0 | 4,717.8 | 4,717.8 | 4,717.8, 4,235.7 and 4,384.0 |
| Global Search, 25 results | 3 | 4,272.0 | 4,531.9 | 4,531.9 | 4,531.9, 4,233.5 and 4,272.0 |

The search runner removed its database. The local `search-summary.json`
file has the statistics for each operation. The `search/` directory has
the criteria, results, timings, plans and cleanup record.
