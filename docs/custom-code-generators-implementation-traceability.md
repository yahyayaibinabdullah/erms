# Custom Code Generators Implementation Traceability

**Authority:** [Approved specification revision 0.20](../specs/custom-code-generators.md).

**Updated:** 4 December 2026.

**Status:** Phases 0–6 and the approved revision 0.6 applicability extension are complete. The two outdated checks recorded in the original applicability run are now repaired, with 166 affected-suite tests passing and application behavior unchanged. Functional, browser, upgrade, permission,
translation and final measurement/close-out evidence is recorded.
Slow search/selector timings are reported for separate optimization under the
user's direction, without claiming a strict latency pass.
Unrelated search optimizations were removed at the user's direction. Current
search changes implement attached-field natural ordering only; performance
optimization is reserved for a separate session. See the phase 6 scope correction.

See the [settings regression matrix](verification/custom-code-generator-settings-matrix.md) for the categorical coverage, numeric boundaries, creation results and reproduction commands.

## Physical location fields · revision 0.20

| CG-01 behavior | Regression |
| --- | --- |
| The editor excludes both primary location targets in English and Arabic and offers both aggregation source placeholders. | `test_aggregation_locations_are_only_offered_as_pattern_inputs` |
| Create, Edit, Preview and creation intent reject either target. The settings checker lists only eligible targets. Direct database inserts and updates enforce the same rule for enabled and disabled generators. | `test_locations_are_ineligible_for_create_edit_preview_and_creation_intent`, `test_database_rejects_primary_location_targets_on_insert_and_update` |
| Creating an aggregation preserves its two entered locations and can use both in a pattern targeting a distinct type-specific Text field named Current location. | `test_primary_number_and_locations_as_sources_on_root_and_record` |
| Migration 134 identifies enabled and disabled conflicts. A populated upgrade succeeds after explicit reassignment or retirement and preserves generator history and counters. | `test_location_target_upgrade_requires_an_explicit_decision_and_preserves_history` |

The 4 December run passed all the location regressions above, including the
populated upgrade from 133, both editor languages and all 20 eligible
target/applicability combinations in the settings matrix. All database-backed
tests used disposable databases, which were dropped after the runs. Migration
134 was also verified on local `demo`, which had zero conflicting definitions.

## Effective generator guidance · revision 0.19

For CG-02, CG-06, CG-09 and CG-10, the settings checker, creator bindings, previews and final creation select winners through `EFFECTIVE_GENERATORS_SQL`. The settings checker pages eligible fields and explains both specific and general bindings. The field control identifies only the creator’s effective generator. Opening a number example leaves the field and its generation intent untouched.

| Behavior | Regression coverage |
| --- | --- |
| Typed, untyped and general winners agree across both resource kinds, including changes in enabled definitions | `test_hints_and_recommendations_respect_all_three_populations` |
| Bounded checker pages, sort ties, unmatched fields, permitted and forbidden callers | `test_binding_hints_are_authorized_bounded_and_exclude_configuration`, `test_creation_binding_hints_require_parent_access_and_selected_type_use_without_admin_privilege`, `test_every_administration_route_denies_a_signed_in_nonadministrator` |
| Localized field explanations, manual values, stale suggestions and late responses | `test_creation_field_guidance.py` |
| English and Arabic checker rows, explanation of a general override, and changes of resource kind | `test_checker_shows_winner_and_general_name_then_refreshes_on_kind_change` |

On 1 December 2026, 94 WebUI regressions and 54 API and catalogue regressions passed. Chrome verified pointer and keyboard inspection, blank, manual and suggested numbers, and the read-only generator details in English and Arabic. The six checker requests over 108 eligible fields had a median of 11.0 ms and a maximum of 14.3 ms.

The broader search run used 51,003 aggregations, 153,009 records and 306,018 chunks on local PostgreSQL 18.4. The client sent requests sequentially with three repetitions. Functional tests ran concurrently on the same host for part of the benchmark. The median across 2,367 HTTP responses was 0.153 s and p95 was 1.086 s. Fourteen responses missed the three-second target. The following table retains each overrun, in seconds.

| Request | Above-target samples |
| --- | --- |
| Global Search, broad combined | 3.2732 |
| Record code ordering, ascending | 3.4994 |
| Record code ordering, prefix | 3.0903 |
| Records, saved broad combined | 3.3016 |
| Records, location is blank | 6.7247 |
| Records, filtered descending | 3.4928 |
| Global Search UI, first page of 10 | 3.7699, 3.4991, 3.5720 |
| Global Search UI, first page of 25 | 3.9078, 4.7414 |
| Root aggregation selector, broad | 3.3126, 4.1502, 3.7211 |

The timing gate failed. Full samples and plans are under `.runtime/custom-code-generators/effective-hints/` locally. The disposable database runners confirmed cleanup.

## Phase status

| Phase | Status | Evidence and remaining work |
| --- | --- | --- |
| 0 Contract mapping and baseline | Complete | [Integration and transaction design](custom-code-generators-integration.md); [verification report](verification/custom-code-generators-phase0.md): 189 functional checks passed; both search correctness baselines completed, with 12 pre-existing latency failures retained and all five disposable databases dropped. |
| 1 Schema and allocation | Complete | [Phase 1 report](verification/custom-code-generators-phase1.md): renderer/schema parity, database constraints/audit, allocation/adjustment/configuration races, populated upgrade preservation/rollback/locking/space, and 96 existing creation/type regressions passed. All disposable databases dropped. |
| 2 Administration APIs | Complete | [Phase 2 report](verification/custom-code-generators-phase2.md): thirteen privileged operations, exact names/serials, versions/reasons/audit, isolated previews, scoped adjustments and measured paginated definitions/selectors/counters. Nine Arabic drafts added without changing curated items. The checkpoint's glossary failure is retained historically; final translation checks pass in phase 6. |
| 3 Creation and safe retries | Complete | [Phase 3 report](verification/custom-code-generators-phase3.md): all creation adapters, exact recommendations, preserved files, safe replay, simultaneous/manual races, scoped hints, stale contexts, no backfill, closed-placement correction and populated upgrade. Integrated run: 170 passed, one catalogue-order assumption failed; all affected cases passed after correcting it. Dialog/client regressions passed. All disposable databases dropped. |
| 4 Natural ordering | Complete | [Phase 4 report](verification/custom-code-generators-phase4.md): 59 post-removal correctness tests; 801 complete generator responses with correct results. All 630 code-search responses met three seconds; 129 selector overruns are recorded for separate work under the user's direction. |
| 5 WebUI | Complete | [Phase 5 report](verification/custom-code-generators-phase5.md): named listing, settings, five-value simulator, historical names and counter controls; keyboard/validation and English/Arabic narrow/desktop checks; numberless upload, exact conflict preservation and explicit corrected-document recovery. Final catalogue and WebUI checks pass in phase 6. |
| 6 Integrated verification | Complete | [Phase 6 report](verification/custom-code-generators-phase6.md): creation/concurrency, API/database/WebUI, schema/upgrade, policy and translation checks pass. Final measurements cover 3,198 correct API responses; 190 child-list/selector timings are reported for separate optimization. [Operator guidance](custom-code-generators-operations.md) is complete. Full remote CI/deployment were not performed. |

## Requirement coverage

The implementation column identifies owning phases. Reports for phases 1–6
provide executed evidence. Slow search samples remain failures and are reported
for separate work under the user's 27 November close-out instruction; they are
not treated as missing generator implementation or as latency passes.

| Requirement | Implementation work | Verification and current evidence |
| --- | --- | --- |
| CG-01 Text targets | Phases 1/2/5: server target catalogue, stable field references and database eligibility guards. | Phases 1/2 passed non-Text/system-field rejection and attached-field edit/deletion guards, including populated upgrades. Phase 5 live typed/Text-only selectors and validation passed. |
| CG-02 Names and configuration | Phases 1/2/5: required nonblank names, setting validation, overlapping enabled binding checks and rename stability. | Phases 1/2 passed blank-name, all/named-type overlap, enable/retarget race, required-placeholder and rename/counter tests. Phase 5 named creation, edit reasons, rename and historical names passed. |
| CG-03 Pattern and context | Phases 1/2/3/5: one renderer, all tokens/escapes, existing owner/Create for and one working-timezone instant. | Renderer and API checks passed tokens/escapes, missing context, authorized owner/Create for, working-timezone boundaries and ASCII digits. Phase 5 keyboard insertion, fictional contexts and actual owner/Create for values passed. |
| CG-04 Counter scopes and resets | Phases 1/2/3/5: stable scope IDs and Never/Yearly/Monthly buckets. | Engine/store/API checks passed start 10/increment 10, four scopes, full calendar buckets, boundaries and retained configuration state. Phase 5 annual, monthly, split-scope and combined owning-unit simulations passed without allocation. |
| CG-05 Padding and length | Phases 1/2/3/5: optional minimum padding and Unicode complete-code/field limits. | Engine/store/creation tests passed absent/zero/positive padding, growing serials, Unicode lengths, target limits and atomic length failure. Phase 5 live field-capacity failure cleared stale preview rows; final UI regressions passed. |
| CG-06 Future creation | Phases 3/5: authorized final creation after static defaults; retain manual values, numberless drafts and ordinary edits. | Phase 3 API/dialog checks passed for numberless drafts, defaults, explicit blanks, manual values, later type assignment and edits without generation. Phase 5 observed numberless draft upload and exact chosen-number recovery with matching downloaded document bytes. |
| CG-07 Atomic allocation and reuse | Phases 1/3/6: transactional allocation, occupied new-candidate skipping, no chosen-number substitution, retained counters. | Phases 1/3 passed manual/automatic collision races, hidden/imported occupancy, rollback, deletion/manual reuse and retained scope/reset state. Phase 6 concentrated/mixed complete-request checks passed after correcting the parent-lock deadlock. |
| CG-08 Natural ordering | Phases 4/6: attached-field `erms_code_natural` SQL ordering, matching cursors and cache invalidation. | Mixed-code/tie/null/paging/cache/report and long-Text checks passed, including 59 post-removal regressions. The complete generator matrix returned 801 correct responses; all 630 code-search responses met three seconds. The [final performance report](verification/custom-code-generators-final-performance.md) preserves selector overruns and all other findings for separate work. No strict combined latency pass is claimed. |
| CG-09 Administration | Phases 2/5: named bounded listing, settings management privilege and fresh committed reads. | Phase 2 allowed/denied/scoped API and bounded catalogue/list/counter checks passed. No new access or configuration cache. Phase 5 listing, selectors, freshness, version/error states and real API settings controls passed. |
| CG-10 Suggestions and delivery | Phases 3/5: preserve legacy controls, automatic provenance, exact chosen number, every direct/draft/drop path. | Phase 3 passed legacy/configured suggestions, exact chosen conflicts, copied-document bytes, type/Create for context, stale month/configuration/counter/parent values, late/edit-revert/save/close responses, direct and draft-opening drops. Phase 5 observed numberless draft upload and exact chosen-number recovery with matching downloaded document bytes. |
| CG-11 Five-value simulations | Phases 2/5: unsaved configuration and isolated fictional counters using the real renderer. | Engine/API checks passed five complete values, same/split scopes, month/year transitions, combined resets and zero real writes. Phase 5 live checks verified the five-value sequence, annual transition, monthly owning-unit combined simulation, Arabic rendering and unchanged empty real-counter list. Phase 5 final keyboard, typed-target, validation, English/Arabic and narrow/desktop checks passed. |
| CG-12 Configuration audit | Phases 1/2/5: database-boundary immutable events, historical names, optional create reason, required edit/rename reason. | Database/API checks passed direct-write enforcement, stale edits, historical names, optional creation reasons, required edit reasons and audit-failure rollback. Phase 5 real history retained original and renamed names; localized shared audit regressions passed. |
| CG-13 Shared storage | Phases 1/3/4/6: three shared tables, unique normalized counter/request keys, target lookups and short ordered locks. | Fresh/populated upgrade, first-use/independent-counter races, ordered locks and measured lookup/occupancy plans passed in phases 1–3. Phase 6 complete-request load and full archive/canonical schema/data/grant/sequence comparison passed. |
| CG-14 Forward adjustments | Phases 1/2/5: versioned advance for one scope/period with reason and old/new next values. | Store/API checks passed backward/stale rejection, untouched other counters, concurrent allocation and audit rollback. Phase 5 real counter advance, required reason and backward rejection passed. |
| CG-15 Safe retries | Phases 1/3/5/6: caller/operation/submission identity and atomic completed-result retention. | Phase 3 passed lost-response and four simultaneous retries, changed completed inputs, current access, failed batches/receipts, deleted/destroyed outcomes, review-date replay and frozen original dialog inputs. Phase 5 real conflict/document recovery and phase 6 broader creation/retry checks passed. |

## Evidence

The following source/test references locate the implementation behind the
executed phase reports. Test names alone are not proof of execution; the reports
retain the actual results, failed attempts and disposable-database cleanup.

| Requirements | Main implementation | Verification sources |
| --- | --- | --- |
| CG-01–02 Text targets, names and bindings | `code_generation_store.py`, `code_generator_routes.py`, canonical schema/migrations 126–127, `code_generator_administration.py` | `test_code_generator_database.py`, `test_code_generator_applicability.py`, `test_code_generator_routes.py`, administration interaction tests |
| CG-03–05 tokens, context, scope/reset, padding and length | `code_generation.py`, `code_generation_creation.py`, `creation_roles.py`, `code_generation_store.py` | `tools/tests/test_code_generation_engine.py`, `test_code_generation_creation.py`, store/database/routes tests |
| CG-06–07 creation and atomic allocation | `code_generation_creation.py`, `code_generation_store.py`, `main.py`, `typed_metadata.py` | `test_code_generation_creation.py`, `test_code_generation_store.py`, `test_code_generator_direct_creation.py`, request metrics tests |
| CG-08 natural ordering | `code_ordering.py`, `search.py`, `search_cache.py`, `type_search.py`, `browse.py`, `search_page.py`, `crud.py`, disposition report presentation | `test_code_generator_ordering.py`, existing browse/tab-cache/execution tests, `code_generation_ordering_performance.py` |
| CG-09 administration | `code_generator_routes.py`, `code_generator_administration.py` | routes tests, administration interaction tests, measured listing/type/field/counter pagination |
| CG-10 suggestions and creation paths | `number_suggestions.py`, `code_generation_access.py`, `main.py`, WebUI creation/capture/drop controls | `test_number_suggestions.py`, `test_code_generator_direct_creation.py`, `test_code_generator_file_drop.py`, creation-dialog retry tests, live copied-document conflict/recovery |
| CG-11 preview and simulation | `code_generation.py`, preview route, `code_generator_administration.py` | engine/routes tests, administration interaction tests and English/Arabic browser evidence |
| CG-12 configuration audit | canonical schema/migrations 126–127, generator routes, `code_generator_audit.py` | database/routes audit and rollback tests, `test_code_generator_audit.py`, live historical-name checks |
| CG-13 shared storage | canonical schema/migrations 126–127, `code_generation_store.py`, `creation_requests.py` | canonical/populated-upgrade comparison, database/store races, allocation/request metrics and measured plans |
| CG-14 forward adjustments | `code_generation_store.py`, adjustment route and counter dialog | store/routes tests, live reason/version/backward-rejection checks |
| CG-15 safe retries | `creation_requests.py`, `main.py`, `creation_submission.py` | concurrent replay/store/direct-creation/file-drop tests, `test_creation_submission.py`, creation-dialog retry tests |

API sources/tests are under `backend/services/api/` and its `tests/` directory;
WebUI sources and tests are under `frontend/webui/`. These paths identify code,
not additional deliverables or new requirements.

Baseline artifacts are under
`.runtime/custom-code-generators/phase0-20261126/`. Source hashes distinguish
the existing production implementation from subsequent feature changes.
Database creation and successful cleanup must be recorded for every run.

See the [phase 0 verification report](verification/custom-code-generators-phase0.md)
for the historical baselines, commands, cleanup and gates pending at that time.

The [phase 1 verification report](verification/custom-code-generators-phase1.md)
records the implemented foundation, passing focused checks, measured plans and
lock/space behavior and preserved failures. These foundation checks are combined
with the later API/UI and integration evidence in the requirement table above.

The [phase 2 verification report](verification/custom-code-generators-phase2.md)
records administration API coverage, corrected failures, query plans, cleanup
and translation preservation. UI and actual creation were later verified in
phases 3 and 5.

The [phase 3 verification report](verification/custom-code-generators-phase3.md)
records creation, provenance, retries, retained files, concurrency, native
closure protection, occupied upgrades and corrected test failures. Subsequent
settings UI, natural ordering, browser and translation evidence is recorded in
the phase 4–6 reports.

Historical phase checkpoints do not replace the later feature evidence. Use
the current status table and integrated phase 6 report for the close-out decision.

## Revision 0.6 extension

CG-02 adds All items / Untyped items only / One selected type, disjoint untyped
and named-type populations, compatible migration 127, immutable audit display
and the replacement UI selector. CG-06/10/11 require matching creation, draft,
file-drop, recommendation and hint behavior. Core changes are in the canonical
schema/migration, code_generator_routes, code_generation_store/access,
number_suggestions and code_generator_administration/audit.

Dedicated evidence is recorded in the [applicability verification report](verification/custom-code-generator-applicability-2026-11-27.md): all three populations, native simultaneous-save exclusion, every creation adapter, matching hints/recommendations, no regeneration on later type assignment, English/Arabic selector interactions, immutable applicability audit display and the populated 126-to-127 rollback/preservation check.

The expanded regression run also found and corrected the message-capture savepoint integration defect. The complete capture/direct-creation follow-up passed 59 tests, including actual validated PDF provenance, generated untyped-only numbering, capture-history failure rollback, unchanged staged files and safe retry/replay. Broader draft/applicability/type/file-drop follow-up passed 56 tests. Exact case coverage accounts for all 2,300 original API cases plus the additional PDF case, all six separately executed historical upgrades, 2,567 WebUI tests and the other maintained suites. The original 5,450-case audit retained two pre-existing unrelated failures; both outdated checks subsequently passed their affected-suite reruns. All 39 explicitly observed disposable databases were verified absent; source/policy/configuration/translation checks pass. Full-suite close-out is complete. The original failed attempts and earlier latency overruns remain preserved; the affected checks now pass without rewriting that original run.

The [28 November check repair report](verification/outdated-checks-2026-11-28.md)
records the six relocated source references, unchanged fingerprints and historical
audit upgrade test, 166 passing affected-suite tests and disposal of both test
databases. The original full-run evidence remains unchanged.

## Revision 0.7 retirement

CG-02 protects linked fields and gives retirement its own confirmation in Code
generation. CG-12 records the actor, reason and status change in the retirement
transaction. Migration 129 and the canonical schema enforce finality and preserve
historical targets and counters. The administration API and WebUI expose the
retired definition for inspection. Field edits report the names of every remaining
generator through the existing localized API error display.

The retirement cases in `test_code_generator_routes.py` cover both field
operations on record and aggregation types, disabled blockers, live replacements,
independent audit entries and conflicts with issued numbers. The database suite
covers populated upgrades, rollback and stale counter writers. The administration
interaction suite covers read-only details, counters and history in English and
Arabic. The ordering suite verifies the effect of retiring the last attachment.

On 28 November 2026, the administration, database, applicability and policy
run passed 126 cases. The final creation, file-drop, ordering, field-code and
catalogue run passed 51 cases. Three older upgrade cases across those runs
require their historical fixtures and were skipped. The populated 128-to-129
upgrade passed separately. The final WebUI, audit display and terminology run
passed 51 cases. Chrome verified confirmation, cancellation, reason validation
and read-only inspection in English and Arabic. A replacement issued FIN/20
after the retired generator issued FIN/10. The stale counter writer and audit
rollback tests passed. All nine disposable databases were dropped. Migration
129 was applied to local demo and its existing enabled definition was verified.


## Revision 0.9 Text field placeholders

| Behavior | Implementation | Regression coverage |
| --- | --- | --- |
| Field eligibility, stable type-field references, field protection and release on retirement | Migration 130, canonical schema and generator administration routes | `test_code_generator_text_sources.py` validates both resource kinds and the populated upgrade from 129. A concurrent field edit verifies the order of field and generator locks. |
| Source values and optimistic suggestions | Shared per-item renderer and creation batch. The creation dialog sends current Text inputs in the request body. | API tests cover direct creation, saved drafts with copied codes and staged files, multi-file drops, static defaults, missing or changed sources, identical-looking stale codes and manual entry. |
| Pattern editor, simulator and counter inspection | Insert a primary or selected-type field at the caret. Supply example values to view five simulated codes or inspect a counter. | NiceGUI interaction regressions exercise the selectable fields, both simulation contexts and read-only counter preview. A Chrome check selected primary and type-specific fields at the caret in English and Arabic. |

Verified locally on 30 November 2026. All 16 Text-source database/API cases passed across the fresh-schema and populated-upgrade runs. The 59 WebUI checks and 178 engine, schema and simulator checks passed. The existing database settings matrix passed all 59 tests, including 638,976 built-in configurations. The affected creation, administration, field-code and authorization suites passed. The ordinary suites skipped three historical migration cases requiring their own older fixtures. Migration 130 was tested separately on a populated migration 129 database. Each disposable database was dropped.

The English and Arabic catalogues passed reference, order, placeholder, provenance, terminology and hash checks. The three new Arabic messages are drafts for review.

Run the source-specific API and database regressions with the disposable runner:

```sh
backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py backend/services/api/tests/test_code_generator_text_sources.py -k 'not populated_129_upgrade'
```

Run the populated upgrade separately, starting from the committed migration 129 schema:

```sh
backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py --baseline-ref=1fb0c0edf781 --migration=database/migrations/130_code_generator_text_sources.sql --seed-required-reference-data --defer-migrations-to-test backend/services/api/tests/test_code_generator_text_sources.py::test_populated_129_upgrade
```

## Revision 0.10 Optional serial

The Salary Certificate regression saves a record Title generator with the exact pattern `Salary Certificate for {TYPE.EMP_NAME} to {TYPE.ADDRESSEE}`. It previews the title, creates two records and reads their stored titles and distinct record numbers. Only the record-number generator has a counter. Companion tests exercise collisions on unique record and aggregation numbers. The editor interaction test saves this pattern and checks which settings are visible in English and Arabic.

Run the creation and collision checks on a fresh disposable database:

```sh
backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py backend/services/api/tests/test_optional_generator_serial.py -k 'not upgrade'
```

The populated upgrade case, `test_130_to_131_upgrade_preserves_serials`, also checks that an administrator can remove the serial and restore it later with the previous counter intact.

On 30 November 2026 the three dedicated creation and collision checks and the populated upgrade passed on disposable databases, which were dropped after testing. All 52 affected WebUI interaction checks passed. Migration 131 was then applied to local demo. Verification confirmed that its two generator definitions and one counter were preserved. The five new Arabic messages are unpublished drafts for review.

The Chrome regression submits the live **Create record** dialog twice. It enters Aisha and Finance, checks that Title is blank before each submission, verifies both draft commits, then reloads the records from the API. The stored titles were both **Salary Certificate for Aisha to Finance**, with record numbers `R/10` and `R/20`. The runner dropped its disposable database. The English and Arabic editor tests also verify that the serial settings are grouped under a heading naming `{SERIAL}`, that removing and reinserting the token preserves edits in the open dialog, and that maximum code length is outside the group.

```sh
backend/services/api/.venv/bin/python tools/run_webui_integration.py --fixed-fixture --browser chrome --browser-scope salary-certificates
```

## Revision 0.12 Creation field guidance

The record and aggregation editors and the file-drop confirmation form use the same field guidance. A read-only preview request carries the current inputs in its body. A change of type, source value or destination invalidates the earlier preview. The input retains its manual value, and the existing number recommendation action retains its own acceptance rules.

Chrome submitted two Salary Certificate records with blank **Title** and **Delivery reference**, a required type-specific Text field. Before submission the form named the missing source, refreshed both previews after an addressee change and hid the title preview during manual entry. Reloading the records verified the same generated title and delivery reference on both and the distinct numbers `R/10` and `R/20`. Reproduce with the `salary-certificates` Chrome command above.

The affected WebUI run passed 47 checks, including English and Arabic coverage for both resource kinds and a late response after a type change. The API checks cover authorized and denied previews, missing and defaulted inputs, per-item numbering and zero counter consumption. Disposable databases were dropped after verification.

## Revision 0.13 Direct file-drop titles

For one file per record, the creation transaction checks the selected type's applicable Title binding before using the filename as a fallback. An explicit single-file title is preserved. The uploaded component retains the original filename. The file-drop API tests exercise typed, untyped, manual and missing-source cases and separate records with different addressees. The Salary Certificate Chrome regression also drops a file on the aggregation and checks the title and component filename.

On 30 November 2026, 39 affected API tests and 33 WebUI interaction tests passed. The API run excluded the historical 129-to-130 upgrade case. All five Salary Certificate Chrome checks passed. The single-file drop created record R/30 with Title “Salary Certificate for Aisha to Finance” and component filename `scan.pdf`. All disposable test databases were dropped.

## Revisions 0.14 and 0.15 Single-file drop targets

The aggregation overlay reuses the **Add record** availability check. Dropping
on the main target or the surrounding page creates an untyped record. The
smaller target opens the authorized picker, followed by the selected type’s
form. The main target reads **Create record** on its own and **Create untyped
record** beside **Choose record type…**. A quick drop with several eligible roles asks for the role. If a
generator needs a missing Title or Description, the correction form keeps
the uploaded bytes and submits the corrected input with a fresh request key.

The `salary-certificates` Chrome scope exercises both targets in English and
Arabic with a usable Salary Certificate type. It reads back each saved type,
title and component filename. It also checks cancellation in the picker and
the form, and completes a missing generator source on an untyped drop. The
`aggregation-file-drop` scope covers drops on the page background, absence of
a typed target when no type is usable, multi-file choices and physical
aggregations in both languages.

The English catalogue and canonical Arabic artifact add
`aggregation_file_drop.create_untyped`, `aggregation_file_drop.choose_type`
and `aggregation_file_drop.input_required`. The lone target reuses
`aggregation_file_drop.create_record`. The new Arabic messages passed draft
validation and were seeded to local demo for review. The missing-only seed
stored three drafts and protected 4,370 entries. No administrator export was
promoted. Running the original whole-catalogue draft generator’s wording
checks against the already curated artifact produces the same 12 findings
on HEAD and on this working tree.

Chrome signed in as a second creator with permission to add records to
the same aggregation and **See** access to Salary Certificate. The overlay
contained just **Create record**. Dropping `see-only.pdf` created an untyped
record titled **Incoming 2** without a dialog. The API separately rejected
attempts to assign a type with See-only access before writing any records.

On 30 November 2026 the two final Chrome scopes passed 13 and 7 checks.
The affected API and catalogue suites passed 77 tests, excluding the
historical 129-to-130 migration case. The WebUI and terminology suites
passed 65 tests. All database-backed runs used disposable databases and
confirmed cleanup.

### Revision 0.16 Single-file drop with one usable type

The aggregation page uses the first two authorized record type options from
the Add record availability request. One option supplies the localized name
and type ID for the second drop target. The form loads that type with Use
access, displays its fields and previews, and waits for confirmation. With
two options the target opens the existing paginated picker.

The `salary-certificates` Chrome regression drops files on the main target
and the surrounding page with zero, one and multiple usable types. It checks
the saved type, Title and original filename. It also exercises cancellation
in the picker and form, a See-only type alongside a usable type, and a type
with no fields that still requires confirmation. The interaction tests cover
role selection, localized type names and loss of Use access before review.

On 30 November 2026, Chrome passed all 23 Salary Certificate checks, seven
aggregation file-drop checks and seven creation-button checks. The named
target also displayed a long type name while keeping the main target wider.
All 73 WebUI interaction and terminology tests and both targeted API and
catalogue tests passed. Each database-backed run used a new disposable
database and confirmed cleanup.

The English catalogue and canonical Arabic artifact gained one key,
`aggregation_file_drop.create_typed`. The missing-only seed stored the new
Arabic draft in local demo for human review and protected all 4,373 existing
translations. No administrator export was promoted.


## Revision 0.18 · Primary-field precedence

Migration 133 retains the unique indexes for identical bindings. Creation, binding discovery,
number suggestions and live previews all select one enabled generator per field using
`EFFECTIVE_GENERATORS_SQL`. Selected type wins for that type, Untyped items only wins for
a blank type, and All items serves the remaining cases.

The [applicability tests](../backend/services/api/tests/test_code_generator_applicability.py)
cover the two resource kinds, identical-scope races, losing preview IDs, paging, counters,
occupied numbers, stale accepted suggestions and a populated upgrade. The
[administration interactions](../frontend/webui/interaction/tests/test_code_generator_administration.py)
exercise the **Applies to** information button in English and Arabic.


The final isolated applicability matrix passed 46 cases. The populated migration 132
rehearsal passed, including preservation of existing rows and continuation of the
general counter before introducing an override. All six fresh-install and incremental
migration checks passed. Chrome verified keyboard opening, sample text, reading
direction and closing the actual settings guide in English and Arabic. The separate
creation-screen browser run passed in both languages on retry after a timeout saving
the language preference in its first run.

With 128 enabled type overrides plus one All items generator, two complete binding
requests on the shared local host took 54 ms (typed) and 23 ms (untyped). Eight typed
creations in the concurrent test took 112–1,149 ms each. The mixed batch, including
a configuration edit, forward adjustment, manual number and search, completed in
1.461 s. The general counter retained its previous value during that batch.

The broader generator API run passed 280 tests and skipped four older upgrade-only
cases. The WebUI administration, file-drop and audit suite passed 87 tests and
the number-control suite passed 10. The engine, settings-matrix and canonical
schema suite passed 180. Catalogue coverage, artifact hash, placeholder and
provenance checks passed for all 4,384 entries. The Arabic terminology checker
still flags the existing published search-result-limit description, which omits
aggregation and record filters. All 4,381 pre-existing catalogue entries were
preserved. The three new precedence help entries are generated Arabic review drafts.

The final broad-search gate ran after the generator regressions on the shared
local PostgreSQL 18.4 host. It used 51,003 aggregations, 153,009 records and
306,018 chunks, three rounds and 30 seconds after maintenance without a search
warm-up. All 1,566 measured requests passed correctness checks and the three-second
target. Median response time was 0.150 s, p95 was 0.416 s, and the maximum was
2.591 s for the broad combined Global Search matching all 204,012 visible resources.
The harness dropped its database. The local report and per-query evidence are in
`.runtime/custom-code-generators/precedence/`.
