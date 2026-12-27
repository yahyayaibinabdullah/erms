# Java UNO and embedded PyUNO for picklists, 26 December 2026

## Result

Embedded PyUNO worked on macOS and Debian. It ran in the LibreOffice
process. The application Python process communicated with it through a
private socket. The tests did not change the application conversion path.

Use the alternating check to compare repeated 100-item jobs. With four
clients and two Office workers, the median decreased from 1,199.94 to
890.76 ms on the Mac. On Debian it decreased from 598.11 to 486.90 ms.
On the Mac the median export time decreased by 183 ms and the median
queue time decreased by 77 ms. On Debian the respective decreases were
71 ms and 18 ms. The test measures the complete implementations. It does
not isolate the cost of the programming language or the connection.

Host load varied between blocks. For example, the median for two Mac
clients with 100 items was 614 ms in the first Java block. It was
1,807 ms in the last Java block. The separate blocks gave PyUNO a 50%
reduction for this case. The alternating check gave a 22% reduction.
Use the second result for this comparison.

The test with four workers per pool also had exceptions. For 100 items
and two callers on the Mac, PyUNO took 5.7% longer at the median.
For one caller on Debian it took 4.1% longer. A faster startup does not
guarantee a faster request.

The first comparison checked 784 PDFs. The alternating check added 168.
All 952 calls finished in less than three seconds. All 51,856 barcodes
on 10,528 A4 pages passed the output checks. No export needed a retry
or a fallback. The longest call took 2,679.86 ms. These are renderer
times. See the [application measurements](physical-picklist-framing-2026-12-26.md)
for the browser and API results with Java.

## Recommendation

Continue with a limited trial of embedded PyUNO for picklists. Keep the
current Java path available. The test script waits for the next job
inside Office. The production service also sends ordinary conversions
to its Office processes. Before a change to the service, test ordinary
documents and picklists together. Check cancellation, worker recovery,
long periods of use, memory, document isolation and time limits. Repeat
the browser measurements on the deployment host. No production worker
uses the test script.

## How the two processes communicate

The API uses its own Python interpreter. In the Java path the
[Java helper](../../backend/services/api/PicklistWriter.java) uses
[Java UNO](https://api.libreoffice.org/docs/java/ref/com/sun/star/comp/helper/Bootstrap.html)
to control Office through a private pipe. In the Python test, Office
starts a [profile script](../../tools/picklist_embedded_probe.py)
in its own process. This script uses PyUNO to control the document
and a private Unix socket to exchange jobs with the test supervisor.
The application Python process does not import PyUNO.

On this Mac the installed LibreOffice signature passed verification. The
separate Python executable requires a signed parent with the LibreOffice
identifier and team. The earlier direct launch failed the macOS
[parent constraint](https://developer.apple.com/documentation/security/applying-launch-environment-and-library-constraints).
The failure occurred before Python started. An earlier test with an
external Python interpreter stopped in PyUNO initialization. The Mac
library links to the LibreOffice Python framework. This agrees with the
[explanation of the two runtimes](https://stackoverflow.com/questions/15223209/installing-pyuno-libreoffice-for-private-python-build).
The test uses the signed Office executable and the
[LibreOffice script provider](https://help.libreoffice.org/latest/en-US/text/sbasic/python/python_locations.html).
It makes no change to a library, signature or system policy.

## Separate checks of the document types

On each host, one headless Office process exported picklists with 1, 10
and 100 items on the same connection. All 111 barcode values on 23 A4
pages per host matched the input. A second Office process created four
new documents. It put test text in a Writer document, a Calc cell, an
Impress slide and a Draw page. It exported each document to PDF. The
controller read the expected text from all four PDFs on each host.
Both processes exited and the test removed their private profiles.
The tests used no Java helper. The document load options disabled
document macros and link updates.

The Mac controller used Python 3.11.9. The Office process used its bundled
Python 3.13.18. On Debian the controller used a virtual environment.
Office loaded the distribution Python 3.13.5 in `soffice.bin`. The
controller and Office had different process identifiers. The test found
no Java process in either Debian test container. The Linux installation
used the [Debian Python script provider](https://packages.debian.org/trixie/libreoffice-script-provider-python)
and [python3-uno](https://packages.debian.org/trixie/python3-uno).

## Conditions for the timing comparison

Follow the [test procedure](../physical-space-release.md#compare-java-uno-and-embedded-pyuno).
The [comparison tool](../../tools/check_picklist_bindings.py) uses the
[standard renderer checks](../../tools/check_picklist_processing.py).
On each host, both methods used the same Word template, fonts, synthetic
bilingual items, PDF filter options and job queue. Each Office pool had
a private profile per worker. The test started a new pool for each block.
Blocks 1 and 4 used Java. Blocks 2 and 3 used PyUNO. The second pair
reversed the order of the item counts. No other test suite ran at the
same time.

The Mac had eight logical CPUs and 24 GB of memory. It used macOS 15.6.1
on Apple Silicon, LibreOffice 26.8.4.1 and OpenJDK 25. The separate Debian 13.6 ARM64
container used LibreOffice 26.8.3.1 and OpenJDK 21.0.13.1. Docker Desktop
limited the container to four CPUs and 4 GiB of memory. The container
had no network access or extra swap space. Compare the methods within
each host. This Linux test does not measure a production server.

One and two clients represent normal use. Four clients test contention.
The total time includes preparation, both queues, Office export, PDF
completion and verification by the renderer. It excludes the database,
API transport and browser. The test reads the barcodes and checks the
page size, worker name and item count after each group finishes.
All times are in milliseconds. The tables use the nearest rank for p95.
The separate blocks give four rounds per method. For these small groups
p95 is the maximum. The alternating check has six rounds per method.

Local results are in `.runtime/picklist-framing-20261226/`. See the
`compare-*.jsonl` and `paired-*.jsonl` measurements and the matching startup logs. The
independent document checks are in `embedded.log`, `modules.log`,
`linux-probe.log` and `linux-probe_modules.log`.

## Alternating 100-item checks

The one-minute load ranged from 6.41 to 9.15 on the Mac and from 0.62
to 1.50 in the Debian container. Both pools stayed ready on the same host. Only one pool received jobs
at a time. Both shared the two Python preparation processes. Each pool
had two Office processes. The dormant pool used memory.
For each method, one, two and four clients made requests in that order.
Each client requested 100 items. Java ran first in rounds 1, 3 and 5.
PyUNO ran first in rounds 2, 4 and 6. This reduces the time between
measurements of the same workload. It cannot remove all effects of host
load or the memory use of the other pool.

The last column counts rounds in which PyUNO had a lower median time.
A negative change means that PyUNO took less time.

| Host | Clients | Samples per method | Java median | Java p95 | Java max | PyUNO median | PyUNO p95 | PyUNO max | Change | Rounds faster with PyUNO |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| macOS | 1 | 6 | 730.06 | 880.30 | 880.30 | 551.85 | 850.16 | 850.16 | -24.4% | 4 of 6 |
| macOS | 2 | 12 | 731.93 | 767.59 | 767.59 | 570.05 | 723.49 | 723.49 | -22.1% | 6 of 6 |
| macOS | 4 | 24 | 1,199.94 | 1,807.90 | 1,859.18 | 890.76 | 1,339.10 | 1,355.52 | -25.8% | 6 of 6 |
| Debian | 1 | 6 | 342.06 | 382.83 | 382.83 | 318.48 | 345.32 | 345.32 | -6.9% | 4 of 6 |
| Debian | 2 | 12 | 372.17 | 429.79 | 429.79 | 338.12 | 369.41 | 369.41 | -9.1% | 6 of 6 |
| Debian | 4 | 24 | 598.11 | 876.28 | 890.15 | 486.90 | 669.09 | 674.75 | -18.6% | 5 of 6 |

| Host | Clients | Method | Export median | Export p95 | Export max | Queue median | Total above 3 s |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| macOS | 1 | Java | 625.41 | 756.86 | 756.86 | 0.26 | 0 |
| macOS | 1 | PyUNO | 456.81 | 722.17 | 722.17 | 0.49 | 0 |
| macOS | 2 | Java | 612.64 | 645.13 | 645.13 | 0.12 | 0 |
| macOS | 2 | PyUNO | 449.15 | 570.39 | 570.39 | 0.15 | 0 |
| macOS | 4 | Java | 656.37 | 905.42 | 968.05 | 266.81 | 0 |
| macOS | 4 | PyUNO | 473.71 | 646.24 | 671.54 | 189.96 | 0 |
| Debian | 1 | Java | 260.03 | 274.14 | 274.14 | 0.17 | 0 |
| Debian | 1 | PyUNO | 233.08 | 251.61 | 251.61 | 0.15 | 0 |
| Debian | 2 | Java | 276.62 | 314.24 | 314.24 | 0.12 | 0 |
| Debian | 2 | PyUNO | 239.24 | 268.22 | 268.22 | 0.17 | 0 |
| Debian | 4 | Java | 320.93 | 429.69 | 431.91 | 116.25 | 0 |
| Debian | 4 | PyUNO | 250.01 | 284.53 | 284.87 | 98.45 | 0 |

All 168 calls finished within three seconds.

## Office pool startup

Each time includes the first readiness export in every slot. The Python
preparation pool was already available. Two startups per method give
limited evidence about variation. The table shows both times.

| Host | Workers per pool | Java first | Java second | PyUNO first | PyUNO second |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS | 2 | 2,759.05 | 5,974.86 | 2,371.49 | 2,485.20 |
| Debian | 2 | 4,779.66 | 2,541.84 | 1,138.10 | 893.68 |
| macOS | 4 | 8,779.97 | 9,019.48 | 3,863.83 | 5,087.29 |
| Debian | 4 | 2,909.61 | 2,482.24 | 875.40 | 830.98 |

## macOS with 2 Python processes and 2 Office workers

The one-minute load readings ranged from 6.87 to 11.69.
The test read 9,128 barcodes on 1,904 pages in 280 PDFs.
The two methods used the same item and client counts.
The percentage gives the change in median total time from Java to PyUNO.
A negative value means PyUNO took less time.

| Items | Clients | Calls per method | Java median | Java p95 | Java max | PyUNO median | PyUNO p95 | PyUNO max | Change |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 4 | 449.72 | 533.35 | 533.35 | 336.46 | 472.58 | 472.58 | -25.2% |
| 1 | 2 | 8 | 328.15 | 549.26 | 549.26 | 298.58 | 401.50 | 401.50 | -9.0% |
| 1 | 4 | 16 | 554.27 | 1,312.86 | 1,312.86 | 480.12 | 1,093.03 | 1,093.03 | -13.4% |
| 2 | 1 | 4 | 323.50 | 445.53 | 445.53 | 337.85 | 480.16 | 480.16 | +4.4% |
| 2 | 2 | 8 | 319.71 | 443.12 | 443.12 | 301.94 | 514.01 | 514.01 | -5.6% |
| 2 | 4 | 16 | 517.12 | 1,120.92 | 1,120.92 | 473.22 | 1,191.60 | 1,191.60 | -8.5% |
| 10 | 1 | 4 | 357.19 | 537.80 | 537.80 | 387.18 | 524.61 | 524.61 | +8.4% |
| 10 | 2 | 8 | 348.00 | 460.82 | 460.82 | 399.03 | 608.80 | 608.80 | +14.7% |
| 10 | 4 | 16 | 536.23 | 862.59 | 862.59 | 567.35 | 1,400.79 | 1,400.79 | +5.8% |
| 50 | 1 | 4 | 599.40 | 725.97 | 725.97 | 456.10 | 545.15 | 545.15 | -23.9% |
| 50 | 2 | 8 | 539.94 | 673.95 | 673.95 | 500.40 | 604.77 | 604.77 | -7.3% |
| 50 | 4 | 16 | 761.58 | 1,527.73 | 1,527.73 | 612.47 | 1,491.44 | 1,491.44 | -19.6% |
| 100 | 1 | 4 | 932.43 | 1,334.13 | 1,334.13 | 538.88 | 563.21 | 563.21 | -42.2% |
| 100 | 2 | 8 | 1,052.93 | 2,186.55 | 2,186.55 | 522.48 | 567.94 | 567.94 | -50.4% |
| 100 | 4 | 16 | 1,082.16 | 2,679.86 | 2,679.86 | 746.09 | 1,272.14 | 1,272.14 | -31.1% |

### Processing times

Preparation and PDF completion include their own waits. The queue column
shows the wait for an Office worker. The stage medians do not add up to
the median total. The last column counts complete calls above three seconds.

| Items | Clients | Method | Preparation median | Queue median | Export median | Export p95 | Export max | PDF completion median | Above 3 s |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | Java | 48.97 | 0.18 | 389.06 | 444.12 | 444.12 | 6.80 | 0 |
| 1 | 1 | PyUNO | 41.67 | 0.16 | 285.76 | 404.97 | 404.97 | 6.05 | 0 |
| 1 | 2 | Java | 41.13 | 0.14 | 278.09 | 475.97 | 475.97 | 7.26 | 0 |
| 1 | 2 | PyUNO | 39.55 | 0.17 | 246.99 | 329.04 | 329.04 | 5.21 | 0 |
| 1 | 4 | Java | 65.23 | 78.36 | 319.75 | 730.98 | 730.98 | 7.71 | 0 |
| 1 | 4 | PyUNO | 59.51 | 58.33 | 298.45 | 527.71 | 527.71 | 7.56 | 0 |
| 2 | 1 | Java | 43.66 | 0.15 | 276.24 | 372.08 | 372.08 | 5.56 | 0 |
| 2 | 1 | PyUNO | 51.08 | 0.17 | 276.81 | 397.61 | 397.61 | 5.73 | 0 |
| 2 | 2 | Java | 41.11 | 0.23 | 266.24 | 381.16 | 381.16 | 5.13 | 0 |
| 2 | 2 | PyUNO | 40.59 | 0.17 | 251.55 | 443.83 | 443.83 | 5.61 | 0 |
| 2 | 4 | Java | 54.84 | 91.09 | 372.99 | 555.63 | 555.63 | 7.79 | 0 |
| 2 | 4 | PyUNO | 69.81 | 89.69 | 313.94 | 557.65 | 557.65 | 8.62 | 0 |
| 10 | 1 | Java | 37.39 | 0.14 | 304.06 | 470.92 | 470.92 | 7.55 | 0 |
| 10 | 1 | PyUNO | 45.80 | 0.16 | 323.01 | 428.99 | 428.99 | 10.29 | 0 |
| 10 | 2 | Java | 35.97 | 0.18 | 292.19 | 396.42 | 396.42 | 10.07 | 0 |
| 10 | 2 | PyUNO | 47.15 | 0.15 | 331.53 | 513.59 | 513.59 | 14.20 | 0 |
| 10 | 4 | Java | 54.18 | 104.96 | 340.86 | 536.17 | 536.17 | 10.31 | 0 |
| 10 | 4 | PyUNO | 69.22 | 92.58 | 346.41 | 719.74 | 719.74 | 14.41 | 0 |
| 50 | 1 | Java | 52.12 | 0.18 | 494.69 | 618.16 | 618.16 | 42.95 | 0 |
| 50 | 1 | PyUNO | 41.39 | 0.16 | 374.16 | 460.03 | 460.03 | 26.91 | 0 |
| 50 | 2 | Java | 41.42 | 0.16 | 461.60 | 560.82 | 560.82 | 29.98 | 0 |
| 50 | 2 | PyUNO | 50.16 | 0.13 | 399.91 | 498.04 | 498.04 | 42.95 | 0 |
| 50 | 4 | Java | 62.94 | 148.89 | 491.84 | 754.58 | 754.58 | 34.08 | 0 |
| 50 | 4 | PyUNO | 72.09 | 122.22 | 368.96 | 673.79 | 673.79 | 35.20 | 0 |
| 100 | 1 | Java | 50.83 | 0.14 | 803.54 | 1,130.87 | 1,130.87 | 58.17 | 0 |
| 100 | 1 | PyUNO | 41.05 | 0.12 | 451.64 | 453.47 | 453.47 | 36.56 | 0 |
| 100 | 2 | Java | 70.68 | 0.16 | 872.40 | 1,750.09 | 1,750.09 | 86.87 | 0 |
| 100 | 2 | PyUNO | 44.13 | 0.16 | 419.27 | 451.90 | 451.90 | 52.66 | 0 |
| 100 | 4 | Java | 74.50 | 220.90 | 679.55 | 1,399.54 | 1,399.54 | 88.28 | 0 |
| 100 | 4 | PyUNO | 64.26 | 166.33 | 438.12 | 595.09 | 595.09 | 58.18 | 0 |

No sample exceeded three seconds.

## Debian with 2 Python processes and 2 Office workers

The one-minute load readings ranged from 0.46 to 1.78.
The test read 9,128 barcodes on 1,904 pages in 280 PDFs.
The two methods used the same item and client counts.
The percentage gives the change in median total time from Java to PyUNO.
A negative value means PyUNO took less time.

| Items | Clients | Calls per method | Java median | Java p95 | Java max | PyUNO median | PyUNO p95 | PyUNO max | Change |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 4 | 177.44 | 360.34 | 360.34 | 128.37 | 137.75 | 137.75 | -27.7% |
| 1 | 2 | 8 | 200.71 | 427.48 | 427.48 | 137.40 | 141.85 | 141.85 | -31.5% |
| 1 | 4 | 16 | 277.10 | 680.42 | 680.42 | 216.48 | 322.47 | 322.47 | -21.9% |
| 2 | 1 | 4 | 156.62 | 225.57 | 225.57 | 117.22 | 123.35 | 123.35 | -25.2% |
| 2 | 2 | 8 | 145.81 | 191.96 | 191.96 | 128.66 | 133.62 | 133.62 | -11.8% |
| 2 | 4 | 16 | 184.38 | 268.72 | 268.72 | 169.38 | 228.57 | 228.57 | -8.1% |
| 10 | 1 | 4 | 152.20 | 201.78 | 201.78 | 133.92 | 174.15 | 174.15 | -12.0% |
| 10 | 2 | 8 | 174.52 | 200.18 | 200.18 | 141.08 | 152.49 | 152.49 | -19.2% |
| 10 | 4 | 16 | 273.55 | 389.54 | 389.54 | 205.97 | 320.74 | 320.74 | -24.7% |
| 50 | 1 | 4 | 403.09 | 466.38 | 466.38 | 297.34 | 363.75 | 363.75 | -26.2% |
| 50 | 2 | 8 | 337.86 | 381.31 | 381.31 | 311.47 | 452.84 | 452.84 | -7.8% |
| 50 | 4 | 16 | 406.07 | 627.34 | 627.34 | 434.64 | 658.69 | 658.69 | +7.0% |
| 100 | 1 | 4 | 642.08 | 656.43 | 656.43 | 450.88 | 467.25 | 467.25 | -29.8% |
| 100 | 2 | 8 | 702.94 | 876.92 | 876.92 | 471.33 | 748.58 | 748.58 | -32.9% |
| 100 | 4 | 16 | 858.21 | 1,190.23 | 1,190.23 | 724.17 | 1,253.63 | 1,253.63 | -15.6% |

### Processing times

Preparation and PDF completion include their own waits. The queue column
shows the wait for an Office worker. The stage medians do not add up to
the median total. The last column counts complete calls above three seconds.

| Items | Clients | Method | Preparation median | Queue median | Export median | Export p95 | Export max | PDF completion median | Above 3 s |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | Java | 56.42 | 0.28 | 107.80 | 210.87 | 210.87 | 10.10 | 0 |
| 1 | 1 | PyUNO | 40.48 | 0.18 | 78.34 | 85.45 | 85.45 | 6.84 | 0 |
| 1 | 2 | Java | 57.06 | 0.25 | 121.02 | 246.86 | 246.86 | 14.50 | 0 |
| 1 | 2 | PyUNO | 39.80 | 0.17 | 85.42 | 90.00 | 90.00 | 7.71 | 0 |
| 1 | 4 | Java | 89.16 | 21.23 | 140.94 | 330.13 | 330.13 | 13.41 | 0 |
| 1 | 4 | PyUNO | 57.67 | 19.47 | 84.42 | 155.33 | 155.33 | 9.75 | 0 |
| 2 | 1 | Java | 42.82 | 0.23 | 102.36 | 123.68 | 123.68 | 7.51 | 0 |
| 2 | 1 | PyUNO | 36.34 | 0.17 | 72.66 | 73.54 | 73.54 | 5.58 | 0 |
| 2 | 2 | Java | 47.91 | 0.18 | 85.31 | 109.90 | 109.90 | 8.64 | 0 |
| 2 | 2 | PyUNO | 36.06 | 0.16 | 78.65 | 84.90 | 84.90 | 7.73 | 0 |
| 2 | 4 | Java | 59.21 | 20.25 | 88.72 | 105.39 | 105.39 | 8.68 | 0 |
| 2 | 4 | PyUNO | 57.35 | 19.52 | 85.47 | 91.03 | 91.03 | 9.71 | 0 |
| 10 | 1 | Java | 37.59 | 0.21 | 99.53 | 132.50 | 132.50 | 11.37 | 0 |
| 10 | 1 | PyUNO | 37.50 | 0.15 | 86.09 | 118.13 | 118.13 | 10.27 | 0 |
| 10 | 2 | Java | 39.15 | 0.16 | 112.32 | 135.98 | 135.98 | 14.04 | 0 |
| 10 | 2 | PyUNO | 34.29 | 0.14 | 90.14 | 97.41 | 97.41 | 13.47 | 0 |
| 10 | 4 | Java | 69.17 | 37.47 | 122.08 | 166.74 | 166.74 | 15.16 | 0 |
| 10 | 4 | PyUNO | 51.94 | 28.23 | 98.54 | 141.84 | 141.84 | 14.52 | 0 |
| 50 | 1 | Java | 56.43 | 0.27 | 290.18 | 332.37 | 332.37 | 42.80 | 0 |
| 50 | 1 | PyUNO | 44.18 | 0.46 | 207.55 | 260.01 | 260.01 | 34.80 | 0 |
| 50 | 2 | Java | 48.66 | 0.17 | 236.12 | 261.70 | 261.70 | 45.42 | 0 |
| 50 | 2 | PyUNO | 41.59 | 0.21 | 214.47 | 300.14 | 300.14 | 47.77 | 0 |
| 50 | 4 | Java | 59.47 | 71.11 | 226.88 | 271.86 | 271.86 | 41.73 | 0 |
| 50 | 4 | PyUNO | 64.30 | 71.23 | 232.99 | 271.97 | 271.97 | 46.58 | 0 |
| 100 | 1 | Java | 62.84 | 0.42 | 474.83 | 491.88 | 491.88 | 91.00 | 0 |
| 100 | 1 | PyUNO | 56.16 | 0.21 | 322.40 | 341.97 | 341.97 | 62.82 | 0 |
| 100 | 2 | Java | 61.72 | 0.38 | 500.41 | 643.54 | 643.54 | 84.73 | 0 |
| 100 | 2 | PyUNO | 46.23 | 0.15 | 337.38 | 440.49 | 440.49 | 73.68 | 0 |
| 100 | 4 | Java | 76.11 | 182.53 | 469.44 | 529.38 | 529.38 | 84.91 | 0 |
| 100 | 4 | PyUNO | 70.48 | 122.65 | 369.62 | 564.18 | 564.18 | 84.25 | 0 |

No sample exceeded three seconds.

## macOS with 4 Python processes and 4 Office workers

The one-minute load readings ranged from 8.31 to 10.33.
The test read 8,400 barcodes on 1,680 pages in 112 PDFs.
The two methods used the same item and client counts.
The percentage gives the change in median total time from Java to PyUNO.
A negative value means PyUNO took less time.

| Items | Clients | Calls per method | Java median | Java p95 | Java max | PyUNO median | PyUNO p95 | PyUNO max | Change |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 | 1 | 4 | 658.03 | 1,151.95 | 1,151.95 | 465.26 | 534.04 | 534.04 | -29.3% |
| 50 | 2 | 8 | 601.34 | 706.19 | 706.19 | 418.45 | 450.01 | 450.01 | -30.4% |
| 50 | 4 | 16 | 626.61 | 680.02 | 680.02 | 622.27 | 792.54 | 792.54 | -0.7% |
| 100 | 1 | 4 | 786.51 | 1,807.73 | 1,807.73 | 679.62 | 1,035.40 | 1,035.40 | -13.6% |
| 100 | 2 | 8 | 903.40 | 1,031.19 | 1,031.19 | 954.76 | 1,229.62 | 1,229.62 | +5.7% |
| 100 | 4 | 16 | 1,022.39 | 1,086.44 | 1,086.44 | 875.85 | 1,024.23 | 1,024.23 | -14.3% |

### Processing times

Preparation and PDF completion include their own waits. The queue column
shows the wait for an Office worker. The stage medians do not add up to
the median total. The last column counts complete calls above three seconds.

| Items | Clients | Method | Preparation median | Queue median | Export median | Export p95 | Export max | PDF completion median | Above 3 s |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 | 1 | Java | 59.30 | 0.38 | 554.75 | 912.91 | 912.91 | 38.94 | 0 |
| 50 | 1 | PyUNO | 53.06 | 0.20 | 370.11 | 440.39 | 440.39 | 27.55 | 0 |
| 50 | 2 | Java | 46.16 | 0.20 | 510.83 | 603.73 | 603.73 | 31.62 | 0 |
| 50 | 2 | PyUNO | 44.69 | 0.14 | 327.66 | 370.25 | 370.25 | 30.48 | 0 |
| 50 | 4 | Java | 46.44 | 0.17 | 525.47 | 580.90 | 580.90 | 38.12 | 0 |
| 50 | 4 | PyUNO | 49.42 | 0.14 | 489.88 | 665.03 | 665.03 | 52.55 | 0 |
| 100 | 1 | Java | 56.19 | 0.18 | 660.22 | 1,563.51 | 1,563.51 | 58.12 | 0 |
| 100 | 1 | PyUNO | 64.76 | 0.29 | 532.68 | 849.97 | 849.97 | 64.41 | 0 |
| 100 | 2 | Java | 52.20 | 0.62 | 757.94 | 867.51 | 867.51 | 67.94 | 0 |
| 100 | 2 | PyUNO | 55.00 | 0.33 | 791.61 | 1,083.68 | 1,083.68 | 76.62 | 0 |
| 100 | 4 | Java | 53.38 | 0.26 | 850.55 | 913.98 | 913.98 | 81.66 | 0 |
| 100 | 4 | PyUNO | 70.09 | 0.27 | 696.18 | 765.25 | 765.25 | 104.56 | 0 |

No sample exceeded three seconds.

## Debian with 4 Python processes and 4 Office workers

The one-minute load readings ranged from 0.37 to 1.56.
The test read 8,400 barcodes on 1,680 pages in 112 PDFs.
The two methods used the same item and client counts.
The percentage gives the change in median total time from Java to PyUNO.
A negative value means PyUNO took less time.

| Items | Clients | Calls per method | Java median | Java p95 | Java max | PyUNO median | PyUNO p95 | PyUNO max | Change |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 | 1 | 4 | 218.63 | 243.30 | 243.30 | 212.54 | 216.65 | 216.65 | -2.8% |
| 50 | 2 | 8 | 242.29 | 278.83 | 278.83 | 195.62 | 198.65 | 198.65 | -19.3% |
| 50 | 4 | 16 | 294.32 | 536.80 | 536.80 | 228.36 | 271.19 | 271.19 | -22.4% |
| 100 | 1 | 4 | 343.48 | 375.18 | 375.18 | 357.44 | 409.01 | 409.01 | +4.1% |
| 100 | 2 | 8 | 377.36 | 404.50 | 404.50 | 347.38 | 370.71 | 370.71 | -7.9% |
| 100 | 4 | 16 | 504.01 | 535.72 | 535.72 | 425.27 | 480.46 | 480.46 | -15.6% |

### Processing times

Preparation and PDF completion include their own waits. The queue column
shows the wait for an Office worker. The stage medians do not add up to
the median total. The last column counts complete calls above three seconds.

| Items | Clients | Method | Preparation median | Queue median | Export median | Export p95 | Export max | PDF completion median | Above 3 s |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 | 1 | Java | 33.60 | 0.17 | 155.64 | 166.77 | 166.77 | 25.24 | 0 |
| 50 | 1 | PyUNO | 28.78 | 0.17 | 150.28 | 157.25 | 157.25 | 25.61 | 0 |
| 50 | 2 | Java | 35.57 | 0.17 | 169.87 | 197.86 | 197.86 | 29.13 | 0 |
| 50 | 2 | PyUNO | 28.62 | 0.14 | 132.71 | 136.10 | 136.10 | 28.07 | 0 |
| 50 | 4 | Java | 34.59 | 0.26 | 212.58 | 411.49 | 411.49 | 35.44 | 0 |
| 50 | 4 | PyUNO | 31.23 | 0.15 | 156.56 | 192.79 | 192.79 | 33.30 | 0 |
| 100 | 1 | Java | 33.84 | 0.15 | 256.81 | 279.38 | 279.38 | 46.53 | 0 |
| 100 | 1 | PyUNO | 39.41 | 0.24 | 261.63 | 278.21 | 278.21 | 47.16 | 0 |
| 100 | 2 | Java | 35.46 | 0.11 | 274.38 | 305.80 | 305.80 | 56.52 | 0 |
| 100 | 2 | PyUNO | 33.45 | 0.11 | 252.16 | 266.39 | 266.39 | 52.04 | 0 |
| 100 | 4 | Java | 35.33 | 0.21 | 381.90 | 427.54 | 427.54 | 65.86 | 0 |
| 100 | 4 | PyUNO | 41.08 | 0.35 | 292.24 | 338.91 | 338.91 | 67.28 | 0 |

No sample exceeded three seconds.
