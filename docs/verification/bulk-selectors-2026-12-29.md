# Group assignment selectors, 29 December 2026

## Scope

This record covers SPM-05 in
[revision 1.60](../../specs/physical-records-and-space-management.md).
See the [implementation record](../physical-space-implementation.md#revision-160)
and the [operator instructions](../physical-space-operations.md#assign-or-move-a-group).

## Browser verification after the checkpoint

**All 18 checks passed.** The runner checked sign-in, the change to Arabic
and eight placement operations in each language. These included movement
review, confirmation of the exact destination and inspection of a
replacement box and its contents.

The check used Chrome 159.0.8154.113 and the `fixed-v1` data set. The
desktop view was 1,440 × 1,000 pixels. The narrow view was 375 × 812 pixels.
The test used English from left to right and Arabic from right to left.

| Check | Result in both languages |
| --- | --- |
| Space search | With only a Site selected, **Search** was disabled and the list was empty. Selecting a security level enabled **Search**. The list stayed empty until submission. |
| Paging | The desktop search used `SH` and security level 1. After an edit, page two still used `SH` and level 1 with offset 5. Submission of `no-such-space` used offset 0 and returned no results. Clearing the filters made no space search request. |
| Layout | The search fields stayed in place when the results scrolled. The complete **Security level** and **Site** labels were visible at both widths. The caption about occupied and reserved spaces used the selected language. |
| Individual items | The box search opened without results. The test selected a box by number. Its selection remained when the test opened **Aggregations** and browsed classifications. |
| Classification | The first page showed four schemes with illustrations. The test opened scheme `T01`, classification `B01` and terminal classification `C01` in sequence. Only then did the selector request aggregations for that classification. |
| Destination | The test opened a room and selected a shelf with the keyboard. **Use this space** applied the destination to the draft. A change of operation disabled review. |

The request log showed eight space searches and eight item page requests
across the two languages and widths. All 16 returned HTTP 200. Each had a
search criterion or a classification and a page limit of five.

### Corrections and repeat check

All 18 browser checks passed again after both corrections. The 16 focused
WebUI tests passed. These include two new cases for the Site field, one in
each language. The catalogue and Arabic terminology checks also passed.

| Check | Before the change | After the change |
| --- | --- | --- |
| Box number in the summary | At 375 pixels, the last digit of `BX000003` moved to a second line in English. | The full code stayed on one line at both widths in both languages. Chrome checked the position of the text and the edges of the label. |
| Lookups of the selected Site | The selector requested the Site by ID 15 times per language when it rebuilt controls. | There were no requests for a known Site code. The four security level requests were unchanged. |

The [Site field test](../../frontend/webui/tests/test_bulk_space_views.py)
also checked that a different ID or a missing code caused a lookup.
Entering a query still requested a page of Sites. The [browser test](../../tools/webui_browser_spaces.py)
checked the request log after each visit to the group form.

### Evidence and cleanup

The local evidence is in `.runtime/bulk-selectors/browser5/` before the
corrections and `.runtime/bulk-selectors/browser6/` after them. The checks
used `browser-results.json`, `requests.jsonl` and `lifecycle.json`.
The visual review covered 12 images of the space search, box selection
and scheme list. The image hashes, dimensions and reading directions
matched the browser record.

Neither run recorded unexpected browser errors. Each listed 19 known
`ResizeObserver` notifications separately during window size changes.
Each WebUI log recorded one timer cancellation after a client disconnected.
The disposable data set did not have Site notification settings. Each
API log recorded ten retries from the Site wizard notification task.
These checks did not verify notification delivery.

The runs used separate private PostgreSQL servers. The runner removed
`erms_webui_test_2f68b797e2274ba5b71405d5a23378c8` and
`erms_webui_test_9cc27363903f4e37b86c693074b98528`. It checked that no
test databases remained and stopped each server. Both exit codes were zero.

## Checks before the checkpoint

The [API selector tests](../../backend/services/api/tests/test_physical_bulk_options.py),
[movement tests](../../backend/services/api/tests/test_physical_bulk.py)
and policy checks passed all 30 cases. The runner removed the disposable
database. All 14 [WebUI tests](../../frontend/webui/tests/test_bulk_space_views.py)
passed.

| Check | Result |
| --- | --- |
| Source and destination | The test used eight slots. A box occupied one slot and reserved another. The source page included both slots. The destination pages contained the other six slots, five on the first page and one on the second. |
| Security level | The selected level matched the maximum level of the space. A level with no match returned an empty page. |
| Search | A Site alone did not start a search. Empty box and aggregation searches made no API call. Paging used the last submitted criteria. |
| Classification | The selector requested schemes first. It then requested root classifications, child classifications and aggregations for the selected branch. |
| Packing | Selection alone created no box assignment. The draft retained explicit assignments. Removal of a box or aggregation cleared its related assignments in the selector. |

The first complete Chrome run passed 18 checks. Inspection of the images
showed an English caption in the Arabic space search and clipped field
labels. The changes kept the translated caption when the user changed
tabs, placed the **Security level** label above the value and increased
the width of the **Site** field. The next run stopped at the checkpoint.

## Catalogue

The catalogue check passed. The sync check on `demo6` found an Arabic
entry for each of the 5,738 active keys. It found no change to protected
translations. Three keys were retired. The 49 new Arabic drafts need
administrator review before publication. No database migration was necessary.

## Reproduce the browser check

Run the [placement checks](../../tools/webui_browser_spaces.py) from the
repository root. Use a new output directory for each run.

```sh
out=".runtime/bulk-selectors/placement-$(date +%Y%m%d-%H%M%S)"
PYTHONPATH=. backend/services/api/.venv/bin/python tools/isolated_postgres.py \
  "$out-pg.log" tools/run_webui_integration.py --browser chrome \
  --browser-scope physical-placement --output "$out"
```

Check `browser-results.json` and `lifecycle.json`. Compare the English and
Arabic images for `bulk-search`, `bulk-boxes` and `bulk-schemes` at both widths.

The [performance tests](bulk-selector-performance-2026-12-29.md)
failed after the corrections. The destination search timed out on
the large Site. Four search requests also exceeded three seconds.
