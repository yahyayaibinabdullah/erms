# Operate physical records and Spaces

## Install or upgrade

For a new instance, use the [database installer](../database/README.md). For an existing
instance, check the migration ledger and the installed application version. Migration 134
is the prerequisite for Spaces. Keep a recoverable database backup, including event
history, before the maintenance window. Keep the API, WebUI, and workers on the version
that matches the database. Run the release rehearsal on disposable databases before an
authorized deployment.

The fresh installer registers all 41 notification types.
To activate their standard English and Arabic templates, use the
[activation options during first administrator setup](../database/seeds/README.md#notification-installation).
For an upgrade, use the following procedure.

1. Apply migrations 135 through 137 in order. They add Sites, permissions, boxes, and
   box placement. If old location text exists, prepare and publish the destination spaces
   before you map that text.
2. Run the [location review](../database/corrections/physical_location_upgrade_review.sql).
   Save all three results. They contain the counts, generator inputs, and original values
   with candidate addresses. Check the item, its medium, and its security level. A repeated
   shelf code can refer to different buildings or Sites.
3. For each non-null field, enter the aggregation ID, field name, exact original text,
   approved destination, reviewer, and reason in the [review table](../database/corrections/physical_location_reviewed_mapping.sql).
   Use a verified terminal space or Missing for a physical item. Supply a box when applicable.
   A digital-only item needs an explicit decision to clear the old text. If a value is
   unresolved, retain the source text and report and stop before migration 138.
4. Apply migration 138 during the maintenance window. It checks the mappings and converts
   the two location fields together. On failure, end the failed transaction, inspect the
   report again, correct the mapping, and retry. Keep the reviewed decisions with the cutover
   evidence. Check representative full addresses, Missing reasons, inherited locations, and
   issued generator values.
5. Apply migrations 139 through 144 in order. They add bulk assignments, scanning,
   requests, loans, Site transfer, and the seven Spaces privileges for `ALL_PRIVS`.
6. After migrations 145 and 146, apply [migration 147](../database/migrations/147_digital_medium_storage.sql)
   to enforce the storage and loan checks when a user changes an aggregation to Digital.
7. Apply [migration 148](../database/migrations/148_transport_box_packing.sql) to enable
   packing before box placement. Apply [migration 149](../database/migrations/149_box_registration_before_site.sql)
   to register and pack boxes before a Site is known. Apply
   [migration 150](../database/migrations/150_box_external_reference.sql) for external box
   references.
8. Wait for any earlier synchronous creation to finish. Apply
   [migration 151](../database/migrations/151_space_wizard_operations.sql).
9. Before you start the updated services, apply
   [migration 152](../database/migrations/152_site_export_download_period.sql).
   In the session for [migration 153](../database/migrations/153_site_export_deadlines.sql),
   set `app.user_id` to the ID of the authorized notification administrator who approved
   the update. Apply migration 153. It keeps the original deadlines for completed exports.
   It updates the standard English and Arabic success templates if no one changed them.
   For custom templates and pending drafts, check the instructions in the
   [Settings upgrade guide](application-settings-upgrade.md#site-export-download-period).
10. Apply [migration 154](../database/migrations/154_space_load_validation.sql).
    It replaces the function that checks the load of a space. It keeps the existing
    locations, reservations, capacity limits, and security rules. This change needs
    no service restart or server configuration change.
11. After migration 155, apply [migration 156](../database/migrations/156_physical_request_cancellation.sql)
    and [migration 157](../database/migrations/157_physical_request_referrals.sql).
    Check cancellation and rejection on a new database connection. Existing
    referrals keep the Site approval rules in effect before the upgrade.
12. Apply [migration 158](../database/migrations/158_physical_request_groups.sql)
    after migration 157. It updates the checks for group referrals and for the
    designated recipient. It keeps the existing requests, workers and deadlines.
13. Apply [migration 159](../database/migrations/159_physical_request_dates.sql)
    after migration 158. It permits workers to request new dates before dispatch.
    Install the [Word picklist](../templates/physical-requests/README.md) on
    the API server. Check the [Python and Writer workers](deployment.md#libreoffice-conversion-pool).
    Use two of each by default. Restart the API after a limit change.
    Check the first and last pages of a large preview. Scan the barcodes on
    a printed sheet and compare them with the unit numbers.
    Check the target database before you synchronize the UI catalogue. Follow the
    [local restart procedure](local-tooling.md#ui-catalogue-updates-after-pulling-code)
    to add the missing Arabic drafts. Review the drafts before publication.
14. Apply [migration 160](../database/migrations/160_physical_return_requests.sql)
    after migration 159. It changes the loan checks. It keeps existing loans,
    return requests, deadlines and custody records. A new installation
    includes the checks.
15. Apply [migration 161](../database/migrations/161_physical_request_explanations.sql)
    after migration 160. This permits routine actions without an explanation.
    Keep the existing request history. Synchronize the catalogue on the target
    database. Add missing Arabic drafts and review them before publication.
16. Apply [migration 162](../database/migrations/162_physical_advance_booking.sql)
    after migration 161. This permits advance approval for a later period.
    Keep existing loans and custody records. Synchronize the catalogue.
    Add missing Arabic drafts and review them before publication.
17. Apply [migration 163](../database/migrations/163_physical_self_approval.sql)
    after migration 162. Synchronize the catalogue. Add the two missing
    Arabic drafts and review them before publication.
18. Apply [migration 164](../database/migrations/164_physical_movement_reasons.sql)
    after migration 163. Synchronize the catalogue and review the Arabic batch hint.
19. Apply [migration 165](../database/migrations/165_physical_request_dates_review.sql)
    after migration 164. Keep existing date suggestions for review. Synchronize
    the catalogue and review the 11 Arabic drafts.
20. Apply [migration 166](../database/migrations/166_physical_delivery_acknowledgement.sql)
    after 165. Review the working calendar in Settings. Keep existing loans.
21. Apply [migration 167](../database/migrations/167_physical_notification_batches.sql)
    after 166. Stop the API and workers before the upgrade. Synchronize
    the catalogue and review the four Arabic drafts.
22. Apply [migration 168](../database/migrations/168_physical_extension_managers.sql)
    after 167. Check **Manage physical requests** at each Site. See
    [Find an extension request](#find-an-extension-request).
23. Stop the API and its workers. Apply [migration 169](../database/migrations/169_physical_notice_events.sql)
    after 168. Check the [event and delivery queues](deployment.md#physical-request-notification-events).
    Start the matching API and its workers.
24. Use the matching API and WebUI. On an upgrade, use the
   [deployment utility](../database/seeds/README.md#notification-installation)
   to add missing physical request notification types. Select registration
   only or activate the types that have no saved version. After activation,
   check pending deliveries, a due reminder and the recipient's access.
   Use `--feature physical-request` and `--feature space-wizard` to activate
   both categories on upgrade. To activate Site notifications on a new
   installation, use `--activate-space-wizard-notifications` during setup.
   Check all six producers in **Notification Administration**. Existing active versions
   and pending administrator drafts stay unchanged. The API starts the background worker.

The approved rehearsal uses synthetic old values. It writes the original report, each decision,
the exported Site, the import result, both schema definitions, and database cleanup to the
run directory. Run it from the repository with
`backend/services/api/.venv/bin/python tools/check_physical_space_release.py`.

## Set up and publish a Site

Open **Physical spaces**. The **Sites** tab contains the hierarchy. If you can
administer Sites, select **Create Site** or **Import Site** to get started. The
**Boxes** tab is available even when the hierarchy is empty.

When you first open a populated hierarchy, Wathiq selects the first Site you
can view. When you return to a saved selection, Wathiq opens that space.
Select another Site or space to see its full address, status, capacity, and
immediate contents. Use the arrow beside a space to expand or collapse its branch.

Select a room, shelf, or slot under **Immediate contents** to open its preview.
Use the page controls below the grid to see the next group of spaces.
A blue square means occupied. An amber diamond means reserved. A green circle
means available. A slot can show both the square and the diamond. The bar counts
that slot once. A question mark means that the status is unavailable.

At the last level, **Immediate contents** shows the boxes and aggregations
that you can view. A check under **Occupied** indicates a current location.
A check under **Reserved** indicates an assigned location. Both can apply.
Select an aggregation number to check its title, locations and box. Select a
box number to see its details. The arrow beside a box shows or hides the
aggregations below it on this page. A separate row can refer to a box on
another page. Use the page controls to see more items.

Read the placement message above **Storage capacity**. For example, empty slots
in a draft Site count as available capacity. You must publish the Site before placement.
The drawing identifies the selected level. The campus with an amber location
pin identifies a Site. It stays the same when occupancy changes.
A horizontal band marks one row.
An arrow marks one slot on a shelf. Use the figures to check the exact counts.
Use **Space actions** beside the preview or on **Properties**. On a narrow screen,
select **Space actions** in the heading. Expand **Advanced** for the hierarchy
and Site management commands.

1. Give the operator an effective role with the `SPACE_MANAGER` Profile or the applicable
   global privileges. In **Physical spaces**, create a Site and select its creating role.
   The Site starts as Draft. That role receives the Site permissions it can exercise.
   An asterisk marks each required field. To deactivate an existing Site, open **Edit**,
   select **Deactivated**, and enter a reason.
2. Enter the Site name, address, telephone number, and Contact User. Set the hierarchy
   levels, security ceiling, box policy, capacities, loan duration, and notification schedule.
   If the lowest level is Shelf, **Maximum aggregations per shelf** sets the limit for each
   shelf. If you change the lowest level, enter a new limit or leave it blank. Changing a
   higher level keeps the limit. If you select Slot, the field disappears. Each slot holds
   one box. For an existing Site, save the new levels, then use **Edit** to enter the new limit.
   The default loan duration is four days from each item's actual dispatch.
   In **Edit**, enter the reminder days as numbers separated by commas. Use
   `0` for a reminder at the return deadline. For example, **Properties** and
   **Event history** show `3, 1, 0` as **3 days before · 1 day before · At the deadline**.
   To add a name or description in another language, open **Translations** in the
   creation or edit form for the Site or any space below it. Select the language,
   enter the text, and save. The tree and selectors show the space name in the user's
   preferred language when available. Staff can search for the translated name, the
   original name, or the space code.
3. Add spaces manually or use **Space actions → Hierarchy wizard**. The wizard appears
   in the preview and on **Properties** if you can administer the Site, the Site has
   no sub-spaces, and **Levels below Site** includes at least one level.
   For example, if you select Room in **Levels below Site**, the wizard can create
   the rooms. After you add the first room, use **Add Room** to add more rooms.
   If Site is the only level, use **Edit Site levels** to configure the levels you need.
   In the wizard, enter the counts and select **Review spaces**. Check the totals and the Site capacity.
   Select a level to see an illustration and the capacity of one space at that level.
   For example, select **Shelf** to see how many slots it contains. The example address
   highlights the shelf code. Select **Edit counts** to make a correction.
   Select **Create spaces** once. Check the level and the processed count. Select
   **Run in background** to leave the wizard. To see progress again, select the Site.
   Wathiq sends a message when the work ends. If it fails, check the reason, select
   **Retry**, and review the counts. After creation, use the individual space controls.
   Delete a leaf only when it is empty, unassigned, and unreserved.
4. Check terminal addresses, physical order, ceilings, and Site grants, then publish.
5. To copy a Site, select **Export Site**. Choose whether to include security levels
   and the Contact User. Select **Prepare Site file**. When the file is ready, select
   **Download Site file** before the deadline in **Site transfers** or the Wathiq message.
   After the deadline, export the Site again. Wathiq excludes holdings and grants.
6. At the destination, select **Import Site**. Select the creating role and the file.
   Review the matches, correct any conflicts, and confirm. Wathiq checks the complete
   file again before it saves the new Draft. Publish the imported Site when ready.
   See the [file format](../specs/site-definition-json.md).

For either transfer, select **Run in background** to close the progress dialog.
Open **Physical spaces → Sites → Site transfers** to check your requests, download
a file, or open a new Draft. Leaving the page does not cancel accepted work.
Wathiq sends you a completion or failure message. You need current Site access
to download the file. If the file exceeds the destination limit, check **Maximum
upload size** in Settings. The default is 50 MiB. This setting applies to all uploads.
There is no limit on the number of spaces in the file.

To change the download period for all Sites, open **Administration → Settings →
Content and document viewing → Site export download period**. Enter a whole number
of hours. The minimum is 1 and the default is 24. The period starts when the file is ready.
Completed exports keep their original deadlines. When the deadline passes,
Wathiq stops new downloads and removes the file. You can still see the transfer history.

Select the space name or **Details**. **Properties**, **Holdings**, and
**Event history** use the full page width. **Event history** shows the newest events first.
Choose 5, 10, 25, or 50 events per page. Select **Back to hierarchy** to return to
the selected space and its open branches.
Select an event to see its ID, source, actor, and recorded
changes. **Before** and **After** show the values for that event. Site permission grants
are visible to Site administrators.
Open **Site definition exported** to see whether the file included the security
levels and the contact user.

The short correlation ID groups events from the same operation. For example, creating a
Site also creates its hierarchy, settings, and initial role grants. These events share
one database transaction. If you have audit access, open an event and expand **Technical
details** to read the full correlation ID, transaction ID, and request ID.

On the detail page, open **Properties** to print a label or to export, publish, or
manage permissions for a Site.

The export, publication, and label dialogs show the space name in your preferred
language, when a translation exists. A Site label shows the Site code once. A label for
a child space shows its full storage address. **Retire identifier** asks for confirmation
and then shows the replacement label for printing.
**Print label** prints four copies on one A4 portrait sheet. Each copy carries
the same QR code, barcode, and readable identifier. Cut between copies.

Open **Site permissions** and select a role to see its grants. Select **Add role** to
find a role that has no grants at this Site. Select or clear the permissions for each role.
**Save** applies all changes together. **Cancel** discards them. If another administrator
changes a role you edited, reopen the dialog to see its current permissions. Keep at
least one effective Site administrator. A Contact User assignment
does not give Site access. Use the following keys with the corresponding global authority.

| Work | Site permission |
| --- | --- |
| Browse published storage | `spaces.view` |
| Build, publish, deactivate, inventory, and administer the Site and its grants | `spaces.administer` |
| Assign or move holdings | `aggregation.location.change` |
| Review requests, resolve conflicts and decide loan extensions | `physical_requests.manage` |
| Decide the initial referred request | `physical_requests.approve` |
| Dispatch, receive, and reshelve | `physical_requests.fulfil` |
| View requests across the Site | `physical_requests.view_all` |

For movements, check the worker's scope at both Sites and their permission on each affected
aggregation. A requester needs global `physical_requests.create`, the aggregation
permission `aggregation.physical_request.create`, and view access. A worker who changes
location during fulfilment also needs `aggregation.physical_request.fulfil` and
`aggregation.location.change` on the affected aggregation.
Self-approval requires a qualifying effective information-governance role, the normal
approval authority, and Site access. Wathiq records use of the exception.
Keep clearance, type access, and aggregation permissions in force. See the [access rules](../specs/physical-records-and-space-management.md#9-authorization--spm-11).

## Place holdings and record movements

When you create a Physical or Mixed aggregation, open **Physical storage** below
**Date of next review** to enter a location or select a box. You can also leave
the section closed. For a child aggregation, leaving a location and its box blank
uses the corresponding location from its parent. For a root aggregation, the
location then shows **Location not recorded**.

### Move selected child aggregations

Children that inherit the current location follow the parent automatically.
Use this procedure for children that have their own location in the same
space or that are packed separately in boxes that await placement.

1. Open the parent aggregation. Select **Change location**.
2. Change **Current location** to a different registered space. If the parent
   is in a box that awaits placement, you can also select another box that
   awaits placement. Use **Select this box** next to the destination.
   This puts the box on the form. The movement is still pending.
3. Select **Move selected child aggregations**. This action appears only if
   you can move at least one eligible child. For a move between boxes that
   await placement, check each child's current box. It can differ from the
   parent's box. Children already in the destination box do not appear.
4. Check the source and destination. Select the children to move. Each page
   shows up to four children. The count includes your selections on other pages.
   Unchecked children in the list stay where they are.
5. Select **Confirm selection** to return to the form. To remove a selection,
   open the list again, clear the checkbox and confirm. **Cancel** keeps your
   last confirmed choices. A different destination clears all choices.
6. Select **Review movement**. Check the selected children and the other
   affected items. The system shows up to 50 items from the impact review
   and the count of other affected items that you can view.
7. Select **Back** to edit the movement. Wathiq keeps your child
   selections. Select **Save**. Give a reason only when the field has
   an asterisk. The selected children keep their assigned homes.

For example, the parent is in `BX000002` and a child is in `BX000003`.
All three boxes await placement. Select `BX000004` for the parent. Select the
child to put both aggregations in `BX000004` when you save. Leave the checkbox
clear to keep the child in `BX000003`.

### Print an aggregation label

Open the aggregation and select **Print label**. Check the aggregation number,
QR code, Code 128 barcode and readable identifier. Select **Preview A4 sheet**
to check all four copies. Select **Single label** to return to the first view.
Select **Print label** to print one A4 portrait sheet. Cut between the copies.

The label stays valid when the box or location changes. You can print the
label before the box arrives. Check **Current location** in the aggregation
details for the box number, address or placement status.

### Find the box for an aggregation or record

Open **Details** → **Metadata** → **Advanced metadata**. Check **Current location**
to find the item. Check **Assigned location** to find its usual storage place.
Each field shows the box number above the address when the item uses a box.
The caption identifies the aggregation that supplies the location.

For example, **BX000002** above **Awaiting box placement** means the item is
in that box. The box has no current space yet. The assigned location can still
show a different box and its reserved address. After placement, the current
address replaces the waiting message.

Select a linked box number to see the box details and the contents you can view.
Close the box details to return to the metadata. A number in plain text means
you can see the number but cannot open the box. A protected source does not
show its box number.

### Find a space or box

Open **Physical spaces**. Use **Find a space or box** on either the **Sites** or
**Boxes** tab. With the cursor in the field, scan a Wathiq barcode or QR code.
A keyboard scanner must send Enter after the code. Wathiq opens the space
properties or the box details. You can also type a box code or a full space
address, such as `AW/RM02/SH04`, and press Enter.

To see matches, enter part of a code, space name, storage address, or external
box reference. Select **Search**. If several shelves have the same code, use
the full address to choose one. A box without a current space shows **Awaiting
box placement**. Close the box details or select **Back to results** on the space
page to return to the matches. **Clear search** restores the current list.

### Review holdings

Open the space and select **Details → Holdings**. Select **Boxes** or
**Aggregations** to see items in this space or its sub-spaces. The list
includes items that have their assigned home here. Select a column heading
to change the order. Each group keeps its own page and order.

Select a row to compare locations. From a box, select an aggregation to see
its details. From an aggregation, select the box to see its contents.

| Indication | Meaning |
| --- | --- |
| **Empty box** | No aggregation is in this box or has a place reserved in it. |
| **Contents restricted** | The box has members. You cannot view their details. |
| **Some contents are restricted** | You can view only the listed members. |
| **Full** | All places are in use or reserved. This includes places for restricted aggregations. |

For example, a box has four places. Three aggregations are in the box. A
fourth is on loan and has a reserved place. The box shows **Full** even
if you can view only one aggregation. A box without a Site has no limit yet.

For a Site, select **Awaiting placement** to see boxes with no location.
To place several boxes, select **Bulk assignment**. Select the boxes and
then **Review assignment**. Check the proposed locations. Review the
movement and confirm it.

Select **More assignment options** to open **Assign or move a group**.
You can open this form without selecting a box.

### Assign or move a group

If a search takes too long, the selector shows a message and keeps the
filters. Refine the filters or select **Search** again. You can change to
**Browse spaces** or close the selector while the search runs. You do
not need to reload the page.

1. Select an **Operation**. **Move only** keeps the assigned location.
   **Change assigned location** keeps the current location. **Move and
   reassign** changes both locations.
2. Check **Source**. The form starts at the space you opened. Select **Change**
   to choose another space. Check the location type and whether to include
   spaces below the source. **Both locations** requires both to match.
   To choose specific boxes or aggregations, select **Individual items**,
   then follow the steps below.
3. Under **Destination**, select an area or an exact storage location.
   For example, open the destination Bay and select **Use this space**
   while its Rows are visible. Choose a placement method below. If you
   change the operation or source, check the destinations again.
4. Select **Review movement**. Check each address, the boxes, the items
   that move with them and the effect on reservations and capacity.
   Select **Back** to make a correction. The review does not move items.
5. For **Change assigned location**, confirm the assignment. For a physical
   move, select **Review and release**. Check the number of units per trip.
   Save a draft if the plan can change. Release the order when the route
   is ready. See [work with a move order](#work-with-a-move-order).

| Option | When to use it |
| --- | --- |
| **Preserve relative positions** | Select two different areas of the same type. Use the same storage order below each area. For example, move a box from Row 2, Shelf 4, Slot 3 to the corresponding position in another Bay. A missing, duplicate or unavailable position stops the review. |
| **Recommend available spaces** | Find suitable locations in the selected area. The locations can have gaps. Use this option if the layout is different or you selected individual items. Check the capacity settings if the system cannot find a complete placement. |
| **Recommend contiguous spaces** | Start at the Site or change the search area. Choose a proposed run. Check the exact locations before confirmation. |
| **Set per item** | Choose a specific location for each item or box. Items that move with a box use its location. |
| **Map branches** | Pair each source with a destination. Allocate slots automatically for boxes or set the final locations yourself. Each unit must stay in its mapped branch. |

The same steps apply at the Site, Building, Floor, Room, Bay, Row and
Shelf levels, if those levels have lower levels. For a Slot or any other
final level, select the exact location directly. If another worker takes
a location after review, go back and review the group again. Wathiq does
not substitute another location during confirmation.

#### Choose destinations for five boxes

Use the [illustrated examples](../specs/physical-move-orders.md#plan-the-destination-of-each-box)
to compare the three methods. Each example starts with the same five boxes.
You can also try one, ten or twenty boxes.

- **Recommend contiguous spaces.** Choose one row. For example, SL03 to
  SL07 includes all five boxes. The numbers on the map show their order.
  Select **View boxes** for the code and complete address of each box.
  Select **Use this range**. If no range fits, change the search area.
  Use **Recommend available spaces** only if gaps are acceptable.
- **Set per item.** Select **Choose** or **Change** on a row. Browse to a
  shelf or use **Search**. **Filters** includes the security level.
  Select a slot and then **Use this slot**. A slot marked **In this plan**
  already has a box. Change that box first to free the slot in the plan.
  Use the page controls to check each row. Select **Use destinations**.
- **Map branches.** Select the source level. For example, map Shelf 1 to
  Shelf 3 and Shelf 2 to Shelf 1. Select **Allocate slots automatically**.
  Check the five proposed slots. You can change an address within its
  branch. If a branch has too few suitable slots, change that pair.
  Select **Use destinations** when all addresses are correct.

Automatic slot allocation applies to boxes at Sites with slots. If a Room
or Shelf is the final location, use the terminal location itself. Follow
the physical check when its capacity is unknown. The plan creates no hold.
A competing release can still make a slot unavailable.

#### Review the group by box

Both area methods use the same review. Check the method above the list.
**Preserve relative positions** uses the corresponding position in the
new area. **Recommend available spaces** can skip a reserved Slot or
use a different Shelf. Check **To** for each box.

The totals apply to the whole group. Each page shows up to five rows.
**Contents** counts the affected aggregations in a box. An aggregation
that does not belong to a box in this group has its own row.

1. Select a row to check both complete addresses. For **Move only**,
   the box moves to the new address. Its assigned address stays the same.
2. Expand an aggregation to check which records change location with it.
   Use **Previous** or **Next** to check another box. Select **All boxes**
   or **All items** to return to the page for that box or item.
3. Select **Slot changes** or **Capacity changes** to check each space.
   The first number is the value before the change. The second is the
   value after the change. For example, if **Occupied** changes from 1
   to 0 and **Reserved** stays at 1, the original Slot is empty. It
   remains reserved for the box. **Available** stays at 0. If you see
   totals for several spaces, select **Details** to check each address.
4. Return to the list. For 20 boxes, release applies to all 20 boxes,
   even on page 4. At five per trip, make four trips.

#### Work with a move order

Open **Physical spaces → Move orders** beside **Sites** and **Boxes**.
Use **All orders** to see the work you can access. **My orders** includes only
orders assigned to you. The numbers on the buttons use your last search.

1. Enter an order number, address, box code or aggregation number. You can
   also select a worker and a status. Use **Filters** for a Site and the
   first and last dates of activity. Both dates use your working time zone.
2. Select **Search**. To change the order of the rows, select a column heading.
   On a narrow screen, use **Sort by**. If you edit a field, the next page
   still uses your previous search until you submit the edit.
3. Open a row. Check the worker and revision. The bars show how many units
   are placed, in transit or still at the source. A warning can apply to
   one unit. Use **Review issue** to find it, even on another trip.
4. Select the trip and the pickup or placement view. **Select this page**
   selects only the units you can confirm on this page. For example, if
   two of five boxes are already in transit, you can pick only the other three.
5. Use **A4 picklist** to check both routes. **Back** closes the preview.
   **Issue picklist** creates a tracked PDF for the trip. Account for each
   issued copy before a handover.

To plan new work, select **New move order**. Browse the hierarchy or open
**Search**. Enter a name, code or address, or use **Filters** to choose a
space type or a security level. A Site alone does not start a search.
The number on **Filters** shows how many of the two secondary fields have
values. Collapse the panel to keep more space for results. Use **Reset filters**
to remove those values. Use **Clear search** to remove the submitted search.

In the release dialog, check the route, responsible worker and units per trip.
An empty worker field assigns the order to you. Check that the load fits
before release at a destination with no recorded capacity. For examples,
see [the illustrated workflow](../specs/physical-move-orders.md#6-user-interface-and-workflows).

| Step | What to do | Result |
| --- | --- | --- |
| Plan | Select **New move order** or start from the holdings at a space. Review the complete group. | A draft leaves the items and destinations free for other work. |
| Release | Check each unknown capacity in person. Select **Release move**. | All holds succeed together. If another order has taken a place, review the plan again. Nothing has moved yet. |
| Prepare | Select a trip. Use **A4 picklist** if you need paper. Check the revision on each copy. | The [Word template](../templates/physical-moves/README.md) gives a pickup route and a placement route for the same units. Printing records the issue. |
| Pick | Follow the source order. Select only the units you picked. Review and confirm pickup. Record a trolley reference if useful. | Those units are in storage transit. Other units stay at their sources. All outstanding destinations stay protected. |
| Place | Follow the destination order. Check the physical location and unit. Review and confirm only the units you put there. | Wathiq records each placement. The home changes only for **Move and reassign**. The last placement completes the order. |

If you use scans, enter one code per line. For pickup, scan each unit.
For placement, scan the destination and then the unit for each pair.
Scan your own worker badge last. A scan alone does not confirm a change.

**If a shelf is damaged**, use **Report an issue** for that unit. Keep it
under control. The responsible worker or an authorized manager for all
affected Sites can record the result or change the destination. Both need
access to the affected items. Account for every copy of the old instructions
before you change the destination, hand over work or cancel. Check the new
revision. A handover pauses work. The new worker checks the physical position
before resuming. Only the responsible worker can confirm pickup and placement.

**Review due** means that the order has had no recorded activity for the
configured interval. Opening it does not restart the clock. An administrator
can change **Settings → Physical space management → Move order review
interval (hours)**. The default is 48 elapsed hours, including weekends.
The review flag never releases a hold. Close an unstarted release only after
you check the items and account for the paper. Resolve issues and account for
items in transit before you cancel. Completed placements stay recorded.

#### Find a space

Use **Browse spaces** to open a level. Use the path to go back.
To search, enter a name, code or address, or select a space type or
**Security level**. The level must match the maximum level of the space
exactly. A Site limits the results. You need at least one other filter.
Select **Search** or press Enter in the text field. Only the results
scroll. The page controls use the last submitted filters.

A full space can be a source. Destination search omits full spaces and
reserved slots. In the hierarchy, you can see unavailable slots but you
cannot select them. Check the address and select **Use this space**.
**Cancel** keeps the original choice. Review checks that the whole group
fits before you confirm.

#### Select individual items

1. In **Boxes**, enter part of a box number and select **Search**, or
   use **Browse by location**. Check the location and capacity.
2. In **Aggregations**, search by number or title. To browse, select
   **Browse by classification**. Select a scheme first. Open successive
   classifications until you see the aggregations. Clear the Site filter
   to include eligible items without a Site.
3. Select the items you need on either tab. Use **Selected** to check
   the list or remove items. You can change pages or schemes.
4. If you select both types, you can assign specific aggregations to boxes.
   This step is optional. Choose a box for each applicable aggregation
   and select **Use assignments**. A change of assigned location reserves
   a place and leaves the aggregation in its current location.
5. Select **Use selection** to return to the group form. Select the
   destination and review the movement. Only confirmation saves the change.

### Register and pack a box

Open **Physical spaces → Boxes**. Read the sending office's reference below
the box code. Compare the assigned location with the current location.
A green check means that the box is at its assigned location. An amber clock
means that the box has no current address.

Select a column heading to sort the list. Select it again to reverse the order.
On a small screen, use the sort menu. Use **Next** to see the next five boxes.
Select a row or press Enter on it to open the box.

For example, **3 of 4** with two blue sections and one striped amber section
means that the box contains two aggregations. It also has one reservation
for an absent aggregation. The grey section shows one available position.
Open the box to see the three counts. An aggregation in its assigned box
uses one position.

**No Site limit yet** means that the box has no applicable capacity limit.
If access to contents is restricted, the list hides the counts. A full box
still shows **Full**. After registration, close the new box to see the
updated list on the same page.

The box details show the Site or registering role, the registration date and time,
the current location, and the assigned location. Under **Holdings**, **Occupied** means the
aggregation is in the box. **Reserved** means its assigned home is in the box.
An aggregation can have both labels. Select **Print label** in the heading to print
the box label. Each copy shows the permanent box code, the QR code, the barcode, and
the readable scan identifier. Check box details for its current and assigned locations.
The other available actions appear below the holdings.

Use **External box reference** for an identifier supplied by the sending office.
You can leave it blank when you register the box. A box administrator can edit
or clear it in box details.

If the receiving Site is unknown, open **Physical spaces → Boxes → Register box**.
Select your registering role and confirm. The new box opens so you can print
its label and pack its contents. When you close it, the list keeps the same
page and filter. You can register a box even when Wathiq has no Sites.
This records which box holds each item while the shipment is in transit.
Your role controls access until a worker confirms the first storage space.
For example, staff can write **BX000042** on the packing list. The number 42 comes
from one sequence for all Sites in this Wathiq instance. Gaps are possible.
The barcode and QR code on that box both carry
a separate scan identifier, for example `W1-B-550E8400E29B41D4A716446655440000`.
The number and scan identifier stay with the box when it moves.
If the packed contents exceed the receiving Site’s limit or security ceiling,
Wathiq rejects the placement. The box and its contents stay together.

If the Site is known, open its **Holdings** tab and select **Register box**.
Enter the external reference if you have one. Select **Register box** to get
the new code. The list opens at the new box under **Awaiting placement**.

### Pack several aggregations

1. Open **Physical spaces → Boxes**. Open the destination box and select
   **Pack aggregations**. Check the box code and location.
2. Enter part of a number or title. Select each aggregation that you want
   to pack. Use **Browse** to open a classification scheme and its branches.
   To use a scanner, select **Scan labels**. Scan each aggregation label.
   You can also enter the exact aggregation number and press Enter.
3. Open **Packing list** to check your selections. You can add more items
   or remove an item. Check the count under **After packing**. A position
   that the box already reserves for an item counts only once.
4. Select **Review batch**. Check the selected items and any affected
   records. If the batch changes an established home, you can add a note.
5. Select **Save batch** once. Wait for **Packing complete**. Wathiq
   records each movement and any note in the history. The list shows
   the items that you just packed first. If a check fails, the batch stays
   unsaved. Check the list and review it again.

Use **Back** to change the list without losing your selection. **Cancel** closes
the dialog without packing the selection. **Pack more** starts a new batch.
If the box has no assigned home, packing keeps the existing assigned
locations. If both membership choices appear, check which locations will
change before you save.

### Pack before the storage address is known

1. Open the aggregation. Select **Change location**. At **Current location**,
   select **Change**. Open **By box**. If the current box awaits placement,
   this tab opens automatically.
2. Enter part of the box code or its external reference. For example, enter
   `BX000` to find accessible boxes that contain this text in their code.
   You can also enter part of the current address or scan the active label.
3. If necessary, select **Register empty box**. Select the registering role when
   the receiving Site is unknown. Otherwise, select the Site. Confirm registration.
   The picker shows the new box.
4. Use **Select this box** next to the destination. Check the arrow from
   the current location to the new box. No movement has occurred. To select
   a different box, use **Change box**.
5. If applicable, select the child aggregations to move. Select **Review movement**.
   Check the destination, the assigned home and the selected children. Expand
   **Affected records** to see the records that will follow the move.
6. Select **Back** to correct the movement
   or **Save** to apply it. After the save, check the box code in the confirmation.
   **Current location** shows the box code and **Awaiting box placement**.
   The assigned home keeps its reservation.

You can also start from **Assigned location**. Search there for the assigned address.
A box without a home appears even when you enter only part of the code.
**Select this box** changes the current location only. **Assign home** reserves
a location for the box. Choose a location and select **Review home**.
Check the address and select **Save box home**. Use the selected location and save
the aggregation to assign it to this box. If you cancel the aggregation change,
the registered box and any saved box reservation remain.

### Place a box at the receiving store

Open the box in **Physical spaces**. Select **Place box**. Choose a storage location.
Use **View contents** to check the aggregations and their existing homes.

- Use **Place temporarily** until you know the permanent address. The box and
  the packed items move together. Their home reservations stay in place.
- Use **Place permanently** to give the box and all packed items the same current
  and assigned address. This replaces their previous homes. You can use the same
  space where you put the box temporarily.

1. Select **Review placement**.
2. Check the operation and destination under **Proposed placement**. The
   changes are still pending.
3. Compare **Existing assigned home** and **New assigned home** for each
   affected aggregation. For example, an aggregation can show **Not assigned**
   in the first column and the destination slot in the second. Permanent
   placement gives it that home when you save. If an assigned aggregation
   is away, only its home changes.
4. Check **Previous homes to replace** for permanent placement. A warning
   appears only if the operation replaces an existing home.
5. When the box and its contents are at the destination, select the
   confirmation checkbox above the buttons. The checkbox stays visible
   when you scroll. Select **Place temporarily** or **Place permanently**
   to save the change.

Use **Back** to make a correction. Confirm the placement again after the
correction. If the box or its contents changed, review the new information
before you try again.

For a reservation without a physical move, use **Other location choices** and
**Assign a home to this box**. This does not assign the box to items that only
have a current membership. A box keeps its tracking code and scan label when it moves.

#### Example for Amana Wathaiq

An office packs an aggregation into `BX000002` before the store selects a slot.
The aggregation has a reservation at `HQ/RM01/SH03`. The following example assumes
that the store first uses a temporary slot and then keeps the box there.

| Action | Current location of the aggregation | Assigned location of the aggregation |
| --- | --- | --- |
| The office selects the box and saves the movement. | `BX000002` awaiting placement | `HQ/RM01/SH03` |
| The store puts the box in a slot and selects **Place temporarily**. | `BX000002` at `AW/RM02/SH01/SL04` | `HQ/RM01/SH03` |
| The store selects **Place permanently** at the same slot. | `BX000002` at `AW/RM02/SH01/SL04` | `BX000002` at `AW/RM02/SH01/SL04` |

Only the last step releases the reservation at the office. If the store knows
the permanent slot on arrival, it can select **Place permanently** immediately.
Use the existing manual procedure for dispatch and receipt.

### Assign storage space

Use **By space** to open a Site. Select a card to open the next level. Select
an ancestor code to go back. You can also search by code, name, or address.
Use **Filters** to specify a Site code or a space type. Use the arrows to change
pages. Select a box or a permitted direct storage location. Check the full address
and select **Use location**. Save the aggregation to apply the change.

For a group, request suitable contiguous spaces. Check the units, physical order, and each
destination in the preview. Confirm only after the displayed move is correct. If another
worker used a destination, refresh the recommendation and review the whole group again.
Read occupied, reserved, and available separately. A loan keeps the return claim. A
deactivated space accepts a return to its retained home and permits moves out. It blocks
new assignments in its branch.

### Change an existing aggregation to Digital

If the aggregation is on loan, complete the return and confirm reshelving. Then use the
location action to clear its current and assigned boxes and locations. For a child, select
the option to use the containing aggregation’s location in each location selector. For a root
aggregation, select **Clear this location**. Either option can clear **Missing**. A child
can still display its containing aggregation’s location. Open **Edit metadata**, select **Digital**, enter the
reason, and save. Wathiq also checks that the parent, contents, and drafts permit Digital.
If you change between Physical and Mixed, the current and assigned locations and boxes stay in place.

## Request physical items

Open **Records management → Physical requests**. Select **Request physical items**.
If no Site is published, you can still open existing requests. A Site administrator
must publish a Site before you can make a new request.

1. Enter part of the aggregation number, title, or description. Select a result to add
   it. Use **See all matches** to page through more results. Filter by medium or
   select **Requestable only**. To use the classification
   scheme, select **Browse**. Expand a classification and then a parent aggregation.
   Select the items you need and select **Use selection**. A disabled result needs
   a qualifying storage location or permission. A box that awaits placement does
   not supply a Site for a loan.
2. Check **Recipient**. Your name is already selected. To request items for another
   person, remove your name. Enter a name, username, or email address. If you have
   organization browse access, you can also select **Change** and expand a unit and
   a role. To select yourself again, use **Use myself**. The recipient must have
   access to each item. In **See all matches**, select **Eligible recipients only**
   to limit the results to people who can receive all selected items. Confirm your
   choice with **Use selection**.
3. Select **Continue**. Enter the start and end of the delivery window in the time
   zone shown. Set the end after the start. Use a window that is open or
   in the future when you submit the request. Set the return after the end.
   Enter the purpose and any delivery instructions.
4. Select **Review request**. Use **Edit** to correct a section. Select **Submit request**.

### When to give an explanation

Enter **Purpose** once when you make a request. For a group, give one answer
to the question on the form. You can omit the note when you propose dates
during review or refer a request. After approval, explain an item or recipient
change. When you request new dates, Wathiq records a common expired delivery
window or return deadline. Give a reason if the system cannot identify one
cause for all selected items.

You can withdraw your own items before dispatch without an explanation.
If you cancel for another person, explain why.

If you have authority to approve your own request or a loan extension
for that request, the form shows one notice. Check the terms and select
**Approve** or **Approve extension**. You do not need to give a reason.
Wathiq records your decision in the history of each selected item.
An extension request requires a new deadline. A note is optional.
See the [complete list of actions](../specs/physical-records-and-space-management.md#explanations-for-physical-requests).

### Approve a later booking

After the requester accepts new dates, open **Staff queue** and select
the request. Select **Continue review**. Check the accepted dates. If the
period is available, select **Approve** or **Refer for approval**.
You do not need to propose the same dates again.

An item can still be **On loan** or **In return transit**. The next
delivery window must start in the future, at or after the end of the
earlier booking. For an overlap, propose a later window. During outward
transit or after receipt, wait for reshelving before a new approval.

If you have access to the earlier item, use **Open request** to check
its return. Close the earlier item to go back. An advance approval stays
valid during receipt. The worker must confirm reshelving on the earlier
request before picking or dispatching the item for the next request.
Reopen the later request to see the available actions.

### Process a request

Use **My requests** for requests you made or will receive. Staff use **Staff queue**.
Search by request number, purpose, recipient name, aggregation number or title.
Select a status and select **Search**. A matching request includes its other
visible items. **Mixed status** shows how many items are at each stage.

1. In **Staff queue**, open the request. Select **Show details** to check
   the recipient and the dates. Select an aggregation title to inspect or
   change that item. An amendment requires a new decision.
   For a large request, use the page numbers. Select five or ten rows per
   page. The header check box applies to the current page. **Select all**
   includes eligible review items on other pages. Check the count before
   you continue.
2. Select **Start review**, **Continue review** or **Review selected**.
   Select **Approve**, **Refer for approval**, **Reject** or **Propose new
   dates**. The count on each action shows how many selected items qualify.
   Check the aggregation numbers. Answer the question if it is required.
   Confirm the decision. If an item changed, open the request again.
   Use **Back** to choose another action. **Cancel review** returns to
   the original page and selection. It does not cancel a request item.
   Until you confirm a decision, other users see the original status.
3. Select **Create picklist**. Follow the storage addresses and box numbers.
   Use **Print picklist** for an Arabic-first bilingual A4 copy.
   The preview shows **Preparing picklist…** while it prepares the first page.
   You can return to the picklist at any time. Your checks stay in place.
   When the page appears, check the worker, Site, recipient and item count.
   Use **Save PDF** or **Print**. If preparation fails, read the message.
   Return to the picklist and correct the problem before you try again.
   The copy includes all selected items
   across all pages. Printing does not confirm collection.
   Scan a label with the scanner workflow or enter the unit number. You
   can also check each collected item. Each page shows up to five items.
   Check the total and select **Confirm picked items**.
   Unchecked items stay ready to pick.
4. In **Request details**, compare **Now** with **Starts** and **Ends** in
   **Delivery window**. Use the time zone in the heading.
   Select **Dispatch items**. Check the recipient, window and instructions.
   If you know the destination, enter it in **Delivery location**.
   For example, enter “Head office, room 4”. You can leave this field empty.
   Use **Dispatch together** for items in the same delivery. A partial dispatch
   leaves other items in the request.
   You can pick early. Wait for the start of the window before dispatch.
   For a date change, follow [Change dates before dispatch](#change-dates-before-dispatch).
5. **In transit** means that staff recorded dispatch. Check **Dispatched**
   below the status. For separate dispatches, check the time beside each
   item in transit. Staff can [confirm delivery](#confirm-a-delivery). The designated recipient can also
   select **Acknowledge receipt** in **My requests**. Confirm only the items
   that arrived. If delivery fails, staff must record the cause and the next action.
6. On loan, the recipient can select **Request extension** or **Start return**.
   For an extension, enter the new deadline. You can add a note.
   Look for **Extension awaiting approval** in **My requests**.
   The current deadline applies until a manager approves the change.
   Staff select **Receive return** and record
   the condition and discrepancies. Check the assigned home and box for
   each item before you confirm reshelving.

### Confirm a delivery

1. Open the request in **Staff queue**. Select only the items that
   arrived. Select **Confirm delivery**. Check the recipient, delivery
   window and item count. Confirm each dispatch separately.
2. For up to three items, check the titles and numbers in the list.
   For more items, select **View affected aggregations**. Use the
   search field or the page buttons to inspect five items at a time.
   The check applies to all selected items, including items on other
   pages. To change the selection, select **Back**.
3. Check **Delivery location** beside the recipient. **Not recorded**
   means that the worker did not enter a destination at dispatch.
   To add or correct the place, select the pencil. Enter the actual
   location for the selected items. Select **Cancel location edit** or
   leave the field empty to keep the recorded location.
4. Verify the recipient once for the selected items. For a manual
   delivery, check the items against the list and select the identity
   check box. For a barcode check, follow the steps below.
5. Select **Confirm delivery**. Wathiq records the location correction,
   keeps the custodian and changes the selected items to
   **Awaiting acknowledgement**. The recipient gets a link to the request.
   A recipient badge verifies identity only.

#### Check delivery with a scanner

1. Select **Start or resume scanning**. To continue a previous check,
   open the same delivery with the same items under your account.
2. Scan the barcode or QR code on each physical item. A box label
   cannot replace the item labels. Check the count and the marks in
   the list. Wathiq rejects a duplicate label or an unexpected item.
   The items stay **In transit**.
3. Verify the recipient with the check box or scan the recipient's
   badge once during the item check.
4. Select **Finish item scans** after you scan all selected items.
   Scan your own badge. This check identifies the worker.
5. Check the results and select **Confirm delivery**. To abandon
   the scan session, select **Discard these scans**. This closes
   the form without a transfer of custody.

### Acknowledge receipt or report missing items

Open **My requests** from the message or from **Physical requests**.
Select the items that arrived. Select **Acknowledge receipt**, check
the list and confirm receipt. Only these items go **On loan**.
You can also acknowledge items that are still **In transit**.

For missing items, select only those items. Select **Report non-receipt**
and explain what happened. Staff see **Delivery disputed**. The deadline
stays visible. Borrower reminders stop while receipt or investigation is
pending. Staff follow-up continues.

In **Staff queue**, staff with **Manage physical requests** at the Site
can check the report and the request history. Check the evidence with
the worker and recipient. Enter the findings. Select **Request
acknowledgement again** if the recipient can confirm receipt. Otherwise,
select **Arrange redelivery or recovery** and enter the next action.
Only the recipient can accept custody.

### Set the delivery reminder calendar

1. Open **Settings → General application behavior → Working calendar**.
   Check **Default working timezone**. Select **Working days**, **Start
   of working day** and **End of working day**. The defaults are Monday
   through Thursday, 08:00 to 15:00 in Asia/Dubai.
2. If you change the calendar, enter the reason and save. All Sites use
   the same calendar. The default time zone also applies to users who
   have no time zone preference.
3. Open **Settings → Physical requests**. Check the saved days, hours
   and time zone. Select **Edit working calendar** to return to General.
4. Under **Delivery acknowledgement reminders and escalation**, set the
   intervals from staff confirmation. The defaults are four working hours
   for the recipient, one working day for Site administrators and two
   working days for the Records Manager. Enter the reason and save.

Changes apply when staff next confirm delivery or ask for acknowledgement
again. Pending notices keep their times. Other Records Manager alerts and
loan deadlines do not change. Silence never starts a loan.

### Read a physical request notification

Open the message in **Inbox**. The summary shows the items you can still
view. Use **Open request** to see the grouped request and its item pages.
For one item, use the item link. Use **Back to Inbox** to return.
If you lose access to all affected items, the link disappears.

For each request, each eligible person gets one message of each applicable
type for the action. For example, if staff receive 100 items together
and two people must know, each person gets one receipt message.
Wathiq saves the event with your action. The worker then prepares and
sends the messages. You can continue after Wathiq confirms the action.
If a message is late, check the request history before you take other
action. Do not receive or reshelve the same items again.

Only people who qualified at the time of the event can get a message.
Wathiq checks each item again before delivery and when you open the
message. A new permission does not add items to an earlier event.

A receipt tells you the Site has the items. A reshelving notice tells
you which batch staff put away. If all visible items are on the shelves, the message
confirms this. A later batch has a separate message. The same rule
applies to reminders at different times. Check the date range when
items have different deadlines.

You do not receive a routine copy of your own action. You can still
receive a message when you must act in another role. For example,
confirm receipt if you are also the recipient.

### If a physical request cannot be saved

When you respond, the notification worker skips items that your action
has locked. It checks any remaining notices on its next run.
The system automatically tries again after a temporary database conflict.
If the system is still busy, the changes were not saved. Try the same
action again. The receipt form keeps your selection and input. If the
request changed, open it again and check the current items before you act.

### Receive a return

1. In **Staff queue**, open the request. Select **Receive return**.
   Check the items against the delivery. Clear the check for each missing
   item. For a large batch, select **View aggregations**. Search by title
   or number. Use the page buttons to see five items at a time.
2. Enter the **Condition on receipt**. Record damage or missing pages
   in **Discrepancies**. Receive items in separate batches if their
   condition or staging area differs.
3. If necessary, enter a **Staging area**, for example, “Returns desk,
   trolley 2”. This text tells the next worker where to find the items.
   You can leave it empty. You do not need a slot or a space label.
4. Check the count and select **Receive return**.
   You now have custody of these items. Borrower reminders stop for
   them. Their assigned boxes and locations stay reserved.

### Confirm reshelving

1. Select **Open reshelving** after receipt, or select **Confirm reshelving**
   later in **Staff queue**. Check the worker and the staging area.
2. Check the address and box for each destination. You can search a
   large batch by box, address, title or number. Expand a destination
   to see its contents. A match shows the complete destination.
3. Put each item back. Check only the items you put back. Use the
   destination check only if you put back all its items. Checks stay
   active across pages. If the assignment is incorrect, leave the item
   unchecked and ask the Site manager to check its home.
4. Check the verified count and select **Confirm
   reshelving**. Unchecked items stay in custody until a worker puts
   them back and confirms their placement.

### Find an extension request

When a recipient requests an extension, the item stays **On loan**.
The current deadline applies until a manager approves the proposal.
Any request manager with **Manage physical requests** at the item's
Site and access to the aggregation can decide. An earlier referral
applies only to the initial request. You can see it in the request history.

For example, one manager can approve a referred request. A different
manager at the same Site can then decide the extension. The first
manager can also decide it if that person still has the required access.
If you made the original request, you also need the information
governance role and sufficient clearance to approve your own extension.

1. Go to **Physical spaces** → **Physical requests** → **Staff queue**.
2. Select **Extensions awaiting approval** and then **Search**.
   To see all pending proposals, clear the search text and status first.
3. Open the request. Check the current and proposed deadlines in
   **Request details**. Items with pending proposals appear first.
   Select only the items for this decision.

You can also open an Inbox message marked **Action required** and select
**Review extension**. The link opens the same request in **Staff queue**.
Read the proposal before you decide. Reading the message leaves the
proposal open. When the last proposal in the message is closed, the
indicator and the decision link disappear. Check the request history
to see who made the decision and when.

### Approve an extension

1. In **Staff queue**, open the request. Select the items for the decision.
   Select **Approve extension**. Items with different proposed deadlines
   need separate decisions.
2. Compare the current and proposed deadlines. Check the time zone and
   the extra time. An overdue warning refers to the current deadline.
3. If the current deadlines differ, select a count to see the items for
   that deadline. Select **Show all** to remove this filter. For more than
   three items, select **View affected aggregations**. Search by title or
   number. Use the arrows to see the other pages.
4. Check the count on **Approve extension**. For example, you can inspect
   15 of 100 items. If the button shows 100, approval changes all 100 items.
   To approve fewer items, select **Back** and change the selection.
5. Select **Approve extension**.
   Check the new return deadline in the confirmation. If an item changed,
   open the latest request details and check your selection again.

### Reject an extension

1. In **Staff queue**, open the request. Select the items with a pending
   extension. Select **Reject extension**. Check the number of items.
   Different proposed deadlines need separate decisions.
2. Compare the blue current deadline with the grey proposal. Check the
   time zone and duration. The current deadline stays in effect.
3. Explain why you cannot extend the loan. Select **Reject extension** to remove the proposal.
   Check the confirmation. The items keep their current deadlines.

### Request a return

1. Open the request in **Staff queue**. Select the items on loan.
   Select **Request return**. The count includes only eligible items.
2. Check the calendar and time zone. If the deadlines differ, select the
   count beside a deadline to see the items in that group.
3. If any item is due later, explain why you need it early.
   If all items are due or overdue, there is no question.
   Select **Request return** to ask the borrower to
   return the items. Check **Return requested** in the details.
   The items stay on loan. The deadlines do not change.
4. The recipient can select **Start return**. When the items arrive,
   select **Receive return**.

| Why is **Request return** absent? | What to do |
| --- | --- |
| The items are in transit to the recipient. | Confirm delivery when the items arrive. Report a failed delivery if necessary. |
| An extension is pending. | Wait for an authorized person to approve or reject it. |
| The borrower already received a return request. | Check the request time. The borrower can start the return. |
| The return has started. | Check for **In return transit**. Receive the items when they arrive. |
| You do not manage loans at this Site. | Ask the Site manager to request the return. |

For either action, select **View affected aggregations** for more than
three items. Search by title or number. The list shows five items per page.
A search or a deadline filter changes only the view. The button count
is the number of items that the action changes. Select **Back** to change
the selection. The same action keeps any explanation if you open it again for
the same unchanged items before you close the request.

### Change dates before dispatch

1. Select the approved items or the items in preparation in **Request details**.
   Check the warning beside the actions. You can also select **View dates**
   during picking. At dispatch, check the dates
   above the item list. Compare the current time and time zone with the
   window and the return terms. A duration starts at actual dispatch.
2. If the dates must change, select **Request new dates**. Check the
   affected aggregation numbers. Enter a future start, a later end and
   a return after the end. Check or enter the cause. Select **Back** to
   leave without a change.
3. If you can review the items at this Site, select **Send to requester**.
   Otherwise, select **Send to reviewer**. For a mixed selection, check the
   count and select **Send dates**. Keep collected items in storage.
   Items can leave the worker's queue until the next approval.
4. If the status shows **Reviewer action required**, open **Staff queue**
   and select **Continue review**. Select **Propose new dates**. Check the
   worker's dates and select **Send proposal**. This step also applies to
   suggestions that were pending at the upgrade.
5. The requester selects **Accept proposed dates** in **My requests**.
   The reviewer then selects **Continue review** in **Staff queue**.
   Repeat the referral if necessary. Check availability, approve the new
   terms and confirm picking again before dispatch.
6. If an item is already on loan, use **Request extension**.

| Delivery window | Worker action |
| --- | --- |
| **Upcoming** | You can collect items now. Wait until the start time to dispatch them, or request new dates. |
| **Open** | Dispatch prepared items if the return deadline permits it. The end time is included. |
| **Expired** | Request new dates for items that you have not dispatched. Continue delivery for items in transit. |

For example, a window starts on 22 December at 09:09 and ends on 23 December
at 09:09. At 10:56 on 22 December, the window is open. Check the day as
well as the time. A fixed return deadline blocks dispatch at that deadline.

For print layout changes, see the
[Word template instructions](../templates/physical-requests/README.md).

### Refer an item for approval

1. In **Staff queue**, open the item and select **Start review**. Resolve any
   proposed dates before you select **Refer for approval**.
2. Check the Site and the aggregation. Select one person or **All eligible
   approvers**. One decision is sufficient. The requester cannot receive a
   referral. If the list is empty, check
   the role profile, the Site approval permission,
   the active user assignment and access to the aggregation.
3. Add a note if necessary. Select **Send referral**. **Request details**
   shows the sender, time, any note and the approvers. Dispatch must wait for
   approval. An older referral can have no named recipients. In that case,
   a qualified Site approver can decide.
4. Open the notification in **Inbox**. Use the item link to open **Request
   details**. Check the return terms before approval. Explain a rejection.
   Use **Back to Inbox** to return to the message. If you lose
   access, the reading pane hides the item details and link.

Cancellation and rejection close only the confirmed items. They do not require
a current storage location. The requester's other items keep their status.

### Check the return date

Check **Return date** in either queue. If the dates differ, open the request.
Select an aggregation to see its calendar and return terms.

| Indicator | Meaning |
| --- | --- |
| **Proposed** | The requester asked to return the item at this time. If staff suggest a different time, the proposal changes when the requester accepts it. |
| **Approved** | The approver selected a fixed date or a number of days after dispatch. A duration has no exact date yet. |
| **Due** | Staff dispatched the item. Return it by the time shown. An approved extension changes this time. |
| **Return overdue** | The deadline has passed. Staff have not recorded receipt. |

For example, a request can show **25 Dec 2026, 09:41 PM** with **Proposed**.
If the approver selects four days and staff dispatch the item on 21 December
at 10:00 AM, the deadline is 25 December at 10:00 AM. A fixed date stays the
same when the dispatch time changes.

Select **Return date** to sort by date. Items without a date come last.
After receipt, the date stays in the list without an active indicator. A dash
means the item has no return date. Open the details to see its original request.

## Use a scanner

To print an aggregation label, open **Advanced → Metadata and review → Print label**.
For a worn label, reprint the same identifier. If staff must withdraw every copy of a
space or aggregation label, select **Retire identifier**. Read the confirmation.
Select **Cancel** to keep the label active. Confirm retirement to disable the barcode
and the QR code on every old copy. Then print the replacement label.

Use a 2D imager that reads both QR Code and Code 128. Select USB or Bluetooth
HID keyboard mode. HID means *Human Interface Device*. In this mode, the scanner
types the code into the field that has focus. Set the scanner to send the code
without a prefix and then send one Enter key.

Set the scanner and the workstation to the same keyboard layout. Check this
setting when you switch between English and Arabic. To test the setup, print
a test space label at actual size. In a blank text editor, scan each symbol
separately. Both lines must match the printed identifier, including the
Latin letters and hyphens. Each scan must move the cursor to the next line.
Use a space label for this test to keep worker badge codes private.

Open the required action in the workbench and focus the scan field. Wait
for the application to accept each scan.

Open **Physical spaces**. Select a space in a published Site. Select **Scan physical
holdings**. The heading identifies the space from which you opened the scanner.
Scan the actual space or destination label when the dialog requests it.

Select **Print my badge** to get your worker label. For example, the barcode
and QR code can contain `W1-W-550E8400E29B41D4A716446655440000`.
Wathiq generates this identifier and links it to your account. A reprint uses the
same active identifier. At **Your badge**, scan your Wathiq badge. Your employee
number or username cannot replace the code.

### Issue, print, or replace a worker badge

If you administer users, open **Users**. Open the active person's details.
Check the name and email address before you use **Worker badge**.

| Task | Procedure |
| --- | --- |
| First issue | Select **Issue badge**. Check the person and confirm. Opening User details does not issue a badge. |
| Check the code | Compare the last four digits. Select **Show code** only if necessary. Select **Hide code** when you finish. |
| Print or reprint | Select **Print badge**. Check the name and preview. Select **Print**. One A4 sheet contains four copies. Each copy has the same barcode and QR code. Use this action for a worn badge. |
| Replace a lost badge | Select **Replace badge**. Enter a reason without the code. Select **Cancel** to keep the current badge. Confirm replacement to disable all old copies immediately. Print the new badge. |
| Check earlier issues | If you have audit access, select **Badge history**. Check the date, actor, and reason for replacement. Earlier badges can have no recorded issue date. |

The worker can also use **Print my badge** to print the same active code.
Only the signed-in worker can use that badge to confirm a scan. If the badge
changes during a scan, resume the operation and scan the new badge before confirmation.

### Move or assign items

Select a movement type before you scan the destination.

| Movement type | Current location | Assigned home |
| --- | --- | --- |
| **Move now** | Move the items to the destination. | Keep the existing reservations. |
| **Reassign home** | Keep the present location and custody. | Reserve the destination. Release the previous reservation. |
| **Relocate permanently** | Move the items to the destination. | Make the destination their new home. |

**Relocate permanently** has the same effect as **Place box → Place permanently**.
For example, use **Move now** to receive a packed box on a temporary shelf.
When you decide to keep it there, select **Relocate permanently** and scan that same shelf.
Each packed aggregation gets the shelf and box as its home. This also replaces a previous
reservation in another box. An absent item assigned to this box keeps its actual location
and custody. Only its reservation changes.

1. Scan the destination. You can also type the label code and select **Continue**.
2. Scan each box or aggregation for this destination. Check the list. For another group,
   select **Scan another destination**. Use **Continue scanning items** to return to the
   previous group before you scan a new destination.
3. Select **Finish scanning items**. Scan your own badge.
4. Select **Review**. Check the addresses, box memberships, and reservations.
   If you change the selection, review it again.
5. For permanent relocation, confirm that the items are at their new locations.
   Select **Confirm move** or **Confirm reassignment**. Check the receipt.

### Take inventory

1. Select **This space only** to check direct contents. The initial choice,
   **Include sub-spaces**, also checks the spaces below it.
2. Scan the space. Scan each box and each aggregation you can verify.
   A scan of a box confirms only the box. Mark the inventory incomplete if necessary.
3. Finish scanning and scan your badge. Compare **As expected**, **Not scanned**, and
   **Found elsewhere**. The totals include all pages that you can access.
   Check any restrictions, unresolved scans, and changes to the expected contents.
4. Select **Save inventory**. This saves observations only. Use a separate authorized
   correction if a location is wrong.

Close the dialog to keep an active session for later. Select **Cancel this operation**
and confirm to discard the session. After completion, select **New scan** or **Close**.

### Scanner sequences

| Action | Worker sequence |
| --- | --- |
| Inventory | Select the direct space or subtree. Scan the space and each observed box and aggregation. Finish the item list, scan your own badge, review discrepancies, and confirm. Scan the contents separately when verifying them. |
| Move | Select the move mode. Scan the destination and the units. For multiple destinations, start the next destination group. Finish the list, scan your badge, review the mappings, and confirm. |
| Pick, dispatch, or hand over | Open the eligible request lines. Scan the selected items. Verify the recipient once for the selected delivery. Scan your badge and confirm. Record custody and the optional **Delivery location** at dispatch. |
| Receive return | Select **Scan labels**. Scan the items you received. Select **Finish item scans** and scan your badge. Record the condition, any discrepancies, the optional staging area. Confirm receipt. |
| Confirm reshelving | Scan the assigned location, the assigned box if applicable, then each item you put back there. Repeat for the next destination. Select **Finish item scans**. Scan your badge. Confirm placement. |
| Replace or reprint | To replace a damaged box, scan the old and new boxes and your badge. Review the member and home changes. To reprint, select the existing identity and print its registered label. |

## Recover interrupted work

After a lost scanner or network response, reopen the session as the same worker. Read the
accepted observations, the current step, and the operation history. Resume the saved session
or retry the same confirmation. For an interrupted transfer, check the operation result and
the new Draft Site before starting another import. A stale preview requires a fresh review.

If the application recorded the wrong physical move, first verify the actual holding and
custody. Use an authorized movement or correction. Give a reason for a correction. Preserve both the original
event and the correction. An inventory discrepancy records an observation. Confirm any
change to Missing separately and give the reason. For a failed deployment after staff
resumed work, restrict new writes, preserve the database and its transaction logs, and
reconcile all committed operations before restoring service. A pre-upgrade backup alone
cannot recover subsequent movements or deliveries.
