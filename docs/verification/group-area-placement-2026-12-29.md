# Group placement in an area, 29 December 2026

This record covers [SPM-05, revision 1.62](../../specs/physical-records-and-space-management.md#group-placement-in-an-area).

## Defect and coverage

The main group selector required a final storage location. A worker could
open a Bay but could not select it while its Rows were visible. The previous
browser test opened a Room and selected a final Shelf. The recommendation
test used a separate command. Neither test selected the open branch.

| Check | Result |
| --- | --- |
| [API and database](../../backend/services/api/tests/test_physical_area.py) | Both methods resolved exact locations below a Site, Building, Floor, Room, Bay, Row and Shelf. The cases include different codes and orders, terminal Shelves, Slots, missing and duplicate positions, reserved gaps, unknown limits and a group that needs a second arrangement. |
| Access and confirmation | The checks cover loss of access, incompatible choices, retry, two competing workers, a changed proposal and rollback. A failed proposal left the original group in place. |
| [WebUI](../../frontend/webui/tests/test_bulk_space_views.py) | The draft uses one method at a time. An exact destination clears the area choice. Individual items and different levels use available placement. |
| [Chrome](../../tools/webui_browser_area.py) | In English and Arabic, the worker selected Bay 2 with the Rows visible. Relative placement moved the box from Bay 1, Slot 3 to Bay 2, Slot 3. Search then selected Bay 1. Available placement moved the box back to Slot 1. The check read the saved box after each confirmation. Its assigned location stayed at Bay 1, Slot 3. |

The browser check also used **Back**, verified the saved choice and
reviewed the proposed address again. One early run showed two requests
for one search. A late dialog opening event could repeat a submitted
search. The initial load now runs only if the user has not started
another load. The final trace contains one search for each language.

An intermediate run loaded two different revisions of the API modules
while the code changed. The preview returned HTTP 500. A clean start
with the final files passed all four confirmations. The final browser
trace contained no HTTP errors.

## Initial functional checks

- All 94 API, database and catalogue cases passed. The suites covered
  area placement, bulk commands, bulk selectors, placement and localization.
- After the final SQL projection and metadata changes, all 18 selected
  cases passed again. These include nine area cases, six selector cases
  and three Arabic catalogue checks. The API tests reported two
  dependency deprecation warnings.
- All 91 WebUI cases in `test_bulk_space_views.py` and `test_api_client.py`
  passed. The browser check used the fixed fixture, Chrome and the
  `physical-area` scope of `tools/run_webui_integration.py`.
- The test runners removed each disposable database, including those
  from interrupted or failed checks. No test database remained.

## Browser regression cases for SPM-05

Chrome 159.0.8154.113 passed all 22 new cases in each language.
The 44 moves included seven relative, eleven available, one manual and
three exact placements per language. The test verified 92 saved box
records across these moves. It used a separate set of Sites for each
language. The local results are in `.runtime/area/matrix1/browser-results.json`.

The original Bay cases also passed. They added four confirmations and
tested **Back** before a second review. The complete run recorded
48 confirmations, 52 previews and no HTTP or browser errors. The runner
removed the disposable database. All 136 WebUI checks in the two test
files listed above passed after the addition of 45 regression cases.

The [expanded suite](../../tools/webui_browser_area_matrix.py) uses the
same `physical-area` command as the original Bay test. See the
[release procedure](../physical-space-release.md#group-placement-in-an-area).
Each case uses **Move now** in the WebUI. The test creates the initial
locations through the API. After confirmation it reads each saved box
through the API and compares the current and assigned locations with
the expected IDs. This includes boxes outside the selected branch.

| Source and destination | Required result |
| --- | --- |
| Site to Site, Building to Building, Floor to Floor, Room to Room, Bay to Bay, Row to Row, Shelf to Shelf | Select the open area in Browse. Verify that both methods are available and review needs a choice. Preserve the positions on the first move. Search for the destination on the return move and use available positions. |
| Room to Bay, Bay to Row, Row to Shelf, Shelf to Room | Use available placement. The form must omit the relative choice. Verify the proposed final Slots. |
| Row to multiple Shelves | Two home reservations leave one free Slot on each Shelf. Verify that available placement uses both Shelves. In a separate move, choose one Slot on each Shelf with **Set per item**. |
| Slot to Slot | Select the exact Slot. No area method is necessary. |
| Shelf to Shelf and Row to Shelf on a Site without Slots | Use the selected Shelf as the exact destination. No area method is necessary. |

The form tests also cover all 42 ordered pairs of different area levels.
They check that each draft sends the available method without additional
branch or item mappings. The browser cases with different levels use
the four pairs in the table.

## SQL review

The [group selector](../../backend/services/api/physical_bulk_options.py)
and the [area planner](../../backend/services/api/physical_area.py) share
the checks for claims and free capacity. The generated search SQL
(`_TREE`, 15,364 characters) matched commit `46ad65b4` exactly. The
`search_spaces` handler was unchanged. The selector still returns at most
five search results per page.

The command that finds the contents of a selected source now reads
claims as a set. The API calculates the exact area placements at review
and checks them again at confirmation. It does not run the allocator
when the user types or submits search criteria.

An independent SQL review found an extra join and a case where the first
arrangement failed despite sufficient space. The revised query removes
the join. The allocator can try another arrangement. The reviewer checked
the revisions, including the final column lists.

During SQL review, the test Site contained 78,524 spaces below the Site.
The relative plan used 15 indexed sibling checks on each side. The
available plan for the full Site checked 76,800 Slots in one capacity
pass. This case still required 153,600 indexed box lookups and wrote
8,566 temporary blocks before the final reduction in row width. These
observations apply to the allocation plan only. The user excluded the
performance benchmarks. There is no new latency or throughput result.

## Catalogue and deployment

The two catalogues have 5,749 active keys in the same order. The 5,739
previous entries match the previous files. The ten additions use the
`spaces.ui.bulk_` prefix with these suffixes.

- `area_browse`, `area_conflict`, `available`, `hint_available`, `hint_relative`
- `hint_strategy`, `no_plan`, `plan_timeout`, `position_conflict`, `relative`

The first seed marked the ten new drafts as imported. The correction
changed only the origin and generation metadata of these untouched drafts.
The second synchronization stored zero translations. The ten Arabic
drafts on `demo6` need review before publication. No translation export
was promoted. The migration record included all required versions
through 170. This change needs no schema update.

The managed local stack restarted. The live API schema lists `relative`
and `available` under `Placement.strategy`. All test fixtures used
disposable databases on private PostgreSQL servers.
