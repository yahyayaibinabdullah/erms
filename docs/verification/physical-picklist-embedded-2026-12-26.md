# Embedded PyUNO and shared Office conversions, 26 December 2026

## Results for SPM-09 and SPM-13

Wathiq still starts, checks, replaces and stops the Office processes.
Keep two Office workers and two Python preparation processes as the
defaults. All four combinations met the picklist targets. The default
100-item browser median was 876 ms. The maximum was 1,019 ms. With
four simultaneous users, the 100-item API median was 925 ms.
The maximum was 1,097 ms.

In the alternating renderer comparison, four clients saw a median decrease
of 24.3% on macOS and 33.7% on Debian with embedded PyUNO. Each method
used two Office processes and two Python processes. Host load varied
between the earlier and current browser measurements. The earlier runs
had lower medians in 29 individual groups. The tables below show each
increase. Use the alternating measurements to compare the two methods.

All 80 browser previews and 336 concurrent API calls met their time
limits. The browser and API trials checked 15,232 barcodes in 384
picklists. The other 32 calls delivered ordinary documents.
A separate check read all 160 barcodes from the first and last pages
of the 100-item browser previews at 200 dots per inch. All 84 Linux
renderer calls and 14 Mac renderer calls met the three-second limit.

All 36 PDF.js opens passed the content and release checks. The median
time for all three first pages was 6.96 seconds with two workers and
7.26 seconds with three workers. The third worker reduced the median
spreadsheet queue from 887.50 to 0.32 ms. The three documents still
needed substantial conversion time. Three workers did not improve
the median for the group on this host. The slowest first page took
9.35 seconds.

The two 15-minute trials completed 4,934 conversions. They checked
80,272 barcodes. The Mac worker ended below its initial resident size.
The Linux worker grew by 6.7 MiB in the last ten minutes. Check memory
on the deployment host over a full working day before a capacity decision.

The separate Site comparison failed for advance booking pages in both
runs. The median rose from 82 ms to 1.02 seconds. Seven general search
samples exceeded three seconds in the first run. All 1,566 samples in
the isolated repeat finished within 2.25 seconds. See the
[Site results](#large-site) and [search results](#general-search).

See the [release procedure](../physical-space-release.md#verify-the-shared-office-workers)
and the [deployment instructions](../deployment.md#libreoffice-conversion-pool).
Local evidence is in `.runtime/picklist-embedded-20261226/`. The earlier
reports and measurements remain unchanged. The cleanup check confirmed
that PostgreSQL contained none of the 15 disposable database names.
The two temporary Docker image tags were removed. The tests did not
connect to the application database.

## Concurrent PDF.js previews

Chrome opened the same three synthetic components through the record preview
button. The Word file had 200 pages of text. The spreadsheet had 40 sheets
with formulas and charts. The presentation had 60 slides with tables.
The source files had 37,361, 123,948 and 106,098 bytes respectively.
Each client opened one document at a time. The concurrent group used
three signed-in browser sessions and rotated their files each round.
Each session used an independent Chrome process.

The test waited for the first canvas, rendered the last page and checked
the page count. It compared page boxes, rotation, text and text positions
on all pages with the first individual result. This check does not compare
each image pixel. The test checked for zero rendition headers and chunks
after close. Each trial used the deployed pool code, a new database and
no other test suite. These are large document trials. Keep their results
separate from the picklist and list page targets.

| Office workers | Sessions | Source | Samples | First page median (ms) | p95 (ms) | Maximum (ms) | Median queue (ms) | Median export (ms) |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 1 | DOCX | 3 | 1,410.0 | 1,540.0 | 1,540.0 | 0.73 | 683.01 |
| 2 | 1 | XLSX | 3 | 2,308.0 | 3,738.0 | 3,738.0 | 0.49 | 1,632.12 |
| 2 | 1 | PPTX | 3 | 3,759.0 | 4,062.0 | 4,062.0 | 0.51 | 3,259.38 |
| 2 | 3 | DOCX | 3 | 2,259.0 | 4,200.0 | 4,200.0 | 1.22 | 1,040.63 |
| 2 | 3 | XLSX | 3 | 5,588.0 | 9,057.0 | 9,057.0 | 887.50 | 3,271.22 |
| 2 | 3 | PPTX | 3 | 6,955.0 | 9,350.0 | 9,350.0 | 3.23 | 6,179.39 |
| 3 | 1 | DOCX | 3 | 958.0 | 1,290.0 | 1,290.0 | 0.67 | 689.15 |
| 3 | 1 | XLSX | 3 | 2,134.0 | 2,157.0 | 2,157.0 | 0.39 | 1,633.06 |
| 3 | 1 | PPTX | 3 | 3,935.0 | 3,948.0 | 3,948.0 | 0.46 | 3,448.28 |
| 3 | 3 | DOCX | 3 | 3,588.0 | 5,534.0 | 5,534.0 | 2.59 | 1,890.22 |
| 3 | 3 | XLSX | 3 | 5,566.0 | 7,797.0 | 7,797.0 | 0.32 | 3,826.24 |
| 3 | 3 | PPTX | 3 | 7,261.0 | 8,466.0 | 8,466.0 | 0.96 | 6,124.92 |

The next table shows each concurrent group. The overlap estimate uses
the command start time plus the measured queue time. It excludes overlaps
of less than 10 ms. The last column sums process resident sizes. This sum
can count shared memory more than once.

| Workers | Round | Simultaneous exports | All first pages ready (ms) | Peak API and WebUI (MiB) |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 1 | 2 | 9,351 | 1,004.8 |
| 2 | 2 | 2 | 6,672 | 998.1 |
| 2 | 3 | 2 | 6,955 | 976.6 |
| 3 | 1 | 3 | 7,262 | 1,109.8 |
| 3 | 2 | 3 | 6,778 | 1,012.0 |
| 3 | 3 | 3 | 8,467 | 1,139.6 |

These 22 individual first pages took more than three seconds.

| Workers | Sessions | Format | Round | Time (ms) |
| ---: | ---: | --- | ---: | ---: |
| 2 | 1 | XLSX | 3 | 3,738 |
| 2 | 1 | PPTX | 1 | 3,759 |
| 2 | 1 | PPTX | 2 | 3,566 |
| 2 | 1 | PPTX | 3 | 4,062 |
| 2 | 3 | DOCX | 1 | 4,200 |
| 2 | 3 | XLSX | 1 | 9,057 |
| 2 | 3 | XLSX | 2 | 5,588 |
| 2 | 3 | XLSX | 3 | 5,542 |
| 2 | 3 | PPTX | 1 | 9,350 |
| 2 | 3 | PPTX | 2 | 6,671 |
| 2 | 3 | PPTX | 3 | 6,955 |
| 3 | 1 | PPTX | 1 | 3,903 |
| 3 | 1 | PPTX | 2 | 3,935 |
| 3 | 1 | PPTX | 3 | 3,948 |
| 3 | 3 | DOCX | 1 | 3,588 |
| 3 | 3 | DOCX | 3 | 5,534 |
| 3 | 3 | XLSX | 1 | 5,566 |
| 3 | 3 | XLSX | 2 | 4,170 |
| 3 | 3 | XLSX | 3 | 7,797 |
| 3 | 3 | PPTX | 1 | 7,261 |
| 3 | 3 | PPTX | 2 | 6,778 |
| 3 | 3 | PPTX | 3 | 8,466 |

## Mixed workloads, recovery and sustained use

Both hosts used the [same check](../../tools/check_office_stability.py).
Three Office workers first converted the PDF.js fixtures individually.
Each of the next three batches requested all three conversions and
one 100-item picklist. Each PDF matched the page count, page boxes,
rotation and extracted text of its own individual output. Each picklist
passed the identity, page and barcode checks. These calls used the API
conversion functions directly. Only the separate Mac test used Chrome.

Next, the test stopped the worker during export. The interrupted request
succeeded on its only retry. The test then stopped an idle worker.
The replacement passed a new job. A suspended worker reached the deadline
and was replaced. No PDF from the stalled request remained. An abandoned
caller then disconnected before the reply. The next caller received
its own result. A normal DOCX conversion also succeeded.

The sustained trial used two clients and one Office process per host.
The hosts shared the same physical Mac. The API regression tests ran
during part of this trial. Use these results for stability only.
One client repeated DOCX, CSV, HTML, TXT and RTF conversions. The other
repeated picklists of 1, 2, 10, 50 and 100 items. Each pair used a new
identifier. The test checked document text, operator identity, page size
and each barcode in order. No export used a retry or a fallback during
the sustained trial. Each Office PID stayed the same. Both profiles were
removed. The test sampled the Office process resident size every 30 seconds.
The peak is the largest sample. Values exclude the API and other processes.

| Host | Seconds | Ordinary documents | Picklists | Codes | Start MiB | 5 min MiB | 10 min MiB | End MiB | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| macOS | 900.2 | 653 | 653 | 21,203 | 215.8 | 184.7 | 201.1 | 200.7 | 215.8 |
| Debian | 900.3 | 1,814 | 1,814 | 59,069 | 236.6 | 273.0 | 276.4 | 279.7 | 279.7 |

This trial covers 15 minutes per host. It cannot establish all-day
memory use or behavior on a production server.

### Earlier diagnostic runs

During the first Mac pilot, both startup attempts exceeded their time
limits under load. The test did not enter the sustained phase.
Readiness logs now identify the failed step. A later forced crash exposed
a race on macOS. The socket closed before process exit was visible and
the operating system refused the termination signal. Wathiq now checks
that its child has exited before it ignores that signal error. A failure
to stop a live child remains an error. The regression test covers both cases.

The first Debian run detected the extra sheet name and page number
that Calc adds to CSV output. The test removes the known header for this
fixture before it compares the cell text. The PDF did not change.
Both pilots passed after these corrections. The full trials used fresh
profiles. The local logs retain the unsuccessful runs.

## 100-item picklists

The first column gives the number of Python and Office processes.
Each browser median uses four opens. The two-user API median uses
four requests. The four-user median uses eight. The simultaneous
groups in this table contain only picklists. Each time is in milliseconds.

| Python / Office | Earlier browser | New browser | Earlier two users | New two users | Earlier four users | New four users |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 / 2 | 2,053.60 | 876.35 | 1,161.60 | 633.64 | 1,372.51 | 925.24 |
| 2 / 4 | 866.35 | 735.65 | 678.38 | 645.80 | 767.75 | 790.86 |
| 4 / 2 | 899.20 | 867.15 | 732.66 | 1,056.88 | 1,040.97 | 913.83 |
| 4 / 4 | 1,785.60 | 793.45 | 668.78 | 719.70 | 861.00 | 728.76 |

The next table compares the direct renderer medians with the previous
runs. A positive change is a slower response. The Mac check used two
rounds and each Linux check used three.

| Host | Python / Office | Clients | Earlier (ms) | New (ms) | Change (ms) |
| --- | --- | ---: | ---: | ---: | ---: |
| macOS | 2 / 2 | 1 | 1,590.26 | 564.73 | -1,025.53 |
| macOS | 2 / 2 | 2 | 1,374.66 | 550.82 | -823.85 |
| macOS | 2 / 2 | 4 | 1,707.65 | 676.08 | -1,031.57 |
| Debian | 2 / 2 | 1 | 345.69 | 326.06 | -19.63 |
| Debian | 2 / 2 | 2 | 363.65 | 324.99 | -38.66 |
| Debian | 2 / 2 | 4 | 566.55 | 448.48 | -118.08 |
| Debian | 2 / 4 | 1 | 348.16 | 292.10 | -56.06 |
| Debian | 2 / 4 | 2 | 682.73 | 349.80 | -332.94 |
| Debian | 2 / 4 | 4 | 804.92 | 396.69 | -408.23 |
| Debian | 4 / 2 | 1 | 447.21 | 292.71 | -154.50 |
| Debian | 4 / 2 | 2 | 678.68 | 326.44 | -352.23 |
| Debian | 4 / 2 | 4 | 887.92 | 466.48 | -421.44 |
| Debian | 4 / 4 | 1 | 475.90 | 353.52 | -122.38 |
| Debian | 4 / 4 | 2 | 487.25 | 343.56 | -143.69 |
| Debian | 4 / 4 | 4 | 498.97 | 429.14 | -69.82 |

## Alternating 100-item checks

Both pools stayed ready on the same host. Only one pool received jobs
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
| macOS | 1 | 6 | 570.24 | 861.52 | 861.52 | 483.72 | 571.10 | 571.10 | -15.2% | 4 of 6 |
| macOS | 2 | 12 | 532.38 | 569.30 | 569.30 | 483.54 | 500.61 | 500.61 | -9.2% | 5 of 6 |
| macOS | 4 | 24 | 837.03 | 1,212.56 | 1,227.48 | 633.87 | 869.46 | 869.56 | -24.3% | 6 of 6 |
| Debian | 1 | 6 | 340.75 | 380.90 | 380.90 | 292.77 | 312.12 | 312.12 | -14.1% | 6 of 6 |
| Debian | 2 | 12 | 380.50 | 449.69 | 449.69 | 322.88 | 379.02 | 379.02 | -15.1% | 5 of 6 |
| Debian | 4 | 24 | 637.64 | 921.28 | 956.39 | 422.75 | 541.17 | 546.77 | -33.7% | 6 of 6 |

| Host | Clients | Method | Export median | Export p95 | Export max | Queue median | Total above 3 s |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| macOS | 1 | Java | 492.87 | 700.72 | 700.72 | 0.39 | 0 |
| macOS | 1 | PyUNO | 401.57 | 488.06 | 488.06 | 0.33 | 0 |
| macOS | 2 | Java | 438.26 | 474.17 | 474.17 | 0.14 | 0 |
| macOS | 2 | PyUNO | 388.85 | 405.52 | 405.52 | 0.14 | 0 |
| macOS | 4 | Java | 451.25 | 633.58 | 642.77 | 192.64 | 0 |
| macOS | 4 | PyUNO | 374.16 | 404.75 | 409.72 | 157.17 | 0 |
| Debian | 1 | Java | 256.47 | 290.46 | 290.46 | 0.23 | 0 |
| Debian | 1 | PyUNO | 212.16 | 229.38 | 229.38 | 0.18 | 0 |
| Debian | 2 | Java | 290.39 | 352.10 | 352.10 | 0.14 | 0 |
| Debian | 2 | PyUNO | 230.82 | 292.81 | 292.81 | 0.11 | 0 |
| Debian | 4 | Java | 282.88 | 498.46 | 549.69 | 109.72 | 0 |
| Debian | 4 | PyUNO | 217.88 | 234.52 | 239.67 | 89.52 | 0 |

All 168 calls finished within three seconds.

## Method and scope

The [worker implementation](../../backend/services/api/office_pool.py)
starts the installed Office executable with a private profile. The
[profile script](../../backend/services/api/picklist_writer.py) waits for
requests on a background thread. It uses an
[Office callback](https://api.libreoffice.org/docs/idl/ref/interfacecom_1_1sun_1_1star_1_1awt_1_1XCallback.html)
to do the export. Ordinary conversions can still use the Office event
thread. The test did not start a separate LibreOffice service or a TCP
listener. The Mac signature check passed. The test made no change to
the app bundle or system protections.

The host was an eight-core ARM64 Mac with 24 GiB of memory, macOS 15.6.1
and LibreOffice 26.8.4.1. The Linux tests used Debian 13.6 ARM64 and LibreOffice
26.8.3.1 in Docker Desktop on that Mac. The containers had four CPUs,
4 GiB of memory and no external network. Linux tests used direct conversions.
The browser and database measurements used the Mac. The tests used only
synthetic documents and fresh test databases. The configuration and
environment template checks passed. The PDF.js trials used Chrome
159.0.8154.113. The Linux tests did not run a browser.

The test command in the [release guide](../physical-space-release.md#verify-the-shared-office-workers)
uses the actual service pool. For the two Chrome trials, use the same
three sources. Build the Word source with the following code before
running the existing [fixture generator](../../tools/office_preview_benchmark/fixtures.py).

```python
from docx import Document

doc = Document()
for i in range(200):
    if i:
        doc.add_page_break()
    doc.add_heading(f"Document preview {i+1}", level=1)
    doc.add_paragraph("Ordinary component for PDF.js. وثق")
doc.save("sample.docx")
```

The [API runner](../../tools/run_disposable_acl_tests.py) ran 86 tests.
All passed. Two test client deprecation warnings remain. The tests covered
barcode and template changes, pool transfers, recovery, grouped physical
requests, access control, saved and staged components, PDF ranges,
spreadsheet preparation, email conversion and print access.
See the [worker tests](../../backend/services/api/tests/test_office_pool.py)
and [viewer tests](../../backend/services/api/tests/test_converted_pdf_ranges.py).

The [picklist trials](../physical-space-release.md#picklist-preview-performance)
included English and Arabic, two layouts, cancellation, one to 100 items,
and two and four simultaneous users. The default count is two processes
for preparation and completion, and two for Office. The test kept the
original limits. The alternating Java trial disabled the Python provider
in the test supervisor only. It required Java on every export. The other
trial required embedded PyUNO. Each comparison used the same document
sizes, worker counts and output checks.

## Comparison with the earlier measurements

The first digit after `mac` gives the number of Python processes. The
second gives the number of Writer workers. Compare each new run with
the [earlier run](physical-picklist-framing-2026-12-26.md) that used the
same process counts.
Host load can affect the results. These times do not isolate the effect
of the change to PyUNO.

Each row covers 20 browser previews and 84 concurrent API calls. The API
calls include 76 picklists and eight ordinary documents. Times are in
milliseconds. The last column includes both workloads.

| Run | Browser median | Browser p95 | Browser max | Browser size misses | API median | API p95 | API max | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| mac22, earlier | 969.65 | 2,168.10 | 2,590.70 | 3 | 1,068.46 | 4,617.77 | 5,473.73 | 6 |
| mac22, new | 533.60 | 936.60 | 1,018.60 | 0 | 565.11 | 1,092.58 | 1,104.07 | 0 |
| mac24, earlier | 596.75 | 960.20 | 967.70 | 0 | 501.81 | 803.52 | 910.18 | 0 |
| mac24, new | 608.25 | 812.80 | 929.20 | 0 | 537.65 | 1,214.83 | 1,284.59 | 0 |
| mac42, earlier | 552.10 | 929.10 | 983.20 | 0 | 569.65 | 1,321.50 | 1,413.08 | 0 |
| mac42, new | 648.25 | 929.80 | 973.60 | 0 | 566.13 | 1,148.18 | 1,478.66 | 0 |
| mac44, earlier | 813.40 | 3,198.50 | 3,725.80 | 4 | 626.57 | 926.41 | 1,033.25 | 2 |
| mac44, new | 571.15 | 883.20 | 907.70 | 0 | 542.33 | 781.14 | 951.95 | 0 |

### Increases in median response times

Each group has the same workload and sample count in both runs. These are
all observed increases. A small change can result from timing variation.

| Run | Group and item count | Samples | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | --- | ---: | ---: | ---: | ---: |
| mac24 | Browser, 1 | 4 | 506.75 | 509.05 | 2.30 |
| mac24 | Browser, 10 | 4 | 511.45 | 520.30 | 8.85 |
| mac24 | 2 clients, 2 | 4 | 314.63 | 328.94 | 14.31 |
| mac24 | 4 clients, 2 | 8 | 311.16 | 348.22 | 37.06 |
| mac24 | 2 clients, 10 | 4 | 285.47 | 327.52 | 42.05 |
| mac24 | 4 clients, 10 | 8 | 410.40 | 448.45 | 38.05 |
| mac24 | 2 clients, 50 | 4 | 494.42 | 534.80 | 40.38 |
| mac24 | 2 clients, 50, mixed | 2 | 474.38 | 578.54 | 104.15 |
| mac24 | 4 clients, 50 | 8 | 508.02 | 640.35 | 132.32 |
| mac24 | 4 clients, 100 | 8 | 767.75 | 790.86 | 23.11 |
| mac24 | 4 clients, 100, mixed | 6 | 787.32 | 937.09 | 149.77 |
| mac24 | 2 clients, 50, mixed, ordinary document | 2 | 598.61 | 890.52 | 291.91 |
| mac24 | 4 clients, 50, mixed, ordinary document | 2 | 522.12 | 622.74 | 100.62 |
| mac24 | 2 clients, 100, mixed, ordinary document | 2 | 499.91 | 560.06 | 60.14 |
| mac24 | 4 clients, 100, mixed, ordinary document | 2 | 632.61 | 911.57 | 278.96 |
| mac42 | Browser, 10 | 4 | 472.95 | 697.50 | 224.55 |
| mac42 | 2 clients, 1 | 4 | 271.16 | 274.72 | 3.56 |
| mac42 | 4 clients, 1 | 8 | 534.86 | 541.61 | 6.75 |
| mac42 | 2 clients, 10 | 4 | 322.24 | 368.75 | 46.50 |
| mac42 | 4 clients, 10 | 8 | 404.55 | 550.05 | 145.50 |
| mac42 | 2 clients, 100 | 4 | 732.66 | 1,056.88 | 324.23 |
| mac42 | 2 clients, 50, mixed, ordinary document | 2 | 626.93 | 747.84 | 120.90 |
| mac42 | 2 clients, 100, mixed, ordinary document | 2 | 595.81 | 627.11 | 31.30 |
| mac44 | 2 clients, 1 | 4 | 286.84 | 295.53 | 8.69 |
| mac44 | 4 clients, 2 | 8 | 331.99 | 349.32 | 17.33 |
| mac44 | 4 clients, 10 | 8 | 385.87 | 464.81 | 78.94 |
| mac44 | 2 clients, 100 | 4 | 668.78 | 719.70 | 50.91 |
| mac44 | 4 clients, 50, mixed, ordinary document | 2 | 661.76 | 676.71 | 14.95 |
| mac44 | 2 clients, 100, mixed, ordinary document | 2 | 518.33 | 538.49 | 20.15 |

## Mac renderer check

This check used two Python processes and two Writer workers. It ran twice
for each client count. Each job had 100 synthetic bilingual items.
Each export used embedded PyUNO. No export needed a retry.
The clock excludes the database, API transport and browser.

| Clients | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 564.73 | 579.35 | 579.35 |
| 2 | 4 | 550.82 | 589.62 | 589.62 |
| 4 | 8 | 676.08 | 904.84 | 904.84 |

All 14 calls finished within three seconds.

## Linux renderer checks

The API renderer ran on Debian 13.6 ARM64 in Docker Desktop on the same Mac.
It used LibreOffice 26.8.3.1.
Each container had a four-CPU limit, 4 GiB of memory, no swap allowance
and no network. It read only the renderer files, test tool, Changa font
and standard template. Each group had 100 synthetic bilingual items per
job. The test called the renderer directly. It excluded the database, API
transport and browser. The test checked each PDF after the concurrent group
finished. See the [renderer test](../../tools/check_picklist_processing.py).
Each count ran for three rounds. The sample sizes are small.

| Python | Writer | Clients | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Median wait to prepare (ms) | Median wait for Writer (ms) | Median export (ms) | Median wait to finish (ms) | Above 3 s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 2 | 1 | 3 | 326.06 | 343.92 | 343.92 | 0.09 | 0.18 | 231.68 | 0.08 | 0 |
| 2 | 2 | 2 | 6 | 324.99 | 366.20 | 366.20 | 0.08 | 0.12 | 237.37 | 0.07 | 0 |
| 2 | 2 | 4 | 12 | 448.48 | 599.28 | 599.28 | 16.68 | 96.95 | 244.64 | 0.10 | 0 |
| 2 | 4 | 1 | 3 | 292.10 | 317.40 | 317.40 | 0.08 | 0.14 | 208.06 | 0.07 | 0 |
| 2 | 4 | 2 | 6 | 349.80 | 364.79 | 364.79 | 0.08 | 0.15 | 247.64 | 0.08 | 0 |
| 2 | 4 | 4 | 12 | 396.69 | 533.56 | 533.56 | 15.22 | 0.15 | 267.89 | 3.18 | 0 |
| 4 | 2 | 1 | 3 | 292.71 | 331.31 | 331.31 | 0.11 | 0.20 | 205.46 | 0.08 | 0 |
| 4 | 2 | 2 | 6 | 326.44 | 357.13 | 357.13 | 0.07 | 0.14 | 231.25 | 0.11 | 0 |
| 4 | 2 | 4 | 12 | 466.48 | 643.48 | 643.48 | 0.11 | 115.61 | 248.05 | 0.10 | 0 |
| 4 | 4 | 1 | 3 | 353.52 | 390.41 | 390.41 | 0.10 | 0.19 | 256.41 | 0.09 | 0 |
| 4 | 4 | 2 | 6 | 343.56 | 352.99 | 352.99 | 0.10 | 0.16 | 247.36 | 0.06 | 0 |
| 4 | 4 | 4 | 12 | 429.14 | 448.97 | 448.97 | 0.15 | 0.22 | 311.90 | 0.14 | 0 |

All 84 calls used embedded PyUNO. No export needed a retry.
No sample exceeded three seconds.

## 2 Python processes and 2 Writer workers, `mac22`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 6.92 to 10.06. The median was 8.01.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. All picklists used embedded PyUNO.
No export needed a retry.
Local evidence is in `mac22/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 452.95 | 825.80 | 825.80 |
| Click to first page, 2 selected | 4 | 472.20 | 525.40 | 525.40 |
| Click to first page, 10 selected | 4 | 499.65 | 535.50 | 535.50 |
| Click to first page, 50 selected | 4 | 728.05 | 782.00 | 782.00 |
| Click to first page, 100 selected | 4 | 876.35 | 1,018.60 | 1,018.60 |
| Click to first page, all sizes | 20 | 533.60 | 936.60 | 1,018.60 |
| Preparation message | 20 | 22.50 | 31.80 | 33.10 |
| First read | 20 | 28.80 | 59.48 | 101.84 |
| Word preparation | 20 | 41.33 | 54.62 | 74.68 |
| Barcode preparation within Word preparation | 20 | 0.27 | 1.52 | 1.66 |
| Wait for preparation | 20 | 0.17 | 0.36 | 0.53 |
| Wait for completion | 20 | 0.07 | 0.23 | 0.23 |
| Wait for Writer | 20 | 0.19 | 0.54 | 0.63 |
| Writer export | 20 | 315.44 | 514.95 | 637.61 |
| Complete conversion call | 20 | 315.99 | 515.24 | 638.20 |
| Barcode insertion and verification | 20 | 11.57 | 47.30 | 59.07 |
| PDF verification | 20 | 1.96 | 34.75 | 93.35 |
| Second read | 20 | 27.04 | 72.98 | 83.88 |
| Complete API call | 20 | 446.46 | 818.88 | 874.28 |
| Browser PDF display | 20 | 58.85 | 103.10 | 199.70 |
| 50 selected, wait for preparation | 4 | 0.21 | 0.53 | 0.53 |
| 50 selected, fill | 4 | 42.66 | 45.67 | 45.67 |
| 50 selected, wait for Writer | 4 | 0.28 | 0.47 | 0.47 |
| 50 selected, export | 4 | 439.93 | 510.10 | 510.10 |
| 50 selected, wait for completion | 4 | 0.08 | 0.14 | 0.14 |
| 50 selected, PDF barcode step | 4 | 24.93 | 41.16 | 41.16 |
| 100 selected, wait for preparation | 4 | 0.18 | 0.26 | 0.26 |
| 100 selected, fill | 4 | 49.30 | 54.16 | 54.16 |
| 100 selected, wait for Writer | 4 | 0.32 | 0.46 | 0.46 |
| 100 selected, export | 4 | 488.87 | 637.61 | 637.61 |
| 100 selected, wait for completion | 4 | 0.08 | 0.19 | 0.19 |
| 100 selected, PDF barcode step | 4 | 45.54 | 59.07 | 59.07 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 299.07 | 361.70 | 361.70 |
| 2 users, 2 items | 4 | 289.47 | 299.32 | 299.32 |
| 2 users, 10 items | 4 | 358.58 | 373.48 | 373.48 |
| 2 users, 50 items | 4 | 430.25 | 445.76 | 445.76 |
| 2 users, 50 items, wait for preparation | 4 | 0.06 | 0.08 | 0.08 |
| 2 users, 50 items, preparation | 4 | 34.72 | 34.86 | 34.86 |
| 2 users, 50 items, wait for Writer | 4 | 0.16 | 0.25 | 0.25 |
| 2 users, 50 items, wait for completion | 4 | 0.06 | 0.07 | 0.07 |
| 2 users, 50 items, export | 4 | 285.59 | 300.28 | 300.28 |
| 2 users, 50 items, PDF barcode step | 4 | 27.61 | 30.64 | 30.64 |
| 2 users, 100 items | 4 | 633.64 | 654.18 | 654.18 |
| 2 users, 100 items, wait for preparation | 4 | 0.07 | 0.10 | 0.10 |
| 2 users, 100 items, preparation | 4 | 46.82 | 51.60 | 51.60 |
| 2 users, 100 items, wait for Writer | 4 | 0.11 | 0.16 | 0.16 |
| 2 users, 100 items, wait for completion | 4 | 0.07 | 0.16 | 0.16 |
| 2 users, 100 items, export | 4 | 424.36 | 440.64 | 440.64 |
| 2 users, 100 items, PDF barcode step | 4 | 59.47 | 101.19 | 101.19 |
| 2 users, 50 items, mixed | 2 | 517.86 | 588.56 | 588.56 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.08 | 0.11 | 0.11 |
| 2 users, 50 items, mixed, preparation | 2 | 43.31 | 51.46 | 51.46 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.29 | 0.46 | 0.46 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.07 | 0.07 | 0.07 |
| 2 users, 50 items, mixed, export | 2 | 340.55 | 371.02 | 371.02 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 49.77 | 74.58 | 74.58 |
| 2 users, 100 items, mixed | 2 | 704.21 | 734.77 | 734.77 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.07 | 0.07 | 0.07 |
| 2 users, 100 items, mixed, preparation | 2 | 52.88 | 61.44 | 61.44 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.24 | 0.25 | 0.25 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.15 | 0.16 | 0.16 |
| 2 users, 100 items, mixed, export | 2 | 489.88 | 499.01 | 499.01 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 60.45 | 76.99 | 76.99 |
| 4 users, 1 item | 8 | 392.00 | 820.66 | 820.66 |
| 4 users, 2 items | 8 | 376.60 | 481.23 | 481.23 |
| 4 users, 10 items | 8 | 473.32 | 617.54 | 617.54 |
| 4 users, 50 items | 8 | 695.66 | 942.70 | 942.70 |
| 4 users, 50 items, wait for preparation | 8 | 20.73 | 42.39 | 42.39 |
| 4 users, 50 items, preparation | 8 | 72.50 | 113.28 | 113.28 |
| 4 users, 50 items, wait for Writer | 8 | 131.21 | 272.40 | 272.40 |
| 4 users, 50 items, wait for completion | 8 | 0.09 | 0.17 | 0.17 |
| 4 users, 50 items, export | 8 | 328.11 | 437.87 | 437.87 |
| 4 users, 50 items, PDF barcode step | 8 | 33.33 | 78.11 | 78.11 |
| 4 users, 100 items | 8 | 925.24 | 1,097.08 | 1,097.08 |
| 4 users, 100 items, wait for preparation | 8 | 21.85 | 67.51 | 67.51 |
| 4 users, 100 items, preparation | 8 | 86.09 | 161.81 | 161.81 |
| 4 users, 100 items, wait for Writer | 8 | 190.61 | 439.23 | 439.23 |
| 4 users, 100 items, wait for completion | 8 | 0.07 | 0.22 | 0.22 |
| 4 users, 100 items, export | 8 | 453.16 | 502.39 | 502.39 |
| 4 users, 100 items, PDF barcode step | 8 | 48.25 | 85.14 | 85.14 |
| 4 users, 50 items, mixed | 6 | 795.17 | 884.58 | 884.58 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.10 | 43.68 | 43.68 |
| 4 users, 50 items, mixed, preparation | 6 | 50.86 | 85.83 | 85.83 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 314.34 | 407.85 | 407.85 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.06 | 0.11 | 0.11 |
| 4 users, 50 items, mixed, export | 6 | 301.25 | 363.65 | 363.65 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 26.44 | 57.71 | 57.71 |
| 4 users, 100 items, mixed | 6 | 1,056.10 | 1,104.07 | 1,104.07 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.84 | 70.18 | 70.18 |
| 4 users, 100 items, mixed, preparation | 6 | 67.17 | 122.07 | 122.07 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 418.46 | 453.77 | 453.77 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.06 | 0.08 | 0.08 |
| 4 users, 100 items, mixed, export | 6 | 434.28 | 453.32 | 453.32 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 42.55 | 68.42 | 68.42 |
| Ordinary document previews | 8 | 613.92 | 784.34 | 784.34 |

### Missed targets

All browser previews met the size targets. All results were within three seconds.

## 2 Python processes and 4 Writer workers, `mac24`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 8.29 to 12.98. The median was 9.67.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. All picklists used embedded PyUNO.
No export needed a retry.
Local evidence is in `mac24/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 509.05 | 754.20 | 754.20 |
| Click to first page, 2 selected | 4 | 502.65 | 812.80 | 812.80 |
| Click to first page, 10 selected | 4 | 520.30 | 600.70 | 600.70 |
| Click to first page, 50 selected | 4 | 693.05 | 929.20 | 929.20 |
| Click to first page, 100 selected | 4 | 735.65 | 801.50 | 801.50 |
| Click to first page, all sizes | 20 | 608.25 | 812.80 | 929.20 |
| Preparation message | 20 | 22.70 | 28.80 | 107.70 |
| First read | 20 | 34.14 | 54.19 | 56.95 |
| Word preparation | 20 | 43.34 | 57.89 | 59.35 |
| Barcode preparation within Word preparation | 20 | 0.31 | 1.32 | 1.37 |
| Wait for preparation | 20 | 0.20 | 0.37 | 0.56 |
| Wait for completion | 20 | 0.06 | 0.21 | 0.22 |
| Wait for Writer | 20 | 0.31 | 3.20 | 3.72 |
| Writer export | 20 | 348.54 | 481.35 | 627.76 |
| Complete conversion call | 20 | 349.06 | 481.59 | 629.70 |
| Barcode insertion and verification | 20 | 11.66 | 41.49 | 41.68 |
| PDF verification | 20 | 2.59 | 8.68 | 72.28 |
| Second read | 20 | 28.76 | 53.46 | 56.11 |
| Complete API call | 20 | 496.43 | 707.71 | 837.61 |
| Browser PDF display | 20 | 56.15 | 108.50 | 155.10 |
| 50 selected, wait for preparation | 4 | 0.23 | 0.37 | 0.37 |
| 50 selected, fill | 4 | 45.92 | 59.35 | 59.35 |
| 50 selected, wait for Writer | 4 | 0.39 | 1.74 | 1.74 |
| 50 selected, export | 4 | 424.11 | 627.76 | 627.76 |
| 50 selected, wait for completion | 4 | 0.06 | 0.21 | 0.21 |
| 50 selected, PDF barcode step | 4 | 22.34 | 32.84 | 32.84 |
| 100 selected, wait for preparation | 4 | 0.19 | 0.22 | 0.22 |
| 100 selected, fill | 4 | 44.80 | 57.89 | 57.89 |
| 100 selected, wait for Writer | 4 | 0.31 | 3.72 | 3.72 |
| 100 selected, export | 4 | 403.79 | 469.24 | 469.24 |
| 100 selected, wait for completion | 4 | 0.06 | 0.17 | 0.17 |
| 100 selected, PDF barcode step | 4 | 41.05 | 41.68 | 41.68 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 292.15 | 354.23 | 354.23 |
| 2 users, 2 items | 4 | 328.94 | 430.41 | 430.41 |
| 2 users, 10 items | 4 | 327.52 | 347.03 | 347.03 |
| 2 users, 50 items | 4 | 534.80 | 639.73 | 639.73 |
| 2 users, 50 items, wait for preparation | 4 | 0.37 | 2.06 | 2.06 |
| 2 users, 50 items, preparation | 4 | 52.42 | 63.36 | 63.36 |
| 2 users, 50 items, wait for Writer | 4 | 0.32 | 0.48 | 0.48 |
| 2 users, 50 items, wait for completion | 4 | 0.07 | 0.63 | 0.63 |
| 2 users, 50 items, export | 4 | 379.26 | 461.25 | 461.25 |
| 2 users, 50 items, PDF barcode step | 4 | 30.62 | 43.86 | 43.86 |
| 2 users, 100 items | 4 | 645.80 | 686.18 | 686.18 |
| 2 users, 100 items, wait for preparation | 4 | 0.07 | 0.16 | 0.16 |
| 2 users, 100 items, preparation | 4 | 43.45 | 50.48 | 50.48 |
| 2 users, 100 items, wait for Writer | 4 | 0.17 | 0.38 | 0.38 |
| 2 users, 100 items, wait for completion | 4 | 0.09 | 0.12 | 0.12 |
| 2 users, 100 items, export | 4 | 463.19 | 501.47 | 501.47 |
| 2 users, 100 items, PDF barcode step | 4 | 46.86 | 50.93 | 50.93 |
| 2 users, 50 items, mixed | 2 | 578.54 | 699.33 | 699.33 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.09 | 0.12 | 0.12 |
| 2 users, 50 items, mixed, preparation | 2 | 45.20 | 56.76 | 56.76 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.20 | 0.25 | 0.25 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.06 | 0.07 | 0.07 |
| 2 users, 50 items, mixed, export | 2 | 414.59 | 536.42 | 536.42 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 39.62 | 50.08 | 50.08 |
| 2 users, 100 items, mixed | 2 | 651.54 | 746.87 | 746.87 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.07 | 0.07 | 0.07 |
| 2 users, 100 items, mixed, preparation | 2 | 40.33 | 40.74 | 40.74 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.25 | 0.27 | 0.27 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.17 | 0.23 | 0.23 |
| 2 users, 100 items, mixed, export | 2 | 460.68 | 533.07 | 533.07 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 53.09 | 62.05 | 62.05 |
| 4 users, 1 item | 8 | 428.08 | 597.70 | 597.70 |
| 4 users, 2 items | 8 | 348.22 | 387.30 | 387.30 |
| 4 users, 10 items | 8 | 448.45 | 527.95 | 527.95 |
| 4 users, 50 items | 8 | 640.35 | 769.40 | 769.40 |
| 4 users, 50 items, wait for preparation | 8 | 20.45 | 44.51 | 44.51 |
| 4 users, 50 items, preparation | 8 | 71.81 | 130.51 | 130.51 |
| 4 users, 50 items, wait for Writer | 8 | 0.21 | 1.68 | 1.68 |
| 4 users, 50 items, wait for completion | 8 | 0.12 | 14.69 | 14.69 |
| 4 users, 50 items, export | 8 | 439.38 | 630.13 | 630.13 |
| 4 users, 50 items, PDF barcode step | 8 | 29.58 | 38.90 | 38.90 |
| 4 users, 100 items | 8 | 790.86 | 922.33 | 922.33 |
| 4 users, 100 items, wait for preparation | 8 | 19.39 | 49.82 | 49.82 |
| 4 users, 100 items, preparation | 8 | 68.85 | 101.04 | 101.04 |
| 4 users, 100 items, wait for Writer | 8 | 0.17 | 1.25 | 1.25 |
| 4 users, 100 items, wait for completion | 8 | 3.23 | 59.13 | 59.13 |
| 4 users, 100 items, export | 8 | 536.45 | 632.66 | 632.66 |
| 4 users, 100 items, PDF barcode step | 8 | 71.28 | 164.70 | 164.70 |
| 4 users, 50 items, mixed | 6 | 521.53 | 586.02 | 586.02 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.11 | 41.15 | 41.15 |
| 4 users, 50 items, mixed, preparation | 6 | 48.66 | 96.51 | 96.51 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 0.24 | 0.39 | 0.39 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.09 | 0.56 | 0.56 |
| 4 users, 50 items, mixed, export | 6 | 358.84 | 405.13 | 405.13 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 33.55 | 49.63 | 49.63 |
| 4 users, 100 items, mixed | 6 | 937.09 | 1,284.59 | 1,284.59 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.54 | 63.09 | 63.09 |
| 4 users, 100 items, mixed, preparation | 6 | 65.16 | 136.47 | 136.47 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 0.29 | 1.28 | 1.28 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.14 | 15.01 | 15.01 |
| 4 users, 100 items, mixed, export | 6 | 646.91 | 933.22 | 933.22 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 80.39 | 119.65 | 119.65 |
| Ordinary document previews | 8 | 591.44 | 1,240.99 | 1,240.99 |

### Missed targets

All browser previews met the size targets. All results were within three seconds.

## 4 Python processes and 2 Writer workers, `mac42`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 9.95 to 67.68. The median was 61.38.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. All picklists used embedded PyUNO.
No export needed a retry.
Local evidence is in `mac42/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 519.60 | 674.60 | 674.60 |
| Click to first page, 2 selected | 4 | 484.90 | 973.60 | 973.60 |
| Click to first page, 10 selected | 4 | 697.50 | 929.80 | 929.80 |
| Click to first page, 50 selected | 4 | 624.55 | 745.30 | 745.30 |
| Click to first page, 100 selected | 4 | 867.15 | 910.70 | 910.70 |
| Click to first page, all sizes | 20 | 648.25 | 929.80 | 973.60 |
| Preparation message | 20 | 26.50 | 40.60 | 190.90 |
| First read | 20 | 31.14 | 61.89 | 62.93 |
| Word preparation | 20 | 43.26 | 71.49 | 82.33 |
| Barcode preparation within Word preparation | 20 | 0.39 | 1.67 | 2.39 |
| Wait for preparation | 20 | 0.21 | 0.32 | 1.10 |
| Wait for completion | 20 | 0.11 | 0.28 | 0.33 |
| Wait for Writer | 20 | 0.29 | 5.10 | 16.50 |
| Writer export | 20 | 327.02 | 523.23 | 625.65 |
| Complete conversion call | 20 | 327.84 | 540.05 | 630.97 |
| Barcode insertion and verification | 20 | 14.41 | 58.03 | 82.87 |
| PDF verification | 20 | 3.29 | 11.14 | 84.54 |
| Second read | 20 | 29.87 | 64.28 | 66.64 |
| Complete API call | 20 | 520.70 | 774.84 | 820.72 |
| Browser PDF display | 20 | 61.55 | 112.10 | 165.70 |
| 50 selected, wait for preparation | 4 | 0.25 | 0.27 | 0.27 |
| 50 selected, fill | 4 | 40.34 | 48.39 | 48.39 |
| 50 selected, wait for Writer | 4 | 0.39 | 1.28 | 1.28 |
| 50 selected, export | 4 | 334.58 | 421.10 | 421.10 |
| 50 selected, wait for completion | 4 | 0.14 | 0.28 | 0.28 |
| 50 selected, PDF barcode step | 4 | 30.16 | 82.87 | 82.87 |
| 100 selected, wait for preparation | 4 | 0.17 | 0.30 | 0.30 |
| 100 selected, fill | 4 | 54.19 | 82.33 | 82.33 |
| 100 selected, wait for Writer | 4 | 0.63 | 1.57 | 1.57 |
| 100 selected, export | 4 | 462.47 | 507.95 | 507.95 |
| 100 selected, wait for completion | 4 | 0.17 | 0.26 | 0.26 |
| 100 selected, PDF barcode step | 4 | 53.38 | 58.03 | 58.03 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 274.72 | 280.18 | 280.18 |
| 2 users, 2 items | 4 | 266.05 | 276.44 | 276.44 |
| 2 users, 10 items | 4 | 368.75 | 450.92 | 450.92 |
| 2 users, 50 items | 4 | 456.52 | 513.67 | 513.67 |
| 2 users, 50 items, wait for preparation | 4 | 0.07 | 0.15 | 0.15 |
| 2 users, 50 items, preparation | 4 | 34.89 | 36.26 | 36.26 |
| 2 users, 50 items, wait for Writer | 4 | 0.14 | 0.34 | 0.34 |
| 2 users, 50 items, wait for completion | 4 | 0.09 | 0.68 | 0.68 |
| 2 users, 50 items, export | 4 | 335.37 | 393.07 | 393.07 |
| 2 users, 50 items, PDF barcode step | 4 | 26.54 | 30.86 | 30.86 |
| 2 users, 100 items | 4 | 1,056.88 | 1,478.66 | 1,478.66 |
| 2 users, 100 items, wait for preparation | 4 | 0.14 | 0.43 | 0.43 |
| 2 users, 100 items, preparation | 4 | 56.18 | 69.82 | 69.82 |
| 2 users, 100 items, wait for Writer | 4 | 0.11 | 0.13 | 0.13 |
| 2 users, 100 items, wait for completion | 4 | 0.13 | 0.19 | 0.19 |
| 2 users, 100 items, export | 4 | 840.89 | 1,265.81 | 1,265.81 |
| 2 users, 100 items, PDF barcode step | 4 | 46.78 | 55.31 | 55.31 |
| 2 users, 50 items, mixed | 2 | 488.61 | 534.13 | 534.13 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.06 | 0.07 | 0.07 |
| 2 users, 50 items, mixed, preparation | 2 | 53.64 | 73.31 | 73.31 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.46 | 0.68 | 0.68 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.06 | 0.06 | 0.06 |
| 2 users, 50 items, mixed, export | 2 | 341.26 | 371.82 | 371.82 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 35.68 | 36.04 | 36.04 |
| 2 users, 100 items, mixed | 2 | 669.64 | 691.68 | 691.68 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.12 | 0.13 | 0.13 |
| 2 users, 100 items, mixed, preparation | 2 | 53.70 | 61.08 | 61.08 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.37 | 0.51 | 0.51 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.07 | 0.07 | 0.07 |
| 2 users, 100 items, mixed, export | 2 | 453.14 | 457.24 | 457.24 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 46.20 | 46.31 | 46.31 |
| 4 users, 1 item | 8 | 541.61 | 908.05 | 908.05 |
| 4 users, 2 items | 8 | 383.56 | 515.67 | 515.67 |
| 4 users, 10 items | 8 | 550.05 | 655.32 | 655.32 |
| 4 users, 50 items | 8 | 632.57 | 1,022.23 | 1,022.23 |
| 4 users, 50 items, wait for preparation | 8 | 0.15 | 0.27 | 0.27 |
| 4 users, 50 items, preparation | 8 | 50.53 | 66.59 | 66.59 |
| 4 users, 50 items, wait for Writer | 8 | 132.13 | 344.87 | 344.87 |
| 4 users, 50 items, wait for completion | 8 | 0.07 | 0.09 | 0.09 |
| 4 users, 50 items, export | 8 | 318.04 | 462.91 | 462.91 |
| 4 users, 50 items, PDF barcode step | 8 | 32.67 | 54.58 | 54.58 |
| 4 users, 100 items | 8 | 913.83 | 1,148.18 | 1,148.18 |
| 4 users, 100 items, wait for preparation | 8 | 0.13 | 0.47 | 0.47 |
| 4 users, 100 items, preparation | 8 | 59.69 | 90.32 | 90.32 |
| 4 users, 100 items, wait for Writer | 8 | 218.40 | 474.64 | 474.64 |
| 4 users, 100 items, wait for completion | 8 | 0.09 | 0.13 | 0.13 |
| 4 users, 100 items, export | 8 | 438.50 | 499.09 | 499.09 |
| 4 users, 100 items, PDF barcode step | 8 | 55.28 | 68.96 | 68.96 |
| 4 users, 50 items, mixed | 6 | 760.11 | 913.67 | 913.67 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.10 | 0.17 | 0.17 |
| 4 users, 50 items, mixed, preparation | 6 | 42.97 | 47.15 | 47.15 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 307.44 | 453.31 | 453.31 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.08 | 0.16 | 0.16 |
| 4 users, 50 items, mixed, export | 6 | 308.60 | 324.21 | 324.21 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 23.32 | 29.82 | 29.82 |
| 4 users, 100 items, mixed | 6 | 963.85 | 1,159.02 | 1,159.02 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.08 | 0.26 | 0.26 |
| 4 users, 100 items, mixed, preparation | 6 | 56.27 | 65.18 | 65.18 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 391.93 | 424.73 | 424.73 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.07 | 0.22 | 0.22 |
| 4 users, 100 items, mixed, export | 6 | 395.01 | 492.13 | 492.13 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 45.84 | 105.73 | 105.73 |
| Ordinary document previews | 8 | 571.89 | 1,019.68 | 1,019.68 |

### Missed targets

All browser previews met the size targets. All results were within three seconds.

## 4 Python processes and 4 Writer workers, `mac44`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 6.56 to 9.36. The median was 7.22.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. All picklists used embedded PyUNO.
No export needed a retry.
Local evidence is in `mac44/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 480.65 | 610.10 | 610.10 |
| Click to first page, 2 selected | 4 | 489.45 | 588.60 | 588.60 |
| Click to first page, 10 selected | 4 | 517.80 | 553.70 | 553.70 |
| Click to first page, 50 selected | 4 | 670.30 | 907.70 | 907.70 |
| Click to first page, 100 selected | 4 | 793.45 | 883.20 | 883.20 |
| Click to first page, all sizes | 20 | 571.15 | 883.20 | 907.70 |
| Preparation message | 20 | 24.50 | 33.00 | 74.60 |
| First read | 20 | 26.19 | 55.86 | 59.20 |
| Word preparation | 20 | 45.11 | 60.08 | 69.84 |
| Barcode preparation within Word preparation | 20 | 0.40 | 1.66 | 1.99 |
| Wait for preparation | 20 | 0.11 | 0.39 | 0.89 |
| Wait for completion | 20 | 0.09 | 0.22 | 0.33 |
| Wait for Writer | 20 | 0.24 | 0.59 | 0.70 |
| Writer export | 20 | 326.04 | 530.09 | 661.07 |
| Complete conversion call | 20 | 326.31 | 530.65 | 661.30 |
| Barcode insertion and verification | 20 | 13.00 | 48.72 | 73.96 |
| PDF verification | 20 | 2.72 | 10.19 | 83.45 |
| Second read | 20 | 26.70 | 60.95 | 62.43 |
| Complete API call | 20 | 456.85 | 783.83 | 816.48 |
| Browser PDF display | 20 | 56.15 | 70.30 | 148.50 |
| 50 selected, wait for preparation | 4 | 0.11 | 0.24 | 0.24 |
| 50 selected, fill | 4 | 46.42 | 60.08 | 60.08 |
| 50 selected, wait for Writer | 4 | 0.21 | 0.24 | 0.24 |
| 50 selected, export | 4 | 394.32 | 661.07 | 661.07 |
| 50 selected, wait for completion | 4 | 0.16 | 0.18 | 0.18 |
| 50 selected, PDF barcode step | 4 | 22.69 | 26.54 | 26.54 |
| 100 selected, wait for preparation | 4 | 0.29 | 0.89 | 0.89 |
| 100 selected, fill | 4 | 54.63 | 69.84 | 69.84 |
| 100 selected, wait for Writer | 4 | 0.38 | 0.59 | 0.59 |
| 100 selected, export | 4 | 469.81 | 530.09 | 530.09 |
| 100 selected, wait for completion | 4 | 0.12 | 0.19 | 0.19 |
| 100 selected, PDF barcode step | 4 | 45.20 | 73.96 | 73.96 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 295.53 | 327.45 | 327.45 |
| 2 users, 2 items | 4 | 241.34 | 257.25 | 257.25 |
| 2 users, 10 items | 4 | 307.44 | 345.95 | 345.95 |
| 2 users, 50 items | 4 | 463.88 | 544.84 | 544.84 |
| 2 users, 50 items, wait for preparation | 4 | 0.06 | 0.10 | 0.10 |
| 2 users, 50 items, preparation | 4 | 38.05 | 43.84 | 43.84 |
| 2 users, 50 items, wait for Writer | 4 | 0.22 | 0.32 | 0.32 |
| 2 users, 50 items, wait for completion | 4 | 0.06 | 0.07 | 0.07 |
| 2 users, 50 items, export | 4 | 320.38 | 389.44 | 389.44 |
| 2 users, 50 items, PDF barcode step | 4 | 23.71 | 26.23 | 26.23 |
| 2 users, 100 items | 4 | 719.70 | 745.89 | 745.89 |
| 2 users, 100 items, wait for preparation | 4 | 0.07 | 0.15 | 0.15 |
| 2 users, 100 items, preparation | 4 | 45.62 | 46.60 | 46.60 |
| 2 users, 100 items, wait for Writer | 4 | 0.23 | 0.33 | 0.33 |
| 2 users, 100 items, wait for completion | 4 | 0.11 | 0.15 | 0.15 |
| 2 users, 100 items, export | 4 | 483.38 | 528.94 | 528.94 |
| 2 users, 100 items, PDF barcode step | 4 | 58.75 | 100.49 | 100.49 |
| 2 users, 50 items, mixed | 2 | 481.19 | 515.59 | 515.59 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.11 | 0.13 | 0.13 |
| 2 users, 50 items, mixed, preparation | 2 | 45.02 | 53.02 | 53.02 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.49 | 0.87 | 0.87 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.08 | 0.10 | 0.10 |
| 2 users, 50 items, mixed, export | 2 | 333.69 | 348.54 | 348.54 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 28.12 | 31.52 | 31.52 |
| 2 users, 100 items, mixed | 2 | 679.78 | 690.36 | 690.36 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.39 | 0.70 | 0.70 |
| 2 users, 100 items, mixed, preparation | 2 | 47.47 | 48.08 | 48.08 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.49 | 0.57 | 0.57 |
| 2 users, 100 items, mixed, wait for completion | 2 | 1.55 | 2.93 | 2.93 |
| 2 users, 100 items, mixed, export | 2 | 478.30 | 479.96 | 479.96 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 51.44 | 60.99 | 60.99 |
| 4 users, 1 item | 8 | 517.85 | 698.51 | 698.51 |
| 4 users, 2 items | 8 | 349.32 | 399.51 | 399.51 |
| 4 users, 10 items | 8 | 464.81 | 588.44 | 588.44 |
| 4 users, 50 items | 8 | 700.40 | 951.95 | 951.95 |
| 4 users, 50 items, wait for preparation | 8 | 0.15 | 0.36 | 0.36 |
| 4 users, 50 items, preparation | 8 | 65.47 | 80.46 | 80.46 |
| 4 users, 50 items, wait for Writer | 8 | 0.22 | 1.52 | 1.52 |
| 4 users, 50 items, wait for completion | 8 | 0.10 | 0.18 | 0.18 |
| 4 users, 50 items, export | 8 | 495.52 | 759.83 | 759.83 |
| 4 users, 50 items, PDF barcode step | 8 | 29.84 | 64.06 | 64.06 |
| 4 users, 100 items | 8 | 728.76 | 765.24 | 765.24 |
| 4 users, 100 items, wait for preparation | 8 | 0.10 | 0.30 | 0.30 |
| 4 users, 100 items, preparation | 8 | 58.42 | 73.21 | 73.21 |
| 4 users, 100 items, wait for Writer | 8 | 0.27 | 2.41 | 2.41 |
| 4 users, 100 items, wait for completion | 8 | 0.09 | 0.16 | 0.16 |
| 4 users, 100 items, export | 8 | 489.30 | 560.43 | 560.43 |
| 4 users, 100 items, PDF barcode step | 8 | 48.27 | 65.20 | 65.20 |
| 4 users, 50 items, mixed | 6 | 513.82 | 573.82 | 573.82 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.10 | 0.51 | 0.51 |
| 4 users, 50 items, mixed, preparation | 6 | 48.48 | 64.81 | 64.81 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 0.38 | 0.94 | 0.94 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.09 | 0.15 | 0.15 |
| 4 users, 50 items, mixed, export | 6 | 358.23 | 413.08 | 413.08 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 32.46 | 36.06 | 36.06 |
| 4 users, 100 items, mixed | 6 | 695.51 | 780.53 | 780.53 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.11 | 0.22 | 0.22 |
| 4 users, 100 items, mixed, preparation | 6 | 43.75 | 45.74 | 45.74 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 0.26 | 0.49 | 0.49 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.07 | 0.10 | 0.10 |
| 4 users, 100 items, mixed, export | 6 | 491.10 | 563.20 | 563.20 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 51.25 | 55.63 | 55.63 |
| Ordinary document previews | 8 | 601.00 | 781.14 | 781.14 |

### Missed targets

All browser previews met the size targets. All results were within three seconds.

## Large Site

The first comparison selected the preceding report as the reference.
The check rejected that reference because it contained seven regressions.
The original `spaces/summary.json` retains that failure. The first table
uses the same raw samples with the last eligible baseline. The
[benchmark functions](../../tools/check_space_performance.py) validated
the profile and compared all groups. See
`spaces/comparison-with-eligible-baseline.json`. The second run used
that eligible baseline from the start. Both checks kept the original
thresholds. A regression is an increase of at least 50 ms and at least
30% in a group median. The tables show all flagged increases.

The [advance booking check](../../tools/physical_extension_performance.py)
requests the 100 items in groups of five. It checks the review selection,
order and availability. It does not request a PDF conversion. The reader
median increased from 81.92 ms to 1,022.85 ms in the first run and
1,021.06 ms in the repeat. Both runs failed this comparison. No sample
exceeded three seconds. The cause of this list regression remains open.

| Advance booking pages | Requests | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Eligible baseline | 60 | 81.92 | 1,714.96 | 1,947.30 |
| Preceding run | 60 | 93.58 | 1,749.82 | 2,691.36 |
| First run | 60 | 1,022.85 | 1,048.77 | 1,113.85 |
| Repeat | 60 | 1,021.06 | 1,083.20 | 1,217.22 |

### Space run in `spaces`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with 8 logical CPUs.
The database used PostgreSQL 18.4. LLVM JIT was unavailable.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
The separate browser fixture had 78,524 spaces and 76,800 slots.
Chrome 159.0.8154.113 ran alone. The one-minute API host load ranged from
16.04 to 40.99 with a median of 22.08.
The runner removed all three databases.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 4,461 | 19.13 | 46.20 | 1,113.85 |
| Browser tab changes | 54 | 64.00 | 94.00 | 110.00 |
| API/denied/physical requests picklist pages | 3 | 42.15 | 53.03 | 53.03 |
| API/reader/physical requests picklist absent | 3 | 50.18 | 92.62 | 92.62 |
| API/reader/physical requests picklist number | 3 | 50.34 | 62.06 | 62.06 |
| API/reader/physical requests picklist pages | 30 | 43.62 | 74.26 | 74.47 |

No sample exceeded three seconds.

The comparison used the previous run in `.runtime/picklist-processing-20261226/spaces/summary.json`.
The comparison failed. Keep the following increases.

| Operation | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | ---: | ---: | ---: |
| API/reader/physical requests advance pages | 81.92 | 1,022.85 | 940.93 |

### Space run in `spaces-repeat`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with 8 logical CPUs.
The database used PostgreSQL 18.4. LLVM JIT was unavailable.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
The separate browser fixture had 78,524 spaces and 76,800 slots.
Chrome 159.0.8154.113 ran alone. The one-minute API host load ranged from
3.92 to 9.94 with a median of 6.76.
The runner removed all three databases.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 4,461 | 18.85 | 41.84 | 1,217.22 |
| Browser tab changes | 54 | 68.00 | 94.00 | 105.00 |
| API/denied/physical requests picklist pages | 3 | 19.27 | 21.42 | 21.42 |
| API/reader/physical requests picklist absent | 3 | 27.53 | 29.30 | 29.30 |
| API/reader/physical requests picklist number | 3 | 33.17 | 38.02 | 38.02 |
| API/reader/physical requests picklist pages | 30 | 35.47 | 46.00 | 47.21 |

No sample exceeded three seconds.

The comparison used the previous run in `.runtime/picklist-processing-20261226/spaces/summary.json`.
The comparison failed. Keep the following increases.

| Operation | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | ---: | ---: | ---: |
| API/reader/physical requests advance pages | 81.92 | 1,021.06 | 939.14 |

## General search

The first run overlapped with setup and a short recovery trial.
Keep these results separate from the repeat on the same host without other tests.
Each test used a separate disposable database. Neither test ran during
browser measurements. The results below include every sample above
three seconds. No search code changed.

### Search run in `general`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
7.58 to 34.52. The median was 9.68. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 49.05 | 930.00 | 2,458.50 |
| Tab results | 684 | 111.90 | 730.00 | 10,124.50 |
| Audit history | 42 | 85.84 | 178.30 | 266.49 |
| Global Search page | 18 | 648.70 | 3,918.80 | 3,918.80 |
| Child aggregations | 339 | 127.10 | 215.90 | 686.50 |
| Contained records | 273 | 101.10 | 188.10 | 466.10 |
| Activity | 18 | 13.88 | 76.09 | 76.09 |
| All search samples | 1,566 | 108.20 | 558.10 | 10,124.50 |

The timing check failed. The following 7 samples exceeded three seconds.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| denied-tab-cache-results | records | broad_content | 1 | 1 | 3,336.90 |
| denied-tab-cache-results | records | broad_content | 1 | 3 | 3,197.30 |
| denied-tab-cache-results | records | location_null | 1 | 2 | 4,287.90 |
| denied-tab-cache-results | records | location_null | 1 | 3 | 10,124.50 |
| reader-global-ui-page | — | global_ui_first (limit 10) | 1 | 1 | 3,918.80 |
| reader-global-ui-page | — | global_ui_first (limit 10) | 1 | 3 | 3,366.90 |
| reader-global-ui-page | — | global_ui_first (limit 25) | 1 | 3 | 3,181.50 |

The runner removed the disposable database. The local test directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.

### Search run in `general-repeat`

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
4.57 to 8.06. The median was 5.92. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 46.50 | 479.00 | 2,240.70 |
| Tab results | 684 | 109.20 | 506.40 | 1,862.00 |
| Audit history | 42 | 59.99 | 80.17 | 114.08 |
| Global Search page | 18 | 385.05 | 2,127.10 | 2,127.10 |
| Child aggregations | 339 | 114.60 | 147.10 | 243.90 |
| Contained records | 273 | 87.30 | 142.20 | 225.60 |
| Activity | 18 | 9.89 | 83.53 | 83.53 |
| All search samples | 1,566 | 99.90 | 364.10 | 2,240.70 |

The runner removed the disposable database. The local test directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.
