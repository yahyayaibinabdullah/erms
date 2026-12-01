# Custom Code Generators — proposed revision 0.18

**Draft for review · 1 December 2026.** This amendment would replace the primary-field overlap rules in CG-02 and apply the same selection rule to creation, suggestions and previews. The [approved specification](custom-code-generators.md) defines the current behavior.

## Which generator applies

Select **one enabled generator per resource kind and target field** before evaluating its pattern. A typed item uses the generator bound to its exact type. If that binding is absent or disabled, the item uses **All items** when available. **Untyped items only** is eligible exclusively when the item's type is blank. For that case, the proposal for review is to give **Untyped items only** precedence over **All items**. An error from the selected generator stops generation. It never triggers selection of another generator.

| Enabled definitions for the same primary field | Proposed result |
| --- | --- |
| All items and One selected type | Allow. The selected type uses its own generator. Other types use All items unless they have their own generator. |
| All items and Untyped items only | Allow. Untyped items use their own generator. |
| All items, Untyped items only and one or more distinct selected types | Allow all three settings together. Each target resolves independently using the rules above. |
| Two All items definitions, two Untyped items only definitions, or two definitions for the same selected type | Reject the second enabled definition. This applies on creation, enablement and retargeting, including concurrent saves. |
| Two different selected types, or Untyped items only and a selected type | Allow. Each applies to its own items. |

The item's own selected type determines the match, including for child aggregations and records created under a typed parent. A record generator and an aggregation generator are separate. A type-specific Text field belongs to one defining type and still allows a single enabled generator for its stable field ID. Counter scope, pattern and creation order do not determine precedence.

**Aggregation example.** An All items generator supplies Aggregation Number as `AGG-{SERIAL}`. A Corporate Vehicle File generator supplies `VEH-{SERIAL}` for Aggregation Number. A new vehicle file receives a vehicle number. An Employee File receives an aggregation number. Both may use the same All items generator for Title because selection happens separately for each field.

**Record example.** An administrator configures three generators for Record Number. Their patterns use distinct prefixes. The proposed selection gives these results.

| Type on the new record | Enabled binding selected | Example number |
| --- | --- | --- |
| Invoice | One selected type – Invoice | `INV-1` |
| Contract, with no Contract override | All items | `REC-1` |
| Type left blank | Untyped items only | `UNT-1` |

If the administrator disables the Invoice override, the next Invoice uses the general `REC-` series. It remains a typed record. Disabling the untyped override instead would move only records created with a blank type to the general series. The same rules apply to Aggregation Number.

## What changes for users and administrators

- **New numbers and counters.** Only the selected generator allocates a serial, in the same transaction as creation. Each generator retains its own counter. If the general series last issued `AGG-40`, issuing `VEH-1` leaves the general series ready to try `AGG-41` for its next eligible item, assuming increment one. Disabling or retiring the vehicle generator makes the general generator eligible for future vehicle files. Re-enabling a disabled generator resumes its own series under its existing counter settings. Existing numbers and later edits or type reassignments are unaffected.
- **Collisions.** Suppose All items and the Invoice override both use `DOC-{SERIAL}`, each starting at 1 with increment 1. A Contract gets `DOC-1` from All items. The first Invoice uses its own counter, whose first candidate is also `DOC-1`. Record Number is unique across all records, so automatic allocation skips that occupied value and issues `DOC-2` from the Invoice generator. If the user explicitly enters `DOC-1`, creation reports a conflict. A serial-free pattern producing an occupied number also reports a conflict. Aggregation Number has the same rule across aggregations. Keep the existing configuration warnings. Distinct prefixes such as `REC-` and `INV-` avoid this overlap.
- **Errors, manual entries and defaults.** Fallback applies when there is no enabled, more specific definition. If the selected pattern lacks a required source, exceeds its allowed length or otherwise fails, report that error. Trying the general generator in that situation could silently issue a number from the wrong series. A valid manual entry or populated static default retains its existing precedence. If no generator matches, follow the existing manual or legacy behavior for that creation path.
- **Forms, drafts and retries.** Type selection, field hints, live previews, **Suggest next number**, and final creation must agree on the generator. Changing the selected type refreshes hints and previews. A blank field uses the effective definition at final creation. If a user accepted an exact suggestion and a type or configuration change selects a different generator, raise the existing recommendation conflict, even if both patterns would display the same string. Preserve the chosen number, draft and staged files so the user can review it. Replaying a completed submission returns its original result.
- **Open draft example.** A user selects Invoice and accepts `REC-41` while All items is the only enabled generator. Before the user submits, an administrator enables the Invoice override. The same draft now qualifies for `INV-`. Creation pauses so the user can review the number before submitting again. Disabling an existing Invoice override can produce the reverse change. Independently, another user can take an accepted number before submission even when the same generator still applies, because suggestions do not reserve numbers.
- **Administration and access.** Explain in the existing **Applies to** control that All items supplies the fallback for that target. An administrator may therefore see two enabled definitions for Aggregation Number while a creator sees only the one applicable to the selected type. Existing permission and type-Use checks apply before exposing a type’s generators or previews. Natural sorting continues to use the stored field value and existing collation.

## Implementation and verification upon approval

1. Change the database rule that currently rejects any overlapping enabled populations. Retain database-enforced uniqueness for the same kind, target and applicability, including simultaneous inserts, enables and retargets. Keep configuration and creation locks in their established order. A populated upgrade preserves bindings, enabled states, versions, counters, issued values and audit history. Every previously valid configuration selects the same generator immediately after upgrade. Once an administrator enables a newly permitted pair, rolling back to the old constraint requires resolving that pair first. Deploy all API instances with the new selection rule before enabling overrides.
2. Use one shared selection rule for binding discovery, field previews, number suggestions and transactional creation. Resolve the winning generator for each target before returning requested generator IDs, counting or paging hints, validating pattern inputs, or locking counters. Otherwise a preview request for the general generator could bypass the override, or both series could advance. Recheck the winning binding under the existing final-creation locks.
3. Test the matrix for both resource kinds, including multiple fields on the same item, independently advancing counters, disable/re-enable, retirement, collisions, failure rollback and manual entries. Exercise root and child aggregations, direct record creation, draft commit, single/combined/separate file drops, accepted suggestions, stale previews, denied type access and lost-response replay. Race configuration edits with creation and identical-scope saves with each other. Verify the selected number and counter of the winner and the unchanged counter of the other definition.
4. Verify fresh and populated disposable databases and English/Arabic administration and creation screens. Measure lookup and creation latency with many selected-type definitions and concurrent creators. Run the existing three-second broad-query checks at the end of the final phase and report any overruns.
