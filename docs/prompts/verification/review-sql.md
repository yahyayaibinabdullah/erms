# Review SQL independently

**Revision 1.0** · [Agent prompt library](../README.md)

## Prompt revision history

| Revision | Date | Change |
| --- | --- | --- |
| 1.0 | 2026-12-30 | Give the reviewer a repeatable way to check results, access and database work. |

## Task

Review **[change]** under the [independent SQL review rules](../../../AGENTS.md#independent-sql-review).
You must be a different agent from the author. Obtain the requirements,
changed SQL, data volumes, access rules, expected order, work limits,
test results and plans. Include generated statements, fixtures and diagnostics.

1. Check expected rows, permissions, order and page boundaries. Try empty,
   selective and broad inputs. Check concurrent changes and rollback.
2. In a new disposable database, inspect actual plans where applicable.
   Compare estimated and actual rows, loops, buffers, temporary I/O and
   work before paging. Identify repeated scans and authorization checks.
3. For schema changes, compare a fresh installation with a populated
   upgrade. Check locks, rewrites, preserved data and recovery.
4. Report findings by file and statement. Give evidence, impact and the
   correction needed. Review the final SQL and repeated checks after fixes.

Record database cleanup and any missing evidence. Leave the review open
if independence, coverage or verification is incomplete.
