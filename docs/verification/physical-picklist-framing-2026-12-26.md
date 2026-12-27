# Picklist connection and performance checks, 26 December 2026

## Result

The worker no longer reports a failure after it sends a complete reply.
All 1,000 transfers returned the correct bytes. No worker reported a
communication or processing failure during the performance tests.
All 50 API and worker tests passed. The timing checks had failures.

| Check | Result |
| --- | --- |
| Mac browser and concurrent API | Eight of 416 calls exceeded three seconds. Seven of the 80 browser previews missed their size target. Two of these seven also exceeded three seconds. |
| Mac renderer | All 14 calls finished within three seconds. |
| Debian renderer | All 84 calls finished within three seconds. |
| Physical spaces | No sample exceeded three seconds. Seven medians increased by at least 50 ms and at least 30% from the earlier baseline. |
| General search | Two of 1,566 samples exceeded three seconds. |

With the default of two workers per pool, the 100-item browser median
was 2.05 seconds. The maximum was 2.59 seconds. The 100-item API median
was 1.16 seconds for two users and 1.37 seconds for four users. Six
four-user calls with 50 items took more than three seconds. The longest
was an ordinary document preview in a mixed group. It took 5.47 seconds.
The longest picklist took 5.42 seconds. It waited 3.20 seconds for Writer.

With four workers in each pool, one browser preview with one item took
3.20 seconds. One preview with 100 items took 3.73 seconds. Both other
configurations met all the targets on this run. These results include
differences in host load. They do not establish a change in speed from
the connection correction.

The four browser runs checked 384 A4 picklists and 15,232 Code 128 values.
A separate check rendered the first and last pages of the 16 browser PDFs
with 100 items at 200 dpi. All 160 values matched their positions.
No test used a physical printer. All nine disposable databases were removed.

## Why the warning occurred

The API and the [Python worker](../../backend/services/api/picklist_pool.py)
already sent a header with a byte count. A client could read the complete
reply and close its socket before the worker called `shutdown(SHUT_WR)`.
On this Mac the extra call could fail with `ENOTCONN` (57). The warning
then said that processing had failed, even when the client had the correct
result.

[Revision 1.47](../../specs/physical-records-and-space-management.md#printed-picklist-and-date-changes-before-dispatch)
covers SPM-09 and SPM-13. The sender now stops after the specified bytes.
Both ends still close the socket when they leave the connection scope.
The worker records the operation and the type of error. It omits the
exception text and document data. The separate
[Office supervisor](../../backend/services/api/office_pool.py) still uses the
end of the request stream to identify the end of its message. Its protocol
did not change.

## Transfer and API checks

Two Python workers served four callers in ten groups of 100 requests.
Each group used 16,384, 65,536 and 204,800 bytes in sequence. Each request
used the PDF completion step with an empty list of barcode positions.
The test compared all returned bytes with the input.

| Version | Complete replies | Warnings after a complete reply |
| --- | ---: | ---: |
| Earlier | 1,000 | 9 |
| Revised | 1,000 | 0 |

The [regression tests](../../backend/services/api/tests/test_picklist_pool.py)
also close the peer before the sender continues. They check an empty reply,
a binary reply, a missing header, an invalid byte count, a short message
and a stalled transfer. They check the warning for each failure stage.
After an interrupted request, four callers send 48 distinct messages
through two workers. The tests compare each reply with its own input.

All 50 tests passed. The run used the disposable API test runner with
`test_picklist_pool.py`, `test_picklist_barcodes.py`, `test_office_pool.py`
and `test_physical_request_groups.py`. Two library deprecation warnings
remain in the test client. The API runner removed its test database.
The earlier evidence is in `.runtime/lo-java-check.KhC71q/terminal.log`.
The new evidence is in `.runtime/picklist-framing-20261226/`. See
`socket.log`, `api.log` and the log for each performance run.
No test used a persistent Wathiq database.

## Scope of the comparison

The [binding comparison](physical-picklist-bindings-2026-12-26.md) is a
separate test. The browser and space tests here use the existing application.
The application still uses Java UNO for the persistent Office connection.

Follow the [test procedure](../physical-space-release.md#picklist-preview-performance).
Chrome opens a request for 100 items. The operator selects 1, 2, 10, 50
and 100 items across five-row pages. The test uses the standard template
and a modified copy in English and Arabic. Each time starts at
**Print picklist**. It stops when the first page and controls are ready.
The targets are below one second for one and two items, 1.5 seconds for
10, two seconds for 50 and three seconds for 100. Exclude the deliberate
delay for the separate **Back** check.

The concurrent check uses separate staff sessions. Two users represent
normal concurrent use. Four users test contention. Each group runs twice.
A mixed group replaces one picklist with an ordinary document preview.
The concurrent clock measures the API call without browser display.
Each two-user request must finish in less than three seconds. Count all
samples above three seconds as failures. The tables use the nearest rank
for p95.

The host was an Apple Silicon Mac with eight logical CPUs and 24 GB of
memory. It used LibreOffice 26.8.4.1 and Python 3.11.9. The tests ran in
sequence. The host load varied. Each browser folder contains the source
record, times for each request and step, PDF files, barcode checks and
database removal record. The Linux JSON files contain the renderer times.

## Comparison with the earlier measurements

The first digit after `mac` gives the number of Python processes. The
second gives the number of Writer workers. Compare each new run with
the [earlier run](physical-picklist-processing-2026-12-26.md) that used the
same process counts. Use the earlier repeat for `mac24` because the first
run had high host load. Both earlier runs remain in the previous report.
Host load can affect the results. These times do not isolate the effect
of the connection change.

Each row covers 20 browser previews and 84 concurrent API calls. The API
calls include 76 picklists and eight ordinary documents. Times are in
milliseconds. The last column includes both workloads.

| Run | Browser median | Browser p95 | Browser max | Browser size misses | API median | API p95 | API max | Above 3 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| mac22, earlier | 790.95 | 2,544.00 | 3,369.70 | 2 | 873.20 | 2,527.47 | 4,283.96 | 3 |
| mac22, new | 969.65 | 2,168.10 | 2,590.70 | 3 | 1,068.46 | 4,617.77 | 5,473.73 | 6 |
| mac24repeat, earlier | 821.25 | 1,857.80 | 2,175.90 | 1 | 1,070.13 | 2,137.40 | 3,203.56 | 4 |
| mac24, new | 596.75 | 960.20 | 967.70 | 0 | 501.81 | 803.52 | 910.18 | 0 |
| mac42, earlier | 723.50 | 1,857.00 | 2,323.20 | 1 | 1,754.65 | 3,492.28 | 4,664.29 | 14 |
| mac42, new | 552.10 | 929.10 | 983.20 | 0 | 569.65 | 1,321.50 | 1,413.08 | 0 |
| mac44, earlier | 658.20 | 1,203.40 | 1,389.40 | 0 | 1,396.74 | 3,081.12 | 5,156.95 | 5 |
| mac44, new | 813.40 | 3,198.50 | 3,725.80 | 4 | 626.57 | 926.41 | 1,033.25 | 2 |

### Increases in median response times

Each group has the same workload and sample count in both runs. These are
all observed increases. A small change can result from timing variation.

| Run | Group and item count | Samples | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | --- | ---: | ---: | ---: | ---: |
| mac22 | Browser, 2 | 4 | 511.00 | 1,075.60 | 564.60 |
| mac22 | Browser, 10 | 4 | 667.15 | 764.95 | 97.80 |
| mac22 | Browser, 50 | 4 | 979.60 | 989.15 | 9.55 |
| mac22 | Browser, 100 | 4 | 1,765.80 | 2,053.60 | 287.80 |
| mac22 | 2 clients, 1 | 4 | 578.10 | 1,186.34 | 608.24 |
| mac22 | 4 clients, 1 | 8 | 842.72 | 1,463.32 | 620.60 |
| mac22 | 2 clients, 2 | 4 | 449.74 | 770.53 | 320.79 |
| mac22 | 4 clients, 2 | 8 | 626.00 | 825.64 | 199.64 |
| mac22 | 2 clients, 10 | 4 | 437.58 | 610.76 | 173.18 |
| mac22 | 4 clients, 10 | 8 | 632.68 | 1,188.53 | 555.85 |
| mac22 | 2 clients, 50 | 4 | 801.70 | 1,014.80 | 213.10 |
| mac22 | 2 clients, 50, mixed | 2 | 791.81 | 1,085.18 | 293.38 |
| mac22 | 4 clients, 50 | 8 | 944.92 | 1,609.97 | 665.05 |
| mac22 | 4 clients, 50, mixed | 6 | 1,310.06 | 3,134.36 | 1,824.30 |
| mac22 | 2 clients, 100 | 4 | 971.23 | 1,161.60 | 190.37 |
| mac22 | 2 clients, 100, mixed | 2 | 1,005.46 | 1,025.38 | 19.93 |
| mac22 | 2 clients, 50, mixed, ordinary document | 2 | 992.08 | 1,224.23 | 232.15 |
| mac22 | 4 clients, 50, mixed, ordinary document | 2 | 978.67 | 3,256.52 | 2,277.85 |
| mac24 | Browser, 2 | 4 | 547.80 | 559.55 | 11.75 |
| mac44 | Browser, 1 | 4 | 533.90 | 1,478.90 | 945.00 |
| mac44 | Browser, 2 | 4 | 461.80 | 767.75 | 305.95 |
| mac44 | Browser, 10 | 4 | 547.20 | 553.15 | 5.95 |
| mac44 | Browser, 50 | 4 | 923.65 | 1,068.45 | 144.80 |
| mac44 | Browser, 100 | 4 | 1,177.75 | 1,785.60 | 607.85 |

## Mac renderer check

This check used two Python processes and two Writer workers. It ran twice
for each client count. Each job had 100 synthetic bilingual items.
Each export used the persistent Java connection. No export needed a retry.
The clock excludes the database, API transport and browser.

| Clients | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 1,590.26 | 1,847.27 | 1,847.27 |
| 2 | 4 | 1,374.66 | 1,499.23 | 1,499.23 |
| 4 | 8 | 1,707.65 | 2,428.15 | 2,428.15 |

All 14 calls finished within three seconds.

## Linux renderer checks

The API renderer ran on Debian 13.6 ARM64 in Docker Desktop on the same Mac.
It used LibreOffice 26.8.3.1 and OpenJDK 21.0.13.1.
Each container had a four-CPU limit, 4 GiB of memory, no swap allowance
and no network. It read only the renderer files, test tool, Changa font
and standard template. Each group had 100 synthetic bilingual items per
job. The test called the renderer directly. It excluded the database, API
transport and browser. The test checked each PDF after the concurrent group
finished. See the [renderer test](../../tools/check_picklist_processing.py).
Each count ran for three rounds. The sample sizes are small.

| Python | Writer | Clients | Samples | Median (ms) | p95 (ms) | Maximum (ms) | Median wait to prepare (ms) | Median wait for Writer (ms) | Median export (ms) | Median wait to finish (ms) | Above 3 s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 2 | 1 | 3 | 345.69 | 392.63 | 392.63 | 0.08 | 0.12 | 265.30 | 0.06 | 0 |
| 2 | 2 | 2 | 6 | 363.65 | 427.00 | 427.00 | 0.06 | 0.14 | 263.69 | 0.07 | 0 |
| 2 | 2 | 4 | 12 | 566.55 | 797.42 | 797.42 | 16.83 | 117.95 | 302.43 | 0.08 | 0 |
| 2 | 4 | 1 | 3 | 348.16 | 461.89 | 461.89 | 0.08 | 0.17 | 252.81 | 0.09 | 0 |
| 2 | 4 | 2 | 6 | 682.73 | 1,015.83 | 1,015.83 | 0.13 | 0.39 | 489.11 | 0.10 | 0 |
| 2 | 4 | 4 | 12 | 804.92 | 1,064.40 | 1,064.40 | 22.16 | 0.29 | 605.73 | 0.17 | 0 |
| 4 | 2 | 1 | 3 | 447.21 | 612.99 | 612.99 | 0.12 | 0.28 | 324.22 | 0.10 | 0 |
| 4 | 2 | 2 | 6 | 678.68 | 918.87 | 918.87 | 0.12 | 0.18 | 461.55 | 0.27 | 0 |
| 4 | 2 | 4 | 12 | 887.92 | 1,283.72 | 1,283.72 | 0.27 | 193.26 | 447.55 | 0.11 | 0 |
| 4 | 4 | 1 | 3 | 475.90 | 684.64 | 684.64 | 0.11 | 0.30 | 367.38 | 0.09 | 0 |
| 4 | 4 | 2 | 6 | 487.25 | 630.53 | 630.53 | 0.12 | 0.26 | 371.59 | 0.14 | 0 |
| 4 | 4 | 4 | 12 | 498.97 | 640.66 | 640.66 | 0.10 | 0.16 | 381.66 | 0.11 | 0 |

All 84 calls used persistent Writer connections. No export needed a retry.
No sample exceeded three seconds.

## 2 Python processes and 2 Writer workers, `mac22`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 9.38 to 15.25. The median was 11.39.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac22/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 704.55 | 1,449.50 | 1,449.50 |
| Click to first page, 2 selected | 4 | 1,075.60 | 1,770.60 | 1,770.60 |
| Click to first page, 10 selected | 4 | 764.95 | 1,036.00 | 1,036.00 |
| Click to first page, 50 selected | 4 | 989.15 | 1,222.60 | 1,222.60 |
| Click to first page, 100 selected | 4 | 2,053.60 | 2,590.70 | 2,590.70 |
| Click to first page, all sizes | 20 | 969.65 | 2,168.10 | 2,590.70 |
| Preparation message | 20 | 27.10 | 59.10 | 89.30 |
| First read | 20 | 35.99 | 74.29 | 133.74 |
| Word preparation | 20 | 64.91 | 126.79 | 131.97 |
| Barcode preparation within Word preparation | 20 | 0.43 | 2.79 | 3.09 |
| Wait for preparation | 20 | 0.24 | 1.81 | 2.84 |
| Wait for completion | 20 | 0.19 | 0.55 | 2.13 |
| Wait for Writer | 20 | 0.53 | 4.74 | 8.84 |
| Writer export | 20 | 558.05 | 1,314.12 | 1,602.11 |
| Complete conversion call | 20 | 558.65 | 1,314.82 | 1,607.26 |
| Barcode insertion and verification | 20 | 29.04 | 180.31 | 319.33 |
| PDF verification | 20 | 5.92 | 50.09 | 163.12 |
| Second read | 20 | 38.82 | 118.44 | 131.04 |
| Complete API call | 20 | 778.78 | 1,738.53 | 2,189.15 |
| Browser PDF display | 20 | 116.35 | 295.60 | 330.30 |
| 50 selected, wait for preparation | 4 | 0.30 | 2.84 | 2.84 |
| 50 selected, fill | 4 | 56.73 | 90.54 | 90.54 |
| 50 selected, wait for Writer | 4 | 0.50 | 0.58 | 0.58 |
| 50 selected, export | 4 | 580.82 | 752.83 | 752.83 |
| 50 selected, wait for completion | 4 | 0.12 | 0.47 | 0.47 |
| 50 selected, PDF barcode step | 4 | 45.11 | 54.85 | 54.85 |
| 100 selected, wait for preparation | 4 | 0.17 | 0.31 | 0.31 |
| 100 selected, fill | 4 | 77.11 | 126.79 | 126.79 |
| 100 selected, wait for Writer | 4 | 0.36 | 3.49 | 3.49 |
| 100 selected, export | 4 | 1,216.44 | 1,602.11 | 1,602.11 |
| 100 selected, wait for completion | 4 | 0.27 | 0.44 | 0.44 |
| 100 selected, PDF barcode step | 4 | 112.75 | 180.31 | 180.31 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 1,186.34 | 1,579.60 | 1,579.60 |
| 2 users, 2 items | 4 | 770.53 | 958.96 | 958.96 |
| 2 users, 10 items | 4 | 610.76 | 693.53 | 693.53 |
| 2 users, 50 items | 4 | 1,014.80 | 1,384.53 | 1,384.53 |
| 2 users, 50 items, wait for preparation | 4 | 0.15 | 1.44 | 1.44 |
| 2 users, 50 items, preparation | 4 | 79.14 | 123.51 | 123.51 |
| 2 users, 50 items, wait for Writer | 4 | 0.46 | 0.87 | 0.87 |
| 2 users, 50 items, wait for completion | 4 | 0.10 | 0.14 | 0.14 |
| 2 users, 50 items, export | 4 | 763.42 | 1,050.95 | 1,050.95 |
| 2 users, 50 items, PDF barcode step | 4 | 46.67 | 49.20 | 49.20 |
| 2 users, 100 items | 4 | 1,161.60 | 1,274.81 | 1,274.81 |
| 2 users, 100 items, wait for preparation | 4 | 0.10 | 0.13 | 0.13 |
| 2 users, 100 items, preparation | 4 | 77.34 | 77.99 | 77.99 |
| 2 users, 100 items, wait for Writer | 4 | 0.17 | 0.23 | 0.23 |
| 2 users, 100 items, wait for completion | 4 | 0.08 | 0.09 | 0.09 |
| 2 users, 100 items, export | 4 | 858.70 | 950.79 | 950.79 |
| 2 users, 100 items, PDF barcode step | 4 | 72.07 | 94.50 | 94.50 |
| 2 users, 50 items, mixed | 2 | 1,085.18 | 1,481.32 | 1,481.32 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.09 | 0.10 | 0.10 |
| 2 users, 50 items, mixed, preparation | 2 | 66.03 | 80.40 | 80.40 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.28 | 0.30 | 0.30 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.10 | 0.12 | 0.12 |
| 2 users, 50 items, mixed, export | 2 | 853.88 | 1,197.00 | 1,197.00 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 44.13 | 54.46 | 54.46 |
| 2 users, 100 items, mixed | 2 | 1,025.38 | 1,090.91 | 1,090.91 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.09 | 0.10 | 0.10 |
| 2 users, 100 items, mixed, preparation | 2 | 59.50 | 68.67 | 68.67 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.27 | 0.28 | 0.28 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.09 | 0.11 | 0.11 |
| 2 users, 100 items, mixed, export | 2 | 771.74 | 847.73 | 847.73 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 80.16 | 101.47 | 101.47 |
| 4 users, 1 item | 8 | 1,463.32 | 2,532.08 | 2,532.08 |
| 4 users, 2 items | 8 | 825.64 | 1,153.13 | 1,153.13 |
| 4 users, 10 items | 8 | 1,188.53 | 2,122.09 | 2,122.09 |
| 4 users, 50 items | 8 | 1,609.97 | 4,625.69 | 4,625.69 |
| 4 users, 50 items, wait for preparation | 8 | 26.26 | 90.78 | 90.78 |
| 4 users, 50 items, preparation | 8 | 107.50 | 207.25 | 207.25 |
| 4 users, 50 items, wait for Writer | 8 | 248.35 | 1,117.95 | 1,117.95 |
| 4 users, 50 items, wait for completion | 8 | 0.22 | 0.74 | 0.74 |
| 4 users, 50 items, export | 8 | 988.70 | 2,648.57 | 2,648.57 |
| 4 users, 50 items, PDF barcode step | 8 | 76.58 | 184.74 | 184.74 |
| 4 users, 100 items | 8 | 1,372.51 | 1,743.49 | 1,743.49 |
| 4 users, 100 items, wait for preparation | 8 | 27.06 | 59.31 | 59.31 |
| 4 users, 100 items, preparation | 8 | 91.05 | 139.70 | 139.70 |
| 4 users, 100 items, wait for Writer | 8 | 304.46 | 665.49 | 665.49 |
| 4 users, 100 items, wait for completion | 8 | 0.08 | 0.18 | 0.18 |
| 4 users, 100 items, export | 8 | 734.42 | 802.92 | 802.92 |
| 4 users, 100 items, PDF barcode step | 8 | 65.46 | 87.13 | 87.13 |
| 4 users, 50 items, mixed | 6 | 3,134.36 | 5,424.77 | 5,424.77 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.20 | 88.28 | 88.28 |
| 4 users, 50 items, mixed, preparation | 6 | 103.10 | 211.83 | 211.83 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 431.62 | 3,202.22 | 3,202.22 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.15 | 0.55 | 0.55 |
| 4 users, 50 items, mixed, export | 6 | 833.40 | 3,325.06 | 3,325.06 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 56.20 | 89.90 | 89.90 |
| 4 users, 100 items, mixed | 6 | 1,685.32 | 2,125.74 | 2,125.74 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.18 | 116.23 | 116.23 |
| 4 users, 100 items, mixed, preparation | 6 | 120.48 | 194.88 | 194.88 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 618.65 | 698.09 | 698.09 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.09 | 0.16 | 0.16 |
| 4 users, 100 items, mixed, export | 6 | 761.37 | 1,089.12 | 1,089.12 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 61.19 | 166.48 | 166.48 |
| Ordinary document previews | 8 | 835.65 | 5,473.73 | 5,473.73 |

### Missed targets

3 browser samples missed their size target. 6 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en standard | 1 | 1,449.50 | 992.66 | 4.74 | 607.70 | 14.49 |
| ar custom | 2 | 1,770.60 | 1,473.37 | 8.84 | 732.07 | 319.33 |
| ar standard | 2 | 1,310.40 | 1,123.52 | 0.34 | 886.47 | 27.70 |
| 4 users, round 1, account 2 | 50 | — | 4,625.69 | 1,117.95 | 2,648.57 | 139.49 |
| 4 users, round 1, account 4 | 50 | — | 4,617.77 | 1,109.44 | 2,536.24 | 184.74 |
| 4 users, round 1, account 2 mixed | 50 | — | 4,525.19 | 0.25 | 3,061.63 | 89.90 |
| 4 users, round 1, account 3 mixed | 50 | — | 5,424.77 | 3,202.22 | 727.25 | 39.80 |
| 4 users, round 1, account 4 mixed | 50 | — | 4,710.15 | 0.95 | 3,325.06 | 57.26 |
| 4 users, round 1, account 1 mixed document | 50 | — | 5,473.73 | — | — | — |

## 2 Python processes and 4 Writer workers, `mac24`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 7.25 to 13.08. The median was 8.49.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac24/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 506.75 | 967.70 | 967.70 |
| Click to first page, 2 selected | 4 | 559.55 | 632.50 | 632.50 |
| Click to first page, 10 selected | 4 | 511.45 | 554.30 | 554.30 |
| Click to first page, 50 selected | 4 | 721.75 | 960.20 | 960.20 |
| Click to first page, 100 selected | 4 | 866.35 | 930.90 | 930.90 |
| Click to first page, all sizes | 20 | 596.75 | 960.20 | 967.70 |
| Preparation message | 20 | 26.65 | 39.80 | 61.00 |
| First read | 20 | 25.91 | 79.18 | 102.28 |
| Word preparation | 20 | 39.02 | 83.32 | 97.32 |
| Barcode preparation within Word preparation | 20 | 0.29 | 1.32 | 1.46 |
| Wait for preparation | 20 | 0.18 | 0.31 | 3.46 |
| Wait for completion | 20 | 0.06 | 0.20 | 0.48 |
| Wait for Writer | 20 | 0.32 | 0.78 | 1.49 |
| Writer export | 20 | 375.57 | 582.66 | 599.88 |
| Complete conversion call | 20 | 376.12 | 583.40 | 600.16 |
| Barcode insertion and verification | 20 | 12.44 | 39.86 | 55.03 |
| PDF verification | 20 | 2.01 | 8.45 | 79.52 |
| Second read | 20 | 26.23 | 50.56 | 51.67 |
| Complete API call | 20 | 501.40 | 805.04 | 830.61 |
| Browser PDF display | 20 | 59.35 | 94.70 | 210.80 |
| 50 selected, wait for preparation | 4 | 0.17 | 0.30 | 0.30 |
| 50 selected, fill | 4 | 45.78 | 51.86 | 51.86 |
| 50 selected, wait for Writer | 4 | 0.41 | 0.53 | 0.53 |
| 50 selected, export | 4 | 457.16 | 582.66 | 582.66 |
| 50 selected, wait for completion | 4 | 0.10 | 0.19 | 0.19 |
| 50 selected, PDF barcode step | 4 | 26.98 | 37.60 | 37.60 |
| 100 selected, wait for preparation | 4 | 0.20 | 3.46 | 3.46 |
| 100 selected, fill | 4 | 52.25 | 97.32 | 97.32 |
| 100 selected, wait for Writer | 4 | 0.35 | 1.49 | 1.49 |
| 100 selected, export | 4 | 506.26 | 599.88 | 599.88 |
| 100 selected, wait for completion | 4 | 0.08 | 0.17 | 0.17 |
| 100 selected, PDF barcode step | 4 | 39.44 | 55.03 | 55.03 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 311.05 | 399.77 | 399.77 |
| 2 users, 2 items | 4 | 314.63 | 363.07 | 363.07 |
| 2 users, 10 items | 4 | 285.47 | 294.02 | 294.02 |
| 2 users, 50 items | 4 | 494.42 | 501.92 | 501.92 |
| 2 users, 50 items, wait for preparation | 4 | 0.06 | 0.10 | 0.10 |
| 2 users, 50 items, preparation | 4 | 32.94 | 33.53 | 33.53 |
| 2 users, 50 items, wait for Writer | 4 | 0.18 | 0.32 | 0.32 |
| 2 users, 50 items, wait for completion | 4 | 0.06 | 0.06 | 0.06 |
| 2 users, 50 items, export | 4 | 371.38 | 378.40 | 378.40 |
| 2 users, 50 items, PDF barcode step | 4 | 24.07 | 27.57 | 27.57 |
| 2 users, 100 items | 4 | 678.38 | 691.87 | 691.87 |
| 2 users, 100 items, wait for preparation | 4 | 0.09 | 0.44 | 0.44 |
| 2 users, 100 items, preparation | 4 | 45.30 | 54.30 | 54.30 |
| 2 users, 100 items, wait for Writer | 4 | 0.27 | 0.71 | 0.71 |
| 2 users, 100 items, wait for completion | 4 | 0.06 | 0.06 | 0.06 |
| 2 users, 100 items, export | 4 | 491.70 | 501.99 | 501.99 |
| 2 users, 100 items, PDF barcode step | 4 | 41.22 | 41.52 | 41.52 |
| 2 users, 50 items, mixed | 2 | 474.38 | 498.70 | 498.70 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.07 | 0.09 | 0.09 |
| 2 users, 50 items, mixed, preparation | 2 | 33.58 | 34.96 | 34.96 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.74 | 1.25 | 1.25 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.06 | 0.06 | 0.06 |
| 2 users, 50 items, mixed, export | 2 | 353.17 | 371.28 | 371.28 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 22.66 | 22.73 | 22.73 |
| 2 users, 100 items, mixed | 2 | 665.77 | 703.87 | 703.87 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.06 | 0.06 | 0.06 |
| 2 users, 100 items, mixed, preparation | 2 | 38.60 | 39.26 | 39.26 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.23 | 0.25 | 0.25 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.05 | 0.05 | 0.05 |
| 2 users, 100 items, mixed, export | 2 | 491.19 | 527.96 | 527.96 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 37.03 | 39.17 | 39.17 |
| 4 users, 1 item | 8 | 490.30 | 658.22 | 658.22 |
| 4 users, 2 items | 8 | 311.16 | 337.97 | 337.97 |
| 4 users, 10 items | 8 | 410.40 | 498.76 | 498.76 |
| 4 users, 50 items | 8 | 508.02 | 527.73 | 527.73 |
| 4 users, 50 items, wait for preparation | 8 | 16.74 | 38.39 | 38.39 |
| 4 users, 50 items, preparation | 8 | 54.02 | 74.23 | 74.23 |
| 4 users, 50 items, wait for Writer | 8 | 0.11 | 0.27 | 0.27 |
| 4 users, 50 items, wait for completion | 8 | 0.06 | 3.47 | 3.47 |
| 4 users, 50 items, export | 8 | 355.19 | 373.52 | 373.52 |
| 4 users, 50 items, PDF barcode step | 8 | 24.17 | 32.79 | 32.79 |
| 4 users, 100 items | 8 | 767.75 | 803.69 | 803.69 |
| 4 users, 100 items, wait for preparation | 8 | 21.43 | 47.43 | 47.43 |
| 4 users, 100 items, preparation | 8 | 65.05 | 87.39 | 87.39 |
| 4 users, 100 items, wait for Writer | 8 | 0.13 | 0.59 | 0.59 |
| 4 users, 100 items, wait for completion | 8 | 5.22 | 41.29 | 41.29 |
| 4 users, 100 items, export | 8 | 547.29 | 567.49 | 567.49 |
| 4 users, 100 items, PDF barcode step | 8 | 70.27 | 93.68 | 93.68 |
| 4 users, 50 items, mixed | 6 | 548.57 | 564.23 | 564.23 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.12 | 30.01 | 30.01 |
| 4 users, 50 items, mixed, preparation | 6 | 34.28 | 67.24 | 67.24 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 0.21 | 0.42 | 0.42 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.14 | 18.26 | 18.26 |
| 4 users, 50 items, mixed, export | 6 | 393.18 | 416.48 | 416.48 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 30.68 | 42.04 | 42.04 |
| 4 users, 100 items, mixed | 6 | 787.32 | 910.18 | 910.18 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.13 | 40.72 | 40.72 |
| 4 users, 100 items, mixed, preparation | 6 | 41.44 | 79.82 | 79.82 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 0.26 | 0.44 | 0.44 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.08 | 26.80 | 26.80 |
| 4 users, 100 items, mixed, export | 6 | 589.59 | 674.94 | 674.94 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 45.17 | 99.08 | 99.08 |
| Ordinary document previews | 8 | 535.15 | 722.84 | 722.84 |

### Missed targets

All browser previews met their size targets. All calls finished within three seconds.

## 4 Python processes and 2 Writer workers, `mac42`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 5.86 to 10.72. The median was 6.21.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac42/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 534.00 | 790.00 | 790.00 |
| Click to first page, 2 selected | 4 | 503.85 | 526.80 | 526.80 |
| Click to first page, 10 selected | 4 | 472.95 | 535.90 | 535.90 |
| Click to first page, 50 selected | 4 | 683.90 | 700.90 | 700.90 |
| Click to first page, 100 selected | 4 | 899.20 | 983.20 | 983.20 |
| Click to first page, all sizes | 20 | 552.10 | 929.10 | 983.20 |
| Preparation message | 20 | 25.05 | 44.50 | 57.30 |
| First read | 20 | 28.79 | 61.32 | 71.04 |
| Word preparation | 20 | 42.56 | 54.63 | 59.06 |
| Barcode preparation within Word preparation | 20 | 0.23 | 1.33 | 1.38 |
| Wait for preparation | 20 | 0.21 | 0.95 | 3.05 |
| Wait for completion | 20 | 0.17 | 0.22 | 0.33 |
| Wait for Writer | 20 | 0.36 | 2.65 | 3.05 |
| Writer export | 20 | 331.75 | 576.36 | 598.39 |
| Complete conversion call | 20 | 332.02 | 579.53 | 598.96 |
| Barcode insertion and verification | 20 | 13.43 | 43.65 | 51.74 |
| PDF verification | 20 | 2.18 | 11.82 | 62.32 |
| Second read | 20 | 29.57 | 54.42 | 64.32 |
| Complete API call | 20 | 449.37 | 837.98 | 851.80 |
| Browser PDF display | 20 | 58.30 | 85.50 | 156.00 |
| 50 selected, wait for preparation | 4 | 0.19 | 0.95 | 0.95 |
| 50 selected, fill | 4 | 42.56 | 51.46 | 51.46 |
| 50 selected, wait for Writer | 4 | 0.47 | 1.34 | 1.34 |
| 50 selected, export | 4 | 424.54 | 437.00 | 437.00 |
| 50 selected, wait for completion | 4 | 0.18 | 0.33 | 0.33 |
| 50 selected, PDF barcode step | 4 | 29.79 | 36.60 | 36.60 |
| 100 selected, wait for preparation | 4 | 0.23 | 0.71 | 0.71 |
| 100 selected, fill | 4 | 52.14 | 59.06 | 59.06 |
| 100 selected, wait for Writer | 4 | 0.29 | 3.05 | 3.05 |
| 100 selected, export | 4 | 558.32 | 598.39 | 598.39 |
| 100 selected, wait for completion | 4 | 0.17 | 0.18 | 0.18 |
| 100 selected, PDF barcode step | 4 | 42.89 | 51.74 | 51.74 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 271.16 | 301.51 | 301.51 |
| 2 users, 2 items | 4 | 276.80 | 309.16 | 309.16 |
| 2 users, 10 items | 4 | 322.24 | 326.01 | 326.01 |
| 2 users, 50 items | 4 | 497.49 | 542.07 | 542.07 |
| 2 users, 50 items, wait for preparation | 4 | 0.06 | 0.09 | 0.09 |
| 2 users, 50 items, preparation | 4 | 36.37 | 41.10 | 41.10 |
| 2 users, 50 items, wait for Writer | 4 | 0.11 | 0.15 | 0.15 |
| 2 users, 50 items, wait for completion | 4 | 0.07 | 0.09 | 0.09 |
| 2 users, 50 items, export | 4 | 369.07 | 417.97 | 417.97 |
| 2 users, 50 items, PDF barcode step | 4 | 23.20 | 25.44 | 25.44 |
| 2 users, 100 items | 4 | 732.66 | 735.06 | 735.06 |
| 2 users, 100 items, wait for preparation | 4 | 0.12 | 0.18 | 0.18 |
| 2 users, 100 items, preparation | 4 | 52.01 | 75.37 | 75.37 |
| 2 users, 100 items, wait for Writer | 4 | 0.11 | 0.15 | 0.15 |
| 2 users, 100 items, wait for completion | 4 | 0.07 | 0.08 | 0.08 |
| 2 users, 100 items, export | 4 | 527.43 | 532.38 | 532.38 |
| 2 users, 100 items, PDF barcode step | 4 | 44.05 | 51.32 | 51.32 |
| 2 users, 50 items, mixed | 2 | 497.89 | 513.12 | 513.12 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.06 | 0.06 | 0.06 |
| 2 users, 50 items, mixed, preparation | 2 | 35.84 | 36.63 | 36.63 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.17 | 0.23 | 0.23 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.07 | 0.07 | 0.07 |
| 2 users, 50 items, mixed, export | 2 | 371.12 | 393.49 | 393.49 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 27.52 | 31.90 | 31.90 |
| 2 users, 100 items, mixed | 2 | 778.00 | 803.43 | 803.43 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.17 | 0.23 | 0.23 |
| 2 users, 100 items, mixed, preparation | 2 | 43.46 | 47.08 | 47.08 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.21 | 0.22 | 0.22 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.10 | 0.13 | 0.13 |
| 2 users, 100 items, mixed, export | 2 | 576.50 | 577.03 | 577.03 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 40.50 | 42.22 | 42.22 |
| 4 users, 1 item | 8 | 534.86 | 812.26 | 812.26 |
| 4 users, 2 items | 8 | 416.94 | 528.57 | 528.57 |
| 4 users, 10 items | 8 | 404.55 | 630.73 | 630.73 |
| 4 users, 50 items | 8 | 865.63 | 1,275.84 | 1,275.84 |
| 4 users, 50 items, wait for preparation | 8 | 0.11 | 0.21 | 0.21 |
| 4 users, 50 items, preparation | 8 | 42.70 | 56.76 | 56.76 |
| 4 users, 50 items, wait for Writer | 8 | 180.24 | 705.21 | 705.21 |
| 4 users, 50 items, wait for completion | 8 | 0.07 | 0.13 | 0.13 |
| 4 users, 50 items, export | 8 | 371.12 | 707.14 | 707.14 |
| 4 users, 50 items, PDF barcode step | 8 | 25.18 | 33.45 | 33.45 |
| 4 users, 100 items | 8 | 1,040.97 | 1,413.08 | 1,413.08 |
| 4 users, 100 items, wait for preparation | 8 | 0.15 | 0.33 | 0.33 |
| 4 users, 100 items, preparation | 8 | 80.41 | 108.96 | 108.96 |
| 4 users, 100 items, wait for Writer | 8 | 250.64 | 557.54 | 557.54 |
| 4 users, 100 items, wait for completion | 8 | 0.08 | 0.20 | 0.20 |
| 4 users, 100 items, export | 8 | 560.89 | 620.10 | 620.10 |
| 4 users, 100 items, PDF barcode step | 8 | 50.14 | 65.72 | 65.72 |
| 4 users, 50 items, mixed | 6 | 883.85 | 1,033.38 | 1,033.38 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.11 | 0.22 | 0.22 |
| 4 users, 50 items, mixed, preparation | 6 | 48.53 | 63.44 | 63.44 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 375.40 | 507.07 | 507.07 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.10 | 0.14 | 0.14 |
| 4 users, 50 items, mixed, export | 6 | 355.18 | 519.54 | 519.54 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 25.05 | 32.48 | 32.48 |
| 4 users, 100 items, mixed | 6 | 1,136.20 | 1,349.01 | 1,349.01 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.12 | 0.98 | 0.98 |
| 4 users, 100 items, mixed, preparation | 6 | 57.80 | 62.44 | 62.44 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 444.75 | 580.98 | 580.98 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.09 | 0.18 | 0.18 |
| 4 users, 100 items, mixed, export | 6 | 536.88 | 588.94 | 588.94 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 45.27 | 53.98 | 53.98 |
| Ordinary document previews | 8 | 602.98 | 734.25 | 734.25 |

### Missed targets

All browser previews met their size targets. All calls finished within three seconds.

## 4 Python processes and 4 Writer workers, `mac44`

Chrome 159.0.8154.113 ran on macOS 15.6.1 with eight logical CPUs and PostgreSQL 18.4.
The one-minute load ranged from 9.12 to 16.76. The median was 9.97.
No other test suite ran during the browser measurements.
The runner removed the database. It read 3,808 Code 128 values
in order across 96 picklists. The conversion method was persistent.
No export needed a retry.
Local evidence is in `mac44/`.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Click to first page, 1 selected | 4 | 1,478.90 | 3,198.50 | 3,198.50 |
| Click to first page, 2 selected | 4 | 767.75 | 988.50 | 988.50 |
| Click to first page, 10 selected | 4 | 553.15 | 873.10 | 873.10 |
| Click to first page, 50 selected | 4 | 1,068.45 | 1,836.90 | 1,836.90 |
| Click to first page, 100 selected | 4 | 1,785.60 | 3,725.80 | 3,725.80 |
| Click to first page, all sizes | 20 | 813.40 | 3,198.50 | 3,725.80 |
| Preparation message | 20 | 27.85 | 150.60 | 314.90 |
| First read | 20 | 38.09 | 85.54 | 236.14 |
| Word preparation | 20 | 56.96 | 227.06 | 455.66 |
| Barcode preparation within Word preparation | 20 | 0.47 | 3.38 | 5.60 |
| Wait for preparation | 20 | 0.46 | 2.03 | 3.05 |
| Wait for completion | 20 | 0.17 | 0.38 | 0.40 |
| Wait for Writer | 20 | 0.52 | 5.46 | 8.50 |
| Writer export | 20 | 491.04 | 1,776.78 | 2,173.30 |
| Complete conversion call | 20 | 493.16 | 1,777.62 | 2,182.16 |
| Barcode insertion and verification | 20 | 19.25 | 140.60 | 165.66 |
| PDF verification | 20 | 4.22 | 232.54 | 329.60 |
| Second read | 20 | 35.06 | 86.51 | 363.21 |
| Complete API call | 20 | 722.20 | 2,462.13 | 3,293.81 |
| Browser PDF display | 20 | 93.90 | 259.10 | 660.50 |
| 50 selected, wait for preparation | 4 | 0.62 | 2.03 | 2.03 |
| 50 selected, fill | 4 | 51.41 | 167.63 | 167.63 |
| 50 selected, wait for Writer | 4 | 0.53 | 1.34 | 1.34 |
| 50 selected, export | 4 | 555.75 | 1,091.42 | 1,091.42 |
| 50 selected, wait for completion | 4 | 0.16 | 0.22 | 0.22 |
| 50 selected, PDF barcode step | 4 | 28.11 | 63.62 | 63.62 |
| 100 selected, wait for preparation | 4 | 0.38 | 0.67 | 0.67 |
| 100 selected, fill | 4 | 80.97 | 227.06 | 227.06 |
| 100 selected, wait for Writer | 4 | 0.39 | 8.50 | 8.50 |
| 100 selected, export | 4 | 1,144.27 | 2,173.30 | 2,173.30 |
| 100 selected, wait for completion | 4 | 0.20 | 0.40 | 0.40 |
| 100 selected, PDF barcode step | 4 | 96.03 | 165.66 | 165.66 |

### Concurrent API response times


| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 2 users, 1 item | 4 | 286.84 | 308.83 | 308.83 |
| 2 users, 2 items | 4 | 256.76 | 271.89 | 271.89 |
| 2 users, 10 items | 4 | 470.71 | 668.15 | 668.15 |
| 2 users, 50 items | 4 | 562.25 | 626.68 | 626.68 |
| 2 users, 50 items, wait for preparation | 4 | 0.06 | 0.07 | 0.07 |
| 2 users, 50 items, preparation | 4 | 33.98 | 36.18 | 36.18 |
| 2 users, 50 items, wait for Writer | 4 | 0.10 | 0.18 | 0.18 |
| 2 users, 50 items, wait for completion | 4 | 0.06 | 0.07 | 0.07 |
| 2 users, 50 items, export | 4 | 440.59 | 502.98 | 502.98 |
| 2 users, 50 items, PDF barcode step | 4 | 23.04 | 26.88 | 26.88 |
| 2 users, 100 items | 4 | 668.78 | 682.46 | 682.46 |
| 2 users, 100 items, wait for preparation | 4 | 0.10 | 0.25 | 0.25 |
| 2 users, 100 items, preparation | 4 | 41.78 | 43.27 | 43.27 |
| 2 users, 100 items, wait for Writer | 4 | 0.16 | 0.18 | 0.18 |
| 2 users, 100 items, wait for completion | 4 | 0.07 | 0.22 | 0.22 |
| 2 users, 100 items, export | 4 | 502.66 | 504.70 | 504.70 |
| 2 users, 100 items, PDF barcode step | 4 | 41.23 | 48.16 | 48.16 |
| 2 users, 50 items, mixed | 2 | 658.52 | 754.41 | 754.41 |
| 2 users, 50 items, mixed, wait for preparation | 2 | 0.07 | 0.07 | 0.07 |
| 2 users, 50 items, mixed, preparation | 2 | 38.69 | 43.48 | 43.48 |
| 2 users, 50 items, mixed, wait for Writer | 2 | 0.21 | 0.23 | 0.23 |
| 2 users, 50 items, mixed, wait for completion | 2 | 0.06 | 0.06 | 0.06 |
| 2 users, 50 items, mixed, export | 2 | 494.62 | 550.65 | 550.65 |
| 2 users, 50 items, mixed, PDF barcode step | 2 | 48.88 | 77.64 | 77.64 |
| 2 users, 100 items, mixed | 2 | 709.94 | 738.72 | 738.72 |
| 2 users, 100 items, mixed, wait for preparation | 2 | 0.06 | 0.06 | 0.06 |
| 2 users, 100 items, mixed, preparation | 2 | 37.50 | 38.38 | 38.38 |
| 2 users, 100 items, mixed, wait for Writer | 2 | 0.24 | 0.25 | 0.25 |
| 2 users, 100 items, mixed, wait for completion | 2 | 0.07 | 0.07 | 0.07 |
| 2 users, 100 items, mixed, export | 2 | 544.43 | 570.56 | 570.56 |
| 2 users, 100 items, mixed, PDF barcode step | 2 | 40.41 | 42.50 | 42.50 |
| 4 users, 1 item | 8 | 570.71 | 759.13 | 759.13 |
| 4 users, 2 items | 8 | 331.99 | 353.82 | 353.82 |
| 4 users, 10 items | 8 | 385.87 | 497.60 | 497.60 |
| 4 users, 50 items | 8 | 737.57 | 858.44 | 858.44 |
| 4 users, 50 items, wait for preparation | 8 | 0.11 | 1.10 | 1.10 |
| 4 users, 50 items, preparation | 8 | 73.59 | 93.81 | 93.81 |
| 4 users, 50 items, wait for Writer | 8 | 0.15 | 1.16 | 1.16 |
| 4 users, 50 items, wait for completion | 8 | 0.12 | 0.26 | 0.26 |
| 4 users, 50 items, export | 8 | 554.59 | 679.46 | 679.46 |
| 4 users, 50 items, PDF barcode step | 8 | 29.84 | 36.09 | 36.09 |
| 4 users, 100 items | 8 | 861.00 | 931.24 | 931.24 |
| 4 users, 100 items, wait for preparation | 8 | 0.11 | 0.15 | 0.15 |
| 4 users, 100 items, preparation | 8 | 51.59 | 66.26 | 66.26 |
| 4 users, 100 items, wait for Writer | 8 | 0.20 | 0.30 | 0.30 |
| 4 users, 100 items, wait for completion | 8 | 0.11 | 0.21 | 0.21 |
| 4 users, 100 items, export | 8 | 636.19 | 709.14 | 709.14 |
| 4 users, 100 items, PDF barcode step | 8 | 53.38 | 69.88 | 69.88 |
| 4 users, 50 items, mixed | 6 | 660.87 | 687.92 | 687.92 |
| 4 users, 50 items, mixed, wait for preparation | 6 | 0.12 | 0.96 | 0.96 |
| 4 users, 50 items, mixed, preparation | 6 | 54.72 | 60.88 | 60.88 |
| 4 users, 50 items, mixed, wait for Writer | 6 | 0.31 | 1.86 | 1.86 |
| 4 users, 50 items, mixed, wait for completion | 6 | 0.09 | 0.23 | 0.23 |
| 4 users, 50 items, mixed, export | 6 | 495.37 | 511.64 | 511.64 |
| 4 users, 50 items, mixed, PDF barcode step | 6 | 34.16 | 64.86 | 64.86 |
| 4 users, 100 items, mixed | 6 | 844.75 | 935.66 | 935.66 |
| 4 users, 100 items, mixed, wait for preparation | 6 | 0.09 | 0.21 | 0.21 |
| 4 users, 100 items, mixed, preparation | 6 | 47.38 | 52.31 | 52.31 |
| 4 users, 100 items, mixed, wait for Writer | 6 | 0.21 | 1.04 | 1.04 |
| 4 users, 100 items, mixed, wait for completion | 6 | 0.08 | 0.15 | 0.15 |
| 4 users, 100 items, mixed, export | 6 | 659.18 | 774.34 | 774.34 |
| 4 users, 100 items, mixed, PDF barcode step | 6 | 43.09 | 55.49 | 55.49 |
| Ordinary document previews | 8 | 598.54 | 1,033.25 | 1,033.25 |

### Missed targets

4 browser samples missed their size target. 2 results exceeded three seconds.

| Request | Items | Browser (ms) | API (ms) | Queue (ms) | Export (ms) | PDF barcode step (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| en standard | 1 | 3,198.50 | 2,345.44 | 4.80 | 1,152.97 | 36.02 |
| en custom | 1 | 1,092.20 | 923.24 | 5.46 | 637.00 | 16.49 |
| en standard | 100 | 3,725.80 | 3,293.81 | 8.50 | 2,173.30 | 140.60 |
| ar standard | 1 | 1,865.60 | 1,519.41 | 0.30 | 1,152.87 | 59.22 |

## Physical spaces

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with 8 logical CPUs.
The database used PostgreSQL 18.4. LLVM JIT was unavailable.
The API fixture had 105 Sites, 51,003 aggregations and 153,009 records.
The separate browser fixture had 78,524 spaces and 76,800 slots.
Chrome 159.0.8154.113 ran alone. The one-minute API host load ranged from
7.25 to 14.80 with a median of 9.43.
The runner removed all three databases.

| Operation | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API calls | 4,461 | 18.91 | 76.39 | 2,691.36 |
| Browser tab changes | 54 | 64.00 | 113.00 | 339.00 |
| API/denied/physical requests picklist pages | 3 | 30.05 | 31.41 | 31.41 |
| API/reader/physical requests picklist absent | 3 | 45.69 | 90.55 | 90.55 |
| API/reader/physical requests picklist number | 3 | 48.70 | 48.81 | 48.81 |
| API/reader/physical requests picklist pages | 30 | 66.05 | 81.75 | 82.54 |

No sample exceeded three seconds.

The comparison used the previous passing run in `.runtime/picklist-processing-20261226/spaces/summary.json`.
The comparison failed. These seven operations exceeded both limits.
Each median increased by at least 50 ms and at least 30%.

| Operation | Earlier median (ms) | New median (ms) | Increase (ms) |
| --- | ---: | ---: | ---: |
| API/reader/Packing preview | 223.16 | 347.00 | 123.84 |
| API/reader/Packing save | 189.36 | 278.49 | 89.13 |
| API/reader/physical requests advance details | 55.39 | 111.07 | 55.68 |
| API/reader/physical requests non_receipt selection | 53.87 | 145.16 | 91.29 |
| API/reader/physical requests receive selection | 61.11 | 130.18 | 69.07 |
| API/reader/physical requests resend_ack selection | 53.13 | 146.91 | 93.78 |
| API/reader/six-box placement preview | 106.50 | 168.28 | 61.78 |

## General search

One client ran 3 repetitions on macOS-15.6.1-arm64-arm-64bit with eight logical
CPUs and PostgreSQL 18.4. The one-minute load ranged from
5.79 to 12.85. The median was 9.56. LLVM JIT was unavailable.
There was no JIT compilation time. The fixture contained 51,003
aggregations, 153,009 records, 306,018 text chunks and 175,282 audit
events. The page size was 100 and the result limit was 1,000. This
run used the existing workload. It excluded the separate storage stress test.
The host also ran setup tasks and the short socket check during the search run.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 50.85 | 874.50 | 2,564.30 |
| Tab results | 684 | 119.85 | 623.60 | 3,584.20 |
| Audit history | 42 | 73.81 | 98.59 | 160.72 |
| Global Search page | 18 | 506.50 | 2,768.80 | 2,768.80 |
| Child aggregations | 339 | 140.20 | 178.50 | 279.00 |
| Contained records | 273 | 110.90 | 188.50 | 392.70 |
| Activity | 18 | 14.42 | 180.37 | 180.37 |
| All search samples | 1,566 | 116.90 | 487.50 | 3,584.20 |

The timing check failed. Two samples exceeded three seconds.

| Data file | Resource | Case | Page | Run | Time (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| reader-tab-cache-results | records | broad_combined | 1 | 1 | 3,584.20 |
| reader-tab-cache-results | records | broad_content | 1 | 2 | 3,109.90 |

The runner removed the disposable database. The local `general/` directory
contains the criteria, expected counts, identifiers, scores, plans, timings,
host samples and cleanup record. There was no change to search code.
