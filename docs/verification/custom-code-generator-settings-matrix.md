# Custom code generator settings regression matrix

29 November 2026 · Specification requirements CG-01–07 and CG-11.

The figures below record the November run. From specification revision 0.20,
both resources have ten target and applicability combinations each. The updated
matrix exercises those 20 combinations. Separate regressions check rejection of
both primary location targets and continued use of their values in aggregation
patterns. See [revision 0.20 coverage](../custom-code-generators-implementation-traceability.md#physical-location-fields--revision-020).

## Configuration coverage

The tests exercise the same configuration validator used by the administration API, with actual type and Text field definitions in PostgreSQL. For every accepted configuration, they compare the complete formatted code with independently specified placeholder values. For every rejected configuration, they verify which setting is invalid.

| Resource | Eligible primary Text fields | Target and applicability combinations | Accepted and rendered | Correctly rejected | Total |
| --- | --- | ---: | ---: | ---: | ---: |
| Record | Record number, title, description | 10 | 164,000 | 81,760 | 245,760 |
| Aggregation | Aggregation number, title, description, assigned location, current location | 16 | 274,208 | 119,008 | 393,216 |
| **Total** | | **26** | **438,208** | **200,768** | **638,976** |

Each primary field is tested for all items, untyped items only, and one selected type. Each resource also has a user-defined Text field tested on its defining type. Each of the 26 targets is crossed with four counter scopes, three reset choices, enabled and disabled, and all 1,024 subsets of the ten optional placeholders. Every pattern contains the required serial placeholder. The invalid combinations include monthly resets without a year and month and classification-scoped unique numbers missing the classification or scheme code.

The categorical coverage is exhaustive for **the ten optional built-in placeholders**. Revision 0.9 also accepts user-defined field codes. Their coverage is recorded in the [Text source verification](../custom-code-generators-implementation-traceability.md#revision-09-text-field-placeholders). An administrator can also vary literal text, token order and repetition, names, field identities and numeric values. The tests use examples and boundaries for those inputs. The 638,976 cases use start 9, increment 10 and width 3.

## Creation and counter coverage

- **624 settings through HTTP.** For each target, applicability, scope and reset, save an enabled generator, create two items, disable the generator and try another creation. Check the complete code, counter identity, period and last serial. Check whether each setting matches an untyped item, the selected type and a different type. Freeze the clock at a UTC date that falls in the next month in the configured working timezone.
- **936 direct creation requests.** The 624 enabled requests must return the expected codes ending in 09 and 19. After disabling, 168 creations with an optional target must leave it blank. The other 144 lack a required number or title and must fail. All 312 disabled cases must preserve the counter.
- **Stored counters.** Exercise the shared creation batch with two real parent aggregations, classifications and owning units. For each applicable field, counter scope and reset, compare the non-consuming preview with the value allocated across nine placements. The placements include returns to the first scope, month and year changes, and January in two years. This checks 2,808 field allocations, including simultaneous generation of primary and type-specific values.
- **13,500 simulations.** Cross all five scenarios, four scopes and three reset choices with five starting values (0, 1, 9, 10 and 10³⁵), three increments (1, 10 and 10²⁰), five padding choices (unset, 0, 1, 2 and 4), and three length limits. For 9,000 simulations the longest output fits exactly or has one spare character. Compare all five full codes, raw serials, dates, scope identities, period starts and reset indicators. The other 4,500 simulations must report that the maximum length was exceeded by a sample.

The HTTP cross-product uses direct record and child aggregation creation. The earlier draft, root aggregation, file-drop, concurrency, and retry coverage is recorded in the [phase 3 verification report](custom-code-generators-phase3.md).

## Reproduce

From the repository root, run the following local commands. The PostgreSQL runner creates a uniquely named database from the current schema and drops it after pytest exits.

```sh
PYTHONPATH=. backend/services/api/.venv/bin/python -m pytest -q \
  tools/tests/test_code_generator_settings_matrix.py tools/tests/test_code_generation_engine.py

backend/services/api/.venv/bin/python tools/run_disposable_acl_tests.py \
  backend/services/api/tests/test_code_generator_settings_matrix.py
```

## Run notes

The first HTTP run had 26 failures in the test's date check. It queried a nonexistent `created_at` column. The corrected test fixes the generation instant and checks the expected working-timezone date directly. The first stored-counter run had six fixture failures because the second classification lacked a retention rule. The corrected fixture supplies that rule before creating its root aggregation. Both corrections are confined to the tests.

**Final result.** All 120 new pytest cases and 72 existing engine cases passed, with zero skips and zero outstanding failures. The configuration and HTTP run passed 53 cases in 223.16 seconds. The additional stored-counter run passed six in 26.47 seconds. The strengthened inventory and required-field error checks passed all 13 affected cases on rerun in 53.15 seconds. The engine run passed 133 cases in 1.04 seconds. Reruns are counted once. The database runs emitted two test-client dependency deprecation warnings.

Each database run used the disposable runner. Its logs confirmed creation and successful drop for every database below, including both initial failing runs. All names used the prefix `erms_messaging_test_acl_`.

| Run | Database suffix |
| --- | --- |
| Initial HTTP test | `07247c50bd4146cda2d81af514ab849a` |
| Corrected HTTP smoke test | `d038d235a3304d0693dc340bf11a94fa` |
| Configuration and HTTP matrix | `6345c42d30c443edb2af9637c942c56d` |
| Initial stored-counter fixture | `5402b38bc9dc43a5be7f12df5b2bbc43` |
| Corrected stored-counter matrix | `b1f2493117d84648958b597bfe2f75b6` |
| Inventory and required-field error rerun | `3014734fe1ea48bf9b97beb6fa88bc11` |
