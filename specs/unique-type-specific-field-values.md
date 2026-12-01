# Unique values in type-specific fields

**Approved · Revision 0.2 · 30 November 2026**

This subsidiary specification defines uniqueness for values of individual type-specific fields, including fields populated by a custom code generator. [Aggregation and Record Types](aggregation-and-record-types.md) · [Custom Code Generators, section 11](custom-code-generators.md#11-deferred-enhancements)

[Approved four-phase implementation plan](unique-type-specific-field-values-implementation-plan.md)

## 1. The field setting

**UF-01.** Add a **Unique** checkbox to the shared field-definition editor for aggregation types and record types. It defaults to off for new and existing fields. When enabled, at most one resource of the defining type may hold a given populated value in that field. This applies across parents, classifications, owning units and access permissions. Identify the field by its stable ID so renaming or translating it preserves the rule. Two fields with the same code on different types have independent sets of values. If an administrator marks two fields Unique on one type, enforce each separately.

**UF-02.** Required and Unique are independent. Any number of resources may leave an optional unique field unset. Apply the parent specification’s required-field rules when the field is required, including its rules for existing resources. Reject a configuration combining Unique with a populated static default, whether the administrator sets Unique or the default first. Repeatedly prefilling the same value would introduce predictable conflicts. Zero and false are populated values.

## 2. When two values are equal

**UF-03.** Use the following comparisons for activation, manual writes and generated values in every interface language.

| Field type | Equality rule |
| --- | --- |
| Text | For comparison, trim leading and trailing Unicode whitespace and apply Unicode NFC. An empty comparison value is unset. Preserve case, accents, punctuation, internal whitespace, leading zeros and digit scripts. Thus ` AB-007 ` equals `AB-007`, while `ab-007` and `AB-7` are distinct. The comparison does not rewrite the displayed text. |
| Integer | Compare whole numbers numerically. |
| Decimal | Compare exact numeric values. For example, `1.00` and `1.0` are equal. |
| Boolean | Allow one true and one false per unique field. An optional field also allows any number of unset values. |
| Date | Compare the stored calendar date. |
| Datetime | Compare the stored instant. For example, 08:00 UTC and 12:00 at UTC+04:00 on the same date are equal. |
| Single choice | Compare the stable choice ID. A translation, label edit or display-order change preserves equality. |

## 3. When can another resource use the value?

**UF-04.** A resource holds a unique value for as long as it stores that value in the field. Another resource of the same type can use the value once a change that removes or replaces it has been successfully saved.

For example, A and B belong to the same type. Its Reference field is unique, and A stores `REF-42`.

| What the user does | What happens to `REF-42` |
| --- | --- |
| Edits A’s description and saves | The save succeeds. A still holds `REF-42`, so B cannot use it. |
| Closes A, or A becomes invisible to B’s user | A still stores the value. B still cannot take it. |
| Changes A’s reference to an available `REF-57` and successfully saves | A now holds `REF-57`. B may use `REF-42`. |
| Clears A’s optional field, successfully removes or changes A’s type, or an authorized operation deletes A’s stored value | Once the change is saved, B may use `REF-42`. The parent specification requires confirmation before a type change clears current values. Required fields cannot simply be cleared. |
| Types `REF-57` into A’s form, then cancels, or tries to save and the save fails | A still holds `REF-42`, so B cannot use it. The same applies if a type reassignment fails because a destination value is already in use. |

“On commit” means the database has successfully saved the whole change. Typing over a value in an open form does not free it. The rationale is that this setting prevents two **current** resources sharing a value. Ordinary audit history can still show that A previously held it, subject to existing access and destruction rules. A lifetime ban on reuse would require retaining a separate record of past values. [Parent rules on assignment and value changes](aggregation-and-record-types.md#77-assignment-and-value-changes)

## 4. What does a generator do with an occupied value?

**UF-05.** When Wathiq fills a blank, unique type-specific Text field using a pattern with a serial, it checks the complete generated value. If that value is already in use, Wathiq tries the next serial by the configured increment. This extends the existing allocation rule for primary record and aggregation numbers. The check includes manually entered values because the generator’s counter tracks only its own allocations. [Existing allocation contract, CG-07](custom-code-generators.md#5-generation-and-existing-values)

| Input at final creation | Required outcome |
| --- | --- |
| Blank unique Text field, pattern `REF-{SERIAL}`, increment one | Suppose the next candidate is `REF-42` and another resource already holds that manually entered value. Wathiq tries `REF-43` and saves it if available. Continue by the configured increment until a valid value is available or generation fails under existing limits. Include hidden resources, imports and other items in the same batch. Commit the resource and counter changes together. |
| User types `REF-42` or an import explicitly supplies it | If `REF-42` is available, save it exactly as supplied. If it is taken, report the field conflict and let the caller correct the value. Manual entry does not advance the counter. |
| User explicitly accepted an exact suggestion in a workflow that supports it | Apply the existing exact-number contract. If the value can no longer be saved as chosen, retain the draft, selected number and staged files for correction. A live preview beneath a blank field is only an illustration and reserves nothing. |
| Blank unique Text field, pattern has no serial | If the pattern produces `REF-42` and that value is taken, report a conflict. With the same inputs the pattern can only produce `REF-42`. |
| Type-specific Text target with Unique off | Equal generated text is permitted. For example, several records may receive the same generated title or description. |

**UF-06.** Keep generator eligibility limited to Text. The seven data types in section 2 can all be unique with manual entry. A unique field used as a pattern source affects only the source field’s own values. The target’s setting determines whether its generated output may repeat.

Apply the existing pattern safeguards for counter scope and reset to a unique target. Validate compatible settings both when enabling uniqueness on a field with a generator and when configuring or enabling a generator for an already unique field. A per-parent or yearly counter can restart at 1, but two resources of the type still cannot hold the same complete value. Automatic allocation continues forward within each counter and period. Freeing an old value under UF-04 permits manual reuse and does not rewind a counter. Ordinary edits and later type assignment validate supplied values without running a creation-time generator. [Generator configuration](custom-code-generators.md#2-generator-configuration)

## 5. Implementation and acceptance

| ID | Implementation requirement | Required verification |
| --- | --- | --- |
| UF-07 | Use the existing type-administration privilege, version check and definition audit trail. When enabling Unique on a populated field, check every current value using UF-03 and enable enforcement atomically. Reject activation if duplicates exist. Preserve all values and the prior setting on failure. Turning Unique off allows future duplicates. Re-enabling it repeats the full check. | Test both resource kinds, authorized and denied administration, stale edits, enable against clean and duplicate data, disable and re-enable, default conflicts and a concurrent resource write during activation. |
| UF-08 | Enforce uniqueness in PostgreSQL across resources, extending the existing per-resource field-value storage. Use one authoritative equality rule and enforce it at the final write. Support the configured field length, including long or multibyte Text. A prefix or digest alone cannot establish full-value equality. | For every field type test equal, distinct and unset values, including zero, false, Unicode equivalents, distinct digit scripts, equal instants and long strings differing only at the end. Test independent fields and types. Race two writes of the same value and verify exactly one holder. |
| UF-09 | Cover creation, metadata edits, later type assignment, confirmed type change or removal, and existing bulk or import paths that write these values. Check drafts at final creation. Keep atomic file-drop batches and the generator’s existing rollback and submission-retry guarantees. | Exercise the lifecycle examples in UF-04, concurrent manual and generated values, multiple occupied candidates, serial-free collisions, duplicate values within a batch, failed creation after allocation and retry after a lost response. Verify stored resources, counters, history and retained draft files as applicable. |
| UF-10 | Use existing field-level validation and localized dialog conventions. On a duplicate, explain that the field value is already in use. Enforce uniqueness across inaccessible resources while revealing no conflicting resource ID, title, owner or link. Apply the same disclosure rule to activation errors. | Test an ordinary caller colliding with a hidden resource, correction after a conflict, and both field-definition and resource-entry workflows in English and Arabic. |
| UF-11 | Update the canonical schema and supply a populated upgrade. Measure activation and generator allocation on a representative populated type, including a run of occupied candidates and concurrent creators. | Compare a fresh installation with an upgraded disposable database. Verify existing fields start with Unique off and existing duplicates survive upgrade. Record dataset, concurrency, timings, lock waits and cleanup. Check correctness independently of latency. |

Acceptance evidence should identify the matching UF requirement IDs. The parent specification governs authorization, custody, required fields and audit throughout. [Aggregation and Record Types](aggregation-and-record-types.md)

## Revision history

| Revision | Date | Change |
| --- | --- | --- |
| 0.2 | 30 November 2026 | Approved. Sections 3 and 4 record the agreed examples for reuse after a successful save and for handling duplicate automatic, manual and serial-free values. |
| 0.1 | 30 November 2026 | Initial draft for review. |
