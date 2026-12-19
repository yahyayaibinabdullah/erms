# Operate physical records and Spaces

## Install or upgrade

For a new instance, use the [database installer](../database/README.md). For an existing
instance, check the migration ledger and the installed application version. Migration 134
is the prerequisite for Spaces. Keep a recoverable database backup, including event
history, before the maintenance window. Keep the API, WebUI, and workers on the version
that matches the database. Run the release rehearsal on disposable databases before an
authorized deployment.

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
   requests, loans, Site transfer, and the seven Spaces privileges for `ALL_PRIVS`. Use the matching API and WebUI. Configure the
   physical-request message producers with the [current seed](../database/seeds/physical-request-notification-producers.sql).
   Activate their English and Arabic templates. Check pending deliveries,
   a due reminder, and the recipient's access. See the [notification setup procedure](physical-space-implementation.md#upgrade-and-activate-notifications).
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
11. Use the matching API and WebUI. On a new database, use the current schema.
   For both installation types, run the [Site notification seed](../database/seeds/space-wizard-notification-producers.sql)
   on the selected database. Run `tools/configure_hold_notifications.py` with
   `--feature space-wizard`, `--administrator-id` and `--operational-owner`.
   Use an authorized notification administrator and the name of the responsible team.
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
| Review requests and resolve conflicts | `physical_requests.manage` |
| Approve a referred request | `physical_requests.approve` |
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
7. Select **Back** to edit the movement. Wathiq keeps your reason and your
   child selections. To apply the movement, enter one reason for all
   changes and select **Save**. The selected children keep their assigned homes.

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
then **Review assignment**. Check the proposed locations. Enter a reason,
review the movement and confirm it. Use **More assignment options** for
other moves.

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
6. Enter the **Reason for the change**. Select **Back** to correct the movement
   or **Save** to apply it. After the save, check the box code in the confirmation.
   **Current location** shows the box code and **Awaiting box placement**.
   The assigned home keeps its reservation.

You can also start from **Assigned location**. Search there for the assigned address.
A box without a home appears even when you enter only part of the code.
**Select this box** changes the current location only. **Assign home** reserves
a location for the box. Choose a location, enter a reason, and select **Review home**.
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

Enter a reason. Select **Review placement**. Check each affected item. If an item
belongs to the box but is away, a home change updates only its assigned location.
Confirm that the box and its contents are at the destination. Select the placement
action. If the box or its contents changed, review the new information before you try again.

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
   zone shown. Set a later return time. Enter the purpose and any delivery instructions.
4. Select **Review request**. Use **Edit** to correct a section. Select **Submit request**.

Use **My requests** for items you requested or will receive. Search by title or
aggregation number. Apply a status to narrow the results. Select a row to see its
progress and actions. The Site can approve each item separately. When you change an
item, check its existing recipient and give a reason. The item needs a new decision.

Authorized staff can use **Staff queue** to review items or select several items for
the same handling action. Check the recipient and each label before you confirm.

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
4. Enter the reason and select **Review**. Check the addresses, box memberships, and reservations.
   Use **Edit** to correct the reason. Review the change again.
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
| Pick, dispatch, or hand over | Open the eligible request lines. Scan the selected items. Check the intended recipient at handover. Scan your badge and confirm. Record custody and **Taken to** at dispatch. |
| Receive and reshelve | Record the receiving space where applicable and the condition. For reshelving, scan the assigned terminal space, item, and assigned box when applicable. Scan your badge and confirm. Receipt stops borrower reminders. Reshelving completes the line. |
| Replace or reprint | To replace a damaged box, scan the old and new boxes and your badge. Review the member and home changes. To reprint, select the existing identity and print its registered label. |

## Recover interrupted work

After a lost scanner or network response, reopen the session as the same worker. Read the
accepted observations, the current step, and the operation history. Resume the saved session
or retry the same confirmation. For an interrupted transfer, check the operation result and
the new Draft Site before starting another import. A stale preview requires a fresh review.

If the application recorded the wrong physical move, first verify the actual holding and
custody. Use an authorized movement or correction with a reason. Preserve both the original
event and the correction. An inventory discrepancy records an observation. Confirm any
change to Missing separately and give the reason. For a failed deployment after staff
resumed work, restrict new writes, preserve the database and its transaction logs, and
reconcile all committed operations before restoring service. A pre-upgrade backup alone
cannot recover subsequent movements or deliveries.
