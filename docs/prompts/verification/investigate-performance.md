# Investigate a performance regression

**Revision 1.0** · [Agent prompt library](../README.md)

## Prompt revision history

| Revision | Date | Change |
| --- | --- | --- |
| 1.0 | 2026-12-30 | Separate measurement changes from changes in the implementation. |

## Task

Investigate **[operation]** against **[baseline]**. Follow the applicable
[project performance rules](../../../AGENTS.md#search-and-filtering-performance).
Respect the user's limits on benchmark runs. Keep the investigation within scope.

- Reproduce the user action. Record data size, distribution, access, page size,
  concurrency, host load, versions and cache state. Separate normal use from stress.
- Use a new disposable database for each database test run. Compare equivalent
  inputs and host conditions. Alternate versions when practical. Check that
  results, permissions, order and pagination agree before comparing times.
- Separate client, service and database time where evidence permits. Inspect
  waits, plans and temporary I/O. State which causes remain uncertain.
- Report sample count, median, p95, maximum and every overrun against the
  original target. Preserve raw evidence, baseline and cleanup results.

Explain what changed, how much each cause explains and what to check next.
Do not attribute a regression to host load without evidence.
