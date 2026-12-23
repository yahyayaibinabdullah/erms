# Return requests and extension rejection

See [specification revision 1.32, section 8.2](../../specs/physical-records-and-space-management.md#request-return-and-reject-extension).
Local evidence is in `.runtime/return-decisions-20261222/`.

## Requirements and checks

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-09, SPM-10 | [Item actions](../../frontend/webui/physical_loan_dialogs.py) and [staff selection](../../frontend/webui/physical_request_group_views.py) | [Interface tests](../../frontend/webui/interaction/tests/test_physical_extension.py) check both directions of transit, a previous return request, a pending proposal, mixed selections and different proposals. |
| SPM-09, SPM-10 | [Deadline summary](../../frontend/webui/physical_extension.py) | Check one, two and 100 items. Check counts, overdue dates, search, paging, **Back**, one reason and the confirmation. |
| SPM-09, SPM-11 | [Inspection route](../../backend/services/api/physical_request_groups.py), [loan handler](../../backend/services/api/physical_loans.py) and [migration 160](../../database/migrations/160_physical_return_requests.sql) | [API tests](../../backend/services/api/tests/test_physical_request_groups.py) check a revoked grant, an inaccessible item outside a filter, a previous version, an invalid state, a retry, rollback and unchanged custody and deadlines. |
| SPM-10, SPM-13 | [Browser workflow](../../tools/webui_browser_spaces.py) and [timing cases](../../tools/physical_extension_performance.py) | Check both languages. Check a group of 85 and a group of 15. Check all 20 pages, a common title, reverse order, one deadline, an exact number, an empty result and denied access. |

## Installation and catalogue

The fresh schema check found 2,205 statements and 450 functions.
The upgrade check installed the previous function and the ledger through
159 in an empty database. It applied 160 and compared the result with the
fresh schema. The functions agreed. The runner removed the database.
See `upgrade2.log`. A local script name conflict stopped the first check
before database creation.

The local demo6 database had version 159 and the expected loan function.
The upgrade replaced that function. A new connection confirmed receipt 160
and the function text. No loan rows changed. See `apply-160.log`.

The catalogue check passed. Both catalogues have 5,552 active keys in the
same order. The 14 new Arabic drafts passed text, placeholder and terminology
checks. The catalogue, specification and terminology hashes agree. The
synchronization on demo6 added 14 drafts, preserved the existing translations
and published no draft. See `catalogue.log` and `sync.log`.

The generator checks also flagged 21 existing keys from published
administrator exports. These include application names, record terms,
number examples and a reply prefix. The report in `existing-terms.log`
lists the keys. The update keeps those translations and their source
information. Review the findings separately from the 14 new drafts.

## Functional checks

The API, access policy and catalogue suites passed 80 tests. The API
runner reported two dependency warnings and removed the database. See
`api.log`. The API tests include direct database checks for both transit
states, a pending extension and a previous return request.

The first interface command omitted the asynchronous test setting.
The rerun used the project's automatic asynchronous mode with network
access disabled. All 139 tests passed. See `interface.log`.

The 40 Chrome layout captures use sample data in English and Arabic.
They cover a single item, two items and 100 items. The screen widths
were 1,080 and 390 pixels. The dialog content had no horizontal overflow.
At the larger width, the two-item dialog with one deadline was 567 pixels
high for **Request return** and 595 pixels high for **Reject extension**.
For 100 items with two deadlines, each closed summary was 538 pixels high.
The open list scrolls vertically on a narrow screen. Search and reason
entry kept the keyboard focus. See `layout.log` and the images with names
that start with `recall-` or `reject_extension-`.

### Browser checks

The final Chrome run passed the complete physical request workflow in
English and Arabic. It included request creation, review, approval,
picking, dispatch, loan decisions and returns. See `browser8/browser.log`,
`browser8/browser-results.json`, `browser8/physical-return-transit-en.png`
and `browser8/physical-return-transit-ar.png`. All eight browser runs
removed their disposable databases.

The focused Chrome test passed in English and Arabic. The test used
two items and the normal API. It checked the actions before delivery,
during the loan and during return transit. The test confirmed that
**Reject extension** kept the deadline. **Request return** kept the
deadline and the loan state. A second request was unavailable.
After the start of return transit, staff could select **Receive return**.
Both dialogs kept one reason after **Back**. See `browser6/browser.log`,
`browser6/physical-reject_extension-en.png`, `browser6/physical-recall-ar.png`
and `browser6/physical-return-transit-en.png`.

These earlier runs stopped during the browser checks. Each directory has
a browser log and a database cleanup record in `lifecycle.json`.

| Directory | Observation | Change to the test |
| --- | --- | --- |
| `browser/` | Message notices covered the confirmation button. | Wait for the notices to close. |
| `browser2/` | The staff queue replaced the selected row. | Find the current row at the time of the click. |
| `browser3/` | The English workflow passed. The Arabic check counted the same words in a heading and in the explanation. | Compare complete labels. |
| `browser4/` | Chrome replaced a child element while the test read the labels. | Read all visible lines in one operation. |
| `browser5/` | The organization tree did not expand in the recipient picker. | Use the Enter key on the collapsed control. |
| `browser7/` | The item picker did not select a search result. | Use the Enter key on the result button. |

The application still shows new message notices. Several notices can
temporarily cover the action buttons for a user who has several roles.

The workflow also generated picklist documents. The seven document
requests took 6,484.93, 2,961.17, 2,331.27, 2,904.69, 6,199.56,
4,576.69 and 2,408.45 ms in order. The median was 2,961.17 ms. The
95th percentile and the maximum were 6,484.93 ms. Three requests took
more than three seconds. The final run took 4,576.69 ms in English and
2,408.45 ms in Arabic. Each directory has a `requests.jsonl` file.
These times include document generation. The page timings below exclude
this separate operation.

## General search

The existing workload used one client and three repetitions on macOS
15.6.1, ARM, eight logical CPUs and PostgreSQL 18.4. The host did not
support LLVM JIT. There was no JIT compilation time. The one-minute host
load ranged from 6.99 to 27.12. The median was 13.43. The fixture had
51,003 aggregations, 153,009 records, 306,018 text chunks and 175,276
audit events. This check used the existing workload. It did not run a
separate text storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 71.35 | 708.30 | 3,619.00 |
| Tab results | 684 | 174.55 | 799.40 | 4,754.00 |
| Audit history | 42 | 76.03 | 103.42 | 123.78 |
| Global Search page | 18 | 429.55 | 2,340.00 | 2,340.00 |
| Child aggregations | 339 | 141.30 | 204.10 | 455.00 |
| Contained records | 273 | 124.10 | 255.40 | 391.00 |
| Activity | 18 | 17.03 | 138.84 | 138.84 |
| All search samples | 1,566 | 138.50 | 557.90 | 4,754.00 |

The result checks passed. The timing check failed. The following table
lists all 15 samples above three seconds. A dash means that the sample
was within the limit. All failures occurred on the first page for the
reader account.

| Operation | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) |
| --- | ---: | ---: | ---: |
| Broad combined search | — | 3,143.5 | 3,206.7 |
| Broad content search | 3,619.0 | 3,512.9 | 3,484.9 |
| Records, broad combined search | 3,617.5 | 3,163.0 | 3,893.0 |
| Records, saved broad combined search | 4,533.5 | 3,338.9 | 3,979.5 |
| Records, broad grouped search | 3,835.5 | 4,754.0 | 3,767.1 |
| Records, broad content search | 4,424.5 | — | — |

The `general/` directory contains the criteria, results, plans, timings,
host data and cleanup record. The runner removed the database. See
`slow.log` for the sample details. The general search logic did not change.

## Physical spaces

The API fixture used 105 Sites with 100 rooms each. The browser fixture
used a separate Site with 78,524 spaces and 76,800 slots. One client ran
three API repetitions. The API host had a one-minute load from 7.09
to 12.95 with a median of 9.44. The two browser runs used
Chrome 159.0.8154.113 with no other test suite on the host.
The API checks include the time for an authenticated request and its
response. The decision cases measure inspection. They exclude the setup
and the changes to loan data.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,453 | 11.97 | 40.40 | 946.22 |
| Chrome, complete tab changes | 54 | 63.50 | 130.00 | 219.00 |
| Grouped requests | 129 | 34.10 | 98.72 | 231.89 |
| Picklists | 39 | 35.60 | 52.54 | 58.30 |
| Approve extension | 141 | 23.27 | 34.33 | 41.59 |
| Approve extension · Summary | 3 | 35.40 | 41.12 | 41.12 |
| Approve extension · All item pages | 60 | 24.68 | 35.42 | 41.59 |
| Approve extension · Common title in reverse order | 60 | 23.20 | 30.23 | 34.79 |
| Approve extension · One deadline | 9 | 21.43 | 24.77 | 24.77 |
| Approve extension · One item number | 3 | 22.31 | 22.76 | 22.76 |
| Approve extension · No matches | 3 | 20.67 | 21.34 | 21.34 |
| Approve extension · Denied access | 3 | 4.36 | 5.23 | 5.23 |
| Request return | 141 | 25.04 | 31.49 | 40.57 |
| Request return · Summary | 3 | 28.48 | 30.94 | 30.94 |
| Request return · All item pages | 60 | 24.47 | 32.59 | 40.57 |
| Request return · Common title in reverse order | 60 | 26.12 | 31.20 | 35.96 |
| Request return · One deadline | 9 | 24.11 | 30.09 | 30.09 |
| Request return · One item number | 3 | 30.66 | 32.38 | 32.38 |
| Request return · No matches | 3 | 18.84 | 20.81 | 20.81 |
| Request return · Denied access | 3 | 5.61 | 5.64 | 5.64 |
| Reject extension | 141 | 24.53 | 35.44 | 50.69 |
| Reject extension · Summary | 3 | 23.75 | 27.90 | 27.90 |
| Reject extension · All item pages | 60 | 25.29 | 35.44 | 50.69 |
| Reject extension · Common title in reverse order | 60 | 23.85 | 36.15 | 42.77 |
| Reject extension · One deadline | 9 | 21.48 | 35.44 | 35.44 |
| Reject extension · One item number | 3 | 21.74 | 25.62 | 25.62 |
| Reject extension · No matches | 3 | 21.86 | 23.42 | 23.42 |
| Reject extension · Denied access | 3 | 4.88 | 20.08 | 20.08 |

The table includes subsets of the API totals.
All measured space requests and all 54 tab changes met the three-second
limit. The API and both Chrome runners removed their three databases.
See `spaces/summary.json`, `spaces/api/space-tree.json`, the two
`tab-clicks.jsonl` files and `metrics.log`.

### Comparison

The original check returned a failure. The [original reference](space-three-reference-2026-12-18.json)
used Chrome 159.0.8154.108. This host had Chrome 159.0.8154.113. The
runner requires the same version. The reference and limits did not change.

* The API profile matched the original reference. A separate comparison
  of all 205 common API groups found no regression at the specified limits.
  See `spaces/original-comparison.json`.
* The [earlier extension approval run](physical-extension-approval-2026-12-22.md#physical-spaces)
  used the same Chrome version and data profile. The comparison of 319
  common groups found no regression at the specified limits. See
  `spaces/previous-comparison.json`. The earlier approval inspection median
  was 36.27 ms. The current median is 23.27 ms. The earlier median host
  load was 34.61. The measurements do not establish a cause for this difference.
* The two new inspection workloads have no earlier timing reference.
  Each includes 141 samples. The comparison flags a median increase of
  at least 50 ms and at least 30 percent. Each individual sample must
  also meet the three-second limit.
