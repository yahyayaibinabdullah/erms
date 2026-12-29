# Linux deployment

This is the production deployment entry point for the frontend, backend,
background workers and supporting infrastructure. Services can share a server
or run on separate servers; PostgreSQL can also be independently hosted.
Use the inventory below when planning the deployment, then follow this guide
for installation and the linked [Operations catalogue](operations.md) for
worker configuration, scheduling and recovery procedures.

## Production service inventory

| Service or responsibility | When needed | Production process and ownership |
| --- | --- | --- |
| PostgreSQL | Core application | Independently managed database service; initialize from the canonical schema or apply pending migrations for an existing database. |
| FastAPI backend | Core application | [`erms-api.service`](../backend/services/api/deploy/erms-api.service); may have multiple API processes/instances sharing one database. |
| NiceGUI frontend | Browser application | [`erms-webui.service`](../frontend/webui/deploy/erms-webui.service); calls the API. Multiple instances require session affinity and WebSocket support. |
| HTTPS reverse proxy/load balancer | Public browser access | Operator-managed TLS endpoint in front of the frontend; route WebSockets and provide affinity when using multiple frontend instances. |
| Login-session and search-cache cleanup | Independent retention/cache schedules | One [`erms-session-cleanup.service`](../backend/services/api/deploy/erms-session-cleanup.service) active per logical database, independently supervised with optional standbys; [procedure](operations.md#6-login-session-cleanup). |
| Segmented-content cleanup | Stored-content retention and abandoned upload cleanup | One [`erms-content-cleanup.service`](../backend/services/api/deploy/erms-content-cleanup.service) per logical database, or deployment scheduler running the one-shot command; [procedure](operations.md#5-segmented-content-cleanup). |
| Text indexer | Full-text extraction/indexing | [`erms-text-indexer.service`](../backend/services/text_indexer/deploy/erms-text-indexer.service); REST-only service with its own process pool and API identity. Follow the staged rollout below. |
| Indexing/credential maintenance | Indexing history, staging and retained indexer credentials | One [`erms-text-indexing-maintenance.service`](../backend/services/api/deploy/erms-text-indexing-maintenance.service) per logical database, or one-shot scheduled cleanup; [procedure](operations.md#7-full-text-indexing-history-and-staging-cleanup). |
| Disposition eligibility | Disposition workflows | One [`erms-disposition-eligibility.service`](../backend/services/api/deploy/erms-disposition-eligibility.service) per logical database; evaluates eligibility and reconciles task claims. |
| Disposition communications | Disposition email and reminders | One [`erms-disposition-communications.service`](../backend/services/api/deploy/erms-disposition-communications.service) per logical database; processes queued email and reminders. |
| Destruction/completion | Authorized digital destruction and completion certificates | One [`erms-disposition-destruction.service`](../backend/services/api/deploy/erms-disposition-destruction.service) per logical database; executes authorized queued work and certificate completion. |
| SMTP service | Outgoing disposition email | Operator-provided SMTP endpoint with verified TLS; configure database application settings and the shared deployment encryption key. MailDev is for local testing only. |
| Redis | Optional shared NiceGUI user storage | Operator-managed service; not required for a single frontend and does not remove multi-instance affinity requirements. |

The API does **not** start these standalone workers. Run each worker once per
logical database, separately from API replica scaling; choose either a
continuous cleanup worker or its scheduled one-shot alternative, not both.
The text indexer's temporary-file cleanup is internal to that service and needs
no separate daemon. LibreOffice, veraPDF/Java and the indexer's Tika installation
are feature dependencies described below, rather than additional ERMS services.
`run-local-stack.sh` and MailDev are development tools, not production
supervisors or mail infrastructure.

### Production setup order

1. Prepare PostgreSQL, the service account, Python environments and the feature
   dependencies described under [server preparation](#server-preparation-and-configuration).
2. For a new empty database, run `backend/services/api/.venv/bin/python tools/initialize_database.py`.
   The installer registers all 41 notification types.
   For an existing database, apply the pending upgrades for this release.
   Run the [registration command](../database/seeds/README.md#existing-database)
   in the deployment job to add any missing types.
   Do not rerun the fresh installer. Follow
   [database instructions](../database/README.md) and the reviewed
   [settings migration/readiness procedure](application-settings-upgrade.md).
3. Configure the service environment files, database application settings,
   authentication/bootstrap, encryption key and required seeds. Select
   [activation by category](../database/seeds/README.md#notification-installation)
   during first administrator setup. For disposition,
   complete the [initial configuration checklist](operations.md#141-initial-setup-and-configuration),
   including roles, destinations, classifications, document templates and SMTP.
4. Start and verify the API, then the frontend/proxy. Install the independent
   cleanup workers or schedules. Provision and start indexing according to the
   staged rollout when using full-text search.
5. After disposition setup, start its three independent workers and verify their
   output and audit evidence using [worker operations](operations.md#142-worker-startup-and-verification).
   Destruction remains subject to the existing permissions and workflow checks.

The [systemd section](#separate-systemd-services) below lists the packaged units
and install/start commands. Keep this inventory and the Operations catalogue
updated whenever a production process or scheduled responsibility changes.

## PostgreSQL locale recommendation

For a new Arabic-primary deployment that also supports English, provision
**UTF-8 with ICU locale `ar`**, explicitly selected at database creation before
loading `database/schema.sql`. ICU uses Arabic language tailoring and reduces
host-OS differences relative to libc when library versions/settings agree.
`und` remains a deliberate alternative for a language-neutral multilingual
baseline. This database choice does not change UI language defaults or user
preferences.

Follow [database collation provisioning and verification](database-collation.md)
for `CREATE DATABASE`, provider/locale/version inspection, and the measured
Arabic name, vowel-mark and Arabic/Western-digit examples. Verify
`datlocprovider = i` and `datlocale = ar`; do not infer the active provider solely
from `LC_COLLATE` or an `en_US.UTF-8` label.

Existing libc databases require a planned backup/rebuild/restore to change the
default provider. Ordinary clones should preserve source locale settings;
intentional ICU `ar` conversions must record that difference and compare schema,
all table data and sequence states with one backup snapshot. Test mutating API
fixtures only in a separate disposable ICU `ar` database. A restart, schema
import or collation-version refresh does not perform this conversion.

Record ICU/collation versions in deployment evidence. After a version change,
rebuild affected dependent objects and verify them before acknowledging the new
version. Existing launchers/bootstrap do not enforce ICU `ar`, so inspect their
result or provision the database explicitly. No application setting or `.env`
variable switches an existing database's default locale.

## Deployment options

| Arrangement | Frontend API address | Load balancing |
| --- | --- | --- |
| One API and one UI on one server | `http://127.0.0.1:8000` | A reverse proxy can serve the UI over HTTPS; affinity is unnecessary with one UI instance. |
| One API and one UI on separate servers | Reachable private API address | No affinity is needed with one instance of each service. |
| Multiple API instances | API load balancer address | API requests can go to any instance sharing the same PostgreSQL database. |
| Multiple UI instances | API address or API load balancer address | The UI load balancer needs session affinity and WebSocket support; shared user storage is optional for preserving login data across instances. |

The request path is browser → UI proxy/load balancer → NiceGUI → API address or
load balancer → FastAPI → PostgreSQL. `WEBUI_API_URL` is used by the NiceGUI
server, so it must be reachable from the UI servers. Browsers do not need
direct access to the API for the current UI.

## Sessions and load balancing

The application-settings foundation requires migration 050 for existing
databases. SMTP passwords remain encrypted database settings; all API instances
for one database share the deployment-owned `APPLICATION_SETTINGS_ENCRYPTION_KEY`.
Production shell/service environment takes precedence over local `.env`.
See [upgrade and key configuration](application-settings-upgrade.md) before
deploying this change. Settings edits need no restart; deployment key changes do.

### API instances

API authentication uses an opaque token whose hash is stored in PostgreSQL's
`login_sessions` table. Cookies carry tokens for cookie-authenticated clients;
NiceGUI forwards its token as a Bearer credential. A cookie does not imply
server affinity: any API instance can validate the token against the shared
database. See [authentication](authentication.md).

Uploaded digital-component content is also stored in PostgreSQL, rather than
on an API server's local disk. See [content storage](content-storage.md).
Keep all API instances on the same application version and compatible
configuration, pointing to the same logical PostgreSQL database. They need
neither the same physical application server nor sticky sessions.

`API_WORKERS` can increase the number of API worker processes on one server.
Each worker has its own database connection pool. Budget database connections
across all instances, including one dedicated messaging listener per worker,
as calculated in [PostgreSQL connection sizing](#postgresql-connection-sizing).
Increasing API capacity does not increase database capacity automatically.

### NiceGUI instances

NiceGUI maintains live page state and connections within an instance. When
running multiple UI instances, configure the frontend load balancer to keep
each browser's HTTP requests, Socket.IO traffic, and WebSocket connection or
reconnections on the same UI instance. A load-balancer affinity cookie is
separate from the API's authentication cookie. Enable WebSocket upgrades and
timeouts suitable for long-lived connections.

Affinity is still required when user storage is shared. Shared storage makes
the stored API token available across instances; it does not move live page
objects or callback state between them. A failed or restarted UI instance can
require users to reload the page. See
[NiceGUI's multi-instance guidance](https://github.com/zauberzeug/nicegui/discussions/1539).

The current frontend uses `app.storage.user` and defaults to local NiceGUI
storage. You can run multiple UI instances with affinity and local storage,
accepting that users routed to another instance may need to sign in again.
Redis is optional and does not preserve live pages. To enable shared storage:

1. Install NiceGUI's Redis extra into each frontend environment. The current
   `frontend/webui/requirements.txt` declares plain NiceGUI without this extra:

   ```bash
   frontend/webui/.venv/bin/python -m pip install 'nicegui[redis]>=2.24,<3'
   ```

   Include the extra in your deployment dependency installation so rebuilt
   environments retain Redis support.
2. Set `NICEGUI_REDIS_URL` on every UI instance to the same reachable Redis
   service. Configure it before starting the UI process.
3. Set the same strong `WEBUI_STORAGE_SECRET` on every UI instance, and use
   consistent Redis key prefixes. Separate environments must use separate
   Redis databases or `NICEGUI_REDIS_KEY_PREFIX` values.
4. Configure frontend affinity and verify login, navigation, reconnects, and
   behavior when a UI instance restarts.

Redis is additional infrastructure for shared UI storage; PostgreSQL remains
the authority for API authentication and records. See the
[NiceGUI Redis deployment example](https://github.com/zauberzeug/nicegui/tree/main/examples/redis_storage).

## PostgreSQL connection sizing

Wathiq does not reserve a PostgreSQL connection for each signed-in user or
browser tab. Each connected page has a long-lived messaging stream to the API
(through NiceGUI in the current WebUI). Every API worker shares **one dedicated
PostgreSQL `LISTEN` connection** across its connected messaging clients. This
connection is outside the application's request pool, but still counts toward
PostgreSQL's connection limit.

| Connection | Allocation | Uses the application database pool? |
| --- | --- | --- |
| Messaging WebSocket or SSE stream to the API | One per connected page/tab | No; this is an HTTP/WebSocket connection, not a database connection |
| PostgreSQL messaging listener | One per API worker process | No; dedicated, long-lived, autocommit connection |
| Ordinary queries, including catch-up, unread counts and stream authentication checks | Borrowed briefly as needed | Yes |

### Calculate the database connection budget

For instances with the same pool configuration:

```text
W = peak total API worker processes across all instances
P = DB_POOL_MAX_SIZE per worker
O = peak database connections from other services, jobs and tools
H = operational headroom for temporary or unexpected connections
R = superuser_reserved_connections + reserved_connections

API connection budget = W × (P + 1)
Required max_connections ≥ W × (P + 1) + O + H + R
```

For identical instances, `W = instance count × API_WORKERS`. Include autoscaling
peaks and old/new worker overlap during rolling restarts. If pool sizes differ,
sum `(pool maximum + 1 listener)` for every worker instead of using `W × (P + 1)`.
Count other database clients across the entire PostgreSQL server, including
other databases, direct maintenance jobs, migration tools and monitoring.
NiceGUI and REST-only text indexers do not add their own direct database pools;
their API requests consume the API pools already counted above.

The repository defaults are `DB_POOL_MIN_SIZE=1` and `DB_POOL_MAX_SIZE=10`.
Budget against the maximum, even though pools can use fewer connections when
idle. At these defaults, each API worker can use up to **11 database connections**.

### Initial sizing with the current background workers

For an initial small production deployment, retain `DB_POOL_MIN_SIZE=1`,
`DB_POOL_MAX_SIZE=10` and `DB_POOL_TIMEOUT=10` seconds **per API process**.
These are API deployment environment settings, not database-backed Application
Settings. Restart API processes after changing them. Keep PostgreSQL
`max_connections=100` as an initial server budget if the server has sufficient
memory and no competing applications; measure before increasing pool limits.
This is a starting recommendation, not a measured workload capacity guarantee.

With one instance of each of the six standalone database workers (content
cleanup, session cleanup, indexing maintenance, disposition eligibility,
communications and destruction/completion), budget six additional concurrent
connections for their current sequential work. These workers use direct
connections rather than API-sized pools. Session/search-cache cleanup holds its
one leadership connection while sleeping; add one connection per optional
standby. Other workers do not necessarily hold connections while sleeping. UI, MailDev and REST text-indexer
processes add no direct database connections.

| Example allocation | One API process | Two API processes |
| --- | ---: | ---: |
| API pools at maximum plus messaging listeners | 11 | 22 |
| Six standalone workers active together | 6 | 6 |
| Application subtotal | **17** | **28** |
| Illustrative monitoring/admin/upgrade and other headroom | 20 | 20 |
| Default superuser reserve | 3 | 3 |
| Illustrative total budget | **40** | **51** |

Add connections for other applications/databases, scheduled jobs, concurrent
deployment copies and any different PostgreSQL reserved-slot configuration.
For example, temporarily doubling two API processes during a rolling deployment
raises the application subtotal to `4 × 11 + 6 = 50`. Track pool wait/timeouts,
query latency and database CPU/memory before tuning; a larger pool alone does
not increase database throughput. PostgreSQL allocates resources based on
`max_connections`; see its [connection settings](https://www.postgresql.org/docs/18/runtime-config-connection.html).

### Example connection budget

Worked example (illustrative allocation, not a measured user-capacity guarantee):

| Allocation | Connections |
| --- | ---: |
| Two API instances, two workers each: `4 × (10 + 1)` | 44 |
| Other services, jobs and administrative tools | 10 |
| Operational headroom | 20 |
| Superuser reserve of 3; other reserved connections of 0 | 3 |
| **Required total** | **77** |

`max_connections=100` accommodates this example. If a rolling deployment
temporarily doubles those four API workers, the same calculation becomes
`8 × 11 + 10 + 20 + 3 = 121`; a limit of 100 would no longer cover that peak.

### PostgreSQL settings and inspection

For the first example, the PostgreSQL configuration would be:

```conf
max_connections = 100
superuser_reserved_connections = 3
reserved_connections = 0
```

Use the values calculated for the actual deployment. Reserved slots are part
of `max_connections`, not additional slots above it; exclude them from ordinary
application capacity. These settings require a PostgreSQL restart. Increasing
`max_connections` increases resource allocation, including shared memory, so
raising it alone is not a performance improvement. See the official
[PostgreSQL connection settings](https://www.postgresql.org/docs/18/runtime-config-connection.html).

Read the active settings and current connection usage with:

```sql
SELECT name, setting, pending_restart
FROM pg_settings
WHERE name IN ('max_connections', 'superuser_reserved_connections',
               'reserved_connections')
ORDER BY name;

SELECT datname, usename, application_name, state, count(*) AS connections
FROM pg_stat_activity
WHERE backend_type = 'client backend'
GROUP BY datname, usename, application_name, state
ORDER BY datname, usename, application_name, state;
```

Listener connections appear with `application_name='wathiq-message-listener'`.
An idle listener is expected: it waits outside a transaction. Observe usage
during peak traffic and deployment overlap, not only while the application is
idle. Also check any connection limits imposed on the application database role,
the database itself, or a database proxy; those limits can reject connections
before the server-wide maximum is reached.

If the request DSN uses a transaction-pooling proxy, set
`MESSAGING_LISTENER_DATABASE_URL` to a direct or session-pooled connection to
the **same database**. The listener must retain its PostgreSQL session. With
a transaction pooler, budget its actual maximum PostgreSQL server connections
instead of counting each application-to-pooler connection as a server connection;
then add the dedicated listeners and other direct clients separately.

### PostgreSQL working memory

Wathiq uses the effective PostgreSQL `work_mem` setting for each connection.
Select a value for each installation. Allow for simultaneous queries, sort
and hash operations, parallel workers and `hash_mem_multiplier`.
Check memory use and response times at peak load.
See [PostgreSQL memory settings](https://www.postgresql.org/docs/18/runtime-config-resource.html#GUC-WORK-MEM).

1. Connect to the target server as an administrator. Run `SHOW config_file;`
   to find the active configuration file.
2. Set `work_mem` in that file. Remove the initial `#` if present.
   This value is the default for all databases in the cluster.
3. Check all pending changes. Run `SELECT pg_reload_conf();` to reload
   the configuration. A change to `work_mem` does not require a restart.
4. Open a new connection to the application database with the application
   role. Run `SHOW work_mem;` to check the effective value. Check for
   settings in `postgresql.auto.conf`, the database, the role and the
   connection if the value differs.

### Relate the budget to concurrent users

There is no fixed conversion from concurrent users to PostgreSQL connections.
Users may have several tabs/devices, and active users generate different query
loads. Estimate peak connected pages and peak activity, load-test representative
workflows, and choose worker and pool counts from observed latency, pool waits,
database CPU, memory and I/O. Then apply the connection-budget formula above.

`MESSAGING_STREAM_MAX_CONNECTIONS=1000` is the default client-stream ceiling
**per API worker**, and `MESSAGING_STREAM_MAX_USER_CONNECTIONS=20` is the default
per-user ceiling per worker. Neither value allocates PostgreSQL connections or
proves that the deployment can support that many active clients. Allow for
uneven stream distribution and reconnection bursts. Stream heartbeats also make
short authentication queries through the existing request pool.

The API proxy must support WebSocket upgrades, disable SSE response buffering,
and allow idle timeouts longer than `MESSAGING_STREAM_HEARTBEAT_SECONDS`
(default 15 seconds). These transport settings are separate from PostgreSQL's
connection budget. See the [Phase 3 implementation report](notifications-and-messaging-phase-3.md)
for the event contract, queue limits, recovery behavior and verification evidence.

## Server preparation and configuration

Install Python 3.11 or newer with virtual-environment support and PostgreSQL 18
or newer, and place the
application at an absolute path such as `/opt/erms`. Create a dedicated Linux
account such as `erms` to run it. The launchers create their virtual environments
and install dependencies on first use, so the service account needs write
access to their environment directories. A UI server also needs write access
to its local NiceGUI storage directory when Redis is not used.

Initialize a new database or migrate an existing one using the
[database instructions](../database/README.md). Apply migrations once per
shared database, rather than from every API instance, and bootstrap the first
administrator as documented there. Prepare dependencies before enabling
services so routine restarts do not depend on package downloads. Pin the
resolved dependency versions in your deployment process for consistent replicas.

Full-text search requires the unmodified built-in `pg_catalog.simple`,
`pg_catalog.english`, and `pg_catalog.arabic` configurations. Schema creation
and migration 010 check these prerequisites atomically; do not create substitute
catalogue objects or change the database-wide default text-search configuration.

The indexer has no `DATABASE_URL`. Install Java 17+, Tesseract with `eng` and
`ara`, Poppler's `pdfinfo` and `pdftoppm`, and the complete official Apache
Tika 4.0.0 app binary distribution.
Verify the distribution archive against
`backend/services/text_indexer/TIKA-DISTRIBUTION.sha512`, extract it to a
root-owned/read-only directory, and set `TEXT_INDEXER_TIKA_HOME` to the
directory containing `tika-app-4.0.0.jar` and the adjacent `lib/` directory.
The startup self-test requires `lib/tika-pipes-fork-parser-4.0.0.jar`; neither
the Homebrew thin CLI package nor a Tika Docker service is supported.

For a developer checkout, run
`backend/services/text_indexer/install-tika.sh`. The installer downloads the
official pinned distribution, verifies the committed archive and application
JAR SHA-512 values, checks for the fork-parser JAR, and installs it under the
Git-ignored `vendor/tika/` directory.

The complete macOS contributor procedure, including installation of Java,
Tesseract with Arabic and English data, Poppler, LibreOffice and PostgreSQL 18,
is in [Full-text search local setup](full-text-search-local-setup.md).

Use the generated `.env.example.api` as the API-host environment template and
`.env.example.text_indexer` as the independently deployable indexer's template.
`TEXT_INDEXER_PROCESS_COUNT` belongs in the full-stack `.env`/`.env.example`
and the text-indexer templates because the supervisor consumes it. It is
intentionally absent from `.env.example.api`: an API-only process neither
starts nor configures text-indexer child processes.
The latter intentionally contains no database credential. Supply
`TEXT_INDEXER_API_KEY` through a protected environment file or deployment
secret store; never commit its value or place it on a command line.

Run `run-text-indexer.sh --self-test` during deployment, then supervise
`run-text-indexer.sh`. Production `TEXT_INDEXER_API_URL` must be HTTPS; plain
HTTP is rejected except on loopback. Deny outbound network access for the
indexer/extractor service at the OS or workload boundary while permitting only
the API destination and Tika's internal loopback Pipes IPC. Apply 2-CPU, 1-GiB
memory, 1-GiB private temporary-storage, and process-count controls in the
service manager in addition to the worker's timeout, JVM heap, file-size, and
Linux address-space limits. Supply the display-once API key through protected
secret storage, never an environment file in source control or command line.

For local development only, `TEXT_INDEXER_ENABLED=true` makes
`run-local-stack.sh` provision a least-privilege service account/key against a
loopback database, store it mode `0600` under `.secrets/`, start and monitor the
worker, and fail the stack if it exits. The default is explicitly disabled and
reported. Readiness is withheld until the worker has registered through a real
claim request. The managed database image is PostgreSQL 18.

Use separate environment files, for example `/etc/erms/api.env` and
`/etc/erms/webui.env`. Restrict access because they contain credentials. These
files use literal `KEY=value` assignments, not shell commands or references
to other variables. Process environment values override the repository's
`.env` defaults.

### Maintaining environment templates

Every new environment variable must be added to `.env.example` and every
applicable service template in the same change, even when the code has a default.
Renamed or removed variables and changed defaults require the same review.
Use the consuming service to select templates:

| Consumer | Relevant templates |
| --- | --- |
| API | `backend/services/api/deploy/api.env.example` and generated `.env.example.api` |
| WebUI | `frontend/webui/deploy/webui.env.example` |
| Text indexer | `.env.example.text_indexer` and `backend/services/text_indexer/deploy/text-indexer.env.example` |

Document purpose, default or required value, service ownership and restart
requirements. Preserve intentional deployment differences such as bindings and
secure cookies; use safe placeholders instead of private credentials or local
machine paths. Do not put unrelated service settings into service-only files.
Describe template changes and manual configuration or restart requirements in
the change handoff and deployment upgrade instructions. The agent-facing version
of this requirement is in `AGENTS.md` under Environment variable templates.

`backend/services/api/deploy/api.env.example` is the authoritative API-only
example. `.env.example.api` is generated from it; do not edit the generated copy.
After adding or changing an API environment setting, update the authoritative
example and run `python3 tools/sync_api_env_template.py`. The API environment
CI check runs `python3 tools/sync_api_env_template.py --check` and fails on drift.
Also document the setting and update the full-stack `.env.example` when relevant;
local binding, credentials and rollout values may intentionally differ.
Templates are never loaded automatically. The supplied systemd services load
`/etc/erms/api.env`; install the authoritative example there and configure it for
the server. Process values take precedence over repository-root `.env` fallbacks.
New template values do not update an existing server environment automatically.

For local development, `run-local-stack.sh` now runs
`tools/reconcile_local_env.py` under the launcher lock before loading `.env`.
It appends missing active assignments and their associated comments from
`.env.example`, reports added variable names, and preserves every existing
assignment (including empty values), credential and file permission. Repeated
runs add nothing once synchronized. Template values never replace explicitly
exported process values. Example credentials and unresolved placeholders are
reported rather than copied. A missing `WEBUI_STORAGE_SECRET` receives a new
random secret; a newly created `.env` has mode 0600. Optional commented settings
remain manual. You can run `python3 tools/reconcile_local_env.py` independently;
it does not start services. This startup hook applies to the local stack, not
the production systemd service.


Example `/etc/erms/api.env`:

```ini
DATABASE_URL=postgresql://erms:REPLACE_PASSWORD@db.internal:5432/erms
API_HOST=127.0.0.1
API_PORT=8000
API_WORKERS=1
API_RELOAD=false
DB_POOL_MIN_SIZE=1
DB_POOL_MAX_SIZE=10
CONTENT_STORAGE_BACKEND=postgresql
AUTH_COOKIE_SECURE=true
```

`DEFAULT_ROOT_AGGREGATION_MEDIUM` accepts `digital`, `physical`, or `mixed` and
defaults root-aggregation forms without preventing the creator from choosing a
different value. `REVIEW_WARNING_WINDOW_DAYS` controls how far ahead review
warnings appear and defaults to 30 days. `DASHBOARD_REVIEW_PREVIEW_LIMIT`
is a positive database setting, initially five items per review category.
These general defaults and UI limits are edited in Administration → Settings;
old shell/`.env` assignments have no effect after cutover. Runtime edits propagate
within 30 seconds without restarting services. Before starting an upgraded API
or local stack, follow [the reviewed per-database migration/readiness procedure](application-settings-upgrade.md).
Invalid canonical database values prevent API readiness.

Run segmented-content cleanup from exactly one dedicated worker or deployment
scheduler, not from every API worker:

```bash
python -m backend.services.api.content_cleanup --watch
```

Administrators can inspect or execute cleanup manually with `--dry-run` and
`--batch-size`. The worker uses a PostgreSQL advisory lock to prevent overlap.
The central [operational tools catalogue](operations.md) lists this worker,
login-session cleanup, authentication administration, database
operations, their scheduling alternatives, and required safeguards. Deployment
runbooks must use that catalogue rather than discovering operational commands
from feature documentation.

Run full-text indexing and retained text-indexer credential cleanup from one
API-owned supervised worker per logical database:

```bash
python -m backend.services.api.text_indexing_maintenance cleanup --watch
```

For the packaged Linux deployment, install
`backend/services/api/deploy/erms-text-indexing-maintenance.service` alongside
the API service. On macOS local development, `run-local-stack.sh` starts and
monitors the same worker automatically. A platform scheduler may instead run
the one-shot `cleanup` command hourly; do not use both scheduling models.

Example `/etc/erms/webui.env`:

```ini
DATABASE_DISPLAY_NAME="Production Database"
DATABASE_DISPLAY_NAME_AR="قاعدة بيانات الإنتاج"
WEBUI_API_URL=http://127.0.0.1:8000
WEBUI_HOST=127.0.0.1
WEBUI_PORT=8080
WEBUI_RELOAD=false
WEBUI_STORAGE_SECRET=REPLACE_WITH_A_STRONG_RANDOM_SECRET
```

## Full-text search staged rollout and rollback

Keep service orchestration separate from the two database rollout settings:
`CONTENT_INDEXING_SCHEDULING_ENABLED` and `FULL_TEXT_SEARCH_ENABLED`.
New databases start with both false. Header visibility follows the API setting.

1. Apply required schema upgrades through 051 and review/apply the 34-key legacy
   settings migration before API/worker startup. Confirm `/health` reports both
   flags false for a fresh installation. See [application-settings-upgrade.md](application-settings-upgrade.md).
2. Install and verify
   `backend/services/text_indexer/deploy/erms-text-indexer.service`, then set
   `TEXT_INDEXER_PROCESS_COUNT` to the worker-process capacity of the host.
   Inject its key as `TEXT_INDEXER_API_KEY` through the deployment's protected
   environment file or secret store, and enforce an egress firewall that
   permits only the HTTPS API peer and loopback Pipes IPC. Run
   `run-text-indexer.sh --self-test`, then enable the unit.
3. Enable `CONTENT_INDEXING_SCHEDULING_ENABLED` in Administration Settings;
   changes converge within 30 seconds without restart. Confirm new available content creates a queued job.
4. Run bounded backfill passes from **Administration → Text Indexers → Health**
   with **Queue backfill batch**, or with
   `backend/services/api/.venv/bin/python -m backend.services.api.text_indexing_maintenance reconcile --batch-size 500`.
   Repeat until a pass reports zero examined and zero queued.
   Observe `metrics` between passes; pause when database, API, extractor, or
   storage load approaches the environment's alert limits.
5. Run `quality-gate examples/samples/docs/phase2-worker-benchmark-results.json`
   and `readiness`. Do not expose search until both exit successfully and the
   operational observation window has no sustained queue growth, lease loss,
   cleanup failure, or unexpected extraction error trend.
6. Enable `FULL_TEXT_SEARCH_ENABLED` in Administration Settings and smoke-test
   the governed API and header, which share that value.

Rollback is non-destructive: disable the shared full-text search setting, then
automatic scheduling, and stop the indexer. Pending/stale status remains
truthful and source content is untouched. Do not drop index tables; their
removal requires a separately reviewed later migration. Re-enable in the same
staged order after remediation.

These loopback bindings suit a proxy on the same server. For separate servers
or remote load balancers, bind the appropriate service to its private interface
or `0.0.0.0`, and restrict ingress to the required peers. Set `WEBUI_API_URL`
to the private API endpoint or API load balancer. Use HTTPS for public browser
access, protect cross-server traffic appropriately, and keep PostgreSQL and
Redis accessible only to the services that need them. `AUTH_COOKIE_SECURE=true`
is required for HTTPS API cookie clients; HTTP cookie clients cannot send a
Secure cookie. NiceGUI uses Bearer authentication for its API requests.

## Separate systemd services

Ready-to-install Ubuntu unit files and environment templates are provided
within each service’s `deploy` directory:

- [`erms-api.service`](../backend/services/api/deploy/erms-api.service)
- [`erms-session-cleanup.service`](../backend/services/api/deploy/erms-session-cleanup.service)
- [`erms-content-cleanup.service`](../backend/services/api/deploy/erms-content-cleanup.service)
- [`erms-text-indexing-maintenance.service`](../backend/services/api/deploy/erms-text-indexing-maintenance.service)
- [`erms-disposition-eligibility.service`](../backend/services/api/deploy/erms-disposition-eligibility.service)
- [`erms-disposition-communications.service`](../backend/services/api/deploy/erms-disposition-communications.service)
- [`erms-disposition-destruction.service`](../backend/services/api/deploy/erms-disposition-destruction.service)
- [`erms-webui.service`](../frontend/webui/deploy/erms-webui.service)
- [`erms-text-indexer.service`](../backend/services/text_indexer/deploy/erms-text-indexer.service)
- [`api.env.example`](../backend/services/api/deploy/api.env.example)
- [`webui.env.example`](../frontend/webui/deploy/webui.env.example)
- [`text-indexer.env.example`](../backend/services/text_indexer/deploy/text-indexer.env.example)

They assume `/opt/erms`, a service account and group named `erms`, and
`/etc/erms/api.env` and `/etc/erms/webui.env`. Adapt paths and account names
if needed. FastAPI hosts the backend request handlers, including authentication,
search queries and document conversion. The indexer, maintenance and disposition
workers listed above run separately, outside FastAPI. The session/search-cache
worker is enabled at boot independently of API start/stop/restart. A database
session lock elects one active owner; optional copies wait as standbys. Other
workers retain their own supervised lifecycles. API-owned
workers share `/etc/erms/api.env` and the API Python environment; install its
dependencies before starting them. PostgreSQL uses its independently managed
service. Use either the packaged content-cleanup service or its scheduled
one-shot alternative, never both.

On Ubuntu with Python 3.11 or newer available, prepare the service account:

```bash
sudo apt update
sudo apt install python3 python3-venv curl
sudo useradd --system --user-group --home-dir /var/lib/erms --create-home --shell /usr/sbin/nologin erms
sudo install -d -m 0750 -o root -g erms /etc/erms
```

Create the account only if it does not already exist. Ubuntu releases whose
system Python is older than 3.11 need a supported newer Python; set
`PYTHON_BOOTSTRAP` in the environment files to its executable. For Office
file previews, install LibreOffice on the API server as described in
[document viewing](document-viewing.md).

Copy the application to `/opt/erms` before proceeding. Create writable runtime
directories while keeping the deployed source owned by the deploying account:

```bash
sudo install -d -m 0750 -o erms -g erms /opt/erms/backend/services/api/.venv
sudo install -d -m 0750 -o erms -g erms /opt/erms/frontend/webui/.venv /opt/erms/.nicegui
```

Ensure `erms` can read the source and execute the launchers. Build virtual
environments on the Ubuntu server; do not copy macOS virtual environments.
From the deployed project root, install the units and initial configuration:

```bash
sudo install -m 0644 backend/services/api/deploy/erms-api.service /etc/systemd/system/erms-api.service
sudo install -m 0644 backend/services/api/deploy/erms-session-cleanup.service /etc/systemd/system/erms-session-cleanup.service
sudo install -m 0644 backend/services/api/deploy/erms-content-cleanup.service /etc/systemd/system/erms-content-cleanup.service
sudo install -m 0644 backend/services/api/deploy/erms-text-indexing-maintenance.service /etc/systemd/system/erms-text-indexing-maintenance.service
sudo install -m 0644 backend/services/api/deploy/erms-disposition-eligibility.service /etc/systemd/system/erms-disposition-eligibility.service
sudo install -m 0644 backend/services/api/deploy/erms-disposition-communications.service /etc/systemd/system/erms-disposition-communications.service
sudo install -m 0644 backend/services/api/deploy/erms-disposition-destruction.service /etc/systemd/system/erms-disposition-destruction.service
sudo install -m 0644 frontend/webui/deploy/erms-webui.service /etc/systemd/system/erms-webui.service
sudo install -m 0644 backend/services/text_indexer/deploy/erms-text-indexer.service /etc/systemd/system/erms-text-indexer.service
sudo install -m 0600 backend/services/api/deploy/api.env.example /etc/erms/api.env
sudo install -m 0600 frontend/webui/deploy/webui.env.example /etc/erms/webui.env
sudo install -m 0600 backend/services/text_indexer/deploy/text-indexer.env.example /etc/erms/text-indexer.env
sudoedit /etc/erms/api.env /etc/erms/webui.env /etc/erms/text-indexer.env
```

Copy environment templates only during initial setup; copying them again would
replace existing configuration. Replace the database password and UI storage
secret before starting. On separate servers, install only the relevant unit,
environment file, and runtime directories. Set the API binding and
`WEBUI_API_URL` for cross-server connectivity as described above.

The units use the existing launchers, which prepare dependencies on first
startup. They send logs to the journal, restart after failures, stop child
processes as a group, and use a restrictive file-creation mask. You can verify
the installed unit configuration on Ubuntu before enabling it:

```bash
sudo systemd-analyze verify /etc/systemd/system/erms-api.service /etc/systemd/system/erms-session-cleanup.service /etc/systemd/system/erms-webui.service
sudo systemd-analyze verify /etc/systemd/system/erms-text-indexer.service
sudo systemd-analyze verify /etc/systemd/system/erms-content-cleanup.service
sudo systemd-analyze verify /etc/systemd/system/erms-text-indexing-maintenance.service /etc/systemd/system/erms-disposition-eligibility.service /etc/systemd/system/erms-disposition-communications.service /etc/systemd/system/erms-disposition-destruction.service
```

### Text-indexer process-pool examples

The deployment runs one `erms-text-indexer.service`. Its Python supervisor
starts `TEXT_INDEXER_PROCESS_COUNT` child workers. Every child claims exactly
one job at a time; the configured `TEXT_INDEXER_WORKER_ID` is only the base for
unique runtime IDs. A failed child slot is restarted without stopping healthy
siblings. systemd supervises the complete service and restarts it if the
supervisor itself exits.

#### Account and credential boundaries

The complete relationship is:

```text
Text Indexers service account
└── active API key stored by one deployed text-indexer service
    └── supervisor process
        ├── child worker 1 — one claimed job
        └── child worker 2 — one claimed job
```

Create the non-interactive account in **Administration → Text Indexers**. The
dedicated workflow assigns the protected built-in Text Indexer Service role
and displays the initial API key once. Store that key in the deployment's
protected secret store or `/etc/erms/text-indexer.env`; never commit it. Child
workers in the service pool share that account and key, while the supervisor
gives every child a distinct runtime worker ID. Do not create a service account
or API key for every child process.

The recommended production boundary is one Text Indexers account and key per
server or independently operated worker pool. Server A should normally use
account/key A and Server B account/key B. That permits independent audit
attribution, rotation, revocation, suspension, and incident containment. A
trusted identically managed group may share an account only when that shared
security boundary is intentional.

Suspending an account disables every service and child using it. Revoking a
key disables deployments using that key, without affecting a separate account
or another active key. To rotate safely, generate a new key, deploy it to the
intended service, restart and verify its workers in **Text Indexers → Health**,
and only then revoke the old key.

**Small production host — one concurrent extraction:**

```ini
TEXT_INDEXER_WORKER_ID=records-indexer-a
TEXT_INDEXER_PROCESS_COUNT=1
TEXT_INDEXER_CLAIM_BATCH_SIZE=1
```

This produces one runtime worker, for example
`records-indexer-a-1842-1`, and processes one document at a time.

**Normal production host — two concurrent extractions:**

```ini
TEXT_INDEXER_WORKER_ID=records-indexer-a
TEXT_INDEXER_PROCESS_COUNT=2
TEXT_INDEXER_CLAIM_BATCH_SIZE=1
```

This produces two child workers, such as `records-indexer-a-1842-1` and
`records-indexer-a-1842-2`. They share the service account/API key but lease
different jobs and run separate Tika/OCR subprocesses.

**Two production hosts:** configure a distinct base on each host, for example
`records-indexer-a` and `records-indexer-b`. With a process count of `2` on
each host, the deployment can extract four documents concurrently. All four
workers claim through the API; none connects directly to PostgreSQL. Normally,
provision a separate Text Indexers account/API key for each host, while the two
child workers on the same host share that host's credential.

After editing `/etc/erms/text-indexer.env`, start or restart the single service:

```bash
sudo systemctl enable --now erms-text-indexer.service
sudo systemctl restart erms-text-indexer.service
sudo systemctl status erms-text-indexer.service
```

The service unit's CPU, memory and task limits apply to the whole process pool.
Size those aggregate limits for the configured count. Keep
`TEXT_INDEXER_CLAIM_BATCH_SIZE=1`; concurrency comes from child processes, not
claim prefetching or threads.

The UI unit intentionally has no `Requires=erms-api.service`: systemd
dependencies refer to local units and cannot represent a remote API. Network
ordering also does not guarantee that PostgreSQL or the API is ready. Start
and verify PostgreSQL, then the API, then the UI. Manage PostgreSQL through its
own service, container supervisor, or managed database platform.

On a combined server, activate the units with:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now erms-api.service erms-session-cleanup.service erms-webui.service
sudo systemctl status erms-api.service erms-session-cleanup.service erms-webui.service
```

Unless using its scheduled alternative, activate segmented-content cleanup:

```bash
sudo systemctl enable --now erms-content-cleanup.service
sudo systemctl status erms-content-cleanup.service
```

The unit follows the database `CONTENT_CLEANUP_INTERVAL_SECONDS` policy (default
3,600 seconds); it does not hard-code an interval override.

Unless using its scheduled alternative, start the indexing/credential
maintenance worker:

```bash
sudo systemctl enable --now erms-text-indexing-maintenance.service
sudo systemctl status erms-text-indexing-maintenance.service
```

Migration `072_acceleration_closes_root.sql` makes exceptional acceleration
close an open governing aggregation atomically before changing eligibility.
Apply it before deploying the matching API/WebUI. Open roots require the
existing aggregation-close authorization as well as disposition authorization;
existing closure timestamps are preserved. Normal retention begins at closure.
This migration does not rewrite historical events or backdate closure on legacy
open eligible roots; review any such pre-upgrade roots before operational use.

Migration `077_acceleration_eligibility_protections.sql` separates accelerated
eligibility from protection checks. Apply after the existing migrations,
including 072. It replaces the acceleration function and narrowly permits its
status-only eligibility update through the hold guard; it rewrites no resource,
hold, membership or history rows. Normal holds permit closure; preserve-state
closure restrictions, job admission and final execution checks remain in force.
See [the operational scenario](operations.md#1421-accelerated-eligibility-with-protections).
New databases receive this behavior from `database/schema.sql` alone.

After completing the disposition configuration checklist and applying migrations
through 077, start its three independent workers:

```bash
sudo systemctl enable --now erms-disposition-eligibility.service erms-disposition-communications.service erms-disposition-destruction.service
sudo systemctl status erms-disposition-eligibility.service erms-disposition-communications.service erms-disposition-destruction.service
```

Start the text indexer using the staged-rollout procedure above. Enable
`erms-session-cleanup.service` independently on its maintenance host. Optional
copies on other hosts wait as standbys; only the database leadership-lock owner
runs either job. API instance/worker counts do not determine cleanup scheduling.
`API_WORKERS=2` starts two request workers within one API service, with no cleanup
child. API start/stop/restart leaves independently supervised cleanup unchanged.
Local development retains tandem stack/cleanup ownership in `run-local-stack.sh`.

The worker holds session advisory lock `2026091803` on the same dedicated
connection that performs its job SQL, across commits and idle waits. Standbys
retry every five seconds without running jobs. Losing the connection prevents
further work and causes supervisor restart; it cannot silently reconnect as an
owner. PostgreSQL disconnect detection plus the retry interval determines failover
time. Each deployed copy consumes one persistent connection. Connect directly to
PostgreSQL or through session pooling, never transaction pooling. Per-job
transaction locks still prevent overlapping legacy/manual batches; upgrade all
old copies together because they do not acquire the leadership lock.

The Linux regression driver is `tools/linux_search_cleanup/verify.py`. Run it only
inside a **new disposable Linux VM or isolated systemd container**, with the real
units at `/etc/systemd/system/`, source/dependencies at `/opt/erms`, and a freshly
created PostgreSQL 18 database named `erms_linux_cleanup_<unique suffix>`.
Run the fresh installer. Then apply the hold and relationship type seeds used by the
disposable API runner. Configure `/etc/erms/api.env` for that database with
`API_WORKERS=2`, `API_RELOAD=false`, `API_HOST=127.0.0.1`. Enable cleanup (leave API
disabled) before boot, so the driver can verify independent boot startup.

Create `/etc/erms/disposable-lifecycle-test` containing that database name. The
driver rejects mismatches with its process/service database configuration before
starting or signalling services. As root inside that disposable environment:

```bash
cd /opt/erms
set -a
source /etc/erms/api.env
set +a
PYTHONPATH=/opt/erms backend/services/api/.venv/bin/python tools/linux_search_cleanup/verify.py
```

The driver installs a second test-only service under `/run/systemd/system/` and
checks boot, explicit restart, API independence, concurrent leader/standby
behavior, one-shot exclusion, SIGTERM takeover, SIGKILL recovery, database
connection loss and independent leaders in two databases on the same PostgreSQL
server. It collects `/tmp/lifecycle-result.json`. Stop all test services,
explicitly drop the disposable database even on failure, then delete the VM or
all task-owned containers/images/volumes. Never run this on an operational host.
See [the independent-worker verification](verification/search-cleanup-independent-2026-11-13.md).

Upgrade from the API-coupled units requires no new database migration (migration
110 is still required for the earlier cache-maintenance settings). Stop all
cleanup copies, install the updated Python code and **both** unit files, then:

```bash
sudo systemctl daemon-reload
sudo systemctl reenable erms-session-cleanup.service
sudo systemctl start erms-session-cleanup.service
sudo systemctl status erms-api.service erms-session-cleanup.service
sudo journalctl -u erms-session-cleanup.service -n 30 --no-pager
```

Re-enabling removes the old `erms-api.service.wants` link and installs the
`multi-user.target.wants` link. Remove any site-specific drop-ins that recreate
API `Wants` or cleanup `PartOf`/`BindsTo` coupling. API restart is not required for
this worker change. Confirm one `role=leader`, optional `role=standby` copies and
both startup job-count lines from the leader. API restart/stop must leave cleanup
unchanged. Cleanup stop/restart must leave API unchanged. The local stack still
starts/stops its owned cleanup process in tandem with the complete stack.

On separate servers, use only the service installed on that server. Logs and
routine WebUI operations remain independent; manage API and maintenance services
separately:

```bash
sudo journalctl -u erms-api.service -f
sudo journalctl -u erms-webui.service -f
sudo systemctl restart erms-api.service
sudo systemctl restart erms-webui.service
```

Enabled services start at boot and run independently of SSH. Automatic restart
is subject to systemd start-rate limits; inspect the journal if repeated
failures leave a service stopped. See the
[systemd service reference](https://github.com/systemd/systemd/blob/main/man/systemd.service.xml).

## Verification and upgrades

Check the API's `/health` endpoint and the UI's `/` endpoint using addresses
reachable from the checking host. For a local deployment:

```bash
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8080/
```

These probes confirm HTTP availability; also verify login and an authenticated
API operation to exercise database-backed authentication. With multiple API
instances, verify that the same token works against each instance. With
multiple UI instances, verify the load balancer retains affinity through page
load and reconnects, and, if enabled, that shared user storage works across instances.

Back up PostgreSQL, including uploaded content, before schema upgrades. Deploy
compatible application versions and apply required migrations once. Drain
instances before planned restarts where possible. API requests in progress
can be interrupted, and UI restarts lose live page state even when Redis
preserves user storage. Database availability and capacity remain shared
dependencies; adding application instances alone does not provide database
high availability. Test restoring backups as part of operations.

## Temporary SSH deployment with tmux

For testing, `tmux` can keep the existing local stack running after SSH logout.
Install it using the Linux server's package manager, then run from the project
root:

```bash
tmux new -s erms
./run-local-stack.sh
```

Once ready, press **Ctrl+B**, release both keys, then press **D** to detach.
You can log out and later return with `tmux attach -t erms`. Reattach and press
**Ctrl+C** to stop services started by the script. The script preserves the
database volume and leaves services it reused running. See
[tmux's documentation](https://github.com/tmux/tmux/wiki/Getting-Started).

The local stack permits only one launcher per checkout. A second invocation
exits before starting services or rotating the local indexer's credentials.
Stop the first launcher with Ctrl+C before restarting. The process lock lives
in `.cache/local-stack.lock`; do not delete it while services are running.
The operating system releases the lock when its holders exit, so the file
remaining on disk does not indicate a running stack.

During temporary API connection failures, timeouts, or HTTP 429/502/503/504
responses, indexer job polling retries with exponential backoff capped at
30 seconds. It logs the outage once and logs recovery when polling succeeds.
Authentication failures still stop the pool; they require fixing the service
credentials. One-shot execution still fails immediately on a failed claim.

The local stack requires Python 3, Docker, `curl`, and `psql`. Its automatic database
container uses development credentials and is intended for local testing.
`tmux` provides neither automatic boot startup nor restart after a crash. For
an ongoing deployment, use the separate systemd services and independently
managed database described above.

## System notification readiness and administration

For upgrades through messaging Phase 4, apply migrations 033, 034, 035, and
`036_notification_administration_guards.sql` in order. For an empty database,
use the [fresh installer](../database/README.md#new-database). It installs the
messaging privileges and registers all 41 notification types.
Select categories independently. For example, to activate physical requests, add
`--activate-physical-request-notifications --operational-owner "Archive operations"`
to the first administrator command. Omit both options to keep the types inactive.
For an existing instance, include the
[registration or activation command](../database/seeds/README.md#notification-installation)
in the deployment procedure after the database upgrade.
The command checks the administrator's privilege before it registers a type.
It preserves active versions, custom templates, drafts and disabled versions.
If a check fails, the command rolls back all changes from that run.
See the [installation checks](verification/notification-categories-2026-12-21.md).

Each API process explicitly assembles its code-owned notification definitions.
Startup compares these contracts with the database without repairing or seeding
them. `/health` returns HTTP 503 with `notification_readiness_failed` and safe
producer/error identifiers if a required contract or its active configuration
is missing or incompatible. Do not route traffic to an instance failing this
readiness check. Optional contract discrepancies are reported in the
`notifications.issues` health field; attempting to emit through an invalid
contract still fails closed.

Notification Administration, under Messages, requires
`messaging.notifications.administer`. This is independent of message exchange,
Monitor, and audit privileges. Before enabling a feature that requires a
notification, its owner must supply the approved Python definition and matching
feature seed/upgrade contract, and an administrator must save and activate a
valid configuration with published templates for every enabled language,
including English. A new language can be registered while disabled; add and
publish its templates in new active configuration versions before enabling it.
Language enablement and configuration activation are guarded against concurrent
changes in PostgreSQL.

Add each approved feature to the [shared notification catalogue](../backend/services/api/messaging/notification_catalogue.py).
Follow the [procedure for new types](../database/seeds/README.md#add-a-notification-type).
The application registry and the installer use the same category list. The disposable
browser preview producer in `tools/notification_preview.py` is test tooling and
is never assembled by the production application.

Feature code calls `emit_system_notification` in
`backend/services/api/messaging/notifications.py` inside its already-open
repeatable-read or serializable PostgreSQL transaction. Pass the producer code,
a stable domain event ID, only declared typed context values, and optional
triggering-user provenance. Commit the domain change and notification together;
propagate errors so the complete transaction rolls back. Retry the complete
transaction on serialization failure, preserving the same domain event ID.
Never call the service after committing the domain change. There is no
production REST send endpoint or background notification retry queue.

Static audiences and registered dynamic resolvers are expanded under the same
transaction. Resource builders receive validated feature-owned presentation
configuration; every returned link is checked by ordinary resource policy at
the baseline security level. With no triggering user, that check uses the
backend principal already established by the caller's transaction. Registration
as a producer grants no resource permissions.

Controlled test sends use a separate endpoint and explicit individual
recipients. The defaults are 10 recipients per test, 20 test sends per
administrator per hour, and 30-day expiry; environment settings use the
`MESSAGING_TEST_` names in `.env.example`. Test history records safe provenance
and outcomes, without template context or message content. Test messages retain
an immutable test flag and prominent labels throughout the mailbox and live
notification paths. Retention execution and operational metrics are supplied by the Phase 5
lifecycle worker described below.

The connection-sizing calculation above is unchanged: producers reuse their
caller's transaction; test sends use a normal pooled transaction; there remains
one dedicated LISTEN connection per API process, not per recipient or browser.

## Message capture, retention, and Monitor

Upgrade an existing Phase 4 database with
`database/migrations/037_messaging_retention.sql`. New databases continue to use
`database/schema.sql` alone. Restart API and WebUI processes after upgrading and
synchronize the new catalogue definitions and generated Arabic drafts through the
normal seed/review workflow. No persistent database is upgraded by the test runner.

For colleagues syncing existing forks, see the
[message capture validator upgrade note](upgrades/message-capture-validator.md)
and [local tooling guide](local-tooling.md). The local stack performs a
non-blocking availability check; production capture still validates every PDF.

Capture uses WeasyPrint 68.1 from the API requirements and the bundled Changa
fonts in `backend/services/api/messaging/pdf_assets`. Install WeasyPrint's native
Pango/font dependencies for the deployment platform. Install the independent
veraPDF CLI and its supported Java runtime, then set `MESSAGING_PDF_VALIDATOR` to
its executable path (the default is `verapdf` on PATH). Acceptance verification
uses veraPDF 1.30.2. Both PDF/A-2u and PDF/UA-1 checks must pass for every generated
message and provenance component. Missing tools, timeouts, and validation errors
block capture; they never commit a partial record. The renderer cannot fetch
network resources or local files other than its bundled fonts.

Each rendering/validation subprocess is bounded to 60 seconds, within a total
600-second capture-generation budget. The WebUI allows 660 seconds for the
capture request. Configure the reverse proxy's request timeout to accommodate
this operation. The normal application transaction pool supplies capture and
cleanup connections. These operations do not create additional LISTEN connections;
the PostgreSQL connection-sizing calculation above still applies. Long captures
occupy a transaction while validating source permissions and preserving a
consistent amendment history, so include expected simultaneous captures in pool
load testing.

The default capture limits are 100 earlier messages plus the selected message and
provenance, and 50 MiB for all PDFs combined. The `MESSAGING_CAPTURE_` settings in
`.env.example` change those limits after restart; raising them requires capacity
and request-duration tests. A record capture requires the ordinary record-create
and destination permissions. An ordinary message draft is never a record capture.

Every API process runs a lifecycle worker. It snapshots gateway health every 15
seconds and starts cleanup at `MESSAGING_CLEANUP_INTERVAL_SECONDS` (default 3600).
`MESSAGING_CLEANUP_BATCH_SIZE` (default 500) bounds candidate pages, draft cleanup,
and transfer of group identifiers. Each connected group is locked and purged in
one transaction, even when larger than a page; a page boundary never splits a
conversation. Lock waits are limited to 3 seconds and cleanup statements to 60
seconds. A failed group is retained for a subsequent sweep. Large groups can
therefore remain stored until a complete attempt succeeds. Inspect the Monitor's
eligible-group age, group size, failures, and durations when tuning cleanup.

Envelope expiry and its restoration-period length are stored at send time.
Changing retention settings does not move existing expiry/restoration deadlines.
A manual deletion establishes its own deadline at that deletion. Restoring before
expiry returns the entry to normal expiry; restoring after expiry never extends
the original deadline. Capture drafts, unsent message drafts, and records do not
keep a messaging group alive. Captured records and immutable capture provenance
survive source purge under ordinary records-management rules.

Messages → Monitor requires `messaging.monitor`. It reports counters and mean
processing durations, current mailbox/expiry totals, bounded gateway and producer
pages, and cleanup-group observations from completed discovery attempts. Group
observations are not an instantaneous census before the worker has scanned them.
Gateway snapshots older than 45 seconds or a disconnected listener raise an
alert. Operational failures remain flagged until a successful corresponding
operation resolves the failure; counters remain cumulative. Metrics contain no
message bodies, subjects, recipient labels, or protected resource metadata.
Audit navigation additionally requires `audit.view`.

For deployment verification, use `tools/verify_messaging_pdf.py` with veraPDF,
Poppler (`pdffonts`, `pdftotext`, `pdftoppm`), and the API environment. It produces
English/Arabic PDFs, renderings, font reports, and independent validation reports.
Run database acceptance tests only through `tools/test_messaging.py`, which creates
fresh disposable databases, verifies upgrade parity, and drops them afterwards.

### Built-in legal-hold notifications

For an existing deployment, apply
`database/migrations/038_legal_hold_notifications.sql` after migration 037,
followed by `database/migrations/039_localized_notification_producer_names.sql`.
The fresh installer registers both hold types. Use `--activate-hold-notifications`
and the owner option during first administrator setup for immediate activation.
For upgrades, use the [deployment utility](../database/seeds/README.md#existing-database)
after the required migrations.

After reviewing the supplied English/Arabic templates in
`database/seeds/hold-notification-templates.json`, install and activate their
initial configuration with an existing active person account that has
`messaging.notifications.administer`:

```sh
backend/services/api/.venv/bin/python -m tools.configure_notifications --feature hold \
  --administrator-id ADMINISTRATOR_ID \
  --operational-owner 'Legal governance'
```

The command records administrator-attributed configuration history with source
`seeding`. It does not replace existing configurations or pending administrator
drafts. It fails atomically if any enabled language lacks a valid template;
additional languages require reviewed templates through Notification
Administration. Subsequent changes, disabling, previews, and test sends use
that existing administration screen. No production database was configured as
part of development verification.

Until configured, these optional producers are dormant. Once enabled,
assignment-delivery failure rolls back the associated hold responsibility
change. Reminder failures roll back the reminder checkpoint and are retried by
the API lifecycle worker. The worker checks roughly once a minute, in bounded
100-hold batches, using one ordinary pooled connection and a transaction-scoped
leader lock across instances. There is no new dedicated PostgreSQL connection.
Hold/end-date checkpoints prevent repeats even after the original notification
has been purged. No reminders are sent after expiry.

### Localized notification producer names

Apply migration `039_localized_notification_producer_names.sql` after 038, then
use the deployment utility to register the types. It fills missing
English and Arabic names without replacing existing names, localized wording,
active configuration versions, or message templates. Fresh databases use the
same files in the installer. No UI translation catalogue keys
are added for these entity names. Restart the API and WebUI to load the updated
name projection and rendering code if automatic reload is disabled.


### Message resource picker (migration 040)

After migrations through 039, apply
`database/migrations/040_message_record_aggregation_links.sql` before deploying
the record/aggregation-only message-link model. Fresh databases use the canonical
schema alone. The migration removes direct digital-component message/draft link
targets; message-to-record capture components remain unchanged. It fails safely
if unexpected component message links exist rather than deleting them.

Synchronize the nine new `resource_picker.*` catalogue definitions and Arabic
drafts through the normal seed/review workflow, then restart API and WebUI.
The Add resources dialog uses the existing record/aggregation search API and
full-text index, including its rollout setting, authorization, and indexing
freshness. No new search service or database connection pool is required.
See [implementation and verification](messaging-resource-picker.md).

For the local checkout on this machine, veraPDF 1.30.2 is installed in
`.local-tools/verapdf` (ignored by Git). The root `.env` sets
`MESSAGING_PDF_VALIDATOR` to its absolute executable path. Restart the API
after changing this setting. A temporary test installation under `/tmp` does
not configure the application, and should not be used as a permanent path.

### Legal-hold information governors (migration 043)

Apply `043_legal_hold_notification_governors.sql` before deploying producer
contract version 2. Approaching-expiry notifications include all active people with
effective information-governance roles. Apply migration 044 with the revised
assignment producer (contract version 3): assignment notifications go only to
the newly assigned person. Existing configuration versions and
wording are preserved; review existing personal-assignment wording before using
it for governors. New configurations use the neutral English/Arabic templates
in `database/seeds/hold-notification-templates.json`. For a new database, run
the separate hold registration file after the fresh installer.

Content and authentication policies are now database-owned Administration Settings.
Review and apply the extended legacy migration before deploying Phase 5 code; see
[application-settings-upgrade.md](application-settings-upgrade.md). Cleanup CLI
arguments are per-invocation overrides; omit them to follow database defaults.

Search/indexing policy and Audit Trail result caps are database-owned. Configure
them through Administration Settings after bootstrap; environment assignments no
longer enable scheduling or search. The removed WebUI flag has no authority.
See [application-settings-upgrade.md](application-settings-upgrade.md) for the
reviewed 34-key upgrade and [configuration-authority-inventory.json](configuration-authority-inventory.json)
for ownership, defaults, consumers, service templates and restart requirements.

## Disposition controlled rollout (through migration 072)

Use [the Phase 24 colleague runbook](disposition-rollout.md) for ordered existing
schema upgrades, fresh installation, per-database reviewed settings migration,
role/destination/SMTP/template prerequisites, worker startup and recovery. See
[the disposable rehearsal evidence](disposition-phase-24.md). This is rollout
preparation; persistent deployment requires explicit authorization. Migration 071
removes the temporary gates; destruction then uses the existing permissions and
workflow safeguards without a separate enablement step.

### Built-in File Administrator profile (migration 073)

New databases initialized from `database/schema.sql` include `FILE_ADMIN`
(File Administrator) with the approved 34-privilege baseline from demo. Existing
installations apply `073_file_administrator_profile.sql` after preceding
migrations. An exact existing profile is promoted in place, preserving its ID,
role assignments, metadata and translations. A conflicting code, name or privilege
set stops the transaction for explicit administrator reconciliation; the migration
never overwrites a customized profile. Reapplying an unchanged migration is safe.

This profile includes ACL management, security downgrading and correction of
record placement in closed aggregations. Existing resource permissions, clearance
and workflow checks still apply. Assigning this profile does not designate a role
as File Administrator: configure the organization's File Administrator role
separately. The migration does not assign roles or grant Information Governance
status. As with other built-in profiles, it cannot be deleted through the API;
its privilege composition remains administratively editable.

Verify standalone provisioning and upgrade safety with
`backend/services/api/.venv/bin/python tools/verify_file_administrator_profile.py`.
This creates and drops a uniquely named disposable database and checks all 34
privileges, dependency validity, exact-match promotion, migration reapplication,
and rollback on customized-profile conflicts. Canonical provisioning also
includes the existing `messaging.user_messages.exchange` privilege needed by
this profile. The fresh installer also loads the messaging privilege catalogue.

The default Arabic profile name is **مسؤول الملفات**, matching the existing
File Administrator terminology. Schema provisioning and migration 073 fill a
missing Arabic name while preserving existing administrator translations,
Arabic descriptions, and other languages. Deployment security review may tailor
the default privilege set, including ACL management and security downgrading.

### SA classification disposition reconciliation (migration 074)

`074_sa_terminal_disposition_actions.sql` contains the 254 code/action pairs
approved in `examples/fileplans/Sheet2.csv` (source SHA256 recorded in the SQL).
It changes only matching terminal classifications in scheme `SA`, preserving
retention periods and instructions. It does not create a scheme, classifications,
or missing retention rules. Databases without `SA` receive no classification
changes. Codes absent from either side remain unchanged; matching terminals
without direct retention rules stop the transaction for explicit reconciliation.
Repeated execution changes only mismatching actions.

The existing audit and disposition-recalculation triggers remain enabled.
When affected classifications have live aggregations, set the migration session's
`app.user_id` to an existing administrator with `classifications.administer`;
the migration supplies its audit source and change reason. Do not disable
triggers to bypass this requirement. Inherited resource eligibility may be
recalculated through the normal policy-change hooks; explicit aggregation
retention overrides remain unchanged.

This is an upgrade to existing file-plan data, not canonical schema DDL or a
file-plan seed. Validate it with
`backend/services/api/.venv/bin/python tools/verify_sa_disposition_migration.py`,
which creates and removes its own disposable database.

### SA retention instructions reconciliation (migration 075)

`075_sa_terminal_retention_instructions.sql` reconciles the instructions field
of matching SA terminal classification retention rules with the third column
of `examples/fileplans/Sheet3.csv`. The SQL records the CSV hash and embeds all
254 mappings, including multiline Arabic notes. Blank cells map to NULL.
Retention periods and disposition actions are preserved. Other schemes,
nonterminal classifications, and codes not in the CSV remain unchanged.
The migration is safe to repeat and does not create missing classification data.
A matching terminal without a direct retention rule stops the transaction.

As with migration 074, normal audit and policy-recalculation triggers remain
active; supply an existing `classifications.administer` user through the migration
session's `app.user_id` when affected live roots require that authorization.
Use `backend/services/api/.venv/bin/python tools/verify_sa_retention_instructions_migration.py`
for verification in an automatically created and removed disposable database.

### SA retention periods reconciliation (migration 076)

`076_sa_terminal_retention_periods.sql` embeds the 254 approved current and
intermediate period pairs from `examples/fileplans/Sheet4.csv`, with its source
hash. It updates only mismatching periods on matching SA terminal rules and
preserves instructions, final actions and all other schemes. Missing direct
rules require explicit reconciliation; missing schemes or unmatched codes are
not created. Repeated execution is a no-op once periods match.

Use the same authorized migration-session context described for migrations
074–075 when affected live roots require policy recalculation. Existing audit
and recalculation triggers remain enabled. Verify with
`backend/services/api/.venv/bin/python tools/verify_sa_retention_periods_migration.py`;
this creates and removes a disposable test database.


### Standalone disposition template management (migration 081)

Apply `database/migrations/081_organization_wide_disposition_templates.sql`
after migration 080 before deploying the new API/WebUI. Restart both services.
The upgrade permits shared template revisions without a source job, preserving
existing revisions and audit history. Fresh databases need only `schema.sql`.
Records Officers and Records Managers use Disposition → Document templates;
no new permissions or environment settings are required. See the organization-wide
destruction templates section in [Operations](operations.md).


### Unified review comments (migration 082)

Apply `database/migrations/082_unified_review_comments.sql` after 081, then
restart API/WebUI. This enforces nonblank rejection comments even with removal
proposals, and records a Manager's saved comments with new approval decisions.
It preserves existing history and requires no environment changes. New databases
use the latest `database/schema.sql`.

### Automatic assignment of a sole eligible destruction reviewer

Apply `database/migrations/083_single_eligible_reviewer.sql` to existing
databases. New databases receive the same behavior from `database/schema.sql`.
The migration preserves existing task assignments and audit history; it applies
to newly routed internal-review tasks. Restart the API/WebUI for the submission
confirmation that identifies the claimant. Existing reconciliation returns a
claimant who loses eligibility to the role queue. No environment changes.

### Claim a task without a reason (migration 084)

Apply `database/migrations/084_reasonless_task_claim.sql` to existing databases
and restart API/WebUI. New databases use `database/schema.sql`. Claim accepts
an omitted change reason while retaining actor/time audit, eligibility,
optimistic concurrency and retry checks. Release and reassignment still require
a reason. No existing tasks or history are modified; no environment changes.

### Claim guidance and partial proposal-target visibility

Restart API/WebUI after deployment. No SQL migration or environment change is
required. Synchronize the UI catalogue and use the explicit Arabic draft seed
utility with `--missing-only`; the three new Arabic drafts require administrator
review before publication. Existing tasks and access rules are preserved.

### Partial proposal and blocker visibility

Deploy and restart API/WebUI together. No SQL migration or environment change is
required. Current blocker reads now support authorized task recipients with
current root access; the response includes a bounded relationships array, with
each endpoint redacted independently. Partially redacted proposal rows include
only whitelisted review metadata and an authorized target summary. Synchronize
the UI catalogue and seed missing Arabic drafts with `--missing-only`; seven new
Arabic drafts await review and publication.

### Duplicate review proposal prevention (migration 085)

Apply `database/migrations/085_prevent_duplicate_review_proposals.sql` and deploy
API/WebUI together. New databases receive the same functions, guard and index
from `database/schema.sql`. No environment settings change. Existing proposal
rows/history remain untouched; legacy active duplicates require deliberate
reviewer withdrawal rather than automatic merging. The new save-time error is
`disposition_proposal_duplicate` (HTTP 409). Synchronize the catalogue and run the
explicit Arabic seed utility with `--missing-only`; seven new Arabic drafts need
administrator review before publication.


### Intermediate review completion with restricted related resources (migration 086)

Apply `database/migrations/086_intermediate_review_completion.sql` to existing
databases. New databases receive the same definition from `database/schema.sql`.
This database-only change allows File Administrator and Unit Manager completion
without revalidating earlier proposals under the intermediate reviewer's access.
It retains task/claim, root access, current-role, version, marked-removal and
routing checks. Proposal writes, Records Officer submission and final Records
Manager approval/application retain their full existing validation.

No task, proposal, decision or audit rows are rewritten; no task is automatically
completed and no new permissions are granted. A user whose earlier completion
failed because related resources were restricted can refresh and retry Complete
review. No API/WebUI restart, environment change, new translation or catalogue
synchronization is required. Protected related-resource details remain redacted
in both English and Arabic. See
[verification and rationale](verification/intermediate-review-completion.md).


### Stage completion recipient confirmations

Deploy the API and WebUI together and restart the managed stack to activate the
shared stage-handoff response and notification code. There is no database schema
migration or environment setting. Synchronize the UI catalogue and run the
explicit Arabic seed utility with `--missing-only` to add the five new generated
drafts without overwriting existing translations. Drafts remain unpublished for
administrator review. Both maintained artifacts preserve existing wording and
provenance; no administrator export is promoted. See
[stage handoff verification](verification/review-submission-return.md).

### Compact approval confirmation

Deploy the API/WebUI together for the read-only approval-summary endpoint and
compact count/next-step confirmation. No schema migration or environment change
is required. Synchronize the catalogue and run the explicit Arabic utility with
`--missing-only`; nine new drafts remain unpublished pending review. Existing
translations/provenance are preserved. See
[verification and preview semantics](verification/approval-confirmation.md).

Request delivery authorization (migration 087): apply
`database/migrations/087_manager_request_email.sql` to existing databases before
restarting API/WebUI. New databases use the updated canonical schema. This
function-only upgrade allows authorized Records Managers, as well as the
assigned Records Officer, to deliberately send the current approved request.
It creates no send attempts, changes no task assignments, and sends no mail.
SMTP and external-authority settings are unchanged. After approval, the Manager
opens the existing Evidence and documents view to verify/download the report
and request, then select Send by email. Existing translations are preserved;
the new Arabic guidance is an unpublished generated draft requiring review.

Destruction request presentation draft (migration 088): apply
`database/migrations/088_request_presentation_settings.sql` before starting the
updated API; fresh databases use canonical `schema.sql` alone. The migration
adds four nullable/defaulted Disposition settings without overwriting configured
values. Configure **Disposition organization name** if a special sending name
is wanted (otherwise the tenancy root is used), **Records Unit email** and
**Records Unit phone**, and optionally switch the values-language policy from
Arabic-first bilingual to the generating user's preferred language. Missing
contacts are displayed as Not specified; no contact values are invented.
These are database settings, with no new environment variables or templates.

The project request DOCX and checksum manifest are updated. Current request
version labels are provisional in this greenfield review; the owner will decide
when to consolidate the final file as v1 and remove superseded request drafts.
Uploaded database template revisions take precedence: an administrator must
adapt/upload an existing customized request to the new organization/year/root-row
placeholder contract before generating with it. Demo has no uploaded request
revision. Existing PDFs, their previews/downloads and email attachments are not
regenerated. Restart API/WebUI after deploying code/catalogues/packaged DOCX;
later business-setting changes follow normal settings freshness without restart.
Synchronize catalogue definitions and run the Arabic seed with --missing-only;
preserve existing translations and leave the ten new drafts unpublished for
review. No email is sent by the migration or verification.

Proposal execution report working layout: the packaged default is now
`proposal-execution-report.default.v2.docx`, with the Disposition organization
name, affected-root listing and complete executed-proposal listing. No database
migration or environment setting is added. Restart API/worker processes after
deploying packaged template assets because defaults are cached per process.
Existing saved reports, template revisions, audit records and execution results
are retained; report retries reuse the saved artifact. A previously uploaded
custom report template takes precedence and must be revised with the documented
organization/count placeholders and both independent repeating groups to use
this layout. Do not rerun proposal execution to obtain a report preview.


Migration `089_governance_terminal_search.sql` preserves identifying aggregation
and record titles/numbers on future destruction and enables governance-only
terminal-status metadata search views. Apply it before restarting API/WebUI.
It does not restore names previously erased or recreate any content index.
No new environment setting is required. Existing status-10 rows remain read-only;
existing issued certificates and permanent proof are not rewritten.

### Unified user administration and localized names (migration 090)

Apply `database/migrations/090_unify_user_translation_authorization.sql` before
restarting API/WebUI. Users' localized names/descriptions now require the same
`identity.users.administer` privilege as ordinary user administration. The old
`user.modify_metadata` privilege, its dependency edges and profile memberships
are removed; the two obsolete catalogue definitions are deprecated, preserving
stored translations and audit history. Existing user administrators need no new
grant. A profile that held only the retired narrow privilege is not promoted to
user administrator; grant the broader permission only through normal reviewed
profile administration if intended. Other entity translation rights are unchanged.
No new environment setting is required. Refresh open User editors after upgrade.

### Explicit final certificate task completion (091)

Apply `database/migrations/091_explicit_certificate_task_completion.sql` before
starting the updated API/WebUI on an existing database. Fresh databases use
`database/schema.sql` alone. Stop application workers while upgrading. The
migration leaves certificate bytes and destruction proof unchanged and returns
prematurely completed jobs with an open final certificate task to Active, with
an audited correction. Their Records Managers use **Complete this task** to
complete the task and job together. Downloads and email are optional. Restart
the local stack after applying the migration; catalogue synchronization imports
missing Arabic drafts for review without publishing them. No new environment
settings are required.


### Converted preview storage

Apply migration `118_converted_preview_renditions.sql` to existing databases before deploying the updated API, WebUI and session-cleanup worker. Restart those services after the migration. Each viewer retains one temporary PDF per visited converted component until close. While the viewer is open and connected, it renews its renditions every 2 minutes. Each successful renewal or authorized read sets the expiry to 10 minutes from that request. If the viewer is abandoned, the cleanup worker removes expired renditions on its next eligible pass (every 60 seconds by default). After a long sleep or disconnection, returning to the component may require a fresh conversion. Viewer-scoped reuse requires no migration beyond 118. The unlogged rendition tables contain temporary document bytes. For logical backups, exclude their data and retain their schema. See [converted preview cleanup and deployment](../specs/optimize-preview-rendering.md#cleanup-and-deployment) for table names, expiry and backup options.

### Loan extension decisions

Stop the API and workers. Apply
[migration 168](../database/migrations/168_physical_extension_managers.sql)
after 167. Deploy the matching API, worker and WebUI. Synchronize the
catalogue. Use the Arabic seed with `--missing-only` and review the four
new drafts. Use the canonical schema and baseline for a fresh installation.

The upgrade preserves loans, referrals, deadlines and sent messages.
It does not resend notices. Check that each Site has a request manager
with access to the applicable aggregations. Use the
[Staff queue](physical-space-operations.md#find-an-extension-request)
to find proposals that were pending before the upgrade.

### Group selectors and inventory, revision 1.61

On an existing database, apply [migration 170](../database/migrations/170_physical_claim_children.sql)
after 169. The transaction replaces one function. It does not rewrite
data or create an index. If the lock wait exceeds five seconds, retry
after the conflicting operation ends. Use the current schema and baseline
for a new database. Deploy and restart the API and WebUI. Synchronize the
catalogue. Use the missing-only Arabic seed for the new timeout draft.
See the [release checks](physical-space-release.md#space-performance-check-after-each-change).

### Physical request notification events

For revision 1.56, stop the API and its workers. Check that migration
168 is present. Record the pending and sent counts for
`physical_request_notices`. Apply [migration 169](../database/migrations/169_physical_notice_events.sql)
once. Check the counts again before you start the matching API.
Do not run an earlier worker with the new triggers. If the lock wait
exceeds five seconds, check for active writers and retry the complete
migration after the transaction rolls back.

The migration keeps the existing delivery IDs and all 28 configurations.
It does not resend messages or copy earlier actions into the event queue.
No catalogue, template or server setting change is necessary. A new
installation uses the current schema and baseline.

After restart, check the new work and the old queue separately.

```sql
SELECT (SELECT count(*) FROM physical_notice_events) AS pending_events,
       (SELECT count(*) FROM physical_notice_items) AS pending_items,
       (SELECT count(*) FROM physical_notice_authority) AS authority_rows,
       count(DISTINCT batch_key) FILTER (WHERE sent_at IS NULL) AS pending_groups,
       count(*) FILTER (WHERE sent_at IS NOT NULL) AS sent_references
FROM physical_request_notices;
```

The worker prepares item references in batches. It removes each event
and its authority rows when no items remain to prepare. It processes
existing pending groups without a new event. Compare counts over several
cycles. A pending group can wait for preparation, an alarm, a locked
item or its next attempt. Check `prepare_pending` and `deliver_pending`
separately if work accumulates. Do not repeat a completed user action.

### Physical request notification worker, revision 1.54

The transaction limits from revision 1.54 also apply to preparation.
The worker commits one delivery group at a time. Check the log for
`Physical request worker deferred` and the operation name. A lock
wait has a 250 ms limit. A statement has a two-second limit.
PostgreSQL closes the worker connection at the five-second transaction
limit. The pool replaces the connection. Check that a later cycle
processes the pending group. If deferrals continue, check the queue,
the duration of active transactions and the `SIReadLock` count in
`pg_locks`. Do not resend or delete individual notices.

### Physical request notification groups

Stop the API and notification workers. Apply
[migration 167](../database/migrations/167_physical_notification_batches.sql)
after 166. The migration locks the notice table, updates existing rows
and builds two indexes. Allow space for the updated rows and indexes.
Old messages retain their source IDs. The upgrade does not send messages.
Keep the 28 existing configurations, active versions and drafts.
For a new installation, use the current schema and baseline.

Deploy the matching API, worker and WebUI together. Synchronize message
definitions and run the Arabic seed with `--missing-only`. Review the four
new drafts before publication. Check one old link and a new grouped
delivery. See the [operating instructions](physical-space-operations.md#read-a-physical-request-notification).

### Delivery acknowledgement

Stop the API and workers. Apply [migration 166](../database/migrations/166_physical_delivery_acknowledgement.sql)
after 165. Allow time to rebuild the allocation constraint and custody
indexes. The upgrade preserves current loans and adds six application
settings. A new installation uses the schema and required reference data.

[Register the additional types](../database/seeds/README.md#notification-installation).
Activate the physical request category to install missing standard
templates. Check the six new types for receipt, reminder, Site alert,
Records Manager alert, non-receipt and redelivery. Keep existing versions.
Synchronize the catalogue and review the 31 Arabic drafts. Start the matching
API, workers and WebUI. Check the [working calendar](physical-space-operations.md#set-the-delivery-reminder-calendar).

Deploy the API, notification worker and WebUI together. A database with
migration 166 needs no additional migration for transaction recovery or
the calendar controls. Synchronize the catalogue. Review the three new
Arabic drafts and the revised help for working days. Keep the saved
calendar, delivery intervals and existing schedules. Verify that **Edit
working calendar** in **Physical requests** opens **General application
behavior**. Compare the summary with the four saved calendar values.

### Delivery windows and date proposals

Apply [migration 165](../database/migrations/165_physical_request_dates_review.sql)
after 164. Install the matching API and WebUI. Restart both services.
Synchronize the catalogue and review the 11 Arabic drafts. Check the
[date proposal workflow](physical-space-operations.md) with a worker who
can review and a worker who cannot review. Earlier suggestions still
require a reviewer to send the dates. Do not change old requests during
the upgrade. A new database uses the current schema.

### Movement and physical request explanations

Apply [migration 164](../database/migrations/164_physical_movement_reasons.sql)
after 163 and before the matching API and WebUI. Restart both services.
Synchronize the catalogue. Review the Arabic draft for `spaces.ui.pack_hint`.
Keep published text until review. Check routine packing without a reason
and a Missing declaration with a reason. Check the movement history for
both operations. This upgrade does not rewrite existing events.

### Approval of physical requests and loan extensions by the requester

For an upgrade, apply [migration 163](../database/migrations/163_physical_self_approval.sql)
after 162. A new installation uses the current schema. Install the matching
API and WebUI. Synchronize the catalogue on the same database. Keep the
retired question and its translation history in the database. Add the two
missing Arabic drafts and review them before publication. Restart the services.
Verify that a qualified requester can approve without an explanation.
Check that an unqualified requester cannot approve.

### Advance approval of physical requests

On an upgrade, apply [migration 162](../database/migrations/162_physical_advance_booking.sql)
after 161 and before the matching API and WebUI. A new installation uses
the current schema. No data conversion or new privilege is necessary.
Synchronize the catalogue on the target database. Add the seven missing
Arabic drafts and review them before publication. Restart the services.
Check that an earlier loan can permit a later booking. Check that picking
stays unavailable until staff confirm reshelving.

### Physical request explanations

For an upgrade from 159, apply [migration 160](../database/migrations/160_physical_return_requests.sql).
Then apply [migration 161](../database/migrations/161_physical_request_explanations.sql).
Schedule the change when no worker is updating request items. The migration
needs an exclusive lock on the line table. Install the matching API and WebUI.
Synchronize the catalogue on the same database. Add missing Arabic drafts
without replacing existing translations. Review them before publication.
A new installation includes both checks.

A routine action can now store a null explanation. Do not restore the old
column constraint or fill previous entries with made-up reasons. If necessary,
restore the previous clients and keep the new schema. Check the
[request rules](../specs/physical-records-and-space-management.md#explanations-for-physical-requests).

### Physical request picklist

For an upgrade from 158, apply [migration 159](../database/migrations/159_physical_request_dates.sql).
Use the canonical schema for a new installation. Deploy the API, WebUI,
catalogue and [Word template](../templates/physical-requests/README.md) together.
Keep `templates/physical-requests/picklist.default.docx` under the application
root. Preserve the administrator's `picklist.custom.docx` on each API server.
The API uses LibreOffice and the document size and conversion time limits.
Check the Arabic and English text on a multi-page A4 preview. Check the
PDF download. A print failure must leave the request unchanged.

### LibreOffice conversion pool

The API uses this pool for physical request picklists and document previews.
Deploy the bundled Changa font with the API. Each private worker profile
includes the font and blocks macros and automatic Writer link updates.
Each worker exports a small Word document before it accepts work.
Picklist export keeps the original image resolution and uses lossless
compression. Other document previews keep their normal export options.
Install the updated [API dependencies](../backend/services/api/requirements.txt)
before the restart. The API now uses `zxing-cpp` to check each barcode.
Install [picklist_pool.py](../backend/services/api/picklist_pool.py) with the
API. Set `PICKLIST_WORKERS=2` in the API environment for two Python processes
per launcher. If the setting is absent, the API uses two. Use a positive
integer. Restart the API after installation or a change to either limit.
Local startup adds the missing default. Update the service environment
separately for a server installation. No database migration is necessary.
A change to the
[Word layout](../templates/physical-requests/README.md) alone needs no restart.
If previews are slow, check the queue and conversion times before you
change the worker count. An additional worker uses more memory.

Set `LIBREOFFICE_WORKERS=2` in the API environment or the local `.env` file.
The launcher reads a positive integer at startup. The default is two.
An explicit value of one stays in effect after upgrade. To change the
number of workers, edit the API environment
file and restart the API service. Each API service instance or replica gets its
own pool. Four Uvicorn request processes under one launcher share the configured
count. WebUI and indexer services do not start conversion workers.

The Python processes fill the Word file and complete the PDF. A process
is free for other picklists while Writer works. The launcher replaces a
process that exits. Both pools use private local sockets. Keep the temporary
directory available to the API account. Allow memory for both pools on
each replica. Check the [worker measurements](physical-space-release.md#picklist-preview-performance)
before you increase either limit. A long Writer queue and a long wait
for a Python process have different causes.

After you install the [picklist transfer update](physical-space-implementation.md#revision-147),
restart the API launcher and its workers. No setting or database change
is necessary. If a worker reports a communication failure during receipt,
check for an incomplete request or a timeout. For a failure during
transmission, check whether the caller stopped before the reply was
complete. For a document processing failure, check the Word or PDF step.
The warning gives the operation and the error type. Keep document contents
out of the log.

Deploy [picklist_writer.py](../backend/services/api/picklist_writer.py) beside
[office_pool.py](../backend/services/api/office_pool.py) on the API host.
Restart the API launcher after the upgrade. Wathiq starts, checks and stops
the headless Office processes. Do not start a separate listener or Python service.
The API uses its own interpreter. Each Office process loads its Python
script provider from the installed Office package. Wathiq puts its script in
a temporary private profile. Keep the Office installation read-only.
No new setting, database change or WebUI update is necessary.

- On macOS, use the signed LibreOffice application for the processor type.
  Set `LIBREOFFICE_BINARY` to the app's `Contents/MacOS/soffice` executable.
  Keep [macOS security checks](https://support.apple.com/en-us/102445) enabled.
  Do not launch the bundled Python executable separately.
- On Debian, install Writer, `python3-uno` and the
  [Python script provider](https://packages.debian.org/trixie/libreoffice-script-provider-python)
  from the same distribution. Include Calc and Impress for spreadsheet and
  presentation previews. Keep the other installed document filters and fonts.
  For other Linux systems, use the matching Office packages.

Use two Office workers by default on both platforms. A worker with
embedded PyUNO exports picklists and previews for Word DOCX, Excel XLSX
and PowerPoint PPTX. Other Office conversions use the command
converter. The launcher removes virtual environment folders from the
Office executable search path. Keep the system programs on that path.

Check the API readiness log for each slot. The method `pyuno` indicates
that a picklist, a Word preview and a command export produced test PDFs.
Open a workbook and a presentation to check the installed Calc and Impress filters.
A Python startup failure causes the supervisor to remove the private profile
and try Java UNO in a new profile. The log shows `persistent` for Java.
For this fallback, keep [PicklistWriter.java](../backend/services/api/PicklistWriter.java)
with the API. Install a JDK with source launch support (11 or later).
Put `java` on the service path. Include the matching Office Java bindings
and native pipe library. On Debian use `libreoffice-java-common`.
Java requirements for other services stay the same.

A `command` readiness entry indicates that neither helper started.
Check the script file, provider packages, service account and temporary
folder permissions. Restart the API after a correction. With either
`persistent` or `command`, all ordinary previews on that slot use the
command converter. Check the [mixed workload](physical-space-release.md#verify-the-shared-office-workers)
after an upgrade. A failed user export does not select another method.
After an upgrade, print a test picklist with Arabic and English text.
Check the first and last barcodes against the aggregation numbers.
Test four workers on a separate host or in the disposable browser runner
before you increase the deployment value. Check memory use under load.

The launcher starts a supervisor with a private Unix socket. Each slot owns an
isolated LibreOffice profile. More slots permit more simultaneous exports and
retain more idle memory. The original conversion timeout includes queueing.
A worker's startup probe performs an actual PDF export. The supervisor replaces
exited workers, and retries unavailable startup slots after a delay. Missing
LibreOffice affects conversions while other API functions remain available. A
crash during export permits one retry by an available slot within the same
deadline. An exhausted deadline fails that preview and retires the stuck
worker. Worker startup and conversion failures appear in the API service log.

A slot checks the resident process on each idle accept cycle (about 250 ms).
During a job it checks for process exit about every 200 ms. A live but hung
process is detected by the conversion deadline. If startup fails, that slot
waits ten seconds and tries again before accepting work. Requests share a Unix
socket queue. When a resident exits during an export, its slot discards the
partial PDF and signals the requesting API process to requeue once. The next
available healthy slot can accept it. With one worker the retry can wait for
the replacement to finish its readiness export. Queue wait, retry and conversion
share the original deadline. An ordinary document/export error returns a
failure and recycles the slot. The supervisor receives the processing-copy
lock descriptors with the job and holds them until conversion or termination
of the failed converter completes. On normal launcher shutdown it stops the
residents and removes their private profiles.

Worker recovery takes place inside the supervisor. If the supervisor itself
terminates unexpectedly, restart the API service to create a fresh supervisor,
socket and pool. The API health endpoint checks API availability. Check the API
service log for converter readiness, worker PID changes and export failures.
