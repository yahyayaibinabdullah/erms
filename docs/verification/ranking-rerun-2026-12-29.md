# Global Search comparison after the compiler tests

29 December 2026, local time (UTC+04:00)

This run checks FTS-65 and FTS-66 in [revision 0.51](../../specs/full-text-search.md).
The [test procedure](../search-performance.md#paired-global-search-ranking-check)
uses the same memory setting for both queries. The original files matched
commit `6e665472`. The tests used separate disposable PostgreSQL 18.4
servers on the same eight-core Mac with 24 GiB of memory. One server
ran at a time. There was no delay after setup. The server used 128 MB
of shared buffers. JIT was unavailable. Compilation time was zero.

## Results

With 16 MB on both versions, the revised SQL reduced the median response
time in all four comparisons. The change was largest for large text
with one session. The revised SQL also used less median database CPU time
in each comparison. These measurements apply to this host and these data.

| Data | Sessions | Original median (ms) | Revised median (ms) | Reduction | Reduction in median rank CPU | Rounds faster out of 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard | 1 | 1,880.3 | 1,749.1 | 7.0% | 7.5% | 5 |
| Standard | 2 | 2,424.8 | 2,322.6 | 4.2% | 7.1% | 3 |
| Large text | 1 | 2,073.5 | 1,723.6 | 16.9% | 18.1% | 8 |
| Large text | 2 | 2,712.4 | 2,448.1 | 9.7% | 9.8% | 6 |

The medians use individual requests. The last column compares the median
of each round. With two standard sessions, the revised SQL was faster
in three rounds. It was slower by less than 1% in three of the other
five rounds. The response time benefit varied between rounds.

All 2,018 single-client checks and all 48 standard comparison requests
met the time limit. The simultaneous large-text comparison **failed the
three-second limit**. The original SQL exceeded it six times in 16 requests.
The revised SQL exceeded it twice in 16 requests. Both versions passed
all eight large-text requests with one session.

| SQL | Round | First session (ms) | Second session (ms) | One-minute load |
| --- | ---: | ---: | ---: | ---: |
| Original | 1 | 3,103.40 | 3,078.20 | 4.5 |
| Original | 7 | 3,258.49 | 3,260.04 | 5.8 |
| Original | 8 | 3,688.73 | 3,720.33 | 6.6 |
| Revised | 8 | 3,195.59 | 3,193.76 | 6.6 |

In the last round, both revised requests spent 3.109 seconds in ranking.
The database used 2.608 and 2.632 seconds of CPU time for that step.
The difference includes waits and time when the process did not run.
Of 58 samples, 53 showed no PostgreSQL wait. Three showed data file
reads and two showed waits for I/O completion. None showed a lock wait. The four comparison plans had no temporary block reads or
writes. There is no evidence here that a higher memory limit would
remove the two overruns.

The host samples showed no active Nexa compiler job. Other processes
remained active. The samples for the two revised overruns included
Defender, browser and backup activity. Defender used a median of 145%
CPU during those requests. The samples cannot establish how much delay
any one process caused. Both versions used the same host and server
in each comparison. Background activity still varied between requests.

## How to read the comparison

The two gates used the revised implementation and one client. The
standard gate used the API test client. The large-text gate used local
HTTP with actual plan capture. The gates included initial submissions,
subsequent pages, empty matches, selective queries and denied access.
The standard gate also checked saved searches, record and aggregation
filters, hierarchy pages, activity and audit results. The limit for
each interactive response was 3,000 ms. All measurements include the
first request. The tables use the nearest rank for p95.

After each gate the API test client compared two SQL versions on that
same database. Each submitted `common OR universal` for records and
aggregations with a new tab and a 25-item page. The reader could see
all 204,012 matches. Each version ran first in four of eight rounds.
The two-session test used two separate logins for the same reader.
The requests overlapped on distinct database connections. Comparison
within each profile reduces the effect of changes in host load.
The host load could still change between requests.

Both versions had to produce identical first-page details and totals,
1,000 identical ordered cache entries and the same extra row. PostgreSQL
checked access before the cap. Each fixture had 51,003 aggregations,
153,009 records and 153,009 files. The standard data had 306,018 chunks.
The large-text data had 180,630 LZ4 chunks. In that fixture, 151,470 files
had one chunk, 1,386 had ten and 153 had 100.

The operator supplied `--work-mem-mb 16` to the private server launcher.
Both versions used that setting for the full session. The API no longer
sets a ranking memory value. The test left the persistent settings unchanged.
Rank and CPU show the median duration of the ranking step and
the median CPU time of its PostgreSQL process. RSS is the highest sampled
resident memory of one backend. It includes shared pages. Load is the
median one-minute load at the start of requests. The plans ran after
response timing. PostgreSQL counts blocks of 8 KiB. A shared read can
come from the operating system cache.

The last response table for each comparison retains every time in
milliseconds. The two session columns show simultaneous requests.

## Standard data

### Single-client gate

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All search checks | 1,590 | 100.65 | 399.10 | 2,536.40 |
| Ranked full-text search | 192 | 56.95 | 847.70 | 2,536.40 |
| Records and saved searches | 354 | 122.35 | 852.40 | 1,771.30 |
| Aggregations and saved searches | 354 | 88.30 | 377.50 | 665.30 |
| Child aggregations | 339 | 125.40 | 178.40 | 273.40 |
| Contained records | 273 | 93.50 | 175.80 | 251.30 |
| Global Search, first page | 12 | 1,197.70 | 2,025.90 | 2,025.90 |
| Global Search, cached page | 6 | 22.90 | 30.00 | 30.00 |
| Aggregation activity | 18 | 11.06 | 148.31 | 148.31 |
| Audit trail | 42 | 58.96 | 81.71 | 86.89 |

All requests met the time limit.

### Initial page comparison

| SQL and work_mem | Sessions | n | Median (ms) | p95 (ms) | Max (ms) | Over 3 s | Rank (ms) | CPU (ms) | Peak RSS (MiB) | Load |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, 16 MB | 1 | 8 | 1,880.3 | 2,095.3 | 2,095.3 | 0 | 1,856.4 | 1,842.8 | 686.2 | 6.6 |
| Revised, 16 MB | 1 | 8 | 1,749.1 | 1,992.1 | 1,992.1 | 0 | 1,729.0 | 1,704.5 | 692.1 | 6.4 |
| Original, 16 MB | 2 | 16 | 2,424.8 | 2,789.2 | 2,789.2 | 0 | 2,390.7 | 2,298.9 | 725.1 | 6.4 |
| Revised, 16 MB | 2 | 16 | 2,322.6 | 2,505.8 | 2,505.8 | 0 | 2,290.6 | 2,135.5 | 720.6 | 6.4 |

| SQL and work_mem | Temporary blocks read | Temporary blocks written | Temporary MiB written | Shared hits | Shared reads |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 16 MB | 0 | 0 | 0.0 | 168,681 | 103,408 |
| Revised, 16 MB | 0 | 0 | 0.0 | 168,832 | 103,245 |

| SQL | Sessions | Round | First session (ms) | Second session (ms) |
| --- | ---: | ---: | ---: | ---: |
| Original | 1 | 1 | 2,095.31 | — |
| Original | 1 | 2 | 1,906.02 | — |
| Original | 1 | 3 | 1,734.36 | — |
| Original | 1 | 4 | 2,070.00 | — |
| Original | 1 | 5 | 1,837.26 | — |
| Original | 1 | 6 | 1,854.54 | — |
| Original | 1 | 7 | 1,846.00 | — |
| Original | 1 | 8 | 1,946.07 | — |
| Revised | 1 | 1 | 1,763.36 | — |
| Revised | 1 | 2 | 1,590.11 | — |
| Revised | 1 | 3 | 1,734.75 | — |
| Revised | 1 | 4 | 1,730.48 | — |
| Revised | 1 | 5 | 1,981.03 | — |
| Revised | 1 | 6 | 1,587.98 | — |
| Revised | 1 | 7 | 1,992.12 | — |
| Revised | 1 | 8 | 1,776.59 | — |
| Original | 2 | 1 | 2,372.09 | 2,399.95 |
| Original | 2 | 2 | 2,788.35 | 2,789.25 |
| Original | 2 | 3 | 2,537.26 | 2,507.95 |
| Original | 2 | 4 | 2,306.85 | 2,310.92 |
| Original | 2 | 5 | 2,327.83 | 2,331.80 |
| Original | 2 | 6 | 2,449.68 | 2,450.47 |
| Original | 2 | 7 | 2,500.37 | 2,500.58 |
| Original | 2 | 8 | 2,305.22 | 2,278.07 |
| Revised | 2 | 1 | 2,423.15 | 2,422.69 |
| Revised | 2 | 2 | 2,305.19 | 2,304.95 |
| Revised | 2 | 3 | 2,173.12 | 2,173.83 |
| Revised | 2 | 4 | 2,457.68 | 2,454.21 |
| Revised | 2 | 5 | 2,340.03 | 2,340.90 |
| Revised | 2 | 6 | 2,165.53 | 2,162.51 |
| Revised | 2 | 7 | 2,504.76 | 2,505.77 |
| Revised | 2 | 8 | 2,296.40 | 2,296.05 |

### Host samples

| Phase | n | Median load | Defender median CPU (%) | Defender max CPU (%) |
| --- | ---: | ---: | ---: | ---: |
| Setup | 60 | 5.4 | 129.0 | 275.0 |
| Gate and plans | 271 | 5.6 | 96.7 | 237.2 |
| Paired HTTP | 64 | 6.4 | 105.6 | 228.4 |
| Final plans and cleanup | 8 | 6.2 | 64.5 | 167.8 |

## Large text data

### Single-client gate

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All large-text checks | 428 | 75.74 | 847.54 | 2,601.22 |
| reader / first page | 51 | 202.52 | 2,528.35 | 2,601.22 |
| reader / cached page | 360 | 59.92 | 188.06 | 264.42 |
| denied / first page | 17 | 76.01 | 1,413.68 | 1,413.68 |

All requests met the time limit.

### Initial page comparison

| SQL and work_mem | Sessions | n | Median (ms) | p95 (ms) | Max (ms) | Over 3 s | Rank (ms) | CPU (ms) | Peak RSS (MiB) | Load |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, 16 MB | 1 | 8 | 2,073.5 | 2,263.9 | 2,263.9 | 0 | 2,012.7 | 1,991.6 | 716.2 | 4.8 |
| Revised, 16 MB | 1 | 8 | 1,723.6 | 1,871.9 | 1,871.9 | 0 | 1,668.9 | 1,631.4 | 649.0 | 4.7 |
| Original, 16 MB | 2 | 16 | 2,712.4 | 3,720.3 | 3,720.3 | 6 | 2,646.0 | 2,445.7 | 747.9 | 5.0 |
| Revised, 16 MB | 2 | 16 | 2,448.1 | 3,195.6 | 3,195.6 | 2 | 2,376.7 | 2,206.5 | 754.8 | 5.1 |

| SQL and work_mem | Temporary blocks read | Temporary blocks written | Temporary MiB written | Shared hits | Shared reads |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 16 MB | 0 | 0 | 0.0 | 168,522 | 136,350 |
| Revised, 16 MB | 0 | 0 | 0.0 | 168,687 | 136,173 |

| SQL | Sessions | Round | First session (ms) | Second session (ms) |
| --- | ---: | ---: | ---: | ---: |
| Original | 1 | 1 | 2,263.90 | — |
| Original | 1 | 2 | 1,992.04 | — |
| Original | 1 | 3 | 2,102.97 | — |
| Original | 1 | 4 | 1,882.73 | — |
| Original | 1 | 5 | 2,080.77 | — |
| Original | 1 | 6 | 2,066.16 | — |
| Original | 1 | 7 | 2,114.24 | — |
| Original | 1 | 8 | 1,978.17 | — |
| Revised | 1 | 1 | 1,871.86 | — |
| Revised | 1 | 2 | 1,789.39 | — |
| Revised | 1 | 3 | 1,663.41 | — |
| Revised | 1 | 4 | 1,683.15 | — |
| Revised | 1 | 5 | 1,680.37 | — |
| Revised | 1 | 6 | 1,787.95 | — |
| Revised | 1 | 7 | 1,632.90 | — |
| Revised | 1 | 8 | 1,764.02 | — |
| Original | 2 | 1 | 3,103.40 | 3,078.20 |
| Original | 2 | 2 | 2,448.93 | 2,442.70 |
| Original | 2 | 3 | 2,281.50 | 2,298.29 |
| Original | 2 | 4 | 2,833.09 | 2,833.91 |
| Original | 2 | 5 | 2,591.67 | 2,582.25 |
| Original | 2 | 6 | 2,319.48 | 2,319.72 |
| Original | 2 | 7 | 3,258.49 | 3,260.04 |
| Original | 2 | 8 | 3,688.73 | 3,720.33 |
| Revised | 2 | 1 | 2,471.72 | 2,458.67 |
| Revised | 2 | 2 | 2,355.46 | 2,351.90 |
| Revised | 2 | 3 | 2,414.93 | 2,414.89 |
| Revised | 2 | 4 | 2,431.40 | 2,437.51 |
| Revised | 2 | 5 | 2,323.77 | 2,318.75 |
| Revised | 2 | 6 | 2,575.42 | 2,576.60 |
| Revised | 2 | 7 | 2,707.62 | 2,727.21 |
| Revised | 2 | 8 | 3,195.59 | 3,193.76 |

### Host samples

| Phase | n | Median load | Defender median CPU (%) | Defender max CPU (%) |
| --- | ---: | ---: | ---: | ---: |
| Setup | 115 | 5.5 | 108.7 | 241.5 |
| Gate and plans | 117 | 5.1 | 102.5 | 235.1 |
| Paired HTTP | 69 | 4.9 | 115.0 | 209.2 |
| Final plans and cleanup | 10 | 6.7 | 113.2 | 234.9 |

## Earlier run

Before the change to the memory policy, a separate standard run finished
on the same Mac. Its single-client gate had 1,590 responses. The median
was 102.00 ms, p95 was 422.90 ms and the maximum was 2,060.90 ms.

The earlier comparison had four variants and four rounds. Two of its
48 responses exceeded three seconds. Both used the original SQL with
4 MB and two simultaneous sessions. They took 3,279.6 and 3,283.9 ms.
All 16 MB responses met the limit. The request settings differed from
the new run, so the two runs have separate results.

The earlier large-text run stopped during setup when the memory policy
changed. It had no timed requests. Both earlier databases were dropped.
See `.runtime/ranking-quiet-20261229-1UE6CI/search-table.md` and the
two cleanup records in that directory.

A separate attempt used the `PGOPTIONS` environment variable. The
connection for plan capture showed 16 MB. The API pool supplies its
own UTC options, so this attempt did not prove the API used 16 MB.
The standard gate had 1,590 responses. Its median was 110.80 ms,
p95 was 538.00 ms and the maximum was 2,572.90 ms. Its 48 comparison
requests all met the time limit. The large-text setup stopped before
timing. Both databases were dropped. The files are in
`.runtime/ranking-session-20261229-tWN4Ge/`. The results above exclude
this attempt.

## Verification

The API pool and the separate connection for plan capture both reported
16 MB before the paired tests. A separate check through the standard
test pool returned 16,384 kB with source `command line`.
The launcher accepted the memory value as a command argument for the
private PostgreSQL server. The test shell cleared `PGOPTIONS`.
It did not edit a configuration file or a database or role default.

Both SQL versions kept the same ordered IDs and scores as the earlier
run. Both broad plans read all eligible resources to preserve the ranking
and permission checks. The standard data produced 153,009 permitted file
mappings and 306,018 chunk scores in one pass each. The revised plan
reduced the estimated width of a live record from 47 to 45 bytes.
The selective records query used the document, file name and chunk GIN
indexes. It processed 37 permitted files and 74 chunk scores once.

The test checked all 68 actual large-text ranking plans. Each file map
and chunk score calculation ran at most once per query. The largest
calculation scored 180,630 chunks. None of the 68 plans used temporary
blocks. All 16 uncapped membership checks passed. Both versions returned
the same first pages, totals, ordered cache entries and extra row.

An independent agent reviewed the final SQL, test settings and execution
plans. The agent found no blocking issue. Each broad query scanned the
large grant tables once. The rare and empty cases used the vector GIN
indexes. A page join filtered 25,000 row pairs. A separate page query
read 100 stored rows 100 times. Both operations use a bounded set of
page data. Neither repeats the full scoring step.

The first test with client settings did not verify the pool value. The final test
sets the value at server startup and checks both connections. The final
review confirmed the checks, the ordered rows and the timing exceptions.

The default server passed all 24 tests in `test_search_execution.py`.
A separate 16 MB server passed all 47 tests in that suite,
`test_search_candidate_indexes.py` and `test_global_search_page_batch.py`.
Each run reported two dependency deprecation warnings. These checks
covered explicit memory settings, nested calls, failures, rollback,
connection reuse, ranking and page details. The two search tests and
the two regression runs each used a new database. All four databases
were dropped. Each server reported no test databases before shutdown.

The raw local evidence is in `.runtime/ranking-server-20261229-PVfD03/`.
The `search` and `large` folders include `environment.json`,
`before-hashes.json`, `results.json`, `paired-http.json`, `paired-rows.json`,
`paired-*-plan.json`, expected results, execution plans, host samples
and `cleanup.json`. The earlier reports and all failed response times
remain available.
