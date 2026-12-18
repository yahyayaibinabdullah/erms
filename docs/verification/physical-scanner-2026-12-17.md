# Physical holdings scanner checks, 17 December 2026

These checks apply to [revision 1.14](../../specs/physical-records-and-space-management.md).
See the [scanner procedure](../physical-space-operations.md#use-a-scanner).

| Requirement | Check | Test |
| --- | --- | --- |
| SPM-05 and SPM-06 | Move a packed box and the previous home box in one group. Keep an absent member's actual location when its home moves. | [Bulk assignment tests](../../backend/services/api/tests/test_physical_bulk.py) |
| SPM-07 | Count each visible outcome across pages. Exclude inaccessible items. Check the manifest again. Preserve locations and custody. | [Inventory tests](../../backend/services/api/tests/test_physical_scanning.py) |
| SPM-08 | Relocate a packed box directly or after temporary placement. Reject missing physical confirmation. Return to a previous destination. Verify atomic changes and safe retries. | [Movement tests](../../backend/services/api/tests/test_physical_scanning.py) |
| SPM-08 | Scan a box before it has a Site. Check the registering role. Reject the label of a box that the worker cannot access. Count the packed box once when the worker also scans its contents. | [Registration and relocation test](../../backend/services/api/tests/test_physical_scanning.py) |
| SPM-06 through SPM-08 | Select each mode and scope. Read successive inputs. Verify the badge, review, receipt, cancellation, and recovery in both languages. | [Chrome check](../../tools/webui_browser_spaces.py) |

Run the tests from the repository root. Each runner creates and removes its own database.
Make `rsvg-convert` available on the path for the independent symbol check.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py \
  backend/services/api/tests/test_physical_scanning.py \
  backend/services/api/tests/test_physical_bulk.py \
  backend/services/api/tests/test_physical_placement.py \
  backend/services/api/tests/test_physical_box_registration.py
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_webui_integration.py \
  --fixed-fixture --browser chrome --browser-scope physical-scanning
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_space_performance.py
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_search_performance.py
```

## Functional checks

The API run passed 61 tests, including three catalogue checks. A separate run
passed all 15 scanner tests with the final registering role check. Each runner
removed its database. The WebUI passed 59 editor and label checks.

Chrome passed all four sign-in and scanner checks in English and Arabic.
The check used keyboard input with an Enter suffix. It did not use a hardware
scanner. The runner removed its database. See the local screenshots and results
in `.runtime/scan-ui-1217-6/`. All seven SVG symbols match the approved mockup.
The symbols include five scenes and two components that the scenes share.

Both catalogues have the same 5,169 keys in the same order. This change adds
52 scanner messages with Arabic drafts. It removes `spaces.ui.scan_worker`
and `spaces.ui.scan_subtree` from the files. The catalogue checks include
placeholders, source text, terminology and the artifact hash. The Arabic
drafts require review before publication.

## Space performance

The [space report](space-scanner-2026-12-17.json) passed the comparison with
the [original baseline](space-compact-grid-2026-12-16.json). No group reached
the regression threshold. No space sample exceeded three seconds. Times are
in milliseconds. The scanner rows are part of the API group. The Site rows
are part of the browser group.

| Sample group | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Space API | 1,801 | 9.82 | 68.36 | 1,060.16 |
| Inventory pages | 9 | 846.39 | 1,060.16 | 1,060.16 |
| Session recovery | 6 | 14.61 | 42.45 | 42.45 |
| Inventory, access denied | 3 | 3.24 | 3.84 | 3.84 |
| Session recovery, access denied | 3 | 4.10 | 4.56 | 4.56 |
| Browser tabs, complete | 54 | 74.50 | 130 | 240 |
| Large Site, Properties | 6 | 101.50 | 240 | 240 |
| Large Site, Holdings | 6 | 107.50 | 136 | 136 |
| Large Site, Event history | 6 | 69 | 121 | 121 |

One client used Chrome 159 on the same host. No other test suite ran during
the browser measurements. Each browser run used a Site with 78,524 spaces
and 76,800 slots. The separate API database had 105 Sites, 51,003 aggregations
and 153,009 records. The inventory check verified all 108 unscanned units on
each page. The runner removed all three databases.

## General search

The [general search check](../../tools/check_search_performance.py) failed the
three-second limit once. All correctness checks passed. The second row gives the
three measurements for the affected page. The first row includes these samples.
Times are in seconds.

| Sample group | Samples | Median | p95 | Maximum | Above 3 s |
| --- | ---: | ---: | ---: | ---: | --- |
| Global Search, records, aggregations and audit search pages | 936 | 0.1540 | 0.7545 | 3.1909 | 3.1909 |
| Global Search, reader, `broad_combined`, page 1 | 3 | 2.7623 | 3.1909 | 3.1909 | 3.1909 |

The query `common OR universal` matched 204,012 items. Each page had 100 items.
The test used one client and three repetitions. The database contained 51,003
aggregations, 153,009 records and 306,018 chunks. The host ran macOS 15.6.1
on ARM64 with eight CPUs and PostgreSQL 18.4. JIT was unavailable.
Some functional tests ran on this host during the first part of the check.
The local report in `.runtime/scan-search-1217/` includes the expected
results, plans, times and confirmation that the runner removed the database.
Keep the slow sample for a separate search investigation.
