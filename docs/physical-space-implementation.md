# Physical space implementation record

## Revision 1.66

See [MO revision 1.2](../specs/physical-move-orders.md#plan-the-destination-of-each-box)
and the [test record](verification/physical-placement-2026-12-31.md).

| Requirement | Implementation | Check |
| --- | --- | --- |
| SPM-18, MO-04 | [Complete ranges](../backend/services/api/physical_runs.py) use physical order and an optional map. | T04a checks page edges, protected locations and the selected range. |
| SPM-05, MO-04 | [Destination editor](../frontend/webui/physical_bulk_destinations.py) and [space picker](../frontend/webui/physical_bulk_picker.py) keep trial edits separate. | T04b checks reuse, selection and return to the previous screen. |
| MO-04, MO-07 | [Branch allocation](../backend/services/api/physical_branches.py) and [final validation](../backend/services/api/physical_bulk.py) use stable space IDs. | T04c checks coverage, distinct slots, access and a competing claim. |

All paths below use the existing physical spaces API prefix.
The selection response includes the permitted path common to the relevant
origins of each carrier. The editor uses it to group the selected units.
A request for recommendations can include `layout=true`. It returns up
to 40 nearby slots for orientation. A restricted claim has an unknown
state. The server returns the full assignment for each proposed range.
It orders the segments in physical sequence. It reads only as many
eligible ranges as the page and the next-page check require. A failed
search can still inspect every candidate.

`POST /bulk/branch-allocations` takes the group, source and destination
ID pairs and any fixed choices. It makes no reservation. Resolve the
outer roots once. Exclude current and assigned claims and active holds.
For N units, keep at most N candidates per branch and required level.
At most N minus one other units can occupy those choices. Match the most
constrained units first. If a later unit needs an occupied choice, try to
reroute the tentative match. A fixed choice has only one candidate.
Return exact mappings or a conflict.

The editor sends the rules, mappings and `mapped_only` for a complete
branch plan. Review and release must reject an incomplete selection or
a target outside its branch. Omit a false flag from the serialized proposal
to preserve earlier retry digests. Restore a draft with its exact mappings.
Use the existing Site grants and movement privileges. This change needs no
schema migration and does not change the space search statements.

## Revision 1.65

See [MO revision 1.1](../specs/physical-move-orders.md) and the
[verification record](verification/physical-move-ui-2026-12-31.md).

| Area | Implementation | Reason |
| --- | --- | --- |
| Directory | [Orders](../frontend/webui/physical_moves.py) owns the submitted criteria, page, sort and scope. [Views](../frontend/webui/physical_move_views.py) reuse the Boxes pager and count labels. | Edits must not change a later page of a submitted search. Use the same controls at either entry point. |
| Authorization | The [order service](../backend/services/api/physical_moves.py) computes permitted orders before the All and My counts. The worker list uses the same area or box scope. The filter sends the selected worker ID. | An empty page or a worker option must not reveal a restricted order. Workers can share a name. |
| Cost | Resolve the Site code once. Use one set of access decisions. Sort by placement progress only when requested. Expand the lines of the returned orders for the three counts. | A five-row page must not require a separate request for each progress bar. A progress sort still needs a placed count for each authorized candidate in scope. |
| Space selector | The [picker](../frontend/webui/physical_bulk_picker.py) keeps the same controls mounted. Only their visibility changes. The Site and security fields use bounded option lists. | Keep the established source and destination search, five-row results and cancellation behavior. |
| Preview | Reuse the current trip page. Request the other route in server order. For a different page, request both routes together. Reject a different order version. | A preview must never issue a sheet. Only the existing issue command produces the tracked PDF. |

The header, rows and dialogs use symbols from [the move illustration file](../frontend/webui/static/physical-spaces/move-orders.svg).
Use the shared field layout in the directory. The application reverses ordinary
rows in Arabic. The native select also inherits RTL. The shared correction
keeps the field actions at the reading end and anchors floating labels.
Keep native date segments and technical identifiers in their original order.

## Revision 1.64

Use the [move order rules](../specs/physical-move-orders.md) and the
[verification record](verification/physical-move-orders-2026-12-30.md).
The [bulk service](../backend/services/api/physical_bulk.py) still validates
the full mapping. It rolls back the rehearsal. Only an assignment can use
direct group confirmation. The [order service](../backend/services/api/physical_moves.py)
checks the same evidence inside the release transaction. A stale token
requires a new review.

Two workers can share a destination with a known limit in aggregations.
For this type of destination, the review token excludes the number of
available places. It still covers the selected units, the mapping, the
limit and the physical counts. At release, check access and calculate the
remaining capacity again under lock. Reject the whole release if any unit
does not fit. Keep the exclusive checks for a Slot or a space with no limit.
See the [40-place example](../specs/physical-move-orders.md#example-a--a-shelf-with-a-limit).

Store the order, its events and its outstanding holds in PostgreSQL.
A resource hold survives a restart. It does not require an open connection.
Keep the order version for concurrent edits. Increase the instruction
revision when work changes hands or a destination changes. Compare both
values at confirmation. Use the same command key to retry a lost response.
The [trip sheet service](../backend/services/api/physical_move_sheets.py)
checks the revision again after PDF conversion.

## Revision 1.63

| Requirement | Implementation | Checks |
| --- | --- | --- |
| SPM-05. Review the group by box | The [movement plan](../frontend/webui/physical_bulk_plan.py) groups affected aggregations by the resulting box ID. It keeps separate rows for other aggregations. It counts each affected space once. | [Plan tests](../frontend/webui/tests/test_bulk_movement_plan.py) cover different membership, shared locations, incomplete measures, different Shelves and exchanges. |
| SPM-05. Confirm the complete proposal | The [group form](../frontend/webui/physical_bulk_form.py) keeps the original proposal, review token and retry key. Navigation does not request a new placement. | [Interaction tests](../frontend/webui/interaction/tests/test_bulk_review.py) check both methods and all three operations. [Chrome](../tools/webui_browser_area_matrix.py) checks the saved current and assigned locations. |
| SPM-13. Review in English and Arabic | The [review](../frontend/webui/physical_bulk_review.py) uses the movement and closed box illustrations, five rows per page, box details and a separate capacity summary. | The [browser cases](../tools/webui_browser_area.py) check the selected method after **Back**. The group cases check the narrow layout, all four pages and the expanded record list. |

Use the existing authorized preview for every view. Only the visible
page of each list needs controls. Do not fetch a list of box contents
or calculate the storage positions again. The WebUI uses the Site
levels that the browser already has. If it cannot identify Slot units,
the heading is **Capacity changes**. If the units differ or the same
space occurs on both sides, show the individual spaces without totals.

See the [verification record](verification/group-review-by-box-2026-12-30.md).

## Revision 1.62

| Requirement | Implementation | Checks |
| --- | --- | --- |
| SPM-05. Select an area | The [main selector](../frontend/webui/physical_bulk_picker.py) accepts a branch. The [form](../frontend/webui/physical_bulk_form.py) keeps only the current placement choice. The per-item selector still requires an exact destination. | [Draft tests](../frontend/webui/tests/test_bulk_space_views.py) cover all ordered pairs of area levels. The [browser cases](../tools/webui_browser_area_matrix.py) check both placement methods, different levels, separate Shelves and final locations. The [Bay cases](../tools/webui_browser_area.py) also check Back and confirmation from the selected Bay in both languages. |
| SPM-05. Resolve each location | The [area planner](../backend/services/api/physical_area.py) uses storage order for relative positions. Available placement shares the destination capacity calculation and the existing box allocator. The [bulk command](../backend/services/api/physical_bulk.py) checks the mapping under lock. | [API cases](../backend/services/api/tests/test_physical_area.py) cover each configured level, reservations, alternative allocations, authority, concurrency and stale proposals. |

Use the existing `/api/v1/physical-spaces/bulk/preview` and
`/api/v1/physical-spaces/bulk/confirm` operations. For an area, supply
`placement` with `destination_id` and `strategy` (`relative` or `available`).
Do not supply manual mappings, branch rules or a contiguous recommendation
scope with it. The preview token includes the method and resolved destinations.
An exact location uses the existing request format.

For available placement, process higher security levels and larger loads
first. For each security level, keep at most one candidate per carrier, in
order of decreasing free capacity and then physical order. Check the load
against the free capacity at each clearance. Reject a shortage before
the allocator tries different arrangements. Use the shorter of the current
statement limit and five seconds for the allocation query. Restore the
previous limit. A timeout cancels the proposal. Use a smaller area or manual
placements. There is no change to database settings or schema.

See the [verification record](verification/group-area-placement-2026-12-29.md).

## Revision 1.61

| Requirement | Implementation | Checks |
| --- | --- | --- |
| SPM-05. Select available destinations | [Selector queries](../backend/services/api/physical_bulk_options.py) find free terminal spaces and their ancestors. A set of IDs limits the capacity details to the page and the next row. | [API cases](../backend/services/api/tests/test_physical_bulk_options.py) and [large Site cases](../tools/physical_space_performance.py) check access, eligibility, order and paging. |
| SPM-05. Recover from a slow read | [Selector transaction](../backend/services/api/physical_bulk_options.py) limits the statement and waits for cancellation before connection reuse. The [picker](../frontend/webui/physical_bulk_picker.py) keeps the inputs. | [WebUI cases](../frontend/webui/tests/test_bulk_space_views.py) and [client checks](../frontend/webui/tests/test_api_client.py) cover retry and cancellation. |
| SPM-07. Freeze the inventory | [Migration 170](../database/migrations/170_physical_claim_children.sql) restricts each child lookup to one parent. The current and assigned paths keep their separate stop conditions. | [Release checks](../tools/check_physical_space_release.py) compare a fresh database with a populated upgrade. The [space benchmark](../tools/check_space_performance.py) checks the manifest. |

See the [verification record](verification/selector-recovery-2026-12-29.md).

## Revision 1.60

The [SPM-05 selectors](../backend/services/api/physical_bulk_options.py)
use the existing Site grants, movement permissions and location claims.
The read operations use the prefix `/api/v1/physical-spaces/bulk`.
They do not change the preview or confirmation operations.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-05. Search within the permitted Sites | [Space selector](../frontend/webui/physical_bulk_picker.py) uses `GET /filters` for Site and security level. `GET /spaces` checks the submitted filters and destination capacity before it selects a page. | [API checks](../backend/services/api/tests/test_physical_bulk_options.py) cover empty searches, exact levels, reservations, full slots and page boundaries. The [performance fixture](../tools/physical_space_performance.py) checks permitted and denied requests. |
| SPM-05. Browse and select items | [Item selector](../frontend/webui/physical_bulk_items.py) uses the existing scheme and classification pages, [scheme illustrations](../frontend/webui/static/physical-spaces/schemes.svg) and `GET /units`. The database resolves access before it selects the page. The API reads locations for that page only. | [Selector cases](../frontend/webui/tests/test_bulk_space_views.py) check branch order, cursors, submitted filters and selection. The [placement journey](../tools/webui_browser_spaces.py) checks English and Arabic. |
| SPM-05. Keep selection and packing separate | [Group form](../frontend/webui/physical_bulk_form.py) receives explicit links from the local selection. The review and confirmation checks still apply. | The selector cases check removal, projected capacity and draft isolation. [Bulk API cases](../backend/services/api/tests/test_physical_bulk.py) check movement and reservation effects. |

The search summary wraps at word boundaries. On narrow screens, the
summary uses the small text size. The browser checks that the complete
box number stays on one line in English and Arabic.

To restore a Site field, use the code from the current form if the
selected ID matches. If the code is missing or the ID differs, request
the label for that ID. The form does not share labels between sessions.
Opening the list or entering a filter still uses the bounded API.
The server checks access on each request.

See the [selector verification record](verification/bulk-selectors-2026-12-29.md).

## Revision 1.59

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-03 and SPM-04. Immediate contents | [Terminal space preview](../frontend/webui/physical_immediate_contents.py) uses the two authorized Holdings pages and the existing details dialogs. | [Membership and page tests](../frontend/webui/tests/test_bulk_space_views.py) distinguish current, assigned, separate and hidden containers. The [placement journey](../tools/webui_browser_spaces.py) opens the aggregation and toggles the box. |
| SPM-05. Select and review a group | [Group form](../frontend/webui/physical_bulk_form.py) and [movement review](../frontend/webui/physical_bulk_dialogs.py) use the existing preview token and confirmation key. | The proposal tests check all three modes, explicit grouping, branch rules and recommendation scope. The placement journey reviews and confirms a proposed destination. |
| SPM-05. Select a space | [Bulk selector](../frontend/webui/physical_bulk_picker.py) shares [location cards and navigation](../frontend/webui/physical_location_views.py). | The English and Arabic placement journey checks narrow and wide screens, scrolling, selection and paging with an unsubmitted edit. The [API fixture](../tools/physical_space_performance.py) checks page order, access and totals. |

The change uses the existing movement API, access rules and database schema.
The browser uses the existing movement, space, box and folder artwork.
See the [browser and performance results](verification/assignment-contents-2026-12-29.md).

## Revision 1.56

For SPM-09, SPM-10, MSG-011 and MSG-018, [migration 169](../database/migrations/169_physical_notice_events.sql)
and the [fresh schema](../database/schema.sql) save an event, item facts
and Site authority with the action. The [worker](../backend/services/api/physical_request_notifications.py)
prepares references in batches after commit for all 28 types. It checks
current access before delivery. A late grant cannot add an item. The
worker waits for the entire group. It excludes routine copies for the
person who did the action.

The [event tests](../backend/services/api/tests/test_physical_notice_events.py)
check all types, grant changes, incomplete groups, rollback and upgrade.
The [worker tests](../backend/services/api/tests/test_physical_notice_worker.py)
check contention, time limits, repeated commands and a sudden increase
in work. The [group tests](../backend/services/api/tests/test_physical_notice_batches.py)
check delivery, separate actions and protected links. See the
[performance checks](physical-space-release.md#notification-audience-checks)
and [results](verification/physical-notice-events-2026-12-28.md).

## Revision 1.55

For SPM-09, SPM-10 and MSG-018, the [notification benchmark](../tools/physical_notice_performance.py)
uses three [audiences](../specs/physical-records-and-space-management.md#notification-test-profiles).
The [API test](../backend/services/api/tests/physical_notice_performance.py)
uses a request for 100 items and one worker who receives them together.
It checks the recipient of each message and the items that the message
covers. It repeats the command and checks for duplicates. The [comparison
tests](../tools/tests/test_check_space_performance.py) check the trial
counts and report data.

The [space test](../tools/physical_space_performance.py) keeps the 110
approvers for the selector. New reference runs keep only two people in
the Site team for subsequent actions. The historical comparison can
still use all 111 people. See the [verification report](verification/physical-notice-profiles-2026-12-28.md).
This change applies only to test data and tools.

## Revision 1.54

For SPM-09, SPM-10 and MSG-018, the [notification worker](../backend/services/api/physical_request_notifications.py)
uses the pending time index and the group index from migration 167.
It plans both lookups for the current queue. A due item identifies
a group. The worker locks all available members and compares the count
with the complete group. If a member is busy or delayed, the worker
rolls back the savepoint and skips that group for this transaction.
The first permitted item in identifier order still supplies the source
identifier. The Inbox delivery and all item updates commit together.

The [worker tests](../backend/services/api/tests/test_physical_notice_worker.py)
cover queue growth, concurrent users, locked items and timeouts. The
[conflict tests](../backend/services/api/tests/test_physical_request_conflicts.py)
check transaction boundaries and retries. See the
[measurements](verification/physical-notice-worker-2026-12-28.md).

## Revision 1.53

SPM-09 and SPM-10 use the current Site grant for extension decisions.
The [preview and queue](../backend/services/api/physical_request_groups.py),
[handling command](../backend/services/api/physical_loans.py) and
[database guard](../database/migrations/168_physical_extension_managers.sql)
check the applicable authority. The queue accepts `extension_pending=true`.
It counts visible items and puts pending proposals first in the details.
The [notification service](../backend/services/api/physical_request_notifications.py)
checks current proposals and Site grants for each Inbox page. MSG-011 uses
a live indicator. The stored system message has no completion action.

The [API tests](../backend/services/api/tests/test_physical_notice_batches.py)
check a named referral, loss of authority, self-approval, partial decisions
and a later proposal. The [interface tests](../frontend/webui/interaction/tests/test_physical_extension.py)
check both languages and the link to the staff decision. The
[performance check](../tools/physical_extension_performance.py) includes
the pending filter for a request with 100 items. See the
[verification record](verification/physical-extension-decisions-2026-12-28.md).

## Revision 1.52

For SPM-04 and SPM-13, [the packing operation](../backend/services/api/physical_packing.py)
checks a set of movement permissions and distinct sources. It repeats
the checks after it takes the locks. It processes a selected child before
its parent. The [placement code](../backend/services/api/physical_placement.py)
calculates inherited changes once per movement. The preview and the save
each use new data. No database change is necessary. See the
[checks and timings](verification/search-and-packing-2026-12-27.md).

## Revision 1.51

For SPM-09 and SPM-10, [migration 167](../database/migrations/167_physical_notification_batches.sql)
identifies the items in each notification group. The
[worker](../backend/services/api/physical_request_notifications.py)
checks delivery obligations and current access. The
[Inbox](../frontend/webui/physical_referral.py) opens the request or item.
The [tests](../backend/services/api/tests/test_physical_notice_batches.py)
check the 28 producers, upgrades, retries, access changes and 100 items.
See the [verification record](verification/physical-notice-groups-2026-12-27.md).

## Revision 1.50

For SPM-09 and SPM-13, [request details](../backend/services/api/physical_request_groups.py)
use the [shared access query](../backend/services/api/dashboard_visibility.py).
The query limits grant lookups to the resolved sources for one request.
The [access checks](../backend/services/api/tests/test_dashboard_set_visibility.py)
compare view and fulfilment decisions with the database functions.
The [request tests](../backend/services/api/tests/test_physical_request_groups.py)
check the selection and later pages after access changes.
See the [benchmark procedure](physical-space-release.md#advance-booking-performance)
and [verification record](verification/physical-request-pages-2026-12-27.md).

## Revision 1.49

For SPM-09 and SPM-13, the [shared worker](../backend/services/api/office_pool.py)
uses embedded PyUNO for picklists and DOCX, XLSX and PPTX previews on
macOS and Linux. Only picklists use the barcode export options.
The command converter remains available for previews when embedded startup fails.
See the [routing tests](../backend/services/api/tests/test_office_pool.py),
[viewer checks](../tools/office_preview_benchmark/browser.py) and
[performance record](verification/office-preview-deployment-2026-12-27.md).

## Revision 1.48

For SPM-09 and SPM-13, the [supervisor](../backend/services/api/office_pool.py)
starts LibreOffice and checks both conversion paths. The [embedded script](../backend/services/api/picklist_writer.py)
runs each picklist export on the Office event thread. The script waits
for work on a separate thread. In revision 1.48, ordinary previews used the command converter.
See the [worker tests](../backend/services/api/tests/test_office_pool.py),
[recovery and stability checks](../tools/check_office_stability.py),
[PDF.js tests](../tools/office_preview_benchmark/browser.py) and
[measurements](verification/physical-picklist-embedded-2026-12-26.md).

## Revision 1.47

For SPM-09 and SPM-13, the [Python pool](../backend/services/api/picklist_pool.py)
uses the byte count to identify the end of each request and reply.
The API can close the connection after it reads the last byte.
The worker reports separate errors for receipt, document processing and
transmission. The [transfer tests](../backend/services/api/tests/test_picklist_pool.py)
cover an immediate close, invalid and incomplete messages, time limits,
log contents and concurrent jobs. See the
[verification results](verification/physical-picklist-framing-2026-12-26.md).

## Revision 1.46

For SPM-09 and SPM-13, the [Word renderer](../backend/services/api/physical_picklist.py)
locates the fields and creates the drawing once for each picklist.
The [barcode check](../backend/services/api/picklist_barcodes.py) identifies
each shared marker once. It verifies every barcode. The
[Python pool](../backend/services/api/picklist_pool.py) limits concurrent
preparation and PDF completion. It releases the process during export.
See the [row and marker tests](../backend/services/api/tests/test_picklist_barcodes.py),
[process tests](../backend/services/api/tests/test_picklist_pool.py),
[access and template tests](../backend/services/api/tests/test_physical_request_groups.py)
and [performance results](verification/physical-picklist-processing-2026-12-26.md).

## Revision 1.45

For SPM-09 and SPM-13, the [pool](../backend/services/api/office_pool.py)
starts two workers by default. A [private connection](../backend/services/api/PicklistWriter.java)
keeps Writer available between picklists. The [PDF step](../backend/services/api/picklist_barcodes.py)
puts each verified barcode in the position from the Word file.
The [barcode tests](../backend/services/api/tests/test_picklist_barcodes.py)
check the printed values, manual rows, position errors and template changes.
The [worker tests](../backend/services/api/tests/test_office_pool.py) cover
restart, deadlines, sharing and crash recovery. See the
[measurement procedure](physical-space-release.md#picklist-preview-performance)
and [results](verification/physical-picklist-speed-2026-12-26.md).

## Revision 1.44

For SPM-09 and SPM-13, the [preview dialog](../frontend/webui/physical_picklist.py)
opens before the print request. The [renderer](../backend/services/api/physical_picklist.py)
uses the [API conversion pool](../backend/services/api/office_pool.py).
Each preview has private files and uses the current Word template.
The API checks the selected items before and after conversion.
The [API tests](../backend/services/api/tests/test_physical_request_groups.py)
check access loss during export, a timeout, file removal and template changes.
The [dialog tests](../frontend/webui/interaction/tests/test_physical_request_groups.py)
check cancellation and errors in both languages. See the
[performance checks](physical-space-release.md#picklist-preview-performance).

## Revision 1.43

For SPM-09 and SPM-10, the [command handler](../backend/services/api/physical_request_transactions.py)
repeats a complete transaction after a temporary conflict. The
[worker](../backend/services/api/physical_request_notifications.py) commits
small batches separately. The [conflict tests](../backend/services/api/tests/test_physical_request_conflicts.py)
run both recipient actions while the worker sends notices.
The [Settings page](../frontend/webui/application_settings.py) shows the
calendar in General and only the three intervals in Physical requests.
See the [verification record](verification/physical-request-recovery-2026-12-25.md).

## Revision 1.42

For the delivery notices in SPM-10, the
[Settings registry](../backend/services/api/application_settings_registry.py)
groups the six existing keys under **Physical requests**. The
[Settings page](../frontend/webui/application_settings.py) uses the saved
default working time zone for the calendar display. The
[API tests](../backend/services/api/tests/test_application_settings.py)
check the group. The [interaction tests](../frontend/webui/interaction/tests/test_application_settings.py)
check independent saves. The [browser checks](../tools/webui_browser_spaces.py)
cover both languages. See the [verification record](verification/physical-request-settings-2026-12-24.md).

## Revision 1.41

For SPM-09 through SPM-13, the [loan command](../backend/services/api/physical_loans.py)
records staff delivery. The [recipient command](../backend/services/api/physical_request_groups.py)
alone can start the loan. The item inspection route accepts the action
and checks the complete selection. The [forms](../frontend/webui/physical_loan_dialogs.py)
retain one decision per selection. The [database](../database/migrations/166_physical_delivery_acknowledgement.sql)
protects the custodian, stores history and schedules receipt notices.
The [worker](../backend/services/api/physical_request_notifications.py) checks
the audience again. See the [verification record](verification/physical-delivery-acknowledgement-2026-12-24.md).

## Revision 1.40

For SPM-04 and SPM-09, the [dispatch and delivery forms](../frontend/webui/physical_loan_dialogs.py)
use **Delivery location** for the optional outside destination. At dispatch
the worker can enter one place for the selection. The delivery form shows
that place with the recipient and the delivery window. The pencil opens
the field in the same position. The [item details](../frontend/webui/physical_request_screen.py)
use the same label during transit to the recipient and during the loan.

The form omits `taken_to` for an empty, unchanged or cancelled edit.
The [handover command](../backend/services/api/physical_loans.py) keeps the
previous place for each item if the field is absent. A correction takes
effect with the delivery report. A scan session stores item and badge
checks. It does not save the location edit. The return journey still uses
**Taken to** for return transit and **Staging area** at receipt.

See the [delivery location checks](verification/physical-delivery-location-2026-12-24.md)
for SPM-06, SPM-09 and SPM-13. They cover both interface languages,
manual delivery, scanned delivery and the custody records.

## Revision 1.39

For SPM-06, SPM-09 and SPM-13, the [delivery form](../frontend/webui/physical_loan_dialogs.py)
uses one recipient check for the selected dispatch. It sends one recipient
ID and all selected item IDs and versions. A [scan session](../backend/services/api/physical_loan_scans.py)
can verify the recipient once. It still checks each item and the worker.

The [shared item list](../frontend/webui/physical_loan_items.py) uses the
open request for up to three items. For larger deliveries,
`POST /api/v1/physical-requests/groups/{key}/handover-items` checks
the selected `lines`. A null offset checks the selection without item
details. An offset in steps of five requests a page. PostgreSQL applies
the search and order. The item ID resolves equal sort values. The
form ignores results for a closed dialog or a previous search.

For SPM-11 and SPM-12, the [group route](../backend/services/api/physical_request_groups.py)
checks Site and item access, versions, state, recipient and dispatch
before it returns a page. The [handling command](../backend/services/api/physical_loans.py)
checks the locked lines in one transaction. It keeps separate custody
and event records. See the [verification record](verification/physical-delivery-verification-2026-12-24.md).

## Revision 1.38

For SPM-09, SPM-10 and SPM-12, the [request service](../backend/services/api/physical_requests.py)
checks the Site permission for each item. It can record both actions
in the same transaction. [Migration 165](../database/migrations/165_physical_request_dates_review.sql)
checks the end of the delivery window on insert. It keeps both events
and sends the final proposal notice. The [request wizard](../frontend/webui/physical_request_wizard.py)
checks new windows before review and submission. The [worker dialog](../frontend/webui/physical_dispatch_dates.py)
shows who receives the dates. The [request views](../frontend/webui/physical_request_views.py)
identify who must act before approval. See the [verification record](verification/physical-date-proposals-2026-12-24.md).

## Revision 1.37

[Migration 164](../database/migrations/164_physical_movement_reasons.sql)
updates the two placement checks and the request explanation check.
The [placement service](../backend/services/api/physical_placement.py)
classifies a change as required, optional or routine for the review.
Use the [movement rules](../specs/physical-records-and-space-management.md#movement-reasons)
for SPM-04, SPM-05, SPM-07, SPM-08 and SPM-12. The
[placement tests](../backend/services/api/tests/test_physical_placement.py)
check direct and inherited events, exceptions and retries. The
[request tests](../backend/services/api/tests/test_physical_request_groups.py)
check SPM-09 and SPM-10, including mixed date causes and existing explanations.
The only changed message is `spaces.ui.pack_hint`. Review the Arabic draft.
See the [verification record](verification/physical-movement-reasons-2026-12-24.md)
for the upgrade, browser and performance checks.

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
| SPM-13 | [Space performance check](../tools/check_space_performance.py) and [compact grid](../frontend/webui/physical_space_grid.py). | Check permissions, order, 24-child pages, 50-Site pages and the three detail tabs. See the [test procedure and measurements](physical-space-release.md#space-performance-check-after-each-change). |

Phase 2 implements the Site wizard (SPM-14). SPM-01, SPM-05 through SPM-09,
SPM-16, and SPM-18 belong to later phases.
The API, schema, and automated checks in this phase do not deliver a loan or issue a notice.

## Phase 2

The [Site setup API](../backend/services/api/space_setup.py) can preview and build an empty
Site and publish a Site with an eligible terminal space. The [space API](../backend/services/api/physical_spaces.py)
can create, edit, and delete individual spaces. The editor uses the version of each space
to detect a conflicting edit, including changes to its translated name or description.
The [space translation test](../backend/services/api/tests/test_space_setup.py) checks
the tree, selectors, Site file, language fallback, and Site access. The
[browser test](../tools/webui_browser_spaces.py) uses the Site and Room translation
editors in English and Arabic. The
[history test](../backend/services/api/tests/test_physical_space_foundation.py) compares
the identifiers for Site creation events in the space history and the global audit trail.

The 14 December 2026 test used 105 Sites with 100 rooms each, 51,003 aggregations,
and 153,009 records. One client ran three repetitions on PostgreSQL 18.4 on an
ARM Mac without PostgreSQL JIT. A separate browser test ran on the same host.
Across 616 requests, the median was 0.010 seconds, the 95th percentile was
0.144 seconds, and the maximum was 1.185 seconds. All samples met the three-second
limit. The slowest search by translated Site name took 0.008 seconds for the box
registration selector and 0.084 seconds for terminal spaces, rounded up. See the
samples and query plans in `.runtime/search-performance/site-language-final-20261214/`.

On 4 December 2026, the nine foundation tests and two [Site setup tests](../backend/services/api/tests/test_space_setup.py)
passed on a fresh database and on a separate database upgraded from `570ba070`. Both
databases were removed. The wizard test created 158 spaces, checked each creation event,
and verified that repeating the confirmation returned the same result. The manual creation
test confirmed that a child added after preview prevented generation.

Open **Physical spaces** in the Records Management menu. Expand each branch to browse
its immediate children. Select a space to see its address, capacity, and eligibility.
Select the name or **Details** to open Properties, Holdings, and Event history. Each tab uses the
full width. When you select a tab, its button changes color immediately. The heading
stays in place. A progress indicator shows while the tab loads. The tree appears
only in the hierarchy browser. **Back to hierarchy**
restores the selected space and open branches. Use **Create Site**, **Add**, or **Edit**
to change the storage structure. Enter the Site name and code once. Select **Levels below Site**.
Use **Edit Site levels** to review changes to that Site.
The [Space actions panel](../frontend/webui/physical_space_browser.py) uses
`can_administer`, `has_children`, and `levels` from the selected Site.
It shows **Hierarchy wizard** only to an administrator if the Site has no children
and the configured hierarchy includes a level below Site. The preview and
**Properties** use the same panel. This check needs no extra request.
The server checks the Site again when the wizard opens and before creation.

In **Hierarchy wizard**, enter the counts and select **Review spaces**.
The [level breakdown](../frontend/webui/physical_space_review.py)
uses the configured levels and totals from one preview. It shows up to seven rows and one
example address. Select a row to change the illustration, capacity, and highlighted code.
This action makes no new API request. If a count or security level changes during
the preview request, the wizard discards the old result. **Edit counts** keeps the entered values.
**Create spaces** submits the reviewed counts. Select **Publish Site** when the Site is ready.

The [browser](../frontend/webui/physical_space_browser.py) and
[dialogs](../frontend/webui/physical_space_dialogs.py) use the Site APIs. The page
keeps the visible branch pages for the current browser view and user. Each new visit
reads current data. An edit refreshes the visible branches. The navigation history
stores IDs, page positions, and the open tab. It reloads the data and checks current
access. Late replies from a prior view cannot change the current page.

The [compact grid](../frontend/webui/physical_space_grid.py) uses the branch
API. A branch page contains at most 24 children. The root page contains at most
50 Sites. The terminal preview requests up to 12 holdings. The separate Holdings
tab requests five rows per page. The API checks the parent and Site before it counts
children. For a page of slots, one query checks the current and home claims on
that page. It withholds both flags for each slot with a restricted aggregation.
Paging updates the grid in place. Selecting a child uses this branch page in
the tree. The browser discards replies for a previous selection.

The [capacity panel](../frontend/webui/physical_space_capacity.py) shows the
placement condition separately from available capacity. A Site uses the same
campus drawing while the counts load and after they arrive.
Building and Floor use the [wizard drawings](../frontend/webui/static/physical-spaces/wizard.svg).
Site and Room through Slot use the [capacity drawings](../frontend/webui/static/physical-spaces/capacity.svg).
The preview and **Properties** use the same selection rule. The drawing shows
contents only for a positive occupied count. The bar shows the proportions.
The three figures give exact counts. The occupied segment includes
places that also have a home claim. The amber segment shows the other home claims.
The API supplies the full status. A reservation can prevent placement even when
the space is not full. The action panel uses the record metadata layout.
The same controls move into a dialog on narrow screens.

The [Holdings](../backend/services/api/physical_placement.py) and
[Event history](../backend/services/api/physical_spaces.py) responses include the
current space name, address, status, and access flags. Neither tab requests Properties.
The browser updates the heading if its values change. It clears the heading if the
server denies access or cannot find the space.

The **Properties** tab requests the fields and capacity in parallel. The space detail
API accepts `part=properties` and `part=capacity`. Each request checks access.
The hierarchy summary uses the default response with both parts. You can use
the fields and actions while the five capacity values load. A temporary failure
leaves the fields available. Loss of access clears the details.

The [capacity query](../backend/services/api/physical_placement.py) counts all
slots in scope. It counts distinct slots with current boxes, assigned boxes or
effective aggregation homes. A slot that is both occupied and reserved reduces
the available count once. An empty box still occupies its slot. The query checks
inheritance only where an aggregation has a current or assigned location.
If the user cannot see all affected aggregations, the API withholds the occupancy
and capacity values.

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
Site stayed Draft after an attempt to publish it. The previous wizard showed 50 proposed
addresses per page. The tests reviewed both pages of a 54-space Site before creation.
The screenshots and test results are in
`.runtime/webui-integration/1fea462da5dc43ec93a6954ae637eb9e/`.

On 15 December 2026, the seven Chrome checks for `physical-wizard` passed in a
disposable database. The English and Arabic reviews showed all seven illustrations.
The five-level example showed 78,524 spaces, 76,800 slots, and capacity for 307,200
aggregations. The test created only the two small hierarchies of 54 spaces each.
The [editor tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
also cover an unknown capacity and a count change during preview. The browser
evidence is in `.runtime/hierarchy-wizard-06/`.

The final test run passed 31 checks on a fresh database, including authorization
and translation checks. The 15 Site foundation and setup checks also passed after
an upgrade from `570ba070`. Both paths rejected a change to the security level order
that put a child's ceiling above its parent's ceiling. The tests retrieved the last
proposed address in a 1,001,001,010-space preview without creating a space.
All runs removed their disposable databases.

The 10 December performance run measured 105 requests with one client on macOS and
PostgreSQL 18.4. The database contained 105 Sites, 100 rooms per Site, 51,003
aggregations, and 153,009 records. The tool checked tree pages, Site details and
history, Site grants, and the contact, role, and security selectors.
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

The Holdings controls add 29 English keys and 29 Arabic drafts. The catalogue
now has 5,017 entries. The previous publication request accepted only 5,000
entries. The [publication model](../backend/services/api/localization.py)
now accepts up to 10,000 entries so administrators can review the complete
catalogue in one transaction. The [publication tests](../backend/services/api/tests/test_localization_catalogue.py)
check the complete selection, version conflicts and denied access.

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

Open a Site, select **Details**, then select **Holdings** and **Register box**.
The new code appears under **Awaiting placement**. An administrator can
prepare boxes before the Site has a shelf or slot. Registration uses no space and
creates no home reservation. Select the box code to see its Site of registration,
registration time, and empty current and assigned locations. An administrator can
delete the empty unplaced box from its details. Confirm the deletion. Its code stays
in history and is never issued again. A registered box prevents deletion of its Site.

Migration 150 adds the optional **External box reference**. The box administrator
can enter it at registration or edit it in box details. The box placement API tests
check registration with and without a Site, duplicate references, access, changes
after placement, and event history. The editor tests cover registration retries
and edits in English and Arabic.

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

The [location picker](../frontend/webui/aggregation_location_picker.py) serves
both sides of an aggregation and the destination of a box. The
[common views](../frontend/webui/physical_location_views.py) use the capacity
illustrations and a separate packing illustration. The picker uses server pages
of six spaces, twelve slots, or four boxes. A branch shows the local code.
Search results show the full address. The assigned search includes unhomed boxes.
The picker reads the current option again before packing from the assigned side.

The [box dialog](../frontend/webui/box_placement_dialog.py) defaults to temporary
placement. The [placement API](../backend/services/api/physical_placement.py)
uses the existing preview and placement routes. A temporary request supplies
`current_space_id`. A permanent request supplies the same positive ID for both
spaces. The `placement_mode` value selects the rule. Both modes require
`physical_confirmed` at save. Independent home edits retain the side-specific contract.
The review token includes the mode, destination, versions, effective old homes, and
affected membership. The API checks the token in the locked transaction.
A review page contains at most 50 members. The dialog requests ten at a time.
No migration or transfer case is necessary.

For SPM-03, SPM-04 and SPM-13, **Proposed placement** uses the existing
preview response. The dialog reads the effective old address of each member.
For temporary placement, it repeats that address and its access restriction.
For permanent placement or a change to the box home, it shows the proposed
assigned address for each affected member. The total `replaced_homes` for
the entire review controls the warning. The dialog makes no additional request
for a member. The fixed footer keeps confirmation above the action buttons.
See the [placement review checks](verification/placement-review-2026-12-20.md).

SPM-06 and SPM-11 to SPM-13 have [API tests](../backend/services/api/tests/test_physical_placement.py),
[interaction tests](../frontend/webui/interaction/tests/test_physical_space_editors.py),
and a [browser check](../tools/webui_browser_spaces.py) in English and Arabic.
See the [manual placement procedure](physical-space-operations.md#place-a-box-at-the-receiving-store)
and the [verification record](verification/manual-placement-2026-12-17.md).

For SPM-03, SPM-04, SPM-06 and SPM-12, the [packing dialog](../frontend/webui/physical_packing.py)
uses the [packing API](../backend/services/api/physical_packing.py).
Under `/api/v1/physical-spaces/boxes/{box_id}`, use `GET /packing-options`
for a page and `GET /packing-item` for one label or number. Both check
movement access. `POST /packing-preview` uses the selected IDs and versions,
box version and mode. It rolls back the trial changes. `POST /pack` also
requires the review token and an `Idempotency-Key`. The group
transaction changes explicit children first. A failed check rolls back the
whole batch. The existing receipts and history need no schema change.
After a save, `GET /members` takes the list of selected IDs in `first`.
This parameter changes only the order of permitted members. The server
checks access before it selects the page.
See the [API checks](../backend/services/api/tests/test_physical_packing.py),
[interaction checks](../frontend/webui/interaction/tests/test_physical_space_editors.py),
[browser checks](../tools/webui_browser_spaces.py),
[packing procedure](physical-space-operations.md#pack-several-aggregations)
and [verification record](verification/batch-packing-2026-12-20.md).

Open the placed box and choose **Pack aggregations**. Select the aggregations and choose
which membership to change. Choose both to record the box as the present container and
the home container. A current move leaves the assigned home in place. To unpack a unit,
open its location editor, clear the applicable box, and select an eligible loose storage
space if the Site requires one. Check the Holdings tab or the box details to see the result.
A Site can prohibit loose storage or boxes. A slot accepts one box.

For a child, clear the assigned location and box to use the containing aggregation’s
assigned location. Clear the current location and box to use its current location.
Each location selector names the location the child will use. For a root aggregation,
select **Clear this location** to remove an explicit location.
**Missing** requires a reason. **Outside registered spaces** requires active custody.
Review the affected items before saving. A separately stored child stays in place unless
the user selects it to accompany the parent. A record displays its containing aggregation's
effective address. A box code identifies a container. A full address identifies its space.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-01, SPM-03 and SPM-04 | [Placement commands](../backend/services/api/physical_placement.py), [box checks](../database/migrations/137_physical_box_placement.sql) and [aggregation checks](../database/migrations/138_physical_aggregation_locations.sql) | [Storage tests](../backend/services/api/tests/test_physical_placement.py) cover home reservations, competing placements, packing, inherited locations, separate children, Site access and protected counts. |
| SPM-04 and SPM-06 | [Migration procedure](../database/README.md) and [generator location resolution](../backend/services/api/code_generation_creation.py) | [Upgrade rehearsal](../backend/services/api/tests/test_physical_location_upgrade_review.py) and [generator tests](../backend/services/api/tests/test_code_generator_text_sources.py) cover ambiguous text, missing values, different addresses, changed addresses and issued codes. |
| SPM-11 to SPM-13 | [Holdings and Site history](../backend/services/api/physical_spaces.py) and the destruction confirmation trigger in migration 138 | [Physical confirmation](../backend/services/api/tests/test_disposition_physical.py) and [collection report](../backend/services/api/tests/test_disposition_physical_presentation.py) cover released capacity, surviving holdings and frozen reports. |
| SPM-03, sections 4.3 and 11.1 | [Box capacity](../backend/services/api/physical_spaces.py), [authorized groups](../backend/services/api/physical_holdings.py), [box contents](../backend/services/api/physical_placement.py) and [Holdings controls](../frontend/webui/physical_holdings.py) | [Placement tests](../backend/services/api/tests/test_physical_placement.py) check empty, restricted and full boxes. [UI tests](../frontend/webui/interaction/tests/test_physical_space_editors.py) check group paging and access messages. [Browser scenarios](../tools/webui_browser_spaces.py) exercise placement and packing in English and Arabic. The [large fixture](../tools/physical_space_performance.py) checks authorized pages and their response times. |

### Boxes tab on 18 December 2026

Use the API and WebUI together for revision 1.19, section 4.3 (SPM-03 and
SPM-06). This change needs no database migration.

The [directory query](../backend/services/api/physical_holdings.py) applies
the existing box access rules. It returns the total and the requested page.
For code and address order, it checks membership only for the selected page.
For capacity order, it checks membership for all matching boxes before it
selects the page. It counts a member in its assigned box once. If a member
is away, the assigned box retains one reservation. A restricted row has
no numeric capacity values. The full indication uses all members.

The [Boxes tab](../frontend/webui/physical_box_directory.py) uses the
[box illustrations](../frontend/webui/static/physical-spaces/box-directory.svg).
It uses a proportional bar for more than 12 positions. The
[browser](../frontend/webui/physical_space_browser.py) retains the submitted
query, page and order when it refreshes the list. The catalogues add 11
`spaces.ui.directory_*` keys. The Arabic drafts need review.

The [API tests](../backend/services/api/tests/test_physical_placement.py)
check membership, restrictions, addresses, access and order. The
[interaction tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
check page selection, capacity and refresh after a change. The
[Chrome checks](../tools/webui_browser_spaces.py) cover English and Arabic
at desktop and phone widths. See the
[benchmark report](verification/box-directory-2026-12-18.md).

### One review for packing on 19 December 2026

[Revision 1.21, section 5](../specs/physical-records-and-space-management.md#pack-an-aggregation-in-a-box-that-awaits-placement)
applies to SPM-04. The [picker](../frontend/webui/aggregation_location_picker.py)
sets the proposed current box on the form. It opens **By box** for an
aggregation already in an unplaced box. A registration creates a box and
returns to the picker. **Select this box** does not save a movement.
The [box illustrations](../frontend/webui/physical_box_directory.py) show
the known state. The closed box protects a restricted count.

The [movement dialog](../frontend/webui/aggregation_movement_dialog.py)
uses the reason policy from the preview. Routine packing goes directly
from review to **Save**. The server checks the effective home again at save.
**Back** keeps any note and discards the review token. The next review
includes the latest [child selection](../frontend/webui/aggregation_child_selector.py).
The existing API checks the token, versions, access and capacity on save.
The change requires a WebUI restart for a running server without automatic
reload. It has no new route or database migration.

The English and Arabic catalogues add seven keys in the `spaces.ui` group.
The keys are `loc_change_box`, `loc_select_box`, `loc_select_box_hint`,
`move_child_stays`, `move_records`, `move_saved` and `move_unsaved`.
They retire `loc_pack`, `loc_pack_now`, `loc_pack_notice`, `loc_confirm_pack`,
`loc_review_pack` and `loc_staged`. Review the new Arabic drafts before
publication. Use the normal catalogue synchronization to keep translation
history for retired keys.

The [interaction checks](../frontend/webui/interaction/tests/test_physical_space_editors.py)
cover the proposed values, unchanged home, child selection, second review
and single write. The [browser check](../tools/webui_browser_spaces.py)
checks the absence of the reason field and the saved metadata in English
and Arabic. For the earlier behavior, see the
[verification report](verification/packing-review-2026-12-19.md).

### Move children between unplaced boxes on 19 December 2026

Use the API and WebUI together for revision 1.20, section 5 (SPM-04).
This change does not require a database migration.

The [location picker](../frontend/webui/aggregation_location_picker.py)
sets the proposed box. The [child selector](../frontend/webui/aggregation_child_selector.py)
sends `destination_box_id` to the existing `accompanying-options` route for
a move between two boxes that await placement. The
[placement API](../backend/services/api/physical_placement.py) checks the
parent, destination and source boxes. It checks each child's access before
the count and page selection. It excludes children in the destination box
and children that inherit the current location. The response includes the
parent's source box and the current box of each eligible child on the page.

The [movement dialog](../frontend/webui/aggregation_movement_dialog.py)
shows both boxes and the confirmed children. The API checks the same selection
rules at review and save. A failed check cancels the complete change.
The catalogues add `spaces.ui.move_children_box_help` and
`spaces.ui.move_children_box_choose`. Review the Arabic drafts before publication.

The [API tests](../backend/services/api/tests/test_physical_placement.py)
cover separate boxes, inherited locations, a full destination and loss of access.
The [interaction tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
check selection, review and a change of destination. See the
[performance report](verification/unplaced-children-2026-12-19.md).

### Child movements and aggregation labels on 18 December 2026

Use the API and WebUI together for revision 1.18. These changes do not
require a database migration. Keep the active identifiers. You do not need
to issue new identifiers when you print replacement labels.

For SPM-04, the [placement API](../backend/services/api/physical_placement.py)
uses the [batch access check](../backend/services/api/dashboard_visibility.py)
before it counts or pages the eligible children. The first page supplies
the source space, the count and up to four rows. The
[child selector](../frontend/webui/aggregation_child_selector.py) uses this
page when it opens. It keeps a separate selection until the worker confirms
it. The [movement dialog](../frontend/webui/aggregation_movement_dialog.py)
sends the selected IDs and versions for review and for the final change.
An inherited location follows its parent without a separate selection.

For SPM-06, the [label API](../backend/services/api/physical_scan_labels.py)
omits location data from the aggregation label. The
[print dialog](../frontend/webui/physical_scan_workbench.py) uses the same
sheet for the A4 preview and print output. The label does not store a copy
of the current placement. A scan still resolves the active identifier.

The [placement tests](../backend/services/api/tests/test_physical_placement.py)
check access, order, counts, stale selections and movement. The
[scanning tests](../backend/services/api/tests/test_physical_scanning.py)
check the label before and after placement. The
[dialog tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
check selection across pages, cancellation, review, a change of destination
and the four copies on the print sheet. See the
[performance procedure](physical-space-release.md#space-performance-check-after-each-change)
for the separate permitted and denied requests. The
[verification record](verification/child-movement-2026-12-18.md)
includes the browser checks and the measured response times.

### Location metadata and box access on 18 December 2026

SPM-04 and SPM-11 apply to each location separately. The
[aggregation detail read](../backend/services/api/main.py) returns
`can_view_current_box` and `can_view_assigned_box`. It checks both visible
direct box IDs in one [directory access query](../backend/services/api/physical_spaces.py).
An aggregation without visible boxes needs no box access query.

[Aggregation](../frontend/webui/aggregation_details.py) and
[record](../frontend/webui/record_details.py) details use the authorized source
of each location. The [metadata control](../frontend/webui/physical_location_controls.py)
uses the number from that source only if its address still agrees. The
[box dialog](../frontend/webui/physical_space_browser.py) reads the box and its
first page of visible members on demand. The API checks access again for both
requests. No migration or new privilege is necessary.

The [API tests](../backend/services/api/tests/test_physical_placement.py) check
packing, receipt, separate Site grants, redaction and denied access. The
[interaction tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
check inherited locations and repeated reads. The
[placement scenario](../tools/webui_browser_spaces.py) checks keyboard access
and field direction in English and Arabic.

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
**Bulk assignment**. If the Site has boxes that await placement, select **More
assignment options** for the complete form. Select a source and its location criterion, or select the
individual boxes and aggregations. **Both locations** selects items whose current and assigned locations are both in the source. Choose **Move now**, **Reassign home**, or
**Relocate permanently**. Permanent relocation requires physical confirmation.

Select an area and use **Preserve relative positions** or **Recommend
available spaces**. You can also select a destination for each item or map
the source branch to a destination branch.
For **Recommend contiguous spaces**, select a Site or a branch in that Site. Select one
of the suggested runs to see the exact addresses, box assignments, and capacity. Review the changes. The preview shows current and assigned locations, affected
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
| Missing reason, delivery or return location, recipient details, delivery notes, contact text, and scan contents | Remove from the destroyed unit's payload. Store these values in named operational fields. Keep free text out of the permanent event header and out of retained disposition justification fields. |
| Box, request, and scan evidence | Identify the affected aggregation on each item entry. Apply the same projection to that entry in every linked history. Use one event for item and global views. A shared event must preserve the entries for the other items. |

Physical destruction confirmation affects storage before final destruction. Verify
both stages separately. Check retained-history access on each view and deny protected
details when a reader lacks access to any referenced content.

## Phase 5. Labels, inventory, and scanned movements

Open a published Site or one of its spaces. Open **Properties** and select **Scan physical holdings**.
Select an operation or reopen one of your recent sessions. Closing the window preserves staged scans.
**Cancel this operation** closes the session without changing a location. The server checks the signed-in
user and Site access again whenever a session opens.

### Illustrated movement and inventory dialogs, 17 December 2026

See the [scanner checks](verification/physical-scanner-2026-12-17.md) and
[operator instructions](physical-space-operations.md#use-a-scanner).
The [workbench](../frontend/webui/physical_scan_workbench.py) keeps one scan field for
consecutive keyboard inputs. It creates a session on the first submission. Each input
has a separate event ID. A retry uses the original event ID. The confirmation has its
own command ID.

The [badge service](../backend/services/api/physical_scan_labels.py) stores the
UUID in `physical_scan_labels.identifier`. The row has `kind = 'worker'` and
`entity_id = users.id`. It permits one active identifier for that account.

The [scanner views](../frontend/webui/physical_scan_views.py) show the active step,
mode or scope, results, review, and receipt. The
[illustrations](../frontend/webui/static/physical-spaces/scanner.svg) load when the
worker opens the scanner. The [inventory query](../backend/services/api/physical_inventory.py)
counts each outcome from the same authorized rows as the evidence page.

The [scanner API](../backend/services/api/physical_scanning.py) requires
`physical_confirmed` for a permanent move. A missing value defaults to false.
The [group assignment](../backend/services/api/physical_bulk.py) uses the selected
packed box for both locations in this mode. It preserves the actual location of
an absent member. These changes use the existing tables and permissions.

### Scanner coverage by requirement

The [worker badge checks](verification/worker-badges-2026-12-17.md) cover SPM-06
in [User details](../frontend/webui/worker_badges.py) and in the scanner. Both
use the [label register](../backend/services/api/physical_scan_labels.py).
The [administration routes](../backend/services/api/worker_badges.py) check
`identity.users.administer`. The history route checks `audit.view`. The
active label and its version are checked under the same transaction lock as
first issue. The change uses the existing label and event tables.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-06. Identify a space, aggregation, box, or worker | The label register maps an opaque identifier to one entity. Space labels show the full address. Box labels show the permanent box code and scan identifier. Box details show the current and assigned addresses. QR and Code 128 encode the same value. A worker prints their own badge. A retired identifier cannot resolve again. | The label tests decode both symbols independently, check all four box-label copies, reprint a label, replace a box, retire a space identifier, and reject a different worker's badge. |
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

## Phase 6 — Physical requests

Open **Physical requests** in **Records management**. Use **My requests** for
items you requested or expect to receive. Use **Staff queue** for the Sites at
which you manage, approve, fulfil or inspect requests. Each row is a request.
Search and paging apply only to items the signed-in user can view.

### Request page access, 28 December 2026

Revision 1.57 covers SPM-09 and SPM-13. The
[request details query](../backend/services/api/physical_requests.py)
uses the [batch access rules](../backend/services/api/dashboard_visibility.py)
for the items and physical units on a page. It checks the requester and
recipient against their own permissions. It shares Site and address
checks for that page. A receipt selection still returns all selected IDs
and versions. Only the visible items need full details.

The query selects possible advance bookings before it looks up earlier
loans. A delivered item cannot start this lookup. The
[group tests](../backend/services/api/tests/test_physical_request_groups.py)
compare the page decisions with individual checks. The
[booking tests](../backend/services/api/tests/test_physical_advance_booking.py)
check the earlier loan, its protected link and the upgrade with active custody.
See the [release checks](physical-space-release.md#advance-booking-performance).

### Approval by the requester, 23 December 2026

Revision 1.36 changes rule 7 for SPM-09, SPM-10 and SPM-11.
The [shared notice](../frontend/webui/physical_request_views.py) uses the
requester identity for both approvals. The single item form, group review
and extension form show one notice in the working language. They send
the decision without an explanation. The API still checks the effective
role, Site, permissions and each item.

[Migration 163](../database/migrations/163_physical_self_approval.sql)
changes only the explanation check. The existing history event records
the actor and the self-approval flag for each item. See the
[verification record](verification/physical-self-approval-2026-12-23.md).

### Advance approval, 23 December 2026

Revision 1.35 applies to SPM-09 and SPM-10.
[Migration 162](../database/migrations/162_physical_advance_booking.sql)
checks the active custody of the same physical unit. The approval check
accepts a future period that starts at or after the earlier allocation end.
The exclusion constraint still prevents overlapping reservations. The
picking check requires a storage location and no outstanding custody.

The [request service](../backend/services/api/physical_requests.py)
and the [group service](../backend/services/api/physical_request_groups.py)
use the same database function. The initial staff selection includes
eligibility for review. Only the visible page can contain links to earlier
items. The service checks access to these items together. The
[request view](../frontend/webui/physical_request_views.py) checks access
again through the item service when a user opens the link.

See the [service tests](../backend/services/api/tests/test_physical_advance_booking.py)
and [verification record](verification/physical-advance-booking-2026-12-23.md).

### Request explanations, 23 December 2026

Revision 1.34 applies to Phases 6 and 7. Use the
[28 rules](../specs/physical-records-and-space-management.md#explanations-for-physical-requests)
for SPM-09 to SPM-13. The [WebUI](../frontend/webui/physical_request_views.py)
uses the action, requester, state and deadlines to select a question.
The form omits the field for routine work. A reviewer can add a note to
a date proposal or referral. An extension request can include a note.
For a request to change approved dates, the server uses one known cause
for the selection or requires the worker to give one.

The [decision service](../backend/services/api/physical_requests.py),
[recipient service](../backend/services/api/physical_request_groups.py)
and [loan service](../backend/services/api/physical_loans.py) check the
command again. Each selected item uses the same answer. Store a null
value when there is no answer. An earlier client can still send its
explanation. A review and a decision have separate events. Keep the
answer with the decision. For dispatch and reshelving, the location
event identifies the request, operation and line.

[Migration 161](../database/migrations/161_physical_request_explanations.sql)
keeps earlier values and adds a check on the request line. No privilege
or custody transition changes. See the
[verification record](verification/physical-request-explanations-2026-12-23.md).

### Return requests and extension rejection, 22 December 2026

For SPM-09, SPM-10, SPM-11 and SPM-13, the
[loan form](../frontend/webui/physical_loan_dialogs.py) and
[request details](../frontend/webui/physical_request_group_views.py)
use the same action rules. The [deadline view](../frontend/webui/physical_extension.py)
uses the calendar with a clock for the deadline that stays in effect.
Only an extension decision shows a proposal. The form keeps a separate
draft for each action, item selection and set of versions.

The [inspection route](../backend/services/api/physical_request_groups.py)
accepts `recall`, `reject_extension` or the default `approve_extension` in
`action`. It checks the full selection before each page. PostgreSQL groups,
filters, sorts and selects the page. The [handling command](../backend/services/api/physical_loans.py)
checks the locked items. [Migration 160](../database/migrations/160_physical_return_requests.sql)
and the fresh schema enforce the transition rules.
See the [verification record](verification/physical-return-decisions-2026-12-22.md).

### Extension approval, 22 December 2026

For SPM-09, SPM-10, SPM-11 and SPM-13, the [approval dialog](../frontend/webui/physical_loan_dialogs.py)
uses a [deadline comparison](../frontend/webui/physical_extension.py).
It uses the open request for up to three items. Larger selections first
request a summary. The self-approval notice stays in place when the list changes.

The [group route](../backend/services/api/physical_request_groups.py)
`POST /api/v1/physical-requests/groups/{key}/extension-items` reads the
selected IDs and versions. It makes no change. PostgreSQL checks the
request, Site, permissions and proposal before it filters or sorts items.
The response has up to three deadline groups and, on request, five items.
The item ID resolves equal sort values. Each new search starts on page one.
The dialog ignores results from earlier searches and closed dialogs.

The handling command receives the selection without an approval reason.
See the [verification record](verification/physical-extension-approval-2026-12-22.md).

### Delivery window in Request details, 22 December 2026

For SPM-09 and SPM-10, [the delivery controls](../frontend/webui/physical_delivery_window.py)
use the same time limits as the dispatch form. The dialog checks the clock
every two seconds. It changes the affected text and actions without a new
API call. Closing the dialog stops the timer.

For SPM-11, the [group query](../backend/services/api/physical_request_groups.py)
checks for different dispatch times across the visible items before pagination.
The [group dialog](../frontend/webui/physical_request_group_views.py) uses
the recorded times. The existing decision route checks each selected version
and the worker's access. See the [verification record](verification/physical-delivery-window-2026-12-22.md).

### Picklist and delivery dates, 22 December 2026

For SPM-09 through SPM-13, see [the release checks](verification/physical-picklist-2026-12-22.md).

| Control | Implementation | Verification |
| --- | --- | --- |
| Picklist and scan | [The group API](../backend/services/api/physical_request_groups.py) checks the request and selected versions. PostgreSQL orders the stops and finds the page for a scanned number. The [picklist](../frontend/webui/physical_picklist.py) keeps the checked IDs across five-item pages. | [Group tests](../backend/services/api/tests/test_physical_request_groups.py) and the [50-item fixture](../tools/physical_space_performance.py) check access, scans and order. |
| Print | The [renderer](../backend/services/api/physical_picklist.py) checks the [Word template](../templates/physical-requests/README.md) and fills it. The API releases the database connection during conversion. It checks the worker, selection and print data again before it returns the PDF. | Group tests check A4 size, custom text, invalid fields, access loss and stale versions. [Browser checks](../tools/webui_browser_spaces.py) open the PDF from each interface. |
| Timing and date changes | [Date controls](../frontend/webui/physical_dispatch_dates.py) show the local times. The [loan API](../backend/services/api/physical_loans.py) checks the dispatch time. [Migration 159](../database/migrations/159_physical_request_dates.sql) permits the worker to send a suggestion for review. | [Interaction tests](../frontend/webui/interaction/tests/test_physical_request_groups.py) check time limits. Group tests cover two items, a stale version, acceptance, new approval and dispatch. |

### Review in request details, 21 December 2026

Revision 1.28 covers SPM-09, SPM-11, SPM-12 and SPM-13.
The [group view](../frontend/webui/physical_request_group_views.py) keeps
the page and selection. The [decision form](../frontend/webui/physical_request_review.py)
keeps one answer when necessary. The [group routes](../backend/services/api/physical_request_groups.py)
return only visible details for the page. Staff can request up to 100 review
references at a time. Each reference has the version and the data necessary
to determine the permitted actions. The server checks each item again before
it records the start and the decision in one transaction. Existing requests
under review keep their history. There is no schema change.

The [API tests](../backend/services/api/tests/test_physical_request_groups.py)
check access, joint confirmation, stale versions and rollback. The
[interaction tests](../frontend/webui/interaction/tests/test_physical_request_groups.py)
check a 50-item selection and cancellation. The
[browser checks](../tools/webui_browser_spaces.py) cover both languages.
See the [verification record](verification/physical-request-review-2026-12-21.md)
and [Process a request](physical-space-operations.md#process-a-request).

### Grouped requests, 21 December 2026

[Revision 1.27](../specs/physical-records-and-space-management.md#8-requests-loans-delivery-and-return--spm-09)
retains the original creation wizard. The [group routes](../backend/services/api/physical_request_groups.py)
select visible requests and items, resolve common approvers and order picklists.
The [group view](../frontend/webui/physical_request_group_views.py) shows the
eligible count for each action. [Migration 158](../database/migrations/158_physical_request_groups.sql)
limits the recipient actions on a loan. See the
[verification record](verification/physical-request-groups-2026-12-21.md) for
SPM-09 through SPM-13.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-09, online requests | A header identifies the requester. Each item has its own recipient, purpose, delivery instructions, period, state, and version. The item selector checks view and request access. Submission checks the recipient. | Request API tests cover selection, direct IDs, multiple items, and partial decisions. |
| SPM-09, availability | Each line identifies the aggregation a worker must retrieve. An accompanying child uses the parent's physical unit. A child with its own placement uses a separate unit. The database prevents overlapping approved periods for one unit. | Two reviewers try to approve competing lines at the same time. Tests also cover a separately stored child and an accompanying child. |
| SPM-09 and SPM-11, decisions | A Site manager can review, propose dates, refer, approve a routine line, or reject it. Only the requester can accept proposed dates. A manager can refer a line to one eligible person or to all eligible people at the Site. A change to the recipient, period, or item requires another decision. A previously referred line requires another referral. | Tests cover named recipients, access loss, the qualified governance exception, cancellation, rejection and a change after approval. |
| SPM-10, return terms | Approval records either a fixed deadline or the Site's loan duration in days. For the duration option, reserve through the end of the delivery window plus that duration. Phase 7 calculates the due time from actual dispatch. | The approval tests check the Site default, the fixed deadline, and the item's unchanged physical location. |
| SPM-10, notifications | Each request event writes the intended deliveries in the same transaction. The messaging worker sends them through the in-app message service. It checks access again at delivery and retries pending deliveries. | The notification test checks recipients, stored messages, and replay. |
| SPM-12, history and destruction | Each decision writes an aggregation event for the item and the global Audit Trail. It records the actor, any explanation, line version, and agreed terms. The request access rule also applies to the event. Final destruction removes the operational line and its notices. The existing finalizer reduces the event to the permitted facts. | The access tests check a signed-in person outside the Site scope. The destruction tests check physical confirmation and final destruction. |

### Return dates in the queues and the item dialog, 21 December 2026

For SPM-09 and SPM-10, the [request API](../backend/services/api/physical_requests.py)
returns `return_at`, `approved_deadline`, and `approved_days` with `due_at` and
`overdue` on each authorized page. The existing `due_at` sort uses the displayed
date. PostgreSQL puts undated items last and uses the item ID for equal values.
The result has no additional request per row.

The [return date display](../frontend/webui/physical_return_date.py) supplies
the [queue cells](../frontend/webui/physical_request_views.py) and the
[item dialog](../frontend/webui/physical_request_screen.py). The calendar uses
the same time zone as the text. Before dispatch, a duration uses a day count.
The [loan service](../backend/services/api/physical_loans.py) still sets the
deadline at dispatch and updates it on approval of an extension. Receipt ends
the active indicator.

SPM-13 uses the same paged table for both screen sizes. The standard table
can wrap text in a cell. It cannot move the date cells below the title.
The grid option replaces the table headings and the selection column.
The [queue layout rules](../frontend/webui/app.py) apply to the physical
request table only. They use the available table width. The sort controls,
row actions and staff checkboxes stay in the same table. See the
[verification record](verification/physical-request-return-dates-2026-12-21.md).

### Request page and selectors, 16 December 2026

SPM-09 uses [the queue](../frontend/webui/physical_request_screen.py),
[the request form](../frontend/webui/physical_request_wizard.py) and
[the selectors](../frontend/webui/physical_request_picker.py). The form uses the
classification browser from record creation and the organization browser from role
assignment. The organization browser requires `organization.browse`. The active user
search also matches the username in the email address. The first selection uses the
session user for a new request and the stored recipient for an amendment.

The [request API](../backend/services/api/physical_requests.py) returns the publication
indicator and the two scope counts with the queue page. The item selector retains
its eligible-only default. The request form asks for unavailable matches and their
reasons. It pages branches separately. The full search uses five results per page.
The API checks item access for the requester before it checks recipient eligibility.
The [visibility queries](../backend/services/api/dashboard_visibility.py) use the same
view checks for people with the same set of current roles. The query returns one
eligibility result per person. It does not return a list of restricted items.
The selection check makes no change to a request.
Submission repeats the checks in the write transaction. No schema change is necessary.

The [API checks](../backend/services/api/tests/test_physical_requests.py) cover the
search fields, access changes, branches, and unavailable items. The
[browser workflow](../tools/webui_browser_spaces.py) checks English and Arabic from
selection through reshelving. The [large fixture](../tools/physical_space_performance.py)
checks selector pages, queue filters, and denied calls.
The [interaction tests](../frontend/webui/interaction/tests/test_physical_request_picker.py)
check amendments, late responses and changes to the selected items. See the
[verification record](verification/physical-requests-2026-12-16.md) for the results
and performance measurements.

### Referral and decision checks

The [request API](../backend/services/api/physical_requests.py) checks the
manager's access to the request and to the Site. The approver list and the
database write use the same eligibility function. The database records the
people, roles, sender, time and reason at referral. The application checks
current authority before a listed person can decide. An earlier referral
without a list retains Site approval. The upgrade sends no new messages.

Migration 156 limits the location record check to approval. Cancellation
and rejection skipped the location lookup but the database could still try
to read the empty record. A new connection could fail before the change
was saved. Migration 157 keeps this correction. See the
[verification record](verification/physical-request-referral-2026-12-21.md).

### Upgrade and activate notifications

Apply migration `141_physical_requests.sql` after migration 140. A fresh
installation uses the canonical schema and baseline. The migration requires no
conversion of existing boxes, placements, scanner labels, or disposition data.

The [fresh installer](../tools/initialize_database.py) registers 41 types. These include
28 physical request types and six Site types. It installs the messaging privileges.
It creates no users or active versions.
The [first administrator command](../backend/services/api/manage_auth.py) accepts
`--activate-physical-request-notifications` and `--operational-owner` together.
The option publishes 56 templates and activates the 28 versions in the same
transaction as the administrator account.

For an upgrade, continue through migrations 156 and 157. Follow the
[notification setup procedure](../database/seeds/README.md#notification-installation).
Use `--register-only` and the administrator ID to register all types
and keep the activation settings. To register missing types and activate
the standard templates for types without a saved version, run this command.

```sh
backend/services/api/.venv/bin/python -m tools.configure_notifications \
    --feature physical-request --administrator-id USER_ID --operational-owner "Archive operations"
```

Replace `USER_ID` with the authorized administrator's ID. The utility preserves
active configurations, disabled versions and drafts. Use Notification Administration to
complete an existing draft. Until the message configuration is active, Wathiq
keeps pending deliveries. The stored standard message identifies the request,
explains the event and gives the next action in English and Arabic.
When a recipient opens the original delivery, the API checks access to that
item. The reading pane shows a live summary and opens that item in **Physical
requests**. It never adds the referral reason to the message. A copy or a
forward does not carry the live summary.

### Request history

The event prefix is `PHYSICAL_REQUEST_`. The actions are `SUBMIT`, `REVIEW`,
`QUEUE`, `PROPOSE`, `ACCEPT`, `REFER`, `APPROVE`, `REJECT`, `CANCEL`, and
`AMEND`. Replacing the item cancels the old line and creates a new line in the
same request and transaction. Both events use the same correlation ID. Each
line keeps its own protected text. The recorded self-approval flag identifies
a decision by a requester who held a qualifying information-governance role.

### Phase 6 verification on 10 December 2026

The Spaces performance fixture had 51,003 aggregations, 153,009 records,
105 Sites, and 56 request lines. One local client sent each paged query three
times. PostgreSQL 18.4 ran on macOS ARM64 without JIT. Other local tests ran
on the same host. All 451 Spaces samples met the three-second limit. The 84
request-selector and queue samples had a median of 0.016 s, a p95 of 0.021 s,
and a maximum of 0.068 s. The checks compare the complete sequence of IDs
across all pages. The sample file also contains the expected results and
execution plans for authorized, empty, and denied queries. See
`.runtime/search-performance/phase6-requests-final/space-tree.json`.

The separate general search run passed its result checks. Five responses
exceeded three seconds. This table gives the timings for each affected group.

| Search and sample size | Median (s) | p95 (s) | Maximum (s) | Samples above three seconds |
| --- | ---: | ---: | ---: | --- |
| Broad combined Global Search, 30 samples | 0.149 | 2.828 | 4.277 | First repeat, first page, 4.277 s |
| Browse child aggregations of parent 1, 330 samples | 0.148 | 0.465 | 6.926 | First repeat, offset 620, 6.9263 s |
| First Global Search page with 10 results, 3 samples | 3.298 | 3.550 | 3.550 | 3.2983 s, 3.0969 s, and 3.5504 s in repeat order |

The general timing check remains failed. See
`.runtime/search-performance/phase6-general/results.json`. Both performance
runners removed their databases. The English and Arabic catalogues contain
62 new messages. The local demo received 62 missing Arabic drafts. All 4,656
previous translations were preserved. The new drafts await human review.

The request and notification tests use the signed-in API. The upgrade test
starts with a populated Phase 5 Site and checks the same placement and scanner
label after migration. Chrome checks submission, review, the two queues, and
repeat navigation in English and Arabic. The physical destruction tests cover
both final destruction and termination after physical confirmation.
[Request API tests](../backend/services/api/tests/test_physical_requests.py) ·
[Populated upgrade test](../backend/services/api/tests/test_physical_request_upgrade.py) ·
[Destruction tests](../backend/services/api/tests/test_disposition_physical.py) ·
[Browser checks](../tools/webui_browser_spaces.py)

The combined request, physical disposition, and route policy run passed 48
tests. The populated upgrade passed separately. Chrome 158 passed all four
browser checks. See
`.runtime/webui-integration/490ce1413eaa46bb9dcb720b539f2b18/browser-results.json`.
Each runner removed its disposable database.

## Phase 7 — Dispatch and return

Open **Records management → Physical requests**. Open a request and select
the items for one action. Each confirmation changes the listed items in one transaction.
An item that remains in storage keeps its own status and has no dispatch deadline.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-03, SPM-04, SPM-09. Dispatch and custody | Pick the item. At dispatch, Wathiq checks the delivery window, the approval, physical existence, and the access of the worker, requester, and recipient. Dispatch sets the current location to Outside registered spaces and removes current box membership. The assigned location and box stay reserved. The item, its inheriting children, and their records can show the current custodian, outside destination and last confirmed space. | The [loan tests](../backend/services/api/tests/test_physical_loans.py) check separate dispatch dates, a fixed deadline, failed delivery, custody, a changed home, and return to a deactivated home. |
| SPM-05, SPM-06, SPM-08. Selection and scanning | **Start or resume scanning** opens the saved work for the signed-in worker, selected lines, and action. Scan the items and the worker's badge. For delivery, verify each recipient. For receipt, scan only the items and your badge. For reshelving, scan the assigned location, the box if applicable, and the items. Repeat for each destination. Scan your badge. Review the selection and confirm it. Wathiq checks the labels, item versions, access, and home again. | The scanner tests check interrupted sessions, duplicates, wrong labels, an omitted box, retries, and the worker's identity. The [browser check](../tools/webui_browser_spaces.py) takes an English manual loan and an Arabic scanned loan through reshelving. |
| SPM-09, SPM-10. Receipt and reshelving | The [return dialogs](../frontend/webui/physical_returns.py) keep checks across pages. The [request service](../backend/services/api/physical_request_groups.py) checks access and versions before it searches or groups items. It returns up to four destinations and five item details. | See the [receipt and reshelving checks](verification/physical-receipt-reshelving-2026-12-22.md) for manual checks, scanning, partial selection, custody, and the large batch. |
| SPM-09, SPM-10. Deadline and return | Dispatch stores a deadline for each line and a copy of the Site reminder settings. A fixed approved deadline takes precedence. Otherwise, the approved duration starts at dispatch. Record the next action for a failed delivery. Staff can recall an item or propose an extension. An approved extension replaces the previous deadline and its pending reminders. Receipt transfers custody and stops borrower reminders. A separate confirmation restores each verified item to its assigned home and box. | The [handling commands](../backend/services/api/physical_loans.py) and [scheduled notices](../backend/services/api/physical_request_notifications.py) have tests for partial returns, retained box reservations, access loss, notification delivery, and repeat processing. |
| SPM-11, SPM-12. Access and evidence | Workers need the fulfil privilege, the Site grant, and the aggregation fulfil permission for both the requested item and its physical unit. A location change also requires the location privilege, grants, and permissions. Each handling action records the worker, line and any explanation in event history. The scanner also records observation and confirmation evidence. Final destruction removes the operational details and retains the permitted event facts, including whether custody was outstanding. | The [physical destruction tests](../backend/services/api/tests/test_disposition_physical.py) check destruction after approval and during a loan. The loan tests check denied access and transaction rollback if the audit event fails. |
| SPM-13. Upgrade | Apply migration 142 to a database at the Phase 6 schema version. Configure the additional in-app message producers and templates with the existing physical-request deployment procedure. | The [upgrade test](../backend/services/api/tests/test_physical_request_upgrade.py) preserves an approved request, its return terms, a scanner label, and a stored item's home. |

The Site settings control the reminder days, overdue interval, and escalation interval.
The defaults send reminders three days and one day before the deadline, at the deadline,
and daily after it. The default escalation interval is seven days. Wathiq checks current
access before message delivery and sends one notice per person for each occurrence.
**Receive return** records the worker and receipt time on the request line.
It uses the active custody record for the temporary place. The optional
`staging_area` replaces `taken_to`. An empty value clears the external destination.
The line receipt time stops the reminders. The custody record stays open.
**Confirm reshelving** checks the live location and box for each line before
it records placement. It clears the temporary place and closes custody.
An earlier receipt with a recorded storage location can still use this step.
A receipt must not contain a storage ID or box ID.

An authorized worker can receive an item after the borrower loses access.

### Phase 7 local checks

The Chrome check used a disposable database and exercised both writing directions.
English used manual confirmation. Arabic used Enter-framed item, space, recipient,
and worker scans. Both loans reached their assigned storage. The browser evidence is
in `.runtime/phase7-browser-acceptance/`.

The Spaces performance fixture returned the expected pages for an authorized reader and a
signed-in person outside the Site scope. The 48 loan queue and selector samples had a
median of 0.0095 seconds, a 95th percentile of 0.1215 seconds, and a maximum of
0.1974 seconds. Across all 499 Spaces samples, the median was 0.0068 seconds, the
95th percentile was 0.1108 seconds, and the maximum was 1.2789 seconds. Page IDs,
timings, query plans, and cleanup are in `.runtime/search-performance/phase7-final/`.

The general search fixture contained 51,003 aggregations and 153,009 records. It ran on
local macOS ARM64 with PostgreSQL JIT unavailable. The authorized reader's first
10-result Global Search page took 3.0142, 2.5587, and 2.1580 seconds across three
sequential samples. The median was 2.5587 seconds. The 95th percentile and maximum
were 3.0142 seconds. The first sample exceeded the three-second limit. The complete
report and host conditions are in `.runtime/search-performance/phase7-general/`.

## Phase 8 — Site export and import

An administrator opens **Export Site** on the Site. The administrator selects whether
to include security levels and whether to include the Contact User. To import, open
**Import Site** in the hierarchy browser, select the creating role, and upload the file.
Review the spaces, settings, and reference matches. Resolve missing values and code
conflicts. Select **Create Draft Site** to confirm. Cancel before confirmation to leave
the destination unchanged.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| SPM-16. Complete definition and privacy choices | The [version 2 format](../specs/site-definition-json.md) uses file-local references. The [transfer routes](../backend/services/api/site_transfer.py) read one consistent snapshot. They export only the listed fields. Local IDs, scanner labels, pseudo-spaces, holdings, and grants are excluded. | The [API tests](../backend/services/api/tests/test_site_transfer.py) check all four privacy choices and transfer a published Site with a placed box to another disposable database. The destination receives the same definition, fresh identities, and no holdings. |
| SPM-16. Resolve references and conflicts | The [file validator](../backend/services/api/site_transfer_format.py) checks the complete tree and settings. Each review page shows up to 25 spaces in the WebUI. Match security codes and account email addresses in the destination. Use the existing Site selectors to supply replacements. Import rechecks the file, mappings, role, and conflicting codes at confirmation. | The API tests change a destination reference after review. They check replacements, individual blank ceilings, security order, denied access, conflict resolution, invalid files, and file limits. The [browser checks](../tools/webui_browser_spaces.py) exercise review, cancellation, and confirmation in English and Arabic. |
| SPM-16. Atomic creation and history | Import uses the normal Site creation grants. It creates a Draft Site and preserves deactivation. It records local creation events, the file digest, and the import mappings. The operation ID connects the events. Repeating a confirmed request returns its original result. | The API tests reject an invalid placement in an imported Draft and reject the wizard after children exist. They check concurrent confirmations, repeat confirmation, and rollback after a child insert fails. |
| Upgrade | [Migration 143](../database/migrations/143_site_definition_transfer.sql) adds optional translations to spaces and hierarchy definitions. Existing Site data does not require a mapping or a rewrite. No new privilege, scheduled job, or environment setting is required. | The [populated upgrade test](../backend/services/api/tests/test_site_transfer_upgrade.py) compares the existing Site's label, version, settings, and grants before and after migration. |

Use the [Spaces benchmark](../tools/physical_space_performance.py) to repeat the import
review measurements. It checks the order and size of each page, exact external-reference
matches, denied access, and the first and last pages of a 50,000-space file.

### Phase 8 local checks

The Spaces performance check ran on local macOS ARM64. One signed-in client sent
sequential 25-row review requests. Other disposable checks ran on the same host.

| Check | Samples | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Review the 206-space Site, including three access denials | 30 | 0.0216 s | 0.0351 s | 0.0405 s |
| Review the first and last pages of a 50,000-space file (10,267,162 bytes) | 6 | 1.3318 s | 1.5652 s | 1.5652 s |
| All Spaces checks in the same run | 535 | 0.0221 s | 0.3261 s | 1.5652 s |

No Spaces sample exceeded three seconds. The report includes the expected page
IDs, response times, query plans, host conditions, and database cleanup in
`.runtime/search-performance/phase8-spaces/`.

The [large Site check](../backend/services/api/tests/site_transfer_scale_case.py)
also confirmed a Site with 50,000 spaces and a separate security selection for each
space. The confirmation took 30.09 seconds. The test counted all 50,000 spaces and
their 50,000 local creation events. These measurements describe the previous
synchronous implementation. Revision 1.6 removes the fixed space count and export
size limits. The number of spaces in a transfer includes the Site itself.

The final transfer, authorization registry, and translation suite passed all 51 tests.
The populated upgrade and the 50,000-space creation test also passed. The Chrome
check downloaded a real Site file, tested cancellation, and opened the new Draft.
English used automatic reference matches. Arabic supplied both blank references.
The browser evidence is in `.runtime/phase8-browser-release/`. The catalogue has
40 new English messages and 40 Arabic drafts for review. No translation was published
to a persistent database.

The separate [general search check](physical-space-phase8-search-check.md) returned
the expected results and failed its timing check. Of 1,566 requests, 24 took more
than three seconds. The longest took 7.5962 seconds. Other disposable checks ran
on the same host. No general search code was changed as part of this phase.
All test databases were removed. No migration was applied to the demo database.

## Phase 9 — Release rehearsal

See the [release ledger](physical-space-release.md) for results and the
[operator guide](physical-space-operations.md) for installation and recovery.


## Site levels and addresses

[Migration 146](../database/migrations/146_site_owned_levels.sql) gives each Site its own
levels. The Site code starts the address. Each remaining code identifies a child of the
preceding space. The wizard uses this Site’s levels. The creating role and Site grants stay
the same. See the [upgrade instructions](../database/README.md#site-levels-and-addresses)
and the [Site file format](../specs/site-definition-json.md).

The [Site tests](../backend/services/api/tests/test_space_setup.py) check independent edits,
access, the empty Site wizard, and deletion. The [populated upgrade test](../backend/services/api/tests/test_site_owned_levels_upgrade.py)
checks shared levels, duplicate codes, inherited deactivation, scanner IDs, and recorded
addresses. The [transfer tests](../backend/services/api/tests/test_site_transfer.py) check
version 1 input and version 2 export. The [placement tests](../backend/services/api/tests/test_physical_placement.py)
check selection when two Sites use the same shelf code.

The English and Arabic catalogues add `edit_site_levels`, `levels_effect`, and `site_code`
under `spaces.ui`. They retire `edit_hierarchy`, `hierarchy_code`, `hierarchy_name`,
`new_hierarchy`, `template_effect`, `transfer_hierarchy_code`, and `transfer_hierarchy_conflict`.
The three new Arabic values are drafts for review. No administrator export was promoted.

On 11 December 2026, the browser passed 20 Spaces checks and four file transfer checks
across English and Arabic. The release rehearsal transferred a Site between disposable
databases. The fresh and upgraded schemas matched.

The Spaces performance test used one client on macOS with PostgreSQL 18.4, 105 Sites,
100 rooms per Site, 51,003 aggregations, and 153,009 records. All 538 samples met the
three-second target. The median was 0.005 seconds, the 95th percentile was 0.068 seconds,
and the maximum was 0.726 seconds when rounded up to the next millisecond.
The local evidence is in `.runtime/site-levels-performance-final-146/`. All disposable
databases were removed.

## Change an existing aggregation to Digital

[Migration 147](../database/migrations/147_digital_medium_storage.sql) checks the
aggregation's own locations, boxes, and active loans. It checks custody for the
dispatched unit and the loan line for both the requested aggregation and the unit.
Receipt ends borrower reminders. Reshelving completes the return. The [operator
guide](physical-space-operations.md#change-an-existing-aggregation-to-digital) explains
how to complete the return and clear assignments.

The [medium-change tests](../backend/services/api/tests/test_digital_medium_storage.py)
cover current and assigned boxes, Missing, dispatch, receipt, reshelving, and concurrent
changes to custody and medium. The WebUI has separate English and Arabic messages for an
active loan and an explicit storage assignment. The two new Arabic entries are drafts
for review. No administrator export was promoted.

On 14 December 2026, the [release rehearsal](../tools/check_physical_space_release.py)
checked the block on an existing holding after upgrade. The fresh and upgraded schemas
matched. The runner removed both disposable databases.

## Pack a box before placement

[Migration 148](../database/migrations/148_transport_box_packing.sql) lets a worker
record the current box before it has a shelf or slot. The [operator guide](physical-space-operations.md#place-holdings-and-record-movements)
explains how to pack the box, receive it, and assign a permanent home.

The [placement tests](../backend/services/api/tests/test_physical_placement.py) check
current and assigned selection, inheritance, Site access, and two workers trying to
use the last place in a box. The [scanner test](../backend/services/api/tests/test_physical_scanning.py)
checks receipt of the box and its contents. The [release rehearsal](../tools/check_physical_space_release.py)
applied migration 148 to an existing database and compared its schema with a fresh installation.
The English and Arabic browser checks selected the same registered box for current
storage, checked the message for an unassigned home, and placed the packed box on a shelf.
The 15 new Arabic messages are drafts for review.

The [performance check](../tools/physical_space_performance.py) used one client,
105 Sites, and 100 rooms per Site. All 574 requests finished within three seconds.
The median was 0.009 seconds, the 95th percentile was 0.104 seconds, and the maximum
was 1.115 seconds. The local report is in `.runtime/search-performance/transport-box-picker-final/`.

### Register a box from the aggregation picker

The [picker](../frontend/webui/aggregation_location_picker.py) uses the same registration
command as Site holdings. The [placement tests](../backend/services/api/tests/test_physical_placement.py)
check the registration Site list, including access, publication, box policy, and security level.
The [dialog tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
check cancellation before registration and a retry with the same command ID.
The [browser checks](../tools/webui_browser_spaces.py) registered a box for current
storage and another box for an assigned home in English and Arabic. The local screenshots
are in `.runtime/inline-box-bilingual-final/`. A separate check opened the picker at
500 pixels in each language and verified that both choices fit. An earlier test that
resized the full application with several dialogs open reported a Chrome resize warning.
The movement saved in that test.

The performance check used one client on macOS with PostgreSQL 18.4, 105 Sites,
51,003 aggregations, and 153,009 records. All 592 requests finished within
three seconds. The median was 0.008 seconds, the 95th percentile was 0.117 seconds,
and the maximum was 1.102 seconds when rounded up to the next millisecond.
The local report is in `.runtime/search-performance/inline-box-registration/`.

The English and Arabic catalogues add `spaces.ui.assign_box_home`, `spaces.ui.clear_location_hint`,
`spaces.ui.inherit_hint`, `spaces.ui.mark_missing`, `spaces.ui.missing_reason_hint`, and
`spaces.ui.registration_hint`. All six Arabic entries are drafts for review. No administrator
export was promoted.

### Register a box before its receiving Site is known

A sending office can pack records before the archive confirms a shelf, a slot, or even
the receiving Site. Recording the box and its contents at dispatch lets staff identify
the shipment throughout transport. It avoids an invented Site or an incorrect shelf
in the event history.

Migration 149 adds an optional registering role. A box registered at a known Site
keeps its original Site. For a box registered before a Site is known, the registering
role controls access until the first storage placement. The worker still needs access
to each aggregation. The first placement checks the receiving Site and its contents
in the same transaction. It keeps the box code and scan identifier.

The box directory and both aggregation location pickers support registration. The
[placement tests](../backend/services/api/tests/test_physical_placement.py) cover role
access, retries, packing with zero Sites, an ineligible destination, and receipt.
The [browser checks](../tools/webui_browser_spaces.py) exercise registration and
open the label preview in English and Arabic. The migration check compared a new database
with a database upgraded to migration 149. Their schema definitions matched.

The catalogues add seven keys under `spaces.ui` for this workflow. They are
`boxes`, `box_code`, `no_boxes`, `before_site`, `register_box_unknown`,
`registering_role`, and `box_role_hint`. The existing `scan_retire_warning`
now explains what happens to each printed copy. The Arabic text for these
changes is ready for human review.

The Physical spaces landing page uses **Sites** and **Boxes** tabs. The empty
Sites view uses one new key, `spaces.ui.empty_site_setup`, in
`messages.en.json` and `messages.ar.generated.json`. The Arabic entry is a
generated draft for review. The catalogue update preserves all earlier entries
and their provenance.

The populated Sites view shows a selected space beside the tree. Select
any part of a row in **Boxes** to open the box details.
The [interaction tests](../frontend/webui/interaction/tests/test_physical_space_editors.py)
cover paging with an unsubmitted search, read-only box access, and separate
**Occupied** and **Reserved** labels. The [browser checks](../tools/webui_browser_spaces.py)
cover three Sites, keyboard access to box details, both location fields, and
the holdings layout on wide and narrow screens in English and Arabic.

The English catalogue and the Arabic artifact add `spaces.ui.box_registered_at`
and `spaces.ui.no_box_members`. Both Arabic entries are generated drafts for
review. This change preserves the existing translations and their provenance.

### Find a space or box

The Sites and Boxes tabs share one search field. The
[finder API](../backend/services/api/physical_finder.py) checks access before it
counts and pages matches. It uses the same Site and box access rules as the
directory. A scan resolves the active label and checks access to its item.
The [API tests](../backend/services/api/tests/test_physical_finder.py) cover
repeated codes, translated names, unplaced boxes, retired labels and denied access.
The [browser checks](../tools/webui_browser_spaces.py) open space properties
and box details with scanner input in English and Arabic.

The 15 December 2026 performance check used one local client, 105 Sites with
100 rooms each, and 263 boxes. It measured 45 finder requests over three
repetitions. The median was 0.124 seconds, the 95th percentile was 0.146
seconds, and the longest request took 0.330 seconds. All requests met the
three-second limit. The timings, expected results and query plans are in
`.runtime/finder-performance-20261215/space-tree.json`.


## Background Site operations, revision 1.6

[Migration 151](../database/migrations/151_space_wizard_operations.sql) adds the request
queue, transfer progress and temporary file blocks. The [worker](../backend/services/api/space_wizard_work.py)
uses a dedicated database connection. A lock on the operation ID prevents duplicate
workers. When the connection closes, PostgreSQL releases the lock and discards unfinished
changes. The next worker can restart the request from its saved inputs. The API saves
the result, audit events and notification request in the same transaction as the work.

- **SPM-14.** Wizard confirmation returns HTTP 202. Use the Site wizard status endpoint
  to check an operation. The worker inserts up to 2,000 spaces per batch. The insert
  trigger resolves each distinct parent path once for that statement. It writes one
  event per space. The count during creation measures work processed before commit.
- **SPM-16.** The [WebUI](../frontend/webui/physical_site_transfer.py) supplies
  `Prefer: respond-async` and an `Idempotency-Key` for export and confirmed import.
  Existing direct API clients can still request a synchronous result. Both paths use the
  same [transfer logic](../backend/services/api/site_transfer.py). The export cursor
  reads 1,000 spaces per batch from one snapshot. Import checks the size in blocks,
  validates the complete JSON model and resolves references before writing batches.
  The worker keeps the validated model in memory. Allow for this when increasing the
  shared upload setting. Delete upload blocks after success or failure.
- **Status and access.** Under `/api/v1/physical-spaces`, `GET /transfers` returns one
  page of the requester's transfers. Supply `operation_id` for a single operation.
  `GET /transfers/{operation_id}/file` streams a completed export. Each request checks
  current access. At completion the worker reads `SITE_EXPORT_DOWNLOAD_PERIOD_HOURS`
  from Settings and saves `download_expires_at`. The default is 24 hours. The download
  check uses this deadline even before the worker removes the expired blocks. The
  transfer history stays available. Site transfers and the completion message show the
  date, time, and time zone. The
  [message definitions](../backend/services/api/space_wizard_notifications.py)
  use the operation ID to prevent duplicate delivery. See the
  [installation steps](physical-space-operations.md).
- **Verification.** The [wizard checks](../backend/services/api/tests/test_space_wizard_work.py)
  cover interruption, concurrent requests, rollback, retry and access changes.
  The [transfer checks](../backend/services/api/tests/test_site_transfer_work.py)
  cover repeat submissions, expired files, authorization, the upload setting and notices.
  The [large Site check](../backend/services/api/tests/space_wizard_volume.py)
  verifies the full address, unique events and one transaction per completed tree.

## Box recommendations and location filters, 28 December 2026

Revision 1.58 uses one set of box and member IDs for recommendations.
The API checks movement rights for the selected items. It follows the
current location and assigned location separately. It checks access to
the affected contents before it returns a destination. The API checks
the selected run again at confirmation. The transaction and lock rules
for confirmation stay in effect.

Advanced Search revision 1.5 uses the visible location of an aggregation
for an empty location test on its records. An explicit hidden location
stops inheritance. The current location of a visible box that awaits
placement has a value. This state does not give the box a space ID.

See the [verification record](verification/bounded-reads-2026-12-28.md)
for the test cases, execution plans and timing results.
