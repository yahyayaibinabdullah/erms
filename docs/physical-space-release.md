# Physical records and Spaces release rehearsal

**Phase 9 passed on 10 December 2026.** All 18 requirements have local verification
evidence. All databases used for this rehearsal were disposable and were removed.

The [specification](../specs/physical-records-and-space-management.md#13-requirement-to-verification-plan) defines the acceptance criteria.
The [operator guide](physical-space-operations.md) covers upgrade, mapping, permissions, publication, scanning, and recovery.

## Installation and upgrade

The fresh installation and the upgrade from revision
`570ba07032fd36b3681c0c9c1ed5aad1d03cae0d` passed. The upgrade started with
the migration 134 ledger and applied migrations 135 through 143. The complete
normalized PostgreSQL schema dumps matched. The migration receipts, two fixed
space IDs, and nine privileges on the `SPACE_MANAGER` Profile also matched.

The first comparison found column order differences in five tables. The fresh
schema now uses the upgrade order. It also declares all custody and scanner
columns in their table definitions. The repository's canonical schema check
passed for 2,184 statements and 441 functions.

The old current location `SH01` matched two shelves. The old assigned location
`Old reading room` matched none. The upgrade stopped with both source values
intact. After a reviewer selected the shelf and recorded a reason for each
field, the upgrade succeeded. The final database retained the original text,
the reviewer, the reasons, and the selected references.

Migration 144 adds the seven new global privileges to `ALL_PRIVS`. The repeat
rehearsal checked that the Profile holds the full privilege catalogue on both
the fresh installation and the upgraded instance. Both normalized schema dumps
matched. All 26 focused checks passed, including Site creation with `ALL_PRIVS`,
denial for a view-only role, Site grants, and transfer. See
`.runtime/physical-space-release/all-privs-144/` for the rehearsal and database
cleanup, and `.runtime/all-privs-144-tests.xml` for the focused checks.
The migration 144 search check passed all 1,566 requests. The median was
0.1517 seconds, the 95th percentile was 0.3825 seconds, and the maximum was
2.8878 seconds. See `.runtime/search-performance/all-privs-144/` for the full results.

### Loan extension decisions after migration 168

Use the [extension procedure](physical-space-operations.md#find-an-extension-request)
for SPM-09, SPM-10 and MSG-011. Check both languages.

1. Refer the initial request to one person. Complete the delivery and
   receipt. Request an extension for two items. Check that the loan
   and the original deadline stay in effect.
2. Check the pending indicator in both queues. Use the filter in the
   staff queue. Check the proposed deadline and Site authority.
   Open **Review extension** from the Inbox.
3. Remove **Manage physical requests** at the Site from the original
   approver. Keep the initial approval grant. Check that neither
   extension decision is available to this user.
4. Use another authorized Site manager outside the referral. Reject
   one extension. Check that the other item still needs a decision.
   Approve the other extension. Check both deadlines and the history.
5. Request another extension. Check that the earlier message does
   not show **Action required** again.

See the [verification record](verification/physical-extension-decisions-2026-12-28.md).

## Storage and loan journey

The rehearsal created a Draft Site with one room and four slots, then published
it. Two simultaneous group confirmations competed for the same consecutive slots.
One group succeeded. Both boxes in the losing group stayed unplaced, and its
operation ID had no movement event. The test tracked a loose holding and a
boxed holding. It scanned a move and an inventory, checked the reservation at
the home slot, and replaced the box.

The second worker reviewed the request and dispatched the item. The original
deadline was four days from dispatch. The worker extended the deadline,
deactivated the home slot, received the item, and reshelved it in its assigned
replacement box. The test checked the space counts and the item, box, scan, and
custody events. The Site definition crossed to the upgraded database as a JSON
file. The imported Site had six nodes, new scan identities, and zero holdings.
The destination published it and exported the same definition.

The files in `.runtime/phase9-release/final/` contain the two setup logs,
schema dumps, comparison, migration receipts, original location report, reviewed
mappings, exported Site, correlated events, destination result, and cleanup.

## Requirement evidence

The links below identify the implementation and the executable checks. The
[phase record](physical-space-implementation.md) gives the earlier test results,
including the populated upgrades and the English and Arabic browser journeys.

| ID | Implementation | Executed checks |
| --- | --- | --- |
| SPM-01 | [Placement](../backend/services/api/physical_placement.py) and [physical existence checks](../database/migrations/138_physical_aggregation_locations.sql) | [Placement](../backend/services/api/tests/test_physical_placement.py) and [destruction](../backend/services/api/tests/test_disposition_physical.py) cover physical and mixed items, inherited units, and loss of physical existence. |
| SPM-02 | [Space model](../database/migrations/135_physical_space_foundation.sql) and [setup](../backend/services/api/space_setup.py) | [Setup cases](../backend/services/api/tests/test_space_setup.py) create, edit, and reload each space type. They check skipped levels and full addresses. |
| SPM-03 | [Capacity, ceilings, and deactivation](../backend/services/api/physical_spaces.py) and [placement](../backend/services/api/physical_placement.py) | [Placement cases](../backend/services/api/tests/test_physical_placement.py) check occupied, reserved, and available capacity, boxes, loose storage, deactivated spaces, and competing placements. [Loan cases](../backend/services/api/tests/test_physical_loans.py) check the return to a retained home. |
| SPM-04 | [Location references and inheritance](../database/migrations/138_physical_aggregation_locations.sql), [location controls](../frontend/webui/physical_location_controls.py) and [child selection](../frontend/webui/aggregation_child_selector.py) | [Placement cases](../backend/services/api/tests/test_physical_placement.py) check independent inheritance, explicit child locations, Missing, Outside and separate box access. [Unplaced box checks](verification/unplaced-children-2026-12-19.md) cover child selection, access, capacity and rollback. The [single packing review checks](verification/packing-review-2026-12-19.md) cover box selection, reason focus, Back and Save. The [placement browser check](../tools/webui_browser_spaces.py) opens each box from aggregation and record metadata in English and Arabic. [Generator cases](../backend/services/api/tests/test_code_generator_text_sources.py) check the full address and changed source values. |
| SPM-05 | [Group assignments](../backend/services/api/physical_bulk.py) and [area placement](../backend/services/api/physical_area.py) | [Bulk cases](../backend/services/api/tests/test_physical_bulk.py) check the three move modes, cross-Site permissions, exact mappings, stale reviews, rollback and retry. [Area cases](../backend/services/api/tests/test_physical_area.py) check both methods at each level. [Browser checks](../tools/webui_browser_area.py) select a Bay and verify the saved locations in both languages. |
| SPM-06 | [Labels and scan sessions](../backend/services/api/physical_scanning.py) and [box registration](../database/migrations/136_physical_box_registration.sql) | [Scanner cases](../backend/services/api/tests/test_physical_scanning.py) check worker identity, reprint, replacement, retired labels, and independent decoding of QR and Code 128. |
| SPM-07 | [Inventory](../backend/services/api/physical_scanning.py) | [Scanner cases](../backend/services/api/tests/test_physical_scanning.py) check box and member observations separately, hidden items, interrupted sessions, and evidence after confirmation. |
| SPM-08 | [Scanned movement](../backend/services/api/physical_scanning.py) and [scanned circulation](../backend/services/api/physical_loan_scans.py) | [Scanner cases](../backend/services/api/tests/test_physical_scanning.py) check multiple destinations, duplicate scans, and a race with a manual move. [Loan cases](../backend/services/api/tests/test_physical_loans.py) check return to the assigned box. |
| SPM-09 | [Requests](../backend/services/api/physical_requests.py) and [loans](../backend/services/api/physical_loans.py) | [Request cases](../backend/services/api/tests/test_physical_requests.py) check competing periods, referral, and renewed approval. [Loan cases](../backend/services/api/tests/test_physical_loans.py) check custody, failed delivery, partial return, and reshelving. |
| SPM-10 | [Loan terms](../backend/services/api/physical_loans.py) and [notifications](../backend/services/api/physical_request_notifications.py) | [Loan cases](../backend/services/api/tests/test_physical_loans.py) check deadlines from actual dispatch, fixed deadlines, extensions, recipient access, retry, and cancellation of reminders at receipt. |
| SPM-11 | [Site grants](../backend/services/api/physical_spaces.py), [request access](../backend/services/api/physical_requests.py), and [route policies](../security/operation-policy-registry.json) | [Foundation cases](../backend/services/api/tests/test_physical_space_foundation.py) check grants and administrator lockout. [Requests](../backend/services/api/tests/test_physical_requests.py) and [placement](../backend/services/api/tests/test_physical_placement.py) check effective roles, self-approval, Site scope, and loss of access. |
| SPM-12 | [Movement events](../database/migrations/138_physical_aggregation_locations.sql) and [custody events](../backend/services/api/physical_loans.py) | [Placement](../backend/services/api/tests/test_physical_placement.py), [loans](../backend/services/api/tests/test_physical_loans.py), and [destruction](../backend/services/api/tests/test_disposition_physical.py) check linked history, access, audit rollback, and evidence retained after destruction. |
| SPM-13 | [Release rehearsal](../tools/check_physical_space_release.py), [generator resolution](../backend/services/api/code_generation_creation.py), and [WebUI](../frontend/webui/physical_space_browser.py) | [Upgrade and journey](../backend/services/api/tests/physical_space_release_cases.py), [collection reports](../backend/services/api/tests/test_disposition_physical_presentation.py), [browser](../tools/webui_browser_space_release.py), [closure and inheritance](../backend/services/api/tests/test_api.py), and [timing checks](../tools/physical_space_performance.py). See the results below. |
| SPM-14 | [Space actions](../frontend/webui/physical_space_browser.py), [Site wizard](../backend/services/api/space_setup.py) and [level breakdown](../frontend/webui/physical_space_review.py) | [Action tests](../frontend/webui/interaction/tests/test_physical_space_editors.py) check administration rights, existing children and configured levels in English and Arabic. The [physical-wizard browser check](../tools/webui_browser_spaces.py) checks the preview and Properties, illustrations, address highlights, capacity, edits, and confirmation. [Setup cases](../backend/services/api/tests/test_space_setup.py) check generation, skipped levels, retry, and concurrent creation. [Transfer cases](../backend/services/api/tests/test_site_transfer.py) check denial after import. |
| SPM-15 | [Site properties and selectors](../backend/services/api/physical_spaces.py) and [dialogs](../frontend/webui/physical_space_dialogs.py) | [Foundation cases](../backend/services/api/tests/test_physical_space_foundation.py) and [setup cases](../backend/services/api/tests/test_space_setup.py) check required properties, authorizations, and lookup of a selected contact. |
| SPM-16 | [Site transfer](../backend/services/api/site_transfer.py) and [file format](../specs/site-definition-json.md) | [Transfer cases](../backend/services/api/tests/test_site_transfer.py) cover all four privacy choices, reference replacement, conflict, cancellation, atomic retry, and new Draft identities. [Volume case](../backend/services/api/tests/space_wizard_volume.py) checks 78,525 spaces and creation events. [Transfer work checks](../backend/services/api/tests/test_site_transfer_work.py) cover access, retry and messages. |
| SPM-17 | [Site setup and publication](../backend/services/api/space_setup.py) | [Setup cases](../backend/services/api/tests/test_space_setup.py) and [transfer cases](../backend/services/api/tests/test_site_transfer.py) check Draft visibility, publication readiness, and imported Draft restrictions. |
| SPM-18 | [Contiguous recommendations](../backend/services/api/physical_runs.py) and [atomic confirmation](../backend/services/api/physical_bulk.py) | [Bulk cases](../backend/services/api/tests/test_physical_bulk.py) check actual capacity, physical order, gaps, and no fit. [Scanner cases](../backend/services/api/tests/test_physical_scanning.py) race manual and scanned confirmation for a slot. |

## Functional checks

| Run | Result | Local evidence |
| --- | --- | --- |
| Generator sources, placement, group assignment, inventory, loans, physical destruction, and collection reports | 106 passed. The generator upgrade case requires its own earlier database. | `.runtime/phase9-release/regressions.xml` |
| Generator upgrade from migration 129 to 130, with an existing issued counter | The case skipped above passed on its required baseline. | `.runtime/phase9-release/generator-upgrade.xml` |
| Site setup, grants, API policy declarations, translation integrity, and Site transfer | 37 passed. Transfer included a second instance. | `.runtime/phase9-release/setup-and-transfer.xml` |
| Change the location of a closed aggregation and check inheritance | 1 passed. | `.runtime/phase9-release/closure.xml` |
| Fresh storage journey and populated upgrade | Both passed. The final schema comparison found zero differences. | `.runtime/phase9-release/final/run.json` |

The destruction and report checks covered hold and access guards, released
capacity, surviving box members, earlier report snapshots, and grouped collection
reports. The generator checks covered location placeholders, changed addresses
at save, and existing issued codes. Only disposable databases received migrations.
The demo database received no changes during Phase 9.

## General search

The repeat run used 51,003 aggregations and 153,009 records on macOS ARM64, with
PostgreSQL JIT unavailable. One client sent sequential requests. Other Wathiq database
checks started after this database was removed. All 1,566 responses met the
three-second limit. The median was 0.1478 seconds, the 95th percentile was
0.3807 seconds, and the maximum was 2.5167 seconds. The run retained the
expected results, query plans, individual timings, host information, and cleanup
in `.runtime/search-performance/phase9-release-general/`. The
[Phase 8 measurements](physical-space-phase8-search-check.md) remain available.

## Spaces performance

One client sent sequential requests to PostgreSQL 18.4 on macOS ARM64.
Other disposable tests ran on the host. The base fixture had 51,003 aggregations
and 153,009 records. The Spaces fixture added 105 Sites with 100 rooms each.
The inheritance check added 100 children to a boxed parent that already had
55 separately placed children. The preview returned 50 affected children and
the correct total of 100. The bulk preview checked six destination mappings.
The scanner check read a registered box in a shelf inventory.

| Request | Samples | Median (s) | 95th percentile (s) | Maximum (s) |
| --- | ---: | ---: | ---: | ---: |
| Sites, child pages, and last-child lookup | 27 | 0.0070 | 0.0418 | 0.1450 |
| Search for a location or look up a selected location | 24 | 0.0210 | 0.1383 | 0.7609 |
| Preview an inherited location change | 3 | 0.0811 | 0.5078 | 0.5078 |
| Preview six box placements | 3 | 0.1141 | 0.7965 | 0.7965 |
| Scan one box | 3 | 0.0196 | 0.0405 | 0.0405 |
| All Spaces requests, including the 50,000-space import review | 544 | 0.0076 | 0.1902 | 1.4187 |

Every Spaces request met the three-second limit. The individual timings,
expected results, query plans, host conditions, and cleanup are in
`.runtime/search-performance/phase9-release-spaces-verified/`. An initial
run stopped during fixture setup because generated IDs overlapped manually
seeded IDs. Its disposable database was removed. The final fixture allocates
its test children above the existing IDs.

## Browser, scanners, and translations

Chrome 158 loaded the dashboard without a Spaces request or a camera decoder.
Sign-in through the visible dashboard took 8.805 seconds, including browser
interaction with the sign-in form. Across three visits in each language, the
Spaces tree took 0.150 to 0.281 seconds to display the new Site. Each visit
made one root page request. The browser reported zero errors. See
`.runtime/phase9-release/browser/` for the resource paths, request log,
individual timings, and database cleanup.

The scanner checks used simulated keyboard input with an Enter suffix and a
software decoder for the printed QR and Code 128 artwork. Physical USB and
Bluetooth scanners, printers, and cameras did not take part in the rehearsal.
The [Phase 5 scanner record](physical-space-implementation.md#phase-5-verification-on-10-december-2026)
gives the input and recovery cases.

English and Arabic have the same 4,809 active catalogue keys. The glossary
check passed all 1,053 uses of the 35 approved terms. The 389 Arabic messages
under `spaces.*` are drafts for human review. Phase 9 added no interface
wording or environment settings. The configuration checks confirmed one owner
for each of the 131 settings and agreement between both API environment templates
for all 37 API settings.

## Repeat the checks

Run these commands from the repository root. Each command creates its own
disposable database or pair and removes it on exit. For an isolated general
search timing run, let it finish before starting another database check.

```sh
backend/services/api/.venv/bin/python tools/check_physical_space_release.py
backend/services/api/.venv/bin/python tools/check_search_performance.py
PYTHONPATH=. backend/services/api/.venv/bin/python tools/isolated_postgres.py .runtime/space-check/postgres.log tools/check_search_performance.py --space-tree-only
backend/services/api/.venv/bin/python tools/run_webui_integration.py --fixed-fixture --browser chrome --browser-scope physical-release
```


## Background creation and Site transfer, 15 December 2026

The [release rehearsal](../tools/check_physical_space_release.py) used a new installation
and a separate database with migrations 135 through 151. The first comparison found
a different column position for the external box reference from migration 150. After
the correction to the fresh schema, both databases passed the transfer and the schema
comparison. See `.runtime/space-transfer-release-2/`. The runner removed both databases.

The [volume case](../backend/services/api/tests/space_wizard_volume.py) used 4 rooms,
10 bays per room, 2 rows per bay, 20 shelves per row and 48 slots per shelf. The wizard
created 78,524 spaces. The file contained 78,525 spaces including the Site. It had
15,935,947 bytes. Each run verified the final address, event counts, transaction IDs,
and destination Draft. These bulk timings include the wait for the worker.

| Operation | Run 1 (s) | Run 2 (s) | Run 3 (s) |
| --- | ---: | ---: | ---: |
| Accept the wizard request | 0.049 | 0.024 | 0.014 |
| Complete the wizard from submission | 12.839 | 11.457 | 14.184 |
| Export and download the complete file | 2.061 | 5.115 | 2.553 |
| Review the final page | 0.879 | 0.843 | 0.839 |
| Accept the confirmed import | 0.156 | 0.160 | 0.173 |
| Complete the import from submission | 19.068 | 14.436 | 14.568 |

See `.runtime/transfers-volume-1.log` through `.runtime/transfers-volume-3.log`.
Run 2 completed the transfer checks. Its cleanup failed because the database protects
the two system spaces. The runner removed the disposable database. Run 3 kept the
system spaces and added an index only after the measurements to speed up cleanup.
The three-second page target applies to interactive requests. The complete file transfer
and tree creation run in the background.

The Spaces page test used one client on macOS 15.6.1, Apple silicon, PostgreSQL 18.4
without JIT, 105 Sites, 100 rooms per Site, 105 transfers, 51,003 aggregations and
153,009 records. The local stack and other disposable checks shared the host.
The transfer list used 10 rows per page. The import preview used 25. No sample
exceeded three seconds. The two runs used separate disposable databases.

| Interactive requests | Samples | Median in seconds | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| First run, all Spaces pages | 799 | 0.0134 | 0.2174 | 2.0174 |
| Repeat, all Spaces pages | 799 | 0.0137 | 0.1373 | 1.6468 |
| Repeat, transfer list pages | 33 | 0.0087 | 0.0350 | 0.0370 |
| Repeat, one transfer by ID | 3 | 0.0190 | 0.0276 | 0.0276 |
| Repeat, first and last import pages for 78,525 spaces | 6 | 1.4578 | 1.6468 | 1.6468 |

The reports in `.runtime/transfer-bench-1/` and `.runtime/transfer-bench-2/` retain the
individual samples, expected IDs, plans, host settings and cleanup results. The last
three rows are subsets of the repeat. The Chrome checks in `.runtime/wizard-progress-2/`
and `.runtime/transfer-progress-3/` cover English and Arabic. They include navigation
during creation, download, reopening the transfer list, cancellation before confirmation
and opening the imported Draft.

## Export deadlines and space details, 16 December 2026

The [release rehearsal](../tools/check_physical_space_release.py) compared an upgrade
through migration 153 with a new installation. The test installed migration 152 before
it started the current API on the old fixture. This let the API read the new setting.
The upgrade kept the original deadline of a completed export. It updated the standard
English and Arabic success templates. Both schema definitions matched. The runner
removed both databases. See `.runtime/expiry-release-2/run.json`.

The [transfer tests](../backend/services/api/tests/test_site_transfer_work.py) checked
the default, invalid values, a change from 48 hours to 1 hour, and the saved deadline
for each file. They checked download access before and after expiry, file removal,
history and both message languages. See `.runtime/expiry-transfer-1.log`.
The Settings and catalogue checks passed. See `.runtime/expiry-settings-1.log`.
All 67 Settings and editor interaction tests passed. See `.runtime/expiry-ui-4.log`.

The [Chrome checks](../tools/webui_browser_spaces.py) covered English and Arabic.
They checked the Settings field, the deadline in the progress dialog and the reopened
list, download and import. The space detail checks verified that the history tab
uses the full width and the hierarchy is available again on return. See
`.runtime/expiry-browser-2/` and `.runtime/expiry-history-1/`.

The representative Spaces check used one client on macOS 15.6.1 with PostgreSQL 18.4
on Apple silicon. JIT was unavailable. The local stack and other test processes shared
the host. The fixture had 105 Sites, 100 rooms per Site, 105 transfers, 51,003 aggregations
and 153,009 records. No request exceeded three seconds. The transfer rows below are
subsets of the first row. All times are in seconds.

| Request | Samples | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| All Spaces checks | 799 | 0.0080 | 0.1470 | 1.1133 |
| Transfer list, 10 per page | 33 | 0.0036 | 0.0154 | 0.0166 |
| Transfer by ID | 3 | 0.0043 | 0.0043 | 0.0043 |
| Import review, 25 per page | 30 | 0.0064 | 0.0141 | 0.0216 |
| Import review, first and last pages of 78,525 spaces | 6 | 0.7873 | 0.8251 | 0.8251 |

See `.runtime/expiry-pages-1/` for the expected results, individual times and plans.
The runner removed the test database. See `.runtime/expiry-pages-1.log`.

## Space detail tabs, 16 December 2026

The first change kept the controls in place and removed the capacity request
from Holdings and Event history. The [second change](#progressive-loading-of-properties)
separated Properties from capacity and changed the slot calculation.

The [Chrome test](../tools/webui_space_tab_timings.py) used one English session
per run. The local stack shared the Mac with the test services. Both runs used
Chrome 159.0.8154.59, macOS 15.6.1 on Apple silicon, and PostgreSQL 18.4 without
JIT. Each run used a fresh database. Both runners removed their databases.

The large Site had 4 rooms, 10 bays per room, 2 rows per bay, 20 shelves per row
and 48 slots per shelf. This gives 78,524 spaces below the Site. The room test
used the first room. The small Site had 1 room, 2 shelves and 4 slots. Both
Sites had empty Holdings. The test opened Event history, Holdings and Properties
in that order, three times per location. It waited 240 ms before each click.

The browser clock started at the click. It stopped one animation frame after the
requested content appeared. This estimates the time to render the tab. The old
controls appeared with the content. The new test also checks that the panel has
finished loading. The progress indicator alone cannot complete the measurement.
See the [individual clicks and API times](verification/space-detail-tabs-2026-12-16.json).

Each row has three samples per run. All times are in milliseconds. For three
samples, the nearest-rank 95th percentile is the maximum. The small Site had
more variation in the first run. Treat these figures as local measurements.

| Selection | Tab | Median before | Median after | Time saved | p95 and max before | p95 and max after |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Large Site | Properties | 698 | 215 | 69.2% | 735 | 218 |
| Large Site | Holdings | 700 | 81 | 88.4% | 767 | 88 |
| Large Site | Event history | 698 | 51 | 92.7% | 717 | 56 |
| Room | Properties | 280 | 100 | 64.3% | 282 | 103 |
| Room | Holdings | 268 | 51 | 81.0% | 321 | 52 |
| Room | Event history | 278 | 37 | 86.7% | 285 | 38 |
| Small Site | Properties | 144 | 53 | 63.2% | 538 | 65 |
| Small Site | Holdings | 132 | 51 | 61.4% | 159 | 54 |
| Small Site | Event history | 322 | 52 | 83.9% | 1,051 | 87 |

Across 27 clicks, the median fell from 285 to 53 ms. The 95th percentile fell
from 767 to 215 ms. The maximum fell from 1,051 to 218 ms. No click exceeded
three seconds. The new buttons showed selection in a median of 16 ms
(p95 of 21 ms, maximum of 29 ms). All 27 clicks kept the heading and controls.
The number of Spaces API requests fell from 51 to 33.

The large Site query plans show why the work decreased. The old capacity query
checked inheritance for each space and again for each terminal space. The new
query read the Site once. No aggregation had a location, so the inheritance
query ran zero times. See `.runtime/space-tabs-plans.json` and
`.runtime/tabs-after-plans.json`.

The separate [Spaces API test](../tools/physical_space_performance.py) used one
client on the same Mac with other tests running. The database had 105 Sites,
100 rooms per Site, 51,003 aggregations and 153,009 records. The test checked
all pages of 56 packed aggregations and 52 boxes, and 222 Site events. It also
checked empty results and denied access. No request exceeded three seconds.
The figures below measure requests only. The last two rows are subsets of the first.

| Request | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All Spaces checks | 817 | 7.52 | 130.54 | 1,389.26 |
| Site holdings, 50 per page | 9 | 44.53 | 94.83 | 94.83 |
| Site history, 50 per page | 15 | 54.75 | 801.36 | 801.36 |

See `.runtime/tabs-pages-1/space-tree.json` for results and plans. The [API
tests](../backend/services/api/tests/test_physical_placement.py) compared counts
with the database function. The [interaction tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
checked tab changes, late replies, changed names and loss of access. The
[browser checks](../tools/webui_browser_spaces.py) covered navigation, changes
to Site settings and scans in English and Arabic. See `.runtime/tabs-chrome-1/`
and `.runtime/tabs-finder-2/`.

To repeat the current browser measurement, use an empty output directory.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_webui_integration.py \
  --fixed-fixture --browser chrome --browser-scope physical-tabs \
  --output .runtime/space-tabs-repeat
```

### Progressive loading of Properties

The first change removed the inheritance checks on empty slots. On a new Site,
PostgreSQL still checked two box indexes for each of 76,800 slots. All 153,600
checks occurred inside one SQL statement. The revised statement counts the slots
in scope. It uses current box positions, assigned box positions and effective
aggregation homes to count distinct slots in use.

The two plans used separate copies of the large test hierarchy immediately
after generation. No manual database analysis ran before either measurement.
With no boxes, each index check ran 76,800 times in the first plan. The second
plan read the empty box table once for each type of position. The execution
time in the two plans fell from 151.75 to 19.22 ms. These are individual
database measurements. See `.runtime/properties-first-baseline.json` and
`.runtime/properties-first-plan1.json`.

The separate API test used the populated Spaces fixture described above.
It checked the two responses against the combined response. It also checked
denied access to each part. Other tests ran on the same Mac. No request
exceeded three seconds. The last two rows are subsets of the first.

| Request | Samples | Median (ms) | p95 (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| All Spaces checks | 829 | 7.21 | 84.46 | 1,022.75 |
| Site properties | 3 | 5.49 | 6.05 | 6.05 |
| Site capacity | 3 | 27.57 | 29.42 | 29.42 |

See `.runtime/properties-first-pages1/space-tree.json` for the plans and all
samples. The runner recorded database removal in `cleanup.json`.

In [Chrome](../tools/webui_browser_spaces.py), the test held the capacity request
open in English and Arabic. The fields, action controls and five placeholders
appeared before the test released the response. The field positions and column
positions stayed the same when the values appeared. See the screenshots in
`.runtime/properties-first-chrome2/`. All 45 API tests and 125 WebUI tests
passed. The tests include a slot with two claims, a change of tab during a read,
a failed capacity request, and a loss of access.

The [timing test](../tools/webui_space_tab_timings.py) used the same local
Chrome version, hierarchy sizes and click order as the first comparison.
The two requests start in parallel. Each opening of Properties uses one more
request. The test checks that no request occurs twice. The click starts both
clocks. The first stops when the actions and populated fields appear. The
second also requires the correct slot count. Each clock includes the next
animation frame. See the [click records](verification/space-detail-tabs-2026-12-16.json).

The previous run had three clicks per tab at each location. The next two runs
had six clicks per tab at each location in total. No other test suite ran
during the timed clicks. Each of the two runs used a separate database and
removed it. Each time is in milliseconds. The 95th percentile equals the
maximum for each group of six clicks.

| Properties | Previous median | Fields median | Fields p95 and max | Including counts median | Including counts p95 and max |
| --- | ---: | ---: | ---: | ---: | ---: |
| Large Site | 215 | 53.5 | 62 | 89 | 100 |
| Room | 100 | 47 | 73 | 88 | 116 |
| Small Site | 53 | 49.5 | 93 | 65 | 93 |

The median time to show the fields fell at all three locations. On the small
Site the median time to show all counts increased by 12 ms. The large Site
field medians were 55 and 52 ms in the two runs. Its medians including counts
were 95 and 81 ms.

The 54 clicks included 18 clicks each for Holdings and Event history. For
Holdings, the median was 58 ms and the 95th percentile and maximum were 160 ms.
For Event history, the median was 59.5 ms. One room history request took
886.11 ms. That click took 966 ms, the 95th percentile and maximum. These
tabs used the same requests as before. Across all 54 clicks the median time
to show all content was 62.5 ms, the 95th percentile was 116 ms and the
maximum was 966 ms. No click exceeded three seconds.

## Picklist preview performance

See the [revision 1.47 transfer checks and timings](verification/physical-picklist-framing-2026-12-26.md).
Check the API log for communication and document processing warnings.
A completed transfer must not cause a warning when the client closes
its connection. Check the PDF and the response time separately.

Compare the [revision 1.46 results](verification/physical-picklist-processing-2026-12-26.md)
and the [revision 1.45 results](verification/physical-picklist-speed-2026-12-26.md)
with the earlier reports. See the [revision 1.44 measurements](verification/physical-picklist-preview-2026-12-25.md)
for the browser, API and conversion times. Use the print check for the
PDF. The large space test measures picklist searches and pages separately.

Run this check with LibreOffice, Chrome and the browser test environment.
Stop other test suites on the host first. Use a new output folder.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_webui_integration.py \
  --browser chrome --browser-scope picklist-performance
```

The [benchmark](../tools/picklist_performance.py) creates a disposable
database. It uses the API service conversion pool. It copies the default
Word template to the test folder and makes a custom copy with an extra line.
It does not change the installed template. Chrome selects 1, 2, 10, 50 and
100 items in a request for 100 items. Each selection uses both layouts in
English and Arabic. The test reverses the layout order in Arabic. It checks
the last page for 100 items and the selected count after each preview.
It also checks **Back** while the server holds a response. Exclude this
deliberate delay from the samples. The runner then uses two and four staff
sessions for each selection size. It runs each group twice. For 50 and
100 items it also replaces one picklist with an ordinary document preview.
Measure these API calls separately from the browser samples. Keep the two
workloads separate. Set `PICKLIST_WORKERS` and `LIBREOFFICE_WORKERS` for
each run in the command environment only. Test each combination of two
and four processes. Keep the default of two for each pool.

Read `picklist-results.json` in the output folder. All times are in
milliseconds. The browser clock starts at **Print picklist**. It stops
after the first canvas appears and the output controls are available.
The render time includes PDF decoding and the first canvas. The conversion
time includes `queue` and `export`. The fill time includes `barcode_prepare`.
The separate `barcode_pdf` time includes image insertion and value checks.
The `fill` and `barcode_pdf` times include the wait for a Python process.
Read `prepare_queue` and `finish_queue` for these waits. Check the process
identifiers in `stages.jsonl` against the configured count.
The API time includes both database checks. Do not add these parts to the
total. See `missed_browser_goals` for the size limits in the
[specification](../specs/physical-records-and-space-management.md#printed-picklist-and-date-changes-before-dispatch).
Record every result above three seconds as a failure. The runner reads
each barcode in print order after the measurements. Check `barcode-check.json`
and the database removal flag in `lifecycle.json`.
Keep the per-call timings, browser version, worker count, host load,
PDFs and database cleanup record. Compare only equivalent runs.

For a separate Linux check, install the API dependencies, Writer, its
Python script provider, PyUNO and the bundled font. Use a clean copy of the standard template.
Set the CPU and memory limits for the container. Record the limits and
the versions. Repeat the following command for each worker combination.

```sh
PICKLIST_WORKERS=2 LIBREOFFICE_WORKERS=2 PYTHONPATH=. \
  backend/services/api/.venv/bin/python tools/check_picklist_processing.py \
  --items 100 --rounds 3 > renderer-22.json
```

This [check](../tools/check_picklist_processing.py) uses synthetic bilingual
data. It does not open a database. It measures one, two and four concurrent
calls to the renderer. It verifies the A4 pages, staff identity and all
barcodes after each group finishes. Keep the JSON even if a sample exceeds
three seconds. Do not use this time as a browser or full API measurement.

### Verify the shared Office workers

Use the [deployment instructions](deployment.md#libreoffice-conversion-pool).
Check the readiness method for each slot. Use an isolated test copy with
only the standard picklist. On macOS and Linux, run the
[stability check](../tools/check_office_stability.py) with no database.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_office_stability.py --seconds 900
```

The test stops only processes that it starts. It checks crashes during
picklist and viewer exports, an idle exit, a timeout and a caller disconnect. Then two clients
share one Office process. One requests picklists with 1 to 100 items.
The other converts DOCX, CSV, HTML, text and RTF files. Check the worker
identifier, memory samples, document contents, barcodes and profile removal.
Keep this test separate from the browser measurements.

For PDF.js, [prepare the three fixtures](verification/warm-office-pool.md#reproduce).
Supply a 200-page DOCX. To check simultaneous exports on either host,
add `--office-fixtures .runtime/office-fixtures` to the stability command.
The test uses three Office processes. It checks three batches of DOCX,
XLSX, PPTX and a 100-item picklist against individual conversions.
It then simulates a missing provider and checks the command converter
against the same three control documents. This test calls the converters
directly. It does not start a browser.

Start each Chrome trial with a new output path.
Use two workers for the default trial and three for the parallel trial.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_webui_integration.py \
  --browser chrome --browser-scope office-pool --office-service \
  --office-fixtures .runtime/office-fixtures --office-workers 2
```

The `--office-service` option checks the application pool. Check for
`pyuno` on DOCX, XLSX and PPTX. Use the same check on
macOS and Linux. The historical test without either option uses a separate
converter. See the [earlier verification record](verification/physical-picklist-embedded-2026-12-26.md).

For a paired trial, replace `--office-service` with `--office-compare`.
This trial alternates the command and embedded methods on the same
Office workers for all three file types. Keep the
warm-up and the six measured rounds separate. Each concurrent session
uses a different test account and opens a different file. Compare the
first and last page pixels, page count and all-page text and geometry.
Check the first page times in `browser-results.json`. Check
`office-jobs.jsonl` for the method, queue and export times. Verify profile,
rendition and database removal. Use a new CSV path for each report.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python \
  tools/office_preview_benchmark/report_bindings.py results.csv RUN_DIRECTORY ...
PYTHONPATH=. backend/services/api/.venv/bin/python \
  tools/office_preview_benchmark/profile_impress.py .runtime/office-fixtures/benchmark.pptx
```

Give the report tool only the paired trials. Run the separate Impress
test with the synthetic 60-slide presentation. It times import, PDF export
and close. It also tests a copy without tables. Never use that copy for
the viewer comparison. See the [results](verification/office-preview-deployment-2026-12-27.md).

### Compare Java UNO and embedded PyUNO

Use the [comparison tool](../tools/check_picklist_bindings.py) on an idle
host. The test requires the Java helper and the LibreOffice Python script
provider. On Debian, install `python3-uno` and
`libreoffice-script-provider-python` from the same distribution as Writer.
On macOS, set `LIBREOFFICE_BINARY` to the `soffice` executable in the app.
The test uses a new private profile. It makes no change to the installed
application or to the user's profile.

```sh
PICKLIST_WORKERS=2 LIBREOFFICE_WORKERS=2 PYTHONPATH=. \
  backend/services/api/.venv/bin/python tools/check_picklist_bindings.py \
  --rounds 2 > bindings-22.jsonl
PICKLIST_WORKERS=4 LIBREOFFICE_WORKERS=4 PYTHONPATH=. \
  backend/services/api/.venv/bin/python tools/check_picklist_bindings.py \
  --sizes 50 100 --rounds 2 > bindings-44.jsonl
PICKLIST_WORKERS=2 LIBREOFFICE_WORKERS=2 PYTHONPATH=. \
  backend/services/api/.venv/bin/python tools/check_picklist_bindings.py \
  --alternate --sizes 100 --rounds 6 > bindings-alternate.jsonl
```

The first two commands each start two pairs of Office pools. The test
uses Java, PyUNO, PyUNO and Java in that order. It reverses the order
of the selection sizes for the second pair.
Read `ready` for the pool startup time, including the first test export.
The last command keeps both Office pools ready. Only one pool receives
work at a time. The first method changes after each round. Keep this
separate check out of the startup measurements.

Read `queue`, `export` and `total` for each request. All times
are in milliseconds. Keep the operating systems, worker counts, item
counts and client counts separate. Check that all slots became ready.
The Java trial simulates a missing Python provider. Check for `persistent`
in that trial and `pyuno` in the embedded trial. Reject an unexpected
method, a retry or an invalid PDF. Keep each
time above three seconds as a failure. See the
[binding comparison](verification/physical-picklist-bindings-2026-12-26.md).

## Notification worker checks

Run the [worker tests](../backend/services/api/tests/test_physical_notice_worker.py)
with the [delivery](../backend/services/api/tests/test_physical_notice_batches.py)
and [conflict](../backend/services/api/tests/test_physical_request_conflicts.py)
tests on a separate PostgreSQL 18 server. Use a new output directory for
each run. The test runner creates and removes a disposable database.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/isolated_postgres.py \
  .runtime/notice-check/postgres.log tools/run_disposable_acl_tests.py \
  backend/services/api/tests/test_physical_notice_events.py \
  backend/services/api/tests/test_physical_notice_worker.py \
  backend/services/api/tests/test_physical_notice_batches.py \
  backend/services/api/tests/test_physical_request_conflicts.py -s
```

Check capture for all 28 types. Test grants after capture, access loss,
a locked item, a rollback during preparation, and a worker restart.
Verify the groups and links after an upgrade with pending and sent items.
Check four separate sessions, three rounds of simultaneous submissions
and two Site managers. Count first attempts and user retries separately.
Check each message and each item reference. The separate queue stress
test uses 111 recipients to produce 99,900 pending references. Keep
the plans and times before and after the statistics update. Check the
worker time limits and the recovery of interrupted deliveries. See the
[verification record](verification/physical-notice-worker-2026-12-28.md).

## Notification audience checks

For revision 1.56, run the [three notification profiles](../specs/physical-records-and-space-management.md#notification-test-profiles)
after the browser checks. Do not run another performance test at the
same time. Use the current API and schema. Keep both earlier reference runs.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/physical_notice_performance.py
```

The runner uses a private PostgreSQL server and a new disposable database.
It writes the results under `.runtime/physical-notices/`. Use `--output`
to specify a new directory. Use `--profile representative`,
`--profile large_repository` or `--profile extreme_stress` to repeat one
profile. Only a complete run covers all three profiles. The CI job
uses `--isolated-service` with its own PostgreSQL service.

Each of three rounds tests 1, 3, 5, 10, 15, 20 and 111 recipients.
Each trial starts with a new request for 100 items. A single client
uses the requester and worker accounts in sequence. The test confirms
delivery, acknowledges receipt and starts the return. It processes the
earlier notices before it adds the staff for the receipt test.

Check the following values for each recipient count in `summary.json`.

1. Check the recipient and item counts. The requester and other eligible
   staff each receive one message. The worker who receives the items
   does not get a routine reference or a message. Check one event and
   100 item entries before preparation. Check one group per recipient.
2. Check selection, **Receive return** and opening the requester's
   message. Each call has a three-second target. Check
   every entry in `over_target`. The test repeats the receipt command
   outside the measurement and checks that no additional message exists.
3. Check the item membership and detail queries, database CPU time,
   available memory and swap activity for selection. The large space
   test also saves the selection plans. The receipt measurement includes
   the request, event capture, commit and response. The test subtracts
   capture time from the command time to show the other work.
   Check worker preparation and delivery separately. Each cycle processes
   up to 50 preparation batches and 50 delivery groups. The test starts
   the next cycle immediately.
   The total excludes polling delays. This is a throughput measurement.
   Keep the worker limits for each statement and transaction. Report
   the total separately from the interactive calls.
4. Check the three samples, median, p95 and maximum for each operation
   at each recipient count. Check the host load, `tests.log`, failures
   and database removal. Keep the [verification record](verification/physical-notice-profiles-2026-12-28.md)
   and the separate queue test with 99,900 pending references. Compare
   with the [event results](verification/physical-notice-events-2026-12-28.md).

## Review movement by box

For revision 1.64, upgrade a database at 170 with
[migration 171](../database/migrations/171_physical_move_orders.sql).
For a new database, use the complete schema. Deploy the API, WebUI, move
illustrations and [trip template](../templates/physical-moves/README.md)
together. Restart the services. Synchronize the message definitions. Fill
only missing Arabic drafts. Keep published translations and review the drafts.

Check **Settings → Physical space management**. The initial interval is
48 elapsed hours. Check **Move orders** next to **Sites** and **Boxes**.
For revision 1.65, deploy the API, WebUI, SVG file and catalogue together.
An existing installation with migration 171 needs no additional migration
for this revision. Synchronize definitions and add only missing Arabic drafts.
Use the [workspace verification record](verification/physical-move-ui-2026-12-31.md).
Check both counts after a worker loses access. Open **New move order**.
Verify that **Filters** exposes space type and security level. Opening or
closing the panel must not request space results. Close the A4 preview
without issuing a copy and check that the revision and version are unchanged.
Release does not move a box. Verify pickup and placement separately in a
disposable database. See [the verification record](verification/physical-move-orders-2026-12-30.md).
Run the `physical-orders` browser check in English and Arabic. In each
language, a second order takes the reviewed slot before release. Expect
one HTTP 409 response. Check the affected box, the slot and the other
order number. Withdraw the hold. Review the same plan again. Confirm pickup
and placement and check the final addresses.

If you must stop the service, retain the orders, their holds and the printed
revisions. Reconcile open work before any rollback to software without holds.

For revision 1.63, deploy the WebUI with the English and Arabic
catalogues. Restart the WebUI. The API and schema do not change.
Synchronize the catalogue and use the missing-only seed for the
18 new Arabic drafts. Review the drafts before publication.

Run the [area browser procedure](#group-placement-in-an-area) below.
In both languages, check the two placement methods and inspect the
exact addresses. For 20 boxes, check the four pages, 40 Slot changes,
the contents of the first box and the last box on page 4. Check that
the review sends one preview request. Confirm once and check all
20 saved boxes. Compare the desktop view with the narrow view.

See the [checks for revision 1.63](verification/group-review-by-box-2026-12-30.md).

## Group placement and branch checks

See the [31 December placement report](verification/physical-placement-2026-12-31.md).
Synchronize the English catalogue and load missing Arabic drafts. Keep
published translations. No schema migration is necessary.

Run the [branch tests](../backend/services/api/tests/test_physical_branches.py)
with the disposable ACL test runner. Use the fixed browser fixture and
the `physical-orders` scope. Check the range, the slot picker and the
branch allocation in English and Arabic. Compare one box with five.
Repeat with a competing release. Verify that a failed plan changes no
location and takes no partial hold.

Run the [placement benchmark](../backend/services/api/tests/benchmark_placement.py)
on a private instance from the project root. The runner creates and drops
a disposable database. Keep the timing file and the separate execution plans.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/isolated_postgres.py \
  --work-mem-mb 16 .runtime/placement-postgres.log tools/run_disposable_acl_tests.py \
  backend/services/api/tests/benchmark_placement.py -s
```

The no-fit case injects a security requirement above all fixture levels.
Report it separately from ordinary requests. Run the standard large-space
check separately. Do not run other suites during browser timing.

## Group placement in an area

For revision 1.62, deploy the API and WebUI together. Restart both services.
No new migration is necessary after 170. Synchronize the catalogue and
use the missing-only seed for the ten new Arabic drafts. Review the drafts
before publication.

Run the [group placement cases](../tools/webui_browser_area_matrix.py)
and the [Bay dialog cases](../tools/webui_browser_area.py) together.
Use a private server and a new disposable database for each run.

```sh
out=".runtime/area/placement-$(date +%Y%m%d-%H%M%S)"
mkdir -p .runtime/area
PYTHONPATH=. backend/services/api/.venv/bin/python tools/isolated_postgres.py \
  "$out-pg.log" tools/run_webui_integration.py --fixed-fixture \
  --browser chrome --browser-scope physical-area --output "$out"
```

Check both languages. Select each area while its children are visible.
Test both methods for equal levels. Test the available method between
levels. Include a Row split across Shelves, individual destinations and
a Site where the Shelf is the final level. Compare the review with each
saved box. Check that the assigned locations and other boxes stay in place.
Also run the [draft checks](../frontend/webui/tests/test_bulk_space_views.py)
for each pair of levels. A test that selects only the last level cannot
detect a disabled area.
See the [verification record](verification/group-area-placement-2026-12-29.md).

## Space performance check after each change

For revision 1.61, apply [migration 170](../database/migrations/170_physical_claim_children.sql)
after 169 on existing installations. Use the canonical schema for new
installations. Deploy and restart the API and WebUI. Synchronize the
catalogue and add the missing Arabic draft for `spaces.ui.bulk_timeout`.
Review the draft before publication.

Compare the source and destination queries on the large Site with only
the Site and the security level set. Include the slot filter in a separate
test. Check the actual plan for repeated tree scans. Force a timeout in
a disposable database. Check retry, cancellation and navigation in the
same tab. Check the parent index in the populated inventory plan.
See the [revision 1.61 checks](physical-space-implementation.md#revision-161).

For revision 1.60, deploy the API, WebUI and scheme illustrations together.
Synchronize the catalogue. Add the 49 Arabic drafts with the missing-only
seed. Keep the translation history of the three retired keys. Review the
new drafts before publication. No database migration is necessary.
Run the placement journey and the [SPM-05 checks](physical-space-implementation.md#revision-160).
Check the **Group** measurements for sources, destinations, security
levels, waiting boxes, location branches, classification roots and child
aggregations. **Group roots** checks the top-level aggregations in a
selected classification.
Compare only equivalent profiles. See the
[verification record](verification/bulk-selectors-2026-12-29.md).

For revision 1.59, deploy the WebUI and synchronize the catalogue. Use
the missing-only seed for the 29 Arabic drafts. Review them before publication.
No database migration is necessary. Run the physical placement browser
journey before the performance check. Check **Immediate boxes** and
**Immediate aggregations** on the populated shelf. Check **Bulk space search**,
**Bulk space address**, **Bulk space empty**, **Bulk Site** and **Bulk browse**
with the permitted and denied identities. Compare only unchanged groups
with the earlier baseline. See the [revision 1.59 checks and timings](verification/assignment-contents-2026-12-29.md).

Keep the 40-box case with 56 members in one box. Measure the box lookup,
membership, movement permissions, storage requirements and placement.
Check the statement counts and database CPU time in `space-tree.json`.
Compare `reader-box-work.json` with the actual plans. Check for repeated
permission work and large temporary writes. Use the separate
[competing read test](search-performance.md#competing-database-reads)
to measure host contention. Keep the original release comparison.
See the [verification record](verification/bounded-reads-2026-12-28.md).

For revision 1.57, deploy the API. The schema and catalogue stay the same.
Run the regular comparison, the [advance booking check](#advance-booking-performance)
and the [search check](search-performance.md). Keep the original combined
group result for comparison. Use `request_pages` in `summary.json` to compare
the first, later and partial pages separately. The 56-item request has
five-item and ten-item interface pages and a 50-item API stress profile.
Each group shows the complete response time and the times for selection
and details. Do not add the separate medians.
See the [revision 1.57 measurements and timing failures](verification/request-read-performance-2026-12-28.md).

For a change to packing, also run the [controlled packing checks](search-performance.md#controlled-search-and-packing-checks).
Keep the four-item preview and save in the normal comparison. Record
each step of both operations. Compare the additional batch sizes and
concurrent users separately. Do not replace the release baseline.
See the [revision 1.52 results](verification/search-and-packing-2026-12-27.md).

For revision 1.51, follow the [upgrade steps](deployment.md#physical-request-notification-groups).
Check the 28 types, a partial return, a locked item and a repeated alarm.
Run the [request tests](../backend/services/api/tests/test_physical_notice_batches.py)
and the English and Arabic Inbox journey. See the
[verification record](verification/physical-notice-groups-2026-12-27.md).

For revision 1.50, deploy the API. No database migration or catalogue
update is necessary. Run the usual comparison and the separate
[advance booking check](#advance-booking-performance). See the
[verification record](verification/physical-request-pages-2026-12-27.md).

The [delivery location checks](verification/physical-delivery-location-2026-12-24.md)
cover the optional destination at dispatch and the correction at handover.
Deploy the WebUI and synchronize the catalogue. Review the four new Arabic
drafts. Revision 1.40 uses the existing API and needs no database migration.
Check one delivery with a scanner and one without a scanner.

The [delivery checks](verification/physical-delivery-verification-2026-12-24.md)
cover manual verification, badge scans and the complete 100-item selection.
Deploy the API and WebUI together. This revision needs no database
migration. Synchronize the catalogue and review the two new Arabic drafts.
Check the retired draft and keep its database history. Measure the
summary, all pages, sorting, searches and denied access.

The [date proposal checks](verification/physical-date-proposals-2026-12-24.md)
cover migration 165 after 164. Check the delivery window at submission,
worker and reviewer access, requester acceptance, new approval and the
history. Check the next action in English and Arabic. Keep the original
performance baseline for comparison.

The [self-approval checks](verification/physical-self-approval-2026-12-23.md)
cover request and loan extension approval. Apply migration 163 after 162.
Install the matching API and WebUI. Synchronize the catalogue and review
the two new Arabic drafts. Check the notice, the role restriction and the
history for each item. After migration 164, verify that a new deadline is
required for an extension request and a note is optional. Test the
[movement reasons](../specs/physical-records-and-space-management.md#movement-reasons)
with the same API and WebUI release.

The [advance approval checks](verification/physical-advance-booking-2026-12-23.md)
cover accepted dates, conflicting bookings, earlier request access and
the wait for reshelving. Apply migration 162 after 161. Deploy the matching
API and WebUI. Synchronize the catalogue. Review the seven Arabic drafts.
Measure all 20 pages of a 100-item request and check denied access.

The [request explanation checks](verification/physical-request-explanations-2026-12-23.md)
cover the 28 rules, custody and history. Apply migration 161 after 160.
Deploy the matching API and WebUI. Synchronize the catalogue and add
missing Arabic drafts. Review the 13 new drafts before publication.
Check that routine confirmation works with no explanation. Check that
a worker cannot submit a failed delivery without a cause and next action.

The [receipt and reshelving checks](verification/physical-receipt-reshelving-2026-12-22.md)
cover separate confirmations, partial batches and different homes.
Deploy the API and WebUI together. Synchronize the catalogue. Review
the 37 new Arabic drafts. This change needs no migration or new privilege.
Remove any storage location or box ID from receipt commands. A client
can send an optional staging note. Keep location and box IDs for reshelving.

The [return and rejection checks](verification/physical-return-decisions-2026-12-22.md)
cover both directions of transit, a previous return request, a pending
extension and the two deadline views. Apply migration 160 after 159.
Deploy the API and WebUI together. Synchronize the catalogue. Review
the 14 new Arabic drafts before publication.

The [extension checks](verification/physical-extension-approval-2026-12-22.md)
cover one, two and 100 items. Deploy the API and WebUI together. Synchronize
the catalogue. Review the 44 Arabic drafts before publication. This change
needs no database migration or additional privilege.

The [delivery window checks](verification/physical-delivery-window-2026-12-22.md)
cover the time limits in Request details and separate dispatches.
Deploy the API and WebUI together. Synchronize the catalogue and review
the 12 new Arabic drafts. This change needs no migration or new privilege.

The [picklist checks](verification/physical-picklist-2026-12-22.md) cover
migration 159, the Word layout, bilingual printing and changes to delivery
dates. Check the 50-item picklist in the populated fixture. Check each
five-item page, the last number, a number with no match and denied access.
Keep the original reference for all existing operations.

The [grouped request checks](verification/physical-request-groups-2026-12-21.md)
cover SPM-09 through SPM-13. Verify migration 158 after migration 157.
Deploy both services together. Synchronize the catalogue for the target
database. Review the 46 new Arabic drafts. Check the two queues, request
items, history and common approvers with the populated API fixture. Use
the original performance reference for operations that have earlier samples.

The [installation checks](verification/physical-request-installation-2026-12-21.md)
cover SPM-10, MSG-018 and MSG-019. Check registration with Python and SQL.
Verify the administrator options, rollback and repeat deployment.
See the [checks for all categories](verification/notification-categories-2026-12-21.md).

The [referral and decision checks](verification/physical-request-referral-2026-12-21.md)
cover SPM-09, SPM-10, SPM-11 and SPM-13. Check the eligible people, decision
authority, item link and loss of access. Verify migrations 156 and 157.
Deploy the matching API and WebUI. Synchronize the catalogue on the target
database. Review the 53 new Arabic drafts. Follow the [notification setup
procedure](../database/seeds/README.md#notification-installation)
for both new installations and upgrades.

The [physical request return date checks](verification/physical-request-return-dates-2026-12-21.md)
cover both queues, the details calendar and the date sort. Deploy the API and
WebUI together. Restart both services to load the changes. Synchronize the
catalogue for the target database. Review the 19 new Arabic drafts before
publication. No schema migration or permission change is necessary.

The [placement review checks](verification/placement-review-2026-12-20.md)
cover the home comparison and the visibility of the confirmation control.
Restart the WebUI to load the change. Use the standard catalogue update
for the two new labels. No schema or API change is necessary.

The [batch packing record](verification/batch-packing-2026-12-20.md)
covers the four-item selector pages, scans, batch review, save and the
order of the updated holdings. Deploy the API and WebUI together. Use the
existing movement permissions. This update needs no database migration.

The [scanner verification record](verification/physical-scanner-2026-12-17.md)
links the movement and inventory checks to the large Site measurements.
The [worker badge record](verification/worker-badges-2026-12-17.md) includes
the badge history pages on the populated API fixture. Deploy the API and
WebUI together. Keep the existing worker identifiers. Badge administration
requires no database migration or new grants.

Run this command from the repository root after each change to space management.
Use the API, WebUI, and Chrome test environments from the browser checks.
Keep other test suites idle during the browser measurements.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_space_performance.py
```

The [runner](../tools/check_space_performance.py) makes a new directory under
`.runtime/space-performance/`. The [private server](../tools/isolated_postgres.py)
requires PostgreSQL 18 tools on the path or in the directory from
`pg_config --bindir`. It accepts local socket connections only. It stops
after the three disposable database runs. Use `--isolated-service` only
when the CI job supplies a separate PostgreSQL service. A separate
database on a shared server still uses the same predicate lock memory.
Check the `predicate_locks` samples in `api/waits-and-host-io.jsonl`.
Check the three cleanup records in `summary.json`. Keep the report
and the data in its directory. Do not change a baseline to clear a failure.

1. The API check uses 105 Sites, 100 rooms per Site, 51,003 aggregations,
   and 153,009 records. It checks authorization, counts, order and complete
   paging. It includes 105 shelves and 49 slots in two different branches.
   The grid requests 24 children per page. The Holdings check reads five rows
   per page for 52 boxes, 56 aggregations and 105 boxes that await placement.
   It also checks 50 members per page, location details and denied access.
   Check all 56 submitted items in **My requests** and **Staff queue**.
   In the staff request details, verify 12 pages of five items and six
   pages of ten items. Request the review selection with the first page
   only. Check the IDs, order, counts and denial of access. Keep the
   separate 50-item page check for comparison.
   Sort by **Return date**. Use pages of 25 items. Check the order for equal
   return dates, the proposal, the absence of a deadline and denied access.
   The Boxes tab requests five rows per page. Check all 53 pages of 263 boxes
   for each order. Verify references, locations, capacity, totals and denied
   access. Keep the separate 50-row directory and prefix checks for comparison.
   The location dialogs request four boxes or six intermediate spaces per page.
   The child aggregation selector requests four items per page. Check all
   14 pages for 55 children, an empty result and denied access. Verify the
   count, order and last page. Keep the separate 25-item measurements for
   comparison with earlier runs.
   For moves between boxes that await placement, verify all 25 pages for
   100 eligible children. Include boxes with and without a Site. Check
   the source box code, order, total, empty results and denied access.
   Exclude inherited children and children already in the destination box.
   See the [child selection checks](verification/unplaced-children-2026-12-19.md).
   Check the partial box code, reference, address, scan, boxes without a home,
   intermediate levels, and empty results. Test each case with and without access.
   See the [manual placement checks](verification/manual-placement-2026-12-17.md).
   The six-box preview moves six empty boxes to six different shelves and rolls
   back the changes. The test adds 56 packed aggregations and 100 children to
   the initial data. It updates PostgreSQL statistics for the placement tables
   before it times the preview. It also checks the six empty shelves before and
   after this update. In `api/space-tree.json`, see `empty shelf validation`
   under `expected_results`. Check that neither table has a sequential scan
   or a fetched row during these load checks. The test needs PostgreSQL
   statistics collection (`track_counts`) on the test server.
   See the [migration 154 checks](verification/space-load-2026-12-17.md) for the
   comparison with the previous function.
   The API report keeps the queries, expected IDs, measurements and database
   plans. The environment report includes the PostgreSQL version and JIT
   availability. Use the [placement verification record](verification/space-three-2026-12-18.md)
   to compare the three operations.

   The runner updates PostgreSQL statistics after it loads the spaces and
   boxes. It updates the scan item statistics after it loads the inventory.
   It repeats the necessary updates after it adds the 100 children.
   These steps apply only to the disposable database.

   The Hierarchy wizard and Site import also update the statistics for
   `public.spaces` in the application. Each operation runs
   `ANALYZE (SKIP_LOCKED)` once if it adds 1,000 or more spaces.
   The database role needs permission to analyze the table. If another
   maintenance operation holds the table lock, PostgreSQL can skip this
   update. Keep automatic analysis enabled. Check `last_analyze`,
   `last_autoanalyze` and `n_mod_since_analyze` in `pg_stat_user_tables`
   if Finder becomes slow after a large load.

   Check `phases` in `summary.json` for the first request and the subsequent
   requests. The full group includes the first request. The selector requests
   all five pages of 25 shelves with the same Site code, space type and
   address filter. Each inventory uses a new session for the same room.
   Check the 108 expected items and the first page of 25 items. The preview
   includes 50 of the 100 affected children. Check the route setup time for
   the first preview separately from the time for the database calls.
   For each inventory, compare the snapshot and first page in
   `components_ms`. Use `statement_start` and `backend_pid` to find
   wait samples for each statement. On a local host, `database_cpu_ms`
   gives the CPU time of the database process when this value is available.
   See the [Finder and inventory comparison](verification/space-search-2026-12-18.md).

   Use the sample times to find the corresponding entries in
   `api/waits-and-host-io.jsonl` and `api/host-processes.jsonl`. The wait
   monitor can miss short waits. The `maintenance` entries show the manual
   and automatic updates to the table statistics. The runner collects plans
   after the timed calls. It uses the recorded parameters and the same user.
   It uses a new session ID for each copy of the inventory insert and rolls
   back the insert.
2. Two Chrome runs each create 78,524 spaces under the large Site. This
   includes 76,800 slots. Each run uses one English session. It opens
   Properties, Holdings and Event history three times on the Site, a room
   and a small control Site. The six clicks per tab and location measure
   selection, visible content, completion and the applicable API requests.
   The Properties test waits for the correct slot count before it records
   completion. It measures the time to usable fields separately.
3. The report gives the sample count, median, 95th percentile and maximum in
   milliseconds. Review each group. A median increase of at least 50 ms and
   at least 30 percent fails the comparison. This check limits false alarms
   from small variations in short requests. A single interactive sample above
   three seconds fails the check, regardless of the median. Keep each such
   sample. Report correctness failures separately from timing failures.

The approver selector checks all 110 contacts in pages of 25. A new
`--reference` run uses `analyzed-v3`. It removes the temporary grants
after the selector checks. Only the reader and one reviewer keep
the Site role. Check `post_selector_staff` in the report. The CI job
uses the same setup for the reference and the change.

For an `analyzed-v2` baseline the runner keeps the former load of 111
Site staff. It passes `--retain-test-approvers` to the API benchmark.
Do not use this historical load to estimate a normal audience. The
default comparison for `analyzed-v2` uses the
[unchanged API and browser measurements](verification/space-three-reference-2026-12-18.json).
Keep the [original compact grid reference](verification/space-compact-grid-2026-12-16.json)
and all earlier comparisons. The earlier test used different statistics
and only one inventory freeze. Do not compare those groups with the new groups.
To measure a different system, run the same command with `--reference` on
the unchanged version. After the change, use `--baseline PATH` with that
run's `summary.json`. Use the same
host, client versions, data sizes, and concurrency. The runner rejects an
incompatible reference. A reference run alone cannot verify a change.

The [workflow](../.github/workflows/space-performance.yml) measures the
reference and the change in sequence on the same runner. It uses the same
API test scripts and browser launcher for both revisions. It runs for
applicable pushes and pull requests. The reference uses the prior revision
for a push and the base revision for a pull request. A new branch uses the
default branch. The job retains both sets of results, including failed checks.

For the visual checks, run the separate `physical-grid` browser scope. It
checks the action panel, title, capacity bar, shelf grid, both slot pages,
and selection of the last slot. It checks an empty draft and a published Site
with one box. Verify that each level from Site to Slot has its own
illustration in English and Arabic. Check the campus in the preview and on
**Properties**. Check the Site and the slot on a narrow screen.
Run `physical-spaces` for the complete administration and placement workflow.

### Advance booking performance

Use the ordinary space comparison above for the release decision.
Keep the reference, the new results and each timing failure. Check the
advance booking pages and the other nine groups in the
[original report](verification/office-preview-deployment-2026-12-27.md#physical-space-performance).
The ordinary run leaves statistics maintenance to PostgreSQL.

For a change to request access or paging, also run the following diagnostic
on a local test host. Use a new output directory for each run.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/isolated_postgres.py \
  .runtime/space-performance/advance-server.log tools/check_search_performance.py \
  --space-tree-only --advance-booking-workers 8 --repeats 3 \
  --output .runtime/space-performance/advance-check
```

The [diagnostic](../tools/advance_booking_performance.py) uses a separate
disposable database. It measures a new request for 100 items in return
transit on an earlier loan. It updates the table statistics before insertion.
A test connection then prevents automatic analysis of that table until
the first two measurements finish. This lock permits reads and inserts.
The application does not take this lock.

The diagnostic also opens the non-receipt selection for a separate loan
of 100 items. Check all references and versions and the first five details.
Inspect the membership and detail plans in `space-tree.json`. The earlier
loan lookup must do no work. Compare the table estimates before and after
analysis. For each condition, the connection samples in the expected results
measure the two statements on a new connection and then on that same
connection. These samples exclude connection setup. Keep them separate from
the API response times. The eight background readers apply to the loaded
advance booking tests only.

1. Read the request with the old statistics. Read all 20 pages three times.
   Request the full review selection only on the first page.
2. Repeat with concurrent database work. The option accepts one to eight
   readers. Each reader uses a separate read-only connection and the same
   staff identity. Each repeats the second page access query and checks
   the total and IDs. This measures database contention with one API client.
3. Update the statistics for `physical_request_lines`. Repeat both checks.
   Keep all four sets of measurements separate from the ordinary comparison.
4. Inspect `advance-booking.json` for first and later page times, access
   query times, estimates, background reads and grant scans. Inspect the
   full samples and plans in `space-tree.json`. Plan collection follows
   the timed calls. Check pages 1, 2 and 20 for repeated full grant scans.
   Check the CPU times where available, host load, database waits and JIT
   availability. Verify removal in `cleanup.json`.

Keep the three-second limit for each page in all four checks. Verify
all item IDs, earlier loan links, order, counts, availability and denied
access. Do not use the diagnostic as a reference for the browser test.

### Compact grid measurements on 16 December 2026

The [local report](verification/space-compact-grid-2026-12-16.json) includes
all 54 tab clicks. Compare the large Site with the two progressive runs in
the [previous report](verification/space-detail-tabs-2026-12-16.json).
All times are in milliseconds. Each Site row has six samples. With six
samples, the 95th percentile is the maximum.

| Large Site with 76,800 slots | Previous median | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Properties fields visible | 53.5 | 52.5 | 65 | 65 |
| Properties with capacity | 89 | 98.5 | 105 | 105 |
| Holdings | 90 | 104 | 144 | 144 |
| Event history | 60.5 | 56 | 96 | 96 |

One client ran on an 8-core Mac with macOS 15.6.1, Chrome 159 and
PostgreSQL 18.4. PostgreSQL JIT was unavailable. No other test suite ran
during the tab measurements. For all 54 clicks, the median time to completion
was 66.5 ms. The 95th percentile was 114 ms. The maximum was 145 ms.

Other checks ran during the separate API test. Its 859 samples had a median
of 7.29 ms, a 95th percentile of 140.08 ms, and a maximum of 924.41 ms.
This run supplies the first reference for the new grid requests.
No sample exceeded three seconds. The runners removed all three databases.

### Holdings checks on 16 December 2026

The placement checks passed 16 browser scenarios in English and Arabic.
They include registration, review of waiting boxes, packing, bulk movement,
replacement and the links between aggregations and boxes. The separate API
and UI tests cover full boxes with visible, partly restricted and restricted
contents. They also cover boxes without a Site limit.

The first API run detected a paging error. A response for the waiting count
alone indicated that more pages were available. The regression test uses
seven waiting boxes and a page size of five. The corrected response contains
the count and no page link. The large test verifies this with 105 boxes.

The repeat run used one client on the same Mac as the compact grid reference.
All 1,063 API samples met the three-second target. The median was 8.24 ms.
The 95th percentile was 88.23 ms. The maximum was 739.91 ms.
The table gives the authorized Holdings measurements in milliseconds.

| Request | Samples | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Boxes by code | 33 | 26.36 | 32.57 | 35.66 |
| Boxes by current location | 33 | 26.81 | 32.03 | 32.75 |
| Aggregations by assigned location | 36 | 30.46 | 33.79 | 36.59 |
| Waiting boxes by visible contents | 63 | 3.85 | 9.20 | 13.52 |
| Box members | 6 | 43.80 | 77.02 | 77.02 |
| Empty group | 3 | 9.86 | 10.08 | 10.08 |
| Box and aggregation totals | 3 | 22.70 | 23.78 | 23.78 |
| Waiting box total | 3 | 3.77 | 6.79 | 6.79 |

The [Holdings report](verification/space-holdings-2026-12-16.json) contains
54 clicks in two Chrome runs with no other test suite on the host. Across
all tabs, the median time to completion was 75.5 ms. The 95th percentile
was 130 ms. The maximum was 181 ms. The browser Sites had no holdings.
The populated API tests above measure the list queries separately.
No comparison exceeded the regression threshold. The runner removed all
three disposable databases in each run.

| Holdings view | Clicks | Reference median (ms) | New median (ms) | 95th percentile and maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Site with 76,800 slots | 6 | 104 | 106.5 | 181 |
| Room with 19,200 slots | 6 | 47.5 | 64 | 70 |
| Small Site | 6 | 66.5 | 72.5 | 82 |

The separate general search test failed the three-second limit once.
The third initial Global Search request for 25 results for `common OR universal`
took 3,149.4 ms. The other two took 2,772.4 ms and 2,292.3 ms.
The median was 2,772.4 ms. The 95th percentile and maximum were 3,149.4 ms.
Across 1,566 search samples, the median was 127.5 ms and the 95th percentile
was 371.2 ms. The test used one client, 51,003 aggregations and 153,009 records.
Other checks ran on the same host. PostgreSQL JIT was unavailable.
The runner removed the database. The timings, expected results, plans and
cleanup record are in `.runtime/search-performance/holdings-ui-1216/`.

### Storage capacity illustrations on 16 December 2026

All 52 space editor interaction checks and 10 Chrome checks passed. The
`physical-grid` run checked the drawings for all seven levels below a Site in
English and Arabic. It included an empty draft, a published Site with one
occupied slot, the preview, Properties and the narrow layout. The runner removed
the test database.

The [performance report](verification/space-capacity-illustrations-2026-12-16.json)
compares the same host and data profile with the compact grid reference.
One client used Chrome 159 on an 8-core Mac with macOS 15.6.1 and PostgreSQL
18.4 without JIT. No other test suite ran during the measurements. Each row
for the large Site includes six samples. All times are in milliseconds.

| Site with 76,800 slots | Reference median | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Properties fields visible | 52.5 | 53.5 | 66 | 66 |
| Properties with capacity | 98.5 | 93 | 99 | 99 |
| Holdings | 104 | 105.5 | 114 | 114 |
| Event history | 56 | 69.5 | 95 | 95 |

Across 54 tab selections, the median time to completion was 66 ms. The 95th
percentile was 110 ms and the maximum was 115 ms. The separate API test with
105 Sites, 51,003 aggregations and 153,009 records returned 1,063 samples.
The median was 8.31 ms, the 95th percentile was 119.37 ms and the maximum
was 877.59 ms. No sample exceeded three seconds. No comparison reached the
regression threshold. The runners removed all three benchmark databases.

### Site campus on 16 December 2026

All 53 interaction checks passed. The first Chrome run tried to select the
Site while the tree loaded again after the language change. The test now
waits for the saved selection. All 10 checks passed on the next run.
The campus appeared in the preview and on **Properties** in English and
Arabic. The checks included a 375-pixel screen, an empty Site and a Site
with one occupied slot. Both runs removed their temporary databases.

The [first benchmark](verification/space-site-campus-2026-12-16.json) used
the compact grid reference. One client used Chrome 159 on an 8-core Mac
with macOS 15.6.1 and PostgreSQL 18.4 without JIT. No other test suite ran
during the measurements. The large Site had 78,524 spaces and 76,800 slots.
Each tab had six samples per location. The separate API test used 105 Sites,
51,003 aggregations and 153,009 records. All times are in milliseconds.

| First run | Samples | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 51.5 | 77 | 77 |
| Large Site, Properties with capacity | 6 | 93 | 102 | 102 |
| Large Site, Holdings | 6 | 94 | 101 | 101 |
| Large Site, Event history | 6 | 55.5 | 91 | 91 |
| All tab selections | 54 | 65.5 | 101 | 103 |
| All API requests | 1,063 | 8.20 | 104.86 | 921.29 |
| Six-box placement preview | 3 | 148.95 | 149.33 | 149.33 |

The first run failed one comparison. The median for the six-box placement
preview increased by 77.84 ms from the reference of 71.11 ms. The three
samples were 138.29, 149.33 and 148.95 ms. This API test runs separately
from the browser. It does not render the campus. No browser comparison
failed. No sample exceeded three seconds. The runner removed all three
benchmark databases.

The [repeat benchmark](verification/space-site-campus-repeat-2026-12-16.json)
used the same reference, host and data profile. The six-box preview took
74.43, 69.08 and 82.47 ms. The increase from the first run did not recur.
No comparison failed and no sample exceeded three seconds. The runner
removed all three temporary databases.

| Repeat run | Samples | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 51 | 67 | 67 |
| Large Site, Properties with capacity | 6 | 101 | 131 | 131 |
| Large Site, Holdings | 6 | 108 | 115 | 115 |
| Large Site, Event history | 6 | 69.5 | 105 | 105 |
| All tab selections | 54 | 67 | 115 | 131 |
| All API requests | 1,063 | 8.45 | 86.11 | 940.99 |
| Six-box placement preview | 3 | 74.43 | 82.47 | 82.47 |

### Hierarchy wizard action on 18 December 2026

The [interaction tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
checked four cases in English and Arabic. An administrator could open the wizard
on a Site with a Room level and no rooms. The action was absent without Site
administration rights, after creation of a child, and on a Site with no lower level.
Administrators could still select **Edit Site levels**.

The [Chrome checks](../tools/webui_browser_spaces.py) verified the preview and
**Properties** in both languages. The first run reached the 20-second browser
wait while the worker was still creating 78,524 spaces. The test now waits for
the worker with the [existing background check](../tools/webui_space_tab_timings.py).
It then checks the browser with the same 20-second wait. All ten checks passed
on the repeat run. The test recovered progress after navigation, confirmed the
processed count, and checked that the wizard action disappeared. Both runs
removed their disposable databases.

Chrome changed from 159.0.8154.59 to 159.0.8154.108. The runner rejected the
comparison with the original reference. The following measurements use the
new browser version on the same Mac. One client used PostgreSQL 18.4 without
JIT. No other test suite ran during the measurements.

The [reference run](verification/space-wizard-action-reference-2026-12-18.json)
used revision `23e4c5e8` with the same browser. We used the runner's comparison
function on the [first run](verification/space-wizard-action-2026-12-18.json)
with this reference. All 54 browser selections passed. Four API groups failed
the comparison. No request exceeded three seconds. The runner removed all
six disposable databases.

| Measurement after the change | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 56 | 70 | 70 |
| Large Site, Properties with capacity | 6 | 100 | 106 | 106 |
| Large Site, Holdings | 6 | 104 | 144 | 144 |
| Large Site, Event history | 6 | 70.5 | 123 | 123 |
| All tab selections | 54 | 70.5 | 113 | 144 |
| All space API requests | 1,819 | 10.94 | 80.23 | 840.96 |
| Six-box placement preview | 3 | 90.72 | 92.91 | 92.91 |

| API group | Samples per run | Reference median (ms) | First median (ms) | Increase (ms) |
| --- | ---: | ---: | ---: | ---: |
| Find boxes | 18 | 46.36 | 132.60 | 86.24 |
| Find a space or box with no match | 3 | 45.33 | 132.48 | 87.15 |
| Find rooms with the same name | 9 | 42.96 | 127.76 | 84.80 |
| Freeze the room inventory | 1 | 125.18 | 182.33 | 57.15 |

The API tests run separately from the WebUI. The API source hashes matched.
The three finder plans had the same operations and loop counts. These checks
did not establish the cause of the timing differences.

The [repeat run](verification/space-wizard-action-repeat-2026-12-18.json)
used the same reference and thresholds. The median one-minute system load
during API measurement was 7.7 for the reference, 10.3 for the first run,
and 39.9 for the repeat. The host has eight CPU cores. The higher load limits
the comparison. The runner flagged 17 API groups. Only the room inventory
freeze exceeded the comparison thresholds in both runs. The test measures
that action once per run. Keep both failed comparisons for investigation.

The repeat had no browser regression. No sample exceeded three seconds.
The runner removed all three disposable databases.

| Repeat measurement | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 63 | 67 | 67 |
| Large Site, Properties with capacity | 6 | 111 | 145 | 145 |
| Large Site, Holdings | 6 | 116.5 | 162 | 162 |
| Large Site, Event history | 6 | 90.5 | 152 | 152 |
| All tab selections | 54 | 75.5 | 159 | 968 |
| All space API requests | 1,819 | 18.68 | 126.80 | 2,000.59 |

| Flagged group on repeat | Samples | Reference median (ms) | Repeat median (ms) | Repeat p95 (ms) | Repeat maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| API/denied/physical requests loans due back | 3 | 53.43 | 177.56 | 181.39 | 181.39 |
| API/denied/physical requests staff | 3 | 55.17 | 154.64 | 155.74 | 155.74 |
| API/denied/physical requests staff filtered | 3 | 53.94 | 121.17 | 128.84 | 128.84 |
| API/reader/Site import review, 78,525 spaces | 6 | 967.06 | 1734.23 | 1895.10 | 1895.10 |
| API/reader/completed inventory | 15 | 65.95 | 195.25 | 289.42 | 289.42 |
| API/reader/freeze room inventory | 1 | 125.18 | 280.07 | 280.07 | 280.07 |
| API/reader/history | 15 | 67.83 | 121.48 | 199.92 | 199.92 |
| API/reader/inherited location preview | 3 | 82.79 | 173.15 | 909.60 | 909.60 |
| API/reader/physical requests absent receiving place | 3 | 103.55 | 191.58 | 212.15 | 212.15 |
| API/reader/physical requests picker eligible | 3 | 43.82 | 106.13 | 107.80 | 107.80 |
| API/reader/physical requests receiving places | 15 | 106.19 | 194.81 | 277.29 | 277.29 |
| API/reader/place browse | 15 | 60.46 | 115.03 | 185.55 | 185.55 |
| API/reader/place search | 15 | 64.10 | 133.08 | 168.12 | 168.12 |
| API/reader/recommend 40 boxes with 56 members | 3 | 394.56 | 646.47 | 694.04 | 694.04 |
| API/reader/scan inventory | 9 | 925.08 | 1875.59 | 2000.59 | 2000.59 |
| API/reader/six-box placement preview | 3 | 88.50 | 186.17 | 188.63 | 188.63 |
| API/reader/staged box | 3 | 12.25 | 153.63 | 207.78 | 207.78 |

### Box numbers in location metadata on 18 December 2026

All 45 API, policy and catalogue tests passed. All 134 WebUI and client
tests passed. Chrome completed 16 placement checks in English and Arabic.
The checks opened the current and assigned boxes with the keyboard. They
verified the direct values on the aggregation and the inherited values on
the record. The API tests verified separate access to the two boxes and
loss of access. The runners removed the disposable test databases.

The placement check opened box details eight times from metadata. Each link requested
the details and the first page of contents in parallel. These measurements
cover the API calls in the small placement test. They exclude rendering time.

| Placement check | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Read the source aggregation for the two dialogs | 4 | 29.30 | 102.71 | 102.71 |
| Read box details from metadata | 8 | 14.76 | 18.55 | 18.55 |
| Read the first page of box contents | 8 | 29.21 | 34.54 | 34.54 |

The [first run](verification/space-box-metadata-2026-12-18.json) used the
[reference for Chrome 159.0.8154.108](verification/space-wizard-action-reference-2026-12-18.json).
One client used macOS 15.6.1 on eight CPU cores and PostgreSQL 18.4 without
JIT. No other test suite ran during the measurements. The large Site had
78,524 spaces, including 76,800 slots. The separate API data set had 105 Sites,
51,003 aggregations and 153,009 records.

All 54 tab selections passed the comparison. Four API groups failed the
comparison. No sample exceeded three seconds. The runner removed all three
disposable databases.

| First measurement | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 55.5 | 68 | 68 |
| Large Site, Properties with capacity | 6 | 103.5 | 122 | 122 |
| Large Site, Holdings | 6 | 126 | 179 | 179 |
| Large Site, Event history | 6 | 62 | 100 | 100 |
| All tab selections | 54 | 73.5 | 139 | 179 |
| All space API requests | 1,819 | 10.61 | 67.85 | 1,316.22 |
| Box details by Site | 3 | 5.31 | 6.29 | 6.29 |
| Six-box placement preview | 3 | 132.34 | 136.13 | 136.13 |

| API group above the comparison threshold | Samples | Reference median (ms) | First median (ms) | First p95 (ms) | First maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Site import review, 78,525 spaces | 6 | 967.06 | 1,286.35 | 1,316.22 | 1,316.22 |
| Freeze room inventory | 1 | 125.18 | 214.96 | 214.96 | 214.96 |
| Inherited location preview | 3 | 82.79 | 141.42 | 685.80 | 685.80 |
| Place search | 15 | 64.10 | 131.96 | 182.64 | 182.64 |

The [inherited location preview](../tools/physical_movement_performance.py)
checks the effect of a move on 100 descendants. The new box access check
runs only on an aggregation detail read. None of these four requests calls
that check. The place search and inherited location preview plans had the
same operations, indexes and loop counts as the reference.

The [repeat run](verification/space-box-metadata-repeat-2026-12-18.json)
used the same data profile, reference and thresholds. All 54 tab selections
passed the comparison. Six API groups failed the comparison. No sample
exceeded three seconds. The runner removed all three disposable databases.

| Repeat measurement | Samples | Median (ms) | 95th percentile (ms) | Maximum (ms) |
| --- | ---: | ---: | ---: | ---: |
| Large Site, Properties fields visible | 6 | 47 | 58 | 58 |
| Large Site, Properties with capacity | 6 | 92.5 | 108 | 108 |
| Large Site, Holdings | 6 | 100.5 | 144 | 144 |
| Large Site, Event history | 6 | 67 | 80 | 80 |
| All tab selections | 54 | 63 | 113 | 144 |
| All space API requests | 1,819 | 11.50 | 71.36 | 1,368.90 |
| Box details by Site | 3 | 9.53 | 10.99 | 10.99 |

| API group above the comparison threshold | Samples | Reference median (ms) | Repeat median (ms) | Repeat p95 (ms) | Repeat maximum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Freeze room inventory | 1 | 125.18 | 233.58 | 233.58 | 233.58 |
| Inherited location preview | 3 | 82.79 | 135.14 | 523.70 | 523.70 |
| No matching receiving place for a physical request | 3 | 103.55 | 289.40 | 315.95 | 315.95 |
| Place search | 15 | 64.10 | 137.01 | 185.14 | 185.14 |
| Recommend locations for 40 boxes with 56 members | 3 | 394.56 | 521.52 | 572.36 | 572.36 |
| Six-box placement preview | 3 | 88.50 | 146.10 | 166.03 | 166.03 |

Place search, the inventory freeze and inherited location preview failed
both comparisons. Each run measured the freeze only once. Place search and
both movement previews had the same plan operations and buffer counts in
all three runs. The median one-minute system load during API measurement
was 7.7 for the reference, 25.8 for the first run and 23.5 for the repeat.
The higher load limits the comparison. The cause of the differences remains
unconfirmed.

### Delivery acknowledgement and disputes, 24 December 2026

See the [verification record](verification/physical-delivery-acknowledgement-2026-12-24.md)
for migration 166, the English and Arabic checks, and all timing failures.
Each space run measured 4,461 API requests and 54 complete tab changes.
All space samples were within three seconds. The comparison with the
previous delivery run failed for one median in the first run and 14 in
the repeat. Packing save failed both comparisons. The largest increase
in the repeat was for advance booking. The 100-item receipt and dispute
tests included 537 selection and inspection samples per run.

The separate functional check recorded two slow print previews. Four of
1,566 general search samples exceeded three seconds. Keep the original
reference and both new reports. The test runners removed their databases.

### Physical request settings, 24–25 December 2026

See the [verification record](verification/physical-request-settings-2026-12-24.md)
for the Settings checks, the browser attempts and each timing exception.

All 1,566 general search samples were within three seconds. Each space
run measured 4,461 API requests and 54 tab changes. No space sample
exceeded three seconds. The first run used a previous report with failed
comparisons. The runner refused that baseline. Separate comparison with
the last passing baseline found five median increases. The repeat failed
the comparison with that passing baseline for advance booking. The median
for 60 page requests increased from 58.95 ms to 1,045.63 ms. Keep both
runs for investigation. The separate workflow tests also recorded slow
picklist print previews.

The independent Settings and navigation checks passed in English and
Arabic. The full workflow did not pass. PostgreSQL reported concurrent
transaction conflicts for a non-receipt report and for a direct
acknowledgement. Each action returned HTTP 409. The test runners removed
all 15 disposable databases.

### Physical request conflicts and the shared calendar, 25 December 2026

See the [verification record](verification/physical-request-recovery-2026-12-25.md)
for the transaction tests, the browser attempts and the full comparisons.
The final Chrome run passed in English and Arabic. All ten recipient
submissions succeeded. The worker skipped notices for locked items.

Each space run measured 4,461 API requests and 54 tab changes. All
samples were within three seconds. The first run failed the comparison
with the last passing baseline for 13 medians. The repeat passed the same
comparison. Keep both results. General search passed all 1,566 samples.

In the separate workflow tests, three picklist print previews took
7,938.40 ms, 12,862.72 ms and 6,204.68 ms. The runners removed all
15 disposable databases.
