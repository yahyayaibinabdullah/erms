# Picklist preview checks, 26 December 2026

## Result

The functional checks passed. Both performance runs failed some targets.
Keep the two-worker default. Four workers reduced the queue time during
heavy use. They did not consistently reduce the full response time.

| Measurement | Two workers | Four workers |
| --- | ---: | ---: |
| Browser median, 50 items | 2,148.65 ms | 1,927.75 ms |
| Browser median, 100 items | 3,049.70 ms | 2,359.40 ms |
| Two API users, median per 100-item picklist | 3,446.78 ms | 3,584.45 ms |
| Four API users, median per 100-item picklist | 4,981.08 ms | 4,808.04 ms |
| Browser previews that missed the size target | 13 of 20 | 7 of 20 |
| Browser previews above three seconds | 2 of 20 | 1 of 20 |
| Concurrent API results above three seconds, including mixed groups | 20 of 84 | 29 of 84 |
| All results above three seconds | 22 of 104 | 30 of 104 |

With two workers and two users, the median queue time for 100 items
was 0.30 ms. The median Writer export took 1,502.35 ms. The median
PDF barcode step took 1,222.78 ms. All four requests exceeded three
seconds. Additional workers cannot remove this processing time.

With four users and 100 items, the median queue time was 704.62 ms
with two workers and 0.32 ms with four. The median PDF barcode step
took 1,099.39 ms with two workers and 1,924.99 ms with four. All eight
requests exceeded three seconds in each run. The maximum was 6,096.64 ms
with two workers and 5,123.24 ms with four. In the mixed test, one
ordinary document took 3,189.86 ms with four workers. The sample counts
are small and the host load varied.

The runner read 7,616 Code 128 values in print order across 192 picklists.
It checked the paper size, page count, item numbers, template and worker.
A separate check rendered the first and last pages of all eight 100-item
browser PDFs at 200 dpi. All 80 barcode values matched their positions.
No test used a physical printer.

The [space comparison](#physical-spaces) found seven increases.
The [search check](#general-search) found ten samples above three seconds.
The report keeps the [incomplete trial](#incomplete-first-run) separate.

## Scope and test conditions

[Revision 1.45](../../specs/physical-records-and-space-management.md#printed-picklist-and-date-changes-before-dispatch)
covers SPM-09 and SPM-13. Each [conversion worker](../../backend/services/api/office_pool.py)
can keep a private [Writer connection](../../backend/services/api/PicklistWriter.java).
Each preview reads the current Word template. Writer sets the page layout.
Wathiq [inserts and checks the barcodes](../../backend/services/api/picklist_barcodes.py)
in the PDF. The API checks access and the item versions before and after the export.

The [test](../../tools/picklist_performance.py) uses a request with 100 physical
aggregations. Chrome selects 1, 2, 10, 50 or 100 items across five-row pages.
Each size has four browser samples. The test uses English and Arabic with
the standard template and a custom template. The first page must appear with
the print and save controls available. The time targets are less than one
second for one or two items, 1.5 seconds for 10, two seconds for 50 and
three seconds for 100. The test also checks the Back action during a delay.
The timing samples exclude this delay.

The concurrent tests use separate staff accounts and the standard template.
Each group runs twice. The two-user test measures normal concurrent use.
Four users test contention. In a mixed group, one user opens an ordinary
text document. All other users open picklists. The concurrent clock covers
the API request. It excludes browser display. Keep the two-user target below
three seconds. Record all results above three seconds as failures.

The conversion time includes the queue and the Writer export. Word preparation
includes barcode preparation. The separate PDF step inserts the barcodes
and checks the values. The API time includes both database reads.
Do not add overlapping times. Each p95 uses the nearest rank.
See the [test procedure](../physical-space-release.md#picklist-preview-performance).
Local evidence is in `.runtime/picklist-speed-20261226/`. Each test used
a new disposable database. No benchmark used data from `demo6`.

## Earlier measurements

The [25 December check](physical-picklist-preview-2026-12-25.md) used one worker.
The median first page times were 2,333.35 ms for 50 items and 3,760.05 ms
for 100 items. With two simultaneous API users, the 50-item requests took
4,821.94 and 3,385.76 ms. The 100-item requests took 6,071.80 and 3,456.53 ms.
The host load, number of workers and concurrency test changed. Use the
earlier times as context only.

## Functional checks and deployment

The [request tests](../../backend/services/api/tests/test_physical_request_groups.py),
[worker tests](../../backend/services/api/tests/test_office_pool.py) and
[barcode tests](../../backend/services/api/tests/test_picklist_barcodes.py) passed.
The 32 tests included access and version changes, changes to the template,
manual entry, missing and extra positions, a stopped converter and a timeout.
Two test libraries gave deprecation warnings. The runner removed the database.

The [deployment instructions](../deployment.md#libreoffice-conversion-pool)
cover the two-worker default, the optional Java connection and the command
converter. Install the API dependencies on upgrade. The independent barcode
reader is now a runtime dependency. This host used `zxing-cpp` 3.2.1.
The test host ran LibreOffice 26.8.0.3 and JDK 25. There was no Linux test.

The catalogue on `demo6` has all 5,652 active definitions and Arabic entries.
The sync preserved all existing Arabic translations. It added no keys or
drafts. The catalogue checks included key order, placeholders, terms and
artifact hashes. The change requires no migration.

The API dependency check and the environment template checks passed.
The local configuration already specified two workers. The managed stack
restarted on `demo6`. Both workers reported `persistent` after their test
exports. The health check passed. All nine disposable databases for the
checks in this report were removed, including both setup attempts.

## 2 conversion workers

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 15.64 to 20.87. The median was 18.85.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
The total number of retries was 0.
Local evidence is in `measured2/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 981.90 | 1,999.20 | 1,999.20 |
| Click to first page, 2 selected | 4 | 1,414.40 | 1,538.80 | 1,538.80 |
| Click to first page, 10 selected | 4 | 1,276.10 | 2,186.10 | 2,186.10 |
| Click to first page, 50 selected | 4 | 2,148.65 | 2,323.60 | 2,323.60 |
| Click to first page, 100 selected | 4 | 3,049.70 | 3,544.20 | 3,544.20 |
| Click to first page, all sizes | 20 | 1,670.75 | 3,363.30 | 3,544.20 |
| Preparation message | 20 | 41.85 | 129.10 | 266.10 |
| First read | 20 | 64.30 | 128.25 | 130.11 |
| Word preparation | 20 | 123.94 | 323.15 | 341.30 |
| Barcode preparation within Word preparation | 20 | 2.97 | 32.51 | 37.28 |
| Queue | 20 | 1.06 | 2.08 | 7.50 |
| Writer export | 20 | 747.68 | 1,756.79 | 1,988.69 |
| Complete conversion call | 20 | 749.69 | 1,757.89 | 1,989.16 |
| Barcode insertion and verification | 20 | 62.84 | 719.75 | 1,122.27 |
| PDF verification | 20 | 6.11 | 22.94 | 27.73 |
| Second read | 20 | 42.59 | 67.50 | 89.93 |
| Complete API call | 20 | 1,196.07 | 3,099.23 | 3,291.51 |
| Browser PDF display | 20 | 175.05 | 303.40 | 633.30 |
| 50 selected, queue | 4 | 1.48 | 1.96 | 1.96 |
| 50 selected, export | 4 | 1,097.08 | 1,388.81 | 1,388.81 |
| 50 selected, PDF barcode step | 4 | 282.89 | 442.46 | 442.46 |
| 100 selected, queue | 4 | 1.69 | 7.50 | 7.50 |
| 100 selected, export | 4 | 1,520.38 | 1,988.69 | 1,988.69 |
| 100 selected, PDF barcode step | 4 | 552.10 | 1,122.27 | 1,122.27 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 738.50 | 791.52 | 791.52 |
| 2 users, 2 items | 4 | 727.29 | 783.25 | 783.25 |
| 2 users, 10 items | 4 | 908.03 | 1,095.48 | 1,095.48 |
| 2 users, 50 items | 4 | 1,832.97 | 2,053.19 | 2,053.19 |
| 2 users, 50 items, queue | 4 | 0.28 | 0.61 | 0.61 |
| 2 users, 50 items, export | 4 | 990.55 | 1,123.39 | 1,123.39 |
| 2 users, 50 items, PDF barcode step | 4 | 432.60 | 468.46 | 468.46 |
| 2 users, 100 items | 4 | 3,446.78 | 3,721.02 | 3,721.02 |
| 2 users, 100 items, queue | 4 | 0.30 | 1.20 | 1.20 |
| 2 users, 100 items, export | 4 | 1,502.35 | 1,528.03 | 1,528.03 |
| 2 users, 100 items, PDF barcode step | 4 | 1,222.78 | 1,519.48 | 1,519.48 |
| 2 users, 50 items, mixed | 2 | 1,442.71 | 1,741.76 | 1,741.76 |
| 2 users, 50 items, mixed, queue | 2 | 0.41 | 0.47 | 0.47 |
| 2 users, 50 items, mixed, export | 2 | 907.39 | 1,080.48 | 1,080.48 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 258.51 | 326.50 | 326.50 |
| 2 users, 100 items, mixed | 2 | 2,585.28 | 3,027.84 | 3,027.84 |
| 2 users, 100 items, mixed, queue | 2 | 0.41 | 0.45 | 0.45 |
| 2 users, 100 items, mixed, export | 2 | 1,489.76 | 1,811.39 | 1,811.39 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 476.21 | 491.84 | 491.84 |
| 4 users, 1 item | 8 | 1,181.92 | 1,458.87 | 1,458.87 |
| 4 users, 2 items | 8 | 1,183.55 | 1,599.17 | 1,599.17 |
| 4 users, 10 items | 8 | 1,766.08 | 2,693.28 | 2,693.28 |
| 4 users, 50 items | 8 | 2,435.51 | 2,843.32 | 2,843.32 |
| 4 users, 50 items, queue | 8 | 442.19 | 908.55 | 908.55 |
| 4 users, 50 items, export | 8 | 894.30 | 918.84 | 918.84 |
| 4 users, 50 items, PDF barcode step | 8 | 455.85 | 664.10 | 664.10 |
| 4 users, 100 items | 8 | 4,981.08 | 6,096.64 | 6,096.64 |
| 4 users, 100 items, queue | 8 | 704.62 | 1,988.29 | 1,988.29 |
| 4 users, 100 items, export | 8 | 1,575.16 | 1,991.29 | 1,991.29 |
| 4 users, 100 items, PDF barcode step | 8 | 1,099.39 | 1,364.68 | 1,364.68 |
| 4 users, 50 items, mixed | 6 | 2,530.06 | 4,149.92 | 4,149.92 |
| 4 users, 50 items, mixed, queue | 6 | 934.51 | 1,617.89 | 1,617.89 |
| 4 users, 50 items, mixed, export | 6 | 1,393.47 | 1,660.79 | 1,660.79 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 368.77 | 425.12 | 425.12 |
| 4 users, 100 items, mixed | 6 | 3,322.02 | 4,189.55 | 4,189.55 |
| 4 users, 100 items, mixed, queue | 6 | 473.67 | 1,300.92 | 1,300.92 |
| 4 users, 100 items, mixed, export | 6 | 1,315.97 | 1,384.52 | 1,384.52 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 581.59 | 887.78 | 887.78 |
| Ordinary document previews | 8 | 1,477.96 | 1,959.30 | 1,959.30 |

### Missed targets

13 browser samples missed their size target. 22 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en standard | 1 | 1,999.20 | 1,159.12 | 1.57 | 584.55 | 35.23 |
| en standard | 2 | 1,512.60 | 1,233.03 | 1.34 | 793.16 | 44.47 |
| en custom | 2 | 1,316.20 | 1,080.47 | 0.96 | 602.00 | 37.31 |
| en custom | 10 | 1,532.30 | 1,144.65 | 0.28 | 702.21 | 84.25 |
| en custom | 50 | 2,323.60 | 2,000.74 | 1.96 | 1,166.27 | 262.69 |
| en standard | 100 | 3,544.20 | 3,291.51 | 2.00 | 1,499.15 | 1,122.27 |
| ar custom | 1 | 1,013.20 | 817.18 | 0.90 | 554.45 | 27.94 |
| ar custom | 2 | 1,538.80 | 1,091.42 | 0.96 | 580.98 | 58.83 |
| ar standard | 2 | 1,146.20 | 931.75 | 2.08 | 663.73 | 39.38 |
| ar standard | 10 | 2,186.10 | 2,022.97 | 0.69 | 1,756.79 | 49.87 |
| ar custom | 50 | 2,014.70 | 1,755.58 | 0.85 | 1,027.89 | 442.46 |
| ar standard | 50 | 2,282.60 | 2,022.48 | 1.14 | 1,388.81 | 300.25 |
| ar standard | 100 | 3,363.30 | 3,099.23 | 0.35 | 1,988.69 | 719.75 |
| 4 users, round 1, account 3 mixed | 50 | — | 4,149.92 | 1,617.89 | 1,608.53 | 420.01 |
| 4 users, round 1, account 4 mixed | 50 | — | 4,035.16 | 1,367.40 | 1,660.79 | 410.91 |
| 2 users, round 1, account 1 | 100 | — | 3,721.02 | 0.18 | 1,477.96 | 1,405.59 |
| 2 users, round 1, account 2 | 100 | — | 3,720.01 | 0.43 | 1,447.30 | 1,519.48 |
| 2 users, round 1, account 2 mixed | 100 | — | 3,027.84 | 0.45 | 1,811.39 | 460.59 |
| 4 users, round 1, account 1 | 100 | — | 4,724.69 | 6.06 | 1,991.29 | 1,251.94 |
| 4 users, round 1, account 2 | 100 | — | 4,639.15 | 0.27 | 1,987.14 | 1,157.80 |
| 4 users, round 1, account 3 | 100 | — | 6,086.80 | 1,986.00 | 1,654.50 | 948.87 |
| 4 users, round 1, account 4 | 100 | — | 6,096.64 | 1,988.29 | 1,706.34 | 942.01 |
| 4 users, round 1, account 3 mixed | 100 | — | 3,894.93 | 1,266.98 | 1,371.94 | 434.61 |
| 4 users, round 1, account 4 mixed | 100 | — | 3,217.55 | 520.11 | 1,234.50 | 611.55 |
| 2 users, round 2, account 1 | 100 | — | 3,173.55 | 1.20 | 1,528.03 | 1,039.96 |
| 2 users, round 2, account 2 | 100 | — | 3,172.67 | 0.18 | 1,526.73 | 1,017.70 |
| 4 users, round 2, account 1 | 100 | — | 4,158.92 | 3.97 | 1,432.60 | 1,364.68 |
| 4 users, round 2, account 2 | 100 | — | 5,237.48 | 1,411.31 | 1,474.91 | 1,040.98 |
| 4 users, round 2, account 3 | 100 | — | 5,238.34 | 1,403.19 | 1,495.83 | 993.95 |
| 4 users, round 2, account 4 | 100 | — | 4,189.55 | 0.36 | 1,425.43 | 1,352.19 |
| 4 users, round 2, account 2 mixed | 100 | — | 3,426.49 | 427.22 | 1,296.70 | 721.93 |
| 4 users, round 2, account 3 mixed | 100 | — | 4,189.55 | 1,300.92 | 1,384.52 | 551.62 |
| 4 users, round 2, account 4 mixed | 100 | — | 3,201.97 | 0.41 | 1,335.23 | 887.78 |

## 4 conversion workers

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 11.35 to 22.73. The median was 18.50.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
The total number of retries was 0.
Local evidence is in `measured4/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 1,019.20 | 1,557.50 | 1,557.50 |
| Click to first page, 2 selected | 4 | 878.85 | 1,804.00 | 1,804.00 |
| Click to first page, 10 selected | 4 | 1,241.95 | 1,497.70 | 1,497.70 |
| Click to first page, 50 selected | 4 | 1,927.75 | 2,323.70 | 2,323.70 |
| Click to first page, 100 selected | 4 | 2,359.40 | 3,247.20 | 3,247.20 |
| Click to first page, all sizes | 20 | 1,459.85 | 2,389.10 | 3,247.20 |
| Preparation message | 20 | 31.35 | 58.60 | 77.60 |
| First read | 20 | 39.33 | 71.58 | 81.24 |
| Word preparation | 20 | 100.10 | 197.30 | 228.51 |
| Barcode preparation within Word preparation | 20 | 3.27 | 18.46 | 21.62 |
| Queue | 20 | 0.80 | 4.37 | 25.34 |
| Writer export | 20 | 809.39 | 1,465.30 | 2,325.47 |
| Complete conversion call | 20 | 810.11 | 1,466.82 | 2,325.98 |
| Barcode insertion and verification | 20 | 57.79 | 425.52 | 523.80 |
| PDF verification | 20 | 5.43 | 24.30 | 24.54 |
| Second read | 20 | 36.15 | 65.52 | 74.12 |
| Complete API call | 20 | 1,226.11 | 2,209.27 | 2,981.38 |
| Browser PDF display | 20 | 144.25 | 243.20 | 519.90 |
| 50 selected, queue | 4 | 0.58 | 1.21 | 1.21 |
| 50 selected, export | 4 | 1,147.88 | 1,369.54 | 1,369.54 |
| 50 selected, PDF barcode step | 4 | 280.59 | 315.50 | 315.50 |
| 100 selected, queue | 4 | 0.58 | 1.36 | 1.36 |
| 100 selected, export | 4 | 1,323.29 | 2,325.47 | 2,325.47 |
| 100 selected, PDF barcode step | 4 | 405.82 | 523.80 | 523.80 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 576.40 | 584.85 | 584.85 |
| 2 users, 2 items | 4 | 683.49 | 705.58 | 705.58 |
| 2 users, 10 items | 4 | 842.94 | 998.55 | 998.55 |
| 2 users, 50 items | 4 | 1,600.48 | 1,604.57 | 1,604.57 |
| 2 users, 50 items, queue | 4 | 0.53 | 0.74 | 0.74 |
| 2 users, 50 items, export | 4 | 824.79 | 868.75 | 868.75 |
| 2 users, 50 items, PDF barcode step | 4 | 384.02 | 484.73 | 484.73 |
| 2 users, 100 items | 4 | 3,584.45 | 3,675.65 | 3,675.65 |
| 2 users, 100 items, queue | 4 | 0.74 | 1.34 | 1.34 |
| 2 users, 100 items, export | 4 | 1,592.82 | 1,694.17 | 1,694.17 |
| 2 users, 100 items, PDF barcode step | 4 | 1,234.45 | 1,261.55 | 1,261.55 |
| 2 users, 50 items, mixed | 2 | 1,309.47 | 1,370.40 | 1,370.40 |
| 2 users, 50 items, mixed, queue | 2 | 0.42 | 0.43 | 0.43 |
| 2 users, 50 items, mixed, export | 2 | 699.77 | 722.83 | 722.83 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 345.52 | 427.12 | 427.12 |
| 2 users, 100 items, mixed | 2 | 2,260.89 | 2,363.49 | 2,363.49 |
| 2 users, 100 items, mixed, queue | 2 | 0.46 | 0.51 | 0.51 |
| 2 users, 100 items, mixed, export | 2 | 1,378.57 | 1,424.50 | 1,424.50 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 403.57 | 411.97 | 411.97 |
| 4 users, 1 item | 8 | 1,106.60 | 1,399.91 | 1,399.91 |
| 4 users, 2 items | 8 | 874.37 | 902.22 | 902.22 |
| 4 users, 10 items | 8 | 1,209.99 | 1,254.51 | 1,254.51 |
| 4 users, 50 items | 8 | 2,902.62 | 3,620.32 | 3,620.32 |
| 4 users, 50 items, queue | 8 | 0.49 | 0.93 | 0.93 |
| 4 users, 50 items, export | 8 | 1,215.75 | 1,695.14 | 1,695.14 |
| 4 users, 50 items, PDF barcode step | 8 | 991.33 | 1,170.67 | 1,170.67 |
| 4 users, 100 items | 8 | 4,808.04 | 5,123.24 | 5,123.24 |
| 4 users, 100 items, queue | 8 | 0.32 | 0.57 | 0.57 |
| 4 users, 100 items, export | 8 | 1,486.38 | 1,656.70 | 1,656.70 |
| 4 users, 100 items, PDF barcode step | 8 | 1,924.99 | 2,294.76 | 2,294.76 |
| 4 users, 50 items, mixed | 6 | 3,492.28 | 3,708.99 | 3,708.99 |
| 4 users, 50 items, mixed, queue | 6 | 0.45 | 1.31 | 1.31 |
| 4 users, 50 items, mixed, export | 6 | 1,952.79 | 2,350.38 | 2,350.38 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 916.11 | 967.52 | 967.52 |
| 4 users, 100 items, mixed | 6 | 4,380.93 | 4,882.95 | 4,882.95 |
| 4 users, 100 items, mixed, queue | 6 | 0.50 | 0.58 | 0.58 |
| 4 users, 100 items, mixed, export | 6 | 1,891.01 | 2,390.51 | 2,390.51 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 1,646.99 | 1,668.93 | 1,668.93 |
| Ordinary document previews | 8 | 1,490.45 | 3,189.86 | 3,189.86 |

### Missed targets

7 browser samples missed their size target. 30 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en standard | 1 | 1,557.50 | 804.92 | 1.58 | 550.22 | 34.31 |
| en custom | 1 | 1,007.10 | 820.93 | 0.60 | 540.71 | 21.18 |
| en standard | 50 | 2,323.70 | 2,052.26 | 1.21 | 1,369.54 | 285.19 |
| en custom | 50 | 2,143.10 | 1,832.31 | 0.34 | 1,158.16 | 315.50 |
| en custom | 100 | 3,247.20 | 2,981.38 | 0.23 | 2,325.47 | 305.07 |
| ar standard | 1 | 1,031.30 | 846.39 | 0.35 | 666.81 | 19.53 |
| ar standard | 2 | 1,804.00 | 1,620.25 | 0.22 | 1,450.23 | 32.53 |
| 4 users, round 1, account 1 | 50 | — | 3,363.09 | 0.39 | 1,506.00 | 1,136.55 |
| 4 users, round 1, account 2 | 50 | — | 3,377.25 | 0.32 | 1,599.61 | 1,012.03 |
| 4 users, round 1, account 3 | 50 | — | 3,620.32 | 0.93 | 1,695.14 | 1,040.03 |
| 4 users, round 1, account 4 | 50 | — | 3,365.57 | 0.29 | 1,513.15 | 1,170.67 |
| 4 users, round 1, account 2 mixed | 50 | — | 3,705.78 | 0.39 | 2,208.90 | 879.43 |
| 4 users, round 1, account 3 mixed | 50 | — | 3,705.10 | 0.20 | 2,158.30 | 900.36 |
| 4 users, round 1, account 4 mixed | 50 | — | 3,708.99 | 0.42 | 2,350.38 | 726.02 |
| 2 users, round 1, account 1 | 100 | — | 3,674.00 | 0.36 | 1,666.13 | 1,261.55 |
| 2 users, round 1, account 2 | 100 | — | 3,675.65 | 1.11 | 1,694.17 | 1,216.57 |
| 4 users, round 1, account 1 | 100 | — | 5,123.24 | 0.26 | 1,656.70 | 2,134.09 |
| 4 users, round 1, account 2 | 100 | — | 5,116.27 | 0.35 | 1,535.90 | 2,294.76 |
| 4 users, round 1, account 3 | 100 | — | 5,099.97 | 0.30 | 1,583.19 | 1,926.55 |
| 4 users, round 1, account 4 | 100 | — | 5,100.60 | 0.56 | 1,527.46 | 2,049.26 |
| 4 users, round 1, account 2 mixed | 100 | — | 3,935.46 | 0.54 | 1,473.30 | 1,658.84 |
| 4 users, round 1, account 3 mixed | 100 | — | 3,934.22 | 0.42 | 1,477.69 | 1,659.80 |
| 4 users, round 1, account 4 mixed | 100 | — | 3,933.69 | 0.46 | 1,485.24 | 1,668.93 |
| 2 users, round 2, account 1 | 100 | — | 3,489.27 | 0.33 | 1,505.48 | 1,221.49 |
| 2 users, round 2, account 2 | 100 | — | 3,494.91 | 1.34 | 1,519.51 | 1,247.41 |
| 4 users, round 2, account 1 | 100 | — | 4,509.14 | 0.35 | 1,440.07 | 1,794.70 |
| 4 users, round 2, account 2 | 100 | — | 4,516.11 | 0.23 | 1,440.08 | 1,923.43 |
| 4 users, round 2, account 3 | 100 | — | 4,514.99 | 0.57 | 1,445.29 | 1,902.87 |
| 4 users, round 2, account 4 | 100 | — | 4,477.57 | 0.27 | 1,433.57 | 1,706.97 |
| 4 users, round 2, account 2 mixed | 100 | — | 4,826.40 | 0.56 | 2,303.75 | 1,631.93 |
| 4 users, round 2, account 3 mixed | 100 | — | 4,827.84 | 0.58 | 2,296.79 | 1,635.15 |
| 4 users, round 2, account 4 mixed | 100 | — | 4,882.95 | 0.24 | 2,390.51 | 1,612.11 |
| 4 users, round 2, account 2 mixed | 50 | — | 3,279.47 | 0.59 | 1,740.58 | 945.64 |
| 4 users, round 2, account 3 mixed | 50 | — | 3,279.21 | 0.48 | 1,747.28 | 967.52 |
| 4 users, round 2, account 4 mixed | 50 | — | 3,278.68 | 1.31 | 1,728.64 | 931.86 |
| 4 users, round 2, account 1 mixed document | 50 | — | 3,189.86 | — | — | — |

## Incomplete first run

The first two-worker trial used the full PDF parser for every page.
The host load ranged from 23.92 to 62.64. The median was 31.13.
All 20 individual browser previews finished. The fixture then tried to
attach a digital file to a physical record. The API refused the upload.
The runner removed the database. This trial has no simultaneous-user
measurements. The corrected fixture creates a separate digital record.
The final build also avoids a full parse of standard Writer image commands.
The workload and load changed. Do not use this trial to estimate the
effect of either change.

15 samples missed the size target. 9 exceeded three seconds.
The following table gives all 20 browser times. See `pick2/` for the individual steps.

| Items | English standard | English custom | Arabic standard | Arabic custom | Median (ms) | p95 and max (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 5,845.20 | 6,972.10 | 3,954.10 | 3,605.80 | 4,899.65 | 6,972.10 |
| 2 | 3,762.70 | 2,321.10 | 1,486.80 | 1,173.00 | 1,903.95 | 3,762.70 |
| 10 | 2,338.10 | 2,441.30 | 919.70 | 1,002.30 | 1,670.20 | 2,441.30 |
| 50 | 3,935.00 | 4,572.30 | 1,817.90 | 2,080.60 | 3,007.80 | 4,572.30 |
| 100 | 6,019.90 | 10,018.20 | 2,003.60 | 2,312.20 | 4,166.05 | 10,018.20 |

A second setup attempt in `final2run/` stopped before the timed previews.
The API returned HTTP 422 when the fixture tried to create its digital
aggregation. The runner removed that database. The final fixture creates
the digital aggregation and record with the other test data. It uploads
the file through the API. The application validation rules did not change.

## Physical spaces

### Space run in `spaces`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with 8 logical CPUs.
The database used PostgreSQL 18.4. LLVM JIT was unavailable.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
The separate browser fixture had 78,524 spaces and 76,800 slots.
Chrome 159.0.8154.113 ran alone. The one-minute API host load ranged from
7.04 to 27.04 with a median of 10.79.
The runner removed all three databases.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 4,461 | 24.44 | 66.51 | 2,878.42 |
| Browser tab changes | 54 | 75.00 | 131.00 | 161.00 |
| API/denied/physical requests picklist pages | 3 | 32.23 | 32.24 | 32.24 |
| API/reader/physical requests picklist absent | 3 | 52.21 | 52.73 | 52.73 |
| API/reader/physical requests picklist number | 3 | 60.34 | 63.73 | 63.73 |
| API/reader/physical requests picklist pages | 30 | 57.01 | 71.00 | 74.80 |

No sample exceeded three seconds.

The comparison used the previous passing run in `.runtime/physical-request-recovery-20261225/repeat/summary.json`.
The comparison failed. Keep the following increases.

| Operation | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | ---: | ---: | ---: |
| API/denied/physical requests staff filtered | 28.30 | 118.06 | 89.76 |
| API/reader/Site import review, 78,525 spaces | 683.60 | 951.04 | 267.44 |
| API/reader/completed inventory | 44.69 | 100.12 | 55.43 |
| API/reader/freeze room inventory | 51.63 | 108.53 | 56.90 |
| API/reader/physical requests advance pages | 61.01 | 129.12 | 68.11 |
| API/reader/physical requests receive selection | 39.96 | 94.74 | 54.78 |
| API/reader/recommend 40 boxes with 56 members | 297.97 | 408.35 | 110.38 |


## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
6.34 to 14.80. The median was 10.53. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 56.70 | 855.70 | 2,559.60 |
| Tab results | 684 | 173.50 | 1,071.50 | 4,559.20 |
| Audit history | 42 | 101.72 | 136.01 | 232.01 |
| Global Search page | 18 | 724.00 | 3,679.80 | 3,679.80 |
| Child aggregations | 339 | 240.50 | 514.80 | 1,355.80 |
| Contained records | 273 | 142.70 | 260.80 | 414.90 |
| Activity | 18 | 40.52 | 113.50 | 113.50 |
| All search samples | 1,566 | 171.00 | 643.20 | 4,559.20 |

The timing check failed. The following 10 samples exceeded three seconds.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| reader-tab-cache-results | records | broad_combined | 1 | 1 | 3,210.20 |
| reader-tab-cache-results | records | location_null | 1 | 1 | 4,307.60 |
| reader-tab-cache-results | records | location_null | 1 | 2 | 4,559.20 |
| reader-tab-cache-results | records | location_null | 1 | 3 | 3,090.90 |
| reader-global-ui-page | — | global_ui_first (limit 10) | 1 | 1 | 3,232.70 |
| reader-global-ui-page | — | global_ui_first (limit 10) | 1 | 2 | 3,455.40 |
| reader-global-ui-page | — | global_ui_first (limit 10) | 1 | 3 | 3,217.10 |
| reader-global-ui-page | — | global_ui_first (limit 25) | 1 | 1 | 3,255.60 |
| reader-global-ui-page | — | global_ui_first (limit 25) | 1 | 2 | 3,679.80 |
| reader-global-ui-page | — | global_ui_first (limit 25) | 1 | 3 | 3,047.80 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

