# Delivery window in Request details, 22 December 2026

See [revision 1.30, sections 8 and 11.2](../../specs/physical-records-and-space-management.md)
and [Change dates before dispatch](../physical-space-operations.md#change-dates-before-dispatch).
The local evidence directory is `.runtime/inline-window-20261222`.

## Functional checks

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-09, SPM-10 | [Clock and time limits](../../frontend/webui/physical_delivery_window.py) and [dispatch form](../../frontend/webui/physical_dispatch_dates.py) | [Interface tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py) check the start and end times, a fixed deadline and time changes while the dialog is open. The clock sends no API request. |
| SPM-09, SPM-13 | [Request group](../../frontend/webui/physical_request_group_views.py) and [item details](../../frontend/webui/physical_request_screen.py) | The tests check one delivery window, selection changes, **Back**, hidden details, a common dispatch time and separate dispatch times. They also check one reason for two items. |
| SPM-11 | [Request group query](../../backend/services/api/physical_request_groups.py) | In the [API test](../../backend/services/api/tests/test_physical_request_groups.py), the first page contains one item. A second dispatch changes the summary. If the worker loses access to that dispatch, the summary excludes it. The API returns 404 after loss of all access. |

All 34 interface tests passed after the final layout change. All 77 request,
loan, access policy and catalogue tests passed. The runner removed its database. See `ui4.log`
and `api.log`. The API test client gave two dependency warnings.

At 1280 × 720, the dialog showed both example items and the history control.
The warning used the action row. The English and Arabic layouts used the
existing column for the two dates. The in-transit example showed the actual
dispatch time below its status.

At 390 × 844, the dispatch time left 48 pixels for the request title in
Arabic and 61 pixels in English. The status column now uses at most 48%
of the header width on small screens. In a second check, the example
title had 132 pixels in each language. The title fit on one line.
These checks used the actual dialog with sample data.

The first Chrome run timed out on **Back** in the date form. A separate
pointer check in both languages closed the form and kept both items selected.
The Chrome check now waits for the form to open and checks the affected
items before it uses **Back** with the keyboard. The second run passed
that check. A message then covered the **Staff queue** tab. The check now
waits for the message to close. The runner removed both databases.

The [Chrome workflow](../../tools/webui_browser_spaces.py) then passed in
English and Arabic. It covered single items, mixed states, a partial
dispatch, a common dispatch, the two queues and return. The date form
showed the two eligible items and excluded the third item. The checks
also covered a ten-item request with five items per page. The runner
removed the database. See `browser3/browser.log` and `browser3/lifecycle.json`.
The narrow header adjustment was checked separately with sample data.

The two-item Word to PDF conversion took 5,884.20 ms and 4,467.30 ms
in the first two English attempts. It took 2,645.11 ms in English and
2,728.78 ms in Arabic in the complete run. These are document generation
times. The interactive page limit applies to list operations.

## Catalogue

The English catalogue and the Arabic draft file contain the same 5,494
active keys in the same order. The 12 additions use the prefix
`spaces.ui.req_window_`. They cover the clock, start and end labels,
dispatch time, three window states and five messages for workers.
The reference, placeholder, terminology and file hash checks passed.
The merge kept existing text and its source information.

The first synchronization on `demo6` filled 12 source copies.
It protected 5,482 translations. The first local check counted the 12
expected replacements as changes to existing rows. A second synchronization
protected all 5,494 translations and changed zero rows. The database check
matched all active English definitions and all 12 new Arabic texts.
The new drafts still need review and publication. See `catalogue.log`,
`sync.log` and `sync2.log`. No schema change was necessary.

## General search

The host ran macOS 15.6.1 on ARM with eight logical CPUs and PostgreSQL
18.4. LLVM was unavailable. JIT compilation time does not apply.
The existing workload used one client and three repetitions. The data
included 51,003 aggregations, 153,009 records, 306,018 text chunks and
175,276 audit events. The one-minute host load ranged from 7.07 to 27.08.
The median was 14.63. Development and local checks overlapped this run.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 45.5 | 492.9 | 3,045.3 |
| Tab results | 684 | 111.0 | 580.3 | 2,336.5 |
| Audit history | 42 | 57.4 | 77.0 | 107.2 |
| Global Search page | 18 | 400.5 | 2,045.7 | 2,045.7 |
| Child aggregations | 339 | 112.6 | 143.2 | 204.2 |
| Contained records | 273 | 83.5 | 145.3 | 195.5 |
| Activity | 18 | 8.9 | 72.9 | 72.9 |
| All search samples | 1,566 | 97.7 | 363.3 | 3,045.3 |

One sample failed the 3,000 ms limit. The first reader request for
`broad_combined` on page 1 took 3,045.3 ms. It returned the first 1,000
of 204,012 matches. The previous maximum for search and filters was
[2,971.3 ms](physical-picklist-2026-12-22.md#performance).
The measurements do not establish a cause. The search code did not change.
The runner removed its database. See `general/results.json` for the timing
and `general/` for expected results, received results, plans and host data.

## Physical spaces

The populated API fixture used 105 Sites and 100 rooms per Site.
The request had 56 items. The tests checked the authorized pages, the
selected items, the page order and denied access. One client ran three
repetitions. The one-minute host load ranged from 7.00 to 16.03.
The median was 11.63. Each Chrome run used a separate database with
78,524 spaces and 76,800 slots at one Site. No other test suite ran
during the measurements.

| Operation | Samples | Previous median (ms) | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| All space API requests | 3,030 | 9.29 | 9.81 | 40.55 | 804.29 |
| All grouped request checks | 129 | 33.56 | 35.06 | 72.51 | 122.90 |
| Staff details, five items per page | 36 | 33.70 | 35.59 | 67.30 | 75.69 |
| Staff details, ten items per page | 18 | 40.06 | 38.96 | 48.24 | 48.24 |
| My requests, 50 items per page | 6 | 71.65 | 73.20 | 122.90 | 122.90 |
| All picklist checks | 39 | 32.98 | 36.24 | 48.54 | 55.08 |
| Select a tab | 54 | 16.50 | 15.50 | 22 | 27 |
| First display | 54 | 52.50 | 53.00 | 78 | 96 |
| Complete display | 54 | 63.50 | 64.00 | 85 | 96 |

The API rows include the named subsets. The last three rows measure
the same 54 tab changes. No sample exceeded 3 s. The runner removed all
three databases.

The combined check failed the profile comparison. The
[original reference](space-three-reference-2026-12-18.json) uses Chrome
159.0.8154.108. This run used 159.0.8154.113. Only the browser version
differed. All 205 comparable API groups stayed within the regression limits.
The original reference and limits did not change.

The previous column uses the [earlier run](physical-picklist-2026-12-22.md#performance)
in `.runtime/picklist-159/spaces/summary.json`. The entire profile matched.
The same comparison function found no regression in 312 groups.
See `spaces/summary.json`, `spaces/api/space-tree.json`,
`spaces/same-profile-comparison.json` and `metrics.log`.
