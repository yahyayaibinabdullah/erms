# Physical move orders and bulk reassignment

| Document | Status |
| --- | --- |
| Wathiq · MO · Revision 1.2 | Approved design and mockups. See section 10 for the operating decisions. |
| Author and revision date | Codex, 31 December 2026 |
| Approval | Product owner, 31 December 2026. This revision retains the six operating decisions. |
| Implementation and verification | [Implementation](../docs/physical-space-implementation.md) · [Operator instructions](../docs/physical-space-operations.md#work-with-a-move-order) · [Verification](../docs/verification/physical-placement-2026-12-31.md) |
| Existing contract | [Physical records and space management, revision 1.66](physical-records-and-space-management.md) |
| Navigation agreed for the design | **Move orders** beside **Sites** and **Boxes** on **Physical spaces** |
| Review material | [Open the interactive examples](../mockups/move-orders/index.html) · [Approved decisions](#10-approved-decisions) · [Acceptance checks](#11-acceptance-checks) |

## Table of contents

- [1. Purpose and scope](#1-purpose-and-scope)
- [2. Terms and definitions](#2-terms-and-definitions)
- [3. Problem and context](#3-problem-and-context)
- [4. Capacity and competing workers](#4-capacity-and-competing-workers)
  - [MO-06 · Choose the protection that the Site can support](#mo-06--choose-the-protection-that-the-site-can-support)
    - [Example A · A shelf with a limit](#example-a--a-shelf-with-a-limit)
    - [Example B · A room with no recorded limit](#example-b--a-room-with-no-recorded-limit)
  - [MO-07 · Release all or none](#mo-07--release-all-or-none)
    - [Example · Two workers try to hold the same slot](#example--two-workers-try-to-hold-the-same-slot)
- [5. Functional requirements](#5-functional-requirements)
  - [MO-01 · Find work without knowing the source](#mo-01--find-work-without-knowing-the-source)
  - [MO-02 · Choose the operation](#mo-02--choose-the-operation)
  - [MO-03 · Derive the choices from the destination](#mo-03--derive-the-choices-from-the-destination)
  - [MO-04 · Show only useful placement controls](#mo-04--show-only-useful-placement-controls)
  - [MO-05 · Separate the work count from the capacity count](#mo-05--separate-the-work-count-from-the-capacity-count)
- [6. User interface and workflows](#6-user-interface-and-workflows)
  - [MO-08 · Separate the order from the units](#mo-08--separate-the-order-from-the-units)
  - [MO-09 · Confirm work and handle changes](#mo-09--confirm-work-and-handle-changes)
  - [Plan the destination of each box](#plan-the-destination-of-each-box)
    - [Choose a complete range](#choose-a-complete-range)
    - [Set each destination](#set-each-destination)
    - [Map branches and allocate slots](#map-branches-and-allocate-slots)
    - [Screens in the application](#screens-in-the-application)
  - [Review the mockups](#review-the-mockups)
- [7. Paper and electronic work lists](#7-paper-and-electronic-work-lists)
  - [MO-10 · Group by the route that the worker walks](#mo-10--group-by-the-route-that-the-worker-walks)
- [8. Technical considerations](#8-technical-considerations)
- [9. Access, history and operational safeguards](#9-access-history-and-operational-safeguards)
  - [MO-11 · Use the existing controls](#mo-11--use-the-existing-controls)
  - [MO-12 · Keep a long move safe to resume](#mo-12--keep-a-long-move-safe-to-resume)
- [10. Approved decisions](#10-approved-decisions)
  - [Authority, idle review and issued paper](#authority-idle-review-and-issued-paper)
- [11. Acceptance checks](#11-acceptance-checks)
- [12. Revision history](#12-revision-history)

## 1. Purpose and scope

A worker can plan a move in minutes. The physical work can take days. During this
time, another worker can need the same box or the same place. A reader can also
ask where to find an aggregation. The answer must depend on the last physical
event that a worker confirmed.

Use a **move order** to record the plan, protect the work and show progress.
Keep the **assigned location** as the normal home. Keep the **current location**
as the last confirmed physical position or transit state. Show the
**planned destination** separately. A printed list is an instruction to a worker.

This specification governs physical group moves. It supersedes the earlier
single confirmation for these moves. Keep the other placement rules. The mockups illustrate
behavior. They do not define permissions, database structures or API contracts.
If a picture and a rule differ, resolve the difference before implementation.

| Existing section | Keep | Approved change |
| --- | --- | --- |
| [§§3–5](physical-records-and-space-management.md#3-hierarchies-and-codes--spm-02) | Site levels, box policy, effective locations, inherited homes, capacity and security | Include active move holds in placement checks. Show transit separately from delivery or loan. |
| [§6, SPM-05](physical-records-and-space-management.md#6-bulk-relocation-and-reassignment--spm-05) | Source selection, approved grouping, preview, five-row review, location effects and retry protection | For physical group moves, reserve the complete plan at release. Record the actual work in confirmed parts. |
| [§6.1, SPM-18](physical-records-and-space-management.md#61-contiguous-empty-space-recommendations--spm-18) | Storage order, complete fit, security and exact mapping | Exclude conflicting holds. A proposal still creates no hold. |
| [§7](physical-records-and-space-management.md#7-labels-scanning-and-worker-attribution--spm-06) and §9 | Active labels, worker attribution, access at both Sites and resource permissions | Check the active order and its revision when the worker records work. |
| §§8, 10 and 11 | Physical requests, custody, event integrity and the existing space browser | Link to movement details. Keep storage moves separate from loans, deliveries and returns. |

**Scope.** Use an order for a group that must move physically, even if only
one unit remains in the group. Keep direct placement and the existing single-item
and scan tools. Each tool must respect the same holds. A direct action must
never bypass an order that already controls the item. This specification does not add
a mobile synchronization service, a packing algorithm based on box dimensions,
or an automatic transfer of custody.

[↑ Contents](#table-of-contents)

## 2. Terms and definitions

| Term | Meaning and example |
| --- | --- |
| Terminal space | A space at the last level in the Site configuration. It can be a room, a shelf, a slot or the Site itself. A missing child does not make an intermediate space terminal. |
| Unit to carry | One whole box or one loose aggregation that staff track separately. A worker picks a packed box once. |
| Place | One unit of the applicable storage limit. A slot takes one box. A shelf with a limit of 40 aggregations uses the aggregation count. |
| Home reservation | A continuing claim from an assigned box or an effective assigned location. It can remain after a pickup. |
| Move hold | A temporary claim for an order. It protects a whole box, a loose unit, a specific slot, or an amount of capacity. It does not establish occupancy or a new home. |
| Trip | A group that one worker can carry and check on one run. A trip can be part of a larger order. |

[↑ Contents](#table-of-contents)

## 3. Problem and context

Omar must move a box to a different room. Rana starts another plan while
the box is on Omar's trolley. If the first plan changes the current address
at release, a third worker will search an empty shelf. If the plan reserves
nothing, Rana can select the same slot. A hold protects the plan. A pickup
establishes transit. A placement establishes the final position.

![The yellow box stays at its source at release, travels on a trolley and arrives only after placement.](assets/physical-move-orders/location-over-time.svg)

[↑ Contents](#table-of-contents)

| Workload | Example for review | Design consequence |
| --- | --- | --- |
| One box with many records | One box in Room 1 | Count one slot. Show the records in the review by box. |
| One trip or several trips | 5, 10 or 20 boxes in the examples | Show five choices or five units per page. Keep the plan when the page changes. |
| Large storage area | 76,800 slots below a test Site | Read one result page. Show a small part of the physical layout. Do not ask staff to select from all the slots. |

These values describe test cases. The number of boxes in each live order
depends on the Site. The [SPM-05 limit](physical-records-and-space-management.md#6-bulk-relocation-and-reassignment--spm-05)
still applies.

## 4. Capacity and competing workers

These design decisions explain how to prevent conflicts when workers
plan at the same time. The destination determines the protection.

[↑ Contents](#table-of-contents)

### MO-06 · Choose the protection that the Site can support

| What is known | Protection at release | Other incoming orders | Information to display |
| --- | --- | --- | --- |
| Exact slot | Hold the slot for the reviewed box. | Other slots can be used. Another box cannot take this slot. | Address, held status and affected box. |
| Non-slot space with a limit | Hold only the additional aggregation places needed for the planned effect. | Permit other orders up to the remaining limit. | Limit, distinct existing commitments, other holds, demand and remaining places. |
| Non-slot space without a limit | A worker checks the fit. Give one order temporary control of incoming placement at that destination. | Let others use other rooms or shelves. Keep conflicting orders in draft. Offer another address or a retry. | **Capacity unknown**. Show the active incoming order only when permitted. |

[↑ Contents](#table-of-contents)

#### Example A · A shelf with a limit

![A box of four and three loose aggregations require seven of forty places, even though a worker carries only four units.](assets/physical-move-orders/shelf-capacity.svg)

The shelf contains 28 aggregations. It is the assigned home for 26. Of these,
24 are also present. There are 30 distinct existing commitments (28 + 26 − 24).
A different order holds three additional places. Seven remain.

The new order needs seven places. If another worker gets two of them first,
only five remain. The new order must stay in draft. It must not hold the five
places or silently split the box. [Try the shortage](../mockups/move-orders/index.html#short).

Two workers can also use the seven places together. One order needs four
places for the contents of a box. The other needs three for loose aggregations.
Both orders can proceed in either sequence. At each release, lock the shelf
and check that the reviewed destinations still have enough capacity. A change
in the number of free places alone does not require another review if all
units still fit.

Count the union of current, home and active claims for each effective unit
at each destination. A return to that unit's own reserved home uses no second
place. A box with no current or assigned members consumes a slot, but uses
zero aggregation places at a non-slot space. A limit in aggregations cannot
establish that a large or empty box physically fits. Let the worker report
an obstruction at any destination.

Keep **Full** for the approved physical count. **No available places** can
also result from reservations. Do not add overlapping totals. Do not show
a numeric total for a parent if its children have incompatible units or
unknown coverage. Include restricted contents in the checks. Keep restricted
identities and derived counts out of unauthorized views.

[↑ Contents](#table-of-contents)

#### Example B · A room with no recorded limit

![Omar is using Room 2. Rana waits or checks an alternative room. No capacity figure is available.](assets/physical-move-orders/unknown-room.svg)

[Inspect the room before release](../mockups/move-orders/index.html#room).
The form shows one destination and five loose aggregations. It omits box
and slot controls. The worker must check the fit before release.

![The worker checks that the five aggregations fit in Room 2. The release button stays disabled until this check.](assets/physical-move-orders/room.png)

A blank limit does not mean zero or unlimited space. A precise address does
not tell Wathiq the size of a box or the area available on the floor.

| Policy option | Benefit | Cost or risk | Recommendation |
| --- | --- | --- | --- |
| Require a numeric limit before every move | The system can check the configured count. | This excludes existing Sites without a limit. A count does not prove physical fit. | Do not require a new Site setting. |
| Allow concurrent arrivals after individual checks | Workers can use the same room in parallel. | Two workers can each decide that the same corner is free. | Do not use this as the default. |
| Verify the fit and allow one incoming order per terminal space | Workers coordinate use of the room without artificial slots. | A large room can have an unnecessary delay while an order is open. | **Approved.** Configure smaller real spaces or set a useful limit if this causes delays. |

Use one check per affected destination for the reviewed load. Repeat it if
the load, destination or condition changes. For example, if another order has
placed boxes since the inspection, the worker must check the room again.
Do not recommend space with an unknown limit as available. Let the worker
choose an alternative and inspect it. Do not reserve every room in a
selected area. Release this control after the last incoming unit for that
space is reconciled. Check existing reservations and protect committed
returns. A home edit or manual action must not bypass the check. If a
return needs priority, pause the affected work and reconcile it before
another worker uses the same physical space.

[Try a second order for a room with an active hold](../mockups/move-orders/index.html#waiting).

[↑ Contents](#table-of-contents)

### MO-07 · Release all or none

A draft lets workers compare options. Holding space while a worker browses
would block other work for an unknown time. Waiting until placement to check
availability would send two workers to the same place.

![Three workers request six places. Two orders succeed. The other gets no partial hold.](assets/physical-move-orders/competing-orders.svg)

The example shows one possible order of events. The first successful
transaction wins. A worker's name, place on the screen or time of opening
the form gives no priority.

1. At release, use one short database transaction. Protect all affected
   resources in a consistent order. Check the order revision and the exact
   reviewed mapping. Repeat the access, membership, source, custody,
   publication, hierarchy, capacity and eligibility checks.
2. Protect each unit against a second pick. Include the box, its membership
   and any loose or inherited units whose movement would conflict. An attempt
   to move the same box elsewhere also conflicts. Distinct boxes can move
   from the same shelf.
3. Enforce one active claim for an exclusive destination. Protect shared
   capacity against concurrent allocations. Include existing placements,
   reserved homes and in-progress plans. Never use the result of an earlier
   availability search as proof of ownership.
4. Save all holds, the release event and the order revision together. If any
   part fails, save none of these changes. Keep the draft. Return the same
   result for a repeated successful command. Never keep a database transaction
   open while a worker handles a box.
5. Make active holds visible to every placement path. This includes scans,
   bulk and individual changes, packing, loan and return work, hierarchy
   changes, capacity edits and other API callers. Block incompatible changes
   or require a safe revision. Do not strip an existing loan or home claim.

For a conflict, show the affected rows in **this order**. Group them by
destination or cause. Show the blocking order only when authorized. Keep
unaffected choices in the draft, without promising they will remain available.
Offer a fresh recommendation or manual selection. Require another review.
Check the complete order again. A change to a relative or contiguous plan
requires an explicit choice of a valid method. Never silently relax the method.

[Review conflicts involving several orders](../mockups/move-orders/index.html#conflict).
In this example, three other orders hold the planned slots for the first,
third and fifth boxes. The worker can see the three conflicts together.
This order has no claim on either free slot.

![Five proposed destinations with three conflicts. Review alternative keeps the worker on this order.](assets/physical-move-orders/conflict.png)

[↑ Contents](#table-of-contents)

#### Example · Two workers try to hold the same slot

Omar and Rana both need slot `SL06`. Omar’s order `MV-024` gets the slot
first. Rana’s order `MV-025` gets no holds, even though its other four slots
are still free. Rana can review an alternative for `SL06` and try again.
The two panels and simulation controls are for this example only.

![The second order has no holds, although four of its proposed destinations are still free.](assets/physical-move-orders/two-releases.png)

[↑ Contents](#table-of-contents)

## 5. Functional requirements

### MO-01 · Find work without knowing the source

Use **Move orders** as the third tab. Show one row per order. The two-worker
example in the earlier review explains a conflict. A column for each worker
would make it necessary to scroll across the page to find an order. It would
also expose information about unrelated work.

[Try the revised order list with 12 workers and 24 orders](../mockups/move-orders/workspace.html).
Filter by worker, change pages, open an order and return. The example counts
are test data. They are not limits.

![Move orders shows one row per order with route, worker, progress and status.](assets/physical-move-orders/orders-en.png)

| Entry | Show or permit | Do not do |
| --- | --- | --- |
| Move orders | My orders and all authorized orders. Show order number, Site, source, destination, responsible worker, progress, status and last activity. Show an issue separately from status. | Do not load one panel for each worker or download all orders to filter them. |
| Sites → Space actions | Start a move from the selected space. Open orders that use it or its descendants as a source or destination. | Do not assume the destination is the current selection. |
| Boxes → Box details | Link to the current order and show the proposed destination when authorized. | Do not replace the current address with a proposed address. |
| Holdings and Storage capacity | Distinguish occupancy, homes and temporary holds. Open the related order if access permits. | Do not count a place twice or disclose a restricted worker, order or item. |
| Order details | Show the current revision, worker, trips, units, addresses, holds, unresolved issues, history and picklist. Resume work here. | Do not make the worker repeat the original source search. |

| Who is working? | What the design allows | What it prevents |
| --- | --- | --- |
| One worker with several orders | **My orders** shows work assigned to that worker. Pause one order and open another. | Pausing cannot free a destination that a worker still needs. |
| Twelve workers with independent orders | **All orders** shows the orders that the user can see. Filter by worker or Site. | A second worker cannot claim the same unit or the same exclusive place. |
| Two workers sharing the same shelf | Permit separate orders if the recorded limit can take both loads. | A worker cannot rely on an earlier count after another order has taken places. |
| A second worker taking over one order | Record a handover after both workers account for the outstanding units. | Two workers cannot record work independently on the same order. |

Use a bounded worker selector. Support Site, status, date range and search by
order number, full address, box code or aggregation number. Keep submitted
criteria, sort and page when a worker opens and closes a row. Use server paging
and a stable order with a unique tie-breaker. Apply permissions before counts
and paging. Allow five rows per review page. A page and a trip can differ in size.

Use the Boxes table layout. Let a worker open the whole row by mouse or
keyboard. Show the trolley beside the title. Use a box, a folder or a
draft sheet to identify the work. Keep the text, status icon and counts.
Color alone cannot explain a discrepancy. On a narrow screen, stack the
same facts and put the column choices in **Sort by**.

| Control | Rule | Example |
| --- | --- | --- |
| All orders and My orders | Count the same authorized set after applying the submitted criteria. Apply the worker scope to My orders. | A manager can see six orders. Two belong to the manager. Show 6 and 2, even when the current page has five rows. |
| Search | Show the order query, worker and status. Match a selected worker by ID. | Two workers can have the same name. A selection must match only one account. |
| Filters | Show the Site and the first and last activity dates. Count populated secondary fields. | Include the last date through the start of the next day, exclusive, in the working time zone. A local day can have 23 or 25 hours. |
| Progress | Count physical units once. Show placed units over the total. Show units in transit and pending pickup separately. | A trip of five boxes with two in transit and one placed has two left to pick. |
| Empty result | Distinguish an empty directory, no work for the signed-in worker and a filter with no match. | Clear the search without removing access limits. |

![Arabic order filters and the shared five-row pager.](assets/physical-move-orders/order-filters-ar.png)

[↑ Contents](#table-of-contents)

### MO-02 · Choose the operation

Keep **Assign or move a group**. Keep the order of the controls, **Operation**,
**Source**, then **Destination**. Start from **New move order** for physical
work or from **Bulk assignment** for all three operations. Show the effect of
the operation before the worker selects the units.

[Try the group form](../mockups/move-orders/index.html#setup). Change the
operation, then select a sample route. Compare a mixed shelf with a room
that has no shelves. The samples stand in for the existing source and
destination selectors.

![Group form with one destination shelf for a box and three loose aggregations.](assets/physical-move-orders/setup.png)

| Operation | After review | At pickup | At confirmed placement |
| --- | --- | --- | --- |
| Move only (current label **Move now**) | Release the order. Hold all required resources. | Show **In transit**, the worker, and the last source. Keep the home. | Update the current location. Keep the home and its reservation. |
| Change assigned location | Confirm the complete change in one transaction. Update only assigned locations and applicable home reservations. | No pickup, order or picklist. | No physical change. Keep the actual location, loan and custody. |
| Move and reassign | Release the order. Keep both addresses unchanged. | Record transit. Keep the old home. | Update current location and home for the units placed. Apply the approved rules for packed and absent members. |

**Why.** An archive can change the planned return shelf for a loan without
asking a worker to fetch it. Conversely, a box in a temporary room can still
have its permanent home on the original shelf. Combining the actions would
make at least one of these cases inaccurate.

[Compare the assignment-only review](../mockups/move-orders/index.html#home)
with [a permanent move](../mockups/move-orders/index.html#permanent).

[↑ Contents](#table-of-contents)

### MO-03 · Derive the choices from the destination

Read the receiving Site's published configuration. Use its **last configured
level**, **Box usage** and **capacity limit** independently. A Site can omit
levels. For example, a room can be a final address at one Site and a search
area at another. The operator must not select a fictitious shelf or slot.

| Last level | Box usage | Permit | Block or omit |
| --- | --- | --- | --- |
| Slot | Required | One eligible box per slot, including an empty box. | No loose placement or second box. |
| Slot | Optional | One box per slot. Offer explicit packing if necessary. | Optional does not permit a loose item in a slot. |
| Slot | Not used | No valid combination. | Reject the Site configuration. Do not offer a workaround in the move form. |
| Any level except Slot | Required | One or more boxes in the same space, subject to the applicable limit. | No direct loose placement. |
| Any level except Slot | Optional | Boxes, loose aggregations or both together. | Do not force packing or infer that a loose item belongs in a selected box. |
| Any level except Slot | Not used | Loose aggregations only. | Hide box search, packing, box counts and box columns. Block an incoming box until staff use an authorized unpacking process. |

A Site with no levels below Site has one terminal address. Never create
additional levels during a move. Reject an incomplete branch as an exact
destination. Keep the existing special states **Missing** and **Outside
registered spaces** out of destination recommendations.

[↑ Contents](#table-of-contents)

### MO-04 · Show only useful placement controls

| Selection | Permit | When the choice is invalid |
| --- | --- | --- |
| Exact terminal destination | Show the full address once. Use it for the selected group if eligible. Offer per-unit exceptions. | A single slot cannot take several boxes. Select other slots or an area. |
| Two compatible areas at the same level | Require a choice. Offer **Preserve relative positions** and **Recommend available spaces**. | If a relative path is missing, ambiguous, inactive or incompatible, stop. Never switch methods automatically. |
| Different levels, different lower hierarchies, or individual units sent to an area | Recommend an eligible set of terminal spaces with known capacity. Permit explicit terminal mappings. | Hide relative placement if there is no common path. A room without shelves needs no subordinate mapping. |
| Manual branch rules or individual destinations | Use the existing mapping controls. Review every resulting address. | Reject duplicate or incomplete mappings. A similar code does not establish a match. |
| Contiguous recommendation | Require a complete run of eligible, empty terminal spaces in physical order. | No unknown limits, gaps or silent substitution of scattered spaces. |
| Exact or relative mapping to a space with unknown capacity | Apply the manual check in MO-06 to each terminal destination. | The mapping establishes an address only. Never present it as proof of fit. |

For example, two Bays can have the same arrangement of Rows, Shelves and
Slots. Match the storage order at each level below the Bay. If the box
comes from the second Row, fourth Shelf and third Slot, use the same
positions in the destination Bay. Ignore differences in codes and names.
If another order holds that slot, stop. The worker must decide whether
a different position is acceptable. Keep one placement method per proposal.

Use the approved source criteria, including current location, assigned
location or both. If the two positions differ, a relative mapping needs one
unambiguous source. For physical work, always direct pickup to the actual
confirmed location. Do not send a worker to an empty home to collect an item
on loan.

An area can be a Site, Building, Floor, Room, Bay, Row or Shelf when lower
levels exist. Apply the rules at the final address for each unit. Keep the
existing bounded space browser and submitted search filters. Do not run an
empty search. Source search can show occupied spaces. Destination search must
account for existing claims and active moves before it selects the result page.

Apply the [SPM-05 space selector rules](physical-records-and-space-management.md#6-bulk-relocation-and-reassignment--spm-05)
in the source, destination and replacement dialogs. Start with **Name, code
or address** and **Site**. Put **Space type** and **Security level** under
**Filters**. Keep the badge visible when a filter is set. Hiding a criterion
must not remove its value. Editing it must not change the current results.

For example, select a Site and a security level. Collapse **Filters**.
The badge shows 1. Submit the search. Clear the security level but do not
submit. The next page still uses the submitted level. To run a new search,
enter or select a criterion other than the Site. Never load all spaces to
fill a blank results area. An occupied slot can be a source. It cannot
receive another box. Keep these two decisions in the existing service.

[English selector](assets/physical-move-orders/order-search-en.png) ·
[Arabic selector](assets/physical-move-orders/order-search-ar.png) ·
[New order after source selection](assets/physical-move-orders/new-order-en.png)

[↑ Contents](#table-of-contents)

### MO-05 · Separate the work count from the capacity count

| Example | What the worker sees | What Wathiq checks |
| --- | --- | --- |
| [Boxes in slots](../mockups/move-orders/index.html#slots) | By box. Show the exact source and destination slot for each box. | One slot per box. Check the box limit separately. |
| [Loose items on a shelf](../mockups/move-orders/index.html#loose) | By aggregation. Show the common shelf once, then each number. | Each separately tracked aggregation uses one place. |
| [Boxes on a shelf](../mockups/move-orders/index.html#shelf-boxes) | One shelf address. Show box codes and contents counts. | Count applicable members. Do not count the container again. |
| [Boxes in a room](../mockups/move-orders/index.html#boxes) | One room address. No slot column or slot mapping. | Check the room limit and the separate limit for each box. |
| [Mixed shelf](../mockups/move-orders/index.html#mixed) | Distinguish boxes from loose aggregations. Show both totals. | Both types draw from one aggregation limit. |
| [Room with no recorded limit](../mockups/move-orders/index.html#room) | Show the actual room and a physical check. | Capacity is unknown. Continue all other checks. |
| [Optional boxes in a room](../mockups/move-orders/index.html#room-mixed) | Show both types of unit under one room address. | The same rules apply without shelves. |

![Mixed shelf review shows one box and three loose aggregations, with capacity in aggregations.](assets/physical-move-orders/mixed.png)

Use one row per physical unit. Expand a box to see authorized members.
Keep separately located children separate. If a child inherits both locations,
the parent accounts for it. Exclude digital-only items. Deduplicate a box and
a member selected with it. Do not double-count a selected child or a member
with both a current and an assigned reference.

For example, a parent and two children move to a shelf. The first child
inherits both locations. The second child has a separate assigned home.
The worker picks the parent once. Reserve two places on the shelf, one
for the parent and one for the child with the separate home. Protect both
children from a conflicting order. Keep the separate home for **Move only**.
A third child with its own current location stays there.

For a permanent move, keep the existing rules for assigned members away on
loan. An absent member can require a home place at the destination. Do not
add it to the pickup list. Keep its current location and custody. If the
current box is also in the order, that box determines the effective permanent
placement. Group mutually dependent changes in one confirmation. If they
cannot be separated safely, explain the dependency before release.

[↑ Contents](#table-of-contents)

## 6. User interface and workflows

### MO-08 · Separate the order from the units

Use one responsible worker for an order in the first design. Many workers
can have separate orders. The responsible worker and the user who planned the
move can differ. Show the actual actor for each confirmation. Do not use the
planner's identity as evidence of pickup.

| Order state | Permitted action | Effect and restriction |
| --- | --- | --- |
| Draft | Edit, save, preview, discard or release | No holds. Mark any preview **Draft · Do not move**. |
| Released | Issue the work list and start work | All required holds exist. No pickup is implied. |
| In progress | Pick, place, report an issue or pause | Save each verified group. Keep unrelated units available for work in this order. |
| Paused | Inspect progress, review issues or resume | Keep holds. Check permissions, worker, revision and physical state before resuming. |
| Completed | View results and history | All units have a verified final outcome. No active move holds remain. |
| Cancelled | View retained evidence | Allow only after staff account for all physical work. Preserve confirmed changes. |
| Expired | Review and prepare a fresh draft | Allow only for a demonstrably unstarted release. Do not restore the old holds on retry. |

| Physical unit | Where to find it | What is protected | What must happen next |
| --- | --- | --- | --- |
| To pick | Confirmed source | The unit and its destination. Keep existing source occupancy and home. | Verify the source and the unit. |
| In transit | Worker and optional trolley or staging reference, with last confirmed source | The unit, the destination and any retained home. Release only the source occupancy that actually ended. | Verify the unit at its destination or report the problem. |
| Placed | Verified destination | Replace the move hold with actual occupancy and the applicable home in one transaction. | Retain the event. Do not allow a duplicate placement. |
| Issue | Keep the last verified state and address or transit reference | Protect the affected unit and disputed space. | Reconcile before further work on that unit. An issue is separate from its physical state. |

A trolley is an optional handling reference. It is not a permanent level in
the Site hierarchy. A move must not put an item on loan, change the loan
custodian or use **Missing** to represent transit. Existing views that show
location must distinguish transit from a confirmed shelf address.

**Example.** Omar places eight boxes, puts two more on a trolley, then pauses.
The list shows 8 placed, 2 on the trolley and 10 to pick. Twelve destinations
remain protected. To resume, he can find the two boxes on the trolley without
going back to their old shelves.

[Open the paused order](../mockups/move-orders/index.html#work).

![The earlier 20-box example shows work in progress on the second trip.](assets/physical-move-orders/paused.png)

Before release, show the route, worker, units per trip and trip count.
If the worker field is empty, use the signed-in worker. Recheck the worker's
access to the actual plan at release. A draft has no holds. A conflict
must leave the complete order without new holds.

At work time, group pickup by source and placement by destination.
On each row, show the other address. Keep the trip number separate from
the page number. **Select this page** applies only to eligible rows on
the current page of the current trip. Change the review count when the
worker changes the selection. Do not carry checks to another view or page.
Keep the history and the route available to an authorized supervisor.
Show the first unresolved issue and a link to the affected trip and page.
Do not release a hold when a worker inspects an issue or a review flag.

![Pickup shows the source once and gives each unit its destination.](assets/physical-move-orders/work-pick-en.png)

[↑ Contents](#table-of-contents)

### MO-09 · Confirm work and handle changes

Check the active revision, authority, unit state, contents, destination and
holds at each confirmation. Require the correct worker to identify the units
actually handled. A checked row or scan adds a unit to the review. Only an
explicit confirmation records the event. For scans, keep the existing
destination, item, signed-in worker badge and final confirmation rules.
A permanent move still requires physical confirmation.

Commit one verified selection together. On a failed check, leave that
selection unchanged and identify the units to reconcile. Do not reverse
earlier confirmed work. A database rollback cannot put a box back on a shelf.

| Problem | Safe response | Unsafe response |
| --- | --- | --- |
| A destination is occupied or physically unsuitable | Stop that unit. Record the discrepancy. Retain the hold until the problem is accounted for. Review a replacement. | Mark the item placed or direct the worker to an unreviewed address. |
| A worker reports a missing box at pickup | Protect the unit. Check the last location and refer it for the existing discrepancy process. | Record a pickup or declare the box missing automatically. |
| The worker or access changes | Stop further confirmations. Verify a handover and the physical position before a replacement worker continues. | Permit a former worker's badge or change an earlier event. |
| A worker retries after a connection failure | Return the recorded result for the same command. Reload current progress for a stale revision. | Apply a pickup twice or consume capacity twice. |
| A worker cancels after placing part of the load | Preserve completed placements. Account for the units in transit. Release only the unused holds that can safely end. Show the partial outcome in history. | Undo physical work in the database or call an incomplete trip fully placed. |
| The order has no activity for the configured interval (default 48 hours) | Warn the responsible worker and flag it for review. Protect any work that might have started, including work from a printed list. | Free a destination just because the user signed out or a timer elapsed. |

Acquire a replacement and retire the superseded claim together. If the
replacement fails, keep the original protection. Keep the disputed space
unavailable until the obstruction is resolved. Increment the order revision.
Invalidate obsolete work instructions and account for printed copies. Keep
unaffected confirmed work. Review any effect on other units before proceeding.

[↑ Contents](#table-of-contents)

### Plan the destination of each box

Use these screens at **Destination** in **Assign or move a group**.
They apply to the same group that the worker will review. Keep the operation,
source, location basis and source scope visible or accessible. Use the
illustrated space browser and its search filters for location changes.
Each method answers a different question.

| Worker needs to | Method | What the worker accepts | If the group does not fit |
| --- | --- | --- | --- |
| Keep boxes together in storage order | **Recommend contiguous spaces** | One complete range with a destination for each unit | Select a different area or explicitly choose available spaces with gaps. |
| Choose a particular place for each unit | **Set per item** | An exact location for every box or loose aggregation | Change the affected location. Keep the other choices. |
| Keep each source group in its own destination area | **Map branches** | The branch pairs and all final destinations | Correct the affected branch or its slots. Never use another branch to complete the plan. |

The choices above supplement **Preserve relative positions** and
**Recommend available spaces**. A branch rule does not require matching
positions, and an automatic allocation does not require adjacent slots.
Only the contiguous method requires adjacency.

#### Choose a complete range

[Try the range selector](../mockups/move-orders/placement.html#contiguous).
Select five boxes. One recommendation starts at SL03 and ends at SL07.
The other rows are alternatives for the **same five boxes**. With only one
box, each row has just one slot. Never ask the worker to select five ranges.

![The numbers 1 to 5 link the boxes to the proposed slots. The other colours show free, occupied and reserved slots.](assets/physical-move-orders/contiguous-spaces-first.png)

1. Check the source, search area and count. Use **View boxes** to check each
   number against its box code and full addresses.
2. Select a range. Update the map and the proposed addresses together.
   Identify occupied and reserved slots only when access permits it.
   Keep the technical codes in their original direction in Arabic.
3. Select **Use this range** to copy the plan. **Back** discards the trial
   selection. The summary must identify a contiguous plan.
4. If staff change an address separately, treat the changed plan as manual.
   Opening the plan without changing it must keep the range check.

Show up to 40 nearby slots for orientation. The map is a window on the
area. The complete list of destinations determines the move. A long range
can extend past the map. A Site without slots can have a different
capacity for each terminal space. Apply SPM-18 without drawing fictitious slots.
Never infer a fit from an unknown limit.

#### Set each destination

[Try the per-item editor](../mockups/move-orders/placement.html#peritem).
In this example, two boxes already have destinations. Select **Choose** for
the third box. The source and the proposed destination must be distinguishable.
Keep unresolved rows visible and count completed items across pages.

![Two boxes have a destination. The worker must still choose a place for the other three.](assets/physical-move-orders/set-per-item-first.png)

![The slot picker identifies the box and prevents reuse of a slot in this plan.](assets/physical-move-orders/set-per-item-picker.png)

Use **Change** to replace one choice. A slot already in the plan must
identify its box and remain unavailable to another box. An occupied slot
and a proposed slot have different causes. The worker can change the
proposal. The worker cannot remove a physical occupant from this screen.
Enable **Use destinations** only when every unit has a destination. Check
capacity again at review. Where the Site permits shared terminal spaces,
two units can use one address within the applicable limits.

#### Map branches and allocate slots

[Try the branch editor](../mockups/move-orders/placement.html#branches).
The example uses Shelves. In the application, select a source level that
all units have. Use each distinct source at that level once. Do not require
the same level at the destination. When there is no common source level,
use the per-item editor.

![Shelf 1 in Room 1 maps to Shelf 3 in Room 2. Shelf 2 still needs a destination.](assets/physical-move-orders/map-branches-first.png)

Map the second source Shelf to Shelf 1 in Room 2. Select **Allocate slots
automatically**. Wathiq must keep the first three boxes in Shelf 3 and the
other two in Shelf 1. Check the addresses. Use **Change** for an exception
within that branch. Select **Use destinations** to accept the complete plan.

![The automatic allocation gives five boxes five different slots within the two selected Shelves.](assets/physical-move-orders/map-branches-automatic.png)

| Condition | Required result | Reason |
| --- | --- | --- |
| Some units have no rule or match two rules | Stop. Identify the incomplete mapping. | Each unit must have one destination branch. |
| All units are boxes and all mapped Sites use slots | Offer automatic allocation and manual selection. Keep valid explicit choices. | Staff can keep a particular box near the aisle. |
| One branch contains another, or two rules use the same branch | Allocate distinct slots across the entire order. Keep the narrower choice feasible. | Two independent allocations could use the same slot. |
| A worker changes a branch | Clear that branch’s old assignments. Keep the unaffected pairs and choices. | A previous address can now be outside the branch. |
| The destination is a terminal Room or Shelf, or a unit is loose | Use terminal destinations and the Site capacity rules. Do not allocate slots. | The Site has no slot for that unit. |
| A slot is held or cannot meet the security level of the contents | Exclude it. If no complete solution exists, keep the draft and report the conflict. | A free slot in a different branch is not a valid substitute. |

For example, a Room has two free slots. One is on Shelf A and one is on
Shelf B. One rule allows the whole Room. Another allows only Shelf A.
Give the second box the slot on A and the first box the slot on B.
If B becomes unavailable, neither box can obtain a hold for this order.
This rule prevents partial release even when a worker made a manual edit.

#### Screens in the application

The following screens use a disposable Site with five boxes in Bay BY03.
The target is BY04. The clickable examples above use two Rooms. Both
examples use the same rules. The application can change the search area
at any supported level. The example limits the choice to sample Shelves.

| Task | English | Arabic |
| --- | --- | --- |
| Choose a complete range | [English](assets/physical-move-orders/placement-range-en.png) | [Arabic](assets/physical-move-orders/placement-range-ar.png) |
| Inspect the per-item addresses | [English](assets/physical-move-orders/placement-items-en.png) | [Arabic](assets/physical-move-orders/placement-items-ar.png) |
| Change one slot | [English](assets/physical-move-orders/placement-slot-en.png) | [Arabic](assets/physical-move-orders/placement-slot-ar.png) |
| Map a Shelf | [English](assets/physical-move-orders/placement-map-en.png) | [Arabic](assets/physical-move-orders/placement-map-ar.png) |
| Check the automatic allocation | [English](assets/physical-move-orders/placement-allocated-en.png) | [Arabic](assets/physical-move-orders/placement-allocated-ar.png) |

### Review the mockups

Use the [three placement examples](#plan-the-destination-of-each-box)
for the destination step. The sample sizes and preset plans are review
controls. The live application uses the selected group.

Use the [approved workspace](../mockups/move-orders/workspace.html) for the
current order directory, controls and dialogs. Open [the source search](../mockups/move-orders/workspace.html#search)
to try the filters directly. Change the language and collapse the panel.
The toolbar for the examples is only for design review.

The [earlier directory](assets/physical-move-orders/orders.png) shows the previous
design. Use the revised workspace for the directory and its dialogs.

Open [the original local prototype](../mockups/move-orders/index.html) in a browser.
Use the example selector to compare the same task under different conditions.
This selector and the sample routes in the group form are review tools.
The examples use local data. Reload to reset them. You can change the
language, filter orders, review a plan and confirm sample work. The examples
do not reserve real resources, check live permissions or print production
documents. The first A4 page shows the proposed layout. Other pages illustrate
the order of work. The full filter set, scanning, history and handover rules
are requirements for review.

| Reference | Try this | Decision to inspect |
| --- | --- | --- |
| [M1 · Orders](../mockups/move-orders/index.html#orders) | Switch between My orders and All orders. Search for a worker and open a row. | One listing can serve many independent workers. |
| [M1a · Group form](../mockups/move-orders/index.html#setup) | Change the operation and the route. Review the effect on the two addresses. | Only the physical operations require an order. |
| [M2 · Conflicts](../mockups/move-orders/index.html#conflict) | Inspect the blocked rows and review a proposed replacement. | Show the current order and its conflicts, with no horizontal list of workers. |
| [M3 · Mixed shelf](../mockups/move-orders/index.html#mixed) | Compare what staff carry with the number of places required. | The same container must not be charged twice. |
| [M4 · Room](../mockups/move-orders/index.html#room) | Inspect the physical check before release. Compare [a second incoming move](../mockups/move-orders/index.html#waiting). | Unknown capacity and concurrent access need a separate rule. |
| [M5 · Work](../mockups/move-orders/index.html#work) | Resume a trip. Record placement for one unit. | Only verified progress changes locations. |
| [M6 · Print](../mockups/move-orders/index.html#picklist) | Compare the two routes for the same trip. | The worker can follow either route without losing the unit reference. |

[↑ Contents](#table-of-contents)

## 7. Paper and electronic work lists

### MO-10 · Group by the route that the worker walks

A box near the beginning of the source shelf can go near the end of the
destination shelf. One sort order cannot guide both walks. Use the configured
physical order at each level. Use a stable identifier to break ties. Do not
sort addresses as ordinary text or infer adjacency from similar codes.

| View | Grouping | What the worker checks |
| --- | --- | --- |
| Pickup | Trip, source Site, configured levels down to the actual source, then unit | Correct box or loose aggregation. Show its destination. |
| Placement | Same trip and same units, in destination order | Correct final address and unit. Show the source as a cross-check. |
| Shared room or shelf | Print the full address once per group. Repeat on a page break. | Check each unit. Omit artificial slot numbers. |
| Several trips | Keep each physical box intact. Use an explicit load size that fits the equipment. | Trip number, worker, order, revision and open work. Five per trip is an example only. |

Use an administrator-editable Word template with A4 output, Arabic first and
English second. Include the order, revision, trip, Site, issue time and zone,
worker, readable identifiers, approved barcodes, addresses, check marks,
discrepancy space and page numbers. Use both directions correctly. Keep
technical identifiers left to right. Show only authorized data. Omit restricted
titles and unnecessary personal information. Keep the same unit identifiers
in both sections. Printing, ticking paper and reprinting do not change records.

Show an Arabic-first route preview before issue. Use the same trip,
revision and order version for both routes. Page each route in its own order.
For a trip of ten, a box on the first pickup page can be on the second
placement page. The preview shows the route and check marks. The issued
PDF uses the active Word template and includes the barcodes. Closing the
preview must not create a print event, create labels or change the order.

![Bilingual preview with pickup and placement addresses.](assets/physical-move-orders/picklist-preview-ar.png)

Issue an executable list only for released work. Track issue and revision.
An issued sheet can be in use while the application still says **To pick**.
Protect the outstanding units until a worker has reconciled the sheet. Reject
a stale revision and show which work needs a new sheet. Keep old history.

[Open the sample A4 list](../mockups/move-orders/index.html#picklist).
The example below uses slots. The other examples show how the same confirmed
units appear when the final address is a room or shelf.

![Arabic-first A4 example with matching box numbers in different pickup and placement orders.](assets/physical-move-orders/a4-trip.png)

[↑ Contents](#table-of-contents)

## 8. Technical considerations

**MO-04, MO-07.** Read the source paths for the selected units together.
Match stable space IDs. A path label is for display. For a mapped plan,
resolve one rule per unit. Validate the exact destination against that
rule during review and release. When staff reopen a saved plan, keep
the exact addresses even if the plan contains only one branch pair.
A preview cannot change either location, reserve a slot or start a trip.

The allocation must use active destinations, Site access, box policy,
content security, existing claims and move holds. Use a complete match of
boxes to slots. Where several slots qualify, prefer the lowest sufficient
security level and then use physical order with stable IDs for ties.
Keep a manual choice fixed. Do not move a box to an unrelated branch
when a destination becomes unavailable.

Start with the [order service](../backend/services/api/physical_moves.py),
[work screens](../frontend/webui/physical_moves.py) and [functional tests](../backend/services/api/tests/test_physical_moves.py).
Use the following modules for the existing rules.
Trace the command from the WebUI through the service and database before
changing its behavior. Keep the rule IDs below in the implementation record
and test evidence. Update this map if a file moves.

| Rules | Existing reference | What the implementer must protect |
| --- | --- | --- |
| MO-01 | [Order directory](../frontend/webui/physical_move_views.py), [physical spaces](../frontend/webui/physical_space_browser.py), [Boxes](../frontend/webui/physical_box_directory.py) | Navigation state, access and bounded lists. |
| MO-02 to MO-05 | [Group form](../frontend/webui/physical_bulk_form.py), [plan](../frontend/webui/physical_bulk_plan.py), [review](../frontend/webui/physical_bulk_review.py) | The approved group and exact mapping. Preserve the assignment-only path. |
| MO-06 to MO-09 | [Storage rules](physical-records-and-space-management.md), [schema](../database/schema.sql) | All paths that consume space or change the controlled items must agree. UI checks alone cannot prevent races. |
| MO-10 to MO-12 | [Operating guide](../docs/physical-space-operations.md), [release checks](../docs/physical-space-release.md), [WebUI performance](../docs/webui-performance.md) | Print revision, worker identity, restart, access and transaction boundaries. |

[↑ Contents](#table-of-contents)

## 9. Access, history and operational safeguards

### MO-11 · Use the existing controls

| Action | Required check | Result if the check fails |
| --- | --- | --- |
| Find, open or print an order | Apply current Site, clearance and resource access. Limit each result and link to the authorized scope. | Do not disclose restricted order membership, worker names or hidden counts. |
| Plan, release or confirm a movement | Keep the existing global and Site grants, including `aggregation.location.change`, and applicable ACL checks on all affected resources. Check both Sites for a cross-Site move. | Reject the affected command. Do not skip hidden members to make a move possible. |
| Scan a badge | Match the signed-in active worker. Apply normal action permissions. | Reject a mismatch. A badge grants no privilege. |
| Change a destination, cancel work or reconcile a discrepancy | Recheck authority, revision and affected resources. Require a specific explanation when the facts do not explain the intervention. | Leave work protected. Do not invent a supervisor override. |

Record actor, verified worker when applicable, order, revision, trip, units,
source and destination IDs and addresses at the event time, before and after
state, time, hold changes and exceptions. Keep a common correlation ID for
the command. Do not record badge secrets. Routine pickup, placement and
printing need no free-text reason. Follow the [date and timezone contract](internationalization-and-user-preferences.md#10-date-time-and-timezone-contract)
and [reason guidance](../docs/webui-design-language.md#85-when-to-require-a-reason).

[↑ Contents](#table-of-contents)

### MO-12 · Keep a long move safe to resume

Use durable holds. Do not keep a database connection, transaction or session
lock open for a shift. Protect the same resources in a consistent order in
all write paths. Keep one authoritative calculation for availability, review
and confirmation. Check a proposal again even if the screen still looks current.

Page data in the service. Check affected sets together. Do not issue one
lookup per row, member, slot or worker. Keep presentation counts separate
from protected capacity calculations. A summary must refer to the same
reviewed set as the detail pages. Never recompute a route just because the
worker selected another page.

[↑ Contents](#table-of-contents)

## 10. Approved decisions

The product owner approved the revised directory, subordinate dialogs and
filter panels on 31 December. Keep the existing space search SQL. No
operating decision is pending.

The owner approved the six choices and the mockups. The operating rules below
also apply when a mockup omits a control or uses a different example.

| Decision | Approved option | Alternative and effect |
| --- | --- | --- |
| A · Scope | Use orders for physical group moves. Keep assignment-only confirmation. Rename **Move now** to **Move only**. | Keep the old label. It can imply that planning moves the items immediately. |
| B · Workers | One responsible worker per order. Use separate orders for independent teams. Require an explicit handover. | Several simultaneous workers on one order need ownership and handover rules per trip. |
| C · Release | Hold the complete order or nothing. Confirm physical work in verified groups. | Partial release can strand a group or invalidate relative placement. |
| D · Unknown capacity | Check physical fit. Allow one incoming order per terminal space at a time. One order can use several terminal spaces. | Parallel arrivals are faster but can depend on the same unrecorded free space. |
| E · Idle orders | Flag idle work after the configured interval. The default is 48 hours. Keep all holds. Permit closure of an unstarted release only after an explicit check. | A fixed timeout on all orders can free a destination while a worker is travelling. |
| F · Work lists | Use one Arabic-first bilingual template with pickup and placement sections per trip. Let staff set a safe trip size. | Separate sheets can be useful for different teams but need stronger handover controls. |

[↑ Contents](#table-of-contents)

On 31 December 2026 the product owner approved the three
[placement dialogs](#plan-the-destination-of-each-box) and automatic slot
allocation inside each mapped branch. This decision preserves A to F.

### Authority, idle review and issued paper

| Decision | Who can act | Required safeguards |
| --- | --- | --- |
| Confirm pickup or placement | The responsible worker | Verify the selected units, their locations and the current revision. A manager must first take over the order to confirm physical work. |
| Reconcile a discrepancy, account for sheets or hand over work | The responsible worker **or** an authorized Site manager | Both need the existing access to the items and each affected Site. Check `spaces.administer` at each Site for the manager. Check the replacement worker's access. Record the actor separately from the responsible worker. |
| Review idle work | Show **Review due** after the configured number of elapsed hours without recorded activity on a released, active or paused order. | Use the last recorded activity instant. Opening a screen does not reset the interval. The flag cannot change location, expire the order or free a hold. |
| Withdraw an unstarted release | Require a physical check that no work began and no sheet is in use. | Keep holds if there is uncertainty. Reconcile all issued copies first. Do not expire a paused, partly completed or disputed order. |

In **Settings → Physical space management**, set **Move order review interval
(hours)**. The application setting `MOVE_REVIEW_HOURS` applies to all Sites.
The default is **48 hours**. Use a positive whole number. Include weekends
and holidays. Compare elapsed time with the current setting on each read.
At the exact threshold, show the flag. Changing the interval does not write
an order event. For example, an order idle for 36 hours needs review if
the administrator changes the interval from 48 to 24 hours.

**Example.** With the default interval, Omar has two boxes on a trolley when he leaves work on Thursday.
At the same time on Saturday, the order needs review. It still protects both
boxes and their destinations. If Omar is absent, a manager with access at
both Sites can account for the paper copies and transfer the work to Rana.
Record the handover, pause work and increase the revision. Rana must check
the boxes before she resumes. Omar's earlier confirmations keep his name.
A manager who has access only at the source cannot take this action.

Record each trip for which a sheet was issued. Before a handover, replacement
or cancellation, collect or invalidate **every** copy, including reprints.
Require an explicit acknowledgement. If a copy is missing, keep the
protection until staff account for it. Never use a print event as proof of pickup.

[↑ Contents](#table-of-contents)

## 11. Acceptance checks

See the [initial checks](../docs/verification/physical-move-orders-2026-12-30.md)
the [revision 1.1 checks](../docs/verification/physical-move-ui-2026-12-31.md)
and the [placement checks](../docs/verification/physical-placement-2026-12-31.md).
They identify the tests that ran and the work that remains.
Use independent sessions and a disposable database for concurrency checks.
Do not use the mockup as evidence of database behavior.

| Test | Rules | Scenario and expected result |
| --- | --- | --- |
| T01 | MO-01, 11 | Use one, two, twelve and fifty workers with many orders. Page, filter, sort, return to a row and change access. Verify no duplicate, missing or unauthorized rows or counts. |
| T01a | MO-01, 04 | Open **New move order**. Expand both secondary fields, retain a security filter while collapsed, clear it and page a submitted search. Verify that a Site alone cannot start a search. Check both languages. |
| T02 | MO-02, 08 | Run each operation with one, two, twenty and one hundred units. Verify the exact current and assigned values at every stage. A change of home alone must not create an order or a pickup. |
| T03 | MO-03, 04 | Exercise each configured terminal type including Site alone, skipped levels, incomplete branches and all three box policies. Reject a slot Site that does not use boxes. |
| T04 | MO-04 | Test Room to Room, Bay to Bay, Row to Row, Shelf to Shelf, Row to Shelves and different Site templates. Verify correct method, missing paths, no automatic fallback and exact addresses. |
| T04a | MO-04, 05, 11 | Compare a single box with five boxes. Change ranges. Inspect the map, codes and full addresses. Verify paging, restricted slots, a complete fit and no fit. |
| T04b | MO-04, 08 | Select exact slots. Prevent duplicates, keep changes across pages and discard unaccepted edits. Verify the complete review in English and Arabic. |
| T04c | MO-04, 07, 12 | Map one or more branches. Verify automatic and explicit choices, overlapping areas, capacity shortage, denied access and a competing hold. Check exact destinations after review. |
| T05 | MO-05, 06 | Test all loose, all boxed, mixed, empty box, absent assigned member, inherited child, explicit child and repeated selection. Verify workload and distinct capacity separately. |
| T06 | MO-06 | With the 40-place example, verify seven free, exact fit, shortage by one, retained home and cancellation. Repeat with two simultaneous orders that fit together. |
| T07 | MO-06, 07 | With no limit, block automatic fit, prevent simultaneous inbound holds for one room and permit a different room. Verify an existing home, a protected return and a new arrival after the physical check. |
| T08 | MO-07 | Race three independent orders as shown in the illustration. Also race several orders for the same box at different destinations. The loser retains no partial claim. Retry the winner. |
| T09 | MO-07, 12 | Race release against manual placement, assignment, packing, inventory restrictions, scanning, loan activity, hierarchy changes and capacity reduction. Verify no oversubscription or silent remapping. |
| T10 | MO-08, 09 | Pause at 8 placed, 2 in transit and 10 pending. Restart the service. Resume, replace a blocked destination and retry after lost replies. Preserve each confirmed event once. |
| T10a | MO-08 to MO-10 | Check eligible page selection, the issue link and the read-only A4 preview. Close the preview and confirm that no copy was issued. Check distinct pickup and placement addresses. |
| T11 | MO-09, 10 | Test an unstarted plan, issued paper, partial work, overdue review, handover and cancellation. Verify no premature release and rejection of obsolete instructions. |
| T12 | MO-10, 11 | Check both languages, correct left-to-right codes, short and long addresses, page breaks, barcode resolution, badge mismatch, print restrictions and a non-UTC date boundary. |
| T13 | MO-11 | Test permitted, view-only, revoked, wrong Site, restricted contents and cross-Site authority through the API. Confirm no hidden order or member data escapes. |
| T14 | MO-12 | Review generated plans and locking under representative and stress loads. Verify bounded pages, server filtering, complete results, independent SQL review and the required project performance gates. |

[↑ Contents](#table-of-contents)

## 12. Revision history

| Revision | Date | Change |
| --- | --- | --- |
| 1.2 | 31 December 2026 | Approved range, per-item and branch screens. Add automatic slot allocation inside each mapped branch and checks T04a to T04c. |
| 1.1 | 31 December 2026 | Approved directory, filters, illustrations, work and issue dialogs, and bilingual route preview. Preserve the storage search and the operating decisions. |
| 1.0 | 30 December 2026 | Approved physical work, capacity protection, handover, review interval and paper controls. |

[↑ Contents](#table-of-contents)
