# Physical space implementation record

Use the [approved specification](../specs/physical-records-and-space-management.md) and
[implementation plan](../specs/physical-records-and-space-management-implementation-plan.md)
for the acceptance conditions for each phase.

## Phase 1

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-02, SPM-03, SPM-15, SPM-17 | [Hierarchy and Site tables](../database/migrations/135_physical_space_foundation.sql). Each Site stores its contact, storage rules, and loan settings. New Sites start as Draft. | [Foundation tests](../backend/services/api/tests/test_physical_space_foundation.py) check creation, address, skipped levels, bounds, and visibility. Publication and the setup screens belong to Phase 2. |
| SPM-04 | Two permanent system rows in the [required seed](../database/seeds/000_required_reference_data.sql) and upgrade. | Foundation tests check fresh and upgraded rows, protection against direct changes, and exclusion from physical-space queries. Aggregation location columns still use the existing format until Phase 3. |
| SPM-10 | Each Site stores the default loan duration, days for advance notices, overdue reminder interval, and escalation interval. An authorized Site administrator can edit these values. | Foundation tests create two Sites with different schedules, change one, reject a stale edit, and check both Sites again. Actual dispatch, time zone display, scheduling, extensions, and receipt belong to Phase 7. |
| SPM-11 | [Space API](../backend/services/api/physical_spaces.py), [security catalogue](../security/catalogue-seed.json), and [location route declarations](../backend/services/api/main.py). | Foundation tests check global and Site authority, the creating role, duplicate grants, prevention of administrator lockout, and resource access. |
| SPM-12 | Database triggers record each change to a hierarchy, space, Site, and Site grant. | Foundation tests check rollback, a deleted space's address, event access, and a repeated confirmation. |
| SPM-13 | [Space browsing performance check](../tools/physical_space_performance.py). | Run the search performance tool with `--space-tree-only`. It checks order, authorization, and every 50-row page against the database. |

Phase 2 implements the Site wizard (SPM-14). SPM-01, SPM-05 through SPM-09,
SPM-16, and SPM-18 belong to later phases.
The API, schema, and automated checks in this phase do not deliver a loan or issue a notice.

## Phase 2

The [Site setup API](../backend/services/api/space_setup.py) can preview and build an empty
Site and publish a Site with an eligible terminal space. The [space API](../backend/services/api/physical_spaces.py)
can create, edit, and delete individual spaces. The Site editor API uses the version of the
Site to detect a conflicting edit.

On 4 December 2026, the nine foundation tests and two [Site setup tests](../backend/services/api/tests/test_space_setup.py)
passed on a fresh database and on a separate database upgraded from `570ba070`. Both
databases were removed. The wizard test created 158 spaces, checked each creation event,
and verified that repeating the confirmation returned the same result. The manual creation
test confirmed that a child added after preview prevented generation.

Open **Physical spaces** in the Records Management menu. Expand each branch to browse
its immediate children. Select a space to see its address, capacity, and eligibility.
**Open detail page** shows Properties, Holdings, and Event history. **Back to hierarchy**
restores the selected space and open branches. Use **Create Site**, **Add**, or **Edit**
to change the storage structure. To build an empty Site, open **Hierarchy wizard**,
enter the counts, review the result, and select **Create spaces**. Then select
**Publish Site** when the Site is ready for use.

The [browser](../frontend/webui/physical_space_browser.py) and
[dialogs](../frontend/webui/physical_space_dialogs.py) use the Site APIs. The page
keeps the visible branch pages for the current browser view and user. Each new visit
reads current data. An edit refreshes the visible branches. The navigation history
stores IDs, page positions, and the open tab. It reloads the data and checks current
access. Late replies from a prior view cannot change the current page.

The [browser tests](../tools/webui_browser_spaces.py) use the normal application menu
in English and Arabic. The tests passed for Site settings, wizard preview and creation,
publication, all three detail tabs, and return to the selected node. Boxes, aggregation
placement, scanning, loans, and Site transfer belong to later phases.

The [editor checks](../frontend/webui/interaction/tests/test_physical_space_editors.py)
passed for opening and cancelling the editor for each of the eight space types.
A ninth check confirmed that a refresh removes a branch when the user loses access.
The API checks also passed for creation and editing of all eight types on an upgraded
database. On 4 December, the extended browser check timed out at the shelf editor.
The performance run stopped before it measured any requests. Both runs removed
their test databases.

On 10 December, all 11 Chrome workflow checks passed. In English and Arabic, the
tests created and edited every space type, detected a duplicate code, and kept
the entered name after the error. They checked deactivation, deletion, narrow-screen
access, return to the selected shelf after reload, history, and Site grants. An empty
Site stayed Draft after an attempt to publish it. The wizard showed 50 proposed
addresses per page. The tests reviewed both pages of a 54-space Site before creation.
The screenshots and test results are in
`.runtime/webui-integration/1fea462da5dc43ec93a6954ae637eb9e/`.

The final test run passed 31 checks on a fresh database, including authorization
and translation checks. The 15 Site foundation and setup checks also passed after
an upgrade from `570ba070`. Both paths rejected a change to the security level order
that put a child's ceiling above its parent's ceiling. The tests retrieved the last
proposed address in a 1,001,001,010-space preview without creating a space.
All runs removed their disposable databases.

The 10 December performance run measured 105 requests with one client on macOS and
PostgreSQL 18.4. The database contained 105 Sites, 100 rooms per Site, 51,003
aggregations, and 153,009 records. The tool checked tree pages, Site details and
history, Site grants, and the contact, role, security, and hierarchy selectors.
It verified the rows and order for each page and checked requests from a user
without access. The median was 3.7 ms, the 95th percentile was 9.8 ms, and the
maximum was 13.8 ms. All requests met the three-second limit. The results,
expected IDs, query plans, and cleanup record are in
`.runtime/search-performance/physical-space-admin-dec10/`.

The repeat run on the final Phase 2 schema used the same data and request profile.
All 105 requests passed. The median was 5.3 ms, the 95th percentile was 13.0 ms,
and the maximum was 17.7 ms. No sample exceeded three seconds. PostgreSQL JIT
was unavailable on this host. The repeat results are in
`.runtime/search-performance/physical-space-phase2-complete-dec10/`.

The space tree performance run used 105 Sites with 100 rooms each. The database also
contained 51,003 aggregations and 153,009 records. A single client made 33 requests for
50-row pages on macOS with PostgreSQL 18.4. The median was 7.0 ms, the 95th percentile
was 12.5 ms, and the maximum was 28.9 ms. All requests met the three-second limit.
PostgreSQL JIT was unavailable on this host. The run saved the expected and returned-page
checks, individual timings, and query plans under
`.runtime/search-performance/physical-space-phase1-final/`. The tool removed the database.

### Translation checks

Phase 1 added 18 English and Arabic keys. These consist of the names and
descriptions of seven privileges, two aggregation permission labels, and the name and
description of the Space Manager profile. The Arabic values are drafts for review.
The merge preserved the previous entries and their provenance. The catalogue reference,
coverage, order, and English-file hash checks passed.

Phase 2 added 108 `spaces.ui` keys for the navigation link, space types, tree, detail
page, editors, permissions, and wizard. Each new Arabic entry is a draft. On 4 December
2026, the user approved a correction to `settings.field.search_result_limit.description`.
The checked-in Arabic text now includes aggregation and record filters. The terminology
check passed. No new administrator export was promoted.
The 10 December changes added `invalid_code`, `positive_number`,
`proposed_addresses`, `publication_requires_terminal`, and `slots_require_boxes`
under `spaces.ui`. The new Arabic text is ready for human review.

## Phase 3 work

### Register an empty box

Open a Site, select **Open detail page**, then select **Holdings** and **Register empty
box**. The new code appears under **Boxes awaiting placement**. An administrator can
prepare boxes before the Site has a shelf or slot. Registration uses no space and
creates no home reservation. Select the box code to see its Site of registration,
registration time, and empty current and assigned locations. An administrator can
delete the empty unplaced box from its details. Confirm the deletion. Its code stays
in history and is never issued again. A registered box prevents deletion of its Site.

The [registration migration](../database/migrations/136_physical_box_registration.sql)
and the [Site API](../backend/services/api/physical_spaces.py) enforce
`spaces.administer` globally and at the Site. A retry with the same confirmation
returns the same box. Each successful registration creates one event. The Site
history and the global Audit Trail show that event under their existing access
rules. The recorded address identifies the Site at the time of registration.

Use migration 135, then migration 136, to upgrade an existing installation that has
neither the Site tables nor the box table. Use the canonical schema for a fresh
installation. These two migrations leave the aggregation location columns in place.
The local demo had neither table when checked on 10 December. Only its translation
catalogue was synchronized.

The [registration tests](../backend/services/api/tests/test_physical_box_registration.py)
cover SPM-03, SPM-12, and SPM-15. They include concurrent registration, the first
seven-digit code, Site access after revocation, and a failed history write. This registration check covers empty boxes. The placement checks below cover current members and members with a reserved home.

The English catalogue and the Arabic draft artifact add five keys under `spaces.ui`.
They are `boxes_awaiting_placement`, `register_box`, `registration_site`, `no_registered_boxes`, and
`site_has_boxes`. The new Arabic drafts need human review. This change preserves
the existing translations and does not promote an administrator export.

The fresh-install regression run passed 37 checks. After the final identity constraints
were added, all five registration tests passed on a fresh installation and after an
upgrade from `570ba070`. Both databases were removed. An earlier test found that a
Site with a registered box returned a generic deletion error. The Site now gives the
reason in the user's language.

All 14 Chrome checks passed, including registration, box details, cancellation,
removal, and history in English and Arabic. The browser test also changed the
language from the space detail page. The results and the database cleanup record
are in `.runtime/webui-integration/b2c6e07a7a6f41e8b3ec8ec26f33d56a/`.

The final performance check used PostgreSQL 18.4 on macOS with one client. This build
had no JIT compiler. The test included
105 Sites with 100 rooms per Site, 105 boxes at the selected Site, 51,003 aggregations,
and 153,009 records. All 129 requests passed. The median was 7.8 ms, the 95th percentile
was 23.6 ms, and the maximum was 82.5 ms. No sample exceeded three seconds. The
temporary database was removed. The timings, expected results, plans, host details,
and cleanup result are in
`.runtime/search-performance/e71df0205a6d41aeb76db882ee923cbf/`. An earlier run
stopped at the box list with a database error. It did not pass.

### Review existing location values

Before changing the location columns, run the
[location upgrade review](../database/corrections/physical_location_upgrade_review.sql)
on the database with the Phase 2 schema. It reads one consistent snapshot. The first
result counts non-null current and assigned values separately. The second lists
generators whose patterns use either location. It includes disabled generators and
recognizes escaped placeholders as literal text.

The third result retains each original value, its field, and its aggregation ID.
It shows the medium, parent, security level, and whether the two stored values
differ. It looks for a complete terminal address first, then a terminal code.
A candidate count of zero means there is no match. A count greater than one means
the value is ambiguous. For a unique candidate, check the Site publication status
and the comparison between the aggregation's security level and the space ceiling.
Review the actual physical contents before accepting a mapping. The report does
not change the data.

On 10 December 2026, a read-only check of the local `demo` database found zero
non-null values in each location column and zero generators with location inputs.
Recheck at cutover because later edits can change the result. The
[upgrade review test](../backend/services/api/tests/test_physical_location_upgrade_review.py)
verified the empty case and examples with a full address, a repeated shelf code,
an unmatched digital location, and escaped and active placeholders. The test
database was removed.

### Place a box and pack its contents

Open **Holdings** at a Site. Select the box and choose **Place box**. Select a current
space, an assigned home, or both. Search by code, name, or full address, or browse one
branch at a time. The hierarchy code and space type can narrow the search.
Enter a reason, review the affected members, and save. A changed box or changed membership
requires a new review. An empty box in a slot counts as physically present.

Open the placed box and choose **Pack aggregation**. Select the aggregation and choose
which membership to change. Choose both to record the box as the present container and
the home container. A current move leaves the assigned home in place. To unpack a unit,
open its location editor, clear the applicable box, and select an eligible loose storage
space if the Site requires one. Check the Holdings tab or the box details to see the result.
A Site can prohibit loose storage or boxes. A slot accepts one box.

In the aggregation editor, select **Inherit from parent** to remove one local override.
**Missing** requires a reason. **Outside registered spaces** requires active custody.
Review the affected items before saving. A separately stored child stays in place unless
the user selects it to accompany the parent. A record displays its containing aggregation's
effective address. A box code identifies a container. A full address identifies its space.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-01, SPM-03 and SPM-04 | [Placement commands](../backend/services/api/physical_placement.py), [box checks](../database/migrations/137_physical_box_placement.sql) and [aggregation checks](../database/migrations/138_physical_aggregation_locations.sql) | [Storage tests](../backend/services/api/tests/test_physical_placement.py) cover home reservations, competing placements, packing, inherited locations, separate children, Site access and protected counts. |
| SPM-04 and SPM-06 | [Migration procedure](../database/README.md) and [generator location resolution](../backend/services/api/code_generation_creation.py) | [Upgrade rehearsal](../backend/services/api/tests/test_physical_location_upgrade_review.py) and [generator tests](../backend/services/api/tests/test_code_generator_text_sources.py) cover ambiguous text, missing values, different addresses, changed addresses and issued codes. |
| SPM-11 to SPM-13 | [Holdings and Site history](../backend/services/api/physical_spaces.py) and the destruction confirmation trigger in migration 138 | [Physical confirmation](../backend/services/api/tests/test_disposition_physical.py) and [collection report](../backend/services/api/tests/test_disposition_physical_presentation.py) cover released capacity, surviving holdings and frozen reports. |
| Bilingual selectors and Holdings | [Location controls](../frontend/webui/physical_location_controls.py) and [space browser](../frontend/webui/physical_space_browser.py) | [Browser scenarios](../tools/webui_browser_spaces.py) exercise placement and packing in English and Arabic. The [large fixture](../tools/physical_space_performance.py) checks authorized pages and their response times. |

### Phase 3 verification on 10 December 2026

The clean database run passed 68 API, generator, disposition, policy, and catalogue checks.
A separate run of all 12 individual storage tests and the closed aggregation test passed.
The held-item test also rejected a stale preview after a new inheriting child was added.
One test for a populated upgrade from migration 129 to 130 was skipped in this run.
The Phase 3 populated upgrade used its own earlier schema. It stopped on unresolved text,
preserved all three original values, applied the reviewed mappings, and checked access after
the change. The separate upgrade from `570ba070` through migration 138 passed 13 storage,
generator, and destruction checks. The runners removed the temporary databases.

Chrome completed the [individual placement workflow](../tools/webui_browser_spaces.py) in English
and Arabic. The user placed a box, searched by full address, packed an aggregation, and saw the
result in Holdings. All 16 steps in the complete Spaces browser run also passed. The selected shelf and the box details each showed the packed aggregation. The English and Arabic evidence is in `.runtime/webui-integration/75a2510c73b74c4ca976798014990ae6/`. A separate assembled application test verified a child's location changes
and its other governed actions. The WebUI unit and interaction checks passed 14 tests, including
the contents of a selected slot and the numeric generator inputs.

The populated Spaces performance run used 105 Sites, 100 rooms per Site, 105 shelves at the
tested Site, 52 placed boxes, and 56 aggregations in the test box. It used one client, granted
and denied users, 25-row selectors, and 50-row Holdings pages. All 234 samples returned the
expected page and access decision. Median response time was 0.009 seconds, p95 was 0.091
seconds, and the maximum was 0.173 seconds. No sample exceeded three seconds. The report,
plans, expected page IDs, individual timings, and cleanup confirmation are in
`.runtime/search-performance/phase3-packed-final-20261210/`.

The separate general search run used 51,003 aggregations, 153,009 records, an eight-core
Apple host, PostgreSQL 18.4, and no LLVM JIT. It retained three response times above the
three-second target. For the reader's broad combined search, two first pages took 3.121 and
3.044 seconds. Across its 30 page samples the median was 0.154 seconds, p95 was 3.044 seconds,
and the maximum was 3.121 seconds. One broad first page in the Global Search UI took 3.352
seconds. Across its six first-page samples the median was 2.383 seconds and p95 and maximum
were 3.352 seconds. Other local verification ran during this measurement. The report is in
`.runtime/search-performance/phase3-search-final-20261210/`. These timing failures do not
change the access or ranking checks.

A repeat with a new database and the same host and dataset passed the earlier broad combined
and first-page UI checks. It recorded one other failure. The reader's first page for a broad
content search took 3.305 seconds on the third repetition. Across the 30 page samples for that
search, the median was 0.148 seconds, p95 was 2.708 seconds, and the maximum was
3.305 seconds. All correctness checks passed. Both general search runs kept their original
results and removed their temporary databases. See `.runtime/search-performance/phase3-global-repeat-20261210/`.
No unrelated search optimization was made during the Spaces work.

Catalogue checks found no missing active keys, stale references, or glossary errors. The local
demo received 26 missing Arabic drafts. The update preserved 4,533 existing translations and
published none. No storage migration was applied to the demo.

## Phase 4

Open **Physical spaces**, select a published space, and open **Holdings**. Select
**Assign or move a group**. Select a source and its location criterion, or select the
individual boxes and aggregations. **Both locations** selects items whose current and assigned locations are both in the source. Choose **Move now**, **Reassign home**, or
**Relocate permanently**. Permanent relocation requires physical confirmation.

Select a destination for each item or map the source branch to a destination branch.
For **Recommend contiguous spaces**, select a Site or a branch in that Site. Select one
of the suggested runs to see the exact addresses, box assignments, and capacity. Give a
reason and review the changes. The preview shows current and assigned locations, affected
children, box memberships, and the change in occupancy and reservations. Confirmation
checks the same destinations again. A conflict cancels all changes.

The transaction limit is 100 boxes and aggregations. Count each box member once.
Include child aggregations whose effective location will change. The service checks
the limit before it writes a location or history entry. A retry with the same
confirmation key returns the receipt for the first successful confirmation.

To replace a box, register the new empty box first. Open the old box from **Holdings**
and select **Replace box**. Review and confirm the transfer. Each membership follows
its own location. An absent member keeps its current location and custody. The old and
new box details link to one another when the user can view the linked box.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-03, SPM-05, SPM-11 | The [bulk commands](../backend/services/api/physical_bulk.py) use the individual placement rules, the current permissions for each Site, and the contents locks. A home change preserves an active loan. | The [bulk API cases](../backend/services/api/tests/test_physical_bulk.py) cover the three modes, cross-Site moves, branch mappings, scope revocation, stale previews, occupied-slot exchange, and outside custody. |
| SPM-18 | The [recommendation query](../backend/services/api/physical_runs.py) uses physical order, empty spaces, content access, security ceilings, box usage, and known capacity. The [allocation functions](../database/migrations/139_physical_bulk_assignment.sql) keep a box together and find an allocation for the whole group. | The bulk API cases cover reserved and numeric gaps, unknown shelf capacity, explicit box grouping, duplicate selection, and groups that need different loads on adjacent shelves. |
| SPM-06, SPM-12 | Box replacement transfers current and assigned members separately. The old box keeps its code and scan identity. The transaction records the box links and each changed membership under one operation identifier. | The [occupied upgrade](../backend/services/api/tests/test_physical_bulk_upgrade.py) and bulk API cases verify the existing identities, preserved claims, and replacement. The race test checks the losing transaction for both changes and events. |
| SPM-13 | The [Holdings dialogs](../frontend/webui/physical_bulk_dialogs.py) show the exact group, before and after values, and confirmation controls. | The [browser checks](../tools/webui_browser_spaces.py) exercise recommendations, placement, replacement, and fresh Holdings in English and Arabic. The [timing checks](../tools/physical_space_performance.py) cover permitted and denied pages and the source selection. |

Phase 7 connects changes to a borrower's return destination to the request participants
and the notification service. It uses the recorded home change and active custody.

### Phase 4 verification on 10 December 2026

The combined API and route-policy check passed 43 tests on a fresh database.
The test database was removed. The concurrent slot test confirmed that the losing
group left no placements and no movement events.

Chrome passed 14 browser checks across English and Arabic. The checks opened both
ends of the replacement link, confirmed the recommended destination, read the fresh
holdings, and checked field placement in both directions. The run captured the previews
and removed its database. See `.runtime/phase4-bilingual-final/`.

The populated upgrade test created a box and packed an aggregation into its slot on the
Phase 3 schema. It applied migration 139, compared the original box identity and claims,
and replaced the box through the API. The upgraded database was removed after the test.

The English catalogue and the Arabic artifact have 45 new Spaces keys for selection,
grouping, mappings, recommendations, capacity, conflicts, and replacement links.
Both catalogues have 4,604 active keys. All glossary checks passed. No administrator
export was promoted. The local demo received the new Arabic drafts. One new draft was
corrected to use the approved Arabic term for security level. The existing published
wording was preserved. The new drafts await human review. The local demo received no
Spaces schema migration.

The Spaces performance check passed all 327 timed requests. It used one client, 105
Sites, 100 rooms per Site, 105 shelves in the tested room, and the disposable search
dataset. A local browser check ran on the same host. The median was 0.0052 seconds,
p95 was 0.0509 seconds, and the maximum was 0.2785 seconds. All three recommendations
for a group of 40 boxes with 56 members took less than 0.279 seconds. The median for
that group was 0.2629 seconds. The ordinary paged recommendations had 18 samples and
a maximum of 0.0187 seconds. The complete results, query plans, and database cleanup
are in `.runtime/phase4-space-verified/`.

The general search check used 51,003 aggregations and 153,009 records on PostgreSQL 18.4
on the local Apple host. PostgreSQL reported no LLVM JIT. The first run stopped when the
next page rebuilt a cached list. Its host log has a 905-second gap between samples.
The separate repeat completed the ranking, access, count, and paging checks. One timing
sample exceeded three seconds. The reader's first page for a broad combined search took
3.1114 seconds on the first repetition. Across 30 samples for this query, the median
was 0.1467 seconds and p95 was 2.167 seconds. The maximum was 3.1114 seconds. Both runs
removed their databases. See `.runtime/phase4-search-final/` and
`.runtime/phase4-search-repeat/` for the profiles, host conditions, timings, plans, and cleanup.

## Shared transaction rules

For Site creation, identify the active role of the signed-in user. Store the Draft Site,
its settings, the creating role's applicable grants, and their events in one transaction.
The caller can supply an `Idempotency-Key`. A retry with the same actor, key, and inputs
returns the original Site identity. A change to the inputs with that key fails.
Check the caller's current access before returning Site details.

Acquire the existing authorization lock before a governed change. For a change to
existing Sites, lock the affected Site rows in ID order. Then check the current Site
grants and the versions relevant to the operation. For a later holdings command, obtain
the locks on affected spaces, boxes, and aggregations in a consistent order before
checking occupancy, reservations, and custody. Record one confirmation for the group.

Use the aggregation's two independent location references for placement. Use a box
reference for membership. The box identity and the Site address have different lifetimes.
Use the request transitions in specification section 8. Record each approved item's
actual dispatch separately. Freeze its due timestamp and applicable notification settings
at dispatch. Use actual receipt to stop borrower reminders for that item.

## Movement evidence and final destruction

Apply this mapping before introducing movement events in Phase 3. The existing
finalizer uses `disposition_private.minimize_unit_history`, `retained_json`, and
`retained_history_json`. Its current selection covers named entity types. Each new
linked entity needs an explicit integration test.

| Movement data | Treatment at final destruction |
| --- | --- |
| Event ID, operation, event time, actor ID, source, request ID, and correlation ID | Keep the ordinary event columns that the finalizer preserves. Keep the aggregation or record ID under its existing key and permissions. |
| Other times, worker and confirmation IDs | Use an existing retained field only for its defined purpose. Drop operational times and identifiers that the retained projection does not permit. Exclude raw badge data from all events. |
| Space IDs, box IDs and codes, address snapshots, membership, and custody locations | Remove from the destroyed unit's event payload. Keep the surviving unit's evidence in a shared operation. |
| Missing reason, Taken to, recipient details, delivery notes, contact text, and scan contents | Remove from the destroyed unit's payload. Store these values in named operational fields. Keep free text out of the permanent event header and out of retained disposition justification fields. |
| Box, request, and scan evidence | Identify the affected aggregation on each item entry. Apply the same projection to that entry in every linked history. Use one event for item and global views. A shared event must preserve the entries for the other items. |

Physical destruction confirmation affects storage before final destruction. Verify
both stages separately. Check retained-history access on each view and deny protected
details when a reader lacks access to any referenced content.

## Phase 5. Labels, inventory, and scanned movements

Open a published Site or one of its spaces. Open **Properties** and select **Scan physical holdings**.
Select an operation or reopen one of your recent sessions. Closing the window preserves staged scans.
**Cancel this operation** closes the session without changing a location. The server checks the signed-in
user and Site access again whenever a session opens.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-06. Identify a space, aggregation, box, or worker | The label register maps an opaque identifier to one entity. A print shows a readable code and the addresses the caller can view. QR and Code 128 encode the same value. A worker prints their own badge. A retired identifier cannot resolve again. | The label tests decode both symbols independently, reprint a label, replace a box, retire a space identifier, and reject a different worker's badge. |
| SPM-07. Survey the contents of a space | Scan the space to capture its expected contents. Choose whether to include its descendants before starting. Scan each observed box and aggregation. A box scan verifies only that box. Finish the survey, scan your own badge, review the discrepancies, and confirm. Open the completed survey from the space history. | The inventory tests cover subtree changes, direct surveys, inaccessible items, missed items, items found elsewhere, unfinished surveys, recovery, and the time of the last completed survey. |
| SPM-07. Correct an inventory discrepancy | Open your completed survey. Select **Correct this location** for an affected aggregation, select its location, give a reason, and review the effect. The correction uses the existing location command. A Missing declaration follows these same steps. | API tests verify the reason, version, access, and review. A survey on its own leaves all memberships and locations unchanged. |
| SPM-08. Move or assign a group | Scan the terminal destination, then its boxes and aggregations. Use **Scan another destination** to map a second group. An aggregation can be packed into a selected box. Review the mode, affected members, capacity, and addresses. Confirm once. | Tests exercise packing, a box scanned with its members, multiple destinations, and competition between a scanned move and a manual assignment. A conflict rolls back the entire group. |
| SPM-06 and SPM-08. Reprint or replace | For reprint, scan an entity and confirm its identity or open **Print label** on the entity itself. For replacement, scan the old box, the empty replacement, and your own badge. Review the transfer before confirming. | Tests verify stable label values and retirement of the replaced box. The Phase 4 command preserves the home membership of absent items. |
| SPM-12. Protect the evidence | Each confirmed inventory records a space event and a separate event for each visible item. Scanned movement uses the existing movement events. The actor, verified worker, scan session, and applicable observation time link the evidence. Badge values do not enter event history. | The destruction test checks an actual mixed aggregation before and after physical confirmation and final destruction. The surviving member keeps its own evidence. |

The payload contains the format version, entity type, and stable identifier. Do not treat it as a
password. Enter terminates one scan. It cannot submit an inventory, change a location, or complete
a replacement. The workbench accepts manual input and keyboard output from a scanner. An unknown
or inaccessible inventory scan contributes one unresolved observation and identifies no protected
item. A restricted, incomplete, or changed survey cannot advance the last completed inventory time.

Migration 140 applies to an existing Phase 4 database. The upgrade test places a box and an aggregation
before migration. It then checks both memberships, both locations, and the original box identifier.
No request or loan transition is part of Phase 5. Pick lists, dispatch, handover, receipt, and reshelving
use the request workflows in Phase 7.

The English and Arabic catalogues add 52 messages. The local demo received 52 missing Arabic
drafts and kept all 4,604 existing translations. The drafts remain unpublished for human review.
The scan hardware checks used Chrome keyboard input and an independent software reader. They did
not use a physical scanner or printer.

### Phase 5 verification on 10 December 2026

The combined scanner, bulk movement, destruction, and route policy run passed 39 tests.
A separate run passed all 15 scanner and destruction checks with the final history rules.
These runs overlap. The populated Phase 4 upgrade and the earlier occupied-slot upgrade each
passed separately. Each run removed its disposable database.

Chrome 158 passed all four browser checks in English and Arabic. They covered partial input,
two consecutive Enter suffixes, focus, worker mismatch, closing and reopening a session,
explicit confirmation, inventory history, and the label preview. The test used browser keyboard
events. The symbol test rasterized the actual SVGs and decoded them with ZXing. No camera,
printer, USB scanner, or Bluetooth scanner was tested. See
`.runtime/webui-integration/7feb58b416894a15a9b4e6cce911f4dd/`.

The Spaces performance run made 367 requests. It used one local client, three repeats for
paged queries, PostgreSQL 18.4 on macOS ARM64, 51,003 aggregations, and 153,009 records.
PostgreSQL had no JIT support. Other local verification processes ran on the same host.
The overall median was 0.009 s, p95 was 0.123 s, and the maximum was 0.797 s. Every sample
met the 3 s limit. The measured scanner requests included the following.

| Scanner operation | Samples | Median (s) | p95 (s) | Maximum (s) |
| --- | ---: | ---: | ---: | ---: |
| List recoverable sessions | 9 | 0.009 | 0.015 | 0.015 |
| Page through staged inventory | 12 | 0.684 | 0.726 | 0.726 |
| Capture the expected contents of a room | 1 | 0.797 | 0.797 | 0.797 |
| Read completed or restricted evidence | 18 | 0.076 | 0.123 | 0.123 |

The expected IDs, individual samples, plans, host conditions, and database cleanup are in
`.runtime/search-performance/phase5-inventory-evidence/`.

The separate general search run passed its result checks, but four samples exceeded 3 s.
It used the same database size, host type, and single-client profile. The table gives the
statistics for each affected group of samples. This phase did not change those search flows.

| Search operation | Samples | Median (s) | p95 (s) | Maximum (s) | Every sample above 3 s |
| --- | ---: | ---: | ---: | ---: | --- |
| Broad record filter with combined criteria | 30 | 0.175 | 1.828 | 3.097 | First repeat, offset 0, 3.0974 s |
| Browse records in an aggregation | 132 | 0.425 | 0.672 | 4.176 | First repeat, offset 700, 4.1757 s |
| First Global Search page, 10 results | 3 | 2.566 | 3.376 | 3.376 | First repeat, 3.3761 s |
| First Global Search page, 25 results | 3 | 2.864 | 3.015 | 3.015 | Third repeat, 3.0151 s |

The general search timing check remains failed. The database was removed. See
`.runtime/search-performance/phase5-search-general/results.json` and the individual workload files.
