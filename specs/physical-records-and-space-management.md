# Physical Records and Space Management — Specification

| Project | Approval | Revision | Delivery status |
| --- | --- | --- | --- |
| ERMS / Wathiq | 21 October 2026 | 1.66, 31 December 2026 | See the [implementation record](../docs/physical-space-implementation.md) for completed work and verification by phase. |

## 1. Purpose and authority

Use Wathiq to find, store, move, lend, and receive physical records. This specification defines
the storage rules. The
[implementation plan](physical-records-and-space-management-implementation-plan.md) assigns
each requirement to a phase.

Revision 1.66 applies the approved [range, individual and branch
screens](physical-move-orders.md#plan-the-destination-of-each-box) to
SPM-05 and SPM-18. The same filters apply to each location selector.

Revision 1.65 applies [the approved Move orders workspace](physical-move-orders.md)
to planning and trip work. The space selector keeps the same criteria, access
checks, result order and page size. The directory counts orders separately.

Revision 1.64 applies [move orders](physical-move-orders.md) to physical group
moves. See [the approved decisions](physical-move-orders.md#10-approved-decisions)
for the worker, handover, review interval and paper controls.

Revision 1.63 specifies [review by box](#review-by-box) for group movements.

Revision 1.62 specifies [group placement in an area](#group-placement-in-an-area)
at each configured level.

Revision 1.58 adds [batch checks for recommendations](#61-contiguous-empty-space-recommendations--spm-18).

Revision 1.57 extends [request page checks](#access-checks-for-request-pages)
to item details and receipt selections.

Revision 1.56 separates event capture from preparation and delivery for
[all 28 physical request types](#grouped-physical-request-notifications).

Revision 1.55 defines three [notification test profiles](#notification-test-profiles).
The rules for the recipients of each message stay the same.

Revision 1.54 limits the work in each
[physical request notification transaction](#grouped-physical-request-notifications).

Revision 1.53 specifies [loan extension decisions](#loan-extension-decisions).
The original referral applies only to the initial request decision.

Revision 1.52 specifies the transaction and performance checks for
[packing a batch](#pack-aggregations-from-box-details).

Revision 1.51 specifies [grouped notifications](#grouped-physical-request-notifications) for all 28 types.

Revision 1.50 specifies [access checks and performance for request pages](#access-checks-for-request-pages).
Revision 1.49 specifies [shared Office preview filters](optimize-preview-rendering.md#deployment-amendment--warm-libreoffice-workers).
Revision 1.48 specifies [embedded PyUNO for picklists](#printed-picklist-and-date-changes-before-dispatch).
Revision 1.47 specifies [picklist transfers and failure reports](#printed-picklist-and-date-changes-before-dispatch).
Revision 1.46 specifies [picklist processing limits and verification](#printed-picklist-and-date-changes-before-dispatch).
Revision 1.45 specifies concurrent [picklist exports and barcode verification](#printed-picklist-and-date-changes-before-dispatch).
Revision 1.44 specifies the [picklist preview and its performance checks](#printed-picklist-and-date-changes-before-dispatch).
Revision 1.43 specifies [recovery from concurrent changes](#concurrent-physical-request-changes)
and the [shared working calendar](#notices).
Revision 1.42 groups the delivery settings.
Revision 1.41 separates [delivery and receipt](#recipient-acknowledgement-and-disputes).
Revision 1.40 specifies the [delivery location at dispatch and handover](#confirm-delivery).
Revision 1.39 specifies [recipient verification for one delivery](#confirm-delivery).
Revision 1.38 specifies the [delivery window and date proposals](#delivery-window-and-date-proposals).
Revision 1.37 specifies [movement reasons](#movement-reasons) and changes
[request rules 4, 11 and 21](#explanations-for-physical-requests).
Revision 1.36 changes [rule 7](#explanations-for-physical-requests) for approval by the requester.
Revision 1.35 specifies [advance approval during an earlier loan](#advance-approval-during-an-earlier-loan).
Revision 1.34 specifies [when an explanation is necessary](#explanations-for-physical-requests).
Revision 1.33 specifies separate receipt and reshelving in section 8.1.

Revision 1.32 specifies return requests and the rejection of extensions in section 8.2.

Revision 1.31 specifies the approval of loan extensions in section 8.2.
Revision 1.30 specifies the delivery window in Request details.

Revision 1.29 specifies the bilingual Word picklist and date changes before
dispatch. See sections 8 and 11.2.

Revision 1.28 specifies review in request details. See sections 8 and 11.2.

Revision 1.27 specifies grouped physical requests, picklists and recipient
actions. See sections 8 and 11.2.

Revision 1.26 specifies automatic registration and optional activation of
physical request notifications. See section 8.2.

Revision 1.25 specifies the referral recipients, request decisions and
the item link in the Inbox. See section 8.

Revision 1.24 specifies the return date in the two request queues and in
**Request details**. See section 8.2.

Revision 1.23 specifies the comparison of assigned homes and the fixed
confirmation control in **Place box**. See section 4.3.

Revision 1.22 specifies one review and one reason for each batch of
aggregations that a worker packs into a box. See section 4.3.

Revision 1.20 extends child selection to moves between boxes that await
placement. See section 5.

Revision 1.19 specifies the illustrated box list and the capacity of each box
in section 4.3.

Revision 1.18 specifies the selection of child aggregations in section 5.
Section 7 specifies the fixed information on an aggregation label.

Revision 1.17 specifies box numbers and access to box details for direct and
inherited locations. See section 5.

Revision 1.16 specifies when **Hierarchy wizard** appears in **Space actions**.
See section 3.1.

Revision 1.15 adds worker badge administration to User details. It keeps one active
identifier for the worker across self-service and administration.

Revision 1.14 specifies the illustrated scanner dialogs. It aligns permanent relocation
with permanent box placement for all packed aggregations.

Revision 1.13 specifies manual packing, temporary placement, and permanent placement.
It also specifies the three illustrated location dialogs. These changes use the existing
location permissions. They do not introduce a box transfer workflow.

Revision 1.12 specifies the Physical requests queues, selectors, and review steps.
See sections 8 and 11.2.

Revision 1.11 adds the campus illustration for Site storage capacity. See section 11.1.

Revision 1.10 specifies the storage capacity illustration for each level below a Site.
See section 11.1.

Revision 1.9 adds the illustrated Holdings groups and distinguishes box capacity
from access to the contents. See sections 4.3 and 11.1.

Revision 1.8 adds the compact grid, placement message, illustrated capacity, and
space action panel. Repeat the large Site performance checks after each change.

Revision 1.7 lets administrators set the Site export download period. All three space
detail tabs use the full width of the page.

Revision 1.6 adds background creation and transfer of Sites. A file can contain all the
spaces that the wizard creates. The destination controls the maximum upload size.

Revision 1.5 permits staff to register, label, and pack a box before its receiving Site is known.
Revision 1.4 defines the storage and loan checks for a change to Digital.
Revision 1.3 gives each Site its own levels and uses the Site code as the first part of each address.
Revision 1.2 defines how Wathiq stores and inherits aggregation locations. Section 5 specifies
the two location columns and the fixed IDs for Missing and Outside registered spaces.
Section 12 records the approved decisions. Section 13 lists the required checks.

Use the existing rules for security, resource types, event history, and notifications. This
specification replaces the text location codes in the earlier location design with references
to spaces. [Security](security-and-authorization-subsystem.md) ·
[Resource types](aggregation-and-record-types.md) ·
[Location and medium](resource-medium-vital-status-review-and-location.md) ·
[Event history](../docs/event-history.md) · [Notifications](notifications-and-messaging.md)

## 2. Scope and terms — SPM-01

| Term | Meaning |
| --- | --- |
| Space hierarchy | The ordered space types for one Site. Each branch at the Site uses these types. |
| Space | One physical storage location, such as a Site, room, or shelf. |
| Pseudo-space | A permanent system row in `spaces` for Missing or Outside registered spaces. It has no physical address or Site. |
| Terminal space | A space of the lowest configured type. An unfinished branch can end at an intermediate space. |
| Box | A movable container that can hold several aggregations. A box has its own identity. |
| Assigned location or home | The place where an aggregation normally belongs. |
| Current location | The place where Wathiq records the aggregation now. Section 8.1 covers custody outside storage. |
| Custody | The person or service responsible for an item during handling, transit, or a loan. |

Manage physical aggregations and the physical holdings of mixed aggregations. Request the
containing aggregation to borrow a record. Filing relationships alone do not establish physical
containment. The first release excludes individual record loans, packing by physical
dimensions, RFID, offline synchronization, external courier integration, and building access
control.

## 3. Hierarchies and codes — SPM-02

| Order | Space type | Recommended prefix | Example |
| --- | --- | --- | --- |
| 1 | Site | `ST` | `ST01` |
| 2 | Building | `BL` | `BL01` |
| 3 | Floor | `F` | `F02` |
| 4 | Room | `RM` | `RM12` |
| 5 | Bay | `BY` | `BY03` |
| 6 | Row | `RW` | `RW04` |
| 7 | Shelf | `SH` | `SH07` |
| 8 | Slot | `SL` | `SL08` |

Each Site owns one hierarchy. In **Create Site**, enter the Site name and code. Select the
**Levels below Site** in the standard order. Site is mandatory. The administrator can omit
any or all descendant types. For example, one Site can use Building → Room and another can
use Room → Shelf. Two Sites can have the same levels. Changes to one Site affect only that
Site. The hierarchy has no separate name or code.

Each child has one parent of the preceding configured type in the same hierarchy. Reject
repeated types, changes in type order, cycles, and links across hierarchies. Before changing a
Site’s levels, show the effect on assignments. Require an explicit mapping for affected
assignments. Reject removal of a populated level and any change that invalidates placement,
security, capacity, or history.

Use uppercase ASCII for recommended codes. Use at least two digits for generated space numbers.
Continue with three digits after 99. Permit meaningful codes such as `FG` for ground floor,
`FB01` for basement, or `RMARCH` for archive room. Compare codes without regard to case.
Siblings must have different codes. Site codes must be unique across the Wathiq instance.

Start the address with the Site code. Include each descendant code in order, for example
`ST01/BL01/F02/RM12/BY03/RW04/SH07/SL08`. Store assignments and labels against permanent
IDs. A code change updates the displayed address. It does not break a reference or change a
historical address. Keep physical storage order separate from the code. Never reuse a retired
scan identifier.

### 3.1 Site hierarchy creation wizard — SPM-14

In the Site preview and on **Properties**, show **Hierarchy wizard** under
**Space actions** only when all three conditions apply.

- The user has `spaces.administer` globally and at this Site.
- The Site has no sub-spaces. Any child counts, including an empty, deactivated,
  imported, or manually created child.
- The Site has at least one configured level below Site. For example, a Site
  configured for Rooms can have no Rooms yet.

Otherwise, omit the action. Keep **Edit Site levels** available to Site administrators.
Show the progress of an active operation separately. Check access and the Site
on the server at start and at creation. If another user adds a child after the
page loads, explain why the wizard cannot proceed and let the administrator browse the Site.

1. Use the levels selected for this Site. A Site-only hierarchy needs no wizard.
   Keep the configured order. For each
   included level, enter a positive whole number of children per parent. Name the actual parent
   in each field. For example, if the administrator omits Row, show **Shelves per bay**. If Row
   is present, show **Rows per bay** and **Shelves per row**.
2. Show totals as the administrator enters counts. Set the maximum security level for the new
   spaces within the Site ceiling. Collect required values or show the defaults. Apply the Site
   rules for boxes and capacity.
3. Use one **Review spaces** step. Show the Site name and code, the selected maximum
   security level, and the box rules. Show one row for each selected level in order.
   Include the level icon, the count per parent, and the total for the level. Show the
   total number of new spaces and the Site capacity in aggregations separately.
   For example, 2 floors × 3 rooms × 2 bays × 5 shelves × 4 slots gives 2 floors,
   6 rooms, 12 bays, 60 shelves, and 240 slots.
   - Select the lowest level first. Show an illustration of one space at the selected
     level, its immediate contents, and its capacity. For a slot, show one box and the
     maximum number of aggregations per box. Show **Unavailable** for an unknown limit.
   - Show one example address at the lowest level. When the user selects a row, change
     the illustration and highlight the corresponding code in the example. Keep the
     address in code order in both languages. Omit address ranges and lists of proposed spaces.
   - **Edit counts** returns to the first step and keeps the entered values. Show the
     revised totals before the user can select **Create spaces**.
4. On confirmation, check the Site and its levels again. Prevent a simultaneous manual creation
   or wizard run from adding spaces between the check and the write. Generate sibling codes,
   names, and parent links. Link each creation event to the wizard operation. If a reply is
   lost, return the result of the same confirmed operation on retry.
5. Save the request and return its ID immediately. Show the waiting state. During creation,
   show the level, the number of spaces processed, the total, and the percentage. Show progress
   in the wizard and on the Site. Mark a busy Site in the hierarchy. **Run in background**
   closes the dialog. The work continues if the administrator leaves the page or signs out.
6. Protect the Site against conflicting changes until the operation ends. Check access,
   levels, security and the empty Site again before creation. Create spaces in batches.
   Calculate the address of each parent once per batch. Keep a separate creation event
   with the full address for each new space. Save the entire tree and its events together.
7. After a restart, repeat unfinished work under the same operation ID. Discard uncommitted
   work first. On failure, show the cause and let the administrator review the counts and retry.
   On success, show the number of spaces created and open the tree if the Site is still selected.
   Keep the publication state. Page each branch independently.
8. Send the requester a Wathiq message on success or failure if the requester still has access.
   Use the same operation ID for notification retries. A delivery failure cannot undo creation.

An administrator can delete an individual space only if it has no children, holdings,
assignments, or reservations. Check physical boxes, physical aggregations, effective homes, box
home claims, and other live references at commit. Delete eligible leaves one at a time. A
childless intermediate space remains ineligible for placement. Keep its creation and deletion
history. Historical references alone do not prevent deletion.

### 3.2 Site JSON export and import — SPM-16

Use the [Site definition file format](site-definition-json.md) for matching keys, file limits, and an example.
Export a complete, consistent Site definition to a versioned UTF-8 JSON file. A Site can
contain holdings during export. The export includes collapsed branches, unused spaces, and
deactivated spaces. Screen filters and page limits do not restrict the file.

Do not set a maximum number of spaces for import or export. Read and write the export
in batches from one consistent snapshot. Release only the complete file. The destination
applies **Maximum upload size** to incoming files. This setting does not limit exports.

Run export and confirmed import in the background. Return an operation ID after acceptance.
Show progress and **Run in background**. In **Physical spaces → Site transfers**, show the
requester's operations in pages, with the newest first. Let the requester check progress,
download a completed export or open a new Draft. Check current access for each request.
A restart must keep the same operation ID. Send a Wathiq message on success or failure.
Do not include the file in a message.

When an export finishes, read **Site export download period** from application Settings.
Use whole hours, with a minimum of 1 and a default of 24. Save the deadline with the
completed export. A later change to the setting must keep all existing deadlines.
Show the date, time, and time zone in the transfer details and the success message.
At the deadline, block new downloads even if the worker has yet to remove the file.
Remove the expired file and keep the transfer history. The requester can export the
Site again if they still have access.

| Include | Exclude |
| --- | --- |
| Site details, selected types, parent links, codes, names, descriptions, translations, physical order, security ceilings, activation flags, and deactivation reasons | Boxes, aggregations, records, contents, placements, reservations, custody, requests, inventories, movement history, notification deliveries, and both system pseudo-spaces |
| Site settings for box usage, box capacity, terminal capacity, loan duration, reminders, and escalation | Accounts, credentials, grants, role assignments, source audit history, calculated counts, Full, and calculated eligibility |

Use file-local references for the Site and its spaces. Ask two independent questions
at export. Include the **security level settings** or leave them blank. Include the
**Contact User** or leave it blank. For a blank choice, write explicit null values. Omit the
original ID, code, name, and other matching information for that reference. Export choices
apply only to the file.

| Value in the file | Action in the destination |
| --- | --- |
| Included security level or Contact User with one match | Assign the matching destination value. Show it in the preview. Match a stable security code or user account identifier. A display name or source database ID is insufficient. |
| Included reference has no match or has several matches | Identify the level or user and the problem. Offer **Specify replacements** from existing destination data or **Cancel import**. Use bounded selectors. |
| Deliberate blank | Show **Not supplied**. Require the administrator to select a valid destination value for each required field or cancel. |

Document the matching identifiers and size limits in the file format. Reuse an explicit
security mapping for each occurrence of that source level. Check the destination order of
security levels. Resolve other external references, including configured notification
recipients. Import must not create users or security levels.

Preview the structure, totals, settings, mappings, and conflicts. Preserve readable codes and
names unless the administrator accepts a replacement for a conflict. Create a new Site with new
destination IDs and scan identifiers. Keep the source-to-destination mapping as import
evidence. Source labels cannot identify the new spaces. Do not merge with an existing Site.

Check the upload size in blocks before decoding the file. Check the format version,
references, space order, required
data, security, and storage rules. Reject cycles, invalid counts, unsupported settings, and
unexpected holdings. Bind the review to the file digest, choices and destination references.
After confirmation, check the file, role, mapped references and conflicting codes again.
Insert the spaces in batches, starting with their parents. Create the
entire Site and its descendants in one transaction. Failure or cancellation leaves no partial
Site. A retry of the same confirmation returns the original result.

**Every imported Site starts as Draft in the destination.** Each imported sub-space inherits
Draft, even if the source Site was Published. Keep the deactivation flags. Recalculate capacity
and eligibility locally. Before use, a destination administrator must publish the Site.
Imported children block the wizard.

Require `spaces.administer` globally and at the source Site for export. Use the normal Site
creation grants for import (section 9.1.1). Record the actor, time, Site, file version, and
operation ID locally. Record each imported space creation. The file grants no destination
authority.

## 4. Space attributes and eligibility — SPM-03

These fields apply to physical spaces in a hierarchy. Section 5 defines the two system rows.

| Field | Rule |
| --- | --- |
| ID, code, name | Store a permanent ID, a concise code, and a readable name. |
| Hierarchy, space type, parent | Only a Site has no parent space. |
| Physical storage order | Use this order to find adjacent spaces. |
| Description | Optional directions or identifying information. |
| Maximum security level | Require a reference to the security catalogue. |
| Publication status | Store Draft or Published on the Site. Show the inherited status on descendants. |
| Deactivation | Store the local flag. Require a reason when deactivating a space. |
| Slot count | Count all descendant slots. A slot counts itself. |
| Occupied, reserved, available, Full | Calculate from actual holdings and home claims. Use sections 4.3 and 4.4. |
| Effective eligibility | Show whether the operation is permitted and explain any restriction the caller may see. |
| Scan identifier | Use a unique, permanent identifier with an entity type. |
| Version and timestamps | Record the version, creation time, and last change time. |

**Site details — SPM-15.** Require a name, address, telephone number, and contact person.
A Site administrator can add or edit translations of the name and description in the
creation and edit forms for every space level, from Site to Slot. Each space has its
own translations. Use the user's preferred language for the tree, details, labels,
selectors, and import preview. Use the same language fallback as Users and Roles. A
selector must accept the displayed name, the original name, and the space code. Keep each
original name and all translations in the Site file. The code in a storage address stays
the same in all languages.

Store the telephone number as text to preserve its prefix and format. Select the contact from
existing users with a bounded search. Keep the selected user when the search changes. A contact
assignment grants no authority or custody responsibility.

Optional fields include the responsible service team, additional building contacts,
environmental notes, access instructions, and the time of the last completed inventory.

### 4.1 Security

A space can hold material at or below its maximum security level. Its effective ceiling is the
lowest ceiling on its path, including its own. Reject a child ceiling above an ancestor
ceiling. Check the highest level of all material that will move, including accompanying
aggregations and records. A separately stored child does not automatically move with its
parent.

Reject a lower ceiling or a change to security ordering that would invalidate a current
placement or an assigned home. Show conflicts within the user's access. Before a classification
change that would make storage incompatible, explain which holdings must move. Space security
does not grant content access or user clearance.

### 4.2 Site publication and deactivation

#### 4.2.1 Draft and Published Sites — SPM-17

A new Site starts as **Draft**. Authorized administrators can build it manually, run the
wizard, edit it, and delete eligible spaces. Exclude Draft Sites from ordinary operational
views. Reject placements, reservations, moves, and requests against Draft spaces through every
entry point, including direct IDs and scans.

The Site administrator selects **Publish** when the Site is ready for use. Require
`spaces.administer` globally and at the Site. Check the Site details, hierarchy integrity,
security, box usage, capacity settings, and at least one usable terminal space. An optional
capacity limit may remain blank. Check the current versions when publishing. If a check fails,
show the errors and keep the Site Draft.

Record the publisher and time. All sub-spaces inherit the publication status. Security,
deactivation, and capacity checks still apply. A Site that has been used cannot return to
Draft.

#### 4.2.2 Deactivation and existing homes

A flag on the Site, space, or any ancestor deactivates the space. Reactivating a child
cannot override an inactive ancestor. Show the reason to authorized users.

| Operation in a deactivated branch | Rule |
| --- | --- |
| Assign a new home, place a new box or item, or move one to a different space in the branch | Reject. |
| Keep existing holdings, home assignments, reservations, and loans | Preserve each one. |
| Request, dispatch, or receive an item already assigned there | Allow under the usual access, security, capacity, and custody rules. |
| Return a box or item to its retained home | Allow after the server verifies the existing assignment. A client-supplied return label is insufficient. |
| Move a box or aggregation out to an eligible space | Allow. A permanent home change releases the old claim. A later assignment back is a new assignment. |

### 4.3 Boxes, capacity, and reservations

A slot can contain one box. A box can hold several aggregations. The Site sets the maximum
aggregations per box. The default is **4**. When admitting another item, count each current or
assigned member once. A member away on loan keeps its place.

Show **Full** when the box reaches the applicable limit. Use the same limit
and membership rules as the storage check. If two Site limits apply, use the
lower limit. A box without an applicable Site limit has no full indication.
Include restricted members in this check. Only disclose the full indication
to a user who can view the box.

Show **Empty box** only if the box has no current or assigned members.
If the box has members but the user cannot view any, show **Contents restricted**.
If the user can view some members, list those members and show
**Some contents are restricted**. Use only visible members for the displayed
count, sort order and pages. Do not return restricted titles, numbers, IDs,
locations or counts. Keep the space capacity rules separate from box status.

| Slot measure | Rule |
| --- | --- |
| Occupied | A box is physically present, even if empty. |
| Reserved | An assigned box or an effective aggregation home claims the slot, even when the slot is empty. |
| Available | The slot has no current box, assigned box, or effective aggregation home claim. |
| Full | All applicable slots physically contain boxes. Show remaining capacity inside boxes separately. |

A slot can be both occupied and reserved. Do not add these counts together. Adding an item to
the same box within its capacity does not reuse the slot for a different box.

#### Box codes and replacement

Staff can pack records at a sending office before anyone knows which archive will
receive them. They need to label the box and record its contents before it leaves.
Requiring a Site at packing time would force staff to enter a false location or
leave the shipment untracked until receipt.

Provide **Physical spaces → Boxes → Register box** and the same option in **By box**.
Permit registration when the instance has no Sites. The worker selects an active
role assigned to them that has `spaces.administer`. That role controls access until
the first current or assigned space is confirmed. Require the usual permission to
change locations and access to the aggregation to pack it. Keep both space references
empty. Give the box its permanent code and printable label immediately. Until
staff select a Site, no Site-specific box limit applies. At first placement, check
the receiving Site's box policy. Check that the selected space can hold the box
and that its security ceiling and the Site's box limit permit all packed contents.
Complete these checks and the placement in one transaction.
The receiving Site then controls access. Keep the registering role in the history.

#### Boxes tab

Show the number of active boxes that the user can view. Show five boxes per
page in code order. Keep **Find a space or box** above the list. Let the user
sort by code, assigned address, current address or capacity in either direction.
Apply access rules and the selected order before page selection. Start a new
order on page one. Keep the order, submitted filter and page after registration.
Open the new box without putting its code in the search field.

| Column | Display rule |
| --- | --- |
| Box & reference | Show the box code above the external box reference. Show **No reference** if the field is empty. |
| Assigned location | Show the space name above the full address. Show **Not assigned** if there is no home. |
| Current location | Show the space name above the full address. If both addresses are the same, show a check and **At assigned location**. If there is no current address, show a clock and **Awaiting box placement**. |
| Capacity | Show the number of occupied and reserved positions together and the applicable limit. Show **Full** at the limit. Show **Empty** only for zero members. |

For the box bar, count each current member as occupied. Count an assigned
member as reserved only when it is away. The remaining positions are available.
Use blue for occupied positions, amber stripes for reservations and light grey
for available positions. Give the three counts in accessible text. If no Site
limit applies, show the member count or **Empty** and **No Site limit yet**.

If any member is restricted, show the applicable restriction and **Full**
when applicable. Omit the bar and the counts. For capacity order, use the
fraction in use. Group full boxes together. Group other restricted boxes
separately from boxes without a limit. Never sort by a hidden count.
Use a closed box illustration for a full or restricted box. Otherwise,
show folders only when the box has current members.

On narrow screens, put the two locations below the box code and capacity.
Keep the field labels and the sort controls. Let the user open the box from
anywhere on the row or with the keyboard. Show the registration date and time, the Site or
registering role, and the current and assigned locations. For each aggregation
the user can view, show its number and title. Mark physical presence as
**Occupied** and an assigned home as **Reserved**. Show both when both apply.
Keep **Print label** beside the box code. Group the permitted box actions below
the holdings.

An administrator can also register an empty box at a Site before selecting a storage
space. Require `spaces.administer` globally and at that Site. The Site controls
access to the box until placement. Registration assigns a tracking code and a scan
identifier. It leaves both locations empty and consumes no storage capacity.
Record the registration in event history. Apply the placement checks when a worker
assigns a home or confirms a physical location.

An authorized worker can pack a physical or mixed aggregation into a registered box
before the box has a current space. If the box has a Site, check its box policy, its
security ceiling, and its box limit. Count the aggregation in the box. Show its box
code and **Awaiting box placement**. Keep its current space ID empty. The current box
stops current location inheritance. Children that inherit from this aggregation also
show **Awaiting box placement**. Packing leaves the assigned home and its reservation
in place. Only a box with an assigned space can serve as an assigned home.

When a worker places the box at its destination, update the current space of each
present member in the same transaction. Check the destination and all affected
contents again. Record packing and receipt in movement history. An unplaced box
with contents cannot be deleted or used as an empty replacement.

#### Pack aggregations from box details

Use **Pack aggregations** to select one or more physical or mixed aggregations
for this box. Apply the existing box and aggregation movement permissions.
Show the box illustration, code, location or placement state and projected
capacity at selection and review. Count each current or assigned member once.
Show only new claims in the addition to the existing count. Apply the rules
for restricted contents and unknown limits above. A reservation for the
selected aggregation can supply its position in a full box.

1. **Select.** Start with an empty list. Search by part of the number or
   title. Browse the classification scheme and its aggregation branches.
   Accept repeated active aggregation label scans or exact aggregation
   numbers. A scan only selects the item. Show four results per page.
   Show the title, number and permitted current box information. Keep the
   list when the worker changes the page, query or selection method.
   Prevent duplicate entries and entries that would make no change.
   Stop new claims at a known visible limit. Apply the group transaction limit.
2. **Review.** Show the packing list with folder or box illustrations.
   Show the effect on assigned homes and the permitted inherited effects.
   Allow removal before saving. Repeat the review after a removal. Return to
   selection if the list becomes empty. **Back** retains the list and any note.
   **Cancel** discards unsaved changes.
3. **Save batch.** Enable Save after a successful review.
   Check versions, permissions, membership, custody, security, capacity and
   inherited effects again. Commit all changes and events in one transaction.
   Reject a stale review. Apply the movement reason rules to the batch.
   A retry of the same confirmation returns its receipt without a second move.
   Show success and refresh the holdings only after confirmation. Show the
   permitted members of this batch first. Highlight them and show any note.
   Start the next batch with no selections and a blank reason.

Check the movement permissions and source locations for the selected set.
Acquire the Site, storage root, box and aggregation locks in the established
order. Check the locked selection and destination again. Process a selected
child before its parent. Use the current inherited effects for the review
token, the access check, the summary and the history in the same operation.
Do not use a previous preview as evidence that a change is still permitted.
Do not prepare a full display row for each intermediate move. Retain all
movement and governance history. Roll back the preview, including its events.

Measure preview and confirmation separately for 1, 4, 10, 50 and 100
aggregations. Use one worker and then two workers with separate batches.
See the [test procedure](../docs/search-performance.md#controlled-search-and-packing-checks).

Keep the existing current and assigned membership choices where applicable.
An unplaced box without a home changes only current membership. Section 5
still applies when the worker starts from an aggregation.

**Manual receipt.** Staff can pack a box before the receiving store selects a space.
Do not require a destination or an assigned home to record this physical fact.
A box can arrive before staff decide where to keep it. Do not create a dispatch,
receipt, approval, or transfer case from a location change. A future bulk intermediate
transfer process can control these steps and the related evidence.

In **Place box**, show the box code, destination, packed contents, and home
reservations. Permit the worker to inspect the contents by page. Apply the same
visibility rules as in box details. Show restricted contents without protected counts.
Let the worker select an eligible terminal space with the illustrated hierarchy.
Show the Site, space name, full address, security ceiling, and storage rule.

| Selection | Current location | Assigned location |
| --- | --- | --- |
| **Place temporarily** (default) | Move the box and its present members to the destination. | Keep all homes and reservations. Keep an empty home empty. |
| **Place permanently** | Move the box and its present members to the destination. | Set the same destination for the box and each packed aggregation. Set the box as each packed aggregation's assigned box. Replace the previous homes. |
| **Assign a home to this box** | Keep all current locations. | Move the box reservation and the homes of its assigned members only. |

A member assigned to this box can be elsewhere. When the box home changes, update
that member's home. Never record the member as present because of a home change.
Apply the existing custody restrictions. Permit permanent placement at the current
address after temporary placement. Do not require staff to unpack and repack.

Apply the movement reason rules. In the review for temporary or permanent placement, use the
heading **Proposed placement**. Show the selected operation and the proposed
box locations. Keep the review separate from the write.

Show the affected members by page. Identify absent assigned members. Compare
**Existing assigned home** and **New assigned home** for each member. Use
the effective existing home, including an inherited home. Keep restricted
locations hidden. Show **Not assigned** for an empty home. For a temporary
placement, show the same home in both columns. For a permanent placement,
show the destination as the new home. For a change to the box reservation
alone, show the new home only for affected assigned members.

Show the number of previous homes to replace for permanent placement. Show
the replacement warning only if the review finds at least one replacement.
Keep the physical confirmation checkbox in the fixed footer above the
actions for temporary and permanent placement. Keep the placement button
disabled until the worker selects the checkbox. Clear confirmation when the
worker returns to the edit step. Check access, version, destination, membership,
security, custody, and capacity again. Reject a stale review. Write all changes
and their movement events in one transaction. Keep independent controls to clear
a location when no membership depends on it.

Give each physical box a permanent ID, scan identifier, and instance-wide tracking code. Use
`BX` followed by a sequence of at least six digits, for example `BX000001`. Continue from
`BX999999` to `BX1000000`. Allocate codes safely when users create boxes at the same time.

At registration, let staff record an optional **External box reference**, such as a
number supplied by the sending office. Show it in box details. The administrator
responsible for the box can add, correct, or clear it there. Keep it with that box
when the box moves. Different boxes can have the same external reference.

For example, `BX000042` is the human-readable tracking code. Its QR code and
barcode both encode a value such as `W1-B-550E8400E29B41D4A716446655440000`.
The last part is a UUID. Staff can find the box by its tracking code or by scanning it.

Allow gaps. Never reuse a code. Moving the box to another Site preserves its code and scan
identifier.

Reprint a damaged label with the same identity. Register a new physical box with a new identity
to replace a worn or torn box. In one authorized operation, transfer current contents and
assigned memberships separately. Include absent assigned members in the home transfer. Preserve
their actual current space, current box, and custody. Change a space reference only if the
current space or home changes.

Check capacity and security. Release the old box's occupancy and home claim while preserving
the replacement and item claims. A same-slot replacement must not commit two boxes in one slot.
Retire the old box once all current and assigned references are resolved. Prevent new
placements and memberships for that box. Preserve the old code, history, and link to the
replacement. Record each affected aggregation's change.

#### Aggregation box fields and location semantics

Store `current_box_id` and `assigned_box_id` as independent, optional references to registered
boxes. Display the box code. Derive the box's member lists from these references. Store the
aggregation's locations separately in `current_space_id` and `assigned_space_id` (section 5).

| Arrangement | Current location | Current box | Assigned location | Assigned box |
| --- | --- | --- | --- | --- |
| Box in its home slot | `ST01/RM01/SH07/SL03` | `BX000012` | `ST01/RM01/SH07/SL03` | `BX000012` |
| Box on a terminal shelf | `ST02/RM01/SH07` | `BX000012` | `ST02/RM01/SH07` | `BX000012` |
| Loose item on a terminal shelf | `ST02/RM01/SH07` | Blank | `ST02/RM01/SH07` | Blank |
| Item packed before receipt | Awaiting box placement | `BX000013` | `ST02/RM01/SH07` | Blank |
| Item on loan from its box | Outside registered spaces | Blank | `ST01/RM01/SH07/SL03` | `BX000012` |

Show the full address for each registered space. In one transaction, keep current members in
their current box's space. Keep assigned members' homes consistent with their assigned box.
Moving a box changes the current location of its actual contents. Moving its home changes the
home for each assigned member, including items away on loan. Preview each effect.

Taking an individual item out on loan clears its current box. Keep its assigned box and home.
Restore its current box only after staff confirm placement. Prevent removal of a box while any
current or assigned reference depends on it.

### 4.4 Capacity without slots

A Site may set a positive limit per terminal space, for example 40 aggregations per shelf or
200 per room. Count loose aggregations and boxed aggregations once each. The box itself
consumes no aggregation place. A terminal space is Full when the physically present count
reaches its configured limit. Available capacity excludes every present or home-assigned unit,
counted once.

If the limit is blank, capacity is unknown and Full is unavailable. Show a parent as Full when
all its terminal descendants are full. If any applicable limit is unknown, show Full as
unavailable for that parent. Slot count is zero in a hierarchy without slots.

Preview changes to the Site limit. Reject a reduction below existing commitments. Check the
receiving Site's limits on a cross-Site move. Serialize competing allocations so two users
cannot take the last place.

### 4.5 Optional boxes

| Site setting **Box usage** | New storage placements |
| --- | --- |
| **Required** | Place each aggregation in a box. |
| **Optional** | Permit loose and boxed aggregations in the same terminal space without slots. A slot still takes only a box. |
| **Not used** | Permit loose aggregations only. Reject this setting for a hierarchy that ends in slots. |

Box membership is optional for requests, scanning, moves, and reservations where loose storage
is valid. Use only configured terminal spaces. Preview a setting change. Reject it if it
conflicts with holdings or return commitments. Store these settings as Site data.

## 5. Aggregation locations and selection — SPM-04

Store **Current location** in `aggregations.current_space_id` and **Assigned location** in
`aggregations.assigned_space_id`. Each column is a nullable `bigint` foreign key to
`spaces.id`. Each field uses one column. No separate state columns are needed. Current and
assigned locations can belong to different hierarchies.

| Stored value | Current location | Assigned location | Meaning |
| --- | --- | --- | --- |
| `NULL` | Allowed | Allowed | If the corresponding box is also empty, use the nearest ancestor’s value. For current location with an unplaced box, show **Awaiting box placement**. |
| Positive ID | Allowed | Allowed | Reference to an eligible physical space of the configured terminal type. Display the full address. |
| `-2` | Allowed | Allowed | **Missing**. Require a nonblank reason when setting the field (section 5.1). |
| `-3` | Allowed with active custody | Prohibited | **Outside registered spaces**. The custody workflow records the destination and custodian (section 8.1). |

Seed exactly two pseudo-space rows in `spaces` with the fixed IDs above. Protect both from editing
and deletion. They belong to no Site or hierarchy. Exclude them from trees, wizard output,
capacity, reservations, physical inventory scopes, and Site definition files. Keep them out
of physical placement and scan destinations. Enforce the allowed values in the database.
Reject zero, `-1`, any other unlisted negative ID, and a positive ID with no matching row.
Reject `-3` in `assigned_space_id` even though its row exists.

Resolve each field independently. Stop at the first non-null value, including either
pseudo-space. For current location, also stop at an explicit current box. If that box has no current space, show **Awaiting box placement**. If the entire path has no value, display **Location not recorded**. This display
needs no stored Unknown value. A child can have an explicit value equal to its parent's
value. Keep explicit child values when the parent moves. Records show their containing
aggregation's effective locations as read-only values.

In **Advanced metadata**, show the box number above the full address in **Current
location** and **Assigned location** when that location has a visible box. For a
current box without a space, show **Awaiting box placement** in amber below the
number. Keep the source caption below the address or status. Use the box from
the aggregation that supplies that field. Apply this rule to child aggregations
and records. Do not copy a box between fields or store it on an inheriting item.
Keep the separate box fields for direct assignments in the main metadata.

Apply the existing location and source access checks before showing a box number.
If the user can see the number but cannot view the box details, show plain text.
Otherwise, make each visible number a link to the box details. Check access again
when the user opens the link. Apply the existing access checks to each member.
Keep the metadata dialog open when the user closes the box details.

After creation, use the governed location command to change either field or both together.
Apply the movement reason rules. Choosing to clear or inherit writes `NULL` to that side’s space and box fields.
An omitted field keeps its stored value. For example, clearing a child's current
location of Missing restores its inherited current location and records the change in history.
Its assigned location stays as it was. Keep ordinary metadata edits from changing these fields.

| Aggregation | Physical tracking and capacity |
| --- | --- |
| Physical or mixed, with at least one explicit location or box | Track the physical unit separately. Count it at its effective physical space when applicable. Missing and Outside registered spaces are explicit values. |
| Child with both fields inherited | Show its effective locations. The containing physical unit accounts for the space. |
| Root with no location | Show the absence of a location. Do not charge capacity to any space. |
| Digital-only | Reconcile existing location metadata at migration. Exclude it from physical capacity and loans. |

In the New aggregation dialog, show the current and assigned location and box fields
and the location reason only when the medium is Physical or Mixed. When the medium is
Digital, omit these values from generator previews and from the creation request.
Group these fields in a **Physical storage** section below **Date of next review**.
Keep the section collapsed when it opens without any storage values. For a child
aggregation, explain inheritance once in the section. Show one combined space and box selection for each side. Closing the section preserves the user's entries.

For an existing Physical or Mixed aggregation, block a change to Digital if it has an
explicit current or assigned location, a current or assigned box, or an active loan.
This includes Missing and Outside registered spaces. Check the aggregation's own fields.
An inherited location alone does not block the change. Complete the loan return through
reshelving and clear explicit assignments through the location action before changing
the medium. A change between Physical and Mixed keeps the assignments.
See [aggregation medium changes](resource-medium-vital-status-review-and-location.md#81-aggregation-medium-changes--approved-29-october-2026).

Wathiq derives separate tracking from medium and explicit locations. It needs no additional
tracking flag. Preview the impact on inheriting aggregations and records before a change.
Clearing one override restores inheritance for that field. Clearing both restores inherited
treatment. Check custody, box membership, reservations, and capacity before saving. Confirm
which separately tracked units physically accompany a parent. Apply section 5.3 when
destruction has removed a physical unit.

#### Move selected child aggregations

Show **Move selected child aggregations** when at least one child is eligible
and the worker changes the current location in one of these ways.

- From one registered space to a different registered space. Include children
  that have their own current location in the parent's effective source space.
- From a box that awaits placement to a different box that awaits placement.
  Include children packed separately in the parent's source box or in another
  box that awaits placement. Exclude children already in the destination box.
  Apply the box access rules even when the box has no Site yet.

Include only physical and mixed descendants that still have physical material.
Check view and location-change access before the count and page selection.
Omit missing items and items outside registered spaces. A change to the
assigned location alone does not qualify. Exclude inherited locations from
the list. Explain that children that inherit the current location follow
the parent automatically.

Show the parent number and title, the source and destination illustrations,
and the name and address of each space. Separate a name from its address with
a line break or a spaced middle dot. For a move between boxes that await
placement, show the source and destination box codes and the placement status.
Show each child's own current box code and status. Keep codes in left-to-right order.
Show four children per page in aggregation number and ID order. Show the
title, number and a checkbox for each child. Show paging controls only for
multiple pages. Keep the selection count across pages.

Start with no selection. **Confirm selection** applies the choices to the
form. Cancel or close discards the changes to the selection. Clear the
selection if the destination changes. Show the confirmed children separately
from other affected items in **Review movement**. **Back** retains the choices.
Only **Save** changes the locations. Check access, versions, the source,
the destination and the review token again. Move the selected children to
the same current space and box as the parent. Keep their assigned values.
Leave unchecked children at their source. Apply the changes in one transaction.

Provide one picker for current location and one for assigned location. Each selection
sets the space and box together. **By space** starts at the published Sites that the
worker can use. Open each level in physical storage order. At the last level, offer
direct storage if the Site permits it and list the eligible boxes for that side.
Show the aggregation number when available. Use **By space** and **By box** tabs.
Use the level illustrations from Storage capacity and the open box illustration
for packing. Use the same component for a box destination without the box tab.
Show a path back to each visited level and the parent name, ceiling, and box rule.
Show six spaces or twelve slots per page in a responsive grid. Show a local code
in a branch and the full address in search results. Support partial code, name,
and address searches. Filter by Site code and space type. Permit navigation from
a matching intermediate level. Show availability and the reason for a blocked choice.

**By box** lists accessible active boxes in code order, four per page. Both sides
include boxes without a home on an empty or partial search. Match part of a code,
external box reference, or the address for that side. Ignore differences in case.
Match a complete active barcode or QR identifier. Show the box code, reference
when present, and the applicable address or placement state. Show the capacity
only when permitted. A full box does not accept another member.

Page each branch and search on the server. Use the last submitted criteria for
paging. Start a new search on the first page. Keep the selected location across
searches. **Use location** copies the selection to the form. **Cancel** discards
the selection. Keep codes in left-to-right order in both English and Arabic.

#### Pack an aggregation in a box that awaits placement

Open **By box** first if the current box awaits placement. Keep **By space**
available. Identify the current box. Use the box illustrations from the box
list. Use the closed box when the worker cannot see the count. Offer
**Select this box** for each eligible destination that awaits placement.
If the box has no assigned home, also offer **Assign home** where permitted.

**Select this box** returns to the aggregation form. Set only the proposed
current location. Do not open a separate packing review or change the assigned
home. The worker must save the form to apply the change. In **Change location**,
show the source and destination with an arrow in the reading direction. Show
**Change box**, the assigned location, the applicable child selection and
**No changes saved yet**. A different destination clears the child selection.

Use one **Review movement** for the parent and any selected children. Show
the route, the projected number packed when the count and limit are available,
the assigned location and any confirmed children. If the only eligible child
is unchecked, identify the box where it stays. Keep other affected items in
a section that the worker can expand. Use **Affected records** only when
the complete set of other affected items consists of records.

For routine packing, omit **Reason for the change**. Put the focus on the
review heading. **Back** retains the selection. A new review must use
the latest choices. Enable **Save** after a successful review if all
required fields are complete. Use the token from that
review. Confirm success with the destination code only after the save.
Closing the form without a save must not move an aggregation.

#### Other location choices

Never put an unhomed box into the assigned field. A worker can reserve an empty
slot for an eligible box from the assigned picker. A home reservation requires
its own review and save. It remains if the worker cancels the aggregation change.
Offer a terminal space and **Missing**. For a child,
also offer **Same as the containing aggregation’s current location** or **Same as the
containing aggregation’s assigned location** in the corresponding selector. When editing a
root aggregation, offer **Clear this location**. The custody workflow sets **Outside registered spaces**.

Separate **Other location choices** from the search results. Give each choice an icon
and a short explanation. For inheritance, show the containing aggregation's address
when the worker can read it. For **Mark as missing**, tell the worker to enter a reason.

#### Movement reasons

Apply these rules to individual, batch and scanned operations. Use one
explanation for all related changes in one confirmation.

| Operation | Reason |
| --- | --- |
| Pack, unpack or change a box. Set, move or clear the current location. Place a waiting box. Make a temporary move. | Omit |
| Assign a first home or restore an inherited location. | Omit |
| Change an established home to another home. | Optional |
| Remove an established home without a replacement or an inherited home. | Required |
| Declare Missing, correct an inventory discrepancy or replace a physical box. | Required |

For a combined operation, a required reason takes priority. Offer one
optional note for a batch that can change existing homes. Mark required
fields with an asterisk. Reject a blank required reason. Check the effective
home again at confirmation. Keep review, physical confirmation, access,
capacity, version and custody checks. Keep any note when the worker goes
back to the same selection. Never apply a hidden note to another operation.

Write each movement and its history in the same transaction. Keep the
evidence in section 10, including each inherited change and its source.
Keep previous explanations and their access rules. If the worker gives
no explanation, leave it null. Do not insert substitute text.

In **By box**, offer registration under a role when the destination is unknown.
When registering at a known Site, offer a published, active
Site that allows boxes and accepts the aggregation's security level. Require the
existing Site administration and location-change permissions. Show the Site before
the worker confirms registration. Give the box its usual tracking code. Show the new
box in the picker. Let the worker select it. For assigned location, let the worker
select and save the box's assigned home first. Saving the aggregation confirms its
box membership. Cancelling the aggregation form preserves the registered box.

Exclude Draft Sites from operational selection. Keep historical values and deactivated homes
readable within the user's access. Permit the existing-home return in section 4.2.2. Recheck
eligibility on save. Protect inaccessible holdings in search results and counts.

### 5.1 Missing pseudo-space

Allow **Missing** for either location. Require a nonblank reason each time a command sets a
field to Missing. Enforce this on the server for individual changes, bulk changes, imports that
write locations, and inventory corrections. Keep the applicable reason for each affected
aggregation. Changing only current location to Missing preserves the assigned home.

Missing has no parent, capacity, or security ceiling. It cannot receive a delivery or return.
It overrides inheritance. Use the normal location-change permission. Record the declaration,
previous value, new value, reason, actor, and time in item and global history. A declaration
records the reported loss. It does not establish a physical move. An inventory discrepancy
alone cannot set Missing.

### 5.2 Custom code generators

A generator can read **Assigned location** or **Current location** to generate a value for
another aggregation field. Use the existing placeholders `{PRIMARY.ASSIGNED_LOCATION}` and
`{PRIMARY.CURRENT_LOCATION}`. A generator cannot write to either location field. Keep both out
of the target selector. Reject a location target in creation, editing, preview, generated-value
requests, and direct database writes. [Custom code generators](custom-code-generators.md)

When a user selects a registered space as an explicit input during aggregation creation,
resolve its ID on the server. Supply its full readable address as literal text to the matching
placeholder. For example, selecting slot `SL03` can supply `ST01/RM01/SH07/SL03`. Use the
same resolution for preview and save. A generated value already issued keeps its original text
after a rename or move.

If a required source is absent, identify the missing field. The generator cannot produce a
value until it has the required input. Do not fill the source from an inherited location or the
other location field. Keep the existing total length limit and exact-number checks. Do not pass
a database ID, box code, or custody note as the address. Keep existing valid patterns,
counters, and generated values. The box numbering rule in section 4.3 is independent.

The generator target restriction already exists. On upgrade, migration 134 stops and identifies
an enabled or disabled generator with a location target. The administrator must change its
target or explicitly retire it before retrying the upgrade. Disabling it is insufficient.
Preserve retired definitions and their history. A generator that only reads locations remains
valid. [Migration 134](../database/migrations/134_code_generator_location_targets.sql) ·
[Generator source tests](../backend/services/api/tests/test_code_generator_text_sources.py)

### 5.3 Confirmed physical destruction

Use the existing disposition confirmation for each physical item. Wathiq checks that evidence
with `disposition_private.physical_item_remaining`. The confirmation identifies the individual
items destroyed. Storage changes take effect before final disposition status 10. If a mixed
unit enters status 13 after termination, preserve its digital material. Its destroyed physical
holdings stay out of storage and loan counts. [Destruction process](destruction-process.md) ·
[Disposition](disposition.md)

At confirmation, release only the destroyed physical unit's current placement, assigned place,
and box membership claims. Stop counting it as present, reserved, or expected in inventory.
Exclude it from physical requests, picking, and dispatch. Apply the same rule to a pending
request before staff act on it. Use the confirmation in the same transaction as the storage
changes. Retrying must not release capacity twice.

A surviving box still occupies its slot, even when empty. Keep the places of other box members.
A confirmation for an individual record does not release its surviving aggregation's place.
Keep the destruction evidence and apply the existing rules to surviving digital content. Do not
record a fictional move or return, or automatically close a loan. Section 10 covers movement
history after final destruction.

## 6. Bulk relocation and reassignment — SPM-05

Follow [MO-01 to MO-12](physical-move-orders.md) for group moves. This rule
also applies to a group of one. A preview and a draft hold nothing. Release
all the reviewed units and destinations in one transaction. Keep their
recorded locations until the worker confirms the physical work.

| Operation | At pickup | At placement or assignment |
| --- | --- | --- |
| **Move only** | Show storage transit. Keep the home. | Set the current location. Keep the home. |
| **Change assigned location** | No pickup or order. | Change the home at confirmation. Keep current location and custody. |
| **Move and reassign** | Show storage transit. Keep the home. | Set both locations. Keep the custody of absent members. |

Include active holds in each check of an item or destination. Apply this
rule to direct placement, scanning, changes to a Site and physical requests.
Count a current place, a reserved home and a hold for the same unit at
the same location once. See [capacity examples](physical-move-orders.md#4-capacity-and-competing-workers).

Apply the **Place box → Place permanently** rule to manual and scanned permanent
relocation. Set both locations of the box and each packed aggregation to the destination.
Set the packed box as each present aggregation's assigned box. Replace any old reservation,
including a reservation in another selected box. Apply this rule if the box has no previous
home or is already at the destination. Use the reviewed grouping if the worker explicitly
packs an aggregation into a selected box.

For an absent aggregation assigned to the box, change only its home reservation.
Keep its actual location and custody. If its current box is also in the group, its
current box determines both locations. Count each aggregation once. Show the effective
changes before confirmation. Reject a permanent relocation without physical confirmation.

Select items, a source space, or its subtree. Specify whether the source matches current
location, assigned location, or both. The destination can be in the same hierarchy or a
different hierarchy. For an intermediate destination, map each unit to a terminal space.
Support explicit source-to-destination branch mappings. Do not infer a match from similar
codes.

In **Assign or move a group**, show the movement illustration and the Site.
Keep **Operation**, **Source** and **Destination** in this order. Show the effect
of the selected operation. Use **Move only**, **Change assigned location** and
**Move and reassign** for the three modes in the table. Keep the scan labels.

Start with the selected space as the source. Do not preselect a destination.
Let the user select individual boxes and aggregations instead. Keep explicit
grouping available. Show changes to the current selection before review.
Offer a single terminal destination, placement in an area, contiguous
recommendations, explicit destinations per item and branch rules. A recommendation can
start at the Site without a destination. Do not count the capacity of the same
space twice. Discard obsolete mappings when the group or mode changes.
Use a separate review. **Back** restores the draft. Require physical confirmation
for **Move and reassign**. Do not require a reason for a routine move.

Use [MO-04 and its placement screens](physical-move-orders.md#plan-the-destination-of-each-box)
to show the selected group. Use the existing box or space illustration for
each unit or branch. Retain edits across five-row pages. Accept the edits
as a group. Keep the last accepted plan if the worker goes back.

For **Set per item**, require one final location per independent unit.
Show the source and destination. Keep the full address available when
the table omits a common prefix. Disable a slot already in use by another
box in the plan. An aggregation in a moving box follows that box.

For **Map branches**, group the units by their source at the selected
level. Require one destination branch per source. Check all applicable
origins if the worker selected both location types. A mapped destination
can have a different level. When all units are boxes and each destination
uses slots, offer **Allocate slots automatically**. Check all pairs
together. A slot can occur only once, including when branches overlap.
Honor explicit choices inside a branch. Allow a manual correction in that
branch. Clear only the affected assignments if the worker changes one pair.
If the plan cannot fit, return no allocation. Do not substitute a nearby
branch or release part of an order. For other terminal types, apply the
capacity and physical checks in MO-06.

Use the illustrated location browser for the source, destination, recommendation
area and mappings. Keep the mode controls, search fields, breadcrumb path,
paging controls and selection outside the scrolling results. Read up to five
search results, six branches or twelve slot tiles per page. Apply submitted
criteria to all pages. A new search starts at page one. Keep the selected
address visible. Apply it only on **Use this space** or, for an individual
slot, **Use this slot**. **Cancel** keeps the
previous value. Support keyboard operation and both reading directions.

Open **Search** without results. Show **Name, code or address** and **Site**.
Put **Space type** and **Security level** under **Filters** in both selectors.
Show the number of these two criteria in use. Keep their values when the worker
closes the panel. **Reset filters** clears the two secondary fields. The next
search uses the edited fields. Paging still uses the last submitted criteria.

Opening the panel, typing and changing a filter do not submit a space search.
A bounded lookup can supply options for a field. Keep **Search** disabled
until there is a criterion. A Site limits the scope. The Site alone
does not start a search. Require a name, code, address, space type or
**Security level**. Match the selected level to the exact maximum security
level of the space. Apply all submitted filters together. Do not send a
search request when the user clears the filters.

Include occupied and reserved spaces in source results. For destinations,
check active ancestry, capacity, reservations and the applicable box rules
before page selection. Exclude full spaces and reserved slots. Include a
branch only if it contains a suitable destination. In **Browse spaces**,
show unavailable terminal spaces for reference. Disable their selection.
Check the full group again at review and confirmation.

For a destination search, calculate availability once for each permitted
terminal space. Include each applicable ancestor once. Keep the response
target of three seconds. Test a Site with 78,524 spaces below it. Include
a search with only a Site and a security level.

Keep the interface available during a search. Prevent duplicate submissions.
Cancel obsolete reads when the user closes the selector or changes the view.
Stop a group selector statement after five seconds or at the shorter database
limit. Use this limit only in the selector transaction. On timeout, keep the
inputs, show a message and let the user retry. Do not apply a late result.

For **Individual items**, use separate **Boxes** and **Aggregations** tabs.
Require a box number, aggregation number or title for a text search. Permit
part of the number or title. Alternatively, browse boxes by location or
open **Browse by classification**. Show the classification schemes first.
After selection, show the root classifications, then the children of the
selected classification. At a terminal classification, show the eligible
root aggregations. Let the user open a parent to see its child aggregations.
Read only the selected branch. Show up to four schemes, six branches or
five items per page. Keep selections across tabs, branches and pages.

Show each item's number and locations. Show the medium for an aggregation
and the capacity for a box if available. Selecting both does not create a
packing instruction. Show the optional assignment step only when the
selection contains both types. Use the operation to distinguish a physical
move, a home reservation and a change to both. Remove related assignments
when the user removes an item. Apply the selection to the draft only on
**Use selection**. These steps do not change storage or custody.

Preview the mode, items, counts, source and destination addresses, inherited effects,
membership, reservations, and conflicts. Apply the movement reason rules. Check each affected unit, source and
destination permissions, security, capacity, versions, and custody. A new destination must be
Published with active ancestry. Verify the retained-home exception for a return to a
deactivated space.

One confirmation commits the whole group in one transaction. Include all location, membership,
reservation, and history changes. On conflict, roll back the whole group. Internal processing
in batches must use the same transaction. If the group exceeds the supported transaction limit,
report the limit before any write. Return the original result on retry. A database rollback
cannot undo physical handling.

A storage move cannot check an item out or change its custodian. A home change for an item on
loan changes its planned return destination. Notify the responsible participants.

#### Review by box

For SPM-05 and SPM-13, use one **Review movement** design in **Assign or
move a group**. Use it for both area methods, exact destinations, manual
mappings and contiguous spaces. Show the operation, Site, movement
illustration and any reason. For an area, show the selected method and
destination address. Use the exact destinations from the server preview.
Do not calculate a new route when the worker changes the page.

Show the total number of boxes and affected aggregations. Show five
rows per page. Show one row with a box illustration, code, source,
destination and aggregation count for each box. Use the resulting current
box for a physical move. Use the resulting assigned box for a change of
assignment only. Match by ID. Show each other aggregation in a separate
row. Count each affected aggregation once. Keep the group limits.

Show shared address prefixes above the rows if the rows use short
addresses. Distinguish areas that have the same name. Open a row to see
the complete addresses, current and assigned changes and the related
capacity changes. Let the worker expand an aggregation to see its
affected aggregations and records. Identify a partial list if the
preview contains only a sample. Show only authorized data. Support
**Previous**, **Next** and return to the applicable list page.

Show each affected space once in **Slot changes** or **Capacity changes**.
Compare occupied, reserved and available counts before and after the
operation. Keep unknown values unknown. Show source and destination
totals only for separate sets with comparable units and complete coverage.
Show **Before** and **After**. If a total includes several spaces, give
access to each address through **Details**. Explain retained reservations
only if the preview shows that result.

Keep page controls and group actions outside the scrolling list. Use
left-to-right codes in both languages. Permit confirmation only from
the group list. For a physical move, show **Review and release**. Send the
original proposal and preview token for the complete group. Permit **Save
draft** or **Release move**. Confirm pickup and placement in the order.
For an assignment alone, keep the direct confirmation.

#### Group placement in an area

In the main **Destination** selector, permit a Site, Building, Floor, Room,
Bay, Row, Shelf or Slot. Use only the levels in the Site template. A
terminal space is an exact destination. A space above that level is an
area. In **Browse spaces**, the worker can select the open area even
when it has children. In **Search**, the worker can select an eligible
area directly. Keep **Set per item** limited to terminal destinations.

If the worker selects different source and destination areas of the same
type, require a choice before **Review movement**. Use these rules for
all three operations.

| Method | Rule |
| --- | --- |
| **Preserve relative positions** | Require the same configured levels from each selected area to its terminal level. Use the selected source location criterion. Match the storage order at each level below the source to that below the destination. Ignore codes, names and the order of the two areas. Require a single position on each side. Stop if a position is missing, ambiguous, inactive or incompatible. Do not substitute another position. |
| **Recommend available spaces** | Use only active terminal spaces in the selected area with known free capacity. Allow gaps. Check clearance, access, reservations, box rules, membership and actual demand. A Slot takes one box. At other terminal levels, use the remaining aggregation capacity. Try another arrangement if the first arrangement fails. Return a complete proposal or a conflict. |

For individual items or different levels, use **Recommend available spaces**
for an area. There is no common relative path. If **Both locations** gives
two different source positions for the same unit, reject relative placement.
Keep the separate **Recommend contiguous spaces** option in section 6.1.

For example, for a move between Bays, storage orders 2, 4 and 3 below
the first Bay select Row 2, Shelf 4 and Slot 3 below the second Bay.
If Slot 3 is reserved for another box, stop the relative placement.
The worker can then request available spaces or set the locations manually.

Use one placement method per proposal. For an area, send the destination
ID and strategy with the selection. Show the method, area address and the
exact terminal address for each affected unit at review. Keep the method
on **Back**. Clear it when the source, operation or destination changes.
Do not commit a partial plan. Check the source, permissions, hierarchy,
limits and reservations again under the Site and contents locks. Reject
confirmation if the resulting mapping differs from the reviewed mapping.
A preview creates no reservation.

### 6.1 Contiguous empty-space recommendations — SPM-18

Show one [complete range](physical-move-orders.md#choose-a-complete-range)
per choice. Show up to five choices at a time. Show the first and last
addresses, the number of spaces and, where applicable, a numbered slot
map. Link each number to a box in **View boxes**. A one-box group can
have a one-slot range. Select a row to inspect the proposal. Require
**Use this range** to accept it. If no complete run exists, the worker
can change the area or select a different method.

Offer **Recommend contiguous spaces** for a selected group in one Site. Use the selected mode
and the actual demand. Find a run of empty terminal spaces that can hold the whole group. Use
configured physical storage order through the selected hierarchy levels. Cross a shelf, row, or
room boundary only when that order establishes continuity. An occupied, reserved, deactivated,
or inaccessible space breaks a run.

An empty candidate has no physical box or separately tracked aggregation. It must also have no
assigned home or reservation. Check publication, active ancestry, security, scope, and content
access. Exclude intermediate spaces and special location states. A recommendation makes no
reservation.

- In a slot, count one box. Count an aggregation selected with its box only once. Check the
  destination limit for each box, including its absent assigned members.
- In a terminal space without slots, count loose and boxed aggregations against the same limit.
  Unknown capacity cannot prove that a group fits.
- Apply the Site's Box usage rule. Require an explicit grouping when items need boxes. A
  recommendation cannot create boxes or repack items.

Read the selected boxes and their current and assigned members as sets.
Apply the transaction limit to the distinct selection. Check movement access,
the source Sites and the registration roles of unplaced boxes. Keep the
current and assigned branches separate. An explicit child selection stops
inheritance on that side. Find the distinct affected IDs before reading
their physical state and security levels. Check access to all affected records
and aggregations together. Count an inherited unit only once per destination
box or loose aggregation. Reject the whole recommendation if access fails.

Show full addresses, the item-to-space mapping, and required and available capacity. Page
results. When no run fits the whole group, say so. Do not substitute a partial or scattered
allocation.

On confirmation, lock or otherwise protect the selected units and affected spaces. Recheck the
exact mapping, order, versions, availability, permissions, Site settings, and security within
the transaction. Manual assignments, scans, and recommendations share the same checks. If
another operation took a place, commit nothing. Let the user refresh the recommendation. Never
change a confirmed destination silently.

## 7. Labels, scanning, and worker attribution — SPM-06

Provide QR and Code 128 labels for spaces, aggregations, and registered boxes. Print a readable
code. Space labels include the full space address. A box can move between Sites, so its
label shows only the permanent box code, the two scan symbols, and their readable identifier.
Show only the aggregation number, QR code, Code 128 barcode and readable
identifier on an aggregation label. Use the same data in the single preview,
the A4 preview and each printed copy. Omit the title, box number, addresses
and placement status. A move or a change to a box must keep the active identifier.
Keep current placement information in the authorized metadata views.
Show the current and assigned addresses in box details. Encode a version, entity type, and stable
identifier. Keep titles, security data, credentials, and changeable paths out of the encoded
value. Resolve the identifier on the server after sign-in and authorization. Block retired
identifiers and retain their history.

Print four identical labels on one A4 portrait page. Leave space between the labels
so staff can cut them apart. Each copy includes the QR code, Code 128 barcode,
readable identifier, and the same authorized label text.

For a space or aggregation, keep the button label **Retire identifier**. Before retirement, explain that both
symbols on every printed copy will stop working, a new identifier will be issued,
and a replacement label must be printed. Allow cancellation before confirmation.

The performing worker signs in and scans their own badge. Require the badge and session to
identify the same active user. Record the authenticated actor and verified worker separately.
Reject a mismatch. A badge cannot sign a user in, grant authority, or approve a request.
Supervised attribution to another worker is outside this release.

Use **Print my badge** to issue or reprint the active worker label. Both symbols
contain `W1-W-` followed by the 32 hexadecimal digits of a generated UUID.
The server links the UUID to the worker's user ID. Keep the worker's name,
username, and employee number out of the encoded value.

#### Worker badge administration — SPM-06

User administrators can issue, inspect, print, and replace the badge of an active person.
Use the [Worker badge section in User details](organization-structure-browser.md#103-actions).
Opening the page must not issue a badge. An administrator and the worker use the same
label register. Print four identical copies on one A4 sheet. Each copy contains the
worker's name, QR code, Code 128 barcode, and readable identifier.

Reprint a damaged badge with its current code. To replace a badge, require confirmation
and a reason of 1 to 500 characters. Reject a blank reason or a badge code in the reason.
Retire the old identifier and issue its replacement in one transaction. Reject concurrent
changes to the same badge version. Refresh the masked view if the version changes.
Reject the old code on all copies, including at confirmation of a pending scan.
Check the signed-in worker and all operation permissions as before.

Record `WORKER_BADGE_ISSUED` for a first issue, including the first **Print my badge**.
Record `WORKER_BADGE_REPLACED` for a replacement. Retain the actor, time, and replacement
reason in user event history. Exclude the badge codes. A reprint does not issue a badge.
Keep existing labels valid. Omit the issue date if no issue event exists.

### 7.1 Inventory — SPM-07

For each manifest, follow child aggregations from the applicable parents.
Keep current and assigned locations separate. Do not scan all aggregations
again for each level. Preserve the snapshot and all access checks.

Start a direct-space or subtree inventory. Capture the expected manifest and its version from
current physical placements. Exclude confirmed destroyed items. Scan the space and each
observed unit. A box scan confirms the container only. Check for changes to the manifest before
submission.

Report items found as expected, expected but unscanned, found elsewhere, or unresolved. Protect
inaccessible items in counts and results. Record limited scope when the worker lacks access to
the complete inventory. Record an incomplete survey as incomplete. Store observations and
discrepancies. A location correction or Missing declaration requires a separate authorized
action with a reason.

### 7.2 Scanned moves — SPM-08

The default mode is **Move now**. Scan the destination and the selected items. Review the
sources, destination mapping, mode, and conflicts. Apply all rules in section 6 at
confirmation. A storage scan cannot check out an item or receive a loan return.

Use **Scan another destination** to start the next group. Until the worker scans a new
destination, permit a return to the previous group. Preserve the earlier mappings.
Show each current and assigned location before and after the change. Mark a retained
location as unchanged. Apply the movement reason rules. For permanent relocation,
require the worker to confirm physical placement in addition to the badge check.

### 7.3 Additional scan actions

Support pick-list checks, dispatch, handover, return receipt, reshelving, label reprint, and
physical box replacement. The worker's explicit confirmation attests to the observed action.
Use the sequences in section 7.4.3.

### 7.4 Scanner hardware and application workflow

#### 7.4.1 Hardware and connection requirements

Use a **2D imager** that reads **Code 128** and **QR**. For the standard browser workflow,
configure keyboard output and an **Enter** suffix. HID means *Human Interface Device*. In HID
keyboard mode, the scanner sends the decoded characters as keyboard input. Wathiq accepts each
code, collects the group, and performs the selected operation.

| Device | Connection |
| --- | --- |
| USB scanner | HID keyboard input on the connected computer |
| Bluetooth scanner | HID keyboard input on a compatible paired computer, tablet, or phone |
| Mobile computer with an integrated scanner | The manufacturer's keyboard output sends text to the browser. Zebra DataWedge is one example. |
| Phone or tablet camera | Optional camera decoding in Wathiq, with browser camera permission |

Verify the model's supported codes, host, keyboard layout, interface mode, and suffix. Standard
keyboard input requires no manufacturer SDK. Proprietary interfaces require their own
integration. Use an online, authenticated session. Provide accessible manual code entry.

Manufacturer documentation describes each interface.
[Keyboard input](https://docs.zebra.com/us/en/scanners/general/sp72-prg/c-sp72-keyboard-wedge-interface.html)
·
[Enter suffix](https://docs.zebra.com/us/en/scanners/multi-plane/mp72pg/r-mp72-enter-key.html)
·
[Bluetooth HID](https://docs.zebra.com/us/en/scanners/general/ds4-series/ds4678-prg/radio-communications/radio-communications-host-types/keyboard-emulation-%28hid%29/hid-bluetooth-low-energy-%28discoverable%29-.html)
· [DataWedge keyboard output](https://techdocs.zebra.com/datawedge/7-6/guide/output/keystroke/)
·
[Example 2D scanner](https://prod-www.zebra.com/us/en/products/spec-sheets/scanners/general-purpose-scanners/handheld/ds4600-dpe.html)

#### 7.4.2 Common application interaction

For **Move or assign items** and **Take inventory**, show the selected space name and
code. Show four steps. The first step is **Destination** or **Space**. The next steps
are **Items**, **Your badge**, and **Review**. Identify the active and completed steps.
Use the approved illustrations for the destination, inventory, items, badge, and receipt.
Mirror the layout in Arabic. Keep codes and addresses in left-to-right order.

Show three movement choices with their effects on current location and assigned home.
For inventory, show **This space only** and **Include sub-spaces**. Select the latter
initially. Set the mode or scope before the first scan. Keep the input ready for a
keyboard scanner. Permit manual entry. Show the scanned items and their count from
the item step. Keep the operation controls available when the list scrolls.

For inventory review, count the visible items in each outcome across all pages.
Show unresolved scans and incomplete, limited, or changed inventories separately.
Explain that inventory does not change locations. Permit the worker to resume scanning
before confirmation. Require a new badge check after the worker resumes scanning.
Closing the dialog keeps a staged session. Ask for confirmation before cancellation.
After confirmation, show a receipt and a choice to close or start another scan.

1. Sign in and select the operation. Wathiq shows the next expected scan and puts focus in the
   scan input.
2. Scan a label or enter its code manually. Enter ends **one scan**. It cannot confirm an
   operation or activate an unrelated button. Detect complete scans without relying on typing
   speed.
3. Wathiq checks the code on the server. Show acceptance or a safe error for an unknown,
   retired, wrong-type, duplicate, or inaccessible code. The scanner beep only means the
   scanner read a label.
4. Update the staged list, count, full addresses, and box codes. Keep focus ready for the next
   scan. Count each item once, including an item scanned with its box. For movement, include
   the box's actual contents.
5. Finish item scanning. Verify the worker's badge for operations that require worker
   attribution. Show the action, worker, units, location effects, mapping, and conflicts.
   Require a separate confirmation. A badge scan alone does not confirm the operation.
6. Recheck the operation at commit. Record observed time and server time separately where
   needed. Recover the session after a lost response. A retry must not repeat the transaction.

#### 7.4.3 Interaction for each scan operation

For each group below, the worker reviews the selected items and confirms the action. Request
lines can be processed in explicit subsets. Never omit a failed item from a confirmed group.

| Operation | Scan sequence | Result of confirmation |
| --- | --- | --- |
| Inventory | Choose direct space or subtree. Scan the space, each observed item or box, then own badge. Review discrepancies. | Save the attributed observations. A box scan cannot verify unseen contents. |
| Bulk assignment or move | Select mode. Scan destination, boxes or items, then own badge. For several destinations, verify each terminal mapping. | Commit the whole group or none. A single slot cannot take several boxes. |
| Pick list | Open the approved request. Scan selected items and own badge. Review mismatches. | Record which items the worker picked. The return clock starts at actual dispatch. |
| Dispatch | Open eligible lines. Scan departing items and own badge. Check custody and the optional delivery location. | Record actual dispatch, outside location, custody, and per-line deadline. Keep each item's return claims. |
| Delivery or handover | Scan items on dispatched lines. Verify the recipient once for the selected delivery. Use the recipient badge if available. Scan your own badge. | Record the handover report. Wait for the recipient to accept custody. |
| Return receipt | Scan the returned items and your badge. Record the condition. Add discrepancies and a staging area if applicable. | Transfer custody to the worker. Stop borrower reminders for received lines. Keep reshelving open. |
| Reshelving | Scan the assigned destination, the assigned box if applicable, and the items. Repeat for each destination. Scan your badge. | Check each home and box again. Record placement and complete only the verified lines. A different home requires a governed reassignment. |
| Label reprint | Scan the existing entity or find it by authorized lookup. Review the identity and select reprint. | Print the same identifier. Preserve the box and its placements. |
| Physical box replacement | Identify the old and new boxes. Check transferred contents, assigned members, placement, and own badge. | Transfer the memberships and retire the old box under section 4.3. Retain the custody of absent items. |

## 8. Requests, loans, delivery, and return — SPM-09

A requester selects one or more aggregations they can view. Collect the purpose, requested
delivery or collection window, proposed return date, instructions, and recipient. Check the
existing privileges, resource permissions, type access, and clearance in search, selection,
scans, and direct API requests. Check the recipient's access. An approved loan grants no access
to content.

For a new request, show the signed-in requester as the initial recipient. The requester
can select a different recipient. This does not change the requester. For an amendment,
start with the recipient and aggregation of the selected item. Keep the selection during
navigation between steps. Check the items and the recipient before the delivery step.
Repeat the checks at submission. The initial selection gives no additional access.

Allow requests for physical aggregations and the surviving physical holdings of mixed
aggregations. Section 5.3 applies to open requests and dispatch. Exclude digital-only
aggregations and independent record loans. Preserve existing controls on digital material.

Keep a request header and a separate line for each item. Support partial approval, dispatch,
delivery, receipt, and reshelving. Keep the other lines open. Record each transition, actor,
time and version. Keep each explanation that the user gives.

| Stage | Line states in order |
| --- | --- |
| Review | `submitted` → `under_review` → `awaiting_approval` (if referred) → `approved` |
| Delivery | `preparing` → `in_transit` → `awaiting_acknowledgement` → `on_loan` |
| Recipient response | From either delivery state after dispatch, accept custody or report `delivery_disputed`. |
| Return | `return_in_transit` → `received` → `reshelved` |

Use `rejected` and `cancelled` before dispatch. During delivery, record delivery or its failure. Request a return only after delivery.
Calculate overdue from the outstanding obligation and its due timestamp.

The Site administrator reviews availability, competing periods, loans, access, and delivery.
Show conflicts. The administrator can reject a request or propose a new
window for requester acceptance. If the administrator stops without a decision,
keep the request unchanged. Do not offer **Keep in queue**. A filing ancestor and descendant conflict only if they
claim the same physical unit. Prevent overlapping exclusive allocations during concurrent
approval.

An administrator may decide a routine request or refer it to an authorized approver with
`physical_requests.approve`. There is no automatic priority or referral based on security
category. Record the referral, the decision and each applicable explanation. Block dispatch while the decision
is pending.

In **Refer for approval**, identify the item, requester and Site. List each
eligible person once. Show the person's name and role. Exclude the requester.
Check the active account, effective role assignments, global approval privilege,
Site approval grant and access to the aggregation. Show 25 people per page.
Select the only person or all eligible approvers by default. Allow a manager
to select one person instead. Show the number of approvers. If no other person
qualifies, explain the required access and keep the item under review.

Permit an optional referral note. Check the item version, Site and recipients when
the manager sends the referral. Record the sender, time, any note and recipient
list. Show these details in **Request details**. Only one decision is necessary.
For the initial decision on a referred request, require a listed approver
with current access. For a later extension, apply the
[loan extension rules](#loan-extension-decisions).
Prevent a second decision on the same version. A referral from before the
upgrade retains the original Site approval rule. Identify it as an earlier
referral without named recipients. Do not infer who received it.

Show the decision maker and any explanation with the decision. For approval,
check the terms, physical unit and location. Apply the advance approval rule below.
Allow authorized cancellation and rejection without a storage location.
Keep the state, history and notifications of other items separate.

Only a user who meets the existing information-governance role qualification may approve their
own request or a loan extension for that request. This includes the Records Manager
acting under a qualifying effective role with
`roles.is_information_governance`. Check the normal approval authority, access, clearance, Site
scope, and availability. Record use of the exception. If the requester lacks this
qualification, a different authorized person must decide the request. Changes to items,
recipient, or an approved loan period require fresh checks and renewed approval.

Recheck requester and recipient access at approval and before dispatch. Record the actual
sender, worker, recipient, times, due timestamp, and item line. A failed delivery leaves actual
custody in place and requires a recorded next action. Record any note that the borrower gives
with an extension request. Check for conflicts and obtain the required approval.
Record a recall and notify participants.
Receipt records the actual items, condition, and discrepancies. Close each line after confirmed
reshelving to its current assigned home.

#### Delivery window and date proposals

For a new request, require a delivery end after the start. The end must
not have passed at submission. A delivery window that has started is valid
until its end. Require a return after the end. Compare instants in UTC.
Return each delivery and proposal instant in UTC with the suffix `Z`.
Keep the precision of a saved instant when the user leaves the value unchanged.
Apply the check to the complete request. Reject all items if the check
fails. Keep the result of a successful command for a retry.

For each selected item, check the worker's review authority at that Site.
Use the existing permissions and the following rules.

| Worker authority | Action and result |
| --- | --- |
| Fulfilment and review | **Send to requester** records the suggestion and the reviewer proposal in one transaction. Send the notice for the proposal only. |
| Fulfilment only | **Send to reviewer** records a suggestion. A reviewer must check it and send a proposal. |
| Different authority across the selection | **Send dates** shows the number that go directly to the requester. Apply the applicable rule to each item in one transaction. |

Keep both events for a combined action. Record the actor, times, versions
and dates. Apply rule 11 to the worker action once. An approval grant alone
does not give review authority. Keep earlier suggestions for reviewer action.

In the details and review, explain why approval is unavailable. Identify
the next action for a reviewer or requester. Show each instruction once
for the selected items with the same condition. Keep the status of each
item visible. Only the requester can accept a proposal. Acceptance returns
the item to review for a new decision.

#### Advance approval during an earlier loan

When the requester accepts new dates, show the acceptance in **Request
details** and in the staff review. Keep the item **Under review**. Clear the
pending proposal. The reviewer can make a decision without another proposal.
Acceptance alone gives no approval.

An authorized reviewer can approve an item in storage. If the unit is out of
storage, permit advance approval only when all these conditions apply.

1. The same physical unit has active custody for an earlier request. Its
   state is **On loan** or **In return transit**.
2. The new delivery window starts in the future. It starts at or after the
   end of the earlier allocation. Two periods can share an end and start time.
3. No other exclusive allocation overlaps the new period. Check this rule
   for concurrent approvals and extensions. Keep all access, referral,
   participant, acceptance and self-approval checks.

Do not give this exception during outward transit or after receipt.
Keep an existing approval when the worker receives the earlier loan.
Do not change custody, the assigned home or the current location at approval.
Prevent picking and dispatch until staff confirm reshelving. Apply this
rule to single items, group selections, picklists and scans. Recheck the
current location and delivery conditions before physical handling.

Show the reason for the wait and the next permitted step. Use **Approved**
for an approved item that still needs reshelving. Show the earlier state and
request link only if the user can read the earlier item. Check access again
when the user opens the link. Otherwise, omit the earlier identifiers and
state. Apply the same rules on each page of a group.

#### Access checks for request pages

For SPM-09 and SPM-13, apply these rules when a user opens a request
or changes the page in **Request details**.

1. Check the current user's access to all items in the request as a set.
   Include the physical units when the selection needs them. Resolve the
   direct and inherited sources of access before reading the grants.
   Limit the grant lookup to those sources. Keep the existing rules for
   roles, organizational units, clearance, Site access and fulfilment.
2. Apply access checks before totals, summaries, selections and paging.
   Keep the same item order and revision rules. If access changes, use the
   new permissions on the next page. Protect links to earlier loans.
3. Each bounded page must finish within three seconds. This limit applies
   as soon as staff can open the request. Do not require a refresh of the
   database statistics before staff can use the request.
4. Test all 20 five-item pages of a new 100-item booking. Repeat after a
   statistics update. Measure the first page and later pages separately,
   with and without concurrent database work. Keep the
   [performance evidence](../docs/physical-space-release.md#advance-booking-performance).
5. For the item details on one page, check each person's access as a set.
   Keep the caller, requester and recipient decisions separate. Check each
   distinct Site, security level, physical unit and address once for the
   applicable decision. Do not reuse a decision on a subsequent request.
6. Check for an earlier loan only before dispatch and only if the current
   unit is outside registered spaces. Keep the advance booking checks.
   Do not search for an earlier loan to acknowledge delivery, report
   non-receipt or investigate a dispute.
7. Check all selected IDs and versions and the visible page separately.
   Report five-item and ten-item pages separately from the 50-item API
   stress test. Identify partial pages. For non-receipt, measure the selection
   and the details with old and updated statistics. Test new and reused
   database connections. Keep the complete response time for the limit.

#### Concurrent physical request changes

For SPM-09 and SPM-10, apply these rules to submission, item and group
decisions, handling, loan scans and recipient actions.

1. If PostgreSQL cancels a transaction for a serialization failure
   (`40001`) or deadlock (`40P01`), roll back the complete transaction.
   Include conflicts at commit. Release the connection before each wait.
2. Make up to three more attempts. Wait 25, 50 and 100 milliseconds,
   respectively. Start a new serializable transaction for each attempt.
   Use the same actor, command or scan identifier, input and item versions.
3. Check access, versions, state, custody and other conditions again.
   Save the complete selection and its evidence together. A repeat of
   a successful command must not duplicate changes, events or notices.
4. Do not repeat a denied action, an invalid action, a stale version or
   a command with an unknown commit result. Keep the existing errors.
   Ask the user to reopen the request only for an actual version change.
5. If all four attempts fail with a temporary conflict, return HTTP 409
   with `request_busy`. Tell the user that the changes were not saved.
   Permit another attempt with the same input. Keep the recipient's
   selection, confirmation and explanation in the open form.

#### Explanations for physical requests

Apply these rules to one item and to a selection in the same request.
Ask one specific question for the selection. Put it above the confirmation
buttons. Omit the field if the table shows **No**. A required answer must
contain a character other than white space. Use the existing **Purpose**
field for submission. The request wizard keeps its steps.

| Rule | Action | Explanation | Information to keep or collect |
| ---: | --- | --- | --- |
| 1 | Submit a request | Yes | Enter the purpose once for the request. |
| 2 | Change an unapproved request | No | Keep the previous and new items, recipient and dates. |
| 3 | Start review | No | Opening the review makes no change. |
| 4 | Refer for approval | Optional | Permit a note for the approver. |
| 5 | Approve a request, including a referral | No | Record the approver and terms. Apply rule 7 first. |
| 6 | Reject a request | Yes | Explain the rejection to the requester. |
| 7 | Approve your own request or extension | No | Check authority. Show one notice. Record self-approval for each item. |
| 8 | Set initial delivery or return dates | No | Keep the dates with the request or approval. |
| 9 | Propose new dates during review | Optional | Show the proposed dates and permit a short note. |
| 10 | Accept proposed dates | No | Record the dates and who accepted them. |
| 11 | Request new dates after approval | Conditional | Apply rule 11 below. |
| 12 | Change an approved item or recipient | Yes | Explain the change before renewed approval. |
| 13 | Cancel your own request before dispatch | No | Record the withdrawal for each selected item. |
| 14 | Cancel for another requester | Yes | Tell the requester why staff cancelled the items. |
| 15 | Open or print a picklist | No | Keep custody unchanged. |
| 16 | Confirm picked items | No | Use the checked or scanned items. |
| 17 | Dispatch items together or separately | No | Record custody and time. Keep the partial dispatch warning. |
| 18 | Confirm delivery | No | Verify the recipient once per delivery. Record the worker and recipient for each item. |
| 19 | Acknowledge receipt | No | Only the recipient can accept custody. |
| 20 | Report failed delivery | Yes | Record the cause and the next action separately. |
| 21 | Request an extension | Optional | Require the new deadline once. Permit a note. |
| 22 | Approve an extension | No | Record the agreed deadline. Apply rule 7 first. |
| 23 | Reject an extension | Yes | Explain why the deadline must stay the same. |
| 24 | Request return before the deadline | Yes | Tell the borrower why the items are needed early. |
| 25 | Request return at or after the deadline | No | Use the recorded deadline. |
| 26 | Start return | No | Record the user and time, including for early returns. |
| 27 | Receive return | No | Require the condition. Keep discrepancies and the optional staging area separate. |
| 28 | Confirm reshelving | No | Verify each item and its assigned location and box, if applicable. |
| 29 | Report non-receipt | Yes | Explain what happened to the selected items. |
| 30 | Request acknowledgement again | Yes | Give the investigation findings. |
| 31 | Arrange redelivery or recovery | Yes | Give the findings and the next action. |

For rule 7, compare the approver with the requester. Show one information
notice above the confirmation buttons for one item or a group. Identify
the request or loan extension as applicable. Tell the user that the
decision will appear in the request history. Do not ask for a reason or
add a confirmation box. Omit the notice for other approvers.
Record the actor, time and self-approval flag with each decision.
Keep the original purpose and any extension note.

For rule 11, show and record the common cause automatically. Check the
approved return deadline first. If it has passed or is due, use that cause.
Otherwise, use the delivery window if it has ended. The server checks all
selected lines against one instant. If the cause is unknown or differs
between items, require one explanation. Keep the date checks and the
new review. For rules 24 and 25, compare each deadline with the time
of the command. If any item is early, require one answer for the batch.
A borrower who starts a return uses rule 26.

Check the rule again on the server for each selected item. If a required
answer is absent, make no change to the batch. Keep the actor, item,
time, transition, version, custody and scan evidence. Preserve all previous
explanations. Do not create an explanation for a routine request action.
For a location change, identify the request, action and line in movement
history. This rule does not change the rules for independent moves,
inventory corrections or missing items.

#### Group decisions and handling

Use one confirmation for each selected group in one request.
**Start review** opens a local review. It does not change the stored state,
send a notice or add an event. On confirmation, start review for submitted
items and apply the decision in one transaction. Record both transitions
for each such item. Do not repeat the start event for an item already under
review. Check access and versions again. A referral preview uses the same
eligible approvers before and after the start of review.
Keep the existing item states. Apply the same review, permission, approval,
availability and custody checks to each item. Lock items in a consistent order.
Check the expected version of every item. If one check fails, change none of
the items. A retry of the same command must not repeat the changes. Keep
events and notification recipients specific to each item.

Permit a common referral at one Site only to people eligible for all selected
items. Retain each item's decision authority and the exception for self-approval.
Separate different date offers and incompatible approval terms. Keep the
approved duration or fixed deadline on each item.

Order the picklist by current storage address and box. Identify the physical
unit. Allow label scans and manual checks. Confirm only collected items. Leave
the other items ready to pick. Dispatch compatible items to one recipient in
one window with the same instructions. Warn before a partial dispatch. Keep
different dispatches separate for delivery confirmation and failed delivery.

#### Confirm delivery

Use one recipient check for the selected items in one request. All items
must be **In transit** to the same recipient in the same dispatch. Compare
recipient IDs and dispatch instants. A name or a displayed time alone
cannot identify a delivery. Keep separate confirmations for separate
deliveries, including two dispatches to the same person.

At dispatch, put the optional **Delivery location** field beside the
recipient. Use free text for the destination. Keep the recipient identity,
delivery instructions and location separate. Do not copy the instructions
or the recipient name into the field.

At handover, show the recorded **Delivery location** beside the recipient.
Show **Not recorded** for an empty location. If the locations differ,
show **See item details**. Show the pencil control in each case.
Open the field in place with the common value, if any. Let the worker
cancel the edit. An empty field keeps each item's recorded location.
Apply a correction to the selected items only when the worker confirms
delivery. Use the same rule for manual and scanned deliveries. **Back**
and **Close** discard the edit. Show the delivery location in the
request details during transit, acknowledgement, investigation and the loan.

Show the recipient and delivery window once. Put one clear check box
below these details. Include the recipient name. For more than one
item, include the full count. Keep **Confirm delivery** unavailable
until the worker verifies the recipient. Do not require a reason.

Show up to three items as compact rows. For a larger selection, show
the count and a control to open the list. Support a search by title or
aggregation number. Sort and select five items per page on the server.
Check access to all selected items before each read. The visible rows
do not change the selection. Keep the recipient check when the worker
searches, changes the order, or changes the page. **Back** returns to
the previous selection. Do not reuse a manual check on a new form.

For a manual delivery, the worker checks the identity once. Item and
badge scans are optional on this path. **Start or resume scanning**
opens the worker's scan session for the selected delivery. Check each
label against the selected physical units. Reject unexpected and
duplicate scans. Keep custody with the recorded custodian until the recipient acknowledges receipt.
In scan mode, one valid recipient badge can set the same check. A different
badge cannot verify the recipient. Keep the result for the same scan
session. Show scan progress for the full selection and the scan result
for each visible item. Require all item scans and the final worker badge
in scan mode. A recipient badge alone cannot complete delivery.

Check the selection, versions and access again at confirmation. Reject
a mixed delivery. If one item fails a check, do not change any item.
Record each item, worker, recipient and handover time. Keep a separate
custody record and history for each item. Leave unselected items unchanged.

#### Recipient acknowledgement and disputes

**Confirm delivery** changes the selected items to **Awaiting acknowledgement**.
Keep the dispatch instant, deadline and custodian. Do not start the loan on
a staff confirmation, an identity check, a badge scan or a timeout.

In **My requests**, let only the designated recipient with current access
respond to items **In transit** or **Awaiting acknowledgement**. Permit
direct acknowledgement before a staff report. Accept one response for
all selected items from one request, recipient and dispatch. Separate
dispatches. Keep the selection across pages. Use the compact list and
five-item inspection pages from **Confirm delivery**. Recheck access,
versions and state for every selected item before each change.

- **Acknowledge receipt** requires a receipt check. Set **On loan** and
  transfer custody to the recipient. Keep the dispatcher and worker history.
- **Report non-receipt** requires one explanation. Set **Delivery disputed**.
  Notify the dispatcher, delivery worker, responsible Site administrators
  and Records Managers immediately. Keep the last recorded custody.
  Prevent loan actions, return processing and another receipt decision.
- To resolve a dispute, require `physical_requests.manage` at the Site
  and access to the items. Record the findings. **Request acknowledgement
  again** returns the items to **Awaiting acknowledgement**. Restart the
  receipt notices. **Arrange redelivery or recovery** requires a next
  action and returns the items to **In transit**. Keep both statements
  and the investigation in the history. Neither outcome starts a loan.

Keep the dispatch deadline in both new states. Suspend borrower deadline
and overdue notices in these states. Continue staff follow-up. Keep all
outstanding units outside storage. Prevent another allocation from taking
custody. Keep existing loans unchanged during an upgrade.

#### Printed picklist and date changes before dispatch

Use the selected approved items from one request. Check the version, current
Site, physical unit and worker access for each item. Use the current address,
box, unit number and item ID to order the list. Give each address and box
combination a stop number. Use the same order in the preview and on paper.
Check access and location again after document conversion. Stop if an item
changed. Printing must not change the request, custody or pick status.

Use one A4 portrait sheet layout for both interface languages. Put Arabic
first and English second. Keep the original names, titles and identifiers.
The system administrator can edit the [Microsoft Word template](../templates/physical-requests/README.md).
Replace the fixed fields and repeat the item row once per selected item.
Include the request number, Site, worker, recipient, count, print time, time
zone and page numbers. Show each stop, address, box, title, physical unit
number, delivery window and check box. Use a Code 128 barcode for a unit
number that fits. Keep the number for manual entry. Use the same PDF for
the preview, download and print operations.

Open the preview immediately. Show **Preparing picklist…** until the
first page is ready. Disable **Print** and **Save PDF** during preparation
and after a failure. Show the error in the preview. Permit the worker to
go back at any time. Keep the checked items and the current picklist page.
Discard a late response after the worker closes the preview.

Use the [LibreOffice workers](optimize-preview-rendering.md#deployment-amendment--warm-libreoffice-workers)
of the API service. Use a private work folder for each preview. Read the
current template for each new preview. Do not share completed files between
previews. Keep macro restrictions, link restrictions and embedded font checks.
Include queue time and any retry in the conversion time limit.

Use two conversion workers per API launcher by default. On macOS and Linux,
start the picklist script inside each private LibreOffice process. Use
the Python provider of that installation. Keep one private local connection
per worker. Leave the Office event thread available between picklists.
Use embedded PyUNO for DOCX, XLSX and PPTX previews on the same workers.
Use lossless barcode settings only for picklists. Test a picklist, a Word
preview and a command export at startup. If a check fails, log the failure
and start a clean profile. For picklists, try the Java helper, then the
command converter. Use the command converter for previews on that worker.
Keep the same access checks, worker limit and time limit.

Use a separate limit for the Python processes that prepare the Word file
and complete the PDF. The default is two processes per API launcher. All
API request processes in the instance share this limit. Release the Python
process before the Writer export. Include both queues and both processing
steps in the time limit. Replace a failed process. Reject an incomplete
preview. Do not share data or finished documents between jobs.

For each transfer between the API and a Python process, read the header
and the specified number of bytes. The receiver can close the connection
immediately after the complete reply. This must not cause a warning.
Reject an invalid header or an incomplete transfer. Keep the time limit.
If a worker fails, identify the operation in the log. Distinguish receipt
of a request, document processing and transmission of a reply. Record the
error type only. Do not include document data or exception text.

Find the fields of the repeating row once per preview. Support fields that
span formatted text runs. Copy the row with its layout and give each
drawing a unique identifier. Keep field values as literal text.
Use one temporary image to mark the barcode positions in the Word file.
Use the position and size from the template for each barcode in the PDF.
Compare the exact pixels of a plain RGB marker directly. Decode other
image encodings before comparison. Check a shared image object once per
PDF. An image name alone does not identify an object across pages.
Check each Code 128 value against its unit number. Keep the original
resolution and the blank margins. Keep the manual entry text for unsupported
numbers. Stop the export if a position is missing, extra or incorrect.
Check the size and embedded fonts of the completed PDF before release.

Measure the time from **Print picklist** to the first page. The targets are
less than one second for one or two items, 1.5 seconds for 10 items,
two seconds for 50 items and three seconds for 100 items.
Each of two simultaneous previews must finish in less than three seconds.
Record every sample above three seconds as a failure, including stress samples.
Test both templates and both interface languages. Test two and four staff
accounts with and without an ordinary document preview. Measure the queue,
export, barcode processing, database reads, verification and browser display
separately. Measure the wait for preparation and PDF completion separately.
Test two and four Python processes with two and four conversion workers.
Repeat the renderer checks under controlled CPU and memory limits on Linux.
Keep these measurements separate from the browser and API results.
See the [benchmark procedure](../docs/physical-space-release.md#picklist-preview-performance).

Before dispatch, check the approved delivery window and return terms.
Permit early picking. Block dispatch before the start, after the end or
at or after a fixed return deadline. Identify the applicable limit. An
approved duration starts at actual dispatch.

A worker with fulfilment access to the requested item and its physical unit
can request new dates for approved items or items in preparation. Require a
future start, a later end and a return after the end. Apply rule 11. Apply the
change to the selected items in one transaction. Record the worker, reason
and suggested dates. Return these items to review. Clear the previous
approval and allocation. Keep the original dates until the requester accepts
the reviewer's proposal. Apply the [date proposal rules](#delivery-window-and-date-proposals).
Prevent acceptance of a suggestion until a reviewer sends a proposal.
Require a new approval and repeat any required referral. Check access,
availability and conflicts again. Confirm picking again before dispatch.
Keep the history and leave other items unchanged. After dispatch, use the
loan rules for a change to the return deadline.

Apply the [recipient response rules](#recipient-acknowledgement-and-disputes).
Permit the recipient to start a return or request a later
deadline on loan. A pending extension does not change the due date. A recall
prevents a new extension request. Keep the return in transit until staff
record receipt. Require authorized staff to confirm reshelving.

### 8.1 Location while outside storage

During an authorized loan or transit, set current location to **Outside registered spaces**.
Keep the home and the last confirmed space. Show the custodian and last confirmed space. Store
active custody evidence for the outside state until staff confirm placement.

Store `-3` in `current_space_id` for the item in custody. Keep its `assigned_space_id`.
Display **Outside registered spaces** even when the parent has a physical location. Use the
same system row for all borrowers.

Use **Delivery location** for the external place or organization at
dispatch and handover, for example “Sharjah Police” or “Sessions Courts”.
Keep **Taken to** for return transit. Show the place with the custodian
and outside state. Record changes in movement or custody history. After
return, stop showing the former destination as current.

#### Receipt and reshelving — SPM-09, SPM-10

Use two separate confirmations. Permit a partial batch at each step. Show the
request number, item count, status and the illustration for the operation.
Omit the explanation field from both forms.
Show the selected count on the confirmation button. Disable confirmation
until all required fields have values and the selection contains an item.

1. **Receive return**. Select the eligible items from the action by default.
   Permit changes to this selection. Require **Condition on receipt**.
   Permit **Discrepancies** and a **Staging area** of up to 180 characters.
   Accept free text, including at Sites that use slots. Do not load a
   location selector. Reject a storage location or box in a receipt.
2. Record the time, worker, condition and discrepancies for each
   received line. Replace the external destination in active custody with
   the staging note. Clear that destination if the field is empty. Keep the
   last confirmed space, assigned home, box and reservation. Keep the item
   outside registered spaces. Stop its return reminders. Show **Received**
   and the quantity that still needs reshelving. Permit the worker to open
   reshelving separately. Opening the form does not record placement.
3. **Confirm reshelving**. Show the receiving worker and staging area.
   Show differences with the applicable items. Group items by assigned
   location and assigned box. Show the location name, full address and
   box code where applicable. Show a shelf for items without a box.
   Start with no checks. Permit checks for one item or a complete destination.
   Show progress across pages. Block confirmation for an unavailable home.
4. Check each selected item's current assignment again. Reject the batch
   if any location, box, version or access check fails. After a successful
   check, record each placement, close its custody and complete that line.
   Keep unconfirmed lines in their previous states.

Show up to three items directly. For larger receipts, show a count and
an expandable list. Search by title or number. Sort and page in the database.
Show five items per page. For larger reshelving batches, show four destinations
per page. Search by box, address, location name, title or number. Keep each
matching destination together. Expand it to inspect five items per page.
Check access to the whole selection before a search or page limit.
Keep checks and field values when the worker changes pages.

In scan mode use only scanned items. Require at least one item and the
worker's badge. A space label cannot record receipt. A location or box
scan alone cannot verify an item. Check the labels again at confirmation.
Cancel scans to restore the manual selection.

### 8.2 Due dates and notifications — SPM-10

Store the loan duration, reminder schedule, overdue reminder interval, and escalation
interval in each Site's settings. The Site administrator can change them in the Site editor.
Set a return deadline for each dispatched line. The Site default is
**4 days after actual dispatch**. Confirm the deadline or duration at approval. An explicitly
approved deadline takes precedence. Calculate the due timestamp when that line departs. Store a
timezone-aware value and display it in the user's preferred time zone. Later Site changes do
not alter an established deadline.

Use **Return date** in **My requests**, **Staff queue**, and **Request details**.
Show the same value for one item in each view. Use the item status and the terms
that apply to that item.

| Item | Value | Indicator |
| --- | --- | --- |
| Submitted, under review, or awaiting approval | Show the requested return time. Keep a pending alternative separate until the requester accepts it. | Amber clock and **Proposed** |
| Approved or in preparation, with a fixed date | Show the approved date and time. | Blue calendar and **Approved** |
| Approved or in preparation, with a duration | Show the approved number of days after dispatch. | Blue hourglass and **Approved** |
| Dispatched, before receipt | Show the stored deadline. Include an extension only after approval. | Green clock and **Due**, or red warning and **Return overdue** if the deadline has passed |
| Received or reshelved | Keep the deadline for reference. | No active indicator |
| Rejected or cancelled | Show a dash in the queue. Keep the proposal in the details. | No active indicator |

In the details, show the active value and a short explanation below the progress
steps. The calendar illustration must show the local day and month or the approved
number of days. After approval, keep the proposed return visible. Show **Set at
dispatch** until dispatch. Then show the actual dispatch time. Keep the item actions.

Sort the authorized results by the displayed date before page selection. Put items
without a date last in both directions. Use the ascending item ID for equal values.
Do not use a proposed date or an allocation end to start the loan or its reminders.

#### Loan extension decisions

A proposal to change the return deadline needs a separate decision.
Keep the item **On loan** or **In transit**. Keep the current deadline,
custody, allocation and reminders until approval. Do not repeat the
initial review or send a new referral.

* Permit any person with current **Manage physical requests**
  (`physical_requests.manage`) authority at the item's Site and access
  to the aggregation to decide. Check this authority for each item on
  inspection and confirmation. Keep the original referral and approval
  in the history. Neither the referral list nor `physical_requests.approve`
  gives or limits extension authority.
* Apply rule 7 to self-approval. Check the current version, access,
  availability and allocation conflicts before approval. Require an
  explanation for rejection. Permit only one decision per proposal.
* In **My requests** and **Staff queue**, show **Extension awaiting approval**
  beside the current status if a visible item has a pending proposal.
  In **Staff queue**, include **Extensions awaiting approval** in the
  search controls. Apply all criteria to the same visible item before
  request counts and paging. Include all visible items in each matching
  request summary.
* In **Request details**, show the responsible Site role, the number of
  pending items in a group and the proposed deadline in the working time
  zone. Show a common proposal once. For different proposals, identify
  each affected item and its proposed deadline. Show pending items first.
  Keep the current deadline separate. A return in transit has no pending
  decision.
* For an extension request, notify the current Site request managers
  who have access to the item. Apply the normal rule for the person who
  made the request. Show **Action required** and **Review extension**
  in the [original Inbox delivery](notifications-and-messaging.md#msg-011--resource-links).
  Open the request in **Staff queue**. Check access again. Reading the
  message does not decide the proposal.

#### Approve extension

Use one dialog for the items from one request that have the same proposed
return deadline. Keep different proposals separate. Show the request number,
item count, return illustration and status once. Show mixed status if necessary.

* If all current deadlines agree, show one comparison. Use the clock and
  calendar for the current deadline. Use the calendar with a plus sign for the
  proposed deadline. Point the arrow to the proposal in each language.
* If the current deadlines differ, group items by the exact current and
  proposed times. Show up to three groups per page. Show both times, the
  extension and the item count for each group. Select a count to inspect
  the items in that group. Permit a return to all selected items.
* Show dates and times in the working time zone. Identify the zone. Show the
  elapsed time in days, hours and minutes. Mark an overdue deadline with
  warning text and an icon.
* Show the title and number of each of up to three items. For a larger
  selection, close the list initially. Permit search by title or number.
  Show five items per page. Permit sorting by title, number and, for
  different deadlines, current deadline. Keep the complete selection when
  the user changes the group, search, sort order or page.
* Apply rule 7 if the approver is the requester. Show the complete item
  count on the approval button. **Back** returns to the details without
  a change.

Check access to the complete selection before each inspection page.
Apply the existing approval, version and conflict checks to every item on
confirmation. If any check fails, change no item. After success, show the
number of approved items and the new deadline in the request view.

#### Request return and Reject extension

Use these rules for each item. Check the user's authority at the Site.
A return request asks the borrower to return the item. It does not start a
movement. Only **Start return** records the start of return transit.

| Item condition | Staff action |
| --- | --- |
| In transit to the recipient | Hide **Request return**. Confirm delivery or record a failed delivery. Keep the recovery actions for a failed delivery. |
| Awaiting acknowledgement or delivery disputed | Hide **Request return**. Follow the receipt or investigation procedure. |
| On loan without a return request or a pending extension | Show **Request return** to staff with `physical_requests.manage`. An overdue item is eligible. |
| Extension pending | Hide **Request return**. Permit an extension decision under the existing approval rules. |
| Return requested | Show **Return requested**. Prevent a second request and a new extension. Permit the recipient to start the return. |
| In return transit | Hide **Request return**. Permit staff with fulfilment authority to select **Receive return** when the items arrive. |
| Received, reshelved or any other state | Hide **Request return**. |

For a mixed selection, count only eligible items on each action. Hide the
action if no item qualifies. Explain the exclusion in the staff view.
Check every submitted item again before the change. If a check fails,
change no item. A retry of the same successful command must not send
another notice.

For **Reject extension**, require a pending proposal on an item in transit
to the recipient or on loan. Check current Site management authority
for each item. Keep different proposed deadlines in separate decisions.
Clear only the pending proposal. Keep the current deadline and custody.
For **Request return**, record the time of the request and notify the
participants. Keep the item on loan. Keep its deadline and custodian.

Use the [extension approval layout](#approve-extension) for both actions.
Show the illustration, request number, count and status once. Show the
working time zone. Mark overdue deadlines. Apply rules 23 to 25.

* For **Request return**, show only the current deadline with a blue calendar
  and clock. For different deadlines, show a calendar and count per group.
* For **Reject extension**, emphasize the current deadline in blue. Show
  the proposed deadline in grey with the plus sign, arrow and duration.
  Use a red confirmation button. Explain that the current deadline stays in
  effect.
* Use the same limits of three groups and five items per page. A filter or
  page change must not change the selection. Keep any required explanation
  above the buttons. Show the total on the action button.
  **Back** keeps the draft only for that action, selection and versions in
  the open request. Show the result, count and unchanged deadline or
  deadlines after confirmation.

#### Notices

At staff confirmation, send the recipient a request link immediately.
After four working hours, send one reminder. After one working day,
notify the Site administrators. After two working days, notify the
responsible Records Managers. Stop pending receipt notices on a response.
Check the current audience before delivery. Keep separate item evidence.
Use [Settings → Physical requests](application-configuration.md#58-physical-requests)
to change these three intervals for all Sites. The read-only summary links
to the [working calendar in General application behavior](administration-settings.md#working-calendar-for-delivery-acknowledgement).
Apply changes to new confirmations and new
requests for acknowledgement. Keep existing scheduled instants. The
following loan deadline and overdue notices use separate rules.

By default, remind participants three days before, one day before, at the deadline, and daily
while overdue. Escalate to the responsible Records Manager after seven overdue days. The Site
can configure the schedule and escalation interval. An approved extension replaces the old
schedule. Actual receipt stops borrower reminders for the received items. Staff still have to
reshelve them.

#### Grouped physical request notifications

Apply these rules to all 28 types in SPM-09 and SPM-10.

1. Send one Inbox message per request, confirmed action, type and eligible person.
   Combine all permitted items in that action, including items on other pages.
   A person who holds several roles gets one copy. If staff reshelve 100 items
   together, send one message. If staff reshelve 60 and then 40, send two.
   Keep receipt and reshelving separate. For a combined review and decision,
   keep both events and send the decision. Do not merge independent actions.
2. For an extension request, use the [loan extension rules](#loan-extension-decisions).
   Keep the existing recipients for other events. Include the selected
   approvers in the initial referral and decision notices. Check account status, access, role,
   referral and current obligations before delivery. Omit a routine copy to
   the person who performed the action. Keep alerts for conflicts, a required
   acknowledgement, a dispute, a selected approver, a borrower who must
   return items, or a participant who must answer a date proposal.
   Keep independent reminders, escalations and access reviews.
3. For each scheduled type, group by request, recipient and scheduled instant.
   Use the same instant for a batch confirmation of delivery. Keep each
   separate reminder and recurrence. Preserve the Site schedule and the
   deadline of each item. Cancel obsolete obligations as before.
4. In the original Inbox delivery, show the request number, purpose, requester,
   Site, current status, delivery window and return dates. Show a common date
   once. For different dates, show the number of dates and the earliest and
   latest dates. Show a common referral when applicable. Show the aggregation
   number and title for one item. For a group, show the affected count.
   Identify different values. Confirm reshelving when all visible items in
   the request are back on the shelves.
5. Recalculate the summary with current access each time the user reads it.
   Exclude inaccessible items from all counts, dates, names and status.
   Open the item or grouped request in **Physical requests**. Check access
   again and provide **Back to Inbox**. Hide the summary and link if access
   ends. Keep protected details, explanations and links out of stored
   message text, replies and forwards. Keep older Inbox links operational.

Keep all decisions, movements, custody changes, scans and history for each
item. Reading a message does not change the workflow. Use the existing
transactional queue. Keep pending work after a delivery failure. A retry
must not repeat a message or a move. Email requires separate approval.

Save each notification event in the transaction that records the action,
custody changes and history. Roll back all these changes together.
For a scheduled event, save the event when the worker processes the
alarm or access review. Use the same rules for all 28 types.

1. Group the event by request, action or occurrence, type and Site.
   Save the item identifiers, versions, participants and access conditions.
   Save Site authority once for the event. Share the checks for people
   with the same effective roles. Do not create a reference for each
   combination of item and recipient in the action transaction.
2. After commit, let the worker use the saved facts to prepare the
   eligible item references in batches. Exclude routine copies for the
   person who did the action before insertion. Keep the exceptions in
   rule 2 above. Do not add recipients or items because of later grants.
3. Commit the references and the removal of the corresponding work
   together. Wait for all parts of the delivery group across Sites.
   A busy item must not cause an incomplete message. Check current access
   and obligations before delivery. A failure in preparation or delivery
   must not undo the action. Resume pending work after a restart.

Keep the item references for access checks, changes to obligations and
the live summary. Each reference belongs to a delivery group. Send one
message for the permitted items in that group. Use the same delivery
identifier for all those items.

Apply these limits to the physical request notification worker.

1. Use separate serializable transactions for alarms, reviews, preparation
   and delivery. Process up to five alarm or review entries in a transaction.
   Prepare up to 100 items from one event per transaction. Reduce this
   number to keep the product of items and possible recipients at or
   below 1,000. Always allow one item, even for a larger audience.
   Deliver one group per transaction. Limit each operation to 50 units
   per cycle. Count each preparation batch as one unit.
2. Plan the queue lookup on each call. Use the pending notice index to
   find the next due notice in time and identifier order. Use its group
   key to find the members. Do not compare each notice with earlier notices.
3. Wait for all members of the same scheduled occurrence or review.
   If a member is busy or its retry time is in the future, release the
   group. Continue with other groups. Never split a message. Check
   current access and obligations again before delivery.
4. Limit each lock wait to 250 milliseconds, each statement to two seconds
   and each worker transaction to five seconds. On timeout, roll back the
   transaction. Leave pending work for a later cycle. Keep completed
   groups and the existing conflict retry limits. Do not apply these
   time limits to user actions.
5. Test a rapid increase from an empty queue before and after a statistics
   update. Check concurrent submissions, read locks, rollback, recovery and
   duplicate prevention. Use a separate PostgreSQL server for load tests.

#### Notification test profiles

For SPM-09, SPM-10 and MSG-018, measure three audiences separately.
Count the different people who receive the same type of message for
one action on one request. The counts apply only to tests. They do
not limit the number of people who can receive a message.

| Profile | Eligible recipients | Test counts |
| --- | ---: | --- |
| Representative use | 1 to 5 | 1, 3, 5 |
| Large repository | 10 to 20 | 10, 15, 20 |
| Extreme stress | 111 | 111 |

Use the same operation and item count at each test count. Record a
single receipt of 100 returned items. Verify the people who receive
the messages. Each eligible person must get one Inbox message for all
100 items. A repeat of the same command must not send another message.
Do not count the item references as messages.

Measure selection, the full receipt call, worker preparation, delivery
and Inbox opening separately. Within the receipt call, record action
time and event capture time separately. Check that one receipt creates
one event and 100 item entries before preparation. Separate the selection
queries from other response time. Keep the plans and host measurements. Identify the number of simultaneous users separately from
the number of recipients. Keep all trials, errors and slow samples.
Do not use the size of the approver selector to set the audience for
these tests. See the [release checks](../docs/physical-space-release.md#notification-audience-checks).

#### Installation of physical request notifications

Register all 28 physical request notification types during installation of
a new database. Include the standard messaging privileges. Use the same
registration procedure for direct installation and generated SQL. Leave
the types inactive by default. Do not create a user during registration.
Use the common category options for physical requests and the six Site types.
Each request template must explain the event and the next action.
Show details that require current access in the request card.
Keep the card for older messages with only the request number.

During first administrator setup, let the installer activate all 28 types
with the standard English and Arabic templates. Require an operational
owner and the normal notification administration privilege. Save the
account and all configurations in one transaction. Record the automated
setup and the administrator ID. Do not send a message during setup.

For an existing installation, register missing types during deployment.
Allow activation only for types without a saved version. Keep custom text,
drafts and disabled versions. Do not change Site approval authority.
See [MSG-018 and MSG-019](notifications-and-messaging.md#msg-018--production-of-system-notifications).

## 9. Authorization — SPM-11

| Global privilege | Permitted action |
| --- | --- |
| `spaces.view` | Browse authorized spaces and operational details. |
| `spaces.administer` | Create, import, configure, publish, or deactivate Sites and spaces. Conduct inventories. Manage Site grants. |
| `aggregation.location.change` | Preview and perform governed location changes for one item or a group. |
| `physical_requests.create` | Request aggregations the user can access. |
| `physical_requests.manage` | Review routine requests, resolve conflicts, coordinate loans, request or decide extensions, and recall items. |
| `physical_requests.approve` | Decide the initial referred request. This permission alone does not authorize an extension decision. |
| `physical_requests.fulfil` | Pick, dispatch, hand over, receive, and reshelve items. |
| `physical_requests.view_all` | Inspect requests within the user's operational scope. |

### 9.1 Resource and Site permissions

Require the existing `aggregation.view` global privilege and aggregation ACL permission to view
a holding. Apply clearance and the existing qualified information-governance ACL exception. For
a typed resource, require **See** to disclose the resource in a list, count, selector, scan
result, or history. Apply the existing **Use** check to the type of each affected resource when
moving or changing it. Use the existing rules for untyped resources and qualifying governance
roles. [Type access by operation](aggregation-and-record-types.md#73-operation-coverage)

| Aggregation ACL permission | Paired global privilege | Use |
| --- | --- | --- |
| `aggregation.physical_request.create` | `physical_requests.create` | Request this aggregation. |
| `aggregation.physical_request.fulfil` | `physical_requests.fulfil` | Handle this aggregation during fulfilment. |
| `aggregation.location.change` (existing) | `aggregation.location.change` | Change location, reassign home, declare Missing, or correct placement. |

Require both fulfilment and location-change authority when fulfilment changes placement. Review
and approval require their respective global privilege, Site permission, and content view
access. An ordinary requester needs request and view access to the aggregation. Request
submission needs no staff Site grant.

Use these exact role-to-Site permission keys. Each covers the Site and its descendants.

| Space operations | Request operations |
| --- | --- |
| `spaces.view` | `physical_requests.manage` |
| `spaces.administer` | `physical_requests.approve` |
| `aggregation.location.change` | `physical_requests.fulfil` |
| | `physical_requests.view_all` |

Check the matching global privilege as well as the Site grant. Apply resource permissions
separately. Require both source and destination scope for a cross-Site operation. A governance
ACL exception or system administration does not grant Site scope. Receiving an item after a
borrower's access is revoked still requires an authorized worker. Block further lending, retain
the obligation, and refer outstanding custody for authorized review. Limit a participant's
own-request view to information they may still access.

The routes for **location preview** and **location change** require
`aggregation.location.change` as a global privilege and as an aggregation ACL permission.
Use the same keys in the route declarations and the generated policy inventory.
Cover permitted, view-only, and out-of-scope callers through the
API. [Location routes](../backend/services/api/main.py) ·
[API policy inventory guide](../docs/api-policy-inventory.md)

### 9.1.1 Site creation and permission administration

To create or import a Site, require global `spaces.administer`. Identify the creating effective
role. In the same transaction, grant that role the Site permissions that match its global
privileges. Audit each grant.

An administrator with `spaces.administer` globally and at the Site can grant or revoke Site
permissions for their own role or another role. Reject a change that would leave the Site
without an effective administrator. Record each change. These operations affect only Site
permissions. They require no separate `authorization.administer` privilege and cannot change
Profiles, clearance, global privileges, or aggregation ACLs.

List distinct roles on pages in **Site permissions**. Show the selected role's grants in
two groups, physical spaces and physical requests. Support a bounded role selector for
**Add role**. Stage the edits until the administrator saves or cancels. Save all edits
in one transaction. Reject stale edits and changes that would remove the last effective
Site administrator.

Use the shared event timeline and event detail dialog for a selected space. Keep the
hierarchy tree in the browser only. Use **Back to hierarchy** to select another space. Group the
authorized events by local date. Show the event subject, action, actor, and time. Show
the page number, page count, and a choice of 5, 10, 25, or 50 events per page. In the
detail dialog, show the event ID, source, and the recorded before and after values.
For a Site export or import, name the action in the list and the detail dialog.
For exports, show whether the file included the security levels and the contact user
when the event contains those choices.
Within each date, group visible events by their recorded correlation ID. Creating a
Site records the hierarchy, Site, settings, and initial role grants in one database
transaction. These events share a correlation ID and a transaction ID. Show the full
request, correlation, and transaction IDs in **Technical details** to audit viewers.
Show the **Space actions** panel only on **Properties** in the detail view.
Use **Holdings** for stored items and **Event history** to review events.
Keep the heading and tab controls in place when the user changes tabs. Show the
selected tab immediately and show a progress indicator while its data loads.
Check access on each request. Ignore a reply if the user has left that tab.
On the detail page, calculate capacity only for **Properties**.
Show the properties and enable the permitted actions as soon as they are available.
Do not wait for capacity. Keep the capacity labels in position and show placeholders
for pending values. Replace only those placeholders when the counts arrive. Never
show zero to indicate a pending or unavailable value.

Identify the selected space in Site action dialogs and on printed labels by its localized
name and full storage address. Show the address once. Isolate the address and scan
identifier so that they keep their left-to-right order in Arabic.

### 9.2 Labels, inventory, and the built-in Profile

Printing an existing label requires permission to view the entity and the printed information.
Changing or retiring a space identifier requires space administration. For an aggregation,
require the existing metadata-edit authority. Audit identifier changes. Omit
`spaces.labels.manage` and `aggregation.labels.manage` and their proposed grants.

Inventory falls under `spaces.administer` with Site scope and content view access. This permits
creating sessions, recording scans and discrepancies, and submitting results with the worker's
identity. A correction still requires `aggregation.location.change` and a reason. Omit
`spaces.inventory`.

Provide one built-in Profile, `SPACE_MANAGER`. Include the eight global privileges in section 9
and the existing `aggregation.view`. Administrators create organization-owned roles, assign the
Profile, set clearance, grant Site and aggregation permissions, and assign workers. Create no
built-in Space Supervisor role or `SPACE_OPERATOR` Profile. Also grant the seven new global
privileges to the existing **All privileges** (`ALL_PRIVS`) Profile. These are `spaces.view`,
`spaces.administer`, and the five `physical_requests.*` privileges in section 9. Apply the
usual Site and aggregation access checks. Grants to other existing Profiles require an
approved mapping.

Keep `roles.is_information_governance` on the **role**. A Profile defines reusable
capabilities. The role identifies the organization's responsibility. Two roles can share a
Profile while only one has governance responsibility. Editing their shared Profile must not
confer that designation. Use the existing effective-role and clearance checks for the
self-approval exception in section 8.
[Governance role rationale](security-and-authorization-subsystem.md#371-why-governance-status-belongs-to-the-role)

## 10. Event history and integrity — SPM-12

Record every successful creation, edit, and deletion of a Site, sub-space, or box. Include
Draft setup, wizard and import creation, publication, settings, contact, grants, security,
deactivation, and reactivation. Keep the existing history for aggregation creation, editing,
and deletion. Record assignments, removals, packing, unpacking, replacement, retirement, and
moves even if the space address stays the same.

Use one underlying movement event for an aggregation's history and the global Audit Trail. Link
each affected aggregation to the box, request, bulk operation, or scan session as applicable.
Record each change to inherited effective location through an immutable event or indexed
history link on the affected aggregation. Records show derived locations without implying an
independent record movement.

| Evidence | What to record at the time of the operation |
| --- | --- |
| Identity and time | Authenticated actor, verified worker, recipient or custodian, server time, and observed physical time when applicable. Exclude raw badge credentials. |
| Storage | Old and new explicit and effective locations, readable address snapshots, home changes, and box membership. |
| Operation | Action, explanation when applicable, authorization basis, custody transition, request and line, scan session, and correlation and retry identifiers as applicable. |
| Setup and workflow | Entity identity and changed values. Include inventory completion, reconciliation, label changes, request decisions, extensions, and deadline changes. |

Reuse `RESOURCE_LOCATION_CHANGED` for governed location changes where appropriate. Suppress the
duplicate generic update event for that change. Distinguish move, home change, correction,
dispatch, handover, receipt, and reshelving. Record custody changes even when the location IDs
stay the same. A scan observation alone cannot establish movement. Define the event codes
before using them.

Write the change and its evidence in the same transaction. If the audit write fails, roll back
the change. Protect these rules on direct database writes. Use concurrency checks for
placement, custody, request allocation, and hierarchy edits. Give one confirmed command one
result across retries. Keep evidence and readable identity after deletion. A rename must not
rewrite an earlier address.

### 10.1 Access to history and final destruction

Apply existing event-history access checks to the new entity types. Check Site scope before
disclosing protected space details. Check current content and type access before disclosing
linked holding details, including in box, request, scan, and global views. Preserve the global
Audit Trail access requirement. A link to the same event must not expose data that its reader
cannot view. Use recorded identities and the applicable history rules if the live space has
been deleted.

Physical destruction confirmation changes what is in storage (section 5.3). Final destruction
separately applies Wathiq's existing rules for keeping or removing event details. In Phase 1,
map each movement field to those rules. Specify which event facts and identifiers survive and
which details the finalizer must remove. Cover address snapshots, custody, reasons,
the delivery or return location, and free-text delivery instructions. For example, the date of a move and a
delivery note that identifies a person need separate treatment.

Apply the same rule wherever the destroyed item's details occur, including aggregation, box,
Site or space, request, scan, and global history. Protect surviving items in a shared event. A
second copy must not disclose a removed detail. Preserve the event evidence required by the
destruction contract. Use the existing finalization procedure and event access mechanism.
[Destruction process](destruction-process.md) · [Database schema](../database/schema.sql)

## 11. User interface, migration, and integration — SPM-13

### 11.1 Approved space browser and editors

| User action | Required result |
| --- | --- |
| Browse the hierarchy | Show the tree beside the selected space. On first entry, select the first Site the user can view. Restore a saved selection when available. Expand and page each branch independently. On a narrow screen, let the user show or hide the tree. |
| Find a space or box | Show one finder above the Sites and Boxes lists. Search across all physical levels and active boxes the user can view. Match part of a code, a canonical or translated space name, a full address, or an external box reference. Show the localized name, containing space, and full address where applicable. Page the matches in a stable order. |
| Open a match | A scan of an active Wathiq space or box label opens the existing space properties or box details directly. The same rule applies to an exact box code or a complete space address with a path separator. A repeated local space code shows the matching addresses. Include authorized boxes awaiting placement. Give the same unavailable message for an unknown, retired, inaccessible, or unsupported label. Restore the submitted search and page when the user returns. |
| Select a node | Keep the tree visible in the split view. The preview shows the name, code, full address, Site publication status, placement eligibility, and capacity. Show immediate children, or for a slot, the present box, assigned box, and contents the user may see. |
| Select the space name or **Details** in the preview | Open the space record. All three tabs use the full width without the hierarchy tree. **Properties** shows the attributes and Site settings where applicable. **Holdings** shows present items, assigned homes, boxes, and reservations within scope. **Event history** shows actions, addresses at the time, actors, and dates. |
| Select **Back to hierarchy** | Return to the same selected space and its tree path. |
| Select **Create Site** | Open the Site creation dialog. Enter the Site name and code. Select the levels below the Site. Collect the required Site contact details and settings. Show Draft. |
| Select **Add** on a parent | Name the next configured child type, for example **Add room** below a building when Floor is omitted. Show the parent address. A terminal space has no child creation action. |
| Select **Edit** on a space | Open the editor for that type. Support Site, Building, Floor, Room, Bay, Row, Shelf, and Slot. Use the same editors for manually created and wizard-generated spaces. |

Use the record heading and action panel layout for the preview and **Properties**.
Group the permitted commands under **Space actions**. Use **Advanced** for hierarchy
and Site management. On narrow screens, open the panel from the heading.
Mirror the layout for Arabic. Keep addresses and codes in left-to-right order.

Show the placement condition and its reason above **Storage capacity**.
Show the capacity bar, total, occupied, reserved, available, and full status.
Distinguish available capacity from permission to place an item.
A slot that is occupied and reserved contributes to both counts. Count it once
in the bar. Withhold restricted values and show an unavailable status.

In the preview and on **Properties**, use the selected space type to choose the
illustration. For a Site, show an archive campus with two buildings, a shared
entrance, a perimeter wall, trees, and an amber location pin. Keep the same
campus for all occupancy states, including when counts are unavailable.
Use the wizard drawings for a building and a floor.
Show a cutaway room, a complete bay, one horizontal row in a bay,
one shelf, or one marked slot. Show stored items only when the visible occupied
count is positive. A reservation alone does not indicate physical occupancy.

Show **Immediate contents** in a compact grid. Show names and codes for rooms
and other large spaces. Use compact code buttons for shelves and slots. Include
the name in the tooltip and accessible name. Use a square for occupied, a diamond
for reserved and a circle for available. Show both marks if both claims apply.
Page children in physical order, up to 24 per page. Page the holdings preview
separately. Keep the selected space and page when the user returns from Details.

At a terminal space, show counts and aligned **Box or aggregation**, **Occupied**
and **Reserved** columns. Use the authorized Holdings pages in code order.
Show up to five boxes and five aggregations at each page position. Keep paging
until both lists end. Link the box code and aggregation number to their details.
Show the aggregation title. Nest a row under a box only if its claims in this
space identify that one visible box on the page. Otherwise show it separately
with the permitted box references. A disclosure control hides or shows the
nested rows. It must not open the box. Keep the selected space, page and
disclosure state when a details dialog closes.

On **Holdings**, show illustrated controls for **Boxes** and **Aggregations**.
Include authorized items with a current or assigned location in the selected
space or a descendant. Count each item once. For a Site, also show **Awaiting
placement** for registered boxes with neither location. Give each group a
separate sort order and page position. Show up to five items per page.
Show the current and assigned locations side by side. For boxes that await
placement, show the registration date and the contents status instead.
On narrow screens, stack the fields. Mirror the controls for Arabic.

Open details from a row. Link visible aggregations and their boxes in both
directions. Under **Holdings actions**, show the permitted registration and
bulk assignment commands. Let staff select waiting boxes and review proposed
locations. Require the existing movement review and confirmation before a move.
Keep the other assignment options available.

Use the icon for each space level from the approved mockup. Show it beside the name in the
tree, the selected space heading, the Add and Edit dialog titles, and child tiles.
For compact slot buttons, show the status marks in place of the level icon.
In the location selector, show it beside each space address. In each space level selector,
show the icon beside the translated level name in the menu and in the selected value.
In the Site level selector, the remove button on each badge removes that level. It works
with the menu open or closed.
Put the icon first in the reading direction.
Keep the tree control for expanding a branch separate from the space icon. Give each tree
selection button an accessible name that includes the space level, code, and name.

In each editor, show name, code, maximum security level, physical storage order, optional
description, and local deactivation. The **Add Site** dialog creates a Draft and omits the
deactivation controls. An administrator can deactivate the Site after creation. Require the
reason when deactivating. Mark each required field with an asterisk and explain the marker
at the top of the form. For a Site, include
address, telephone, contact selector, Box usage, box limit, optional terminal limit, and return
duration. Label the optional limit with the lowest selected level, for example **Maximum
aggregations per shelf**. When the lowest level changes, update the label and clear the
limit. Keep the limit when only higher levels change. Hide this field when the lowest
level is Slot. Use the same label and visibility in Site properties. For an existing Site,
clear the stored limit when the user saves a change to the lowest level.
Section 8.2 specifies the Site notification settings.

On save, validate the parent, code uniqueness, ceiling, settings, version, and access. Explain
an error at the field and preserve the entered values. On success, select the saved space and
refresh the tree, summary, properties, and history. Cancel closes the editor without a change.
Restore keyboard focus after closing.

Require Site administration authority for create and edit actions. Use the two-step empty-Site
wizard in section 3.1. Keep publication, Site permission administration, and eligible leaf
deletion available under their approved rules. Phase 2 delivers setup, actual setup events, and
the Holdings view with an empty state. Phase 3 supplies live box and aggregation holdings. The
sample Sites, contacts, and counts in the mockups are examples.

### 11.2 Shared screens and controls

Provide the aggregation location selectors and movement histories, bulk mapping preview, scan
workbench, inventory reconciliation, requester loans, and staff queues. Follow Wathiq's table,
accessibility, performance, and translation rules. Use sortable server-paginated results and
clear loading, empty, and error states. Verify keyboard focus, English left-to-right layout,
and Arabic right-to-left layout. Protect curated translation wording and provenance.
[WebUI performance](../docs/webui-performance.md) ·
[WebUI design](../docs/webui-design-language.md) ·
[Internationalization](internationalization-and-user-preferences.md)

Keep selectors and branch requests bounded. Apply access checks before counting and paging.
Never download a complete tree or user list to render one selection. For any new cache, specify
its scope, key, freshness, invalidation, failure behavior, and user and language isolation.
Check repeated navigation, abandoned requests, and freshness after changes.

#### Physical requests

Show one row per request in **My requests** and **Staff queue**. Count requests.
Use the access rules for each item and each queue before counting or paging.
Match the request number, purpose, recipient name, aggregation number or title.
If the user also selects a status, the same visible item must match both filters.
Include all visible items in the summary of a matching request. Show the request
number, item count, purpose, recipient, status, delivery window and return date.
For mixed states, show the count for each state. Identify different dates or
recipients. Never combine different windows into one window. Use section 8.2
for return terms. Keep sort controls and both date fields on narrow screens.

Open **Request details** from the row or request number. For a group, show
progress, the requested aggregations, their numbers, assigned boxes and locations,
status and request history. Open the item for its terms, referral and individual
actions. A request with one visible item can open its item details directly.
Keep the Inbox link specific to its item.

For approved items, items in preparation and items in transit, show **Now**
and the working time zone in the heading. In the existing **Delivery window**
column, label the two dates **Starts** and **Ends**. Show **Upcoming** before
the start, **Open** from the start through the end and **Expired** after the
end. Mark an expired end time in red. If the windows differ, direct the
user to the item dates. Keep the return terms in **Return date**.

For a worker with fulfilment access, show **Request new dates** in the
action row for eligible items before dispatch. Keep the warning in that row.
Show when dispatch can start or when the window ended. Give a passed fixed
return deadline priority. Disable **Dispatch items** outside the permitted
times in section 8. Update these controls while the dialog is open.
Keep early picking available. Apply date suggestions only to the indicated
selection. **Back** retains the selection. Use the existing approval process.

For items in transit, show the recorded dispatch time below **In transit**
when all visible items share one dispatch. Check all visible pages. For
separate dispatches or mixed states, show each dispatch time with its item
in transit. Do not offer a change to the dates of dispatched items.
The window status alone does not change custody or prevent delivery confirmation.

For one item, omit the selection controls. For multiple items, show five
rows per page. Permit ten rows per page. Keep page controls outside the
scrolling rows. Select the eligible review items across pages. Use the header
check box for this page only. Show selected counts on this page and other
pages. Retain the selection and form values when the page changes.
Keep review controls above the table. Offer **Start review** for submitted
items, **Continue review** for open reviews and **Review selected** for both.
Show each decision with the count of compatible items. Let staff check the
affected aggregation numbers. Show any applicable question above the final action.
**Back** restores the review actions. **Cancel review** discards the draft
and restores the page, page size, selection and request details. Keep
individual amendments and the existing creation wizard.

Show the worker, Site, recipient and delivery window on the picklist.
Show five items per page. Retain checks across pages. Match a scanned or
entered number across the selection and open the correct page. Show the
count of collected items. Keep
**Print picklist** available before confirmation. Print all items on the
picklist, including unchecked items on other pages. **Back** restores the
checks.

Show timing warnings during picking and dispatch. Use the worker's time
zone. Show **View dates** during picking and the dates directly at dispatch.
Show the current time, delivery limits and return terms. Provide **Request
new dates** before dispatch. Show who will receive the dates before the worker
sends them. For a pending suggestion, set the initial values in **Propose new
dates** to the worker's dates. Keep requester acceptance and approval separate.

Show **Request physical items** to a user with the creation privilege. If no Site is
published, disable this button and explain why. Keep existing requests accessible.
Publication alone does not make an item eligible.

1. **Items & recipient**. Search by part of an aggregation number, title, or description.
   In the quick results, show only physical or mixed items with view and request access.
   Disable an item without a qualifying location. Give the reason. Browse a published
   classification scheme through classifications, root aggregations, and their children.
   A visible parent can supply a path to a child even if the parent is not selectable.
   Keep selections across branches. Apply them together or discard the changes.
   An amendment applies to one item. Search active people by name, email address, or
   username (the part before the at sign). Use the organization browser under its
   existing permission. Follow an organizational unit to a role and its users.
   Let the requester clear the choice or select **Use myself**.
   Show up to three quick matches. Show the total and let the requester open
   **See all matches**. Show five matches per page. Filter aggregations by medium
   and by **Requestable only**. Filter people by **Eligible recipients only**.
   Check the recipient against all selected items. Disable a person who cannot
   receive them all. Do not identify which items that person cannot view.
   Keep selections across pages. Use the last submitted filters for paging.
2. **Delivery**. Show the working time zone. Collect the delivery window and proposed
   return. Check the [delivery window](#delivery-window-and-date-proposals)
   before review and again at submission. Keep the entries after an error.
   Require the purpose for a new request. Delivery instructions are optional.
   Require an explanation only for a change after approval.
3. **Review**. Show the selected items, recipient and delivery data. Allow edits before
   submission. Show that each item has a separate decision.

### 11.3 Location migration and existing consumers

Replace the text columns `aggregations.current_location` and `aggregations.assigned_location`
with the foreign keys in section 5. First count the non-null values in each old column.
Preserve each existing `NULL`. If both counts are zero, no values need mapping.

If either column contains text, preserve the original value and its field. Map each explicit
physical address to a terminal ID through operator review. Report ambiguous or unmatched
values. Keep originals and mapping evidence until the operator approves reconciliation.
Do not guess from the text or turn an unresolved
value into `NULL` or Missing. Review digital-only values, inherited occupancy, clearance
conflicts, and differences between current and assigned locations. Verify any required
mappings before retiring the old text columns and enabling writes to the new columns.

Use a single authority for each location after cutover. Update the API, database views, forms,
search, history, and reports together. Preserve the existing controlled location command for
closed content. Update only the location fields its guards must permit. Keep closure,
legal-hold, disposition, and access restrictions in force.

For a destruction collection report, group by the complete effective **current** location. Show
the assigned location as a separate note when it differs. Use **Locations to verify** for an
unrecorded current location. Never substitute the assigned home. For registered spaces, supply
readable addresses. Preserve historical report snapshots and the existing rules for remaining
physical holdings.
[Collection report implementation](../backend/services/api/disposition/document_snapshots.py)

Check valid generator patterns that read locations during migration. Section 5.2 specifies the
full-address input and the existing target restriction. Migration 134 is an existing
prerequisite. Add the new space schema to `database/schema.sql` and a separate upgrade
migration. Keep seeds separate and use event source `seeding`. If implementation needs a
service setting, update the relevant environment templates and restart guidance. Store Site
settings in the database.

## 12. Approval record and agreed decisions

The user approved the specification and nine-phase plan on 21 October 2026. The ten decisions
below are complete. The later whole-group requirement supersedes the former allowance for
separate commits in one assignment. Revision 1.1 incorporates the approved mockups and the
December compatibility review. Revision 1.2 records the approved location values in section 5.

| Decision | Approved rule |
| --- | --- |
| D1 | Track outside custody and the free-text delivery or return location. Preserve the assigned home. |
| D2 | A slot holds one box. Set Site box usage and limits. Reserve homes and permit configured limits without slots. |
| D3 | Handle physical and mixed holdings. Confirm which items physically accompany a move. |
| D4 | Staff resolve conflicts and may refer requests. Apply view access, reapproval, and the qualified governance self-approval exception. |
| D5 | Default to four days from dispatch. Track deadlines, reminders, extensions, escalation, receipt, and retained history. |
| D6 | Require the signed-in worker's own active badge. |
| D7 | Use Site grants and aggregation permissions. Provide one `SPACE_MANAGER` Profile. Keep governance designation on the role. |
| D8 | Use one order of selected types per Site. Require a reviewed mapping for live structural changes. |
| D9 | Inherit a location when its space and box are both empty. A current box awaiting placement stops current inheritance. A positive terminal ID, Missing (`-2`), or Outside (`-3`, current only) stops inheritance. Preserve explicit overrides and count actual physical units. |
| D10 | Preview and validate the exact mapping again on confirmation. Commit the whole group or none. Make retries safe. |

Approved additions include Missing with a reason, the empty-Site wizard, Site contact details,
Site JSON transfer, Draft publication, deactivation, full operation history, and
contiguous-space recommendations. The scanner operations in section 7.4.3 are in scope. Camera
input and fields identified as optional remain optional. API payload names, technical limits,
and migration numbers for future work belong to implementation.

## 13. Requirement-to-verification plan

For rules 1 to 28 in section 8, see the
[explanation checks](../docs/verification/physical-request-explanations-2026-12-23.md).

For SPM-03, SPM-04 and SPM-13, check the placement review with zero and
one or more replacements. Verify the two homes for each affected member.
Check that confirmation stays visible when the member list scrolls.
Repeat these checks in English and Arabic on wide and narrow screens.

For SPM-04, verify selection across pages, cancellation, a new destination,
an empty list, inherited locations, denied access and a stale child version.
For SPM-06, compare the preview and the four printed copies. Check that
the same aggregation label is valid before and after box placement.

The table defines the acceptance checks. The [release ledger](../docs/physical-space-release.md)
links each requirement to its implementation and test evidence. The
[implementation plan](physical-records-and-space-management-implementation-plan.md) identifies
the phase that owns each requirement.

| Requirement | Evidence required |
| --- | --- |
| SPM-01 Scope | Exercise physical, mixed, and digital-only units. Exclude independent record loans. Move a parent or box with a separately stored or absent member. Confirm destruction of just one physical unit. |
| SPM-02 Hierarchies | Create Sites with independent levels. Verify that a change at one Site leaves the others unchanged. Omit levels. Reject invalid parents, order, cycles, and unsafe restructuring. Rename a space and verify its references. |
| SPM-03 Attributes | Check inherited security and deactivation, new placement denial, existing-home return, and outgoing moves. Test box membership, slot occupancy and reservation, loose storage, unknown limits, reduced limits, cross-Site placement, and concurrent last-place claims. Confirm that an empty surviving box still occupies its slot after destruction. |
| SPM-04 Locations | Test the section 5 value table for both foreign keys. Check independent inheritance, equal-value overrides, clearing one or both fields, omitted fields, and Location not recorded. Verify inherited Missing and Outside, Missing reasons on every write path, active custody, delivery and return locations, and restricted selectors. Check full-address inputs for both generator placeholders, absent inputs, and existing issued values. Check direct and inherited box numbers before and after placement. Test one packing review, reason rules, Back, cancellation and the final Save in English and Arabic. Test different sources, hidden sources, plain text, permitted links and loss of access. |
| SPM-05 Bulk changes | Test the open Bay and final Slot in both UI directions. Test each area level, both placement methods, all three modes and cross-Site mappings. Reject stale, oversized, or incompatible groups before partial effects occur. Retry a confirmed operation. |
| SPM-06 Labels and boxes | Test concurrent BX numbering, width expansion, reprint, replacement, retirement, and absent assigned members. Test QR and Code 128, keyboard output, Enter, focus, manual input, badge mismatch, duplicates, wrong or retired codes, and recovery. Check worker badge access, masking, first issue, concurrent replacement, pending scans, and paged history. |
| SPM-07 Inventory | Run direct and subtree inventories. Check manifests, box-only scans, concurrent moves, confirmed destruction, restricted results, incomplete surveys, and correction authority. |
| SPM-08 Scanned moves | Scan destination, units, and own badge. Deduplicate box contents. Verify several mapped destinations, single-slot rejection, whole-group rollback, and safe retry. |
| SPM-09 Requests | Test one, two, ten, 50 and 100 items. Check one recipient per dispatch, badge and manual checks, separate dispatches and a search across all 20 pages. Check page selection, cancellation, atomic decisions and retry. Overlap acknowledgement and non-receipt with notification delivery. Verify one result and event per item. Test both languages, unpublished Sites, both browsers, disabled matches, recipient defaults, amendments, and changes of access. Test conflicting allocations, referral, access denial, qualified self-approval, required renewed approval, extensions, recall, failed delivery, and partial returns through reshelving. Check accepted dates, adjacent bookings, restricted links and the block on handling before reshelving. Recheck physical existence before request and dispatch. |
| SPM-10 Deadlines and notifications | Compare the two queues and the details in both languages. Test proposals, both approval options, date order across pages, four days from each actual dispatch, approved deadline precedence, changed Site defaults, time zones, extensions, seven-day escalation, and receipt. Check event capture for all 28 types. Test new and revoked grants, partial preparation, restart, retry, protected details and the upgrade of pending and sent groups. Check the shared calendar and the separate delivery intervals. Check 28 inactive types on installation and 56 published templates after activation. Test rollback and repeat deployment. |
| SPM-11 Authorization | Test creator grants, delegation, last-administrator protection, global and Site privileges, ACLs, clearance, type See/Use, cross-Site scope, and loss of access. Verify both location route declarations and allowed and denied API requests. |
| SPM-12 History | Trace setup, publication, deletion, membership-only changes, custody, inherited impacts, and bulk movement in all applicable histories. Test audit rollback and direct writes. After final destruction, compare retained evidence and protected details across linked events for allowed and denied users. |
| SPM-13 Integration | Compare fresh and upgraded schemas. Test reviewed and ambiguous legacy values, generators, closure and hold guards, destruction report grouping, and old snapshots. Exercise the approved screens in English and Arabic. Check search, pagination, and translation artifacts. Check the compact grid, action panel, and placement indicators. Repeat the [space benchmark](../docs/physical-space-release.md#space-performance-check-after-each-change) after each space management change. |
| SPM-14 Wizard | Check all three conditions in section 3.1 in the Site preview and on Properties. Check that the action disappears after creation. Verify all seven illustrations, skipped levels, per-parent totals, capacity, the highlighted address, and edited counts in English and Arabic. Try a manual, inactive, imported, or concurrently created child. Check background progress, restart, atomic creation, notification, retry, and leaf deletion under concurrent placement. Verify that a pruned intermediate space remains ineligible. |
| SPM-15 Site details | Require name, address, telephone, and a valid system user. Verify number formatting, bounded contact search, retained selection, and absence of new authority. |
| SPM-16 JSON transfer | Round-trip a complete definition across instances. Test all four export choices, missing and ambiguous matches, replacements, cancellation, code conflicts, upload size, rollback, and retry. Verify more than 50,000 spaces, status after navigation, download access and completion messages. Check fresh IDs, excluded holdings and grants, local history, deactivation, and destination Draft status. |
| SPM-17 Publication | Test manual and imported Drafts, operational denial through selectors, direct requests and scans, eligible setup, failed and stale publication, valid publication, inherited status, and publisher history. |
| SPM-18 Recommendations | Check actual demand, physical order, gaps, unknown capacity, no fit, and full-address mappings. Race manual and scanned confirmations for the same space. Verify the losing group leaves no partial assignment, reservation, or successful-change event. |

Use a new, uniquely named disposable PostgreSQL database for each database-backed verification
run. Initialize the required schema, point all fixtures at that database, and drop it after
success or failure. Report creation or cleanup failures.
