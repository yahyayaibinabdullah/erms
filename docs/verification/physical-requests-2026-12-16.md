# Physical requests verification, 16 December 2026

## SPM-09

The tests used new disposable databases. The tests did not change an operational
database. The WebUI changes need no schema migration.

| Test | Result |
| --- | --- |
| Physical requests, physical loans, policy inventory and localization catalogue | 61 passed |
| Request selectors, classification selectors and space editor interactions | 64 passed |
| Locale services, physical labels, disposition controls and Arabic terminology | 59 passed |
| Chrome with English and Arabic | Passed the request and staff workflows |

The browser checks used Chrome 159.0.8154.59. They checked the disabled creation
button before publication and the enabled button after publication. They used
quick results, five-item pages, classification branches, organizational units
and roles. The checks changed the recipient and restored the requester.
They checked the direction of the step indicator and the positions of fields.
They also checked the queue on a 390-pixel viewport.

The submission check returned from review to edit the selection. It then
submitted the request and checked each step through reshelving. The Arabic check
used the scanner. An initial run returned HTTP 409 at dispatch. The diagnostic
run and the subsequent full run completed dispatch. The first response did not
identify a cause. The tests kept the same custody and approval rules.

The English and Arabic catalogues each have 5,067 active keys. The change adds
53 Arabic drafts and retires `spaces.ui.req_title`. The checks verified the key
order, catalogue hash, placeholders, terminology and existing translations.
An administrator must review and publish the new drafts before operational use.

## Performance conditions

The test host used macOS 15.6.1 on ARM64 with eight CPUs and PostgreSQL 18.4.
PostgreSQL reported no JIT support. Each benchmark used one client and three
repetitions per API page. Other test processes used the same host during the
development checks. Do not use differences between those checks to attribute
a delay to a code change.

The fixture had 51,003 aggregations and 153,009 records. The Spaces API fixture
had 105 Sites. The browser checks used a Site with 78,524 sub-spaces and 76,800
slots, one room and a small Site. The general search fixture had 306,018 content
chunks. The limit for a page was three seconds. The tables use the nearest
rank for the 95th percentile.

The commands were `tools/check_space_performance.py` and
`tools/check_search_performance.py` with the API virtual environment.
The local evidence is in `.runtime/pr-space-1216-*` and
`.runtime/pr-search-1216*`. It includes the plans, expected results, individual
times and database cleanup records. Browser evidence is in `.runtime/pr-ui-1216-6`.

## Spaces and Physical requests

The table uses milliseconds. Each row for Physical requests includes its selectors.
Each row for all API calls includes Physical requests. A tab time includes the
time to show its data. Each complete browser check has 54 tab changes.

Checks 1 and 2 used an earlier set of selector cases. The first Chrome check lost
its connection while it waited for the hierarchy. It has no complete tab results.
Checks 3 and 4 include the additional medium and recipient filters. Only check 4
ran with no other test suite on the host.

| Measurement | Samples | Median | p95 | Maximum | All samples above 3,000 ms |
| --- | ---: | ---: | ---: | ---: | --- |
| 1 · All space API calls | 1132 | 12.845 | 131.0338 | 2198.6533 | — |
| 1 · Physical requests | 201 | 21.6375 | 98.8659 | 154.1622 | — |
| 1 · Request selectors | 69 | 11.7623 | 47.6673 | 65.8776 | — |
| 2 · All space API calls | 1132 | 18.0373 | 160.6618 | 2273.3603 | — |
| 2 · Physical requests | 201 | 34.0958 | 171.727 | 249.2545 | — |
| 2 · Request selectors | 69 | 32.6022 | 119.911 | 132.6482 | — |
| 2 · Tab completion | 54 | 141.5 | 630 | 1003 | — |
| 3 · All space API calls | 1246 | 25.5696 | 171.4949 | 3078.9985 | 3078.9985, 3050.0834 |
| 3 · Physical requests | 315 | 45.1034 | 240.9172 | 877.6891 | — |
| 3 · Request selectors | 183 | 46.0898 | 73.2191 | 273.9331 | — |
| 3 · Tab completion | 54 | 86.5 | 152 | 169 | — |
| 4 · All space API calls | 1246 | 11.8557 | 77.7643 | 1096.4482 | — |
| 4 · Physical requests | 315 | 25.1786 | 93.0975 | 106.1698 | — |
| 4 · Request selectors | 183 | 26.12 | 35.3023 | 87.0064 | — |
| 4 · Tab completion | 54 | 67 | 113 | 137 | — |

The test compares each median with the [reference](space-compact-grid-2026-12-16.json).
It flags an increase of at least 50 ms and at least 30 percent. There were 23 such
increases in check 2 and 15 in check 3. In check 3, the Site import review for
78,525 spaces exceeded the page limit on page indices 0 and 3,140, respectively.
Checks 2 and 3 failed the timing checks. All request pages stayed within the limit.

### Isolated check

All individual pages met the limit. The following medians exceeded the
comparison limits. The benchmark failed this comparison. No Physical
requests group exceeded the comparison limits. These results do not
establish the cause of the differences.

| Group | Samples | Reference median | Median | p95 | Maximum | Increase |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| API/reader/Site import review, 78,525 spaces | 6 | 784.74 | 1020.88 | 1096.45 | 1096.45 | 236.14 |
| API/reader/six-box placement preview | 3 | 71.11 | 144.43 | 217.56 | 217.56 | 73.32 |

### Physical request pages in the isolated check

The fixture had 56 request items and 110 contacts. The request checks used
five results for the medium and eligibility filters, 50 for each classification
branch and 25 for the other API queries. They checked the order, counts and
permissions. The title query was `case file`. The description query was
`folio example`. The number query was `ARCHIVE-055`. The username query was
`contact`. The email query was `reader@performance.invalid`.

| Measurement | Samples | Median | p95 | Maximum | All samples above 3,000 ms |
| --- | ---: | ---: | ---: | ---: | --- |
| reader · staff filtered | 3 | 20.7588 | 21.1691 | 21.1691 | — |
| reader · staff | 9 | 26.5867 | 31.1187 | 31.1187 | — |
| reader · recipients | 15 | 3.2639 | 4.9573 | 4.9573 | — |
| reader · receiving places | 15 | 102.023 | 106.1698 | 106.1698 | — |
| reader · picker username | 15 | 4.0964 | 8.1156 | 8.1156 | — |
| reader · picker title | 9 | 22.2591 | 32.3906 | 32.3906 | — |
| reader · picker roots | 3 | 27.6661 | 47.0218 | 47.0218 | — |
| reader · picker number | 3 | 26.8248 | 27.4189 | 27.4189 | — |
| reader · picker media | 36 | 32.1626 | 39.8078 | 40.739 | — |
| reader · picker email | 3 | 6.3488 | 8.3823 | 8.3823 | — |
| reader · picker eligible | 3 | 34.1312 | 34.4806 | 34.4806 | — |
| reader · picker description | 9 | 26.617 | 31.8838 | 31.8838 | — |
| reader · picker branch | 6 | 31.3173 | 35.3023 | 35.3023 | — |
| reader · picker blocked recipients | 66 | 26.6754 | 33.3762 | 87.0064 | — |
| reader · mine | 9 | 27.0125 | 30.6217 | 30.6217 | — |
| reader · loans due back | 3 | 10.9747 | 12.7211 | 12.7211 | — |
| reader · items broad | 9 | 23.6761 | 29.3438 | 29.3438 | — |
| reader · items archive | 9 | 26.1475 | 29.2171 | 29.2171 | — |
| reader · items absent | 3 | 11.7776 | 13.1438 | 13.1438 | — |
| reader · custodians | 15 | 7.4701 | 11.1031 | 11.1031 | — |
| reader · closed | 3 | 6.5659 | 12.0289 | 12.0289 | — |
| reader · absent receiving place | 3 | 93.9495 | 95.1018 | 95.1018 | — |
| denied · staff filtered | 3 | 72.8782 | 79.5086 | 79.5086 | — |
| denied · staff | 3 | 77.0949 | 79.2768 | 79.2768 | — |
| denied · recipients | 3 | 3.8163 | 4.0625 | 4.0625 | — |
| denied · receiving places | 3 | 3.2862 | 3.3304 | 3.3304 | — |
| denied · picker username | 3 | 3.7686 | 5.6735 | 5.6735 | — |
| denied · picker title | 3 | 4.2093 | 4.4823 | 4.4823 | — |
| denied · picker roots | 3 | 4.5661 | 6.3913 | 6.3913 | — |
| denied · picker number | 3 | 3.2237 | 4.0724 | 4.0724 | — |
| denied · picker media | 3 | 3.472 | 3.7197 | 3.7197 | — |
| denied · picker email | 3 | 3.8145 | 4.0801 | 4.0801 | — |
| denied · picker eligible | 3 | 4.1982 | 5.7855 | 5.7855 | — |
| denied · picker description | 3 | 3.5748 | 3.9647 | 3.9647 | — |
| denied · picker branch | 3 | 3.544 | 3.9121 | 3.9121 | — |
| denied · picker blocked recipients | 3 | 4.0283 | 7.5098 | 7.5098 | — |
| denied · mine | 3 | 22.4755 | 22.7572 | 22.7572 | — |
| denied · loans due back | 3 | 55.5927 | 68.1908 | 68.1908 | — |
| denied · items broad | 3 | 4.7832 | 8.825 | 8.825 | — |
| denied · items archive | 3 | 6.5105 | 8.062 | 8.062 | — |
| denied · items absent | 3 | 3.8291 | 3.862 | 3.862 | — |
| denied · custodians | 3 | 3.7906 | 3.9575 | 3.9575 | — |
| denied · closed | 3 | 13.1571 | 15.7145 | 15.7145 | — |
| denied · absent receiving place | 3 | 3.1851 | 3.3306 | 3.3306 | — |

## Global Search and result lists

Both checks used the general search fixture. These are separate from the
Physical requests queries. The tables show each group that exceeded three
seconds. The last column shows every overrun in seconds. Both checks failed
the time limit. No ranking or access check failed.

The broad combined, grouped, saved, field sort and first page queries used
`common OR universal`. The content query used `universal` in components.
The metadata query used `common`. The location filter selected items without
a current location. The descending filter used `common` and sorted by ID.

### Search check 1

| Measurement | Samples | Median | p95 | Maximum | All samples above 3 s |
| --- | ---: | ---: | ---: | ---: | --- |
| reader · global_ui_first · 10 results | 3 | 5.475 | 5.6345 | 5.6345 | 5.475, 5.0564, 5.6345 |
| reader · global_ui_first · 25 results | 3 | 5.6413 | 5.7003 | 5.7003 | 5.7003, 5.6413, 5.5884 |

6 samples exceeded the limit.

### Search check 2

| Measurement | Samples | Median | p95 | Maximum | All samples above 3 s |
| --- | ---: | ---: | ---: | ---: | --- |
| reader · broad_combined · page 1 | 3 | 7.626 | 14.253 | 14.253 | 14.253, 7.3788, 7.626 |
| reader · broad_metadata · page 1 | 3 | 3.1853 | 3.4365 | 3.4365 | 3.1853, 3.4365 |
| reader · broad_content · page 1 | 3 | 7.0381 | 15.4216 | 15.4216 | 15.4216, 7.0381, 6.5871 |
| reader · broad_content · page 5 | 3 | 0.4851 | 3.6706 | 3.6706 | 3.6706 |
| reader · global_ui_first · 10 results | 3 | 3.5446 | 4.3262 | 4.3262 | 3.5446, 3.2903, 4.3262 |
| reader · global_ui_first · 25 results | 3 | 4.325 | 5.2406 | 5.2406 | 4.325, 3.5707, 5.2406 |
| reader · records · broad_combined · offset 0 | 3 | 5.0246 | 5.9316 | 5.9316 | 5.9316, 5.0246, 4.0213 |
| reader · records · saved_broad_combined · offset 0 | 3 | 4.4052 | 4.6134 | 4.6134 | 4.4052, 3.7401, 4.6134 |
| reader · records · saved_broad_combined · offset 500 | 3 | 0.9109 | 3.8231 | 3.8231 | 3.8231 |
| reader · records · broad_grouped · offset 0 | 3 | 3.8982 | 4.6138 | 4.6138 | 3.8982, 3.78, 4.6138 |
| reader · records · broad_field_sort · offset 0 | 3 | 3.2631 | 5.075 | 5.075 | 5.075, 3.2631 |
| reader · records · broad_content · offset 0 | 3 | 5.9157 | 6.8538 | 6.8538 | 6.8538, 5.9157, 4.4381 |
| reader · records · location_null · offset 0 | 3 | 4.5544 | 4.5901 | 4.5901 | 4.3533, 4.5901, 4.5544 |
| reader · records · filtered_descending · offset 0 | 3 | 3.9354 | 4.0813 | 4.0813 | 4.0813, 3.9354, 3.8714 |
| reader · aggregations · broad_combined · offset 0 | 3 | 1.3721 | 5.9214 | 5.9214 | 5.9214 |

37 samples exceeded the limit.

## Cleanup and follow-up

The runners removed all 14 benchmark databases. The browser tests also removed
their separate workflow databases. Keep the timing failures for a separate
performance review. No general search, import, or placement tuning was done.
