# Implement and verify an approved change

**Revision 1.1** · [Agent prompt library](../README.md)

## Prompt revision history

| Revision | Date | Change |
| --- | --- | --- |
| 1.1 | 2026-12-30 | Use the specified operating environment and workload to guide design and verification. |
| 1.0 | 2026-12-30 | Trace approved rules to changes and acceptance evidence. |

## Task

Implement **[approved change]** against **[specification and revision]**.
Read the [project instructions](../../../AGENTS.md) and the approval record.
Identify the affected requirements, existing behavior and work outside scope.
Ask for approval before any departure from the approved product rules.

- Map each requirement ID to the affected files and acceptance check IDs.
- Read the specification's [operating environment and workload](../specifications/write-illustrated-specification.md#31-operating-environment-and-workload).
  Use the expected data volumes, file sizes and concurrency to select algorithms,
  UI paging, API payload sizes and SQL access paths. Explain the trade-offs.
  Distinguish rows examined, rows matched and rows displayed.
  Use the same figures for representative and peak checks. Keep estimates
  separate from approved limits and test targets.
- Preserve existing data and access rules. Update applicable documentation,
  translations, migrations, installation schema and authorization inventory.
- Test normal, boundary, failure, denied access and recovery cases. Use new
  disposable databases for database-backed tests. Obtain independent review
  for every changed SQL statement.
- Repeat affected checks after corrections. Keep actual results and link
  the evidence. Record pending, failed and deferred checks separately.

Report behavior changes, operator actions, risks and outstanding verification.
Keep the work local and uncommitted. Leave unverified requirements open.
