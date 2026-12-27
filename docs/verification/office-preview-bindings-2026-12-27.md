# PDF.js preview benchmarks, 27 December 2026

The [approved rollout and new results](office-preview-deployment-2026-12-27.md)
supersede the recommendations below. This report records the earlier trials.

## Recommendation

Keep the current command converter as the default on Linux.
Consider a limited macOS trial of embedded PyUNO for Word and Excel.
Keep the command converter available for fallback.
Test PowerPoint under steady load on a dedicated host before you change its default.
Keep the default pool at two workers for now.
Wathiq still uses the existing converter for record previews.

In each trial, three people opened a Word file, an Excel workbook and a PowerPoint deck at the same time.
The table gives the median number of seconds from the first click until all three first pages were ready.
A negative change means a shorter wait with PyUNO.

| System | Office workers | Command | PyUNO | Change | PyUNO faster in paired rounds |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS | 2 | 5.53 | 4.85 | −12.4% | 5 of 6 |
| macOS | 3 | 7.10 | 5.37 | −24.4% | 4 of 6 |
| Linux | 2 | 3.74 | 4.45 | +18.9% | 1 of 6 |
| Linux repeat | 2 | 6.49 | 7.29 | +12.4% | 3 of 6 |
| Linux | 3 | 12.70 | 11.47 | −9.6% | 3 of 6 |

In all five trials the slowest PyUNO batch took longer than the slowest command batch.
The Linux results come from a container on the same Mac. Confirm them on the target server
before changing the Linux installation.

## Verification and timing exceptions

Five complete trials verified 420 opens. These included 360 measured opens and 60 warm-ups.
Each method produced the expected number of pages without a retry or a fallback.
For each file on each platform, PDF.js returned the same page boxes, rotation,
text and text positions on every page. The test also compared the rendered pixels
on the first and last pages. All these comparisons matched.
The test did not compare the pixels of intermediate pages or require identical PDF bytes.

In all 60 measured simultaneous batches the browser operations overlapped.
The test observed two concurrent exports in all 36 batches with two workers.
It observed three concurrent exports in all 24 batches with three workers.
The largest measured difference between the first and last click was 21.8 ms.

The [timing file](office-preview-bindings-2026-12-27.csv) contains every open.
A value of 1 in `over_3000_ms` identifies each first page that took more than three seconds.
Round 0 identifies the warm-ups. Their times are separate from the statistics below.
The `all_ready_ms` field repeats the batch time for each member of a batch.
Use one row per batch when you calculate group statistics.

| System | Workers | Measured opens per method | Command over 3 s | PyUNO over 3 s |
| --- | ---: | ---: | ---: | ---: |
| macOS | 2 | 36 | 22 | 14 |
| macOS | 3 | 36 | 17 | 13 |
| Linux | 2 | 36 | 7 | 9 |
| Linux repeat | 2 | 36 | 11 | 13 |
| Linux | 3 | 36 | 21 | 21 |
| Total | | 180 | 78 | 70 |

Another 12 command and 11 PyUNO warm-ups exceeded three seconds.
The [partial trial](office-preview-bindings-2026-12-27-partial.csv) is separate.
It has 51 completed opens, of which 33 exceeded three seconds.
There were two additional exports without a complete browser timing.
Selenium lost its reference to the PowerPoint Preview button before the third click.
The test stopped. The replacement trial ran from the start with the same configuration.
Only the complete trial is in the three-worker Linux comparison.

In the detailed tables, trial numbers start at 1 for each system and worker count.
Linux 2 with two workers identifies the repeat.

## What the measurements show

On the Mac, embedded PyUNO reduced the median time to the first page for all three formats.
With two workers, it also reduced the median wait for a worker for the concurrent Excel file
from 833 ms to 130 ms. In these batches, Word finished before Excel and usually released a worker for it.
The median time for the group to see all three first pages fell by 12.4% with two workers.
It fell by 24.4% with three workers. The maximum went up in both comparisons.

In both Linux trials with two workers, single-user results were close for most formats.
With three users, the median time for the group increased by 18.9% in the first trial
and 12.4% in the repeat. The slowest opens clustered at the end of the two trials.
The repeat used a new container, a new database and new browsers.

During round 6 of the Linux repeat, the PowerPoint preview took 38,597 ms with PyUNO.
The queue took 1.18 ms and the Office export took 36,488.8 ms.
In the time interval around these simultaneous exports, the container used 3.91 of
its four CPU equivalents. Linux limited CPU use in 337 of 382 quota periods.
At least one task waited for CPU time during about 44% of this interval.
The maximum sampled container memory use in the trial was about 4.11 GiB.
The container recorded no memory limit or out-of-memory events.
The command method also slowed in this round. Its PowerPoint preview took 17,616 ms.

With three Linux workers, the median group time fell by 9.6% with PyUNO.
The two methods each won three of the six rounds. The maximum rose from 19.08 to 23.37 seconds.
In the slowest PyUNO batch, Linux limited CPU use in 171 of 233 quota periods.
The maximum sampled container memory use was 4.09 GiB. There were no memory limit events.

These counters cover all processes in the container. They show CPU contention.
They cannot identify which process caused it or separate it from load on the host.
The two methods ran at different times, so changes in available CPU can affect either result.
Use the paired measurements to assess a method on each platform.
Use care when you compare worker counts from separate trials.

## Startup and cleanup

The first Linux setup attempt stopped before any preview. Both workers exited during startup.
The runner removed its test database. A separate startup check reproduced exit 134
with both the normal picklist script and the preview test script.
The failure occurred with the application virtual environment first on `PATH`.
Both scripts started with the system path. All measured Linux runs used the absolute path
to the application Python executable, as in [run-api.sh](../../run-api.sh).
The check identifies a startup condition on this installation. It does not establish
the internal cause of the LibreOffice process exit.

The runner checked for zero preview headers and file chunks after the browsers closed.
It checked worker process IDs before and after the previews.
Each pool stopped and removed its temporary profiles.
The runner removed all test databases, including the database for the failed setup.
The tests did not use the demo or demo6 databases.

## Time to the first page

Each row has six measured opens per method. All times are in milliseconds.
With six observations the nearest-rank p95 equals the maximum.
The last column counts the rounds in which PyUNO was faster.

| System and trial | Workers | Users | File | Command median | p95 / max | PyUNO median | p95 / max | Median change | Faster rounds |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Linux 1 | 2 | 1 | DOCX | 415.5 | 472.0 | 422.5 | 485.0 | +1.7% | 3 |
| Linux 1 | 2 | 1 | XLSX | 1,118.0 | 1,306.0 | 1,150.5 | 1,287.0 | +2.9% | 3 |
| Linux 1 | 2 | 1 | PPTX | 2,633.0 | 2,984.0 | 2,513.0 | 2,880.0 | -4.6% | 4 |
| Linux 1 | 2 | 3 | DOCX | 1,099.0 | 1,284.0 | 1,330.0 | 7,142.0 | +21.0% | 1 |
| Linux 1 | 2 | 3 | XLSX | 2,214.0 | 4,941.0 | 2,557.5 | 12,671.0 | +15.5% | 2 |
| Linux 1 | 2 | 3 | PPTX | 3,733.5 | 10,310.0 | 4,441.0 | 16,423.0 | +19.0% | 1 |
| Linux 2 | 2 | 1 | DOCX | 452.0 | 548.0 | 382.0 | 589.0 | -15.5% | 4 |
| Linux 2 | 2 | 1 | XLSX | 1,258.0 | 1,352.0 | 1,182.5 | 1,246.0 | -6.0% | 5 |
| Linux 2 | 2 | 1 | PPTX | 2,844.0 | 3,710.0 | 2,873.0 | 3,089.0 | +1.0% | 3 |
| Linux 2 | 2 | 3 | DOCX | 1,188.0 | 2,943.0 | 1,123.5 | 9,364.0 | -5.4% | 2 |
| Linux 2 | 2 | 3 | XLSX | 3,023.0 | 9,378.0 | 3,352.0 | 25,663.0 | +10.9% | 3 |
| Linux 2 | 2 | 3 | PPTX | 6,489.5 | 17,616.0 | 7,293.5 | 38,597.0 | +12.4% | 3 |
| Linux 1 | 3 | 1 | DOCX | 536.0 | 914.0 | 548.0 | 876.0 | +2.2% | 5 |
| Linux 1 | 3 | 1 | XLSX | 1,677.0 | 2,332.0 | 1,487.5 | 2,862.0 | -11.3% | 2 |
| Linux 1 | 3 | 1 | PPTX | 3,949.5 | 4,722.0 | 4,472.5 | 7,107.0 | +13.2% | 1 |
| Linux 1 | 3 | 3 | DOCX | 2,784.0 | 5,178.0 | 3,501.0 | 7,132.0 | +25.8% | 4 |
| Linux 1 | 3 | 3 | XLSX | 6,656.0 | 9,492.0 | 6,709.0 | 13,032.0 | +0.8% | 3 |
| Linux 1 | 3 | 3 | PPTX | 12,695.0 | 19,075.0 | 11,472.0 | 23,374.0 | -9.6% | 3 |
| macOS 1 | 2 | 1 | DOCX | 1,134.5 | 2,062.0 | 533.0 | 1,146.0 | -53.0% | 5 |
| macOS 1 | 2 | 1 | XLSX | 3,161.0 | 4,205.0 | 1,987.5 | 3,086.0 | -37.1% | 6 |
| macOS 1 | 2 | 1 | PPTX | 5,102.5 | 7,045.0 | 4,086.5 | 7,003.0 | -19.9% | 4 |
| macOS 1 | 2 | 3 | DOCX | 1,303.0 | 2,843.0 | 774.5 | 1,927.0 | -40.6% | 6 |
| macOS 1 | 2 | 3 | XLSX | 3,837.0 | 5,930.0 | 2,447.0 | 4,960.0 | -36.2% | 6 |
| macOS 1 | 2 | 3 | PPTX | 5,531.0 | 7,660.0 | 4,845.5 | 7,842.0 | -12.4% | 5 |
| macOS 1 | 3 | 1 | DOCX | 858.0 | 1,020.0 | 421.0 | 585.0 | -50.9% | 6 |
| macOS 1 | 3 | 1 | XLSX | 1,772.5 | 2,145.0 | 1,220.5 | 1,516.0 | -31.1% | 6 |
| macOS 1 | 3 | 1 | PPTX | 3,878.5 | 4,291.0 | 3,346.5 | 3,559.0 | -13.7% | 6 |
| macOS 1 | 3 | 3 | DOCX | 1,686.5 | 2,491.0 | 739.5 | 3,325.0 | -56.2% | 4 |
| macOS 1 | 3 | 3 | XLSX | 4,007.0 | 4,726.0 | 2,364.5 | 8,517.0 | -41.0% | 4 |
| macOS 1 | 3 | 3 | PPTX | 7,095.5 | 8,176.0 | 5,365.0 | 11,772.0 | -24.4% | 4 |

## Simultaneous opens

The timer starts at the first click. It stops when all three first pages are ready.
Each row has six measured batches. All times are in milliseconds.

| System and trial | Workers | Method | Median | p95 / max | Rounds 1 to 6 |
| --- | ---: | --- | ---: | ---: | --- |
| Linux 1 | 2 | command | 3,740.5 | 10,310 | 3837, 3064, 3441, 3644, 4196, 10310 |
| Linux 1 | 2 | pyuno | 4,447.5 | 16,423 | 5062, 3833, 3579, 3192, 14543, 16423 |
| Linux 2 | 2 | command | 6,490.5 | 17,616 | 4168, 5146, 5673, 7308, 11319, 17616 |
| Linux 2 | 2 | pyuno | 7,294.0 | 38,597 | 4123, 4539, 7668, 6920, 31124, 38597 |
| Linux 1 | 3 | command | 12,695.0 | 19,081 | 11020, 10172, 8568, 14370, 16276, 19081 |
| Linux 1 | 3 | pyuno | 11,473.5 | 23,374 | 23374, 18280, 9039, 11825, 11122, 10181 |
| macOS 1 | 2 | command | 5,531.5 | 7,661 | 7661, 5528, 6652, 5135, 5014, 5535 |
| macOS 1 | 2 | pyuno | 4,846.5 | 7,844 | 7844, 5456, 4565, 5128, 4513, 3929 |
| macOS 1 | 3 | command | 7,097.5 | 8,176 | 7131, 7786, 8176, 7064, 6758, 4839 |
| macOS 1 | 3 | pyuno | 5,366.5 | 11,777 | 5128, 5605, 11777, 7168, 4096, 4483 |

## Conversion times

Each column gives the median in milliseconds for six opens.
Queue time includes the transfer to the worker.
Export time includes the Office import and PDF export.
It excludes workbook preparation, PDF transfer and browser rendering.

| System and trial | Workers | Users | File | Command queue | Command export | PyUNO queue | PyUNO export |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Linux 1 | 2 | 1 | DOCX | 0.15 | 122.62 | 0.27 | 130.09 |
| Linux 1 | 2 | 1 | XLSX | 0.24 | 777.17 | 0.19 | 789.65 |
| Linux 1 | 2 | 1 | PPTX | 0.19 | 2,268.47 | 0.18 | 2,180.05 |
| Linux 1 | 2 | 3 | DOCX | 0.63 | 374.33 | 1.30 | 434.34 |
| Linux 1 | 2 | 3 | XLSX | 254.09 | 1,287.89 | 209.26 | 1,678.43 |
| Linux 1 | 2 | 3 | PPTX | 0.33 | 3,292.78 | 0.98 | 3,534.26 |
| Linux 2 | 2 | 1 | DOCX | 0.18 | 147.50 | 0.14 | 101.68 |
| Linux 2 | 2 | 1 | XLSX | 0.15 | 903.03 | 0.15 | 844.11 |
| Linux 2 | 2 | 1 | PPTX | 0.15 | 2,493.24 | 0.14 | 2,524.85 |
| Linux 2 | 2 | 3 | DOCX | 0.49 | 326.23 | 1.00 | 369.05 |
| Linux 2 | 2 | 3 | XLSX | 248.90 | 2,036.33 | 258.27 | 2,275.16 |
| Linux 2 | 2 | 3 | PPTX | 0.96 | 5,935.87 | 0.94 | 6,415.22 |
| Linux 1 | 3 | 1 | DOCX | 0.45 | 187.11 | 0.54 | 160.76 |
| Linux 1 | 3 | 1 | XLSX | 0.24 | 1,229.57 | 0.33 | 1,072.22 |
| Linux 1 | 3 | 1 | PPTX | 0.26 | 3,452.16 | 0.30 | 3,982.40 |
| Linux 1 | 3 | 3 | DOCX | 1.76 | 981.91 | 2.06 | 1,499.38 |
| Linux 1 | 3 | 3 | XLSX | 1.28 | 4,817.55 | 2.46 | 4,497.05 |
| Linux 1 | 3 | 3 | PPTX | 1.69 | 11,232.83 | 7.15 | 10,284.99 |
| macOS 1 | 2 | 1 | DOCX | 0.84 | 804.11 | 0.54 | 245.94 |
| macOS 1 | 2 | 1 | XLSX | 0.70 | 2,531.85 | 0.48 | 1,483.92 |
| macOS 1 | 2 | 1 | PPTX | 0.54 | 4,676.60 | 1.74 | 3,769.86 |
| macOS 1 | 2 | 3 | DOCX | 0.29 | 915.92 | 0.33 | 252.40 |
| macOS 1 | 2 | 3 | XLSX | 832.58 | 2,490.67 | 130.46 | 1,742.64 |
| macOS 1 | 2 | 3 | PPTX | 0.36 | 5,142.09 | 0.20 | 4,485.40 |
| macOS 1 | 3 | 1 | DOCX | 0.39 | 631.85 | 0.25 | 206.94 |
| macOS 1 | 3 | 1 | XLSX | 0.23 | 1,416.05 | 0.20 | 907.01 |
| macOS 1 | 3 | 1 | PPTX | 0.23 | 3,563.31 | 0.17 | 3,092.28 |
| macOS 1 | 3 | 3 | DOCX | 0.68 | 1,072.63 | 1.30 | 300.88 |
| macOS 1 | 3 | 3 | XLSX | 0.34 | 3,233.02 | 0.21 | 1,723.20 |
| macOS 1 | 3 | 3 | PPTX | 0.42 | 6,623.49 | 0.55 | 4,960.60 |

## Test conditions

The test used one Apple M2 Mac with eight CPU cores and 24 GiB of RAM.
It ran one browser test suite at a time. The host also had normal background activity.
The Linux test used Docker Desktop on this Mac. The results apply to these two installations.
They do not establish a speed difference between operating systems.

| System | Browser | LibreOffice | Test environment |
| --- | --- | --- | --- |
| macOS 15.6.1, ARM64 | Chrome 159.0.8154.113 | 26.8.4.1 | Native application, API Python 3.11.9 |
| Debian 13.6, ARM64 | Chromium 156.0.8078.159 | 26.8.3.1 | 4 CPU quota, 6 GiB memory, 1 GiB shared memory, API Python 3.13.5 |

The Linux container ran PostgreSQL, the API, the WebUI, LibreOffice and the browsers.
It had no external network access or extra Linux capabilities.
Only the disposable Chromium launcher used `--no-sandbox` in this isolated container.
Do not use this browser option on a normal workstation.
The repeat with two Linux workers and the Linux trial with three workers also recorded
container CPU and memory counters each second.

The files were synthetic. The same three source files went to each installation.

| File | Bytes | Contents |
| --- | ---: | --- |
| Word DOCX | 37,361 | 200 pages with English and Arabic text |
| Excel XLSX | 123,948 | 40 sheets with formulas and charts, one page per sheet |
| PowerPoint PPTX | 106,098 | 60 slides with titles and tables |

Each test used the Wathiq record screen and the standard Preview button.
The timer ran from the click until PDF.js reported that it had rendered page one.
The browser checked the page state at 20 ms intervals.
The time includes Wathiq processing, file preparation, conversion, transfer and rendering.
A separate timer measured the queue and the Office export for each open.

The two methods used the same pool of running LibreOffice processes in each trial.
The command method sent `--convert-to pdf` to a running process through a new command client.
The test worker sent the file names over the existing private connection to embedded PyUNO.
It used the standard Writer, Calc and Impress PDF filters. It disabled document macros and link updates.
Both methods used the existing Wathiq spreadsheet preparation step.
The test excluded service startup and separate warm-up rounds. It required a new export for each click.

One account first opened each file in turn. Then three different accounts each opened a different file
in separate browsers at the same time. Each account had the same test role.
A barrier released the three clicks together. The file assignments rotated between accounts.
Each method ran first in three of the six measured rounds.
All three users opened the same set of files for each pair of tests.

The results cover these files and this workload only.
In particular, the test did not measure image-heavy slides, complex workbooks,
legacy Office formats, cold startup or a remote network.
The three-second reference is useful for identifying long waits.
These full document conversions are separate from the interactive list page tests.

## Reproduce the comparison

1. Create the [Word source](physical-picklist-embedded-2026-12-26.md#method-and-scope) and
   [generate the three files](../../tools/office_preview_benchmark/fixtures.py) once.
   Copy the same files to each system.
2. Install the normal API, WebUI and browser test dependencies.
   Install the matching LibreOffice Writer, Calc, Impress and Python script provider.
   Use the absolute path to the API Python executable. Keep the system search path.
3. Run the following command with an unused output directory.
   Run each test to completion before you start another test.
   Repeat with three workers. Use a separate output directory for each repeat.
   The runner creates a new database and removes it at the end.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_webui_integration.py \
  --browser chrome --browser-scope office-pool --office-compare \
  --office-fixtures .runtime/office-fixtures --office-workers 2 \
  --output .runtime/office-test-2
```

4. Use the [comparison report tool](../../tools/office_preview_benchmark/report_bindings.py)
   with the output directories in trial order. It checks the source hashes, accounts,
   worker identities, jobs, page checks and cleanup. It writes a new CSV file and prints the tables.

```sh
python3 tools/office_preview_benchmark/report_bindings.py \
  .runtime/office-samples.csv .runtime/office-test-2 .runtime/office-test-3
```

The [browser test](../../tools/office_preview_benchmark/browser.py) selects the method
in the disposable test directory before a group of clicks.
The original trial used a separate script in temporary profiles.
The current [test adapter](../../tools/office_preview_benchmark/bindings.py)
uses the [application script](../../backend/services/api/picklist_writer.py).
The normal Wathiq service has no method selector.
The existing `--office-service` test continues to use the deployed converter.
