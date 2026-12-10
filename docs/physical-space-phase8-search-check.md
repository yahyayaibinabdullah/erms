# General search check during Phase 8

This local check used 51,003 aggregations and 153,009 records on macOS ARM64.
PostgreSQL ran without LLVM JIT. The benchmark sent sequential requests.
Other disposable database and browser checks ran on the same host.
These results do not establish a regression against an isolated earlier run.
The Site import measurements are in the [Phase 8 implementation report](physical-space-implementation.md#phase-8-local-checks).

Of 1,566 measured responses, 24 exceeded three seconds.
The full timing data, query plans, request criteria, exact expected results,
host conditions, and database cleanup are in `.runtime/search-performance/phase8-general/`.
The table gives seconds. Each affected row groups equivalent requests.
The last column gives every sample above the limit in that group.

| Request | Caller | Query | Position | Samples | Median | 95th percentile | Maximum | Above three seconds |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| All requests | Both | All | All | 1566 | 0.2176 | 0.8817 | 7.5962 | 24 samples |
| Global Search | reader | `broad_combined` | page 1 | 3 | 4.1463 | 4.5121 | 4.5121 | 4.5121, 4.0631, 4.1463 |
| Global Search | reader | `broad_metadata` | page 1 | 3 | 2.7611 | 5.1987 | 5.1987 | 5.1987 |
| Global Search | reader | `broad_content` | page 1 | 3 | 5.6417 | 5.6418 | 5.6418 | 5.6418, 5.6417, 5.1233 |
| Global Search | reader | `broad_content` | page 8 | 3 | 2.7689 | 3.9877 | 3.9877 | 3.9877 |
| Records search | reader | `broad_combined` | offset 0 | 3 | 6.3369 | 7.5962 | 7.5962 | 7.5962, 5.8703, 6.3369 |
| Records search | reader | `saved_broad_combined` | offset 0 | 3 | 6.0505 | 6.1679 | 6.1679 | 6.0505, 6.1679, 4.8707 |
| Records search | reader | `broad_grouped` | offset 0 | 3 | 4.8931 | 5.1598 | 5.1598 | 4.8931, 4.5638, 5.1598 |
| Records search | reader | `broad_content` | offset 0 | 3 | 4.5886 | 5.1464 | 5.1464 | 4.5886, 4.2209, 5.1464 |
| Records search | reader | `location_null` | offset 0 | 3 | 3.4005 | 3.5720 | 3.5720 | 3.4005, 3.5720 |
| Records search | reader | `filtered_descending` | offset 0 | 3 | 3.0165 | 3.3090 | 3.3090 | 3.3090, 3.0165 |
