# Physical Records and Space Management — Phased Implementation Plan

| Project | Plan approval | Revision | Delivery status |
| --- | --- | --- | --- |
| ERMS / Wathiq | 21 October 2026 | 1.35, 30 December 2026 | Phase 9 passed the local release rehearsal on 10 December 2026. See the [release results](../docs/physical-space-release.md) and the [earlier phase results](../docs/physical-space-implementation.md). |

## 1. Authority and approach

Implement the
[Physical Records and Space Management specification](physical-records-and-space-management.md).
Its requirement IDs and approved decisions define the scope. Follow the nine phases in order.
Each phase has one completion check. Test new behavior in its own phase. Use Phase 9 for the
integrated release rehearsal.

Revision 1.35 applies the [move order specification](physical-move-orders.md)
to Phase 4. Use the [acceptance checks](physical-move-orders.md#11-acceptance-checks)
and [verification record](../docs/verification/physical-move-orders-2026-12-30.md).
Keep the original Phase 9 result separate from checks for this change.

Revision 1.34 adds [review by box](physical-records-and-space-management.md#review-by-box) to Phase 4.
Revision 1.32 adds checks for Word, Excel and PowerPoint conversions to Phase 7.
Revision 1.31 adds embedded PyUNO and shared viewer checks to Phase 7.
Revision 1.30 adds checks for picklist transfers and worker warnings to Phase 7.
Revision 1.29 adds process limits and checks for concurrent picklist preparation to Phase 7.
Revision 1.28 adds barcode and shared conversion checks to Phase 7.
Revision 1.27 adds picklist preview checks to Phase 7.
Revision 1.26 adds conflict recovery and shared calendar checks to Phases 6 and 7.
Revision 1.25 separates the physical request settings for Phase 7.
Revision 1.24 adds recipient acknowledgement and dispute resolution to Phase 7.
Revision 1.23 adds the delivery location checks to Phase 7.
Revision 1.22 adds the delivery verification checks to Phase 7.
Revision 1.21 applies the new date rules to Phases 6 and 7.
Revision 1.19 applies the 28 explanation rules to Phases 6 and 7.
Revision 1.18 separates receipt and reshelving in Phase 7.

Revision 1.17 adds return requests and extension rejection to Phase 7.

Revision 1.16 adds the extension approval checks to Phase 7.

Revision 1.15 adds grouped requests to Phases 6 and 7.

Revision 1.14 adds notification installation checks to Phase 6.

Revision 1.13 adds return date checks to Phases 6 and 7.

Revision 1.12 adds the placement review checks to Phase 3.

Revision 1.11 adds the packing list and shared reason to Phase 3.

Revision 1.10 adds box number and link checks to Phase 3.

Revision 1.9 adds the visibility checks for the Site wizard to Phase 2.

Revision 1.8 aligns Phase 4 permanent relocation with box placement. Phase 5 uses
the same rule and the approved illustrated movement and inventory dialogs.

Revision 1.7 updates the space detail layout in Phase 2 and export deadlines in Phase 8.

Revision 1.6 assigns background hierarchy creation to Phase 2. Phase 8 uses the same
worker for Site transfers and checks the destination upload setting.
Revision 1.5 adds registration under a role before the receiving Site is known to Phase 3.
Revision 1.4 adds the medium-change checks to Phases 3 and 7.
Revision 1.3 gives each Site its own levels in Phases 1, 2, and 8.
Revision 1.2 assigns the two fixed pseudo-space rows to Phase 1. Phase 3 replaces the two
aggregation location text columns with nullable foreign keys and implements inheritance.

## 2. Shared components

| Component | First implementation | Later use |
| --- | --- | --- |
| Site structure, settings, scope, publication, full address | Define and enforce the model in Phase 1. Deliver administration and browsing in Phase 2. | Placement, scanning, loans, and JSON transfer use the same Site rules. |
| Locations, box membership, capacity, destruction confirmation | Define the interfaces in Phase 1. Implement the storage commands in Phase 3. | Groups, scans, requests, and custody use the same physical-unit and capacity checks. |
| Authorization, locks, history, retry handling | Establish the rules in Phase 1. Apply them with each new command. | Reuse them for one item, a group, a scanner session, and a request. |
| Scanner session, code resolution, and own-badge check | Implement in Phase 5. | Phase 7 adds loan and return operations to the same workbench. |
| Requests and notifications | Define the transitions and notification inputs in Phase 1. Implement requests and decisions in Phase 6. | Phase 7 adds custody, deadlines, reminders, and escalation. |
| Site definition file | Identify transferable fields in Phase 1. Implement the format after settings are complete in Phase 8. | Phase 9 exercises transfer to a separate destination. |

## 3. Work and verification rules

- Keep a requirement ledger. For each ID, record its phase, implementation paths, tests, actual
  results, and remaining work. Mark a requirement complete only after all its phases have
  evidence.
- Use a small number of work sessions per phase as needed. At a break, record the next specific
  task. Run one combined phase check and the relevant shared-component regressions. Repeat an
  earlier check when a change can affect its result.
- For each schema change, update the self-contained `database/schema.sql` and add a separate
  upgrade migration. Select the migration number from the repository at implementation time.
  Keep seeds separate. Use event source `seeding`. Preserve existing data, grants, and private
  configuration.
- For each database-backed run, create a uniquely named disposable PostgreSQL database.
  Initialize it from the required schema or upgrade baseline. Point the complete test and
  browser fixtures at that database. Close connections and drop it after success or failure.
  Report a creation or cleanup failure. Check whether the
  [disposable database runner](../tools/run_disposable_acl_tests.py) supports the required
  test.
- For a schema change, check a fresh database and an upgrade from the preceding phase. Test
  conflicting writes using independent connections when the first such write becomes available.
  Check allowed and denied API requests, including a signed-in caller outside the relevant
  scope.
- For a UI change, use the normal application entry point in English and Arabic. Test save,
  reload, keyboard use, page boundaries, error feedback, abandoned requests, and refresh after
  a change. Compare tables in a browser with an existing Wathiq table. Use supported NiceGUI
  layout and direction controls. Follow the repository search and performance checks for each
  changed query or selector. [WebUI performance](../docs/webui-performance.md)
- For UI text, follow the catalogue rules. Preserve curated Arabic wording and provenance. Add
  missing Arabic drafts, maintain the English key order, and run coverage, placeholder, blank,
  terminology, retired-key, provenance, and hash checks.
  [Internationalization](internationalization-and-user-preferences.md)
- Store Site configuration as application data. If a service needs a new environment setting,
  update its templates, regenerate the API template when applicable, and run the required
  consistency checks. Document operator and restart actions.

## 4. Ordered implementation phases

### Phase 1 — Site structure, authorization, and event history

**Starting point.** Use the current database and API. Primary requirements are SPM-01, SPM-02,
SPM-03, SPM-04, SPM-11, and SPM-12.

1. Define permanent IDs, full addresses, space order, settings, publication, deactivation,
   location references, box references, and request transitions. Identify shared command inputs,
   lock order, versions, and retry identifiers. Record which fields belong in Site definition
   files.
2. Implement Sites, spaces, settings, and role-to-Site grants. Give physical spaces positive
   `bigint` IDs. Store one ordered set of levels per Site. Require unique Site codes. Start each address with the Site code. Enforce parent and type rules. Start Sites as Draft. Install **Missing**
   (`-2`) and **Outside registered spaces** (`-3`) as required reference data in `spaces` on
   fresh installations and upgrades. Protect the two system rows from edits and deletion.
   Keep them outside Site hierarchies and bounded physical-space queries.
3. Add the approved global privileges, ACL keys, Site keys, and `SPACE_MANAGER` Profile.
   Include the seven new global privileges in the existing `ALL_PRIVS` Profile on installation and upgrade.
   Implement grants for the creating role and Site grant administration. Prevent loss of the
   last effective Site administrator. Keep `roles.is_information_governance` on the role. Use
   the existing clearance, ACL, and resource-type **See** and **Use** checks.
4. Correct the declarations on `POST /api/v1/aggregations/{aggregation_id}/location-preview`
   and `POST /api/v1/aggregations/{aggregation_id}/location`. Declare the enforced global
   privilege and resource permission. Regenerate the policy inventory from the routes.
   [Location routes](../backend/services/api/main.py) ·
   [Policy inventory guide](../docs/api-policy-inventory.md)
5. Define event codes, actor and worker fields, snapshot fields, and correlation and retry
   identifiers. Audit each foundation write in its transaction. Extend event visibility for new
   entity types as they appear. Apply Site scope and referenced-content access to protected
   details.
6. Map movement fields to the existing final-destruction rules
   **before Phase 3 writes movement events**. Record which facts, times, identifiers, address
   details, and custody fields the system can keep. Specify the treatment of reasons, outside locations,
   and personal delivery notes. Cover all linked copies, including box, request, scan, and
   global history. Identify how the finalizer protects other items in a shared event. Reuse
   `disposition_private.minimize_unit_history` and the existing event visibility checks.
   [Destruction process](destruction-process.md) · [Database schema](../database/schema.sql)

**Completion check.** Verify fresh schema and upgrade, invalid direct writes, Site creation
grants, scoped delegation, lockout prevention, and audit rollback. Compare both route
declarations with actual allowed and denied requests. Test a view-only caller and the
applicable type checks. Verify access to the new Site events. Record the retention mapping and
the disposition integration points for Phase 3.

Check that fresh installation and upgrade each produce the same two fixed rows. Test the
protection against editing and deletion through the API and direct database writes. Verify
that physical-space queries exclude both rows.

### Phase 2 — Site administration, approved browser, and publication

**Depends on Phase 1.** This phase covers SPM-02, SPM-03, SPM-11 through SPM-15, and SPM-17.
Use the approved wizard and browser interactions.
[Site wizard](physical-records-and-space-management.md#31-site-hierarchy-creation-wizard--spm-14) ·
[Browser and editors](physical-records-and-space-management.md#111-approved-space-browser-and-editors)

1. Build the split browser. Page each tree branch independently. Selecting a space updates the
   right-hand **summary** with its full address, status, capacity, and immediate contents.
   **Open detail page** opens a separate record with **Properties**, **Holdings**, and
   **Event history**. Use the full width for each tab. Show the tree only in the browser.
   **Back to hierarchy** restores the selected node and path. Check all tabs in English and Arabic.
2. Implement **Create Site**, **Add** for the next configured child type, and **Edit** for each
   of the eight space types. In Create Site, enter the Site name and code and select its descendant levels. For a child, show its parent. Apply code, physical order,
   security, deactivation, and Site contact and settings rules. Support generated and manual
   spaces. Save updates the selected node and its history. Cancel discards the dialog changes.
3. Implement the two-step wizard. Show its action only to administrators of an empty Site
   with at least one level below Site. Use the same rule in the preview and on **Properties**.
   Check that the Site has no sub-spaces when the wizard starts and when it commits.
   Use only this Site’s selected levels. Show counts for each included parent type,
   live totals, and security defaults. In **Review spaces**, show one row per level and
   one example address. Connect the selected row to its illustration, capacity, and address
   code. Verify **Edit counts** and both reading directions. Serialize manual and wizard
   creation. Queue a confirmed request. Show progress, permit navigation, and restore
   progress when the user returns. Create batches and calculate parent addresses once
   per batch. Commit all spaces and events together. Verify recovery after interruption,
   retry, and completion messages. Keep the Site's publication state.
4. Let the administrator edit physical storage order and preview changes to this Site’s levels. Implement
   manual maintenance, leaf deletion, deactivation, Site permission editing, and publication.
   Reject a deletion if a current placement, assigned home, reservation, child, or other live
   dependency exists. Recheck at commit. Phase 3 connects these checks to live holdings.
   Enforce Draft restrictions on the server. Show validation errors when publication fails.
5. Show actual setup events and the Holdings empty state. Phase 3 supplies the first registered
   boxes and aggregation placements. Use the mockup data only as examples in tests.

**Completion check.** In English and Arabic, browse multiple branches, select a node, open all
three detail tabs, and return to the same node. Create and edit every type, including a child
below a skipped level. Check cancel, duplicate codes, rename, history, reload, and
narrow-screen access. Run the wizard, verify its arithmetic, and open the generated tree. Test
a simultaneous manual creation, a repeated confirmation, an ineligible deletion, and invalid
publication. Verify Site grants, publication, and deactivation through the API and UI.

### Phase 3 — Boxes, individual placement, and location migration

**Depends on Phases 1 and 2.** Primary requirements are SPM-01, SPM-03, SPM-04, SPM-06, and
SPM-11 to SPM-13.

1. Permit an administrator with global and Site `spaces.administer` to register an empty
   box under that Site before placement. The Site controls access until placement. Verify
   that registration records an event and leaves occupancy and reservations unchanged.
   Register boxes with instance-wide `BX` numbers and permanent scan identifiers. Keep box
   membership separate from the aggregation's locations. Add `current_space_id` and
   `assigned_space_id` as nullable `bigint` foreign keys to `spaces.id`. A positive ID must
   refer to an eligible terminal space. Allow Missing (`-2`) in either field with a reason.
   Restrict Outside (`-3`) to current location under active custody. Enforce these rules in
   the database. Add governed commands for packing, unpacking, movement, and reassignment.
   Permit packing before placement. A current box can have an empty current space.
   For a box registered before a Site is known, use the registering role to control
   access. Support registration, lookup, label printing, and packing with zero Sites.
   For SPM-03, SPM-04, SPM-06 and SPM-12, test one packing list per box.
   Check paged selection, scans, review and the movement reason rules.
   Verify access loss, capacity conflicts, complete rollback and safe retries.
   At the first placement, verify the receiving Site and all contents before transferring
   control. Test a denied role, a failed placement, and a successful handover.
   For a box registered at a known Site, use that Site to check permission, security, and box capacity. The
   box stops current location inheritance. On arrival, update the box and present
   members together. Default to temporary placement. Keep each member’s assigned
   home in this mode. For permanent placement, require physical confirmation and
   set both locations for the box and its packed members. Change only the home of
   an absent assigned member. Test a change from temporary to permanent storage
   at the same address. Check the affected members again at confirmation.
   Compare the existing and new assigned homes in **Proposed placement**.
   Test protected addresses and empty homes. Check the replacement warning
   with zero and one or more replacements. In English and Arabic, scroll
   the review and check that the checkbox stays above the actions.
   Check that **Back** clears the confirmation.
   Accept an optional external box reference at each registration entry point. Show
   it in box details, where the box administrator can edit or clear it. Verify that
   an edit records an event and preserves the box code and scan identifier.
   Use the same registration command from Site holdings and the location picker.
   Test registration from each location picker, cancellation after registration,
   and selection of a Site when the worker has different permissions at each Site.
   Derive separate tracking from medium and explicit locations. Block a change from Physical
   or Mixed to Digital while either location or box has an explicit value. Include Missing
   and Outside registered spaces. Use the loan check in Phase 7.
2. Implement one model for slot occupancy, box membership, loose storage, and home
   reservations. Check both Sites for a cross-Site move. Protect the retained-home return to a
   deactivated space. Use the same checks for concurrent admissions and direct writes.
3. Connect individual commands to aggregation forms, bounded selectors, box details, and the
   **Holdings** tab. Use one picker per side for both a box and its space.
   In aggregation and record metadata, resolve the box for each location from
   its own source. Check direct and inherited values in English and Arabic.
   Verify the number and status before placement and the address after placement.
   Test the link with full access, location access only, and revoked access.
   Verify illustrated branch navigation and partial box searches on both sides.
   Verify that packing from the assigned picker updates only the current fields.
   Verify cancellation, retention of the submitted filter, and the separate home save.
   Browse Sites first, search by address, or search and scan a box code. Test
   packing before placement, an assigned box without a home, and receipt of a packed box.
   Show actual present and assigned items, readable full addresses, box
   codes, and occupied, reserved, and available capacity. Enforce Site scope, type access,
   clearance, and the existing rules for closed or held resources. In each child location
   selector, name the location the child will use from its containing aggregation. When
   the user confirms this choice, clear the selected side’s space and box references and record
   the change. Resolve each field through its own ancestor chain. A pseudo-space stops the
   lookup. A current box awaiting placement also stops the current location lookup. Display **Location not recorded** if no ancestor or local value supplies a location.
4. Count non-null values in the old `current_location` and `assigned_location` text columns.
   When both counts are zero, skip value mapping. Otherwise, preserve the original text and
   its field. Resolve ambiguous or unmatched values through operator review. Keep existing
   nulls as inherited values. Retire the text columns once the new references are verified.
   Inventory valid generator patterns that read locations. Rehearse the upgrade in a
   disposable database. Update effective-location views, search, APIs, history, and existing
   consumers together. Check the fields allowed by closure and legal-hold
   guards. Keep a single authority for each location at cutover.
5. Preserve the existing generator target restriction. Migration 134 already blocks enabled and
   disabled location targets until an administrator changes the target or retires the
   generator. Keep valid source patterns and counters. Resolve an explicitly selected terminal
   ID to its **full address** for `{PRIMARY.ASSIGNED_LOCATION}` and
   `{PRIMARY.CURRENT_LOCATION}`. Use the same literal text in preview and save. Preserve the
   missing-source rule and previously issued values.
   [Generator specification](custom-code-generators.md) ·
   [Existing upgrade](../database/migrations/134_code_generator_location_targets.sql)
6. Integrate per-item physical destruction confirmation in the existing disposition
   transaction. Reuse `disposition_private.physical_item_remaining`. Release a destroyed unit's
   own physical placement, box memberships, and return claims at confirmation. Preserve a
   surviving box, other members, digital content, and the disposition evidence. Keep the result
   safe to retry. Later operations must check the same evidence.
7. Update the destruction collection report to read full addresses. Group by effective current
   location, show a different assigned home separately, and preserve **Locations to verify**
   when current location is absent. Preserve existing snapshots. Apply the Phase 1 retention
   mapping to movement and box history at final destruction.
   [Collection report](../backend/services/api/disposition/document_snapshots.py)

**Completion check.** Test an upgrade with both text columns all null. Also test an upgrade
with explicit, digital-only, ambiguous, and unmapped values. Compare resolved locations on
fresh and upgraded databases. Check inherited addresses, inherited Missing and Outside, and
a chain with no recorded location. Clear a current Missing declaration. Verify the inherited
result, the audit event, and the unchanged assigned location. Test an update that omits
current location. Reject `-3` for an assigned home, zero, `-1`, other invalid IDs, and
nonterminal physical destinations. Check that the two pseudo-spaces consume no capacity.

Test both generator placeholders with different selected spaces, an absent input, a renamed
space, and an issued value. Verify that neither field can be
a target. Test preview and actual creation. Check an address change that invalidates an exact
number suggestion. Check a full address that makes the generated value exceed its length limit.
Reuse the existing generator tests for the earlier restriction.

Test capacity, competing placements, deactivated returns, Missing reasons, closed and held
units, and API and database write restrictions. Confirm destruction of one mixed physical unit
before final disposition. Check the released claim, surviving box, unaffected members, digital
holdings, and retry. Terminate a mixed job after physical confirmation. Verify that status 13
does not restore a destroyed item to storage. Check collection-report grouping and historical
snapshots. Run final destruction. Compare what authorized and denied users can see in retained
item, box, and global history. Verify live **Holdings** and selectors in both languages.

### Phase 4 — Bulk assignment, adjacent empty spaces, and box replacement

**Depends on Phases 2 and 3.** Primary requirements are SPM-03, SPM-05, SPM-06, SPM-12, and
SPM-18.

1. Extend the individual commands to a group. Show the source criterion, mode, exact terminal
   mapping, inherited effects, membership, reservations, and conflicts. Support cross-Site
   moves without changing the actual custody of absent items.
   For permanent relocation, use the packed box for both locations. Test a missing home,
   a different previous home, two selected boxes, and placement at the current address.
   Accept an area at each configured level in the main destination selector.
   Resolve the relative positions or recommend available terminal spaces.
   Keep the exact destinations in the review evidence. Test a Bay in Browse
   and Search. Verify the saved current and assigned locations in both languages.
2. Find contiguous empty spaces using physical storage order, actual demand, box grouping,
   authorized candidates, and known capacity. Keep gaps in the order. Show a no-fit result when
   necessary. A preview makes no reservation.
3. Lock and recheck the complete mapping at confirmation. Use one transaction for all units,
   reservations, and events. Reject an oversized selection before writes. Return the original
   result on retry. Show the conflict when the mapping is stale.
4. Use the same transaction for physical box replacement. Transfer present and assigned members
   separately. Keep absent members' actual location and custody. Release the old box claim,
   retire its identity, and link the new box history.

For SPM-05 and SPM-13, check 1, 2, 10 and 20 boxes in both languages.
Check both placement methods, separate aggregations, shared destinations,
unchanged assignments and retained reservations. Open the last box and
return to its page. Check that navigation uses one preview and one
confirmation applies to all pages.

**Completion check.** Race two confirmations for the last available capacity. Verify that the
loser has no partial writes or successful-change events. Test all three modes, both Sites,
changed permissions or settings, a reserved gap, unknown capacity, duplicate box contents, and
same-slot replacement. Verify preview and fresh results in both UI directions.

### Phase 5 — Labels, scanning, inventory, and scanned moves

**Depends on Phases 2 to 4.** Primary requirements are SPM-06, SPM-07, and SPM-08.

1. Add QR and Code 128 labels, identifier resolution, retirement checks, and reprint. Resolve a
   worker badge against the signed-in active user. Keep authorization checks independent of
   badge resolution. Use the same register for **Print my badge** and
   [Worker badge](organization-structure-browser.md#103-actions) in User details.
   Check access, reprint, replacement, and event privacy. Test a pending scan
   after an administrator replaces the badge.
2. Build one scan workbench with an explicit step, focused keyboard or manual input, staged
   items, count, feedback, own-badge check, review, and separate confirmation. An Enter suffix
   ends one scan. Recover sessions and retry safely after a lost response.
   Check the four steps and five illustrations in English and Arabic. Verify manual
   entry, narrow layouts, destination changes, cancellation, and the completion receipt.
   Test refusal of permanent relocation without explicit physical confirmation.
3. Implement direct and subtree inventory with a versioned expected manifest. Exclude destroyed
   physical items. Record incomplete or restricted surveys, concurrent moves, box-only
   observations, and discrepancies. Use governed commands for corrections and Missing
   declarations.
   Verify that outcome totals cover all visible pages. Exclude inaccessible items.
4. Connect scanned movements to Phase 4 group assignments. Deduplicate a box and its contents.
   Verify multi-destination mappings and whole-group rollback. Support label reprint and
   physical box replacement. Apply the event access and retention rules to scan evidence.

**Completion check.** Exercise every applicable sequence in specification section 7.4.3. Test
USB or Bluetooth keyboard input or an equivalent input path, manual input, framing, focus,
Enter, badge mismatch, and recovery. Check wrong, retired, duplicate, and inaccessible codes.
Test concurrent manual and scanned allocation. Verify that inventory alone cannot change
location. Record actual device coverage separately from simulated input. Camera support is
optional.

### Phase 6 — Online requests, conflicts, and approval

**Depends on Phases 1 to 4.** Phase 5 provides scanner input for later fulfilment. Primary
requirements are SPM-09 to SPM-12.

For revision 1.50, limit grant lookups on each request page to its
resolved access sources. Check the first selection and subsequent pages
after an access change. Follow the [advance booking procedure](../docs/physical-space-release.md#advance-booking-performance)
before and after a statistics update. Keep the normal comparison separate
from the test with concurrent readers.

For specification revision 1.27, keep the creation wizard. Count visible
requests in both queues. Check mixed states and actions for selected items.
Check the list of common approvers. Remove access to one item before
confirmation. Check that the entire selection stays unchanged. See the
[group checks](../docs/verification/physical-request-groups-2026-12-21.md).

For specification revision 1.26, check both installer modes and first
administrator setup with and without activation. Check all 28 types and
both languages. Check privilege denial, rollback, retry and preservation of
saved versions. See the [installation tests](../tools/tests/test_fresh_database_install.py).

For revision 1.25, check a single approver, all eligible approvers, an empty
list and loss of access. Check the selection and reason in both languages.
Open the exact item from an original Inbox delivery. Test cancellation and
rejection on new connections. Verify both a fresh installation and an upgrade
through migration 157. See the [verification record](../docs/verification/physical-request-referral-2026-12-21.md).

1. Implement request headers, item lines, guarded transitions, and versions. Deliver
   submission, routine review, conflict resolution, discretionary referral, approval,
   rejection, and cancellation before dispatch. Distinguish the requester, borrower,
   responsible administrator, worker, and approver.
2. Provide requester and staff queues, bounded authorized item selection, requested dates,
   purpose, recipient, and instructions. Exclude confirmed destroyed physical units even when
   mixed digital holdings survive. Recheck physical eligibility when reviewing open lines.
3. Protect against overlapping allocations of the same physical unit. Support changed windows
   for requester acceptance and partial decisions. Apply the qualified role-based self-approval
   exception and require renewed approval for changed items, recipient, or period.
4. Record decisions, reasons, and participation. Send the relevant durable notifications
   through the existing subsystem. Apply the history retention and access rules to linked
   request events. Preserve approved dispatch inputs for Phase 7.

**Completion check.** Test inaccessible items by search and direct ID, type and clearance
checks, concurrent conflicts, pending referral, routine and referred decisions, self-approval,
partial approval, and renewed approval. Test a mixed unit that loses its physical holdings
after submission. Check durable notifications and denied access to linked details. Verify the
queues in both languages. Approval alone must not start a loan clock.
Compare the proposal and both types of approval in each queue and in the details.
Check the calendar, the local date and the sort order across pages. Check that a
new decision replaces the previous terms.

### Phase 7 — Dispatch, custody, return, and reminders

**Depends on Phases 3 to 6.** Primary requirements are SPM-09 and SPM-10. This phase completes
custody integration with SPM-03, SPM-04, SPM-06, SPM-08, SPM-11, and SPM-12.

For revision 1.43, test [transaction recovery](physical-records-and-space-management.md#concurrent-physical-request-changes)
with a separate worker connection. Check both recipient responses, rollback
at commit, retry limits, stale versions, access denial and duplicate commands.
Check that a failed batch does not repeat earlier work. Verify the General
calendar, the link and the three delivery intervals in both languages.
Check saved values, failed saves, drafts and direct links to each tab.

For revision 1.42, verify the [calendar and reminder settings](administration-settings.md#working-calendar-for-delivery-acknowledgement)
in English and Arabic. Check direct links, independent tab saves, time zone
changes and the existing delivery schedules.

For revision 1.41, check [delivery and receipt](physical-records-and-space-management.md#recipient-acknowledgement-and-disputes).
Verify partial receipt, non-receipt, both investigation outcomes and denial
without authority. Check manual and scanned deliveries. Test the working
calendar, deadlines, notice audience, both languages and migration 166.

For revision 1.40, check [Delivery location](physical-records-and-space-management.md#confirm-delivery)
in English and Arabic. Dispatch with and without a location. Check the
summary and pencil control on wide and narrow screens. Test an empty
edit, a cancelled edit and a correction. Verify the location in each
custody record after manual and scanned deliveries. Check that the
recipient and instructions stay the same. Keep the return controls.

For revision 1.39, check [Confirm delivery](physical-records-and-space-management.md#confirm-delivery)
in English and Arabic. Test one manual check, one recipient badge,
a wrong badge and missing item scans. Check that the worker badge is
still necessary after the item scans. Test separate dispatches, a
change of access and an old version. Verify all 20 pages of 100 items.
Check the selection after a search and custody after a retry.

For revision 1.38, check the [delivery window and proposal rules](physical-records-and-space-management.md#delivery-window-and-date-proposals)
in Phases 6 and 7. Test equal limits, an expired window and an open window.
Check a worker with and without review access. Verify each route, requester
acceptance, fresh approval, the two events and the single proposal notice.
Check the instructions in both languages. Verify that migration 165
keeps earlier request lines and custody records.

For revision 1.37, check [movement reasons](physical-records-and-space-management.md#movement-reasons)
in Phases 3 to 5. Test ordinary placement without a reason, conditional
notes, required exceptions and inherited events. In Phases 6 and 7, test
optional referrals and extension notes. Check known and mixed date causes.
Test both languages. Verify that migration 164 keeps all earlier events.

For revision 1.36, check [rule 7](physical-records-and-space-management.md#explanations-for-physical-requests)
in Phases 6 and 7. Test single and group approval of requests and loan
extensions. Check the notice in both languages. Test approval without an
explanation, refusal without the required role and a retry. Check the
actor and self-approval flag for each item. Verify that migration 163
keeps earlier explanations.

For revision 1.35, check [advance approval](physical-records-and-space-management.md#advance-approval-during-an-earlier-loan)
in Phases 6 and 7. Test migration 162 with an active loan. Check accepted
dates, adjacent periods, overlap, extensions, referral and self-approval.
Check the earlier link with and without access. Test manual handling and
scans before receipt, after receipt and after reshelving. Check both
languages. Measure the first selection and all pages of a 100-item request.
See the [verification record](../docs/verification/physical-advance-booking-2026-12-23.md).

For revision 1.34, check the [28 rules](physical-records-and-space-management.md#explanations-for-physical-requests)
for single items and groups. Check the purpose, optional note, suggested
causes, own and staff actions, approval authority and mixed deadlines.
Check the English and Arabic questions, empty answers, atomic rejection,
retry, scan evidence and history. Test migration 161 with existing data.
See the [verification record](../docs/verification/physical-request-explanations-2026-12-23.md).

For revision 1.33, test receipt and reshelving separately in both languages.
Use one, two and 100 items. Test a blank staging area, different staging
areas and receipt at a Site with slots. Check the worker, custody and
reminders. Check different homes, boxes and unboxed items. Test partial
selection, paging, search, scans and a change to a home before confirmation.

For revision 1.32, check **Request return** and **Reject extension** in
English and Arabic. Use one, two and 100 items. Check the current deadline,
the time zone, different deadlines, overdue items and separate proposals.
Check the count and any required explanation after a search, a page change and **Back**.
Test both directions of transit, repeated requests, a pending extension
and a mixed selection. Check access, versions, rollback, custody and
unchanged deadlines. Check the fresh schema and the upgrade from 159 to 160.

For revision 1.31, test extension approval with one, two and 100 items.
Check a shared deadline, different deadlines, overdue items and both languages.
Search within a deadline group. Check that the approval count stays
the same. Remove access to an item outside the page. Verify that the next
read fails. Check the new deadline after approval.

For specification revision 1.49, check DOCX, XLSX and PPTX previews with embedded
PyUNO on both systems. Check command fallback without the Python provider.
Check that picklist settings do not change ordinary PDF exports.
Use three accounts to open different files at the same time. Compare first
page times and PDF.js output for Word, Excel and PowerPoint with both methods.

For specification revision 1.48, verify the [Office pool](../docs/physical-space-release.md#verify-the-shared-office-workers)
on macOS and Linux. Mix ordinary previews and picklists on one worker.
Check the identity of each output, barcodes, memory use and profile removal.
Interrupt a job, stop an idle worker, close a caller and exceed a deadline.
Check replacement and the single retry. Test the Java and command fallbacks.
Open different documents concurrently in PDF.js. Compare their page counts,
text and geometry with individual opens. Check the release of all renditions.

For specification revision 1.47, close the connection immediately after
the last byte of the reply. Check empty and nonempty replies. Test a
missing or invalid header, a short transfer and a timeout. Check the log
for each failure stage. Check that the log contains no document data.
After an interrupted request, compare each concurrent reply with its input.

For specification revision 1.46, test the repeated Word row with split
fields, literal braces and a manual entry. Check unique drawing identifiers.
Test direct pixel checks, the decoder fallback and a repeated image.
Check job isolation, process limits, recovery and the time limit.
Verify that a second job can start before the first PDF comes back.
Run the four [worker combinations](../docs/physical-space-release.md#picklist-preview-performance).
Keep the Linux renderer measurements separate.

For specification revision 1.45, verify that the worker can reuse its
Writer connection. Test the command fallback and the original timeout.
Read every barcode on the finished pages in print order. Test manual entry,
a changed template and missing or extra positions. Measure one, two and four
accounts. Include an ordinary document preview in the shared workload.

For specification revision 1.44, run the [picklist benchmark](../docs/physical-space-release.md#picklist-preview-performance).
Check the first page, the last page and all printed numbers. Check Back
during preparation and after display. Change the template between previews.
Remove access during conversion. Verify that the API withholds the PDF.
Check a failed worker and the original time limit.

For revision 1.27, check the picklist in storage order. Pick part of a
request. Dispatch compatible items together. Test staff confirmation and
recipient acknowledgement separately. Check the worker, recipient, deadlines
and history on each item through return. Verify the upgrade through migration 158.

1. Implement pick, dispatch, handover, return transit, receipt, and reshelving through the
   shared commands and scanner workbench. Recheck authority, recipient access, approvals, and
   surviving physical holdings before dispatch. Prevent dispatch of an item destroyed after
   approval. Store `-3` in `current_space_id` during outside custody. Record the custodian
   and the delivery or return location. Preserve the assigned home.
2. Support explicit item subsets, failed delivery, extensions, recall, and partial return.
   From dispatch until confirmed reshelving, block a change to Digital for the requested
   aggregation and the dispatched unit. Check concurrent dispatch and medium changes.
   Preserve home and assigned box on loan. Confirm placement before restoring current box
   membership. Permit a verified return to the retained home in a deactivated branch.
3. Show the active deadline after dispatch. Check the date after an extension.
   Remove the active indicator at receipt. Keep the deadline for reference.
   Establish each line's due timestamp from its actual dispatch. Apply the Site default of four
   days or the explicitly approved deadline. Preserve the applicable settings for that
   dispatch. Implement durable reminders, due and overdue notices, and configurable escalation
   with the seven-day default.
4. Replace obsolete reminders after an extension. Stop borrower reminders at physical receipt.
   Keep reshelving outstanding until staff confirm it. Check current access for recipients.
   Preserve custody obligations after loss of access or physical destruction. Apply
   final-destruction rules consistently to request, box, scan, item, and global history.

**Completion check.** Complete manual and scanned loans through reshelving. Test partial
dispatch on different dates, extension, recall, failed delivery, receipt, retained-home return,
and a changed home. Test destruction between approval and dispatch, access revocation, and
linked history after final destruction. Verify restart, retry, time zones, deduplication, and
notification or audit failure. Check requester and staff views in English and Arabic.

### Phase 8 — Site JSON export and import

**Depends on Phases 1 to 3 and 7.** Reuse Phase 4 transaction handling where applicable. The
primary requirement is SPM-16. See the [file format](site-definition-json.md) and the
[implementation and checks](../docs/physical-space-implementation.md#phase-8--site-export-and-import).

1. Define the versioned UTF-8 file format, file-local identities, external matching keys, and
   the destination upload size setting. Omit fixed space counts and export size limits.
   Export the complete Site definition and settings in version 2. Import the levels from a version 1 file into the new Site. Never link two Sites on import. Exclude both system
   pseudo-spaces, holdings, accounts, grants, and source history. Site import cannot create
   or replace the destination's fixed system rows.
2. Provide independent include or blank choices for security levels and Contact User. Match
   included references in the destination. Offer an existing replacement or cancellation for
   each missing or ambiguous match. Collect required values for deliberate blanks.
3. Preview and validate the whole definition. Apply normal Site creation grants, security and
   structure checks, atomic creation, retry identity, and local history. Allocate new IDs and
   scan identifiers. Preserve deactivation. Start every imported Site and its descendants as
   Draft.
4. Use the Phase 2 background worker for exports and confirmed imports. Write the export
   in batches. Check the upload size before parsing. Check the file digest, content,
   choices and destination before the first insert. Show progress and completion
   messages. Provide a paged list of the user's transfers and a protected download.
5. Add **Site export download period** to Settings. Use 24 hours as the default.
   Store a deadline at completion. Show it in Site transfers and in the Wathiq message.
   Stop new downloads at expiry and remove the file. Keep the transfer history.

**Completion check.** Test the minimum of one hour and reject invalid values.
Change the period between exports. Check that the first deadline stays the same.
Check access at expiry before and after file removal. Check both message languages.
Use a separate disposable destination. Check all four export choices.
Inspect blanked output for hidden matching data. Test mapping, collisions, reference changes at
commit, cancellation, malformed or oversized files, and retry. Verify equal definitions, new
IDs, zero holdings, inherited Draft status, restricted operations, and blocked wizard reuse
when children exist. Repeat the transfer with more than 50,000 spaces. Check the first
and last review pages, the complete download, restart, and loss of access.

### Phase 9 — Integrated release rehearsal and handoff

**Depends on Phases 1 to 8.** Cover SPM-13 and final acceptance for SPM-01 to SPM-18.

1. Initialize one disposable database from the canonical schema. Upgrade another from the
   recorded pre-feature baseline. Rehearse operator mapping of old location values. Verify
   equivalent final rules. Record unresolved values and preserve source evidence.
2. Build and publish a Site. Place boxed and loose holdings in eligible spaces. Request
   contiguous spaces and confirm a group assignment. Verify a losing concurrent assignment.
   Scan a move and an inventory. Lend, extend, receive, and reshelve an item. Replace its box.
   Deactivate a space and return an item to its retained home. Transfer the Site to a separate
   destination and publish it there.
3. Verify capacity, reservations, identity, and correlated history throughout the journey.
   Carry forward the Phase 3 to 7 evidence for generators, physical destruction, collection
   reports, and history access. Repeat tests where later changes affected those results.
4. Check realistic performance for paged branches, selectors, bulk previews, inherited changes,
   and scanner input. Check repeated navigation and initial authenticated loading. Keep
   optional camera assets off that loading path. Complete required translation and applicable
   environment-template checks.
5. Complete the requirement ledger. Record actual scanner coverage, outstanding translation
   review, and any failed checks. Write operator instructions for upgrade, mapping, recovery,
   permissions, Site setup, publication, and scanning. Recovery must preserve committed
   physical facts and event evidence. Deployment and persistent data changes require separate
   authority.

**Completion check.** Each required capability has an implementation link and executed
evidence. Fresh setup, upgrade, and the integrated journey meet the specification. Record
database cleanup. Keep a phase open if a required check still fails.

Record the Phase 9 results in the [release ledger](../docs/physical-space-release.md).
Use the [operator guide](../docs/physical-space-operations.md) for deployment preparation.

## 5. Requirement ownership

| Requirement | Main phases | Integration or final evidence |
| --- | --- | --- |
| SPM-01 Eligible physical units | 1, 3 | 5 to 7 check the physical item still exists. |
| SPM-02 Hierarchies and codes | 1, 2 | 4 uses storage order. 8 transfers the definition. |
| SPM-03 Attributes, capacity, security, and deactivation | 2, 3 | 4 tests competing placements. 7 tests return to a retained home. |
| SPM-04 Locations and inheritance | 1, 3 | 1 installs the fixed rows. 3 implements both foreign keys. 4 handles groups, 5 handles scans, and 7 handles custody. |
| SPM-05 Bulk changes | 4 | 5 and 7 reuse the commands. |
| SPM-06 Labels, box identity, and scans | 3 to 5 | 7 adds circulation scans. |
| SPM-07 Inventory | 5 | 9 checks the integrated result. |
| SPM-08 Scanned moves | 5 | 7 checks the distinction between a move and a custody action. |
| SPM-09 Requests and loans | 6, 7 | 9 exercises a complete loan. |
| SPM-10 Deadlines and notifications | 6, 7 | 8 transfers settings. 9 checks release evidence. |
| SPM-11 Authorization | 1, 2 | Each later phase tests access on its own operations. |
| SPM-12 Event history | 1 | Every phase tests its events. 3, 5, 6, and 7 verify applicable final-destruction and visibility rules. |
| SPM-13 UI, migration, and integration | 2, 3, 9 | Each UI phase verifies its own screens, translations, and performance. |
| SPM-14 Site wizard | 2 | 8 checks imported children block generation. |
| SPM-15 Site contact details | 2 | 8 checks contact mapping. |
| SPM-16 JSON transfer | 8 | 9 rehearses transfer between instances. |
| SPM-17 Publication | 1, 2 | Each operation checks status. 8 verifies imported Draft Sites. |
| SPM-18 Contiguous recommendations | 4 | 5 verifies that scan and manual operations protect the same capacity. |

## 6. Session handoff

Record the current phase, changed paths, schema or interface decisions, executed checks,
database cleanup, unresolved defects, and next task. Resume from that record. The milestones
are Site setup after Phase 2, manual storage after Phase 4, scanning and inventory after Phase
5, circulation after Phase 7, and portable Site definitions after Phase 8.
