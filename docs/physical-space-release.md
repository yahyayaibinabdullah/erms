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
| SPM-04 | [Location references and inheritance](../database/migrations/138_physical_aggregation_locations.sql) and [location controls](../frontend/webui/physical_location_controls.py) | [Placement cases](../backend/services/api/tests/test_physical_placement.py) check independent inheritance, explicit child locations, Missing, and Outside. [Generator cases](../backend/services/api/tests/test_code_generator_text_sources.py) check the full address and changed source values. |
| SPM-05 | [Group assignments](../backend/services/api/physical_bulk.py) | [Bulk cases](../backend/services/api/tests/test_physical_bulk.py) check the three move modes, cross-Site permissions, exact mappings, stale reviews, rollback, and retry. |
| SPM-06 | [Labels and scan sessions](../backend/services/api/physical_scanning.py) and [box registration](../database/migrations/136_physical_box_registration.sql) | [Scanner cases](../backend/services/api/tests/test_physical_scanning.py) check worker identity, reprint, replacement, retired labels, and independent decoding of QR and Code 128. |
| SPM-07 | [Inventory](../backend/services/api/physical_scanning.py) | [Scanner cases](../backend/services/api/tests/test_physical_scanning.py) check box and member observations separately, hidden items, interrupted sessions, and evidence after confirmation. |
| SPM-08 | [Scanned movement](../backend/services/api/physical_scanning.py) and [scanned circulation](../backend/services/api/physical_loan_scans.py) | [Scanner cases](../backend/services/api/tests/test_physical_scanning.py) check multiple destinations, duplicate scans, and a race with a manual move. [Loan cases](../backend/services/api/tests/test_physical_loans.py) check return to the assigned box. |
| SPM-09 | [Requests](../backend/services/api/physical_requests.py) and [loans](../backend/services/api/physical_loans.py) | [Request cases](../backend/services/api/tests/test_physical_requests.py) check competing periods, referral, and renewed approval. [Loan cases](../backend/services/api/tests/test_physical_loans.py) check custody, failed delivery, partial return, and reshelving. |
| SPM-10 | [Loan terms](../backend/services/api/physical_loans.py) and [notifications](../backend/services/api/physical_request_notifications.py) | [Loan cases](../backend/services/api/tests/test_physical_loans.py) check deadlines from actual dispatch, fixed deadlines, extensions, recipient access, retry, and cancellation of reminders at receipt. |
| SPM-11 | [Site grants](../backend/services/api/physical_spaces.py), [request access](../backend/services/api/physical_requests.py), and [route policies](../security/operation-policy-registry.json) | [Foundation cases](../backend/services/api/tests/test_physical_space_foundation.py) check grants and administrator lockout. [Requests](../backend/services/api/tests/test_physical_requests.py) and [placement](../backend/services/api/tests/test_physical_placement.py) check effective roles, self-approval, Site scope, and loss of access. |
| SPM-12 | [Movement events](../database/migrations/138_physical_aggregation_locations.sql) and [custody events](../backend/services/api/physical_loans.py) | [Placement](../backend/services/api/tests/test_physical_placement.py), [loans](../backend/services/api/tests/test_physical_loans.py), and [destruction](../backend/services/api/tests/test_disposition_physical.py) check linked history, access, audit rollback, and evidence retained after destruction. |
| SPM-13 | [Release rehearsal](../tools/check_physical_space_release.py), [generator resolution](../backend/services/api/code_generation_creation.py), and [WebUI](../frontend/webui/physical_space_browser.py) | [Upgrade and journey](../backend/services/api/tests/physical_space_release_cases.py), [collection reports](../backend/services/api/tests/test_disposition_physical_presentation.py), [browser](../tools/webui_browser_space_release.py), [closure and inheritance](../backend/services/api/tests/test_api.py), and [timing checks](../tools/physical_space_performance.py). See the results below. |
| SPM-14 | [Site wizard](../backend/services/api/space_setup.py) | [Setup cases](../backend/services/api/tests/test_space_setup.py) check generation, skipped levels, retry, and concurrent creation. [Transfer cases](../backend/services/api/tests/test_site_transfer.py) check denial after import. |
| SPM-15 | [Site properties and selectors](../backend/services/api/physical_spaces.py) and [dialogs](../frontend/webui/physical_space_dialogs.py) | [Foundation cases](../backend/services/api/tests/test_physical_space_foundation.py) and [setup cases](../backend/services/api/tests/test_space_setup.py) check required properties, authorizations, and lookup of a selected contact. |
| SPM-16 | [Site transfer](../backend/services/api/site_transfer.py) and [file format](../specs/site-definition-json.md) | [Transfer cases](../backend/services/api/tests/test_site_transfer.py) cover all four privacy choices, reference replacement, conflict, cancellation, atomic retry, and new Draft identities. [Scale case](../backend/services/api/tests/site_transfer_scale_case.py) checks 50,000 spaces and creation events. |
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
backend/services/api/.venv/bin/python tools/check_search_performance.py --space-tree-only
backend/services/api/.venv/bin/python tools/run_webui_integration.py --fixed-fixture --browser chrome --browser-scope physical-release
```
