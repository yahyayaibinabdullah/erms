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

The approved rehearsal uses synthetic old values. It writes the original report, each decision,
the exported Site, the import result, both schema definitions, and database cleanup to the
run directory. Run it from the repository with
`backend/services/api/.venv/bin/python tools/check_physical_space_release.py`.

## Set up and publish a Site

1. Give the operator an effective role with the `SPACE_MANAGER` Profile or the applicable
   global privileges. In **Physical spaces**, create a Site and select its creating role.
   The Site starts as Draft. That role receives the Site permissions it can exercise.
2. Enter the Site name, address, telephone number, and Contact User. Set the hierarchy
   levels, security ceiling, box policy, capacities, loan duration, and notification schedule.
   The default loan duration is four days from each item's actual dispatch.
3. Add spaces manually or start the wizard on a Site with zero sub-spaces. Review the
   counts and example addresses before confirming. Once children exist, use the individual
   space controls. Delete a leaf only when empty, unassigned, and unreserved.
4. Check terminal addresses, physical order, ceilings, and Site grants, then publish.
   To move a definition to another instance, export the Site and select which external
   references to include. Review matches or select replacements in the destination.
   Publish the imported Draft when ready. See the [file format](../specs/site-definition-json.md).

A Site administrator can use **Permissions** to grant or revoke Site permissions, including
those for their own role. Keep at least one effective administrator. A Contact User assignment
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

Register an empty box at its Site. When placing it, select the terminal space. When packing
an aggregation, select the box. For loose storage, use a terminal space at a Site that
permits it. The full address identifies the space and the BX code identifies the container.
Use the move mode to change the current location, change home to change the assigned
location, or relocate to change both after physical confirmation.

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

## Use a scanner

Use a 2D scanner that decodes QR and Code 128 and sends keyboard input with an Enter suffix.
Set the device's keyboard layout to match the workstation. Open the required action in the
workbench and focus the scan field. Wait for the application to accept each scan.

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
