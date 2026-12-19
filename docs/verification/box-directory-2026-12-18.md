# Boxes tab checks on 18 December 2026

This report covers SPM-03 and SPM-06 in
[section 4.3](../../specs/physical-records-and-space-management.md#43-boxes-capacity-and-reservations).
The [measurements](box-directory-2026-12-18.json) give times in milliseconds.
They include the sample counts, medians, nearest-rank 95th percentiles and
maximum times for each operation. The local evidence directory is
`.runtime/boxes-listing-20261218/`.

## Functional checks

The final Chrome run passed all 18 steps in English and Arabic. It covered
registration, placement, replacement and the comparison of both locations
and capacity. It included a narrow screen and keyboard operation. See
`placement-bilingual/browser.log` and the screen captures in that directory.
Earlier runs exposed problems in the test selectors and the language switch.
The test now selects the specified row and clicks **Save** in Preferences.

All 77 WebUI interaction tests passed in 62.23 seconds. See `ui-final.log`.

The first API run passed 33 checks. Three checks failed because the SQL
expression for capacity used an unqualified column name. All three passed
after the correction. The final nine checks passed. They covered the API
policy list, the translation files, the protection of published translations,
box access, ordering, references and registration before Site creation.
See `api.log`, `ordering.log` and `verification.log`. The runners removed
all disposable databases, including those from unsuccessful runs.

The English and Arabic catalogues each contain 5,257 entries. The hash check
passed. All 11 new Arabic drafts passed the draft checks. They need review.
The draft generator reported 14 warnings for 13 other keys in the full
Arabic file. The same checks on the previous commit gave the same warnings.
The existing translations did not change.

## Physical spaces

The [space benchmark](../physical-space-release.md#space-performance-check-after-each-change)
passed. No sample exceeded three seconds. No median increase reached
both 50 ms and 30% against the
[original reference](space-three-reference-2026-12-18.json).
The runner removed the API database and both Chrome databases.

The populated API fixture had 105 Sites, 263 boxes, 51,003 aggregations and
153,009 records. One client made 2,520 requests. The median was 8.38 ms,
the 95th percentile was 37.60 ms and the maximum was 722.79 ms.
The one-minute load average ranged from 7.96 to 10.83. The median was 8.73.
PostgreSQL 18.4 ran on an eight-CPU Mac without JIT support.

The reader requested all 53 pages three times for each order. Each page
contained five boxes except the last page, which contained three. The
check compared the IDs and order, count, external references, locations
and capacity data. The user without access received zero rows and a zero
total in each order. These are API response times.

| Order | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Box code | 159 | 5.15 | 10.14 | 26.77 |
| Assigned location | 159 | 8.06 | 10.40 | 32.71 |
| Current location | 159 | 7.58 | 16.66 | 22.67 |
| Capacity | 159 | 18.55 | 22.92 | 37.31 |
| Box code, access denied | 3 | 7.76 | 7.80 | 7.80 |
| Assigned location, access denied | 3 | 7.64 | 8.13 | 8.13 |
| Current location, access denied | 3 | 6.90 | 10.76 | 10.76 |
| Capacity, access denied | 3 | 7.79 | 8.87 | 8.87 |

The first-page plans in `spaces/api/space-tree.json` used the current
and assigned box indexes. The capacity plan read 56 current members.
The assigned branch excluded the same 56 members from the reservation
count. The query checked access as a set and returned one page.

### Earlier page size

The previous list used 50 rows. These checks keep the same page size.
The prior run used the same fixture and client count. Its one-minute
load average ranged from 7.92 to 152.86, with a median of 77.63.
The host loads differ. These measurements cannot isolate the effect of
the code change. The table gives medians.

| Request | Samples per run | Original reference | Previous list | Revised list |
| --- | ---: | ---: | ---: | ---: |
| Box directory | 18 | 7.78 | 6.84 | 9.62 |
| Code prefix | 18 | 7.18 | 8.15 | 9.77 |
| No match | 3 | 5.60 | 4.42 | 3.95 |

### Large Site

Two separate Chrome runs measured 54 tab changes across the large Site,
one room and a small Site. The large Site had 78,524 spaces and 76,800
slots. The table gives the time until the tab completed its work.

| Large Site tab | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Properties | 6 | 83.50 | 91 | 91 |
| Holdings | 6 | 60.00 | 97 | 97 |
| Event history | 6 | 75.50 | 96 | 96 |

## General search

The general search check used one client and three repetitions.
The fixture had 51,003 aggregations, 153,009 records, 306,018 text chunks
and 175,269 audit events. The runner waited 120 seconds after it loaded
the data. PostgreSQL 18.4 ran on an eight-CPU Mac without JIT support.
The one-minute load average ranged from 6.13 to 20.88. The median was 9.03.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Global search | 192 | 46.55 | 619.00 | 2,178.20 |
| Global search page | 18 | 492.80 | 2,924.70 | 2,924.70 |
| Advanced search and filters | 684 | 104.45 | 493.20 | 1,864.50 |
| Child aggregations | 339 | 121.50 | 178.80 | 941.00 |
| Contained records | 273 | 90.50 | 155.30 | 287.20 |
| Activity | 18 | 10.50 | 110.37 | 110.37 |
| Audit | 42 | 65.07 | 87.65 | 122.41 |
| All operations | 1,566 | 98.85 | 385.10 | 2,924.70 |

The check passed. No sample exceeded three seconds. The slowest request
was the first page of ten global search results for the reader.
The runner removed the disposable database. The `search/` directory
contains the full results, query plans and cleanup record.
