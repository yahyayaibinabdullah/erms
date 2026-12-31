# Physical move orders and bulk reassignment, 30 December 2026

This record covers [move orders, revision 1.0](../../specs/physical-move-orders.md)
and [physical space management, revision 1.64](../../specs/physical-records-and-space-management.md).
The [operating guide](../physical-space-operations.md#work-with-a-move-order)
describes how to release an order, print the trips and confirm the work.

**Functional acceptance passed for T01 through T13.** We used PDF files
and label data for the software checks. The owner deferred the physical
printer and scanner checks and the performance benchmarks in T14.
This record does not certify those checks or give final release approval.

For the later directory, search and performance checks, see the
[31 December report](physical-move-ui-2026-12-31.md).

## How to read the results

A move that changes the home has three separate events. **Release** protects
the box and its destination. **Pickup** removes the box from its source
and records transit. **Placement** records the new location and home.
The checks read the stored state after the commands. A successful dialog
alone cannot show that the box stayed at the source until pickup.

The table includes earlier functional runs for revision 1.64. Use the
acceptance suite and the focused browser run to check the changes below.

| Functional run | Result | What we checked |
| --- | --- | --- |
| Earlier Chrome 159, `physical-area` | 53 passed, 27 in English and 26 in Arabic | Full placement sequence, 20 boxes with a packed member in each language, four trips, exact addresses, source and destination controls. The trace contains 50 successful releases, 112 actions and 230 move reads. |
| Chrome 159, `physical-orders` | 7 passed, 4 in English and 3 in Arabic | Sign in once. In each language, try both placement methods, recover from a competing hold, search by box number, open the history and return to the same results. |
| [Acceptance](../../backend/services/api/tests/test_move_acceptance.py), move and area API tests | 47 passed | The run included 30 new cases, 8 order cases and 9 placement cases. |
| Focused API repeat | 11 passed | Revoke access at each directory size. Use separate workers with access to different loads on the shared shelf. Repeat the competing order and update checks. |
| Earlier API, placement and group operations | 66 passed | Placement, area mapping, group confirmation, selectors and move orders. |
| Earlier API, settings and moves | 42 passed | Settings and initial move cases. |
| Earlier API, authorization inventory and moves | 21 passed | Route declarations and move operations. |
| Earlier [move API tests](../../backend/services/api/tests/test_physical_moves.py) | 8 passed | Release, pickup, placement, retry, paper, idle review, inherited capacity, authority, competing workers and recovery. |
| Earlier NiceGUI interaction | 151 passed | Bulk review, work controls, settings and space editors in English and Arabic. |
| [Review](../../frontend/webui/interaction/tests/test_bulk_review.py) and [work controls](../../frontend/webui/interaction/tests/test_move_orders.py) | 26 passed | Both languages show only the affected box in a conflict. Local date filters include the entire day when clocks change. |
| Earlier client and review model | 145 passed | Client requests, space views and movement plans. |
| Earlier configuration and language tests | 53 passed | Configuration ownership, Arabic grammar and terminology. |

The suites overlap. The focused repeat checks the final changes to the tests.
Do not add the counts. The API reported two upstream
test client deprecation warnings. The Chrome runs and the API suites each
used a new disposable database. The runners removed their databases. The
private browser servers stopped. No test suite used `demo6`. The shelf correction needs no new migration
or catalogue entries.

The focused Chrome run recorded 24 successful move reads and 16 successful
move commands. The only error responses were the two planned HTTP 409
conflicts, one in each language. Both screens showed the box, the full slot
address and the blocking order number. The identifiers read left to right
in both languages. The box stayed at the source. After the other order
released the slot, the worker reviewed the same method and completed
pickup and placement. Chrome reported no script errors.

## Evidence by requirement

Use the [acceptance cases](../../specs/physical-move-orders.md#11-acceptance-checks)
to repeat these checks. The [order API](../../backend/services/api/physical_moves.py),
[WebUI](../../frontend/webui/physical_moves.py) and
[database controls](../../database/migrations/171_physical_move_orders.sql)
implement the order lifecycle. The [group service](../../backend/services/api/physical_bulk.py)
checks the proposed locations before release.

The [acceptance tests](../../backend/services/api/tests/test_move_acceptance.py)
use the authenticated API. Compare them with the
[order tests](../../backend/services/api/tests/test_physical_moves.py),
[placement tests](../../backend/services/api/tests/test_physical_area.py) and
[browser steps](../../tools/webui_browser_area.py). The test IDs below match
section 11 of the specification.

| Case and rules | Scenario | Verified behaviour and limits |
| --- | --- | --- |
| T01 · MO-01, 11 | Grow the directory from 1 to 2, 12 and 50 workers. At the last step it has 104 orders. | The worker sort and filters agree with the saved receipts on every five-row page. A worker who loses access cannot get another page, a count or the old detail. Chrome opens an order and returns to the same search. |
| T02 · MO-02, 08 | Move, change the home, then move and change the home for 1, 2, 20 and 100 boxes. | Stored current and assigned addresses match at review, release, pickup and placement. A change of home alone creates no order. |
| T03 · MO-03, 04 | Use each of the eight terminal levels from Site to Slot with each box policy. Include a Site with no lower levels and one with an incomplete branch. | The 23 valid configurations enforce the policy for boxes and loose units. A Site with Slots cannot exclude boxes. The incomplete branch cannot be published or selected. |
| T04 · MO-04 | Use the [area matrix](../../tools/webui_browser_area_matrix.py), missing and ambiguous paths and two Sites with different templates. | A Row cannot silently map to a Shelf. The worker must select another method. The final Slot address and the stored locations match the review. |
| T05 · MO-05, 06 | Combine loose units, a packed box, an empty box, an absent member, a repeated selection and children with inherited or separate locations. | Four physical units can need seven places. A repeated selection adds no work. An absent member keeps its current location. A fully inherited child adds no separate claim. |
| T06 · MO-06 | Start with 28 present, 26 assigned, 24 in both groups and 3 held. The limit is 40. | Seven places remain. With six free, an order for seven stays in draft and holds none. Orders for four and three can release together. Placement keeps the original home. Cancellation restores unused places. |
| T07 · MO-06, 07 | Use two rooms with no limit. Try a protected loan return and change the contents after a fit check. | Only one incoming order can hold a room. The second room stays usable. An arrival requires a new check. A loan keeps its home until staff can reshelve it. |
| T08 · MO-07 | Three workers compete for six slots. Two orders overlap on one slot. Repeat with one box and three destinations. | The independent order and one overlapping order succeed. For the same box, only one succeeds. The other orders have no holds. Repeated requests return the original receipts. |
| T09 · MO-07, 12 | Race release against placement, assignment, packing, an inventory correction, scan confirmation, dispatch, renaming a Slot and reducing the limit. | One incompatible operation succeeds. Check the resulting holds, capacity, custody and addresses. No unit silently changes destination. |
| T10 · MO-08, 09 | Start a new API process with 8 placed, 2 in transit and 10 pending. Test a blocked replacement and a failure inside the placement transaction. | The new process recovers 12 holds and the correct 20 addresses. Failed placement rolls back. A retry records one placement event. |
| T11 · MO-09, 10 | Issue two trips and a duplicate sheet. Report a missing copy. Pause during PDF creation. Test partial work, handover, expiry and overdue review. | A missing copy keeps the holds. A stale print cannot issue a sheet. Only verified unstarted work can expire. Cancellation preserves completed placements. |
| T12 · MO-10, 11 | Render a bilingual A4 trip with 31 units. Use short and long routes in opposite orders. Check the date across New Year in Dubai. Test local days of 23 and 25 hours in English and Arabic. | Check page size, headings, numbering, addresses and both sequences. Decode all 31 barcode values in software. Reject exchanged labels, duplicate or missing units and another worker’s badge. The time filter includes its start and excludes its end. |
| T13 · MO-11 | Use a viewer, a manager on one Site, a manager on both Sites and a worker who loses access in transit. Restrict a packed member. | Unauthorized lists, details, print and actions reveal no hidden work. Restoring access lets the worker finish. A manager cannot pick for the worker. |
| T14 · MO-12 | Independent review of SQL, query plans and locks. | The performance benchmarks remain deferred. |

### Shared shelf correction

The first run of T06 exposed a false conflict. The first hold changed the
free count in the second worker’s review, even when both orders fit.
For a non-slot destination with a known limit, exclude only the available
count from the review token. Check capacity again under lock at release.
Keep the original units and destinations. The shortage case must still fail
without taking a partial hold. Keep the exclusive checks for Slots and
destinations with no limit.

## Operating decisions

In **Settings → Physical space management**, the **Move order review interval
(hours)** is a positive whole number. The default is 48 elapsed hours.
The test rejected zero and checked the exact threshold. With a 24-hour
setting, the order was clear at 12 hours and due at 36 hours. Its hold
remained in force. Completed work had no review flag.

The responsible worker or an authorized manager at each affected Site can
reconcile a discrepancy or transfer work. Both need access to the affected
items. The receiving worker must have access before the transfer. A handover
paused work and changed the revision. Old instructions failed on retry.

## Independent database review

The reviewer upgraded a populated copy from 170 to 171. The locations and
versions of 600 sample aggregations stayed the same. The canonical schema
check passed. The SHA-256 of migration 171 was
`cfc1ea7be5ff09e94f0555da7213e8e1e7cbdcd9b7cdd12cec7c7394da1747e1`.

The independent reviewer also checked the three SQL statements in the
new acceptance tests and their execution plans. The review found no
correctness issues or temporary disk writes. The shared shelf correction
changes which values enter the review token. It does not change the SQL.

The capacity fixture had 101 Shelves with 200 places each, 600 holds
and 20 overlapping claims. It had 19,600 available places. Plan inspection
on a Site with 78,524 children showed one ordered scan for the broad selector.
The capacity check used indexed lookups. The reviewer found no repeated
scan of the entire holds table per space.

For conflict reporting, three users could see 98, 97 and zero conflicts in
a 100-row review. Visibility agreed with the order directory. Duplicate
collisions did not produce duplicate rows. Plan inspection showed no
temporary I/O. The supplied review rows only help identify affected items
after a failed release. Stale rows can identify an earlier choice. Obtain a
fresh review before another release. The server checks the complete plan
again and never authorizes placement from the supplied rows.

## Earlier local upgrade and catalogue

Applied migration 171 to `demo6`. Verified `MOVE_REVIEW_HOURS = 48`.
Restarted the recorded stack. The catalogue added 98 unpublished Arabic
drafts and protected 5,766 existing translations. A second synchronization
protected all 5,864 entries and wrote no new drafts. Both runs reported
zero failures. Review the drafts before publication.

The catalogue check, all 37 approved terminology mappings across 1,203
contextual uses, configuration ownership and template alignment passed.
The policy inventory was regenerated. The [trip sheet](../../templates/physical-moves/README.md)
uses the editable Microsoft Word template. It prints Arabic first.

## Repeat the functional checks

Run the commands from the project root. Use the disposable runner for every
API test. Never point a test process at the local application database.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py \
  backend/services/api/tests/test_move_acceptance.py \
  backend/services/api/tests/test_physical_moves.py \
  backend/services/api/tests/test_physical_area.py
PYTHONPATH=. frontend/webui/.venv/bin/python -m pytest -q --asyncio-mode=auto \
  frontend/webui/interaction/tests/test_bulk_review.py \
  frontend/webui/interaction/tests/test_move_orders.py
```

Use the [browser procedure](../physical-space-release.md#group-placement-in-an-area)
with `physical-area` and then `physical-orders`. Use a new output directory
and private server for each run. Keep the browser report, screenshots,
request log and database removal receipt together.
