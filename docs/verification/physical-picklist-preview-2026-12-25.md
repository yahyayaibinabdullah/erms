# Picklist preview checks, 25 December 2026

## Result

All functional checks passed on the final build. The performance checks
did not pass. The median time for the preparation message was 27.30 ms.
The first page took a median of 1,902.60 ms across 20 previews. The eight
one-item and two-item previews took a median of 1,494.35 ms. Their p95
and maximum were 2,842.90 ms. All eight missed the one-second goal.
Four large previews and five simultaneous API calls exceeded three seconds.
Conversion and the wait for the shared worker took most of the time.

Neither space run had a sample above three seconds. Both runs had increases
against the reference. One general search sample exceeded three seconds.
See the [space results](#physical-spaces) and [search results](#general-search).

## Scope and verification

[Revision 1.44](../../specs/physical-records-and-space-management.md#printed-picklist-and-date-changes-before-dispatch)
uses the API service's LibreOffice pool. Each preview reads the current
Word template. Each export has a private folder. The API releases its
database connection during export. It checks the worker, versions and
locations again before it sends the PDF. The WebUI opens the dialog
immediately. The worker can go back while the PDF is in preparation.

- The API and conversion tests passed (54 tests). They covered the
  [picklist](../../backend/services/api/tests/test_physical_request_groups.py)
  with the real pool, invalid fields, stale items, loss of access during
  export, time limits and temporary file removal. The test runner removed
  the database. After the export settings changed, all five focused
  API and worker tests passed again. They checked the height of each
  printed barcode. The runner removed the second database. Two test
  client libraries gave deprecation warnings.
- The extended WebUI suite passed (154 tests). The [dialog tests](../../frontend/webui/interaction/tests/test_physical_request_groups.py)
  checked cancellation and a conversion error in English and Arabic.
  The success case checked that the correct client displayed the PDF.
- The English catalogue and the Arabic artifact have 5,652 active keys.
  The new message is `spaces.ui.req_pick_preparing`. The checks for coverage,
  ordering, references, placeholders, terminology, provenance and hashes
  passed. The API policy inventory and configuration checks passed.
- The catalogue sync on `demo6` added one Arabic draft. It kept all
  5,651 previous Arabic translations. An administrator must review the
  new draft before publication. This change needs no database migration.
  The local stack restarted. Its startup check protected all 5,652
  translations. The LibreOffice worker completed its readiness export.
- The performance tests used separate disposable databases. They used
  no data from `demo6`. Local evidence is in
  `.runtime/picklist-preview-20261225/`. The browser tests used Chrome.
  No physical printer took part in these tests.

## Picklist measurements

The [browser test](../../tools/picklist_performance.py) used Chrome 159.0.8154.113
on an Apple silicon host with eight logical CPUs, macOS 15.6.1 and PostgreSQL 18.4.
The one-minute host load at the end of each sample ranged from 9.80
to 17.88. The median was 12.73. No other test suite ran at
the same time. The API used one LibreOffice worker. The runner
removed the disposable database.

One worker selected 1, 2, 10, 50 and 100 items from a 100-item request.
Chrome used English and Arabic with the standard Word template and a local
copy with an extra line. Each row below has one sample of each combination.
The browser timer started at the click. It stopped after the first page
appeared and both output controls were ready. The API time is part of
that interval. All times are in milliseconds. Use the nearest rank for p95.

| Selected items | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| 1 | 4 | 1,462.70 | 2,057.20 | 2,057.20 |
| 2 | 4 | 1,494.35 | 2,842.90 | 2,842.90 |
| 10 | 4 | 1,368.60 | 2,004.40 | 2,004.40 |
| 50 | 4 | 2,333.35 | 3,408.70 | 3,408.70 |
| 100 | 4 | 3,760.05 | 4,173.10 | 4,173.10 |
| All previews | 20 | 1,902.60 | 3,763.80 | 4,173.10 |

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Click to preparation message | 20 | 27.30 | 49.10 | 85.30 |
| First database read | 20 | 29.66 | 65.55 | 200.30 |
| Word fields and barcodes | 20 | 75.84 | 251.14 | 268.31 |
| Conversion, including queue time | 20 | 1,403.95 | 2,974.83 | 3,457.34 |
| PDF verification | 20 | 33.06 | 152.06 | 173.24 |
| Second database read | 20 | 34.34 | 78.29 | 78.44 |
| Complete API call | 20 | 1,684.81 | 3,480.36 | 3,946.76 |
| Browser PDF load and first canvas | 20 | 152.85 | 267.20 | 414.70 |
| Two simultaneous API clients | 10 | 2,930.18 | 6,071.80 | 6,071.80 |

The two database times cover the calls to `pick_rows`. The complete API
time includes authentication, connection use, both reads, template input
and temporary file removal. The browser time includes transmission and
interface updates. These measurements overlap.

### What changed

The [earlier workflow check](physical-request-recovery-2026-12-25.md)
measured four API calls. Their median was 7,071.54 ms. Their maximum
was 12,862.72 ms. That check started a separate LibreOffice instance
for each export. It had different requests and host conditions. It did
not measure the time from a click to the first page.

The first full run with a resident worker used the standard Writer image
settings. The [benchmark](../../tools/picklist_performance.py) showed
that conversion took most of the time. In a separate test, two 100-item
exports took 2,234.67 and 3,037.87 ms. With lossless compression at the
original resolution they took 2,194.55 and 1,592.84 ms. The PDF size
increased from 662,918 to 786,924 bytes. Both files had the same text
on each of the 20 pages. The original barcode height of 160 pixels
was preserved. The standard export reduced it to 106 pixels.

The final run used lossless compression for picklists. The worker also
used a small Word document with Changa for its startup check. These
changes did not change the Word template. Host load varied between runs.
The results do not isolate the effect of either change.

Both runs checked every selected number and the A4 dimensions of every
page. After each run, a separate check used ZXing to read the Code 128
images in page order. All 978 numbers in each set of 30 PDFs matched
the expected sequence. See `barcode-check.json` in each run folder.
The browser opened the last page for each 100-item preview. It
also checked the two disabled output controls and **Back** during a
deliberate delay. The delay is outside the measured samples. Two workers
then sent simultaneous requests for each size. The checks matched
each API response to its PDF and verified the worker name.

### Final preview times in `pick6`

The times are in milliseconds. A **bold** time exceeds three seconds.

| Items | Interface | Layout | Pages | API | Conversion | Click to page |
| ---: | --- | --- | ---: | ---: | ---: | ---: |
| 1 | en | Standard | 1 | 1,315.59 | 1,037.05 | 1,828.20 |
| 1 | en | Custom | 1 | 1,919.73 | 1,771.96 | 2,057.20 |
| 2 | en | Standard | 1 | 1,341.85 | 1,100.75 | 1,514.40 |
| 2 | en | Custom | 1 | 1,339.13 | 1,156.58 | 1,474.30 |
| 10 | en | Standard | 2 | 1,165.84 | 1,020.84 | 1,335.30 |
| 10 | en | Custom | 2 | 1,766.00 | 1,568.34 | 2,004.40 |
| 50 | en | Standard | 10 | 1,639.59 | 1,372.58 | 1,861.90 |
| 50 | en | Custom | 10 | **3,170.27** | 2,713.31 | **3,408.70** |
| 100 | en | Standard | 20 | 2,590.34 | 1,992.81 | 2,977.10 |
| 100 | en | Custom | 20 | **3,438.81** | 2,845.65 | **3,763.80** |
| 1 | ar | Custom | 1 | 943.94 | 821.49 | 1,040.30 |
| 1 | ar | Standard | 1 | 973.84 | 885.23 | 1,097.20 |
| 2 | ar | Custom | 1 | 2,524.39 | 2,318.74 | 2,842.90 |
| 2 | ar | Standard | 1 | 1,137.94 | 1,018.60 | 1,269.20 |
| 10 | ar | Custom | 2 | 954.05 | 819.12 | 1,073.50 |
| 10 | ar | Standard | 2 | 1,137.96 | 995.93 | 1,401.90 |
| 50 | ar | Custom | 10 | 2,551.22 | 2,247.49 | 2,723.40 |
| 50 | ar | Standard | 10 | 1,730.03 | 1,435.33 | 1,943.30 |
| 100 | ar | Custom | 20 | **3,946.76** | **3,457.34** | **4,173.10** |
| 100 | ar | Standard | 20 | **3,480.36** | 2,974.83 | **3,756.30** |

| Items | Worker 1 API | Worker 2 API |
| ---: | ---: | ---: |
| 1 | 1,184.42 | 2,190.13 |
| 2 | **3,588.92** | 1,158.97 |
| 10 | 2,474.59 | 1,394.97 |
| 50 | **4,821.94** | **3,385.76** |
| 100 | **6,071.80** | **3,456.53** |

8 of 8 small previews missed the one-second goal. The three-second
limit failed for 4 of 20 previews and 5 of 10 concurrent API calls.

### Initial run conditions

The [browser test](../../tools/picklist_performance.py) used Chrome 159.0.8154.113
on an Apple silicon host with eight logical CPUs, macOS 15.6.1 and PostgreSQL 18.4.
The one-minute host load at the end of each sample ranged from 9.48
to 13.99. The median was 11.80. No other test suite ran at
the same time. The API used one LibreOffice worker. The runner
removed the disposable database.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| first page | 20 | 2,174.20 | 5,818.00 | 6,465.60 |
| api | 20 | 1,939.70 | 5,402.68 | 6,062.21 |
| conversion | 20 | 1,669.97 | 4,640.17 | 5,077.56 |
| simultaneous API | 10 | 2,761.61 | 7,065.74 | 7,065.74 |

### Initial preview times in `pick5`

The times are in milliseconds. A **bold** time exceeds three seconds.

| Items | Interface | Layout | Pages | API | Conversion | Click to page |
| ---: | --- | --- | ---: | ---: | ---: | ---: |
| 1 | en | Standard | 1 | 2,113.39 | 1,790.80 | 2,702.30 |
| 1 | en | Custom | 1 | 1,920.11 | 1,622.41 | 2,177.80 |
| 2 | en | Standard | 1 | 1,327.64 | 1,154.88 | 1,499.60 |
| 2 | en | Custom | 1 | 1,446.57 | 1,246.99 | 1,605.80 |
| 10 | en | Standard | 2 | 1,535.47 | 1,361.20 | 1,766.20 |
| 10 | en | Custom | 2 | 1,959.30 | 1,717.52 | 2,170.60 |
| 50 | en | Standard | 10 | **3,670.92** | **3,281.00** | **3,917.40** |
| 50 | en | Custom | 10 | 2,844.76 | 2,378.14 | **3,125.50** |
| 100 | en | Standard | 20 | **5,402.68** | **4,640.17** | **5,818.00** |
| 100 | en | Custom | 20 | **6,062.21** | **5,077.56** | **6,465.60** |
| 1 | ar | Custom | 1 | 1,568.78 | 1,365.42 | 1,759.30 |
| 1 | ar | Standard | 1 | 1,235.73 | 1,044.87 | 1,391.50 |
| 2 | ar | Custom | 1 | 1,219.41 | 1,050.32 | 1,482.90 |
| 2 | ar | Standard | 1 | 1,641.12 | 1,432.27 | 1,876.30 |
| 10 | ar | Custom | 2 | 1,562.85 | 1,419.40 | 1,692.70 |
| 10 | ar | Standard | 2 | 1,154.11 | 1,005.96 | 1,272.70 |
| 50 | ar | Custom | 10 | **3,282.00** | 2,849.79 | **3,609.70** |
| 50 | ar | Standard | 10 | **3,014.89** | 2,625.25 | **3,348.90** |
| 100 | ar | Custom | 20 | **3,074.53** | 2,631.88 | **3,405.00** |
| 100 | ar | Standard | 20 | **4,290.55** | **3,748.75** | **4,676.50** |

| Items | Worker 1 API | Worker 2 API |
| ---: | ---: | ---: |
| 1 | 2,566.29 | 1,340.06 |
| 2 | 1,950.08 | 2,956.93 |
| 10 | 1,222.54 | **3,377.35** |
| 50 | **4,845.01** | 1,958.84 |
| 100 | **3,427.84** | **7,065.74** |

8 of 8 small previews missed the one-second goal. The three-second
limit failed for 8 of 20 previews and 4 of 10 concurrent API calls.

### Test development

The first four attempts stopped before the full set of measurements.
The first had a parameter error in the test data. The second detected
a WebUI error after the API returned a PDF. The background task now uses
the open dialog to display the PDF. The next two attempts stopped at
a page control in the test. The test now selects the visible page number.
Keep these incomplete results separate from the two full runs. The runner
removed each database. See `pick1/` through `pick4/` for the evidence.

## Physical spaces

Use the last passing run with the same Chrome, host, database and data
profile as the reference. The older checked-in reference used a different
Chrome version. Keep all runs. The comparison flags median increases of
at least 30 percent and at least 50 ms. No change was made to the thresholds.
The reference had a median one-minute host load of 9.31. The first run
flagged seven increases and the repeat flagged eight. Three occurred in
both runs. These were packing preview, Site import review and the placement
recommendation for 40 boxes. The measurements do not establish a cause.

### Space run in `spaces`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with 8 logical CPUs.
The database used PostgreSQL 18.4. LLVM JIT was unavailable.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
The separate browser fixture had 78,524 spaces and 76,800 slots.
Chrome 159.0.8154.113 ran alone. The one-minute API host load ranged from
5.86 to 44.58 with a median of 13.37.
The runner removed all three databases.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 4,461 | 24.35 | 74.83 | 1,558.95 |
| Browser tab changes | 54 | 62.00 | 79.00 | 103.00 |
| API/denied/physical requests picklist pages | 3 | 26.14 | 29.30 | 29.30 |
| API/reader/physical requests picklist absent | 3 | 46.02 | 132.27 | 132.27 |
| API/reader/physical requests picklist number | 3 | 58.20 | 197.09 | 197.09 |
| API/reader/physical requests picklist pages | 30 | 36.52 | 44.45 | 58.21 |

No sample exceeded three seconds.

The comparison used the previous passing run in `.runtime/physical-request-recovery-20261225/repeat/summary.json`.
The comparison failed. Keep the following increases.

| Operation | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | ---: | ---: | ---: |
| API/reader/Holdings by location | 35.12 | 103.60 | 68.48 |
| API/reader/Holdings totals | 35.83 | 91.90 | 56.07 |
| API/reader/Packing preview | 189.95 | 250.61 | 60.66 |
| API/reader/Site import review, 78,525 spaces | 683.60 | 1,053.58 | 369.98 |
| API/reader/current boxes at shelf | 37.78 | 95.02 | 57.24 |
| API/reader/physical requests advance pages | 61.01 | 609.48 | 548.47 |
| API/reader/recommend 40 boxes with 56 members | 297.97 | 531.30 | 233.33 |

### Space run in `repeat`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with 8 logical CPUs.
The database used PostgreSQL 18.4. LLVM JIT was unavailable.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
The separate browser fixture had 78,524 spaces and 76,800 slots.
Chrome 159.0.8154.113 ran alone. The one-minute API host load ranged from
8.10 to 16.67 with a median of 10.19.
The runner removed all three databases.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 4,461 | 30.02 | 74.10 | 1,971.53 |
| Browser tab changes | 54 | 63.00 | 100.00 | 125.00 |
| API/denied/physical requests picklist pages | 3 | 29.14 | 32.36 | 32.36 |
| API/reader/physical requests picklist absent | 3 | 41.78 | 41.89 | 41.89 |
| API/reader/physical requests picklist number | 3 | 38.12 | 38.52 | 38.52 |
| API/reader/physical requests picklist pages | 30 | 55.13 | 71.75 | 77.53 |

No sample exceeded three seconds.

The comparison used the previous passing run in `.runtime/physical-request-recovery-20261225/repeat/summary.json`.
The comparison failed. Keep the following increases.

| Operation | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | ---: | ---: | ---: |
| API/reader/Packing preview | 189.95 | 366.10 | 176.15 |
| API/reader/Packing save | 167.07 | 306.39 | 139.32 |
| API/reader/Site import review, 78,525 spaces | 683.60 | 1,469.42 | 785.82 |
| API/reader/inherited location preview | 38.43 | 99.22 | 60.79 |
| API/reader/physical requests absent receiving place | 72.74 | 132.01 | 59.27 |
| API/reader/physical requests receiving places | 87.56 | 138.81 | 51.25 |
| API/reader/recommend 40 boxes with 56 members | 297.97 | 524.02 | 226.05 |
| API/reader/six-box placement preview | 74.74 | 147.44 | 72.70 |

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
4.89 to 20.89. The median was 8.01. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 63.35 | 546.40 | 3,280.00 |
| Tab results | 684 | 112.75 | 524.60 | 2,755.60 |
| Audit history | 42 | 64.84 | 83.72 | 120.64 |
| Global Search page | 18 | 637.20 | 2,353.40 | 2,353.40 |
| Child aggregations | 339 | 123.60 | 172.30 | 238.90 |
| Contained records | 273 | 91.30 | 162.00 | 181.50 |
| Activity | 18 | 16.17 | 77.30 | 77.30 |
| All search samples | 1,566 | 105.60 | 418.70 | 3,280.00 |

The timing check failed. One sample exceeded three seconds.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| results | — | broad_combined | 1 | 3 | 3,280.00 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.
