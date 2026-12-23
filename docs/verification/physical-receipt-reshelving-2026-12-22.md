# Receipt and reshelving

See [specification revision 1.33, section 8.1](../../specs/physical-records-and-space-management.md#receipt-and-reshelving--spm-09-spm-10).
Local evidence is in `.runtime/receipt-reshelving-20261222/`.

## Requirements and checks

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-09, SPM-10 | [Return dialogs](../../frontend/webui/physical_returns.py) and [staff selection](../../frontend/webui/physical_request_group_views.py) | [Interface tests](../../frontend/webui/interaction/tests/test_physical_returns.py) check one, two and 100 items. They check counts, paging, required fields, partial selection and independent placement. |
| SPM-09, SPM-11 | [Request service](../../backend/services/api/physical_request_groups.py) and [loan commands](../../backend/services/api/physical_loans.py) | [Request tests](../../backend/services/api/tests/test_physical_request_groups.py) check site access, versions, different staging areas, a changed home, rollback and retry. |
| SPM-05, SPM-06, SPM-08 | [Scan verification](../../backend/services/api/physical_loan_scans.py) | [Loan tests](../../backend/services/api/tests/test_physical_loans.py) check custody, unchanged reservations, reminder removal, label order, and a required box. |
| SPM-10, SPM-13 | [Browser checks](../../tools/webui_browser_spaces.py) and [performance cases](../../tools/physical_extension_performance.py) | Check manual and scanned returns. Measure selection, page changes, a common title, reverse order, a specific number, no matches and denied access. |

## Installation and catalogue

No migration is necessary. The request line stores the receipt time and
the worker. The active custody row holds the temporary place. The receipt
event retains this value after reshelving.

The catalogue check passed. Both catalogues contain 5,585 active keys in the
same order. The change added 37 keys and retired four. The new Arabic drafts
passed the terminology and placeholder checks. The catalogue, specification
and terminology hashes agree. The check also reported the same 21 existing
published translations as the previous run. These translations came from
administrator exports. They need separate review. See `terms.log`.

The synchronization on demo6 stored 37 drafts. It preserved all existing
Arabic translations and published no drafts. A new query verified the active
keys, English source text and new Arabic values. See `sync.log`.

## Functional checks

The first API run passed 77 tests and failed three. The access test used a
requester with a worker grant. The corrected test removes that grant before
it checks for denial. The scan check returned an empty row for a valid home.
It now returns a value when the home matches. The three checks then passed.
The final run of the loan and grouped request tests passed all 21 tests.
This includes a new test for partial receipt and a change to the assigned
home. Across the runs, 81 different API tests passed. Each run used a new
disposable database. The runner removed each database. See `api.log`,
`scope2.log` and `final-loans.log`.

The first interface run found an error when a worker opened a picklist.
The action check now tests each group of actions separately. The final
run passed all 154 tests. See `interface.log`.

The layout check captured 34 views in English and Arabic at widths of
390 and 1,080 pixels. No view had horizontal overflow. At 1,080 pixels,
the two-item receipt was 613 pixels high. The two-destination reshelving
form was 676 pixels high. Taller forms scroll inside the dialog.
See `layout.log` and the `receive-*.png` and `reshelve-*.png` files.

### Browser checks

The final Chrome run passed the physical request workflow in English
and Arabic. The English check used manual selection. The Arabic check
used label scans. Both checks entered a staging area, confirmed receipt
and opened the request again. They checked the staging area and the
disabled confirmation button before they verified the assigned home.
They then confirmed reshelving and checked the final state.
See `browser2/browser.log`, `browser2/browser-results.json` and the
`physical-receive-*.png` and `physical-reshelve-*.png` images in `browser2/`.

The first run completed both returns. The Arabic check then timed out
after it reopened **Approve extension** for a different request. The
screen showed the saved reason. The browser log showed no approval
request. The test now waits for the button to be enabled and clear
of moving panels and notices before it clicks. It still checks the
result and the saved deadline. See `browser/failure-4.png`. Both
browser runs removed their disposable databases. See `lifecycle.json`
in each directory.

The four picklist print requests include document generation. The
first run took 3,502.75 ms in English and 2,929.81 ms in Arabic.
The second run took 4,259.40 ms in English and 2,246.47 ms in Arabic.
The median was 3,216.28 ms. The 95th percentile and maximum were
4,259.40 ms. Both English requests exceeded three seconds. See
`requests.jsonl` in each directory. The page timings below exclude
document generation.

## General search

One client ran three repetitions on macOS 15.6.1, ARM, eight logical CPUs
and PostgreSQL 18.4. The one-minute host load ranged from 7.82 to 24.72.
The median was 14.29. LLVM JIT was unavailable. There was no JIT compilation
time. This workload used 51,003 aggregations, 153,009 records, 306,018 text
chunks and 175,276 audit events. The search page size was 100. The result
limit was 1,000. This run used the existing workload. It did not include
a separate text storage stress test.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Search and filters | 192 | 73.15 | 672.80 | 5,796.30 |
| Tab results | 684 | 152.75 | 891.00 | 6,627.80 |
| Audit history | 42 | 72.97 | 93.05 | 114.53 |
| Global Search page | 18 | 505.05 | 2,876.60 | 2,876.60 |
| Child aggregations | 339 | 121.70 | 231.10 | 567.50 |
| Contained records | 273 | 106.60 | 168.60 | 226.30 |
| Activity | 18 | 18.06 | 264.53 | 264.53 |
| All search samples | 1,566 | 119.50 | 464.00 | 6,627.80 |

The result checks passed. The timing check failed. The table shows all
13 first-page responses over three seconds for the reader account. A dash
means that the response met the target.

| Operation | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) |
| --- | ---: | ---: | ---: |
| Broad content search | 4,239.7 | 5,796.3 | 4,597.7 |
| Records, broad combined search | 5,530.7 | 3,102.7 | — |
| Records, saved broad combined search | — | 3,612.7 | 3,027.9 |
| Records, broad grouped search | — | 3,587.2 | 3,538.3 |
| Records, broad content search | — | 6,627.8 | 3,665.1 |
| Records, broad metadata search | — | — | 3,506.6 |
| Records without a location | 3,209.0 | — | — |

The runner removed the disposable database. See `general/cleanup.json`.
The `general/` directory contains the criteria, identifiers, scores, plans,
host samples and response times. The search code did not change.

## Physical spaces

The API fixture used 105 Sites with 100 rooms each. The browser fixture
used a separate Site with 78,524 spaces and 76,800 slots. One client ran
three API repetitions. The API host had a one-minute load from 6.23
to 10.92 with a median of 8.63. The two browser runs used
Chrome 159.0.8154.113 with no other test suite on the host.
The API checks include the time for an authenticated request and its
response. The timing for each return operation includes selection and
inspection. It excludes setup and changes to loan data.

The test request had 100 aggregations. Each of two shelves had 50
assignments. The initial selection included 100 references and five
item details. Receipt searches return matching items. Reshelving searches
return matching destinations. The search for one number showed all 50
items at that destination in pages of five. The test checked item order,
counts, versions, staging area and denial of access.

| Operation | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All space API requests | 3,717 | 14.33 | 46.46 | 724.98 |
| Chrome, complete tab changes | 54 | 63.50 | 80.00 | 83.00 |
| Grouped requests | 129 | 34.07 | 72.81 | 165.46 |
| Picklists | 39 | 40.36 | 80.79 | 171.80 |
| Approve extension | 141 | 22.98 | 29.42 | 36.11 |
| Approve extension · Summary | 3 | 29.79 | 36.11 | 36.11 |
| Approve extension · All item pages | 60 | 22.83 | 27.20 | 32.21 |
| Approve extension · Common title in reverse order | 60 | 23.31 | 29.42 | 33.05 |
| Approve extension · One deadline | 9 | 21.75 | 29.98 | 29.98 |
| Approve extension · One item number | 3 | 23.28 | 24.79 | 24.79 |
| Approve extension · No matches | 3 | 17.90 | 20.71 | 20.71 |
| Approve extension · Denied access | 3 | 4.80 | 6.14 | 6.14 |
| Request return | 141 | 23.65 | 29.68 | 38.76 |
| Request return · Summary | 3 | 24.24 | 28.43 | 28.43 |
| Request return · All item pages | 60 | 23.24 | 30.09 | 35.17 |
| Request return · Common title in reverse order | 60 | 24.27 | 29.26 | 38.76 |
| Request return · One deadline | 9 | 23.33 | 28.72 | 28.72 |
| Request return · One item number | 3 | 26.93 | 32.02 | 32.02 |
| Request return · No matches | 3 | 20.89 | 21.49 | 21.49 |
| Request return · Denied access | 3 | 4.83 | 5.89 | 5.89 |
| Reject extension | 141 | 23.40 | 29.25 | 33.69 |
| Reject extension · Summary | 3 | 23.14 | 24.23 | 24.23 |
| Reject extension · All item pages | 60 | 23.46 | 29.25 | 33.69 |
| Reject extension · Common title in reverse order | 60 | 23.98 | 29.91 | 30.62 |
| Reject extension · One deadline | 9 | 21.56 | 27.65 | 27.65 |
| Reject extension · One item number | 3 | 23.43 | 25.20 | 25.20 |
| Reject extension · No matches | 3 | 18.14 | 20.38 | 20.38 |
| Reject extension · Denied access | 3 | 5.57 | 6.21 | 6.21 |
| Receive return | 132 | 26.40 | 33.72 | 46.16 |
| Receive return · Initial selection | 3 | 42.36 | 46.16 | 46.16 |
| Receive return · All item pages | 60 | 26.89 | 33.20 | 36.97 |
| Receive return · Common title in reverse order | 60 | 26.02 | 31.96 | 35.16 |
| Receive return · One item number | 3 | 24.44 | 29.61 | 29.61 |
| Receive return · No matches | 3 | 21.52 | 25.51 | 25.51 |
| Receive return · Denied access | 3 | 15.25 | 15.99 | 15.99 |
| Confirm reshelving | 132 | 47.49 | 62.85 | 144.20 |
| Confirm reshelving · Initial selection | 3 | 46.69 | 59.10 | 59.10 |
| Confirm reshelving · Summary | 3 | 36.08 | 42.97 | 42.97 |
| Confirm reshelving · Common title in reverse order | 30 | 51.22 | 62.28 | 75.25 |
| Confirm reshelving · First home | 30 | 52.69 | 80.90 | 144.20 |
| Confirm reshelving · Second home | 30 | 47.59 | 60.24 | 61.30 |
| Confirm reshelving · One item number | 30 | 43.15 | 48.25 | 53.96 |
| Confirm reshelving · No matches | 3 | 45.32 | 45.57 | 45.57 |
| Confirm reshelving · Denied access | 3 | 21.65 | 22.39 | 22.39 |

The table includes subsets of the API totals.
All API requests and all 54 tab changes met the three-second limit.
The three runners removed their disposable databases. See
`spaces/summary.json`, `spaces/api/space-tree.json` and the two
`tab-clicks.jsonl` files. The API report has the expected results and plans.

### Comparison

The benchmark returned a failure for the reference check. The
[original reference](space-three-reference-2026-12-18.json) used Chrome
159.0.8154.108. This run used 159.0.8154.113. The runner requires an
exact match. The reference and limits did not change.

* The API profile matched the reference. None of the 205 common API
  groups met the regression criteria. See `spaces/original-comparison.json`.
* The [previous run](physical-return-decisions-2026-12-22.md#physical-spaces)
  used the same browser version and data profile. Its median host load
  was 9.44. None of the 333 common groups met the regression criteria.
  See `spaces/previous-comparison.json`.
* The test flags a median increase of at least 30 percent and at least
  50 ms. Each sample must also meet the three-second limit. The two new
  return workloads have no earlier comparison.
