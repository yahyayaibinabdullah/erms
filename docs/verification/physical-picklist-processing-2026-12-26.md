# Picklist processing checks, 26 December 2026

## Result

Keep two Python processes and two Writer workers per API launcher.
The default configuration had the fewest results above three seconds.
The functional checks passed. Each macOS run missed at least one timing
target. All 84 Linux renderer samples finished in less than three seconds.

| Workload with two Writer workers | Samples per run | Earlier median | New median | New maximum |
| --- | ---: | ---: | ---: | ---: |
| Browser, 50 items | 4 | 2.15 s | 0.98 s | 1.15 s |
| Browser, 100 items | 4 | 3.05 s | 1.77 s | 3.37 s |
| Two staff, 100 items each, API | 4 | 3.45 s | 0.97 s | 1.03 s |
| Four staff, 100 items each, API | 8 | 4.98 s | 1.79 s | 2.53 s |

In the default run, all two-user calls finished below three seconds.
For four simultaneous 100-item picklists, the median preparation time
decreased from 1,064 to 85 ms. The median PDF barcode step decreased
from 1,099 to 73 ms. The median Writer export took 871 ms. The median
wait for Writer was 332 ms. The median waits for the Python processes
were 23 ms before preparation and 0.10 ms before PDF completion.

One 100-item browser preview took 3.37 seconds. Its Writer export took
2.31 seconds. Two mixed requests took 4.01 and 4.28 seconds. The longer
request waited 1.81 seconds for Writer and spent 2.10 seconds in export.
One single-item preview took 1.22 seconds and missed its one-second target.

Four Writer workers and two Python processes gave the lowest median for
four concurrent 100-item picklists in the repeat run. That run still had
four 50-item responses above three seconds. Four of each worker gave the
lowest browser median. In that run, one mixed request took 5.16 seconds.
It spent 4.40 seconds in Writer after a wait of less than 2 ms.
A larger pool can reduce the queue without reducing export time.
Run the comparison on the deployment host before increasing either limit.

The five macOS runs recorded 56 results above three seconds in 520 samples.
This count includes 30 results from a run with high host load. The report
keeps each [median increase](#increases-in-median-response-times) and each
missed target. The [space comparison](#physical-spaces) passed.
The [general search check](#general-search) had one sample above three seconds.

## Output and cleanup

The five runs checked 480 A4 picklists and 19,040 Code 128 values in
print order. The tests checked the worker name, item numbers, layout
and page count. A separate check rendered the first and last pages of
all 20 browser PDFs for 100 items at 200 dpi. All 200 barcodes matched
their positions. No test used a physical printer.

A final query of the PostgreSQL database list confirmed removal of all
11 disposable databases. These included two API test databases, five
picklist browser databases, three space test databases and one search
database. All test containers exited and were removed.

## What changed

[Revision 1.46](../../specs/physical-records-and-space-management.md#printed-picklist-and-date-changes-before-dispatch)
covers SPM-09 and SPM-13. Each preview uses the current Word template and
the selected items. The renderer identifies the repeating fields and builds
one marker drawing. It gives each copy a separate identifier. The PDF step
compares the pixels of plain RGB images directly and decodes other encodings.
It remembers the check for one image object only in the current PDF.
It checks the number on each Code 128 image before insertion.

The [API launcher](../../backend/services/api/launcher.py) starts a shared
[Python pool](../../backend/services/api/picklist_pool.py). Each process
handles one step at a time. It can start another job while Writer exports
the first file. Preparation, processing waits, export and PDF completion
use the same deadline. The API checks permissions, versions and locations
again before it releases the PDF.

The first API run had one failure. The renderer tried to copy a settings
object that permits access by key only. The correction reads only the size
and time limits. The second run passed all 36 tests. Two test library
deprecation warnings remain. The checks covered the launcher, process
recovery, concurrent jobs, template changes, manual entry, missing and
extra markers, access changes during conversion and grouped requests.
Both test databases were removed. See `api.log` and `api2.log`.

## How to read the measurements

Follow the [test procedure](../physical-space-release.md#picklist-preview-performance).
Each Chrome run uses a request with 100 items. The operator selects 1, 2,
10, 50 and 100 items across five-row pages. Each selection uses both
templates in English and Arabic. The clock starts at **Print picklist**.
It stops when the first page and its controls are available. The targets
are below one second for one and two items, 1.5 seconds for 10, two seconds
for 50 and three seconds for 100. The separate **Back** check uses a
deliberate delay. The measurements exclude that delay.

The [concurrent tests](../../tools/picklist_performance.py) use separate
staff sessions. Two users represent normal concurrent use. Four users
test contention. Each group runs twice. A mixed group replaces one picklist
with an ordinary document. The concurrent clock covers the complete API
call. It excludes browser display. The two-user target is below three
seconds per request. Every sample over three seconds counts as a failure,
including the stress test. Tables use the nearest rank for p95.

The test host was an Apple Silicon Mac with eight logical CPUs and 24 GB
of memory. It used Python 3.11.9, python-docx 1.2.0, pypdf 6.19.0
and zxing-cpp 3.2.1. The runs were sequential. `mac24` had much higher system load
than the first two runs. Other applications and operating system services
used CPU at the same time. Keep that run as evidence of the delay.
Use `mac24repeat` for the second measurement of the same configuration.
The comparison includes both observations. Do not infer the effect of a
worker count from the difference in host load.

Local evidence is in `.runtime/picklist-processing-20261226/`.
Each browser folder contains the source record, raw request times,
stage times, PDF files, barcode checks and database removal record.
The Linux JSON files contain each renderer call. No test used `demo6`.
The separate catalogue check found 5,652 matching active keys and no
change to Arabic wording or publication data.

## Comparison with the earlier picklist checks

The first two rows come from the [previous measurements](physical-picklist-speed-2026-12-26.md).
The earlier renderer ran both Python steps in the API. The number at the end
of each earlier run name gives the Writer count. In the new runs, the first
digit gives the Python process count. The second gives the Writer count.
Each run has 20 browser previews, 76 concurrent picklists and 8 concurrent
ordinary document previews. All times are in milliseconds. The last column
covers all 104 calls.

| Run | Browser median | Browser p95 | Browser max | Browser size misses | Concurrent API median | API p95 | API max | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| measured2 | 1,670.75 | 3,363.30 | 3,544.20 | 13 | 1,771.83 | 4,724.69 | 6,096.64 | 22 |
| measured4 | 1,459.85 | 2,389.10 | 3,247.20 | 7 | 1,490.45 | 4,882.95 | 5,123.24 | 30 |
| mac22 | 790.95 | 2,544.00 | 3,369.70 | 2 | 873.20 | 2,527.47 | 4,283.96 | 3 |
| mac24repeat | 821.25 | 1,857.80 | 2,175.90 | 1 | 1,070.13 | 2,137.40 | 3,203.56 | 4 |
| mac42 | 723.50 | 1,857.00 | 2,323.20 | 1 | 1,754.65 | 3,492.28 | 4,664.29 | 14 |
| mac44 | 658.20 | 1,203.40 | 1,389.40 | 0 | 1,396.74 | 3,081.12 | 5,156.95 | 5 |
| mac24 | 1,424.85 | 5,451.90 | 5,490.20 | 10 | 2,358.06 | 5,047.75 | 6,850.14 | 30 |

### Concurrent 100-item picklists

The table excludes the mixed workload. Each row gives the median times
in milliseconds for eight requests from four users. The preparation and
completion times include their respective queues. The stage medians
do not add up to the median response time.

| Run | First read | Fill | Writer wait | Export | PDF barcode step | PDF check | Second read | API | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| measured2 | 136.59 | 1,063.89 | 704.62 | 1,575.16 | 1,099.39 | 33.27 | 83.30 | 4,981.08 | 8 |
| measured4 | 73.75 | 924.06 | 0.32 | 1,486.38 | 1,924.99 | 25.39 | 105.82 | 4,808.04 | 8 |
| mac22 | 41.03 | 85.14 | 331.63 | 871.49 | 73.17 | 15.41 | 54.83 | 1,793.01 | 0 |
| mac24repeat | 38.11 | 86.55 | 0.38 | 1,223.97 | 167.06 | 19.75 | 52.87 | 1,611.57 | 0 |
| mac42 | 81.97 | 117.39 | 548.48 | 1,464.75 | 136.31 | 24.72 | 85.65 | 2,601.89 | 4 |
| mac44 | 65.64 | 115.86 | 0.32 | 2,036.57 | 227.72 | 34.78 | 106.80 | 2,711.99 | 1 |
| mac24 | 209.29 | 266.19 | 0.36 | 3,093.23 | 254.55 | 36.32 | 125.72 | 4,161.65 | 8 |

### Increases in median response times

Compare each group with the earlier run that used the same number of Writer
workers. A positive difference is an observed increase. Host load can change
between runs. The tests do not isolate the effect of a code change.

| Run | Group and selection size | Samples | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | --- | ---: | ---: | ---: | ---: |
| mac24repeat | 2 clients, 2 | 4 | 683.49 | 914.92 | 231.43 |
| mac24repeat | 4 clients, 2 | 8 | 874.37 | 910.63 | 36.26 |
| mac24repeat | 2 clients, 50, mixed | 2 | 1,309.47 | 1,345.07 | 35.60 |
| mac42 | 4 clients, 1 | 8 | 1,181.92 | 1,624.62 | 442.70 |
| mac42 | 2 clients, 2 | 4 | 727.29 | 831.68 | 104.39 |
| mac42 | 4 clients, 2 | 8 | 1,183.55 | 1,920.36 | 736.81 |
| mac42 | 2 clients, 10 | 4 | 908.03 | 969.80 | 61.76 |
| mac42 | 4 clients, 50, mixed | 6 | 2,530.06 | 2,582.05 | 51.99 |
| mac42 | 4 clients, 50, mixed, ordinary document | 2 | 1,565.90 | 2,681.03 | 1,115.13 |
| mac42 | 4 clients, 100, mixed, ordinary document | 2 | 1,324.69 | 1,482.10 | 157.41 |
| mac44 | 2 clients, 1 | 4 | 576.40 | 725.87 | 149.46 |
| mac44 | 4 clients, 1 | 8 | 1,106.60 | 1,130.90 | 24.31 |
| mac44 | 4 clients, 2 | 8 | 874.37 | 1,097.34 | 222.97 |
| mac44 | 2 clients, 50 | 4 | 1,600.48 | 1,656.64 | 56.16 |
| mac44 | 2 clients, 50, mixed | 2 | 1,309.47 | 1,420.46 | 110.99 |
| mac44 | 2 clients, 50, mixed, ordinary document | 2 | 1,395.88 | 1,470.93 | 75.05 |
| mac44 | 4 clients, 100, mixed, ordinary document | 2 | 1,679.38 | 1,851.62 | 172.23 |
| mac24 | Browser, 2 | 4 | 878.85 | 1,785.30 | 906.45 |
| mac24 | Browser, 10 | 4 | 1,241.95 | 1,335.55 | 93.60 |
| mac24 | Browser, 50 | 4 | 1,927.75 | 3,710.85 | 1,783.10 |
| mac24 | 2 clients, 1 | 4 | 576.40 | 795.45 | 219.05 |
| mac24 | 4 clients, 1 | 8 | 1,106.60 | 1,816.66 | 710.06 |
| mac24 | 2 clients, 2 | 4 | 683.49 | 1,041.85 | 358.36 |
| mac24 | 4 clients, 2 | 8 | 874.37 | 1,726.33 | 851.96 |
| mac24 | 2 clients, 10 | 4 | 842.94 | 1,195.60 | 352.65 |
| mac24 | 4 clients, 10 | 8 | 1,209.99 | 1,445.72 | 235.73 |
| mac24 | 2 clients, 50 | 4 | 1,600.48 | 2,590.79 | 990.31 |
| mac24 | 2 clients, 50, mixed | 2 | 1,309.47 | 2,063.10 | 753.63 |
| mac24 | 2 clients, 100, mixed | 2 | 2,260.89 | 3,434.54 | 1,173.64 |
| mac24 | 4 clients, 100, mixed | 6 | 4,380.93 | 5,878.58 | 1,497.65 |
| mac24 | 2 clients, 50, mixed, ordinary document | 2 | 1,395.88 | 2,024.75 | 628.88 |
| mac24 | 2 clients, 100, mixed, ordinary document | 2 | 1,281.38 | 1,746.85 | 465.47 |
| mac24 | 4 clients, 100, mixed, ordinary document | 2 | 1,679.38 | 2,759.16 | 1,079.78 |

## Linux renderer checks

The API renderer ran on Debian 13.6 ARM64 in Docker Desktop on the same Mac.
It used LibreOffice 26.8.3.1, OpenJDK 21.0.13.1, Python 3.13.5,
python-docx 1.2.0, pypdf 6.21.4 and zxing-cpp 3.2.2. The two platforms
used different library versions. Compare the configurations on each
platform separately. Each container had a four-CPU limit, 4 GiB of memory, no swap allowance
and no network. It read only the renderer files, test tool, Changa font
and standard template. Each group had 100 synthetic bilingual items per
job. The test called the renderer directly. It excluded the database, API
transport and browser. The test checked each PDF after the concurrent group
finished. See the [renderer test](../../tools/check_picklist_processing.py).
Each count ran for three rounds. The sample sizes are small.

| Python | Writer | Clients | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Median wait to prepare (ms) | Median wait for Writer (ms) | Median export (ms) | Median wait to finish (ms) | Above 3 s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 2 | 1 | 3 | 575.77 | 657.18 | 657.18 | 0.11 | 0.21 | 428.69 | 0.10 | 0 |
| 2 | 2 | 2 | 6 | 1,223.10 | 1,436.15 | 1,436.15 | 0.16 | 0.45 | 998.23 | 0.15 | 0 |
| 2 | 2 | 4 | 12 | 1,087.25 | 1,592.29 | 1,592.29 | 24.07 | 202.01 | 597.93 | 0.14 | 0 |
| 2 | 4 | 1 | 3 | 975.30 | 1,210.91 | 1,210.91 | 0.23 | 0.53 | 711.19 | 0.17 | 0 |
| 2 | 4 | 2 | 6 | 1,854.69 | 1,914.61 | 1,914.61 | 1.16 | 1.64 | 1,444.85 | 0.32 | 0 |
| 2 | 4 | 4 | 12 | 1,589.32 | 1,747.07 | 1,747.07 | 35.51 | 0.42 | 1,169.65 | 10.51 | 0 |
| 4 | 2 | 1 | 3 | 1,004.26 | 1,584.75 | 1,584.75 | 0.38 | 0.94 | 637.52 | 0.35 | 0 |
| 4 | 2 | 2 | 6 | 1,142.88 | 1,283.57 | 1,283.57 | 0.45 | 0.52 | 793.05 | 0.13 | 0 |
| 4 | 2 | 4 | 12 | 1,271.89 | 2,196.64 | 2,196.64 | 0.58 | 225.34 | 632.90 | 0.21 | 0 |
| 4 | 4 | 1 | 3 | 1,155.49 | 1,888.10 | 1,888.10 | 0.57 | 0.48 | 911.23 | 0.24 | 0 |
| 4 | 4 | 2 | 6 | 992.37 | 1,229.68 | 1,229.68 | 0.46 | 0.52 | 738.11 | 0.54 | 0 |
| 4 | 4 | 4 | 12 | 1,840.84 | 2,584.70 | 2,584.70 | 0.61 | 1.11 | 1,478.49 | 0.24 | 0 |

All 84 calls used persistent Writer connections. No export needed a retry.
No sample exceeded three seconds.

## 2 Python processes and 2 Writer workers, `mac22`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 8.67 to 17.02. The median was 15.65.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac22/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 777.15 | 1,222.30 | 1,222.30 |
| Click to first page, 2 selected | 4 | 511.00 | 648.20 | 648.20 |
| Click to first page, 10 selected | 4 | 667.15 | 1,235.30 | 1,235.30 |
| Click to first page, 50 selected | 4 | 979.60 | 1,152.30 | 1,152.30 |
| Click to first page, 100 selected | 4 | 1,765.80 | 3,369.70 | 3,369.70 |
| Click to first page, all sizes | 20 | 790.95 | 2,544.00 | 3,369.70 |
| Preparation message | 20 | 23.90 | 46.80 | 57.20 |
| First read | 20 | 32.99 | 54.42 | 74.00 |
| Word preparation | 20 | 57.09 | 126.09 | 355.39 |
| Barcode preparation within Word preparation | 20 | 0.37 | 3.73 | 17.63 |
| Wait for preparation | 20 | 0.21 | 1.46 | 2.41 |
| Wait for completion | 20 | 0.11 | 0.23 | 27.66 |
| Wait for Writer | 20 | 0.45 | 0.88 | 1.25 |
| Writer export | 20 | 451.06 | 1,277.61 | 2,308.28 |
| Complete conversion call | 20 | 451.73 | 1,278.32 | 2,309.35 |
| Barcode insertion and verification | 20 | 23.96 | 103.79 | 120.66 |
| PDF verification | 20 | 6.13 | 108.62 | 154.60 |
| Second read | 20 | 30.72 | 101.02 | 104.32 |
| Complete API call | 20 | 672.81 | 1,696.81 | 3,129.23 |
| Browser PDF display | 20 | 88.10 | 322.70 | 779.70 |
| 50 selected, wait for preparation | 4 | 0.22 | 1.46 | 1.46 |
| 50 selected, fill | 4 | 48.75 | 117.34 | 117.34 |
| 50 selected, wait for Writer | 4 | 0.38 | 0.54 | 0.54 |
| 50 selected, export | 4 | 568.14 | 731.42 | 731.42 |
| 50 selected, wait for completion | 4 | 0.09 | 0.17 | 0.17 |
| 50 selected, PDF barcode step | 4 | 41.50 | 120.66 | 120.66 |
| 100 selected, wait for preparation | 4 | 0.23 | 2.41 | 2.41 |
| 100 selected, fill | 4 | 91.65 | 355.39 | 355.39 |
| 100 selected, wait for Writer | 4 | 0.48 | 0.87 | 0.87 |
| 100 selected, export | 4 | 948.26 | 2,308.28 | 2,308.28 |
| 100 selected, wait for completion | 4 | 0.14 | 27.66 | 27.66 |
| 100 selected, PDF barcode step | 4 | 84.85 | 103.79 | 103.79 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 578.10 | 782.28 | 782.28 |
| 2 users, 2 items | 4 | 449.74 | 654.37 | 654.37 |
| 2 users, 10 items | 4 | 437.58 | 472.99 | 472.99 |
| 2 users, 50 items | 4 | 801.70 | 940.77 | 940.77 |
| 2 users, 50 items, wait for preparation | 4 | 0.09 | 0.12 | 0.12 |
| 2 users, 50 items, preparation | 4 | 60.53 | 68.28 | 68.28 |
| 2 users, 50 items, wait for Writer | 4 | 0.16 | 0.48 | 0.48 |
| 2 users, 50 items, wait for completion | 4 | 0.07 | 0.10 | 0.10 |
| 2 users, 50 items, export | 4 | 612.09 | 705.87 | 705.87 |
| 2 users, 50 items, PDF barcode step | 4 | 45.42 | 66.66 | 66.66 |
| 2 users, 100 items | 4 | 971.23 | 1,034.93 | 1,034.93 |
| 2 users, 100 items, wait for preparation | 4 | 0.07 | 0.12 | 0.12 |
| 2 users, 100 items, preparation | 4 | 63.61 | 83.18 | 83.18 |
| 2 users, 100 items, wait for Writer | 4 | 0.78 | 1.40 | 1.40 |
| 2 users, 100 items, wait for completion | 4 | 0.07 | 0.10 | 0.10 |
| 2 users, 100 items, export | 4 | 729.80 | 767.21 | 767.21 |
| 2 users, 100 items, PDF barcode step | 4 | 68.33 | 80.15 | 80.15 |
| 2 users, 50 items, mixed | 2 | 791.81 | 857.84 | 857.84 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.09 | 0.10 | 0.10 |
| 2 users, 50 items, mixed, preparation | 2 | 106.67 | 149.50 | 149.50 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.23 | 0.35 | 0.35 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.07 | 0.08 | 0.08 |
| 2 users, 50 items, mixed, export | 2 | 566.67 | 653.53 | 653.53 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 35.87 | 41.03 | 41.03 |
| 2 users, 100 items, mixed | 2 | 1,005.46 | 1,029.15 | 1,029.15 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.22 | 0.37 | 0.37 |
| 2 users, 100 items, mixed, preparation | 2 | 55.05 | 58.44 | 58.44 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.24 | 0.25 | 0.25 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.08 | 0.08 | 0.08 |
| 2 users, 100 items, mixed, export | 2 | 770.68 | 789.73 | 789.73 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 58.93 | 64.03 | 64.03 |
| 4 users, 1 item | 8 | 842.72 | 1,210.40 | 1,210.40 |
| 4 users, 2 items | 8 | 626.00 | 883.84 | 883.84 |
| 4 users, 10 items | 8 | 632.68 | 895.47 | 895.47 |
| 4 users, 50 items | 8 | 944.92 | 1,217.12 | 1,217.12 |
| 4 users, 50 items, wait for preparation | 8 | 16.93 | 58.07 | 58.07 |
| 4 users, 50 items, preparation | 8 | 67.56 | 123.29 | 123.29 |
| 4 users, 50 items, wait for Writer | 8 | 187.83 | 451.34 | 451.34 |
| 4 users, 50 items, wait for completion | 8 | 0.08 | 0.14 | 0.14 |
| 4 users, 50 items, export | 8 | 516.36 | 589.17 | 589.17 |
| 4 users, 50 items, PDF barcode step | 8 | 40.75 | 49.69 | 49.69 |
| 4 users, 100 items | 8 | 1,793.01 | 2,531.77 | 2,531.77 |
| 4 users, 100 items, wait for preparation | 8 | 22.64 | 54.47 | 54.47 |
| 4 users, 100 items, preparation | 8 | 85.14 | 115.22 | 115.22 |
| 4 users, 100 items, wait for Writer | 8 | 331.63 | 1,358.16 | 1,358.16 |
| 4 users, 100 items, wait for completion | 8 | 0.10 | 0.23 | 0.23 |
| 4 users, 100 items, export | 8 | 871.49 | 1,423.07 | 1,423.07 |
| 4 users, 100 items, PDF barcode step | 8 | 73.17 | 104.16 | 104.16 |
| 4 users, 50 items, mixed | 6 | 1,310.06 | 1,571.33 | 1,571.33 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.14 | 72.68 | 72.68 |
| 4 users, 50 items, mixed, preparation | 6 | 78.14 | 134.13 | 134.13 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 573.43 | 889.95 | 889.95 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.07 | 0.08 | 0.08 |
| 4 users, 50 items, mixed, export | 6 | 496.26 | 806.76 | 806.76 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 42.44 | 87.19 | 87.19 |
| 4 users, 100 items, mixed | 6 | 2,626.24 | 4,283.96 | 4,283.96 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.27 | 82.25 | 82.25 |
| 4 users, 100 items, mixed, preparation | 6 | 93.77 | 188.82 | 188.82 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 794.62 | 1,808.15 | 1,808.15 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.11 | 1.20 | 1.20 |
| 4 users, 100 items, mixed, export | 6 | 1,559.51 | 2,945.01 | 2,945.01 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 86.48 | 551.17 | 551.17 |
| Ordinary document previews | 8 | 895.26 | 1,137.64 | 1,137.64 |

### Missed targets

2 browser samples missed their size target. 3 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en standard | 1 | 1,222.30 | 759.42 | 0.87 | 424.83 | 15.64 |
| en standard | 100 | 3,369.70 | 3,129.23 | 0.87 | 2,308.28 | 103.79 |
| 4 users, round 2, account 3 mixed | 100 | — | 4,009.00 | 725.13 | 2,945.01 | 98.64 |
| 4 users, round 2, account 4 mixed | 100 | — | 4,283.96 | 1,808.15 | 2,099.16 | 72.89 |

## 2 Python processes and 4 Writer workers, `mac24repeat`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 8.74 to 17.09. The median was 13.52.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac24repeat/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 743.80 | 1,301.80 | 1,301.80 |
| Click to first page, 2 selected | 4 | 547.80 | 861.20 | 861.20 |
| Click to first page, 10 selected | 4 | 553.20 | 925.20 | 925.20 |
| Click to first page, 50 selected | 4 | 939.10 | 1,083.50 | 1,083.50 |
| Click to first page, 100 selected | 4 | 1,528.45 | 2,175.90 | 2,175.90 |
| Click to first page, all sizes | 20 | 821.25 | 1,857.80 | 2,175.90 |
| Preparation message | 20 | 26.25 | 49.10 | 71.30 |
| First read | 20 | 29.13 | 87.41 | 93.40 |
| Word preparation | 20 | 46.55 | 90.00 | 136.16 |
| Barcode preparation within Word preparation | 20 | 0.37 | 1.58 | 1.67 |
| Wait for preparation | 20 | 0.23 | 1.33 | 1.63 |
| Wait for completion | 20 | 0.08 | 0.38 | 0.47 |
| Wait for Writer | 20 | 0.49 | 0.99 | 5.21 |
| Writer export | 20 | 484.00 | 1,075.03 | 1,228.22 |
| Complete conversion call | 20 | 487.25 | 1,076.23 | 1,229.01 |
| Barcode insertion and verification | 20 | 15.02 | 78.98 | 318.86 |
| PDF verification | 20 | 3.67 | 64.12 | 164.26 |
| Second read | 20 | 28.31 | 63.65 | 146.57 |
| Complete API call | 20 | 678.98 | 1,495.08 | 1,889.91 |
| Browser PDF display | 20 | 78.50 | 218.20 | 299.10 |
| 50 selected, wait for preparation | 4 | 0.23 | 0.30 | 0.30 |
| 50 selected, fill | 4 | 42.44 | 64.80 | 64.80 |
| 50 selected, wait for Writer | 4 | 0.35 | 0.59 | 0.59 |
| 50 selected, export | 4 | 579.21 | 647.92 | 647.92 |
| 50 selected, wait for completion | 4 | 0.08 | 0.09 | 0.09 |
| 50 selected, PDF barcode step | 4 | 37.33 | 52.24 | 52.24 |
| 100 selected, wait for preparation | 4 | 0.25 | 0.45 | 0.45 |
| 100 selected, fill | 4 | 57.29 | 71.50 | 71.50 |
| 100 selected, wait for Writer | 4 | 0.59 | 0.99 | 0.99 |
| 100 selected, export | 4 | 915.15 | 1,228.22 | 1,228.22 |
| 100 selected, wait for completion | 4 | 0.21 | 0.47 | 0.47 |
| 100 selected, PDF barcode step | 4 | 77.25 | 318.86 | 318.86 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 451.31 | 529.58 | 529.58 |
| 2 users, 2 items | 4 | 914.92 | 1,250.58 | 1,250.58 |
| 2 users, 10 items | 4 | 531.92 | 550.57 | 550.57 |
| 2 users, 50 items | 4 | 795.08 | 932.41 | 932.41 |
| 2 users, 50 items, wait for preparation | 4 | 0.09 | 0.10 | 0.10 |
| 2 users, 50 items, preparation | 4 | 59.30 | 66.94 | 66.94 |
| 2 users, 50 items, wait for Writer | 4 | 0.37 | 0.60 | 0.60 |
| 2 users, 50 items, wait for completion | 4 | 0.11 | 0.14 | 0.14 |
| 2 users, 50 items, export | 4 | 596.28 | 697.61 | 697.61 |
| 2 users, 50 items, PDF barcode step | 4 | 51.24 | 72.71 | 72.71 |
| 2 users, 100 items | 4 | 1,202.06 | 1,329.77 | 1,329.77 |
| 2 users, 100 items, wait for preparation | 4 | 0.07 | 0.10 | 0.10 |
| 2 users, 100 items, preparation | 4 | 80.84 | 98.93 | 98.93 |
| 2 users, 100 items, wait for Writer | 4 | 0.48 | 0.54 | 0.54 |
| 2 users, 100 items, wait for completion | 4 | 0.09 | 0.16 | 0.16 |
| 2 users, 100 items, export | 4 | 904.05 | 1,022.93 | 1,022.93 |
| 2 users, 100 items, PDF barcode step | 4 | 80.98 | 86.86 | 86.86 |
| 2 users, 50 items, mixed | 2 | 1,345.07 | 1,622.68 | 1,622.68 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.13 | 0.20 | 0.20 |
| 2 users, 50 items, mixed, preparation | 2 | 58.15 | 65.74 | 65.74 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.29 | 0.30 | 0.30 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.23 | 0.37 | 0.37 |
| 2 users, 50 items, mixed, export | 2 | 1,038.71 | 1,376.36 | 1,376.36 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 87.43 | 90.53 | 90.53 |
| 2 users, 100 items, mixed | 2 | 1,004.38 | 1,056.54 | 1,056.54 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.08 | 0.08 | 0.08 |
| 2 users, 100 items, mixed, preparation | 2 | 64.33 | 71.17 | 71.17 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.29 | 0.36 | 0.36 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.08 | 0.10 | 0.10 |
| 2 users, 100 items, mixed, export | 2 | 771.65 | 807.86 | 807.86 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 54.19 | 58.37 | 58.37 |
| 4 users, 1 item | 8 | 925.56 | 1,057.62 | 1,057.62 |
| 4 users, 2 items | 8 | 910.63 | 1,072.80 | 1,072.80 |
| 4 users, 10 items | 8 | 1,179.23 | 1,746.75 | 1,746.75 |
| 4 users, 50 items | 8 | 2,004.54 | 3,203.56 | 3,203.56 |
| 4 users, 50 items, wait for preparation | 8 | 24.03 | 89.34 | 89.34 |
| 4 users, 50 items, preparation | 8 | 96.45 | 271.86 | 271.86 |
| 4 users, 50 items, wait for Writer | 8 | 0.30 | 2.58 | 2.58 |
| 4 users, 50 items, wait for completion | 8 | 0.20 | 0.44 | 0.44 |
| 4 users, 50 items, export | 8 | 1,630.15 | 2,874.74 | 2,874.74 |
| 4 users, 50 items, PDF barcode step | 8 | 74.05 | 164.18 | 164.18 |
| 4 users, 100 items | 8 | 1,611.57 | 1,710.13 | 1,710.13 |
| 4 users, 100 items, wait for preparation | 8 | 25.82 | 60.35 | 60.35 |
| 4 users, 100 items, preparation | 8 | 86.55 | 128.24 | 128.24 |
| 4 users, 100 items, wait for Writer | 8 | 0.38 | 0.55 | 0.55 |
| 4 users, 100 items, wait for completion | 8 | 0.24 | 110.43 | 110.43 |
| 4 users, 100 items, export | 8 | 1,223.97 | 1,303.71 | 1,303.71 |
| 4 users, 100 items, PDF barcode step | 8 | 167.06 | 235.38 | 235.38 |
| 4 users, 50 items, mixed | 6 | 1,835.69 | 2,137.40 | 2,137.40 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.15 | 196.82 | 196.82 |
| 4 users, 50 items, mixed, preparation | 6 | 170.98 | 292.35 | 292.35 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 0.42 | 1.24 | 1.24 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.12 | 0.26 | 0.26 |
| 4 users, 50 items, mixed, export | 6 | 1,466.05 | 1,714.57 | 1,714.57 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 58.64 | 77.32 | 77.32 |
| 4 users, 100 items, mixed | 6 | 1,998.71 | 2,113.91 | 2,113.91 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.77 | 180.06 | 180.06 |
| 4 users, 100 items, mixed, preparation | 6 | 179.71 | 273.52 | 273.52 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 0.41 | 0.48 | 0.48 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.22 | 58.43 | 58.43 |
| 4 users, 100 items, mixed, export | 6 | 1,509.37 | 1,631.11 | 1,631.11 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 105.61 | 136.20 | 136.20 |
| Ordinary document previews | 8 | 1,180.83 | 1,428.98 | 1,428.98 |

### Missed targets

1 browser sample missed their size target. 4 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en standard | 1 | 1,301.80 | 905.74 | 5.21 | 462.04 | 43.02 |
| 4 users, round 2, account 1 | 50 | — | 3,146.64 | 2.58 | 2,567.13 | 164.18 |
| 4 users, round 2, account 2 | 50 | — | 3,203.56 | 0.74 | 2,690.15 | 78.92 |
| 4 users, round 2, account 3 | 50 | — | 3,189.84 | 0.29 | 2,874.74 | 58.35 |
| 4 users, round 2, account 4 | 50 | — | 3,013.49 | 0.74 | 2,518.59 | 108.65 |

## 4 Python processes and 2 Writer workers, `mac42`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 8.34 to 23.43. The median was 15.34.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac42/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 602.60 | 946.90 | 946.90 |
| Click to first page, 2 selected | 4 | 580.20 | 615.80 | 615.80 |
| Click to first page, 10 selected | 4 | 703.25 | 725.70 | 725.70 |
| Click to first page, 50 selected | 4 | 1,339.85 | 2,323.20 | 2,323.20 |
| Click to first page, 100 selected | 4 | 1,657.10 | 1,857.00 | 1,857.00 |
| Click to first page, all sizes | 20 | 723.50 | 1,857.00 | 2,323.20 |
| Preparation message | 20 | 25.60 | 42.80 | 73.20 |
| First read | 20 | 32.12 | 68.28 | 83.27 |
| Word preparation | 20 | 56.02 | 110.31 | 117.25 |
| Barcode preparation within Word preparation | 20 | 0.29 | 1.94 | 2.24 |
| Wait for preparation | 20 | 0.23 | 0.65 | 0.80 |
| Wait for completion | 20 | 0.24 | 1.10 | 2.76 |
| Wait for Writer | 20 | 0.67 | 5.11 | 6.18 |
| Writer export | 20 | 432.16 | 1,162.08 | 1,428.30 |
| Complete conversion call | 20 | 435.19 | 1,163.23 | 1,429.54 |
| Barcode insertion and verification | 20 | 19.58 | 131.49 | 156.27 |
| PDF verification | 20 | 4.40 | 109.58 | 112.09 |
| Second read | 20 | 33.23 | 86.55 | 118.08 |
| Complete API call | 20 | 608.91 | 1,621.72 | 1,884.63 |
| Browser PDF display | 20 | 85.40 | 212.70 | 281.30 |
| 50 selected, wait for preparation | 4 | 0.32 | 0.33 | 0.33 |
| 50 selected, fill | 4 | 87.65 | 117.25 | 117.25 |
| 50 selected, wait for Writer | 4 | 2.05 | 6.18 | 6.18 |
| 50 selected, export | 4 | 815.07 | 1,428.30 | 1,428.30 |
| 50 selected, wait for completion | 4 | 0.76 | 2.76 | 2.76 |
| 50 selected, PDF barcode step | 4 | 62.32 | 156.27 | 156.27 |
| 100 selected, wait for preparation | 4 | 0.34 | 0.48 | 0.48 |
| 100 selected, fill | 4 | 70.96 | 101.34 | 101.34 |
| 100 selected, wait for Writer | 4 | 0.71 | 5.11 | 5.11 |
| 100 selected, export | 4 | 1,086.28 | 1,162.08 | 1,162.08 |
| 100 selected, wait for completion | 4 | 0.32 | 0.51 | 0.51 |
| 100 selected, PDF barcode step | 4 | 86.25 | 131.49 | 131.49 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 726.13 | 1,091.69 | 1,091.69 |
| 2 users, 2 items | 4 | 831.68 | 983.09 | 983.09 |
| 2 users, 10 items | 4 | 969.80 | 1,036.31 | 1,036.31 |
| 2 users, 50 items | 4 | 1,630.01 | 1,784.63 | 1,784.63 |
| 2 users, 50 items, wait for preparation | 4 | 0.24 | 0.42 | 0.42 |
| 2 users, 50 items, preparation | 4 | 102.38 | 103.84 | 103.84 |
| 2 users, 50 items, wait for Writer | 4 | 1.52 | 2.05 | 2.05 |
| 2 users, 50 items, wait for completion | 4 | 0.15 | 0.20 | 0.20 |
| 2 users, 50 items, export | 4 | 1,240.16 | 1,450.71 | 1,450.71 |
| 2 users, 50 items, PDF barcode step | 4 | 93.29 | 179.24 | 179.24 |
| 2 users, 100 items | 4 | 2,121.45 | 2,345.01 | 2,345.01 |
| 2 users, 100 items, wait for preparation | 4 | 0.22 | 0.54 | 0.54 |
| 2 users, 100 items, preparation | 4 | 115.72 | 141.74 | 141.74 |
| 2 users, 100 items, wait for Writer | 4 | 1.06 | 3.27 | 3.27 |
| 2 users, 100 items, wait for completion | 4 | 0.41 | 0.99 | 0.99 |
| 2 users, 100 items, export | 4 | 1,629.32 | 1,778.61 | 1,778.61 |
| 2 users, 100 items, PDF barcode step | 4 | 138.54 | 175.67 | 175.67 |
| 2 users, 50 items, mixed | 2 | 1,396.98 | 1,645.24 | 1,645.24 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.12 | 0.14 | 0.14 |
| 2 users, 50 items, mixed, preparation | 2 | 91.19 | 106.69 | 106.69 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.41 | 0.46 | 0.46 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.23 | 0.36 | 0.36 |
| 2 users, 50 items, mixed, export | 2 | 1,026.94 | 1,179.33 | 1,179.33 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 107.34 | 151.15 | 151.15 |
| 2 users, 100 items, mixed | 2 | 1,592.92 | 1,701.17 | 1,701.17 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.92 | 1.70 | 1.70 |
| 2 users, 100 items, mixed, preparation | 2 | 125.64 | 148.28 | 148.28 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.32 | 0.36 | 0.36 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.32 | 0.41 | 0.41 |
| 2 users, 100 items, mixed, export | 2 | 1,174.34 | 1,247.20 | 1,247.20 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 102.25 | 103.62 | 103.62 |
| 4 users, 1 item | 8 | 1,624.62 | 2,316.82 | 2,316.82 |
| 4 users, 2 items | 8 | 1,920.36 | 3,003.74 | 3,003.74 |
| 4 users, 10 items | 8 | 1,522.66 | 3,060.22 | 3,060.22 |
| 4 users, 50 items | 8 | 2,326.41 | 3,596.83 | 3,596.83 |
| 4 users, 50 items, wait for preparation | 8 | 0.24 | 0.56 | 0.56 |
| 4 users, 50 items, preparation | 8 | 113.91 | 133.39 | 133.39 |
| 4 users, 50 items, wait for Writer | 8 | 447.77 | 1,843.40 | 1,843.40 |
| 4 users, 50 items, wait for completion | 8 | 0.13 | 0.27 | 0.27 |
| 4 users, 50 items, export | 8 | 1,276.91 | 1,845.40 | 1,845.40 |
| 4 users, 50 items, PDF barcode step | 8 | 82.41 | 99.01 | 99.01 |
| 4 users, 100 items | 8 | 2,601.89 | 3,459.84 | 3,459.84 |
| 4 users, 100 items, wait for preparation | 8 | 0.15 | 1.39 | 1.39 |
| 4 users, 100 items, preparation | 8 | 117.39 | 129.75 | 129.75 |
| 4 users, 100 items, wait for Writer | 8 | 548.48 | 1,384.73 | 1,384.73 |
| 4 users, 100 items, wait for completion | 8 | 0.12 | 1.88 | 1.88 |
| 4 users, 100 items, export | 8 | 1,464.75 | 1,731.35 | 1,731.35 |
| 4 users, 100 items, PDF barcode step | 8 | 136.31 | 166.69 | 166.69 |
| 4 users, 50 items, mixed | 6 | 2,582.05 | 3,235.51 | 3,235.51 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.20 | 2.13 | 2.13 |
| 4 users, 50 items, mixed, preparation | 6 | 136.43 | 176.70 | 176.70 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 574.63 | 1,887.86 | 1,887.86 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.34 | 1.23 | 1.23 |
| 4 users, 50 items, mixed, export | 6 | 1,149.03 | 1,893.90 | 1,893.90 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 100.09 | 116.51 | 116.51 |
| 4 users, 100 items, mixed | 6 | 2,777.95 | 4,664.29 | 4,664.29 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.28 | 2.70 | 2.70 |
| 4 users, 100 items, mixed, preparation | 6 | 160.83 | 284.88 | 284.88 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 1,071.07 | 1,753.77 | 1,753.77 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.11 | 5.22 | 5.22 |
| 4 users, 100 items, mixed, export | 6 | 1,543.68 | 2,193.37 | 2,193.37 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 109.37 | 386.51 | 386.51 |
| Ordinary document previews | 8 | 1,531.30 | 3,492.28 | 3,492.28 |

### Missed targets

1 browser sample missed their size target. 14 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en custom | 50 | 2,323.20 | 1,884.63 | 0.63 | 1,428.30 | 156.27 |
| 4 users, round 1, account 1 | 2 | — | 3,003.74 | 1,603.51 | 780.13 | 18.41 |
| 4 users, round 1, account 2 | 2 | — | 3,002.87 | 1,624.48 | 940.08 | 37.74 |
| 4 users, round 1, account 3 | 10 | — | 3,060.22 | 811.31 | 1,953.50 | 35.15 |
| 4 users, round 1, account 4 | 10 | — | 3,020.13 | 815.57 | 1,915.17 | 31.69 |
| 4 users, round 1, account 1 | 50 | — | 3,561.77 | 1,721.98 | 1,509.70 | 63.88 |
| 4 users, round 1, account 3 | 50 | — | 3,596.83 | 1,843.40 | 1,398.73 | 86.76 |
| 4 users, round 1, account 2 | 100 | — | 3,335.71 | 1,208.09 | 1,655.16 | 147.28 |
| 4 users, round 1, account 4 | 100 | — | 3,268.48 | 1,096.63 | 1,731.35 | 120.74 |
| 4 users, round 2, account 2 | 100 | — | 3,459.84 | 1,384.73 | 1,538.29 | 123.81 |
| 4 users, round 2, account 3 | 100 | — | 3,401.47 | 1,373.95 | 1,539.63 | 107.21 |
| 4 users, round 2, account 3 mixed | 100 | — | 3,915.16 | 1,358.19 | 1,797.14 | 194.21 |
| 4 users, round 2, account 4 mixed | 100 | — | 4,664.29 | 1,753.77 | 2,193.37 | 113.81 |
| 4 users, round 2, account 2 mixed | 50 | — | 3,235.51 | 1,887.86 | 958.81 | 53.40 |
| 4 users, round 1, account 1 mixed document | 50 | — | 3,492.28 | — | — | — |

## 4 Python processes and 4 Writer workers, `mac44`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 8.25 to 16.58. The median was 9.88.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac44/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 533.90 | 879.90 | 879.90 |
| Click to first page, 2 selected | 4 | 461.80 | 750.60 | 750.60 |
| Click to first page, 10 selected | 4 | 547.20 | 616.80 | 616.80 |
| Click to first page, 50 selected | 4 | 923.65 | 1,044.20 | 1,044.20 |
| Click to first page, 100 selected | 4 | 1,177.75 | 1,389.40 | 1,389.40 |
| Click to first page, all sizes | 20 | 658.20 | 1,203.40 | 1,389.40 |
| Preparation message | 20 | 25.40 | 39.60 | 85.90 |
| First read | 20 | 26.55 | 57.45 | 117.60 |
| Word preparation | 20 | 49.80 | 80.63 | 121.08 |
| Barcode preparation within Word preparation | 20 | 0.26 | 1.83 | 4.83 |
| Wait for preparation | 20 | 0.21 | 1.27 | 1.76 |
| Wait for completion | 20 | 0.18 | 0.84 | 1.18 |
| Wait for Writer | 20 | 0.56 | 3.21 | 4.03 |
| Writer export | 20 | 361.81 | 801.32 | 885.87 |
| Complete conversion call | 20 | 365.52 | 802.16 | 887.62 |
| Barcode insertion and verification | 20 | 14.99 | 80.40 | 86.16 |
| PDF verification | 20 | 3.52 | 116.58 | 145.45 |
| Second read | 20 | 34.80 | 50.55 | 162.68 |
| Complete API call | 20 | 550.28 | 1,086.56 | 1,176.43 |
| Browser PDF display | 20 | 64.95 | 137.00 | 162.20 |
| 50 selected, wait for preparation | 4 | 0.22 | 1.76 | 1.76 |
| 50 selected, fill | 4 | 64.51 | 121.08 | 121.08 |
| 50 selected, wait for Writer | 4 | 0.60 | 1.20 | 1.20 |
| 50 selected, export | 4 | 561.53 | 611.33 | 611.33 |
| 50 selected, wait for completion | 4 | 0.15 | 1.18 | 1.18 |
| 50 selected, PDF barcode step | 4 | 35.76 | 43.02 | 43.02 |
| 100 selected, wait for preparation | 4 | 0.23 | 0.33 | 0.33 |
| 100 selected, fill | 4 | 62.59 | 69.78 | 69.78 |
| 100 selected, wait for Writer | 4 | 0.67 | 1.59 | 1.59 |
| 100 selected, export | 4 | 728.36 | 885.87 | 885.87 |
| 100 selected, wait for completion | 4 | 0.16 | 0.44 | 0.44 |
| 100 selected, PDF barcode step | 4 | 71.50 | 86.16 | 86.16 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 725.87 | 992.82 | 992.82 |
| 2 users, 2 items | 4 | 571.19 | 735.87 | 735.87 |
| 2 users, 10 items | 4 | 641.86 | 711.84 | 711.84 |
| 2 users, 50 items | 4 | 1,656.64 | 1,995.93 | 1,995.93 |
| 2 users, 50 items, wait for preparation | 4 | 0.11 | 0.21 | 0.21 |
| 2 users, 50 items, preparation | 4 | 118.34 | 166.80 | 166.80 |
| 2 users, 50 items, wait for Writer | 4 | 0.33 | 0.54 | 0.54 |
| 2 users, 50 items, wait for completion | 4 | 0.20 | 1.49 | 1.49 |
| 2 users, 50 items, export | 4 | 1,303.78 | 1,572.80 | 1,572.80 |
| 2 users, 50 items, PDF barcode step | 4 | 74.94 | 94.56 | 94.56 |
| 2 users, 100 items | 4 | 2,178.43 | 3,181.12 | 3,181.12 |
| 2 users, 100 items, wait for preparation | 4 | 0.13 | 0.19 | 0.19 |
| 2 users, 100 items, preparation | 4 | 120.19 | 158.49 | 158.49 |
| 2 users, 100 items, wait for Writer | 4 | 1.48 | 4.33 | 4.33 |
| 2 users, 100 items, wait for completion | 4 | 0.16 | 1.38 | 1.38 |
| 2 users, 100 items, export | 4 | 1,636.59 | 2,368.30 | 2,368.30 |
| 2 users, 100 items, PDF barcode step | 4 | 178.94 | 356.92 | 356.92 |
| 2 users, 50 items, mixed | 2 | 1,420.46 | 1,836.55 | 1,836.55 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.21 | 0.31 | 0.31 |
| 2 users, 50 items, mixed, preparation | 2 | 109.60 | 140.78 | 140.78 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.59 | 0.86 | 0.86 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.13 | 0.14 | 0.14 |
| 2 users, 50 items, mixed, export | 2 | 1,110.34 | 1,487.66 | 1,487.66 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 61.55 | 76.70 | 76.70 |
| 2 users, 100 items, mixed | 2 | 1,601.84 | 1,699.72 | 1,699.72 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.15 | 0.20 | 0.20 |
| 2 users, 100 items, mixed, preparation | 2 | 97.19 | 119.18 | 119.18 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.41 | 0.48 | 0.48 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.20 | 0.27 | 0.27 |
| 2 users, 100 items, mixed, export | 2 | 1,201.24 | 1,218.57 | 1,218.57 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 111.41 | 113.71 | 113.71 |
| 4 users, 1 item | 8 | 1,130.90 | 1,283.08 | 1,283.08 |
| 4 users, 2 items | 8 | 1,097.34 | 1,405.08 | 1,405.08 |
| 4 users, 10 items | 8 | 953.62 | 1,003.76 | 1,003.76 |
| 4 users, 50 items | 8 | 1,829.44 | 2,305.32 | 2,305.32 |
| 4 users, 50 items, wait for preparation | 8 | 0.17 | 0.30 | 0.30 |
| 4 users, 50 items, preparation | 8 | 100.66 | 123.94 | 123.94 |
| 4 users, 50 items, wait for Writer | 8 | 0.31 | 2.61 | 2.61 |
| 4 users, 50 items, wait for completion | 8 | 0.14 | 0.53 | 0.53 |
| 4 users, 50 items, export | 8 | 1,386.73 | 1,865.13 | 1,865.13 |
| 4 users, 50 items, PDF barcode step | 8 | 98.37 | 276.89 | 276.89 |
| 4 users, 100 items | 8 | 2,711.99 | 3,081.12 | 3,081.12 |
| 4 users, 100 items, wait for preparation | 8 | 0.15 | 1.62 | 1.62 |
| 4 users, 100 items, preparation | 8 | 115.86 | 154.80 | 154.80 |
| 4 users, 100 items, wait for Writer | 8 | 0.32 | 1.14 | 1.14 |
| 4 users, 100 items, wait for completion | 8 | 0.15 | 0.73 | 0.73 |
| 4 users, 100 items, export | 8 | 2,036.57 | 2,320.37 | 2,320.37 |
| 4 users, 100 items, PDF barcode step | 8 | 227.72 | 380.00 | 380.00 |
| 4 users, 50 items, mixed | 6 | 2,101.24 | 2,490.78 | 2,490.78 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.12 | 1.08 | 1.08 |
| 4 users, 50 items, mixed, preparation | 6 | 103.71 | 105.83 | 105.83 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 0.51 | 1.21 | 1.21 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.11 | 0.27 | 0.27 |
| 4 users, 50 items, mixed, export | 6 | 1,779.00 | 2,135.57 | 2,135.57 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 82.56 | 119.68 | 119.68 |
| 4 users, 100 items, mixed | 6 | 3,834.74 | 5,156.95 | 5,156.95 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.15 | 0.55 | 0.55 |
| 4 users, 100 items, mixed, preparation | 6 | 164.59 | 181.98 | 181.98 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 0.52 | 1.65 | 1.65 |
| 4 users, 100 items, mixed, wait for completion | 6 | 1.43 | 6.24 | 6.24 |
| 4 users, 100 items, mixed, export | 6 | 3,102.57 | 4,396.59 | 4,396.59 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 183.57 | 258.02 | 258.02 |
| Ordinary document previews | 8 | 1,429.86 | 2,098.56 | 2,098.56 |

### Missed targets

No browser sample missed their size target. 5 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 users, round 1, account 2 mixed | 100 | — | 5,156.95 | 1.65 | 4,396.59 | 222.88 |
| 4 users, round 1, account 3 mixed | 100 | — | 4,888.18 | 0.49 | 3,974.28 | 223.95 |
| 4 users, round 1, account 4 mixed | 100 | — | 4,890.40 | 0.45 | 3,975.80 | 258.02 |
| 2 users, round 2, account 1 | 100 | — | 3,181.12 | 2.48 | 2,368.30 | 356.92 |
| 4 users, round 2, account 3 | 100 | — | 3,081.12 | 0.47 | 2,320.37 | 380.00 |

## 2 Python processes and 4 Writer workers, `mac24`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 20.77 to 66.85. The median was 25.24.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac24/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 917.90 | 1,293.90 | 1,293.90 |
| Click to first page, 2 selected | 4 | 1,785.30 | 3,443.60 | 3,443.60 |
| Click to first page, 10 selected | 4 | 1,335.55 | 5,490.20 | 5,490.20 |
| Click to first page, 50 selected | 4 | 3,710.85 | 5,451.90 | 5,451.90 |
| Click to first page, 100 selected | 4 | 2,034.40 | 5,450.70 | 5,450.70 |
| Click to first page, all sizes | 20 | 1,424.85 | 5,451.90 | 5,490.20 |
| Preparation message | 20 | 32.60 | 74.10 | 107.10 |
| First read | 20 | 36.20 | 215.26 | 809.20 |
| Word preparation | 20 | 75.72 | 255.22 | 572.71 |
| Barcode preparation within Word preparation | 20 | 1.03 | 7.41 | 8.10 |
| Wait for preparation | 20 | 0.37 | 1.33 | 1.49 |
| Wait for completion | 20 | 0.16 | 1.70 | 3.46 |
| Wait for Writer | 20 | 1.05 | 10.80 | 20.39 |
| Writer export | 20 | 755.03 | 3,299.24 | 4,587.61 |
| Complete conversion call | 20 | 758.57 | 3,300.83 | 4,588.95 |
| Barcode insertion and verification | 20 | 55.75 | 516.62 | 652.04 |
| PDF verification | 20 | 13.35 | 274.32 | 333.87 |
| Second read | 20 | 47.39 | 195.22 | 399.12 |
| Complete API call | 20 | 1,116.82 | 5,083.11 | 5,203.64 |
| Browser PDF display | 20 | 172.20 | 329.30 | 1,483.80 |
| 50 selected, wait for preparation | 4 | 0.44 | 0.67 | 0.67 |
| 50 selected, fill | 4 | 251.36 | 572.71 | 572.71 |
| 50 selected, wait for Writer | 4 | 1.77 | 20.39 | 20.39 |
| 50 selected, export | 4 | 2,045.97 | 3,202.50 | 3,202.50 |
| 50 selected, wait for completion | 4 | 0.84 | 3.46 | 3.46 |
| 50 selected, PDF barcode step | 4 | 79.94 | 516.62 | 516.62 |
| 100 selected, wait for preparation | 4 | 0.76 | 1.33 | 1.33 |
| 100 selected, fill | 4 | 114.99 | 251.98 | 251.98 |
| 100 selected, wait for Writer | 4 | 2.65 | 4.10 | 4.10 |
| 100 selected, export | 4 | 1,350.36 | 3,299.24 | 3,299.24 |
| 100 selected, wait for completion | 4 | 0.53 | 1.70 | 1.70 |
| 100 selected, PDF barcode step | 4 | 86.81 | 169.91 | 169.91 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 795.45 | 994.71 | 994.71 |
| 2 users, 2 items | 4 | 1,041.85 | 1,460.55 | 1,460.55 |
| 2 users, 10 items | 4 | 1,195.60 | 1,653.47 | 1,653.47 |
| 2 users, 50 items | 4 | 2,590.79 | 3,216.03 | 3,216.03 |
| 2 users, 50 items, wait for preparation | 4 | 0.17 | 0.22 | 0.22 |
| 2 users, 50 items, preparation | 4 | 185.26 | 226.03 | 226.03 |
| 2 users, 50 items, wait for Writer | 4 | 1.43 | 1.59 | 1.59 |
| 2 users, 50 items, wait for completion | 4 | 0.27 | 0.37 | 0.37 |
| 2 users, 50 items, export | 4 | 1,880.94 | 2,328.25 | 2,328.25 |
| 2 users, 50 items, PDF barcode step | 4 | 97.66 | 128.05 | 128.05 |
| 2 users, 100 items | 4 | 3,537.52 | 4,936.10 | 4,936.10 |
| 2 users, 100 items, wait for preparation | 4 | 0.21 | 0.58 | 0.58 |
| 2 users, 100 items, preparation | 4 | 193.22 | 238.96 | 238.96 |
| 2 users, 100 items, wait for Writer | 4 | 1.13 | 1.60 | 1.60 |
| 2 users, 100 items, wait for completion | 4 | 0.28 | 1.21 | 1.21 |
| 2 users, 100 items, export | 4 | 2,627.76 | 3,582.45 | 3,582.45 |
| 2 users, 100 items, PDF barcode step | 4 | 291.88 | 653.28 | 653.28 |
| 2 users, 50 items, mixed | 2 | 2,063.10 | 2,074.27 | 2,074.27 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.30 | 0.46 | 0.46 |
| 2 users, 50 items, mixed, preparation | 2 | 248.07 | 402.03 | 402.03 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.42 | 0.53 | 0.53 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.10 | 0.12 | 0.12 |
| 2 users, 50 items, mixed, export | 2 | 1,495.88 | 1,614.37 | 1,614.37 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 62.66 | 65.15 | 65.15 |
| 2 users, 100 items, mixed | 2 | 3,434.54 | 3,681.90 | 3,681.90 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.60 | 0.95 | 0.95 |
| 2 users, 100 items, mixed, preparation | 2 | 174.91 | 178.37 | 178.37 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.58 | 0.73 | 0.73 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.14 | 0.19 | 0.19 |
| 2 users, 100 items, mixed, export | 2 | 2,670.32 | 3,035.82 | 3,035.82 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 165.85 | 188.90 | 188.90 |
| 4 users, 1 item | 8 | 1,816.66 | 2,838.60 | 2,838.60 |
| 4 users, 2 items | 8 | 1,726.33 | 2,215.09 | 2,215.09 |
| 4 users, 10 items | 8 | 1,445.72 | 1,824.37 | 1,824.37 |
| 4 users, 50 items | 8 | 2,635.37 | 3,035.79 | 3,035.79 |
| 4 users, 50 items, wait for preparation | 8 | 38.81 | 144.16 | 144.16 |
| 4 users, 50 items, preparation | 8 | 169.50 | 250.77 | 250.77 |
| 4 users, 50 items, wait for Writer | 8 | 0.31 | 2.22 | 2.22 |
| 4 users, 50 items, wait for completion | 8 | 0.36 | 269.13 | 269.13 |
| 4 users, 50 items, export | 8 | 2,072.35 | 2,208.75 | 2,208.75 |
| 4 users, 50 items, PDF barcode step | 8 | 134.07 | 423.07 | 423.07 |
| 4 users, 100 items | 8 | 4,161.65 | 5,047.75 | 5,047.75 |
| 4 users, 100 items, wait for preparation | 8 | 65.74 | 185.80 | 185.80 |
| 4 users, 100 items, preparation | 8 | 266.19 | 395.77 | 395.77 |
| 4 users, 100 items, wait for Writer | 8 | 0.36 | 4.78 | 4.78 |
| 4 users, 100 items, wait for completion | 8 | 24.83 | 114.19 | 114.19 |
| 4 users, 100 items, export | 8 | 3,093.23 | 3,894.87 | 3,894.87 |
| 4 users, 100 items, PDF barcode step | 8 | 254.55 | 400.96 | 400.96 |
| 4 users, 50 items, mixed | 6 | 3,139.44 | 3,440.95 | 3,440.95 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 2.67 | 145.00 | 145.00 |
| 4 users, 50 items, mixed, preparation | 6 | 244.03 | 498.87 | 498.87 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 1.08 | 6.26 | 6.26 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.31 | 81.91 | 81.91 |
| 4 users, 50 items, mixed, export | 6 | 2,417.17 | 2,688.66 | 2,688.66 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 142.36 | 334.17 | 334.17 |
| 4 users, 100 items, mixed | 6 | 5,878.58 | 6,850.14 | 6,850.14 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 2.94 | 146.54 | 146.54 |
| 4 users, 100 items, mixed, preparation | 6 | 153.87 | 851.88 | 851.88 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 0.50 | 6.71 | 6.71 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.53 | 157.85 | 157.85 |
| 4 users, 100 items, mixed, export | 6 | 4,459.98 | 5,177.52 | 5,177.52 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 241.31 | 1,068.88 | 1,068.88 |
| Ordinary document previews | 8 | 2,232.64 | 2,880.85 | 2,880.85 |

### Missed targets

1No browser sample missed their size target. 30 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en standard | 1 | 1,293.90 | 914.84 | 0.90 | 502.91 | 14.38 |
| en standard | 2 | 2,432.60 | 2,116.65 | 1.53 | 1,817.04 | 54.69 |
| en custom | 2 | 3,443.60 | 3,087.25 | 10.80 | 1,672.21 | 652.04 |
| en standard | 10 | 1,555.80 | 1,202.26 | 2.44 | 754.64 | 57.85 |
| en custom | 10 | 5,490.20 | 5,203.64 | 0.69 | 4,587.61 | 61.41 |
| en standard | 50 | 5,396.70 | 3,810.69 | 1.92 | 3,202.50 | 103.06 |
| en custom | 50 | 5,451.90 | 5,001.47 | 20.39 | 3,171.15 | 516.62 |
| en standard | 100 | 5,450.70 | 5,083.11 | 0.92 | 3,299.24 | 169.91 |
| ar custom | 2 | 1,138.00 | 930.47 | 1.11 | 692.76 | 16.00 |
| ar custom | 50 | 2,025.00 | 1,799.35 | 1.62 | 920.79 | 46.40 |
| 4 users, round 1, account 1 | 50 | — | 3,035.79 | 0.30 | 2,101.11 | 423.07 |
| 4 users, round 1, account 2 mixed | 50 | — | 3,171.26 | 0.75 | 2,035.11 | 334.17 |
| 2 users, round 1, account 1 | 100 | — | 4,710.86 | 0.88 | 3,552.65 | 435.14 |
| 2 users, round 1, account 2 | 100 | — | 4,936.10 | 1.60 | 3,582.45 | 653.28 |
| 2 users, round 1, account 2 mixed | 100 | — | 3,681.90 | 0.43 | 3,035.82 | 142.80 |
| 4 users, round 1, account 1 | 100 | — | 3,568.15 | 0.74 | 2,515.32 | 363.00 |
| 4 users, round 1, account 2 | 100 | — | 3,424.11 | 0.28 | 2,620.78 | 235.31 |
| 4 users, round 1, account 3 | 100 | — | 3,316.21 | 0.60 | 2,608.00 | 190.91 |
| 4 users, round 1, account 4 | 100 | — | 3,520.81 | 0.35 | 2,471.48 | 400.96 |
| 4 users, round 1, account 2 mixed | 100 | — | 5,180.15 | 0.69 | 4,401.58 | 119.66 |
| 4 users, round 1, account 3 mixed | 100 | — | 4,811.34 | 0.36 | 3,987.76 | 238.75 |
| 4 users, round 1, account 4 mixed | 100 | — | 4,811.98 | 0.17 | 4,051.70 | 243.88 |
| 2 users, round 2, account 2 mixed | 100 | — | 3,187.18 | 0.73 | 2,304.83 | 188.90 |
| 4 users, round 2, account 1 | 100 | — | 5,047.75 | 0.31 | 3,894.87 | 294.90 |
| 4 users, round 2, account 2 | 100 | — | 4,801.27 | 0.32 | 3,565.68 | 251.14 |
| 4 users, round 2, account 3 | 100 | — | 5,046.98 | 0.37 | 3,820.71 | 257.96 |
| 4 users, round 2, account 4 | 100 | — | 4,755.16 | 4.78 | 3,770.78 | 238.95 |
| 4 users, round 2, account 2 mixed | 100 | — | 6,850.14 | 6.71 | 4,518.38 | 1,068.88 |
| 4 users, round 2, account 3 mixed | 100 | — | 6,577.01 | 0.63 | 5,126.14 | 234.28 |
| 4 users, round 2, account 4 mixed | 100 | — | 6,577.36 | 0.37 | 5,177.52 | 309.95 |
| 2 users, round 2, account 1 | 50 | — | 3,124.06 | 1.26 | 2,193.43 | 86.75 |
| 2 users, round 2, account 2 | 50 | — | 3,216.03 | 0.35 | 2,328.25 | 71.94 |
| 4 users, round 2, account 2 mixed | 50 | — | 3,139.26 | 6.26 | 2,660.74 | 137.93 |
| 4 users, round 2, account 3 mixed | 50 | — | 3,440.95 | 0.24 | 2,688.66 | 69.14 |
| 4 users, round 2, account 4 mixed | 50 | — | 3,139.61 | 6.23 | 2,662.08 | 147.91 |

## Physical spaces

### Space run in `spaces`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with 8 logical CPUs.
The database used PostgreSQL 18.4. LLVM JIT was unavailable.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
The separate browser fixture had 78,524 spaces and 76,800 slots.
Chrome 159.0.8154.113 ran alone. The one-minute API host load ranged from
6.22 to 20.37 with a median of 10.36.
The runner removed all three databases.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 4,461 | 22.99 | 62.19 | 1,947.30 |
| Browser tab changes | 54 | 74.50 | 146.00 | 188.00 |
| API/denied/physical requests picklist pages | 3 | 24.42 | 30.10 | 30.10 |
| API/reader/physical requests picklist absent | 3 | 33.62 | 33.76 | 33.76 |
| API/reader/physical requests picklist number | 3 | 30.86 | 31.20 | 31.20 |
| API/reader/physical requests picklist pages | 30 | 35.94 | 41.57 | 47.45 |

No sample exceeded three seconds.

The comparison used the previous passing run in `.runtime/physical-request-recovery-20261225/repeat/summary.json`.
The comparison passed.

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
4.22 to 8.72. The median was 6.86. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 48.00 | 465.40 | 3,712.30 |
| Tab results | 684 | 109.20 | 530.00 | 2,043.80 |
| Audit history | 42 | 62.24 | 83.41 | 122.59 |
| Global Search page | 18 | 438.35 | 2,701.60 | 2,701.60 |
| Child aggregations | 339 | 118.50 | 163.00 | 287.90 |
| Contained records | 273 | 82.70 | 151.20 | 213.00 |
| Activity | 18 | 12.58 | 124.77 | 124.77 |
| All search samples | 1,566 | 100.25 | 383.60 | 3,712.30 |

The timing check failed. One sample exceeded three seconds. The reader
search matched 204,012 items and returned the allowed 1,000 results.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| results | Reader, records and aggregations | broad_combined | 1 | 3 | 3,712.30 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.
