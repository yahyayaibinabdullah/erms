# Verify a browser workflow

**Revision 1.0** · [Agent prompt library](../README.md)

## Prompt revision history

| Revision | Date | Change |
| --- | --- | --- |
| 1.0 | 2026-12-30 | Check user-visible behavior and the resulting state together. |

## Task

Verify **[workflow]** against **[requirements]** in a live browser.
Use the [WebUI performance contract](../../webui-performance.md)
and [design language](../../webui-design-language.md). Use a new
disposable database for each database-backed test run.

1. Start at the normal entry point. Check allowed and denied access.
   Record browser, viewport, language, time zone and starting data.
2. Verify labels, menus, focus, keyboard use and actions in English and Arabic.
   Include narrow screens, long text and mixed-direction identifiers.
3. Where applicable, edit a filter without submitting it, then page the
   submitted results. Test repeated navigation, cancellation, interrupted
   requests and recovery. Check for duplicate requests and stale results.
4. Read the saved state again after confirmation. Check that cancellation
   and denied actions leave protected data unchanged.

Return the steps, expected and actual results, screenshots, errors and cleanup
evidence. Identify any paths that you could not verify.
