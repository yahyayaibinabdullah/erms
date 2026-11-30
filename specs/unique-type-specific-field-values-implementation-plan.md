# Unique values in type-specific fields — implementation plan

**Approved · 30 November 2026.** Implement the [subsidiary specification](unique-type-specific-field-values.md) on the current branch. Run each phase’s checks locally. Continue when they pass. Use a newly created disposable database for every database-backed run and record cleanup.

**Completion · 30 November 2026.** All four phases are complete. The user accepted the final first-page Global Search timings for `common OR universal`, which matched every resource in the fixture. [Phase 4 measurements and acceptance](../docs/verification/unique-type-specific-field-values.md#final-three-second-search-gate)

| Phase | Implementation | Evidence required to finish |
| --- | --- | --- |
| 1. Database enforcement and migration | Add the field setting and database equality and enforcement rules for UF-01 through UF-04, UF-07, UF-08 and UF-11. | Baseline existing behavior. Test the canonical fresh schema and a populated upgrade with existing duplicates. Check all seven types, long Unicode text, separate fields, disabling and re-enabling, rollback, simultaneous saves and activation racing a write. |
| 2. Administration and resource editing | Expose the setting through the shared field editor and API. Apply UF-02, UF-04 and UF-07 through UF-10 throughout resource writes. | Check permissions, versioning, defaults, privacy, draft correction, reassignment, confirmed removal, file-drop atomicity and English and Arabic field feedback for both resource kinds. |
| 3. Generator integration | Apply UF-05 and UF-06 to serial and serial-free Text targets, including scope and reset validation and concurrent saves. | Check automatic skips, explicit values, same-batch conflicts, counters, previews, failure rollback and lost-response retry. |
| 4. Integrated verification and performance | Verify the combined workflows against UF-01 through UF-11. | Run regression and browser checks across both languages and resource kinds. Measure populated activation, consecutive occupied candidates and concurrent creators. Report dataset, host, latency distribution, lock waits, correctness and cleanup. |

Run the broad search queries with the three-second response target **as the last step of Phase 4**. Finish the regression, browser, migration and populated-write tests first, and wait for those runners to drop their disposable databases. Report every over-target request with its query and test conditions.
