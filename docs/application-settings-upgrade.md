# Application settings upgrade (Disposition Phases 2–6)

For the complete current installation/050–070 rollout, use
[the Phase 24 colleague runbook](disposition-rollout.md). The sections below
retain the detailed settings foundation/cutover semantics.

The shared registry/API/schema is Phase 2, Settings UI is Phase 3, and general
application/WebUI consumer cutover and reviewed migration/readiness are Phase 4.
Content/authentication consumer cutovers are Phase 5. Search/indexing cutover and final deployment reconciliation are Phase 6; actual
disposition operations and document delivery remain later phases.

## Database and API deployment

For a new empty database, run `backend/services/api/.venv/bin/python tools/initialize_database.py`. For an
existing database already current through migration 049, inspect
`schema_migrations`, back up through the established deployment procedure, and
apply the missing upgrades in order:

```sh
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/migrations/050_application_settings.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/migrations/051_database_indexing_policy.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/migrations/052_application_settings_reference_audit.sql
backend/services/api/.venv/bin/python -m pip install -r backend/services/api/requirements.txt
```

Migration 050 adds missing settings defaults without importing `.env`, preserves
existing configured rows, and grants `app.settings.manage` to System Administrator
and the existing All Privileges compatibility profile. It can be rerun safely.
Settings provenance and per-database/per-key completion support the explicit
reviewed legacy migration below. Deploying code or applying schema 050 alone
does not mark an existing database's legacy migration complete.

Migration 052 extends the existing Settings audit trigger. Scheme and destination
events retain their numeric `old_value`/`new_value`, and add `old_reference` and
`new_reference` snapshots containing `id`, `code` and `title`. Null selections
have null snapshots. It reuses `event_reference_identity` and takes the snapshot
in the same transaction as the setting update. Later renames or deletion cannot
change the stored event. Existing events are immutable and are not backfilled
from today's names. It is safe to rerun and changes no configured settings.
Applying this trigger-only correction to a database already current through 051
requires no application restart or environment/translation change.

Restart API processes after deploying the code/schema/dependency changes. API
startup validates the complete settings registry. Missing or invalid rows fail
startup; unset optional disposition/email values and an unset encryption key
allow startup. Existing private environment assignments remain intact.

## SMTP encryption key

SMTP host, port, security, authentication, username, password, sender, reply-to,
and timeout are database settings. Only `APPLICATION_SETTINGS_ENCRYPTION_KEY`
belongs to the API deployment environment. Its default is unset. A valid key is
required to replace or resolve an SMTP password; ordinary settings remain usable
without it. The password is stored as authenticated Fernet ciphertext, bound to
its database identity and setting key. Public reads expose only whether it is set.

For local development, append a securely generated key only if the private `.env`
does not already define it:

```sh
backend/services/api/.venv/bin/python -m backend.services.api.application_settings_secret --init-local-key
```

The command never displays a key, changes existing assignments (including empty
ones), or imports business settings. Newly created files use mode 0600; existing
file permissions and bytes are preserved. The current workspace's missing key
has been initialized using this command.
An existing empty or invalid assignment must be configured deliberately; this
helper preserves it. Templates leave this optional setting commented out so
local reconciliation does not insert an empty assignment before initialization.

In production, supply a URL-safe base64 encoded 32-byte Fernet key through the
API process's shell/service environment. That environment takes precedence over
local `.env` (`load_dotenv(..., override=False)`). Supply the same key to all API
instances serving the same logical database, retain it securely with database
backups, and restart API processes after environment changes. Do not generate
independent keys for those instances. Preserve the existing key for saved
credentials: replacing the key alone cannot decrypt or re-encrypt them. No key
file setting, SMTP-password environment variable, or database key storage is added.

The key is documented in `.env.example` and the authoritative
`backend/services/api/deploy/api.env.example`; `.env.example.api` is regenerated
with `python3 tools/sync_api_env_template.py`. WebUI and text-indexer templates
do not consume the API key and are unchanged.

## Protected API

Authenticated people with `app.settings.manage` can read and update
`GET/PUT /api/v1/application-settings`. The API returns the 51 registered settings
with explicit categories, translated published labels/descriptions (English
fallback), validation metadata, versions, provenance, defaults/effective values,
and secret set-state. Infrastructure settings are excluded.

PUT requires a nonblank `X-Change-Reason` and a `changes` array with `key` and
`expected_version` for every submitted row. Provide `value` for a non-secret
replacement, `secret_value` for a password replacement, or `clear_secret: true`
to clear it. Omit the replacement field to retain a related value while checking
its version. Destination edits submit the scheme and both classifications;
SMTP edits submit all ten SMTP rows. Unrelated settings can be saved separately.
The proposed group, versions, audit evidence, provenance, and migration completion
commit atomically. A stale version returns 409; invalid groups return 422; an
unavailable encryption key during replacement returns a safe 503 without inputs.

When the stored SMTP port is unset, the effective port follows security mode:
587 for STARTTLS or 465 for implicit TLS. An explicitly configured port remains
unchanged when security mode changes. Authentication enabled requires both a
username and a protected password; incomplete optional send configuration blocks
server-side email capture and does not prevent startup.

General non-secret snapshots have a 30-second TTL measured from successful load
completion, keyed by database connection identity within each API process. A lock
serializes refresh. Successful saves invalidate the updating process after commit;
other instances expire normally. A failed refresh logs only its failure type and
can retain its last fully validated snapshot. No identity/language rendering or
password/ciphertext enters that cache. Job, artifact, and email capture helpers use
a separate current committed read with no cache fallback and retain one immutable
configuration for the operation. Later phases connect them to their workflows.

## Phases 4–6 reviewed legacy migration

Stop the affected services before this upgrade. Apply the required schema upgrade
first; then run the API Python interpreter from the repository root. Set
`DATABASE_URL` to the **one intended database**, or pass the same explicit
connection value on every command. Keep connection credentials private.

```sh
backend/services/api/.venv/bin/python tools/migrate_application_settings.py \
  --preview --database-url "$DATABASE_URL" --source-env .env \
  --plan /tmp/erms-settings-review.json

backend/services/api/.venv/bin/python tools/migrate_application_settings.py \
  --apply --database-url "$DATABASE_URL" --source-env .env \
  --plan /tmp/erms-settings-review.json --actor-user-id 123 \
  --reason 'Reviewed general, WebUI, content and authentication legacy configuration'

backend/services/api/.venv/bin/python tools/migrate_application_settings.py \
  --check --database-url "$DATABASE_URL" --source-env .env
```

Replace `123` with an existing active person who currently holds
`app.settings.manage`. Preview is a read-only database transaction. Its JSON lists
only the 34 active registered non-secret settings, their current/proposed values,
versions/provenance, validation/conflict codes, logical database identity and
obsolete source keys. It never contains the complete source file, deployment
credentials or an invalid raw value. The plan file must be new; choose another
filename when making a revised preview. The source file is never overwritten,
including when a plan path accidentally names that source file.

The original Phase 4 inventory is `DEFAULT_WORKING_TIMEZONE`,
`DEFAULT_ROOT_AGGREGATION_MEDIUM`, `REVIEW_WARNING_WINDOW_DAYS`,
`DASHBOARD_FAVOURITE_ITEM_LIMIT`, `DASHBOARD_RECENT_ITEM_LIMIT`,
`DASHBOARD_RECENT_DAYS`, `DASHBOARD_REVIEW_PREVIEW_LIMIT`,
`CLASSIFICATION_RECENT_SELECTION_LIMIT`, and `USER_DETAILS_SESSION_LIMIT`.
Only these entries are considered; other legacy groups await their owning phase.

Resolve every issue explicitly before applying. Correct an invalid source entry
and make a new preview, or add `--keep-database KEY` to that new preview to retain
its validated database value. For a configured-value conflict, use
`--keep-database KEY` or `--use-legacy KEY` in the revised preview. The latter
uses the ordinary governed update function before marking completion, in the
same transaction, with current authorization, reason and migration audit source.
It never silently overrides an administrator's configured default.

Apply locks the active rows in stable order and rebuilds the reviewed plan. A
changed target, source meaning or unfinished row/version requires a new review.
All values, events and per-key completion commit together. Missing source values
use canonical defaults only for untouched rows and retain configured values.
Completed keys ignore later source edits and ordinary Settings versions; reruns
never reimport them. The same migration identity tracks future additional keys
separately. Verify values before removing obsolete entries manually, and retain
source entries until every intended database has migrated.

`run-local-stack.sh` performs the read-only check before any affected service or
worker starts or is reused. Incomplete migration reports the selected database
and preview/apply invocations, then exits; a failed/unreachable state check also
exits. It never imports on startup. API startup rejects an incomplete **upgrade**
database independently. A fresh canonical installation with no applicable legacy
entries needs no import; local fresh databases with explicit legacy entries still
require a reviewed initialization for those entries.

The nine consumer values are now read only from the API's validated cache.
Ordinary bootstrap, Dashboard and favourites responses include the finite page
configuration; dialogs/user details can use one authenticated bounded
`GET /api/v1/application-configuration` response. It contains only those nine
non-secret values, has no administration mutation authority, and exposes no
SMTP, deployment or encryption-key data. Saved personal timezones continue to
win; only API-marked fallback timezones follow a changed shared default.

The WebUI has no settings TTL or persistent business-settings copy. Its transient
page values refresh from ordinary API responses or dialog/page entry; remembered
locale metadata excludes the configuration dictionary. Session requests return
their effective page size, keeping offsets and controls consistent after changes.
Existing transport bounds remain: recent-classification windows at most 20,
review/session windows at most 50, and Dashboard recent-activity requests at most
50. Configured positive limits are maxima; they do not authorize a full download.

All nine keys were removed from relevant checked-in templates. The authoritative
API template was synchronized to `.env.example.api`; WebUI and root templates
were reconciled, while text-indexer templates contain no affected consumers.
Existing private `.env` values remain intact. Restart services to load the new
code after the reviewed migration; subsequent setting edits need no restart.

## Phase 5 extension of the same migration

The active command now includes all seven content keys in section 5.2 and all
eight authentication/session keys in section 5.3, in addition to the original
nine general/interface keys. Apply a **new preview from this code version**
before starting upgraded API or cleanup workers. Existing completion markers
for Phase 4 keys are retained; those keys never reimport later environment edits.
New content/authentication keys require review independently. Configured rows,
including explicit default values, remain preserved or require a conflict choice.
Boolean legacy values accept true/false, 1/0, yes/no and on/off case-insensitively;
invalid values require an explicit decision. The source file remains untouched.

The content keys are MAX_UPLOAD_SIZE_BYTES, CONTENT_SEGMENT_SIZE_BYTES,
CONTENT_SEGMENT_CHECKSUMS_ENABLED, CONTENT_UPLOAD_SESSION_TTL_SECONDS,
CONTENT_CLEANUP_INTERVAL_SECONDS, DOCUMENT_CONVERSION_TIMEOUT_SECONDS and
MAX_RENDITION_SIZE_BYTES. Authentication keys are AUTH_SESSION_IDLE_MINUTES,
AUTH_SESSION_ABSOLUTE_HOURS, AUTH_LOCKOUT_ATTEMPTS, AUTH_LOCKOUT_MINUTES,
AUTH_PASSWORD_MIN_LENGTH, AUTH_SESSION_RETENTION_DAYS,
AUTH_SESSION_CLEANUP_INTERVAL_SECONDS and AUTH_SESSION_CLEANUP_BATCH_SIZE.
These 15 obsolete entries were removed from root and API environment templates.
WebUI/text-indexer service templates do not consume them and require no change.
No new environment variable or schema migration is required. Existing private
values remain intact until an operator deliberately removes obsolete entries.

## Phase 6 final consumer migration

Use a new preview from this code version: ten search/indexing keys now extend
the same migration to **34** active keys. All earlier completed keys remain
protected. `WEBUI_FULL_TEXT_SEARCH_ENABLED` is reported as obsolete when present
but is never imported or given a database row. The API's existing legacy
`FULL_TEXT_SEARCH_ENABLED` value is the migration source for the shared feature.
Configured database defaults/conflicts and invalid values use the same explicit
review/decision path. Settings labels/categories are supplied by the API registry,
with no prefix-based grouping.

Migration 051 makes direct PostgreSQL indexing writes consult the saved scheduling
value when no explicit API session context exists. It replaces one function and
records schema version only; it does not rewrite content/settings or import files.
Apply 050 first where missing, then 051 on existing databases. Initialize a new
empty database from the latest self-contained schema alone. Preview/apply/check
while affected services are stopped; restart API/WebUI/maintenance to load code.
After deployment, runtime edits converge within 30 seconds without restart.

Indexing maintenance one-shot commands use a fresh validated snapshot. Cleanup
watch passes re-evaluate cached interval/history/batch/credential policy. Explicit
CLI options remain invocation overrides. Upgrade workers/API reject incomplete
migration. Fresh no-legacy defaults keep scheduling/search disabled; deliberate
operational enablement follows the quality/readiness procedure in deployment.md.

All database keys and the duplicate WebUI flag are removed from environment
examples and local bootstrap assignments. Messaging settings retain their
separately approved deployment ownership; all text-indexer process/extraction
settings remain environment-owned. Private environment files are preserved by
both migration and append-only local reconciliation. Operators may deliberately
remove reported obsolete entries after successful validation; code never removes
them automatically. See configuration-authority-inventory.json and run
`python3 tools/check_configuration_authority.py` to verify the production inventory.

## Current environment-template reconciliation

The root example, generated API example, standalone indexer example and all
three deployment templates contain deployment configuration only. All **59**
current database-managed settings, including the four request-presentation
settings and the four search policy/cleanup settings added in migrations 108
and 110, are absent from these files. Configure them
through Administration > Settings; obsolete private environment entries have
no runtime authority and are not removed automatically.

The authority checker covers all six templates, their service ownership and
the API/WebUI/indexer environment readers. It incorporates the approved request
presentation amendment without rewriting the historical phase ledger. The
API-only generated copy remains checked against its authoritative deployment
template:

```bash
python3 tools/sync_api_env_template.py --check
python3 tools/check_configuration_authority.py
```

Local and server examples intentionally differ in bindings, credentials,
display names, executable paths, indexer storage paths and cookie security.
Optional Redis session infrastructure is WebUI-owned. A deployed indexer needs
an explicit unique worker identity and issued API key; the local launcher can
provide its own identity and provision its key. These differences do not move
application policies back into environment files.

`SSL_CERT_FILE` is optional Python/OpenSSL process infrastructure for a private
CA or local MailDev, not a database application setting. Leave it unset for
valid public certificates to use platform trust. It belongs only in sending
API/communications environments for this use; certificate verification remains
enabled. See [local trust setup](local-tooling.md#certificate-trust-and-local-files).
Deployment environment changes require restarting the affected service;
database setting edits follow the existing cache policy. This reconciliation
adds no variables and requires no private `.env` edits or database migration.


## Search limit and Global Search cache timeout (108)

Apply migration `108_search_application_settings` after 107 before deploying
the updated API and WebUI. It registers `SEARCH_RESULT_LIMIT` (default 1,000,
range 1–5,000) and `GLOBAL_SEARCH_CACHE_IDLE_MINUTES` (default 15, minimum 1).
The new settings use the normal Application Settings refresh rules. The
cache uses the earlier of its idle deadline and login expiry. If the list is
gone and the user is still signed in, paging rebuilds it and serves the
requested page if it still exists. Saved searches
with a legacy smaller limit retain it. No environment settings are needed.

## Independent search-cache cleanup (110)

Apply `110_search_cache_cleanup_settings` after 109 before starting the updated
API and cleanup worker. It adds two settings under **Search and indexing**:
`GLOBAL_SEARCH_CACHE_CLEANUP_INTERVAL_SECONDS` (60) and
`GLOBAL_SEARCH_CACHE_CLEANUP_BATCH_SIZE` (5,000). Both require positive integers;
the batch counts cached lists, one per browser tab/login, not search hits.
Existing configured values are preserved. Fresh installations use the canonical
schema and required reference-data seed, with no migration includes.

These values belong in PostgreSQL Application Settings, not any `.env` file.
The worker still reads database connection/bootstrap configuration from
`/etc/erms/api.env` in production and the launcher's selected `.env` locally.
No environment template or private environment value changes. Restart once to
load the new worker code; later settings edits take effect within the normal
30-second refresh window while idle. Login retention/cleanup settings and cache
idle expiry remain unchanged.

For the current independent-worker deployment, stop all old cleanup copies,
install the updated worker code and **both** `erms-api.service` and
`erms-session-cleanup.service`, reload systemd, then re-enable and start cleanup.
Re-enabling replaces its old API-service link with the system boot-target link.
API restart is not required. Remove old scheduled copies and any site-specific
API lifecycle dependencies. This leadership change needs no additional migration
or environment setting. Optional updated copies wait as standbys; each holds
one database connection. See the
[production lifecycle procedure](deployment.md#separate-systemd-services).
Four English message keys and four generated Arabic drafts cover the new labels
and descriptions; existing translations/provenance are preserved. Synchronize
definitions and seed missing drafts with the existing `--missing-only` utility;
the new drafts require review and are not published automatically.

## Shared search cache and collection caps (migration 111)

Stop/restart the API and independent cleanup worker as one deployment unit around
`111_shared_search_results_cache.sql`. It renames `global_search_results` to
`search_results_cache` in place and preserves its rows, UNLOGGED storage, indexes,
(session_id, tab_id) key and login-session deletion cascade. Old binaries still
refer to the old name and must not remain running after migration. New databases
use the canonical schema and updated baseline directly.

Restart WebUI to activate NiceGUI tab IDs and shared caching for Global Search,
Advanced Search/saved-search execution, and aggregation/record collection filters.
These filters now use the existing `SEARCH_RESULT_LIMIT` (default 1,000; maximum
5,000). The settings whose persisted keys start `GLOBAL_SEARCH_CACHE_` retain
those keys and current values for compatibility; their UI labels now say Search
results cache and their idle/cleanup policy covers every search type in the slot.
No environment variables are added or renamed. This migration does not apply
itself during local stack startup; apply it explicitly before restarting updated
services. Arabic wording changes remain drafts for administrator review.

## Messages per page (migration 115)

Apply `115_messages_page_size.sql` on existing databases before starting the
updated API and WebUI. Fresh installations receive the setting through the
canonical schema, required reference seed, and baseline. The default is 25.
Administrators can change it under **Administration → Settings → Dashboard
and selection limits**. Values from 1 to 50 apply when a mailbox is reopened
after normal settings propagation. Subsequent edits take effect during
normal operation.

Synchronize the two new setting keys and seed missing Arabic drafts with the
existing `--missing-only` workflow. The Arabic label and description require
review before publication.

## Site export download period

For an upgrade from version 151, wait for current transfers to finish. Stop the old
workers. Apply [migration 152](../database/migrations/152_site_export_download_period.sql).
It adds `SITE_EXPORT_DOWNLOAD_PERIOD_HOURS` with a default of 24 hours. No environment
variable is necessary.

Set the PostgreSQL session parameter `app.user_id` to the ID of the approving notification
administrator before you apply [migration 153](../database/migrations/153_site_export_deadlines.sql).
Use the same connection for both steps. The migration keeps the original 24-hour deadline
for each completed export. It updates the export notification contract and activates a
new version of the unchanged standard English and Arabic templates.

If a template has custom text or a newer draft, the migration preserves it. In
**Notification Administration**, review `spaces.export_succeeded` in each language.
Replace any fixed period with `{expires_at}` and `{timezone}`. Follow the usual review
and activation procedure. The change does not alter messages that Wathiq has sent.

Start the matching API and WebUI. For new installations, use the current schema, required
reference data, baseline and [Site notification setup](physical-space-operations.md).
Synchronize the catalogue and use `--missing-only` for missing Arabic drafts. Review the
new setting label, description and download deadline before publication.

Open **Administration → Settings → Content and document viewing**. Check **Site export
download period**. A change applies when an export finishes. Files that are ready keep
their deadlines. You can change the period without a restart.
