# Move child aggregations between unplaced boxes

This report covers [SPM-04, section 5](../../specs/physical-records-and-space-management.md#move-selected-child-aggregations)
for revision 1.20. The [measurements](unplaced-children-2026-12-19.json)
give the number of samples, median, nearest-rank 95th percentile and maximum
in milliseconds. The complete local evidence is in
`.runtime/unplaced-children-20261219/`.

## Functional checks

All 36 checks for placement, the arrival scan, route policy and message
catalogues passed. The runner removed the disposable test database.
The initial test of version checks used a version from before an access
change. The API rejected it with HTTP 412. The test now checks this
rejection and reads the current version before the successful movement.

The [placement tests](../../backend/services/api/tests/test_physical_placement.py)
use the API to check the selection, preview and final change. The worker
can select a child in the parent's box or in another unplaced box. The API
omits children that inherit their location, children at the destination and
children in a registered space. A selected child keeps its assigned home.
An unchecked child with its own current box stays in that box.

The tests check stale versions, a change of access to a source box and a
full destination. A failed movement leaves the parent and child in their
original boxes. A destination that the worker cannot use returns HTTP 404.

All 78 [editor interaction tests](../../frontend/webui/interaction/tests/test_physical_space_editors.py)
passed. A change of destination clears the previous child selection.
The browser check used the WebUI dialogs with sample API replies in English
and Arabic at widths of 920 and 390 pixels. It selected two children, closed
a second selection without confirmation, checked the review and completed
a simulated save. The dialogs fit at both widths.

Both message catalogues have 5,259 keys in the same order. The two new
Arabic drafts need review. The separate draft generator check reports 14
existing findings for 13 other keys. The findings match the checked-in
version. The two new keys pass the draft check.

## Physical spaces

The [performance test](../../tools/physical_space_performance.py) adds a
separate parent after the existing API checks. Of 102 children, 50 have
boxes without a Site and 50 have boxes registered at a Site. One more
child is already in the destination box. The last child inherits the
parent's location. The worker must see exactly 100 children. The check
compares IDs, order, source codes, placement state, count and last page
for all 25 pages. It also checks an empty result and denied access.

The first two attempts did not give a complete API report. See `spaces/`
and `spaces-final/` in the evidence directory. The first fixture gave
the children a different medium from their parent. The database rejected
the insert. The second fixture gave both users view access through their
unit. The API denied the location change with HTTP 403. The test expected
HTTP 404 for a hidden parent. The corrected fixture uses the parent's
medium and explicit grants for the reader only. The runner removed all
six databases from these attempts. The access rules and benchmark limits
did not change.

The complete run in `spaces-verified/` passed. One client ran three API
repetitions on macOS 15.6.1 with eight CPUs and PostgreSQL 18.4 without
JIT support. The API fixture started with 51,003 aggregations and 153,009
records. It included 105 Sites with 100 rooms each. During this run the
one-minute load ranged from 94.81 to 106.84. The median was 100.99.
The previous run on 18 December had a median load of 8.73. The host loads
differ too much to attribute small timing differences to this change.

| API request | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Unplaced boxes, 100 eligible children | 75 | 23.24 | 28.54 | 44.78 |
| Unplaced boxes, no children | 3 | 14.92 | 17.82 | 17.82 |
| Unplaced boxes, access denied | 3 | 5.06 | 5.74 | 5.74 |
| Unplaced boxes, empty branch with access denied | 3 | 5.82 | 6.27 | 6.27 |
| Registered spaces, 55 eligible children | 42 | 20.24 | 23.89 | 33.37 |
| Registered spaces, no children | 3 | 12.79 | 13.55 | 13.55 |
| All space API requests | 2,604 | 9.09 | 37.81 | 980.98 |

The query plan in `spaces-verified/api/space-tree.json` shows 102 descendants,
100 candidates and 100 eligible children. The final box lookup used the
index four times for the four rows on the page. Plan execution took 19.574 ms.
The empty branch took 0.419 ms. These plan times exclude HTTP processing.
The previous registered-space selector median was 19.94 ms. The new
unplaced-box case has no earlier measurement.

Two Chrome runs measured 54 tab changes with no other test suite running.
The large Site had 78,524 spaces and 76,800 slots. The table shows times
for that Site. The other measurements cover a room and a small Site.

| Large Site | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Properties, first display | 6 | 53.0 | 94 | 94 |
| Properties, complete | 6 | 81.0 | 111 | 111 |
| Holdings, complete | 6 | 64.0 | 80 | 80 |
| Event history, complete | 6 | 65.5 | 146 | 146 |

No sample exceeded three seconds. None of the 246 comparisons with the
[unchanged reference](space-three-reference-2026-12-18.json) reached the
regression threshold. The runner removed all three databases from the
complete run. See `spaces-verified/summary.json` for individual tab changes
and differences from the reference.

## General search

One client ran three repetitions with 51,003 aggregations, 153,009 records,
306,018 text chunks and 175,269 audit events. The runner waited 120 seconds
after the load. The host used eight CPUs and PostgreSQL 18.4 on macOS.
JIT compilation was unavailable. The search transaction set JIT to off.
The one-minute host load ranged from 9.26 to 80.63. The median was 19.31.

| Operation | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Global search | 192 | 45.20 | 465.20 | 2,617.40 |
| Global search page | 18 | 407.55 | 2,093.20 | 2,093.20 |
| Advanced search and filters | 684 | 106.80 | 503.30 | 1,836.90 |
| Child aggregations | 339 | 113.70 | 145.50 | 191.00 |
| Contained records | 273 | 106.20 | 144.10 | 157.80 |
| Activity | 18 | 10.325 | 76.584 | 76.584 |
| Audit | 42 | 60.35 | 78.915 | 133.558 |
| All operations | 1,566 | 103.80 | 366.90 | 2,617.40 |

All checks passed. The longest sample was the reader's first page for
`broad_combined`. No sample exceeded three seconds. The runner removed
the database. See `search/` for criteria, expected results, ranked IDs,
scores, response times, execution plans and the cleanup record.
