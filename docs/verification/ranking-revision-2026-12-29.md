# Global Search ranking and memory, 29 December 2026

## Result

All 1,590 standard and 428 large-text gate requests met the three-second
limit. The separate comparisons show residual timing failures.
The revised two-session median decreased by 14.1% on the standard
corpus and 10.0% on the large-text corpus. All eight revised concurrent
standard requests exceeded three seconds. The revised large-text
comparison met the limit in all 12 requests.

The SQL change kept fewer intermediate rows. The statement memory
change eliminated temporary writes in both broad plans. Neither change
guarantees a response within three seconds on a busy host. Keep the
server cache setting for this Mac. Keep Defender active.

## Scope and method

This check covers FTS-65 and FTS-66 in [revision 0.50](../../specs/full-text-search.md).
The [earlier investigation](broad-ranking-2026-12-29.md) tested an extra
grouping step per file. The new query uses one group per record. It
retains each permitted file ID and its record ID for the score calculation.
It discards the status after the access filter. PostgreSQL can combine
single-use queries with their parent queries.

The test host had eight cores and 24 GiB of memory. It ran macOS 15.6.1
on Apple silicon. PostgreSQL 18.4 had no JIT support. Compilation time
was zero. Search also set JIT to off for the query. The two gates ran
in sequence. Each gate used a new database on its own local server.
Each used 128 MB of shared buffers, the default 4 MB of working memory
and 16 MB per operation during initial Global Search ranking. Hash
operations can use twice that allowance. There was no wait after setup.
Other applications remained active. Defender protection stayed on.

Both fixtures had 51,003 aggregations, 153,009 records and 153,009 files.
The first database had 306,018 chunks. The second had 180,630 LZ4 chunks.
Of these files, 151,470 had one chunk, 1,386 had ten and 153 had 100.
The broad query `common OR universal` matched 204,012 resources for
the reader. The API retained the first 1,000 hits in rank order.
The denied account received no protected results.

The limit was three seconds per response. Each gate used one client.
The standard gate included 10- and 25-item Global Search pages, 100-item
search pages, list filters, saved lists, activity, audit and hierarchy
checks. The large-text gate used a local HTTP server, 100-item pages
and actual ranking plans from `auto_explain`. The tables show all
overruns for these gates. Run numbers start at one. Positions are page
numbers for Global Search and row offsets for lists. The tables use
the nearest rank for p95.

## Standard gate

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All search checks | 1,590 | 102.35 | 478.90 | 2,571.60 |
| Ranked full-text search | 192 | 41.50 | 910.60 | 1,960.40 |
| Records and saved searches | 354 | 136.45 | 1,278.10 | 2,571.60 |
| Aggregations and saved searches | 354 | 94.45 | 429.10 | 758.50 |
| Child aggregations | 339 | 120.80 | 216.00 | 386.40 |
| Contained records | 273 | 93.10 | 167.70 | 347.10 |
| Global Search, first page | 12 | 1,388.00 | 2,456.20 | 2,456.20 |
| Global Search, cached page | 6 | 31.50 | 36.50 | 36.50 |
| Aggregation activity | 18 | 14.42 | 76.47 | 76.47 |
| Audit trail | 42 | 76.63 | 117.32 | 165.41 |

All requests met the time limit.

## Large-text gate

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All large-text checks | 428 | 101.75 | 976.88 | 2,711.25 |
| reader / first page | 51 | 240.42 | 2,552.61 | 2,711.25 |
| reader / cached page | 360 | 70.17 | 214.16 | 282.62 |
| denied / first page | 17 | 118.67 | 1,883.83 | 1,883.83 |

All requests met the time limit.

## Comparison on the same host

The [test procedure](../search-performance.md#paired-global-search-ranking-check)
used the same database and API process within each comparison. SHA-256
checks identified the previous three source files from `6e665472`.
Each test used an initial request for 25 items and a new tab ID.
Two sessions used separate logins for the same reader and a common start
signal. This is a concurrent request test. It does not simulate two
different access policies.

The four variants each ran in every test position once. Rank and CPU
are medians for the ranking step. CPU measures only the PostgreSQL
backend. RSS is the highest sampled resident memory of one backend.
It includes shared pages. Do not add these values across connections.
Load is the median one-minute host load at request start. Each plan
ran after the response timers. The block size was 8 KiB. The counters
measure PostgreSQL block activity. The operating system can cache it.
The last table for each corpus lists every timed response. A slash
separates the two simultaneous requests.

### Standard corpus

| SQL and work_mem | Sessions | n | Median (ms) | p95 (ms) | Max (ms) | Over 3 s | Rank (ms) | CPU (ms) | Peak RSS (MiB) | Load |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 1 | 4 | 2,621.3 | 4,067.1 | 4,067.1 | 1 | 2,589.4 | 2,447.2 | 426.4 | 14.5 |
| Revised, 4 MB | 1 | 4 | 2,782.1 | 4,031.6 | 4,031.6 | 1 | 2,751.8 | 2,534.5 | 383.4 | 13.1 |
| Original, 16 MB | 1 | 4 | 3,434.5 | 6,167.3 | 6,167.3 | 2 | 3,394.8 | 3,016.7 | 579.2 | 15.3 |
| Revised, 16 MB | 1 | 4 | 2,739.5 | 3,591.2 | 3,591.2 | 1 | 2,700.8 | 2,473.5 | 555.7 | 15.2 |
| Original, 4 MB | 2 | 8 | 3,946.6 | 4,219.1 | 4,219.1 | 8 | 3,902.8 | 3,490.6 | 613.3 | 12.2 |
| Revised, 4 MB | 2 | 8 | 3,531.0 | 4,121.1 | 4,121.1 | 8 | 3,487.9 | 3,139.5 | 643.7 | 12.3 |
| Original, 16 MB | 2 | 8 | 3,619.1 | 4,179.2 | 4,179.2 | 8 | 3,575.6 | 3,159.9 | 652.3 | 11.8 |
| Revised, 16 MB | 2 | 8 | 3,390.7 | 3,432.9 | 3,432.9 | 8 | 3,336.9 | 2,986.8 | 647.9 | 11.4 |

| SQL and work_mem | Temporary blocks read | Temporary blocks written | Temporary MiB written | Shared hits | Shared reads |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 9,902 | 11,519 | 90.0 | 168,703 | 103,386 |
| Revised, 4 MB | 9,582 | 10,762 | 84.1 | 168,785 | 103,292 |
| Original, 16 MB | 0 | 0 | 0.0 | 169,179 | 102,898 |
| Revised, 16 MB | 0 | 0 | 0.0 | 168,923 | 103,154 |

| SQL and work_mem | Sessions | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) | Run 4 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 1 | 2623.6 | 4067.1 | 2619.0 | 2444.6 |
| Revised, 4 MB | 1 | 2226.4 | 4031.6 | 2824.3 | 2739.9 |
| Original, 16 MB | 1 | 6167.3 | 3880.9 | 2988.2 | 2441.1 |
| Revised, 16 MB | 1 | 3591.2 | 2905.4 | 2573.5 | 2186.4 |
| Original, 4 MB | 2 | 3275.1 / 3275.9 | 3967.4 / 3967.6 | 4219.1 / 4216.3 | 3917.2 / 3925.8 |
| Revised, 4 MB | 2 | 3350.1 / 3351.4 | 4121.1 / 4120.6 | 3718.7 / 3710.5 | 3297.7 / 3302.6 |
| Original, 16 MB | 2 | 3689.8 / 3669.1 | 4178.1 / 4179.2 | 3478.4 / 3478.6 | 3569.1 / 3569.0 |
| Revised, 16 MB | 2 | 3380.3 / 3373.4 | 3359.7 / 3338.4 | 3419.7 / 3432.9 | 3401.1 / 3405.4 |

### Large-text corpus

| SQL and work_mem | Sessions | n | Median (ms) | p95 (ms) | Max (ms) | Over 3 s | Rank (ms) | CPU (ms) | Peak RSS (MiB) | Load |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 1 | 4 | 2,362.5 | 2,768.8 | 2,768.8 | 0 | 2,296.2 | 2,235.4 | 559.8 | 6.9 |
| Revised, 4 MB | 1 | 4 | 2,358.5 | 2,782.2 | 2,782.2 | 0 | 2,306.5 | 2,231.1 | 492.8 | 6.8 |
| Original, 16 MB | 1 | 4 | 2,463.4 | 2,763.6 | 2,763.6 | 0 | 2,403.6 | 2,240.9 | 649.9 | 6.9 |
| Revised, 16 MB | 1 | 4 | 2,112.7 | 2,288.7 | 2,288.7 | 0 | 2,051.5 | 2,028.5 | 593.9 | 6.9 |
| Original, 4 MB | 2 | 8 | 2,865.5 | 3,310.5 | 3,310.5 | 2 | 2,804.8 | 2,659.7 | 670.9 | 7.8 |
| Revised, 4 MB | 2 | 8 | 2,712.1 | 3,645.4 | 3,645.4 | 2 | 2,650.1 | 2,462.3 | 729.9 | 7.6 |
| Original, 16 MB | 2 | 8 | 2,576.6 | 3,519.6 | 3,519.6 | 2 | 2,499.0 | 2,335.6 | 721.5 | 7.3 |
| Revised, 16 MB | 2 | 8 | 2,578.4 | 2,796.0 | 2,796.0 | 0 | 2,506.9 | 2,320.5 | 667.3 | 8.0 |

| SQL and work_mem | Temporary blocks read | Temporary blocks written | Temporary MiB written | Shared hits | Shared reads |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 9,517 | 10,800 | 84.4 | 168,597 | 136,275 |
| Revised, 4 MB | 9,176 | 9,639 | 75.3 | 168,749 | 136,111 |
| Original, 16 MB | 0 | 0 | 0.0 | 169,163 | 135,697 |
| Revised, 16 MB | 0 | 0 | 0.0 | 168,846 | 136,014 |

| SQL and work_mem | Sessions | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) | Run 4 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 1 | 2380.6 | 2768.8 | 2344.4 | 2060.7 |
| Revised, 4 MB | 1 | 2122.7 | 2782.2 | 2473.0 | 2244.0 |
| Original, 16 MB | 1 | 2690.6 | 2763.6 | 2236.3 | 2035.8 |
| Revised, 16 MB | 1 | 2160.0 | 1923.4 | 2288.7 | 2065.3 |
| Original, 4 MB | 2 | 2623.2 / 2624.2 | 2867.7 / 2867.0 | 2859.7 / 2863.9 | 3310.5 / 3299.7 |
| Revised, 4 MB | 2 | 2575.6 / 2576.3 | 2379.8 / 2383.9 | 2860.9 / 2847.8 | 3642.1 / 3645.4 |
| Original, 16 MB | 2 | 2475.7 / 2475.7 | 2482.8 / 2505.1 | 2648.5 / 2648.1 | 3519.6 / 3462.3 |
| Revised, 16 MB | 2 | 2237.9 / 2239.1 | 2441.2 / 2443.9 | 2713.0 / 2734.0 | 2796.0 / 2726.1 |

### Standard corpus, separate repeat

The host load increased during the first two rounds of the standard test.
The test repeated all four variants on a fresh standard database with
the same server settings. This comparison ran after the shared buffer
test. The temporary Defender counters were back at their default.
The new database had no preceding search workload. The first request
is included. Compare variants within this run. No sample from the
first comparison was removed.

| SQL and work_mem | Sessions | n | Median (ms) | p95 (ms) | Max (ms) | Over 3 s | Rank (ms) | CPU (ms) | Peak RSS (MiB) | Load |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 1 | 4 | 11,064.9 | 13,831.6 | 13,831.6 | 4 | 10,866.5 | 4,340.7 | 487.3 | 102.0 |
| Revised, 4 MB | 1 | 4 | 10,987.1 | 17,350.5 | 17,350.5 | 4 | 10,411.1 | 4,156.1 | 349.5 | 87.5 |
| Original, 16 MB | 1 | 4 | 8,051.8 | 9,206.0 | 9,206.0 | 4 | 7,832.6 | 3,977.2 | 532.2 | 88.7 |
| Revised, 16 MB | 1 | 4 | 7,564.6 | 8,687.1 | 8,687.1 | 4 | 7,002.7 | 3,598.2 | 542.8 | 98.5 |
| Original, 4 MB | 2 | 8 | 9,046.9 | 14,033.1 | 14,033.1 | 8 | 8,331.1 | 4,427.6 | 466.9 | 175.9 |
| Revised, 4 MB | 2 | 8 | 7,838.4 | 10,406.9 | 10,406.9 | 8 | 7,649.0 | 4,062.5 | 534.3 | 169.3 |
| Original, 16 MB | 2 | 8 | 8,091.0 | 8,696.7 | 8,696.7 | 8 | 7,847.7 | 3,957.7 | 519.9 | 171.0 |
| Revised, 16 MB | 2 | 8 | 6,902.4 | 10,675.6 | 10,675.6 | 8 | 6,798.7 | 3,704.9 | 480.2 | 174.3 |

| SQL and work_mem | Temporary blocks read | Temporary blocks written | Temporary MiB written | Shared hits | Shared reads |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 9,934 | 11,552 | 90.2 | 168,647 | 103,442 |
| Revised, 4 MB | 9,582 | 10,764 | 84.1 | 168,783 | 103,294 |
| Original, 16 MB | 0 | 0 | 0.0 | 169,118 | 102,959 |
| Revised, 16 MB | 0 | 0 | 0.0 | 168,904 | 103,173 |

| SQL and work_mem | Sessions | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) | Run 4 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, 4 MB | 1 | 12170.8 | 9959.0 | 9493.4 | 13831.6 |
| Revised, 4 MB | 1 | 8936.1 | 12026.5 | 17350.5 | 9947.6 |
| Original, 16 MB | 1 | 7917.1 | 9206.0 | 7309.0 | 8186.4 |
| Revised, 16 MB | 1 | 8687.1 | 7427.7 | 5926.4 | 7701.5 |
| Original, 4 MB | 2 | 13406.2 / 14033.1 | 8276.2 / 8263.9 | 8091.3 / 7990.9 | 9975.7 / 9817.5 |
| Revised, 4 MB | 2 | 10393.0 / 10406.9 | 7516.1 / 7495.0 | 8160.7 / 8294.4 | 7088.2 / 7091.0 |
| Original, 16 MB | 2 | 8696.7 / 8467.6 | 7625.3 / 8126.6 | 8055.5 / 8143.9 | 6631.3 / 6566.9 |
| Revised, 16 MB | 2 | 9620.7 / 10675.6 | 6817.6 / 6905.3 | 6899.6 / 7133.1 | 6851.0 / 6855.4 |

### Interpretation

In the first standard comparison the revised median increased by 4.5%
for one session. It decreased by 14.1% for two sessions. The revised
query finished first in three of four rounds at each concurrency.
For one session the first round took 3,591 ms with both changes and
2,624 ms with neither. The median host load was much lower during the
standard gate than during the paired test. Compare each pair in the
same run. The earlier gate from a different time cannot isolate the
effect of the changes.

In the large-text comparison the revised median decreased by 10.6%
for one session and 10.0% for two. Database CPU medians decreased by
9.3% and 12.8%. With two sessions the revised pair finished first
in all four rounds against the original. Six large-text comparison
responses exceeded three seconds. None used both changes.

On the standard data the SQL change alone reduced temporary writes
from 90.0 to 84.1 MiB. On the large-text data it reduced them from
84.4 to 75.3 MiB. Both SQL versions had zero temporary writes at
16 MB. The working memory change removed most of this I/O. The SQL
change removed two joins and reduced the amount of data to store.
The elapsed time effects depend on the workload. Do not add the
percentages from the two individual changes.

The separate repeat ran during two overlapping compiler test containers
and native compilation. Its median one-minute host load was 139.4.
Every one of its 48 responses exceeded three seconds. The revised
median decreased by 31.6% for one session and 23.7% for two.
The repeat returned the same 1,001 ordered rows as the first standard
comparison. This was an observed load spike. It was not a controlled
test of an individual competing process.

Across the three comparisons, 91 of 144 requests exceeded three seconds.
This includes 21 of the 36 requests that used both changes.
The small sample sizes and changing host load limit the precision
of the estimates. The earlier 29 December test results remain separate.

## Plan checks

In the standard plan the SQL filtered the status before it stored the
live records. The estimated width fell from 47 to 45 bytes for a record
and from 63 to 61 bytes for an aggregation. The new plan removed the
separate candidate store. It built the 153,009 permitted file mappings
once and scored the 306,018 chunks once. The old record maximum used
five batches. The revised aggregate used one batch at 16 MB. The SQL
did not truncate the candidates before ranking.

The selective standard query returned 37 records and 13 aggregations.
It used the GIN indexes for file names, chunks and record metadata.
It scored the 74 eligible chunks once. The empty query returned zero.
The full scan is useful for the broad query because all records match.
The aggregation branch still reads the metadata for the 51,003 matches.
The final projection can compare each page ID with up to 1,000 ranked
hits. This is separate from the record and file calculations.

All 68 actual large-text ranking plans had zero temporary block writes.
Of the 51 permitted first pages, 45 ran the chunk score step once.
Three needed no chunk calculation and three searched only metadata.
No denied query produced an eligible component. The combined broad
plan scored 180,630 chunks in one pass. The selective combined AND
plan used the vector indexes and scored 1,200 chunks in one pass.
The empty AND plan skipped the file map and chunk score steps.
The independent membership test checked all 16 queries with a file
source before the result cap.

The selective plan still scanned the 153,009 record access defaults
once. The scan took about 5 ms. The permission filter and scan together
took about 44 ms. The AND and phrase plans used one matching pass and
one permitted scoring pass. No plan calculated a batch of scores for
each hit.

## Shared buffers

A third private server used the same standard data for four blocks.
Only this server restarted. The test kept the revised SQL and the
16 MB operation limit. Each block started with a new PostgreSQL buffer
pool. The operating system cache remained in use. Each block included
one first execution and three repeats. Each time covers ranking SQL
and retrieval of its rows. These are diagnostic times, outside the API
gates. The plan after each block supplies the buffer counts.
All 16 submissions had to return the same 1,001 rows.

| Measurement | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| 128MB, after restart | 2 | 2,733.43 | 3,158.16 | 3,158.16 |
| 128MB, repeat | 6 | 2,506.41 | 2,727.43 | 2,727.43 |
| 1GB, after restart | 2 | 2,450.68 | 2,628.14 | 2,628.14 |
| 1GB, repeat | 6 | 2,452.53 | 2,788.12 | 2,788.12 |

| Block | Buffer cache | First (ms) | Repeat 1 (ms) | Repeat 2 (ms) | Repeat 3 (ms) | Shared hits | Shared reads | Temp writes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 128MB | 3,158.2 | 2,727.4 | 2,609.0 | 2,489.3 | 161,542 | 110,535 | 0 |
| 2 | 1GB | 2,628.1 | 2,606.2 | 2,237.0 | 2,788.1 | 195,700 | 76,377 | 0 |
| 3 | 1GB | 2,273.2 | 2,499.3 | 2,405.8 | 2,362.2 | 195,700 | 76,377 | 0 |
| 4 | 128MB | 2,308.7 | 2,072.1 | 2,087.1 | 2,523.5 | 161,542 | 110,535 | 0 |

Keep `shared_buffers` at 128 MB on this development Mac for now.
With 1 GB, the warm median improved by 54 ms (2.1%). The slowest warm
execution increased by 61 ms. One 128 MB first execution took 3.158 s.
The other took 2.309 s. Each cache size had only two first executions.
The 1 GB plans read 34,158 fewer blocks into the buffer pool. Both
settings wrote zero temporary blocks. Median database CPU time on
repeats was 2,356 ms at 128 MB and 2,358 ms at 1 GB. Median host
load was 9.7 and 9.8. The result gives little support
for a permanent increase to solve ranking time.

Use the [PostgreSQL memory guidance](https://www.postgresql.org/docs/18/runtime-config-resource.html)
for a dedicated database server. This Mac also runs other services.
An increase in the shared buffer pool does not increase the memory
available to a sort or hash operation. No permanent setting changed.

## Host and Defender

The process sample interval was approximately one second. Load is the
one-minute average. Defender CPU is for `wdavdaemon_unprivileged`.
One hundred percent indicates approximately one CPU core.
Setup ends at the start of the database wait samples. The last phase
starts after the last paired response.

### Standard corpus

| Phase | n | Median load | Defender median CPU (%) | Defender max CPU (%) |
| --- | ---: | ---: | ---: | ---: |
| Setup | 53 | 7.6 | 81.6 | 204.4 |
| Gate and plans | 286 | 6.6 | 110.4 | 262.6 |
| Paired HTTP | 98 | 12.2 | 147.1 | 275.4 |
| Final plans and cleanup | 20 | 10.5 | 133.2 | 222.1 |

### Large-text corpus

| Phase | n | Median load | Defender median CPU (%) | Defender max CPU (%) |
| --- | ---: | ---: | ---: | ---: |
| Setup | 140 | 8.6 | 163.3 | 301.1 |
| Gate and plans | 124 | 8.2 | 107.3 | 244.0 |
| Paired HTTP | 76 | 7.1 | 118.8 | 229.2 |
| Final plans and cleanup | 22 | 8.3 | 156.8 | 222.4 |

The check used [Microsoft's process statistics](https://learn.microsoft.com/en-us/defender-endpoint/mac-support-perf).
It matched process IDs to the database names in host samples and the
checkpoint IDs in server logs. The setup snapshots showed 2,208 scans
for the standard loader and 882 for its checkpointer. The large-text
loader had 2,486 scans and its checkpointer had 1,331. These counters
show that PostgreSQL activity triggered scans. Older process entries
can disappear from the counters. Do not subtract whole snapshot totals.

The large-text server processes for the two API ranking connections
had 87 and 150 scans at the comparison snapshot. All 68 actual ranking
plans wrote zero temporary blocks. A scan count applies to the process.
It does not identify the file or the SQL statement that caused a scan.
Earlier, Defender used 234% CPU before the new benchmark runs started.
A separate database regression run had a 50.2-second checkpoint with
112,176 files to synchronize. That checkpoint occurred during database
cleanup. No response timer included it.

No test disabled Defender or excluded any files. The check restored
the temporary statistics setting to its default and confirmed that
real-time protection was on. The data cannot establish a time penalty
for Defender or attribute its total CPU use to PostgreSQL.

The large-text server stopped before the Docker virtual machine started.
The virtual machine was active during the shared buffer check. A different
project used the machine to run compiler tests. During the extra standard
comparison, the virtual machine used a median of 263% CPU and Defender
used 5.7%. Two compiler containers ran together for most of that test.
The original standard and large-text comparisons had no samples of
this virtual machine. These times cannot identify the effect of an
individual background process. Use a separate host for release tests
or run the tests when the compiler jobs have finished.

## Verification and evidence

The database regression suite passed all 145 tests. Two test-client
dependency warnings remain. The tests included access decisions,
active content, files without chunks, score ties, pagination and
connection reuse. Explicit memory settings of 64 kB, 4 MB and 32 MB
remained in effect. Nested calls, an application exception and an SQL
error with rollback restored the previous settings.

The independent SQL reviewer checked the production changes, test SQL,
generated statements, diagnostic code and actual plans. The review
identified a boundary in the earlier file-grouping diagnostic that
depended on the old SQL text. The revised diagnostic accepts both
forms. A check used the captured SQL from both versions. The review
also led to additional checks of score loops, explicit memory settings,
peak resident memory and database cleanup. The tests kept the original
authorization rules, ranking order, result cap and score formula.

The reviewer found no outstanding SQL defect. Both main runners
removed their databases. The regression, exploratory, smoke and shared
buffer runs also removed their databases.

The repeat returned 48 complete API responses and all four result plans.
Its log confirmed database removal and server shutdown. The outer shell
then failed to assign a read-only variable for the exit code.
The separate check of the files verified the counts and the ordered
results. The first launch of the gate script also stopped at an empty
argument array before it created a database. The corrected launcher
completed both gates.

The local evidence directory is `.runtime/rank-revision/`. Use
`search/` and `large/` for `environment.json`, `results.json`,
expected results, plans, `paired-http.json`, `paired-rows.json`,
`before-hashes.json`, wait samples and `cleanup.json`. Use
`buffers/samples.json` and the four plans for the cache check.
Use `repeat/` for the extra comparison, `suite.log` for regression results
and the private server logs for the database names and cleanup checks.
