# Group movement review by box, 30 December 2026

This record covers [SPM-05 and SPM-13, revision 1.63](../../specs/physical-records-and-space-management.md#review-by-box).
The change applies to **Assign or move a group**. It uses the existing
movement preview and confirmation. It does not change placement,
permissions, SQL or the database schema.

## Functional checks

| Case | Evidence |
| --- | --- |
| Separate current and assigned locations | [Plan tests](../../frontend/webui/tests/test_bulk_movement_plan.py) use different current and assigned boxes, loose aggregations, an exchange and an old reservation. Check each affected aggregation once. |
| Different destinations | The plan tests include two Shelves with the same Slot code, a shared destination, different units of capacity, a missing space and unknown counts. |
| Both placement methods | [Interaction tests](../../frontend/webui/interaction/tests/test_bulk_review.py) use one fixed response for each case. They check 1, 2, 10 and 20 boxes with four aggregations per box in English and Arabic. The tests cover all three operations. |
| One decision | Check that the group button is unavailable in details. Check that **Move and reassign** requires physical confirmation. Check the original proposal and review token after paging. Retry with the same key after a simulated failure. |
| Full workflow | The [browser cases](../../tools/webui_browser_area_matrix.py) use the actual WebUI and API. In each language, move 20 boxes between Shelves with equal names. The first box contains one aggregation with a record. Check all four pages and the 40 affected Slots. Check that the footer remains accessible at a width of 390 pixels. |
| Verification after confirmation | Check one preview and one confirmation for the 20 boxes. Read each box again through the API. Check that all 20 current locations changed, all 20 assigned locations stayed the same and the aggregation stayed in its box. |
| Navigation | The [Bay cases](../../tools/webui_browser_area.py) check the exact Slot for each method. Go back to the form and review the same placement method again. |

Use the [browser procedure](../physical-space-release.md#group-placement-in-an-area).
Run the following checks separately from the browser run.

```sh
PYTHONPATH=. frontend/webui/.venv/bin/python -m pytest -q \
  frontend/webui/tests/test_bulk_space_views.py \
  frontend/webui/tests/test_bulk_movement_plan.py frontend/webui/tests/test_api_client.py
PYTHONPATH=. frontend/webui/.venv/bin/python -m pytest -q --asyncio-mode=auto \
  frontend/webui/interaction/tests/test_bulk_review.py \
  frontend/webui/interaction/tests/test_physical_space_editors.py
PYTHONPATH=. backend/services/api/.venv/bin/python -m pytest -q \
  tools/tests/test_arabic_terminology_context.py tools/tests/test_arabic_record_grammar.py
```

## Automated results

All 292 checks in the three commands passed. The counts were 145 unit
and client checks, 111 interaction checks and 36 terminology and grammar
checks. The 111 checks include 18 for group review. An earlier test
expected one combined holdings response. The corrected fixture checks
both five-item page requests and the displayed box and aggregation.
The collapse test checks the panel visibility and the accessible state.
The hidden panel retains its child controls.

## Browser results

Chrome 159.0.8154.113 passed all 53 checks. The run included sign-in
and 26 checks in each language. It covered both methods from Site to
Shelf, different levels, exact and manual placement, and a Site with
terminal Shelves. The run included 54 previews and 50 confirmations.
The four extra previews were the **Back** checks. There were no HTTP
errors.

The placement cases checked 92 saved box entries. The two large groups
added 40 box checks. The separate Bay cases checked four more saved
positions. The large groups each used one preview and one confirmation.
The browser fixture used one packed aggregation per large group. The
interaction tests used 80 aggregations for the group of 20 boxes.

The first runs exposed a count with direction marks, an outdated
expansion state for screen readers and a test Site on the second page.
The test now compares the visible count and uses the Site page controls.
The expansion button now updates its accessible state. Two Shelves
with the same name now show their full paths in the summary.

The final local evidence is in `.runtime/box-review/chrome4/`. See
`browser-results.json`, the screenshots, `requests.jsonl` and
`lifecycle.json`. Each browser run used its own disposable database
on a private PostgreSQL server. The runner removed all four databases
and stopped the private servers.

## Catalogue

The English catalogue and the Arabic file each contain 5,767 active
keys in the same order. The comparison with the previous commit found
18 additions and no changes to the 5,749 existing entries in either file.
The checks covered placeholders, terminology, blank text, provenance and
the catalogue, specification and terminology hashes.

The English definitions on `demo6` already matched the files at the
time of synchronization. The missing-only seed stored 18 new Arabic
drafts. It preserved the 5,749 existing translations. The drafts need
human review before publication. No test suite used `demo6`.

The user excluded performance tests from this run. This record makes
no performance claim.
