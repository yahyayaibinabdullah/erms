# Saved generator counter pages

4 December 2026. This measures the saved sequences and previously used periods in Code generation. The original observation was 5.702 seconds for the first 50 of 125 organizational-unit counters. Six repetitions on a fresh small database using the previous handler took 19–49 ms. The original sample measured the whole request and did not identify what occupied those 5.702 seconds.

## What changed

The counter list counts all matching rows, then uses the existing counter key to select the requested page in its original order. It formats the serials and fetches labels only for that page. Previously, it copied every matching counter before paging. Its query also included recursive aggregation permissions for organizational-unit results. The new page query only requests parent labels when the selected rows contain a parent, and it checks all distinct parents in one database call. It uses the same ordinary aggregation access rules as before.

On the larger fixture, the page at offset 12,000 still counts 12,125 matches and walks 12,100 ordered index entries to reach the last requested row. Only the 100 returned counters reach display formatting. An empty page still returns its exact total. No index or database migration is needed.

An executed-plan comparison isolated the slow 100-parent case. When PostgreSQL
reused a generic plan for the previous query, it scanned the 51,003 aggregation
permission grants **100 times**, once per displayed parent. That query took
3,407 ms. A plan specialized for the request scanned them once and took 81 ms.
The revised parent lookup scanned the grants once with either plan (33–34 ms).
The separate page query took 0.9–1.4 ms. The test forced each plan mode on its
own disposable connection. The application uses the existing PostgreSQL settings.
The plans and parameters are in `.runtime/counter-page-work/prepared-plans-r1/`.

## Paired comparison on one database

The same signed-in client alternated the previous and revised handlers on the same
populated PostgreSQL database. Each handler ran first in half the pairs. All 120
timed responses matched their counterpart exactly. Times below are median
end-to-end milliseconds across the two callers, with 12 observations per version
per row.

| Request | Before | After |
| --- | ---: | ---: |
| First 50 of 125 unit counters (original request) | 14.6 | 12.0 |
| First 25 unit counters (dialog page) | 11.0 | 7.4 |
| First 25 saved months for one parent | 27.0 | 25.0 |
| 100 rows at offset 12,000 | 44.5 | 26.3 |
| 100 distinct parent aggregations | 1,245.8 | 27.2 |

For the 100-parent page, callers with parent access went from 1,418.5 to
31.2 ms and callers without parent access went from 1,059.5 to 25.2 ms.
Within those requests, median time spent executing the listing SQL fell from
1,402.6 to 18.2 ms for the first caller and from 1,045.3 to 11.9 ms for the
second. These measurements include both the page and parent lookup in the
revised handler. One-minute host load ranged from 26.6 to 48.6 on eight cores.
For the original 50-unit page, the caller with parent access went from 16.3 to
9.7 ms and the caller without parent access went from 12.5 to 14.6 ms.
The evidence for a repeatable improvement is strongest on the 100-parent page.
The raw requests and individual query timings are in
`.runtime/counter-page-work/large-paired-r1/pairs.json`.

## Repository-scale measurements

The disposable fixture contained 51,003 aggregations and 153,009 records. Separate generators retained 125 unit counters, 12,125 historical counters (125 unit scopes and 120 months for each of 100 parents), and 200 distinct parent counters. The usual dialogs request 25 rows. The 50-row page reproduces the reported request. The mixed page, deep offset and 100-parent page exercise heavier cases.

Each cell is the **median / maximum in milliseconds** for six complete authenticated API requests with one request in flight. With six samples the nearest-rank p95 is the maximum. The two callers both administer generators. Only the first can view the parent aggregations. Each response was checked for total, exact ordered keys, next serial, unit labels and parent label visibility. Plans were collected in separate requests using the same login.

| Page | Caller | Mac before | Mac after | Linux after |
| --- | --- | ---: | ---: | ---: |
| First 50 of 125 unit counters | Parent access | 29.7 / 612.0 | 11.2 / 331.0 | 25.7 / 285.5 |
| First 50 of 125 unit counters | No parent access | 38.6 / 112.5 | 4.6 / 6.2 | 14.2 / 14.5 |
| First 25 unit counters | Parent access | 21.5 / 27.2 | 10.3 / 12.5 | 16.1 / 19.5 |
| First 25 unit counters | No parent access | 34.5 / 65.6 | 4.0 / 43.4 | 14.2 / 72.0 |
| Last 25, requesting 50 | Parent access | 14.6 / 25.6 | 6.6 / 7.6 | 13.3 / 13.9 |
| Last 25, requesting 50 | No parent access | 14.5 / 16.1 | 3.8 / 3.9 | 13.0 / 14.4 |
| Empty page past the end | Parent access | 18.1 / 24.0 | 6.4 / 7.4 | 11.9 / 14.3 |
| Empty page past the end | No parent access | 10.6 / 11.8 | 3.0 / 3.1 | 11.9 / 13.1 |
| First 25 months for one parent | Parent access | 57.8 / 84.2 | 30.4 / 136.2 | 38.7 / 52.4 |
| First 25 months for one parent | No parent access | 44.8 / 74.4 | 17.5 / 19.5 | 28.1 / 28.8 |
| 25 rows spanning unit and parent scopes | Parent access | 48.8 / 55.0 | 18.0 / 23.5 | 42.1 / 57.1 |
| 25 rows spanning unit and parent scopes | No parent access | 48.4 / 51.3 | 17.5 / 21.2 | 32.5 / 35.5 |
| 100 rows at offset 12,000 | Parent access | 86.3 / 114.3 | 20.0 / 20.6 | 44.6 / 48.3 |
| 100 rows at offset 12,000 | No parent access | 82.0 / 94.5 | 16.8 / 17.4 | 35.0 / 44.3 |
| 100 distinct parents | Parent access | 2,884.0 / 3,497.6 | 19.1 / 19.7 | 41.6 / 59.4 |
| 100 distinct parents | No parent access | 2,238.7 / 2,549.8 | 14.9 / 15.4 | 34.3 / 36.7 |

The two standalone Mac runs used the same PostgreSQL 18.4 build and dataset on an eight-core shared host. The one-minute host load ranged from 28.0 to 97.8 during the baseline run and 11.9 to 40.8 during the revised run, including database setup. They should not be treated as a controlled measure of host latency. The two baseline requests above three seconds were the parent-authorized caller’s 100-parent page at 3.498 and 3.018 seconds. The largest revised native sample was 331 ms, and the largest revised Linux sample was 286 ms. The native PostgreSQL build lacked LLVM JIT. The disposable Linux PostgreSQL 18.4 build had JIT enabled and available. Its captured counter plans did not trigger compilation.

## Reproduction

Run the repository-scale benchmark against the current checkout. Each command creates and drops its own database. The Linux runner also creates and removes a container using the specified locally installed image.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_search_performance.py \
  --counter-pages-only --repeats 6 --output .runtime/counter-pages-native-new

PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_linux_search_performance.py \
  --workload counter-pages --image postgres:18.4 --repeats 6 --output .runtime/counter-pages-linux-new
```

The local evidence is under `.runtime/counter-page-work/`. The `large-baseline-r1`, `large-final-r1` and `linux-final-r1` directories retain every timing, returned key, exact total, authenticated execution plan, host sample and cleanup receipt. The native baseline used the counter handler from commit `13a2a4b1` inside the isolated benchmark process. All three runs verified 96 responses each. The Linux container removal receipt is `linux-final-r1-linux.json`.

All 11 affected API regression cases passed on a separate disposable database.
They include localized and missing labels, retired generators, denied access,
empty pages, and a mixed page where two periods share the same parent.
