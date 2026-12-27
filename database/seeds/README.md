# ERMS seed data

Seed scripts create reference, demonstration, or load-test data.
`000_required_reference_data.sql` installs the required built-in defaults for a
new canonical database; it is not optional and must run before the API starts.
It refuses an already initialized reference catalogue. The fresh installer
also runs `messaging.sql` and all four files for notification registration.
Other seeds are optional unless specified below. They
are not schema migrations and must not insert rows into `schema_migrations`.
Apply them explicitly with `psql`, after the canonical schema and required
migrations have been installed.

Every event-history row produced by a canonical seed uses source `seeding`.
The source `migration` is reserved exclusively for genuine database upgrades.

## Generated Arabic UI-translation drafts

Apply the approved Phase 6 Arabic draft artifact explicitly with:

```bash
PYTHONPATH=. backend/services/api/.venv/bin/python \
  database/seeds/004_seed_generated_arabic_ui_translations.py \
  --database-url "$DATABASE_URL"
```

The utility accepts `--database-url` and otherwise falls back to `DATABASE_URL`.
It synchronizes the application-owned message
definitions, validates every generated translation, and replaces only untouched
Arabic `source_copy` rows. It is idempotent: later runs protect generated,
manual, imported, reviewed, and published values. It reports stored, protected,
and failed counts and exits unsuccessfully if any artifact entry fails. The API
does not invoke this seed during startup.

The seed program is deliberately independent of individual translation keys.
During future Agentic-AI WebUI development, the agent updates the authoritative
English catalogue and `frontend/webui/i18n/messages.ar.generated.json` in the
same code change: adding Arabic drafts for new keys, regenerating materially
changed entries, and removing entries for safely removed definitions. It also
refreshes provenance and hashes and runs completeness, stale-key, placeholder,
terminology, and Arabic-quality checks. Operators rerun this unchanged utility
to apply newly eligible drafts; it never silently overwrites existing generated
or administrator-managed database values.

The canonical classification-scheme seeds are:

- `002_seed_ewa_functional_classification_scheme.sql`, formerly introduced by
  migration 021; and
- `003_seed_general_classification_scheme.sql`, formerly introduced by
  migration 024.

The historical 021 and 024 files remain under `database/migrations/` because
existing databases may already record those exact migration identifiers.
Keeping them preserves deployed migration history. New environments should
use the canonical seed scripts above when optional example schemes are wanted.

Both canonical scripts are transactional, reject an existing scheme with the
same code or title, and do not read or write `schema_migrations`.

## USCR-SHJ Arabic demonstration records

After importing `examples/fileplans/mutamathilah.xml`, create the deterministic
Arabic demonstration dataset with:

```bash
backend/services/api/.venv/bin/python database/seeds/seed_uscr_shj_arabic_demo.py \
  --database-url "$DATABASE_URL"
```

The utility creates 400 classified aggregations, 1,600 records, and 3,199
stored digital components selected by subject from the bilingual sample corpus.
Exactly 40 aggregations and 160 records are Vital. The operation is
transactional, uses audited `seeding` provenance, and is idempotent only when
the existing reserved dataset exactly matches the deterministic plan and its
source manifest. Partial or conflicting data causes a safe failure.

Aggregation numbers use
`<terminal-classification-code>/<2026>/<classification-local-serial>`. Record
numbers use `<parent-aggregation-number>.<aggregation-local-serial>`. Databases
that received version 1 of this seed can be reconciled transactionally with:

```bash
backend/services/api/.venv/bin/python \
  database/seeds/reconcile_uscr_shj_demo_numbering.py \
  --database-url "$DATABASE_URL"
```

## GCS classification-tree load data

`001_seed_gcs_aggregation_tree_load_data.sql` creates a deterministic dataset:

- 100 root aggregations distributed across GCS terminal classifications other
  than `GCS-01.01.01`;
- 300 records distributed across those aggregations;
- 75 root aggregations governed specifically by `GCS-01.01.01`; and
- 100 records distributed across those focused aggregations.

The script is transactional and refuses to run when its reserved
`GCS-SEED-` identifiers already exist.

```bash
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 \
  -f database/seeds/001_seed_gcs_aggregation_tree_load_data.sql
```


## Messaging privilege catalogue

The fresh installer includes [messaging.sql](messaging.sql). For an existing
database without the messaging privileges, run it after migration 033.
The seed is idempotent and records catalogue events with source `seeding`.
It grants `messaging.user_messages.exchange` only to `ALL_PRIVS` by default,
and grants `messaging.monitor` and `messaging.notifications.administer` to
`ALL_PRIVS` and `SYS_ADMIN`. Other profiles require explicit administration.
The schema and upgrade migration do not invoke this seed.

### Notification installation

Use the [fresh installer](../README.md#new-database) for an empty database.
Run the commands from the repository root. Set `DATABASE_URL` to the same
database for installation and administrator setup. Check the database name
before each command.

#### New database

The installer registers all 41 types in **Messages → Notification Administration**.
The installer sends no messages and creates no users or configuration versions.
All types start inactive. The Python installer and its SQL output use the same files.

| Category | Types | Option for first administrator setup | Standard templates |
| --- | ---: | --- | --- |
| Legal holds | 2 | `--activate-hold-notifications` | [English and Arabic](hold-notification-templates.json) |
| Disposition | 5 | `--activate-disposition-notifications` | [English and Arabic](disposition-notification-templates.json) |
| Physical requests | 28 | `--activate-physical-request-notifications` | [English and Arabic](physical-request-notification-templates.json) |
| Site hierarchy and transfers | 6 | `--activate-space-wizard-notifications` | [English and Arabic](space-wizard-notification-templates.json) |

Use any combination of these options. Give the name of the responsible team
once. To leave all categories inactive, omit all four options and the owner.
This example activates all categories.

```sh
backend/services/api/.venv/bin/python -m backend.services.api.manage_auth bootstrap \
    --name "Bootstrap Administrator" --email bootstrap@erms.local \
    --activate-hold-notifications --activate-disposition-notifications \
    --activate-physical-request-notifications --activate-space-wizard-notifications \
    --operational-owner "Archive operations"
```

The command checks the new administrator's notification privilege.
It validates and publishes each template in English and Arabic.
If you enable all categories, check for 41 active types and 82 published
templates. A failure rolls back the account and all activations.
Correct the cause and repeat administrator setup. The registered types stay
in the database. The temporary password appears only after success. Keep it private.

#### Existing database

Do not repeat database creation or first administrator setup.
After the required upgrades, check the [messaging privileges](#messaging-privilege-catalogue).
Replace `USER_ID` with the numeric ID of an active person who has
`messaging.notifications.administer`. Include this command in deployment to
register all missing types and keep all activation settings.

```sh
backend/services/api/.venv/bin/python -m tools.configure_notifications \
    --administrator-id USER_ID --register-only
```

To register all types and activate selected categories, use this command instead.
Repeat `--feature` for each category. Use `hold`, `disposition`,
`physical-request` or `space-wizard`. This example activates two categories.

```sh
backend/services/api/.venv/bin/python -m tools.configure_notifications \
    --administrator-id USER_ID --feature disposition --feature physical-request \
    --operational-owner "Archive operations"
```

With `--register-only`, an explicit `--feature` limits registration to that
category. The previous command `tools.configure_hold_notifications` still
accepts its original options. Its default category is `hold`.

The utility checks the registered contracts. It activates only types without
a saved version. It keeps active and disabled versions, drafts, custom text
and owners. Each command uses one transaction. An error cancels all changes
in that command. Each installation event has source `seeding`.
If another enabled language needs translations, use **Notification Administration**
to review and publish all required translations. Use the same page to update
existing templates. API startup checks registrations and makes no changes.

### Physical request notifications

Use the [category option](#notification-installation) for the 28 types.
Activation gives no approval authority. Each message explains the event and
the next action. The request card shows only details the reader can access.
[Grouped delivery](../../specs/physical-records-and-space-management.md#grouped-physical-request-notifications)
keeps the existing placeholders and template versions. No new activation is necessary.

### Legal-hold notification producers

Use the [category option](#notification-installation) for the two types.
See the [deployment guide](../../docs/deployment.md#built-in-legal-hold-notifications)
for the delivery rules.

### Add a notification type

1. Define the event, audience, data and tests in the feature specification.
2. Add its Python definition and its entry in the category registration file.
   Use `ON CONFLICT` to keep local settings. Supply an upgrade for a changed contract.
3. For a new category, add one entry to the [shared catalogue](../../backend/services/api/messaging/notification_catalogue.py).
   Use `<category>-notification-producers.sql`. Set `bilingual` to true only
   with a complete `<category>-notification-templates.json` file.
   The registry, installer and deployment commands use the same entry.
4. Provide a subject and a body in each language for each supported type.
   Explain the event and the next action. Use only approved placeholders.
   Keep restricted details behind access checks.
5. Update the expected counts and the [installation tests](../../tools/tests/test_fresh_database_install.py).
   Test registration, separate activation, combined activation, repeat
   deployment, failure recovery and message delivery.

The test producer in `tools/notification_preview.py` requires a disposable
messaging test database. Do not register it for production.
