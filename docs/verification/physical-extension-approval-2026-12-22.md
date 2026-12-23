# Approval of loan extensions

This record covers [specification revision 1.31, section 8.2](../../specs/physical-records-and-space-management.md#approve-extension).
The local evidence directory is `.runtime/extension-approval-20261222/`.

## Requirements and checks

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-09, SPM-10 | [Loan form](../../frontend/webui/physical_loan_dialogs.py) and [comparison](../../frontend/webui/physical_extension.py) | [Interface tests](../../frontend/webui/interaction/tests/test_physical_extension.py) check one and two items, elapsed time across a clock change, dates, one reason, **Back** and the approval count. |
| SPM-10, SPM-13 | [Group actions](../../frontend/webui/physical_request_group_views.py) and [item actions](../../frontend/webui/physical_request_screen.py) | Separate different proposals. Check the time zone, the current and proposed calendars, the overdue warning and the direction of the arrow. Check the English and Arabic layouts. |
| SPM-09, SPM-11 | [Group API](../../backend/services/api/physical_request_groups.py) | [Route tests](../../backend/services/api/tests/test_physical_request_groups.py) check access, duplicate IDs, a different request, a previous version, search, order and loss of access to an item outside the filter. |
| SPM-09, SPM-10 | [Chrome workflow](../../tools/webui_browser_spaces.py) | Check two items, a common deadline, a required reason, **Back**, a single confirmation and both stored deadlines. |
| SPM-13 | [Performance checks](../../tools/physical_extension_performance.py) | Select 100 items in groups of 85 and 15. Check the summary, each page of five, reverse order, one group, a number, an empty result and denied access. |

All 78 API, loan, access policy and catalogue tests passed. Two dependencies
gave deprecation warnings. The runner removed the database. All 116 interface
tests passed. Nine tests cover extension approval. They include two different
times on the same day, the last deadline page and a late search result.
See `api.log`, `ui-final.log` and `final-unit.log`.

### English and Arabic

The full physical request workflow passed in Chrome in both languages.
The worker opened an extension for two items in transit, entered a reason
and selected **Back**. The next view kept the draft. One approval set the
new deadline on both items and removed both pending proposals. The runner
removed the database. See `browser/browser-results.json`, `browser/lifecycle.json`,
`browser/physical-extension-en.png` and `browser/physical-extension-ar.png`.

The two-item picklist took 6,077.06 ms to print in English and 2,433.07 ms
in Arabic. These times include document conversion. The three-second page
limit applies to interactive pages. See `browser/requests.jsonl`.

Separate Chrome checks used the approval form with sample data at 1,080 × 844
and 390 × 844. The header illustration left too little width for the English
title on the narrow screen. The narrow layout now hides the illustration.
The checks found no horizontal overflow. The expanded list can scroll
vertically. The search and reason fields kept focus. For the 100-item
example with two deadlines, the desktop dialog height was 510 pixels
with the list closed and 755 pixels with five items visible. See `screen3.log`.

## Catalogue

The English and Arabic files have 5,538 active keys in the same order.
The 44 new keys start with `spaces.ui.req_ext_`. No database migration
was necessary. The synchronization target was the local `demo6` database.

The first run filled 42 Arabic drafts. The check for unchanged rows
included the 42 source copies. It failed after the updates. A separate
read confirmed the new text and the English definitions. The last run
added two confirmation messages. It verified all 44 drafts and reported
no change to other Arabic rows. The catalogue reference, placeholder,
terminology, source and file hash checks passed. The drafts need review
and publication. See `catalogue.log`, `sync.log`, `verify.log` and `sync2.log`.

## General search

The host ran macOS 15.6.1 on ARM with eight logical CPUs and PostgreSQL
18.4. LLVM was unavailable. JIT compilation time did not apply. One client
ran three repetitions. The fixture had 51,003 aggregations, 153,009 records,
306,018 text chunks and 175,276 audit events. Other local checks ran at
the same time. The one-minute host load ranged from 18.68 to 127.93.
The median was 42.65. The measurements do not establish the cause of the
slow responses.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 48.25 | 881.00 | 2,900.60 |
| Tab results | 684 | 152.70 | 1,390.40 | 6,696.60 |
| Audit history | 42 | 104.68 | 187.11 | 234.33 |
| Global Search page | 18 | 778.35 | 5,107.20 | 5,107.20 |
| Child aggregations | 339 | 291.00 | 708.20 | 3,449.20 |
| Contained records | 273 | 224.40 | 457.70 | 812.20 |
| Activity | 18 | 20.81 | 158.89 | 158.89 |
| All search samples | 1,566 | 193.50 | 812.10 | 6,696.60 |

The check failed the three-second limit. The following table lists all
12 failures for the reader account. A dash indicates a sample within the limit.

| Operation | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) |
| --- | ---: | ---: | ---: |
| Aggregations, structured criteria, first page | — | — | 3,329.5 |
| Aggregations, no location, first page | 6,696.6 | 3,189.1 | 4,013.7 |
| Aggregations, inherited retention, first page | 3,044.2 | — | — |
| Global Search, first 10 results | 3,812.5 | 3,615.2 | 3,901.4 |
| Global Search, first 25 results | 5,107.2 | 4,654.8 | 4,829.0 |
| Child aggregations, offset 740 | — | — | 3,449.2 |

The runner removed its database. The `general/` directory contains
the queries, expected and actual results, plans, timings, host data,
failure report and cleanup record. See also `slow.log`. The general
search code did not change.

## Physical spaces

The first attempt stopped during fixture preparation. The handling command
returned `stale_version` before a timed extension read. The two tab checks
finished. The runner removed all three databases. See `spaces/api/failure.json`
and the cleanup records under `spaces/`.

The second attempt used the fixture connection for the handling commands.
It used the API for every timed read. The populated fixture had 105 Sites
with 100 rooms per Site. The existing request had 56 items. The new
request had 100 items. A single client made three passes. The one-minute
host load ranged from 29.90 to 41.43. The median was 34.61.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,171 | 16.01 | 66.13 | 1,409.58 |
| Grouped requests | 129 | 56.50 | 105.04 | 157.58 |
| Picklists | 39 | 61.53 | 70.95 | 71.89 |
| All extension reads | 141 | 36.27 | 47.18 | 76.75 |
| Summary without item rows | 3 | 35.29 | 43.82 | 43.82 |
| All 20 item pages | 60 | 36.46 | 43.49 | 76.75 |
| Common title, descending order | 60 | 41.78 | 47.77 | 59.63 |
| Group of 15 items | 9 | 30.76 | 36.71 | 36.71 |
| Exact number | 3 | 29.11 | 29.82 | 29.82 |
| No match | 3 | 28.76 | 30.03 | 30.03 |
| Denied access | 3 | 6.41 | 8.22 | 8.22 |

All API samples met the three-second limit. Each group of measurements
includes its subsets. The extension measurements cover inspection of the
selection. They exclude setup and approval. See `spaces2/api/space-tree.json`
for the request criteria, expected IDs, timings and execution plans.

### Browser and baseline comparisons

Both Chrome runs used independent databases. Each Site had 78,524 spaces
and 76,800 slots. No other test suite ran during the browser measurements.
The runner removed the API database and both browser databases.

| Tab change | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Selection | 54 | 13.00 | 27 | 54 |
| First display | 54 | 61.50 | 108 | 121 |
| Complete display | 54 | 65.50 | 109 | 121 |

The combined benchmark failed its profile check. The [original reference](space-three-reference-2026-12-18.json)
used Chrome 159.0.8154.108. The current browser was 159.0.8154.113. Only
the Chrome version differed. The original reference and limits did not change.
The separate comparison of 205 API groups against that reference flagged
six operations. The table identifies them with an asterisk.

The [previous run](physical-delivery-window-2026-12-22.md#physical-spaces)
used the same browser and fixture profile as this run. The comparison flagged
ten of 312 groups. All ten were API operations. The earlier host load had a
median of 11.63. It was 34.61 in this run. The tests do not isolate the
effect of host load. The extension fixture runs after these operations.

| Operation | Samples | Original median (ms) | Previous median (ms) | Current median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Loans due back, denied access * | 3 | 25.89 | 26.01 | 134.81 | 169.50 | 169.50 |
| Save packing | 3 | — | 180.83 | 301.37 | 313.06 | 313.06 |
| Review Site import, 78,525 spaces * | 6 | 740.36 | 738.28 | 1,288.06 | 1,409.58 | 1,409.58 |
| Completed inventory | 15 | 55.33 | 38.26 | 88.84 | 96.83 | 96.83 |
| Freeze room inventory | 3 | 116.33 | 43.70 | 106.10 | 124.41 | 124.41 |
| Preview inherited location | 3 | 86.00 | 40.34 | 91.68 | 748.15 | 748.15 |
| Receiving place, no match * | 3 | 68.68 | 75.62 | 132.82 | 133.15 | 133.15 |
| Receiving places * | 15 | 72.21 | 72.07 | 140.55 | 147.95 | 147.95 |
| Recommend 40 boxes with 56 members * | 3 | 312.15 | 306.07 | 532.34 | 609.13 | 609.13 |
| Preview six boxes * | 3 | 78.20 | 72.13 | 153.17 | 157.04 | 157.04 |

See `spaces2/summary.json`, `spaces2/same-profile-comparison.json`,
`api-details.log` and `metrics.log`. The previous results are in
`.runtime/inline-window-20261222/spaces/summary.json`.
