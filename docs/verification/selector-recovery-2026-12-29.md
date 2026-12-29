# Group search, recovery and inventory checks, 29 December 2026

This record supplements the [original measurements](bulk-selector-performance-2026-12-29.md).
It covers SPM-05 and SPM-07 in [revision 1.61](../physical-space-implementation.md#revision-161).
The local evidence directory is `.runtime/selector-recovery/`.

## Destination selection

The source includes occupied spaces. The destination must have an available
terminal space. The previous destination join compared each free location
with the tree again. A diagnostic run stopped after 100 free IDs. The join
had already rejected 7,775,700 pairs. A limit of five results did not
limit that work. The first two space profiles each timed out twice.

The revised query carries the terminal attributes with each row. It
calculates capacity once. It finds the ancestors of free terminal spaces
and uses their IDs for membership. It checks eligibility before it orders
the page. The last join reads capacity details for at most six rows.
The sixth row indicates whether there is another page.

In Chrome, the test selected only the Site and the security level. The Site
had 78,524 spaces, including 76,800 empty slots. The one-minute host load
was 9.89. The PostgreSQL plans in `recovery/` include actual rows, loops,
buffers and settings. Each plan returned six rows to the API. The source
plan took 328.36 ms. The destination plan took 450.88 ms. These times
exclude HTTP and rendering. The destination calculated capacity once for
76,800 rows. The final join rejected five pairs. PostgreSQL still estimated
four capacity rows. Each statement wrote about 31 MiB of temporary data.

## Recovery

The [placement checks](../../tools/webui_browser_spaces.py) passed in
English and Arabic in Chrome. Each language had nine checks. The separate
English recovery test used the same tab for failure, retry and navigation.
It held an exclusive lock on the box table in a disposable database.

1. Start a destination search. Submit again while the first read waits.
   Check that only one statement waits. The health check took 8 ms. A
   second login read the application settings in 14 ms. Both returned 200.
2. Keep the lock. The server stopped the statement after 5.03 seconds.
   The WebUI received 504, displayed the timeout message and kept the
   inputs. This was a deliberate failure, outside the response measurements.
3. Retry under the same lock and select **Browse spaces**. The waiting
   statement stopped in 33 ms. Four rooms appeared. Return to **Search**.
   The request succeeded in 430 ms and displayed five rows.
4. Close both dialogs. Check History, Properties and Holdings. All three
   opened. See `recovery/browser.log`, `requests.jsonl`, `timeout.png`
   and `recovered.png`.

The five-second statement limit applies to the three bulk selector routes.
It preserves a shorter database limit. The shared location browser has
its own route. The test for the local reloader checks the actual Uvicorn
file filter. It ignores runtime diagnostics and accepts application files.

### Occupied and reserved slots during reload

The additional test used the same large Site shape. It put one box in
SL01 and reserved SL02. Source search included both slots. The first
destination page showed SL03 to SL07. The last page at offset 76,793
showed SL44 to SL48. The plan found 76,798 available slots. This Site
had low occupancy. The populated API fixture below was separate.

The first test launcher supplied a temporary directory under `/var`.
The watcher used the resolved path under `/private/var`. This caused an
unexpected restart. The second test used the resolved path, as the
application does. See `populated/` and `populated2/`.

In the second test, the first and last destination requests took 507 and
564 ms. A diagnostic file in the runtime directory did not restart the
server during a blocked search. Chrome displayed the timeout. A switch
to Browse stopped the next wait in 34 ms. During a separate blocked API
request, a change to a test source file started a reload. The statement
stopped after 4.98 seconds. The replacement worker passed the health,
settings and retry checks. The retry took 417 ms. Both runners removed
their databases.

## Inventory and upgrade

The earlier inventory plan read 51,059 aggregations for the child lookup.
The timing varied between runs of the same query. Migration 170 keeps the
current and assigned paths separate and uses the existing parent index.
It does not change the snapshot transaction. The fresh installation and
the populated upgrade produced the same schema. See `upgrade3/`.

The API suite passed 67 checks. The WebUI suite passed 109 checks.
The additional reloader check passed. The first nested inventory test
set the storage permissions before it created the tree. The API refused
to create the first child. The corrected test creates the tree first.
It passed with five child levels, five siblings, independent location
overrides and an inventory of the whole Site. See `claims2.log`.

## Independent SQL review

The reviewer checked the selector, statement limit, migration, schema,
test queries, diagnostics and deployment checks. The review found a repeated
capacity scan, a box projection for non-slot spaces and an incorrect check
of the function body in the local upgrade helper. The author corrected
these points before deployment. The reviewer checked the final statements
and the large Site plans again.

## Matched space measurements

The runner used one client, macOS 15.6.1, eight cores, Chrome 159.0.8154.113
and PostgreSQL 18.4 without JIT. The populated fixture had 105 Sites with
100 rooms each, 51,003 aggregations and 153,009 records. Each profile used
110 approver contacts. The staff count applies after that check. It does
not indicate concurrent clients. Each of two Chrome runs per profile used
a separate large Site. The seven large Site page times include the API
request after publication. They exclude rendering. The browser measurements
ran without other suites.

All 16,344 populated API responses, 162 tab selections and 42 large Site
pages met the three-second limit. The tables use the nearest rank for p95.
Each group needs a median increase of at least 50 ms and at least 30 percent
to flag a regression. The original limits and references did not change.

The two-person runs used `.runtime/assignment-redesign/team/summary.json`.
The first comparison of the 111-person profile used a different Chrome
build (.108). The runner rejected it. The second comparison used the same
samples and the matching `.runtime/space-performance/reasons-164-reference/summary.json`
(.113). The runner checked the profile, group sizes and results again.
See `stress-equivalent.json`. The original failed comparison remains
in `stress/summary.json`.

| Profile | Comparable groups | Median host load | Result |
| --- | ---: | ---: | --- |
| Two staff | 424 | 9.62 | Two regressions |
| Two staff, repeat | 424 | 9.44 | Four regressions |
| 111 staff | 353 | 7.35 | Passed |

### All flagged groups

| Profile | Operation | Samples | Reference median (ms) | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Team | Site import review, 78,525 spaces | 6 | 710.41 | 1028.45 | 1118.59 | 1118.59 |
| Team | physical requests absent receiving place | 3 | 77.51 | 174.73 | 244.46 | 244.46 |
| Repeat | Location assigned in | 9 | 78.25 | 138.63 | 158.00 | 158.00 |
| Repeat | Location current eq | 9 | 73.15 | 146.85 | 212.33 | 212.33 |
| Repeat | Site import review, 78,525 spaces | 6 | 710.41 | 1160.34 | 1311.84 | 1311.84 |
| Repeat | children | 6 | 5.43 | 61.74 | 156.78 | 156.78 |

Only Site import review crossed both thresholds in both runs. The data
do not isolate the cause of this difference. No change was made to the
import review. Neither inventory nor the destination selector exceeded
the target. The two inventory plans for the first profile each used 112
parent index lookups. They read no full aggregation table. The first
manifest statement took 9.80 ms for 56 aggregation claims and 52 boxes.
The full request includes other work.

The first profile used three distinct disposable databases. The repeat
and stress profiles each used three more. All nine were removed. The
functional, schema and browser runners also removed their databases,
including those for failed attempts.

### Two staff

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API requests on the populated Site fixture | 5,448 | 20.33 | 47.45 | 1,118.59 |
| Group selectors, permitted | 447 | 24.51 | 32.94 | 201.03 |
| Group selectors, denied | 51 | 10.88 | 23.86 | 30.36 |
| Freeze room inventory | 3 | 41.13 | 41.26 | 41.26 |
| Tab selection to paint | 54 | 50.00 | 96.00 | 162.00 |
| Tab selection to completion | 54 | 59.00 | 96.00 | 162.00 |
| Large Site selector pages | 14 | 404.43 | 437.45 | 437.45 |
| Large source | 2 | 312.30 | 321.68 | 321.68 |
| Large destination | 2 | 388.74 | 398.30 | 398.30 |
| Large security only | 2 | 385.58 | 402.31 | 402.31 |
| Large destination without level | 2 | 391.36 | 415.69 | 415.69 |
| Large last page | 2 | 428.84 | 437.45 | 437.45 |
| Large address | 2 | 424.19 | 430.19 | 430.19 |
| Large no match | 2 | 414.32 | 422.09 | 422.09 |
| Group Sites | 3 | 5.81 | 7.97 | 7.97 |
| Group security | 3 | 6.62 | 6.79 | 6.79 |
| Group empty | 3 | 4.86 | 5.68 | 5.68 |
| Group available | 63 | 26.87 | 34.41 | 36.65 |
| Group level | 66 | 28.93 | 37.14 | 201.03 |
| Group source | 60 | 26.36 | 29.80 | 31.34 |
| Group no match | 3 | 30.01 | 30.51 | 30.51 |
| Group address | 3 | 24.40 | 25.15 | 25.15 |
| Group box search | 96 | 10.37 | 28.13 | 31.41 |
| Group waiting | 63 | 9.01 | 15.08 | 24.18 |
| Group locations | 3 | 7.06 | 7.58 | 7.58 |
| Group shelf | 3 | 25.63 | 26.07 | 26.07 |
| Group no query | 3 | 4.00 | 4.65 | 4.65 |
| Group title | 36 | 22.91 | 30.74 | 34.70 |
| Group number | 3 | 22.17 | 22.92 | 22.92 |
| Group roots | 3 | 24.23 | 47.32 | 47.32 |
| Group children | 33 | 22.74 | 27.10 | 27.88 |

### Two staff, repeat

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API requests on the populated Site fixture | 5,448 | 22.32 | 50.86 | 1,311.84 |
| Group selectors, permitted | 447 | 32.94 | 51.45 | 803.07 |
| Group selectors, denied | 51 | 8.74 | 20.08 | 20.50 |
| Freeze room inventory | 3 | 27.54 | 44.20 | 44.20 |
| Tab selection to paint | 54 | 50.00 | 88.00 | 93.00 |
| Tab selection to completion | 54 | 53.50 | 93.00 | 137.00 |
| Large Site selector pages | 14 | 462.22 | 603.56 | 603.56 |
| Large source | 2 | 318.97 | 323.26 | 323.26 |
| Large destination | 2 | 421.30 | 426.70 | 426.70 |
| Large security only | 2 | 478.01 | 491.02 | 491.02 |
| Large destination without level | 2 | 527.48 | 546.39 | 546.39 |
| Large last page | 2 | 582.01 | 603.56 | 603.56 |
| Large address | 2 | 487.68 | 516.60 | 516.60 |
| Large no match | 2 | 446.66 | 459.44 | 459.44 |
| Group Sites | 3 | 15.36 | 62.58 | 62.58 |
| Group security | 3 | 13.64 | 15.17 | 15.17 |
| Group empty | 3 | 9.05 | 9.41 | 9.41 |
| Group available | 63 | 37.78 | 88.90 | 152.47 |
| Group level | 66 | 33.64 | 42.09 | 56.12 |
| Group source | 60 | 33.13 | 35.84 | 36.86 |
| Group no match | 3 | 43.21 | 53.40 | 53.40 |
| Group address | 3 | 35.55 | 37.35 | 37.35 |
| Group box search | 96 | 14.76 | 36.07 | 803.07 |
| Group waiting | 63 | 13.26 | 51.91 | 101.33 |
| Group locations | 3 | 9.92 | 11.38 | 11.38 |
| Group shelf | 3 | 35.92 | 37.94 | 37.94 |
| Group no query | 3 | 6.32 | 8.79 | 8.79 |
| Group title | 36 | 37.00 | 53.03 | 62.40 |
| Group number | 3 | 38.52 | 42.55 | 42.55 |
| Group roots | 3 | 44.26 | 48.38 | 48.38 |
| Group children | 33 | 35.65 | 50.75 | 52.21 |

### 111 staff

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All API requests on the populated Site fixture | 5,448 | 17.01 | 46.14 | 893.24 |
| Group selectors, permitted | 447 | 21.72 | 29.38 | 36.05 |
| Group selectors, denied | 51 | 7.25 | 16.37 | 16.94 |
| Freeze room inventory | 3 | 24.15 | 29.49 | 29.49 |
| Tab selection to paint | 54 | 53.50 | 129.00 | 248.00 |
| Tab selection to completion | 54 | 64.00 | 129.00 | 324.00 |
| Large Site selector pages | 14 | 805.96 | 1,004.05 | 1,004.05 |
| Large source | 2 | 696.77 | 806.91 | 806.91 |
| Large destination | 2 | 861.56 | 918.12 | 918.12 |
| Large security only | 2 | 899.12 | 995.32 | 995.32 |
| Large destination without level | 2 | 796.81 | 925.26 | 925.26 |
| Large last page | 2 | 863.29 | 1,004.05 | 1,004.05 |
| Large address | 2 | 727.26 | 887.37 | 887.37 |
| Large no match | 2 | 655.96 | 836.08 | 836.08 |
| Group Sites | 3 | 4.83 | 6.52 | 6.52 |
| Group security | 3 | 5.51 | 6.31 | 6.31 |
| Group empty | 3 | 3.73 | 4.76 | 4.76 |
| Group available | 63 | 19.86 | 27.49 | 27.83 |
| Group level | 66 | 27.38 | 30.01 | 30.73 |
| Group source | 60 | 27.45 | 30.71 | 36.05 |
| Group no match | 3 | 27.91 | 28.14 | 28.14 |
| Group address | 3 | 22.45 | 23.25 | 23.25 |
| Group box search | 96 | 8.60 | 22.59 | 30.14 |
| Group waiting | 63 | 7.08 | 10.69 | 11.21 |
| Group locations | 3 | 6.73 | 7.11 | 7.11 |
| Group shelf | 3 | 21.95 | 22.47 | 22.47 |
| Group no query | 3 | 4.31 | 4.83 | 4.83 |
| Group title | 36 | 24.62 | 29.08 | 29.24 |
| Group number | 3 | 28.64 | 28.76 | 28.76 |
| Group roots | 3 | 29.36 | 34.49 | 34.49 |
| Group children | 33 | 22.26 | 32.05 | 33.01 |

## Deployment

The local demo6 database has migration 170. The installed function matches
the migration. All 5,739 active definitions have Arabic entries. The first
sync marked the new timeout draft as imported because the file used an
export field. The correction changed the generator metadata for that draft
only. It kept the Arabic text. The second sync stored zero changes. No
protected wording changed. Review the new draft before publication. The
local stack passed startup checks after the restart. Tests used separate
databases.
