# Office previews in PDF.js, 27 December 2026

## Conversion rules

Use the [same settings](../../specs/optimize-preview-rendering.md#deployment-amendment--warm-libreoffice-workers)
on macOS and Linux. Keep two LibreOffice processes per API launcher.
Use embedded PyUNO for Word DOCX, Excel XLSX and PowerPoint PPTX previews.
Use the command converter if a worker cannot start the embedded provider.
The [earlier comparison](office-preview-bindings-2026-12-27.md) records
the results before this change. The approved rule for Linux supersedes
the platform recommendation in that report.

## Final application results

All three formats used embedded PyUNO. Neither a retry nor a fallback
occurred in the [36 final opens](office-preview-deployment-2026-12-27-final.csv).
The test used the application method selection with two workers.
Each cell gives the median and maximum in seconds for three rounds.
The nearest-rank p95 equals the maximum. The last column gives the
time from the first click until all three first pages were ready.

| Host | Users | Word | Excel | PowerPoint | All ready |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS | 1 | 0.445 / 0.761 | 1.282 / 1.456 | 3.051 / 3.308 | — |
| macOS | 3 | 0.700 / 0.919 | 3.020 / 3.131 | 4.571 / 4.870 | 4.572 / 4.870 |
| Linux | 1 | 0.604 / 0.934 | 1.683 / 2.130 | 3.361 / 4.798 | — |
| Linux | 3 | 1.323 / 1.334 | 2.727 / 2.812 | 4.324 / 4.676 | 4.324 / 4.676 |

Thirteen opens exceeded three seconds. The file lists each one.
On macOS five PowerPoint opens and two concurrent Excel opens exceeded
three seconds. On Linux all six PowerPoint opens exceeded three seconds.
The final test includes the first open and ran separately from the
paired comparison. Use the paired comparison to compare methods.
Do not infer a speed difference from separate application runs.

All 408 browser opens across eight trials passed output checks. The
three source hashes matched. For each host and file, page counts, text,
text positions, page dimensions and rotation matched on every page.
The first and last pages had identical pixels across methods on each
host. The test did not compare pixels on intermediate pages. Each runner
removed its own database, closed the Office workers and removed their profiles.

## Test conditions

The test opened three synthetic files from the Wathiq record screen.
The single-user test opened each file separately. The concurrent test
used three accounts and three browsers. Each account opened a different
file in each round. Each click required a fresh conversion.
The timer started at the click and stopped after PDF.js rendered page one.
It included file preparation, queue time, conversion, transfer and rendering.

One Apple M2 Mac had eight CPU cores and 24 GiB of RAM. Only one
test suite ran at a time. Normal background activity continued.
The Debian test ran in Docker Desktop on that Mac. These results do
not predict the speed of a dedicated Linux server.

| System | Browser | LibreOffice | Conditions |
| --- | --- | --- | --- |
| macOS 15.6.1 ARM64 | Chrome 159.0.8154.113 | 26.8.4.1 | Python 3.11.9 |
| Debian 13.6 ARM64 | Chromium 156.0.8078.159 | 26.8.3.1 | Python 3.13.5, four CPU quota, 6 GiB RAM, 1 GiB shared memory |

Linux shared that quota across the database, service, browsers and Office.
The files were a 200-page Arabic and English DOCX, a 40-sheet XLSX with
formulas and charts and a 60-slide PPTX. The [earlier test](office-preview-bindings-2026-12-27.md#test-conditions)
used the same files. See the [reproduction steps](../physical-space-release.md#verify-the-shared-office-workers).

## Paired method comparison

Each host ran a two-worker trial and a three-worker trial.
The [336 opens](office-preview-deployment-2026-12-27.csv) include 48 warm-ups.
The trial alternated the methods on the same warm processes.
Both methods used the standard workbook preparation.
The trial selected the Impress filter in the test worker. The final
application puts that same filter in the shared worker. Only the test
runner can force the command method on a healthy embedded slot.

All 48 measured concurrent batches had overlapping browser operations.
All available Office workers exported documents at the same time in
each batch. The largest click separation was 18.3 ms.
No conversion needed a retry. The CSV marks every first page above
three seconds. Round zero identifies the warm-up.

| Host | Workers | Command over 3 s out of 36 | PyUNO over 3 s out of 36 | Warm-ups over 3 s out of 12 |
| --- | ---: | ---: | ---: | ---: |
| macOS | 2 | 17 | 8 | 5 |
| Linux | 2 | 10 | 15 | 4 |
| macOS | 3 | 16 | 9 | 3 |
| Linux | 3 | 17 | 19 | 4 |

On macOS the embedded method had a shorter median for every case.
With two workers on Linux, Word improved in both cases. Excel improved
slightly for one user. With three users, the Excel median increased by
26.5%. Its median queue time decreased from 304 to 257 ms, but the
Office step increased from 2,063 to 2,725 ms. The PowerPoint median
increased by 7.8% for one user and 12.3% for three.

With three workers on Linux, single-user medians decreased. Concurrent
medians increased for Word (55.5%), Excel (14.4%) and PowerPoint (2.2%).
The slowest PowerPoint open took 23.991 seconds. It waited 0.92 ms in
the queue and spent 22.172 seconds in Office. The container reached its
CPU limit in 177 of 229 periods around that batch. This indicates CPU
contention. The counters do not separate the effect of each method from
other changes in load. Keep the two-worker default.

## Earlier application test with PowerPoint on the command converter

This test preceded approval to switch PowerPoint. Word and Excel used
embedded PyUNO. PowerPoint still used the command converter.
Each cell gives the median and maximum in seconds for three rounds.
The nearest-rank p95 equals the maximum. This test includes the first open.
The last column gives the time until all three first pages were ready.

| Host | Users | Word | Excel | PowerPoint | All ready |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS | 1 | 0.482 / 1.051 | 1.300 / 2.064 | 4.810 / 4.836 | — |
| macOS | 3 | 0.696 / 1.417 | 2.404 / 3.368 | 4.741 / 5.489 | 4.741 / 5.490 |
| Linux | 1 | 0.679 / 0.917 | 1.947 / 2.448 | 4.835 / 5.760 | — |
| Linux | 3 | 1.750 / 2.001 | 3.673 / 4.448 | 7.372 / 8.687 | 7.372 / 8.687 |

All 36 opens passed the output and routing checks. The [service timings](office-preview-deployment-2026-12-27-service.csv)
show all 16 opens above three seconds. These include every PowerPoint
open, one concurrent Excel open on macOS and three on Linux.
Neither host retried a conversion. Both workers on each host started
with PyUNO. On Linux the API virtual environment came first on the
launch path. The Office child processes excluded it. This tests the
startup condition that failed in the earlier comparison.

## PowerPoint investigation

The slowest Linux open in the earlier application test took 8.687 seconds. It spent 1.31 ms
in the queue and 7.881 seconds in Office. The Linux container reached
its CPU limit in 39 of 90 quota periods around that batch. These
counters include the database, API, WebUI and browsers. They do not
identify the CPU use of one process.

The [Impress test](../../tools/office_preview_benchmark/profile_impress.py)
timed the Office calls directly. It used the embedded
Impress filter to separate import, PDF export and close. The control
kept the 60 slide titles and removed the 60 tables. Each original
table had 13 rows and four columns. This test measures the cost of
the tables and their contents together. It does not isolate one layout operation.
The application always received the full presentation.

Each value is a separate median in milliseconds for four measured exports.
The [raw measurements](office-preview-deployment-2026-12-27-impress.csv)
include one warm-up per case as repeat zero. A limit of zero in the
file means the default. The host name Darwin indicates macOS.

| Host | Deck | Thread setting | Open | Export | Close | Total | p95 / max total |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| macOS | Original | Default | 3,473 | 309 | 89 | 3,895 | 3,920 |
| macOS | Original | 2 | 3,327 | 347 | 91 | 3,768 | 3,924 |
| macOS | Titles only | Default | 229 | 53 | 5 | 281 | 320 |
| macOS | Titles only | 2 | 231 | 69 | 5 | 309 | 340 |
| Linux | Original | Default | 2,421 | 205 | 92 | 2,806 | 3,086 |
| Linux | Original | 2 | 2,465 | 226 | 129 | 2,901 | 3,018 |
| Linux | Titles only | Default | 191 | 18 | 5 | 216 | 258 |
| Linux | Titles only | 2 | 182 | 16 | 4 | 206 | 214 |

At the default setting, import took a median 89.7% of elapsed time
on macOS and 89.2% on Linux. Import CPU time was close to elapsed time.
The full deck took about 13 times as long as the control on both hosts.
All exports had 60 pages. For each host and deck, the PDF page content
streams matched across settings and rounds.

The test set `MAX_CONCURRENCY=2` only in a separate Office test process.
[LibreOffice's thread pool](https://github.com/LibreOffice/core/blob/master/comphelper/source/misc/threadpool.cxx)
reads this setting. It does not limit every thread in the process.
The median decreased by 3.3% on macOS and increased by 3.4% on Linux.
Keep the default. The measurements do not support a common change.

### Next performance test

Test a set of table, chart, image and text presentations on the target
server. Compare supported Office builds with the same fonts and files.
Check page appearance before accepting an import speed improvement.
Changing PDF compression affects only a small part of this deck's cost.
Do not remove tables or lower image quality.

For frequently opened files, evaluate the [deferred rendition proposal](../../specs/optimize-preview-rendering.md#deferred-proposal--pre-generate-shared-pdf-renditions-on-save).
The test deck is only 106,098 bytes. Include measured import cost in
that evaluation. A size threshold alone can miss slow presentations.
This proposal needs separate approval. The current change preserves
access checks and the viewer's existing rendition lifetime.

## Shared worker regression checks

The first API run passed 80 tests. After the PowerPoint change, the
focused run repeated 34 of those tests. All passed. The test client
reported two dependency deprecation warnings in each run.
The runners removed both disposable databases.

The [worker check](../../tools/check_office_stability.py) verified three
simultaneous batches per host. Each batch included all three files and
a 100-item picklist. With the provider and Java disabled in the test,
the real command converter produced the same page count, dimensions,
rotation and text as the control for all three files. The test interrupted
a picklist and a DOCX preview. Each succeeded after one retry on a new
worker. Both hosts passed idle replacement, timeout, caller disconnect
and profile removal checks.

Two clients then shared one Office process on each host for 90 seconds.
One client opened DOCX, CSV, HTML, plain text and RTF files. The other
requested picklists with 1, 2, 10, 50 and 100 items. Each process kept
its original identifier. The short run checks repeated use. It does
not establish long-term memory stability.

| Host | Ordinary conversions | Picklists | Verified barcodes | Start / end resident memory in KiB |
| --- | ---: | ---: | ---: | ---: |
| macOS | 85 | 85 | 2,771 | 210,688 / 204,672 |
| Linux | 233 | 233 | 7,511 | 245,036 / 280,204 |

The separate [picklist timings](office-preview-deployment-2026-12-27-picklists.csv)
cover three rounds per group. Each render used 100 items, two Office workers
and two preparation processes. The test checked each PDF and all barcodes.
Every render completed within three seconds. These times exclude the API
and browser. All times are in milliseconds.

| Host | Users | Samples | Median | p95 / max |
| --- | ---: | ---: | ---: | ---: |
| macOS | 1 | 3 | 798.81 | 824.02 |
| macOS | 2 | 6 | 648.56 | 819.39 |
| macOS | 4 | 12 | 806.45 | 1,142.95 |
| Linux | 1 | 3 | 396.87 | 404.06 |
| Linux | 2 | 6 | 552.36 | 663.99 |
| Linux | 4 | 12 | 695.83 | 1,114.00 |

## Physical space performance

The [space benchmark](../../tools/check_space_performance.py) failed the
three-second API check. The two browser runs passed. All three disposable
databases were removed. The browser fixture had 78,524 spaces and 76,800 slots.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
One client used the representative profile with three repetitions on the
Mac. PostgreSQL 18.4 had no LLVM JIT. Chrome 159.0.8154.113 ran without
another test suite. The one-minute host load ranged from 8.17 to 38.69
on eight cores. The load affects the comparison. This test cannot attribute
the increases to a code change.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Space API | 4,461 | 21.46 | 86.78 | 6,128.28 |
| Advance booking pages, reader | 60 | 233.34 | 3,407.74 | 6,128.28 |
| Browser tab completion | 54 | 79 | 169 | 412 |

All 17 samples above three seconds came from [advance booking](../../tools/physical_extension_performance.py).
This check reads five items per page from a selection of 100.
It does not convert files. The earlier [worker test](physical-picklist-embedded-2026-12-26.md)
also recorded a regression in that operation. No search changes were made.

The default reference used Chrome 159.0.8154.108. The benchmark rejected
that version difference. The original report remains in
`.runtime/office-deployed-20261227/spaces/summary.json`.
The separate `comparison-with-eligible-baseline.json` uses the same
samples and the passing reference in
`.runtime/picklist-processing-20261226/spaces/summary.json`.
The benchmark verified the profile, then compared group medians.
The tables give all increases of at least 50 ms and 30%, and each
sample above three seconds. All values are in milliseconds.

| Operation | Reference median | Current median | Increase |
| --- | ---: | ---: | ---: |
| API/denied/physical requests receive pages | 17.31 | 72.15 | 54.84 |
| API/reader/physical requests acknowledge selection | 45.75 | 138.08 | 92.33 |
| API/reader/physical requests advance pages | 81.92 | 233.34 | 151.42 |
| API/reader/physical requests extension group | 23.37 | 85.84 | 62.47 |
| API/reader/physical requests handover number | 25.95 | 108.29 | 82.34 |
| API/reader/physical requests non_receipt selection | 53.87 | 129.55 | 75.68 |
| API/reader/physical requests receive selection | 61.11 | 117.70 | 56.59 |
| API/reader/physical requests resend_ack selection | 53.13 | 144.01 | 90.88 |
| API/reader/physical requests reshelve selection | 58.71 | 119.36 | 60.65 |
| API/reader/physical requests reshelve summary | 43.62 | 165.52 | 121.90 |

Only values above three seconds appear below. Page and repeat numbers start at zero.

| Advance booking page | Repeat 0 | Repeat 1 | Repeat 2 |
| --- | ---: | ---: | ---: |
| 1 | — | 3290.61 | — |
| 2 | — | 3293.08 | 3858.26 |
| 3 | 6128.28 | 4239.70 | 3145.94 |
| 4 | 3024.04 | 3343.77 | — |
| 5 | 3000.58 | — | — |
| 6 | 3038.21 | 3407.74 | 3022.16 |
| 7 | — | 3114.16 | 3008.26 |
| 8 | 3081.71 | — | — |
| 9 | 3137.39 | 3352.97 | — |

## Time to the first page

Each row has six measured opens per method. All times are in milliseconds.
With six observations the nearest-rank p95 equals the maximum.
The last column counts the rounds in which PyUNO was faster.

| System and trial | Workers | Users | File | Command median | p95 / max | PyUNO median | p95 / max | Median change | Faster rounds |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Linux 1 | 2 | 1 | DOCX | 452.0 | 523.0 | 427.0 | 463.0 | -5.5% | 5 |
| Linux 1 | 2 | 1 | XLSX | 1,303.0 | 1,372.0 | 1,279.0 | 1,662.0 | -1.8% | 3 |
| Linux 1 | 2 | 1 | PPTX | 2,864.5 | 3,049.0 | 3,087.5 | 3,345.0 | +7.8% | 0 |
| Linux 1 | 2 | 3 | DOCX | 1,246.5 | 2,047.0 | 1,196.5 | 2,570.0 | -4.0% | 3 |
| Linux 1 | 2 | 3 | XLSX | 3,075.0 | 4,154.0 | 3,888.5 | 4,330.0 | +26.5% | 2 |
| Linux 1 | 2 | 3 | PPTX | 5,625.0 | 7,605.0 | 6,316.5 | 6,916.0 | +12.3% | 2 |
| Linux 1 | 3 | 1 | DOCX | 508.0 | 642.0 | 496.0 | 740.0 | -2.4% | 3 |
| Linux 1 | 3 | 1 | XLSX | 1,437.0 | 1,706.0 | 1,285.0 | 1,859.0 | -10.6% | 4 |
| Linux 1 | 3 | 1 | PPTX | 3,093.0 | 3,822.0 | 3,044.5 | 3,658.0 | -1.6% | 3 |
| Linux 1 | 3 | 3 | DOCX | 2,315.5 | 4,999.0 | 3,601.5 | 6,687.0 | +55.5% | 2 |
| Linux 1 | 3 | 3 | XLSX | 6,205.5 | 7,732.0 | 7,096.0 | 16,992.0 | +14.4% | 2 |
| Linux 1 | 3 | 3 | PPTX | 9,810.5 | 17,381.0 | 10,028.5 | 23,991.0 | +2.2% | 2 |
| macOS 1 | 2 | 1 | DOCX | 836.5 | 887.0 | 395.0 | 415.0 | -52.8% | 6 |
| macOS 1 | 2 | 1 | XLSX | 1,589.5 | 1,925.0 | 1,197.5 | 1,304.0 | -24.7% | 6 |
| macOS 1 | 2 | 1 | PPTX | 3,315.0 | 3,574.0 | 2,977.0 | 3,028.0 | -10.2% | 6 |
| macOS 1 | 2 | 3 | DOCX | 1,502.0 | 1,787.0 | 722.5 | 788.0 | -51.9% | 6 |
| macOS 1 | 2 | 3 | XLSX | 3,795.0 | 4,827.0 | 2,477.0 | 2,906.0 | -34.7% | 6 |
| macOS 1 | 2 | 3 | PPTX | 5,353.0 | 7,012.0 | 4,736.0 | 5,141.0 | -11.5% | 6 |
| macOS 1 | 3 | 1 | DOCX | 841.5 | 1,003.0 | 451.0 | 667.0 | -46.4% | 6 |
| macOS 1 | 3 | 1 | XLSX | 1,734.5 | 2,082.0 | 1,356.0 | 1,893.0 | -21.8% | 6 |
| macOS 1 | 3 | 1 | PPTX | 3,461.5 | 4,110.0 | 2,873.5 | 3,361.0 | -17.0% | 6 |
| macOS 1 | 3 | 3 | DOCX | 1,971.0 | 4,048.0 | 714.5 | 1,057.0 | -63.7% | 6 |
| macOS 1 | 3 | 3 | XLSX | 3,258.5 | 5,414.0 | 2,172.0 | 3,009.0 | -33.3% | 6 |
| macOS 1 | 3 | 3 | PPTX | 5,638.5 | 7,322.0 | 4,398.5 | 5,127.0 | -22.0% | 6 |

## Simultaneous opens

The timer starts at the first click. It stops when all three first pages are ready.
Each row has six measured batches. All times are in milliseconds.

| System and trial | Workers | Method | Median | p95 / max | Rounds 1 to 6 |
| --- | ---: | --- | ---: | ---: | --- |
| Linux 1 | 2 | command | 5,626.0 | 7,608 | 4908, 6230, 5023, 6229, 4845, 7608 |
| Linux 1 | 2 | pyuno | 6,318.5 | 6,916 | 4894, 6541, 6096, 6916, 6890, 5986 |
| Linux 1 | 3 | command | 9,818.5 | 17,381 | 7049, 11817, 7820, 5997, 14725, 17381 |
| Linux 1 | 3 | pyuno | 10,036.0 | 23,991 | 4698, 9169, 9368, 10704, 18528, 23991 |
| macOS 1 | 2 | command | 5,353.5 | 7,012 | 3865, 4789, 5286, 7012, 5421, 5623 |
| macOS 1 | 2 | pyuno | 4,737.0 | 5,142 | 3414, 3276, 4828, 4944, 4646, 5142 |
| macOS 1 | 3 | command | 5,638.5 | 7,322 | 4445, 7322, 6577, 6040, 5237, 4409 |
| macOS 1 | 3 | pyuno | 4,398.5 | 5,127 | 4012, 4317, 5127, 5088, 4480, 3649 |

## Conversion times

Each column gives the median in milliseconds for six opens.
Queue time includes the transfer to the worker.
Export time includes the Office import and PDF export.
It excludes workbook preparation, PDF transfer and browser rendering.

| System and trial | Workers | Users | File | Command queue | Command export | PyUNO queue | PyUNO export |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Linux 1 | 2 | 1 | DOCX | 0.16 | 122.44 | 0.18 | 107.03 |
| Linux 1 | 2 | 1 | XLSX | 0.17 | 875.99 | 0.23 | 912.86 |
| Linux 1 | 2 | 1 | PPTX | 0.19 | 2,505.92 | 0.24 | 2,731.90 |
| Linux 1 | 2 | 3 | DOCX | 0.43 | 455.59 | 1.06 | 458.85 |
| Linux 1 | 2 | 3 | XLSX | 304.08 | 2,063.39 | 257.33 | 2,725.06 |
| Linux 1 | 2 | 3 | PPTX | 0.60 | 5,006.29 | 0.58 | 5,400.69 |
| Linux 1 | 3 | 1 | DOCX | 0.29 | 186.81 | 0.28 | 159.10 |
| Linux 1 | 3 | 1 | XLSX | 0.30 | 979.46 | 0.30 | 875.82 |
| Linux 1 | 3 | 1 | PPTX | 0.26 | 2,591.41 | 0.21 | 2,679.55 |
| Linux 1 | 3 | 3 | DOCX | 1.15 | 900.01 | 1.14 | 1,010.75 |
| Linux 1 | 3 | 3 | XLSX | 1.79 | 4,419.07 | 0.74 | 5,599.83 |
| Linux 1 | 3 | 3 | PPTX | 3.01 | 8,917.78 | 1.31 | 9,083.60 |
| macOS 1 | 2 | 1 | DOCX | 0.29 | 612.96 | 0.20 | 181.82 |
| macOS 1 | 2 | 1 | XLSX | 0.21 | 1,281.68 | 0.18 | 881.16 |
| macOS 1 | 2 | 1 | PPTX | 0.21 | 3,018.99 | 0.34 | 2,645.34 |
| macOS 1 | 2 | 3 | DOCX | 0.38 | 968.48 | 0.71 | 226.40 |
| macOS 1 | 2 | 3 | XLSX | 799.04 | 2,327.93 | 133.69 | 1,673.47 |
| macOS 1 | 2 | 3 | PPTX | 1.18 | 4,894.81 | 0.45 | 4,266.22 |
| macOS 1 | 3 | 1 | DOCX | 0.38 | 613.55 | 0.37 | 205.54 |
| macOS 1 | 3 | 1 | XLSX | 0.21 | 1,415.53 | 0.26 | 1,003.68 |
| macOS 1 | 3 | 1 | PPTX | 0.25 | 3,100.43 | 0.23 | 2,602.28 |
| macOS 1 | 3 | 3 | DOCX | 1.37 | 1,343.10 | 0.90 | 253.94 |
| macOS 1 | 3 | 3 | XLSX | 0.40 | 2,571.47 | 0.20 | 1,569.07 |
| macOS 1 | 3 | 3 | PPTX | 0.57 | 5,142.62 | 0.46 | 3,884.32 |
