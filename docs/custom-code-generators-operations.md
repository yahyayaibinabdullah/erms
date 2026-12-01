# Operating Custom Code Generators

This guide accompanies the [approved specification](../specs/custom-code-generators.md).
Deployment and persistent-database upgrades remain operator actions.
The implementation is delivered as local, uncommitted changes for the user's
review and testing. The [integrated verification report](verification/custom-code-generators-phase6.md)
records test evidence and search timings. Search responses over three seconds
are reported for separate optimization work under the user's 27 November
instruction; feature completion is not a claim that the strict latency gate passed.

## Find the generator for a field

In **System settings → Code generation**, open **Check effective generators**. Choose **Record** or **Aggregation**, then choose a type or leave **No type** selected. Each row explains which generator supplies that field. Select its name to inspect its settings. For example, Contract can use its own register for Record number and the standard generator for Title.

In a creation dialog, select the small lightning bolt beside a field label to see the generator’s name and what will happen when you save. Use the wand on **Suggest next number** when you want to put a suggested number in the form.

## Using Text fields in a code

Pick a primary Text field from **Insert placeholder** or choose **Insert type field** for a generator that applies to one selected type. For example, `{TYPE.EMPLOYEE_CODE}/{PRIMARY.TITLE}/{SERIAL}` can produce `E42/Budget/10`. Enter sample field values in **Preview and simulator** or **Next numbers** to see the full code.

During creation, enter each referenced value or use its configured default before requesting a suggestion. If a referenced value changes afterwards, request a fresh suggestion and check any document containing the earlier code before saving. A manual number remains a manual entry. For file drops, each record supplies its own values.

For a Salary Certificate record title, use `Salary Certificate for {TYPE.EMP_NAME} to {TYPE.ADDRESSEE}`. Two certificates for the same employee and addressee can have the same title. This pattern uses no counter. The record number follows its own settings.

## Upgrade

Use `database/schema.sql` alone for a new empty database, followed by the normal
separate seeds. For upgrades, apply outstanding migrations in order through
133. Migration 133 permits specific overrides of All items. Deploy the updated API on every instance before enabling overlapping scopes. A rollback to the previous constraint requires disabling overlapping pairs first. Migration 132 adds unique type-specific field values. Migration 131 makes the serial optional. Migration 130 adds Text field sources. Migration 126 introduces the shared tables. Migration 127 preserves
existing applicability and adds untyped-only numbering. Migration 128 adds field
codes. Migration 129 adds permanent retirement and named field protection. It
preserves existing definitions, counters and audit events. A previously detached
generator stays disabled until explicitly reassigned or retired. Retirement
recovers its former target from audit history where available. Run migrations
with the normal backup and maintenance procedure before starting the updated API.

The database must support ICU and the existing deterministic
`erms_code_natural` collation. Migration 126 installed `btree_gist` for the original
exclusion constraint. Migration 133 retains the extension and the unique indexes
that enforce one enabled binding per scope. Run it with the database/schema owner's
normal DDL authority. Keep the canonical schema and application versions in
step: the new API expects these tables and guards.

The protected `begin_closed_record_creation(bigint,bigint)` function is not
executable by PUBLIC. If the API uses a separate database role, the schema
owner must explicitly grant that role execution. This preserves the existing
authorized closed-placement creation workflow; it grants no Wathiq privilege.
See [the integration design](custom-code-generators-integration.md) for the
transaction-bound checks.

DDL can wait for existing transactions and briefly block concurrent writes.
Schedule the upgrade accordingly. Retain rollback and space headroom for the
normal migration process. The disposable populated-upgrade measurements in the
[phase 1 report](verification/custom-code-generators-phase1.md) are evidence
for that fixture, not a production locking-duration guarantee. No environment
variable, vector-storage rewrite or server-wide planner change is required.

## Configure or continue a series

1. Open Administration → Settings → Code generation with
   `app.settings.manage`.
2. Enter a name and choose a record/aggregation Text field. For primary metadata,
   choose **All items**, **Untyped items only**, or **One selected type** under
   Applies to. The last option requires a type. Untyped-only can coexist with
   individual-type generators; All items supplies a shared default for both. A type-specific field
   belongs only to its defining type. For a primary field, a selected type or untyped-only binding takes priority over All items. The information icon beside Applies to shows examples.
3. Set the pattern and maximum complete-code length. Include `{SERIAL}` to
   configure the start, increment, scope, reset and optional zero-padding width.
   Start 10 and increment 10 gives 10, 20, 30, 40, 50.
4. Preview all five values and the applicable date/scope transitions. Samples
   use fictional contexts and fresh counters; they neither reserve numbers nor
   inspect the live next number. An independent-pattern warning calls for
   reviewing how the separate series are distinguished.
5. Save. A creation reason is optional; all later edits require one. History
   preserves the name and target at the time of each change.
6. To continue an existing series, open **Next numbers**. For a generator that
   counts separately by classification, parent aggregation or organization unit,
   select the item by name or code. Annual numbering asks for the year and
   monthly numbering asks for the month and year. The current period is selected
   initially. The dialog displays the next serial and the full code available
   for the selected context. Choose any additional item the pattern needs.
   Date placeholders use today in the working timezone, or the first day of a
   different selected period. **Close** dismisses the dialog without saving.
   To adjust the counter, expand **Change next number**, enter a higher whole
   number and a reason, then choose **Set next number**. For example, enter
   `501` if an import used numbers through `500`.

Changes affect future final creations. Existing resources and ordinary edits
are not backfilled. Saved draft values stay as entered; finishing a draft uses
the current configuration and may reject a stale automatic suggestion. Manual
nonblank values remain supported. Numberless drafts can be saved without
consuming a serial. Direct file-drop
creation obtains fresh numbers automatically; a multi-record batch is atomic.

## Conflicts and recovery

A form suggestion is unreserved. Once shown in the actual number field, final
creation either uses that exact number or reports a conflict. It never quietly
substitutes another number. Preserve the draft and files, explicitly request
and accept a new suggestion or enter a manual value, and correct any document
that contains the earlier number before replacing its uploaded component.

If a save's outcome is unknown, retry the original submission with its original
inputs and key. Do not create a new submission merely because the response was
lost. A completed retry returns the same result subject to current access.
When the API confirms that no creation occurred, the user may correct inputs
and make a new logical submission.

Disable a generator to stop future generation while retaining its history and
counters. Re-enable it to continue the retained series.

For permanent withdrawal, use **Retire** in System settings → Code generation.
Confirm with a reason. The retired entry retains its former target, settings,
counters and history for inspection. A linked field can be deleted or changed
from Text after every linked generator is retired, subject to normal field rules.
Retirement releases the live target for replacement generators and natural sorting.
Never delete or rewind counter rows to repair a series. Use a reasoned forward
adjustment. A deleted resource's available code may be reused manually with
normal permissions; the generator itself keeps moving forward.

## API-client upgrade

Final record/aggregation creation, draft commit, capture and direct file-drop
requests require a UUID `Idempotency-Key` for each logical submission. Keep it
stable across retries and preserve the exact inputs and ordered file bytes.
Draft saves and preview requests do not allocate numbers and do not require
this creation key. Send automatic/manual generation provenance using the
documented creation payload; do not turn a stale automatic suggestion into a
manual value to bypass a conflict. Existing clients must be upgraded together
with the API. Missing creation keys are rejected explicitly.

## Sorting and maintenance

Codes remain a single stored Text value. Only attached code-field ordering uses
`erms_code_natural`; matching, relevance and uniqueness retain their existing
rules. Numeric ordering is guaranteed for digit runs up to 254 significant
digits. Longer runs remain valid and follow ICU's ordering. Optional padding
does not change that ICU limitation.

Follow PostgreSQL's normal collation-version maintenance after an ICU upgrade:
check actual versus recorded versions and rebuild affected indexes before
refreshing recorded versions. Do not add unrestricted full-Text B-tree indexes
merely because a field has a generator; long legitimate values must remain
writable. Adopt extra indexes only with measured plans and complete request
timings. The existing normalized counter key supports independent generators
and scopes; requests for one counter necessarily serialize briefly while
allocating it.

The checked-in Arabic additions are generated drafts requiring human review.
Use the normal catalogue synchronization and explicit `--missing-only` seed
workflow when upgrading an authorized database. Preserve existing translations;
review and publish drafts through Translation Administration. A disposable
browser fixture's publication is not production translation approval.
