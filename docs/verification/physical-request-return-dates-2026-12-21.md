# Physical request return dates, 21 December 2026

See [specification 1.24, sections 8.2 and 11](../../specs/physical-records-and-space-management.md)
and [Check the return date](../physical-space-operations.md#check-the-return-date).
The change affects the two queues and the item dialog. It does not change the
approval rules, loan period, reminders, access rules or database schema.

## Functional checks

| Requirement | Check | Evidence |
| --- | --- | --- |
| SPM-09 | Show the requested return time before approval. Keep an alternative separate until acceptance. Check access after removal of a Site grant. | [Request tests](../../backend/services/api/tests/test_physical_requests.py) |
| SPM-10 | Sort fixed dates and durations in both directions across pages. Check actual dispatch, a fixed deadline and an approved extension. | [Loan tests](../../backend/services/api/tests/test_physical_loans.py) |
| SPM-10 | Check Arabic duration forms, a local date in a new year, a late item, receipt and termination before dispatch. | [Display tests](../../frontend/webui/tests/test_physical_return_date.py) |
| SPM-13 | Compare the date, indicator and calendar with the queue. Check both languages through receipt and reshelving. | [Chrome workflow](../../tools/webui_browser_spaces.py) |
| SPM-13 | Check all 56 items on three pages in each authorized queue. Check the empty personal queue and denied staff access for the other user. | [Space measurements](../../tools/physical_space_performance.py) |

The API, loan and catalogue suite passed 46 tests. The display, locale and
selector suite passed 36 tests. The first display test expected plain digits.
The renderer adds direction marks around a number in a message. The revised
test checks the marks in English and Arabic.

Chrome checked the application dialog with sample data at widths of 375,
768 and 1,400 pixels. The five cases were a proposal, a fixed approval, an
approved duration, an active deadline and an overdue item. The calendar
and the date fit in all 30 cases. At 375 pixels, the original table needed
811 pixels in English and 848 pixels in Arabic. The revised rows fit the
275 pixels available in the sample. The staff checkboxes also fit.

## Catalogue

The English and Arabic files have 5,325 active keys in the same order. The
checks for references, placeholders, text, provenance, hashes and the 35
approved glossary mappings passed. All 19 new Arabic drafts passed the
generator checks. When applied to the entire administrator export, the
draft generator reports the same 14 findings in older text before and after
this change. The export retains that text and its provenance.

The synchronization used only `demo6`. The English definitions already
matched the files. The missing-only update stored 19 Arabic drafts. All
5,306 earlier Arabic translations kept their text and publication data.
Review the drafts before publication. The
[measurement file](physical-request-return-dates-2026-12-21.json) lists the new keys.

## General search

The existing workload used one client and three repetitions on macOS 15.6.1
with eight processors and PostgreSQL 18.4. The fixture had 51,003 aggregations,
153,009 records, 306,018 text chunks and 175,269 audit events. The minimum,
median and maximum one-minute loads were 8.54, 11.61 and 20.86. PostgreSQL
did not have JIT. Search used 4 MB of work memory. The runner used the default
interval after loading. No sample exceeded three seconds. The longest sample
was the first page of a broad metadata search. The change did not affect
full-text scoring or text evidence. These results exclude large-text stress tests.

Times are in milliseconds.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| All search checks | 1,566 | 97.05 | 366.40 | 2,966.30 |
| Activity | 18 | 23.94 | 495.95 | 495.95 |
| Advanced Search and filters | 684 | 107.55 | 502.00 | 2,863.00 |
| Child aggregations | 339 | 109.80 | 141.00 | 187.10 |
| Audit Trail | 42 | 62.84 | 79.60 | 130.68 |
| Contained records | 273 | 82.10 | 137.60 | 154.00 |
| Global Search | 192 | 46.05 | 583.90 | 2,966.30 |
| Global Search pages | 18 | 404.65 | 2,343.00 | 2,343.00 |

## Space performance

The [space runner](../../tools/check_space_performance.py) used the
[existing reference](space-three-reference-2026-12-18.json). The reference
has 246 groups. A median increase of at least 50 ms and at least
30 percent fails the comparison. The new date sorts have no earlier sample.

The API fixture used 105 Sites, 100 rooms per Site, 51,003 aggregations and
153,009 records. The client made three requests per page. The queue check
used 56 submitted items and pages of 25. It verified the proposed time,
equal-date order, last page, absent deadline and permissions.
The one-minute load ranged from 18.61 to 33.33. The median was
26.44. The 2,841 API samples had a median of 9.24 ms, a 95th
percentile of 36.38 ms and a maximum of 755.04 ms.

The two Chrome runs each used a Site with 78,524 spaces and 76,800 slots.
One English session selected each tab three times at each location per run.
The 54 selections include the large Site, one room and a small control Site.
The browser ran without another test suite. The table gives API times for
the queues and completion times for the tabs. All times are in milliseconds.

| Operation | Samples | Reference median | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| My requests | 9 | 21.73 | 21.91 | 25.82 | 25.82 |
| Staff queue | 9 | 19.19 | 20.92 | 29.85 | 29.85 |
| Filtered staff queue | 3 | 21.96 | 36.18 | 707.16 | 707.16 |
| My requests by return date | 9 | New | 17.77 | 20.89 | 20.89 |
| Staff queue by return date | 9 | New | 23.48 | 35.54 | 35.54 |
| Empty personal queue by return date | 3 | New | 15.24 | 15.49 | 15.49 |
| Denied staff queue by return date | 3 | New | 27.89 | 36.06 | 36.06 |
| Site properties | 6 | 89.00 | 84.00 | 92.00 | 92.00 |
| Site holdings | 6 | 86.50 | 68.00 | 86.00 | 86.00 |
| Site history | 6 | 66.00 | 60.00 | 129.00 | 129.00 |
| Room properties | 6 | 98.00 | 79.50 | 95.00 | 95.00 |
| Room holdings | 6 | 54.50 | 60.50 | 70.00 | 70.00 |
| Room history | 6 | 49.00 | 45.50 | 54.00 | 54.00 |
| Small Site properties | 6 | 64.50 | 68.00 | 78.00 | 78.00 |
| Small Site holdings | 6 | 72.00 | 72.00 | 79.00 | 79.00 |
| Small Site history | 6 | 58.50 | 64.00 | 68.00 | 68.00 |

No sample exceeded three seconds. All reference comparisons passed.

## Evidence and cleanup

The first English and Arabic browser run passed. In a subsequent run,
repeated changes to the browser width closed the navigation drawer.
The test could not open Physical spaces after the staff queue check.
The final test limits the queue width for the additional checks. It retains
the phone viewport check and the repeated navigation. All four browser
checks passed. See the narrow views and the item dialogs in
`.runtime/return-date-20261221/browser-verified/`.

The local directory `.runtime/return-date-20261221/` contains the raw
measurements, expected results, plans and host data in `search/` and
`spaces/`. See `dimensions.json` for the sample calendar checks. The
runners removed all eight disposable databases. They used one for API and
catalogue tests, three for browser workflows, one for general search and
three for the space benchmark.
