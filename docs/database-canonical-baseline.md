# Canonical database baseline

`database/schema.sql` defines the complete **current structure** of a new
PostgreSQL 18 database. Each function has one final definition. Tables contain
their current columns and checks; the later constraint, default, ownership and
ACL statements attach final objects in dependency order. They do not replay
older versions, transform existing application rows or invoke migrations.
The file has one transaction and refuses PostgreSQL installations without the
required built-in Arabic text-search configuration.

## Fresh installation

Create the empty database with explicit locale settings first. **ICU `ar` with
UTF-8** is recommended for Arabic-primary, Arabic/English Wathiq deployments.
The [collation guide](database-collation.md) contains the creation/inspection
commands, measured libc differences, `ar` versus `und` rationale and conversion
checks. Provider selection is outside the canonical DDL. Existing databases and
local volumes retain their locale until an operator deliberately rebuilds them.

The fresh installer reads eight SQL files in order.

1. `database/schema.sql` defines the current objects.
2. `database/seeds/000_required_reference_data.sql` sets the initial values
   for settings, languages, security levels, permissions, profiles, dependencies
   and the protected service role.
3. `database/seeds/messaging.sql` installs the standard messaging privileges.
4. `database/seeds/hold-notification-producers.sql` registers two legal hold types.
5. `database/seeds/disposition-notification-producers.sql` registers five disposition types.
6. `database/seeds/physical-request-notification-producers.sql` registers 22 physical request types.
7. `database/seeds/space-wizard-notification-producers.sql` registers six Site types.
8. `database/baseline.sql` records the upgrade versions that the schema includes.
   It runs no historical migrations.

Run `tools/initialize_database.py` with the API Python runtime. It checks the target
and runs all eight files in one transaction. The baseline consumes the temporary
installation marker. Python, the SQL output for `psql`, Docker and local setup
use the same transaction. See the [installation commands](../database/README.md#new-database)
and [optional activation during administrator setup](../database/seeds/README.md#notification-installation).

Fresh seed events use source `seeding`. The previous schema created a mixture
of seed, database and migration audit rows while replaying its construction
history. Fresh installations now audit the final reference-data inserts with
seed provenance; that old construction history is not copied. Actual existing
audit history is not changed. Fresh database UUIDs and initialization timestamps
are independently generated, as before.

Existing databases and historical migration files are unaffected. Upgrade them
with the migrations newer than their installed baseline; never replay older
files just because a fresh baseline did not list every historical marker.
Never run the fresh installer on an existing database.

## Maintaining the canonical files

For a structural change, edit the existing final definition in `schema.sql`
and add an independent migration for existing databases. Do not append an older
object followed by `CREATE OR REPLACE`, `DROP`, repeated column changes or data
repairs. Change the required reference seed only when fresh-install defaults
change. Keep the included-version list in `baseline.sql` current. Schema creation
must never invoke either a seed or a migration.

Run the migration regression tests locally whenever a migration changes. The tests build disposable databases from the current installer and from the released pre-type revision, apply subsequent migrations in order, and compare the resulting schemas. They check each full receipt name against the released list plus newer migration filenames, preserving intentional historical gaps. They also verify rollback after a receipt failure through both Python and `psql` and confirm that an older schema with empty history is rejected. With PostgreSQL 18 clients on your PATH, run the following command.

```sh
backend/services/api/.venv/bin/python -m pytest -qs tools/tests/test_fresh_database_install.py tools/tests/test_canonical_schema.py tools/tests/test_canonical_schema_verifier.py
```

For a migration that leaves the schema dump unchanged, add `database/tests/migration_checks/<migration-name>.after.sql` containing a query that returns one true boolean for the expected data change. An optional `.before.sql` can seed representative pre-upgrade rows. The same mechanism can verify data changed by a structural migration. The privilege-grant check for migration 120 is an example. [Regression gate](../tools/tests/test_fresh_database_install.py)

The seed is not a dump of a development tenancy: it contains no users,
organization hierarchy, records, aggregations, credentials or environment values.
Its sole role row is the existing protected platform text-indexer role.

## Verification

`tools/tests/test_canonical_schema.py` rejects top-level data repairs,
replacement definitions and multiple transaction blocks. SQL function bodies
remain opaque to that check: normal application DML inside a function is allowed.

The current parity gate uses an independent full backup of a migration-built
database. It does not use another fresh schema as the reference:

```bash
backend/services/api/.venv/bin/python tools/verify_canonical_schema.py \
  --reference-archive /private/path/migration-built-database.dump \
  --pg-dump /path/to/postgresql-18/bin/pg_dump \
  --report /tmp/canonical-schema-migration-parity.json
```

The verifier owns two uniquely named disposable databases. It restores the full
reference archive into one, builds the current schema in the other and restores
the same archive's data into it, then drops both on success or failure. It reads
the archive's explicit encoding, locale provider and locale options before
creating either database. It never inherits an unintended provider from
`template0`. Restore diagnostics containing private data stay under gitignored
`.runtime/canonical-schema-verification/` with restricted file permissions.

The schema comparison preserves object names, visible column ordering, function
bodies, grants, constraints and indexes. PostgreSQL reparses CHECK and
trigger-WHEN expressions through temporary views to normalize its own flattening
of associative Boolean expressions; it does not discard parentheses blindly.
Exact typed row fingerprints include every application table, audit history,
timestamps, settings, database identity and operational tables. All sequence
states must also match. Both databases use the same backup snapshot, so ongoing
heartbeats and credential-use updates in a running source cannot create false
data discrepancies. It verifies that restore-time trigger disabling was undone.

Internal dropped-column slots, object OIDs, physical storage layout and query
statistics are not logical schema definitions. A clean schema does not recreate
obsolete columns to reproduce that history. The fresh reference seed is tested
separately through fresh-install API regressions; archive restores already
contain reference rows and must not run the seed over them.

On 28 October 2026 the final definitions were aligned with the approved
migration-built database: 29 CHECK names, visible column order in `org_units`,
`roles` and `users`, and 17 function bodies. The source contract is protected by
tests comparing those bodies and names with their independent migration files.
See [the discrepancy correction report](verification/canonical-schema-discrepancies.md).

The initial 27 October consolidation gate compared with the previous canonical
Git schema. That established preservation of the old file, but did not detect
its pre-existing drift from the migration path. Its report remains historical
evidence, not the current parity gate. An explicit `--reference-ref` mode is
available for historical comparisons and requires explicit `--locale-provider`
and `--locale` values; it is not a substitute for the migration-built archive.

Historical upgrade tests read their predecessor fixture through
`tools/historical_schema.py`; they must not slice migration fragments from the
current canonical file. Shallow CI checkouts need the pinned commit available.
The normal disposable API runner installs all three current files before its
feature fixtures. Regression shards have separate databases and never share
mutable test data or use a persistent development database.

## Earlier development re-baseline

The 21 September 2026 development re-baseline and its gitignored backups predate
this consolidation. This cleanup does not restore, rename or upgrade any
persistent database. After a deliberately authorized data-only restore, the
existing `database/seeds/002_reconcile_governed_resource_catalogue.sql` remains
the explicit catalogue-reconciliation path; the fresh reference seed is not a
replacement for that workflow.
