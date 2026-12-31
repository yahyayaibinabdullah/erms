# Project instructions

## Writing standard

Use ASD-STE100 Simplified Technical English (STE) for all specifications,
documentation, and code comments.

## Writing specifications

Before you create or substantially revise a feature specification, read and
follow the [illustrated specification prompt](docs/prompts/specifications/write-illustrated-specification.md).

- Use the standard document structure. Explain each major design decision.
- Include realistic examples, conceptual illustrations and clickable mockups
  where applicable.
- Complete the mandatory specification quality checklist before you present
  the specification for approval. Report gaps and identify open decisions.
- Preserve approved decisions and links from requirements to implementation
  and acceptance checks.
- Start implementation only when the user explicitly authorizes it.

See the [agent prompt library](docs/prompts/README.md) for other tasks.

## Git workflow and user control

- Work on the existing branch provided by the user. Keep all changes local and
  uncommitted so the user can test them before deciding what to commit or push.
- The user handles branch creation, commits, and pushes to origin. Never perform
  these actions automatically. Only perform one if the user explicitly instructs
  the agent to perform that specific action; do not infer permission from a
  request to implement, refactor, test, continue, or complete a phase.
- Do not create, switch, rename, or delete branches, or create another worktree,
  without the user's express approval. Do not use a new branch or worktree as an
  unapproved workaround for isolation, review, or CI.
- Do not amend commits, reset or rewrite history, merge, rebase, cherry-pick,
  revert, or discard existing changes without explicit instructions for that
  operation. Preserve the user's work and Git state.
- Do not push code, open pull requests, or otherwise publish repository changes
  without explicit authorization. A need to run CI does not grant permission to
  publish. Run authorized local checks and clearly report any CI verification
  that remains outstanding.

## Local stack lifecycle

- `./run-local-stack.sh` without a mode retains foreground/Ctrl-C operation;
  `up`, `down`, `status` and `restart` manage the recorded stack. See
  `docs/local-tooling.md` for ownership, health and timeout behavior.
- Stack logs and process state belong in gitignored `.runtime/local-stack/`.
  Preserve process identity checks and do not stop reused external services.

## Local email testing

- Use root `./run-maildev.py up|down|status|restart` for local MailDev testing;
  setup, TLS trust and runtime options are documented in
  `docs/local-tooling.md` under “Local MailDev with TLS and MCP”.
- `./run-local-stack.sh` starts/reuses MailDev automatically and stops only an
  instance it started. Keep the helper's lifecycle ownership checks intact.
- Keep certificates, keys, captured messages and logs in gitignored
  `.runtime/maildev/`. Never disable SMTP certificate validation or change
  persistent database settings merely to run a test. Never stop an unrelated
  MailDev process to free a port; use the launcher's port options instead.

## Specification fidelity

- An approved specification is the authoritative product contract. Implement
  exactly what it requires; do not invent privileges, entities, workflows,
  states, API contracts, UI behavior, or other product requirements that are
  not stated in the specification or separately requested and approved by the
  user.
- If implementation appears to require a product-level addition or departure
  from an approved specification, stop and obtain the user's explicit approval
  before making that change. Do not treat a technical shortcut, convention, or
  inferred preference as approval.
- Maintain requirement-to-implementation-to-test traceability for specified
  features. Do not declare a phase or feature complete while an approved
  requirement lacks implementation or verification evidence.

## API route authorization

- Declare the access rule where the route is defined. A route governed solely
  by one `require_global_privilege` dependency derives its policy from that
  dependency. Use `@operation_policy` next to the route for other policies,
  including resource and workflow access.
- Generate the registry with `PYTHONPATH=. backend/services/api/.venv/bin/python
  tools/generate_policy_inventory.py`. The JSON is generated output. See
  [the API policy guide](docs/api-policy-inventory.md).
- For new or changed protected routes, test allowed and denied requests through
  the API. When access is scoped, include a signed-in caller who lacks access
  to the specific resource or workflow.

## Environment variable templates

- Any change to `.env.example` must reconcile local `.env` handling and all
  relevant example environment files in the same change, including
  `api.env.example`, `webui.env.example`, `text-indexer.env.example` and any
  example files introduced in the future. Discover the current files across
  the repository; the list below is not exhaustive. Preserve private `.env`
  values, keep service-specific settings scoped to their consumers, document
  intentional differences, and extend template consistency checks when adding
  a new example file. Run `python3 tools/check_configuration_authority.py`
  before handoff.
- Every newly added environment variable must be documented in `.env.example`
  and every relevant service template in the same change. A code default does
  not replace template documentation. Apply the same reconciliation when
  renaming, changing the default of, or removing a setting.
- Check the API, WebUI and text-indexer templates according to the actual
  consumer: `.env.example.api`, `.env.example.text_indexer`,
  `backend/services/api/deploy/api.env.example`,
  `frontend/webui/deploy/webui.env.example`, and
  `backend/services/text_indexer/deploy/text-indexer.env.example`. Do not add
  another service's settings to a service-only template.
- `backend/services/api/deploy/api.env.example` is the authoritative API
  template. Edit it, then run `python3 tools/sync_api_env_template.py` to
  regenerate `.env.example.api`; never edit the generated copy directly.
  Run `python3 tools/sync_api_env_template.py --check` before handoff.
- Document each setting's purpose, default or required value, service ownership,
  and restart requirements. Keep intentional local/server default differences
  explicit. Use safe placeholders for credentials and machine-specific paths;
  never copy private `.env` values into tracked templates.
- Existing private environment values must be preserved. Local stack startup
  appends missing safe defaults through `tools/reconcile_local_env.py`; it does
  not update production environment files. Include deployment upgrade guidance
  when a new setting requires manual configuration, and report template changes
  and any operator action in the implementation handoff.

## Database-backed tests

- Never run a test suite against the development, staging, production, or any
  other persistent ERMS database.
- Before a database-backed test run, create a new uniquely named disposable
  PostgreSQL database dedicated to that run.
- Initialize the disposable database from the repository's canonical schema or
  the migration path required by the test.
- Point the complete test process, including fixtures, at that disposable
  database only.
- After the run finishes, whether it passes or fails, terminate remaining
  connections if necessary and drop the disposable database cleanly.
- Report database creation and cleanup failures; do not silently leave test
  databases behind.

## Independent SQL review

- Before you write SQL, identify the expected data volume, access rules,
  result order and work limit. Consider empty, selective and broad inputs.
  Check how often each table, function and recursive step can run.
- A different agent must review **all new or changed SQL** for correctness
  and efficiency before you mark the work complete. This includes SQL in
  application code, generated statements, schema definitions, migrations,
  scripts, test fixtures and diagnostics. Give the reviewer the requirements,
  SQL, test results and relevant execution plans. Self-review is insufficient.
- For queries, use representative data and worst-case data. Inspect actual
  rows, loops, rows removed, index use, buffers and temporary I/O with
  `EXPLAIN (ANALYZE, BUFFERS)` where applicable. Use disposable databases
  for tests. Check repeated scans, row estimates, join growth, repeated
  authorization checks and work before pagination. Justify necessary scans.
  A small result, a fast small test or an available index is insufficient.
- Check correctness, permissions, concurrency and transaction boundaries.
  For DDL and migrations, also check locks, rewrites, data preservation
  and agreement between fresh installations and upgrades.
- Resolve findings. Repeat the affected tests and have the other agent
  review the final SQL. Record the review, evidence and disposition of
  findings in the handoff. If independent review is unavailable, report
  the outstanding review and leave the SQL work incomplete.

## Search and filtering performance

- Limit changes to search code to those required by the feature the user has
  requested. Do not expand feature work into unrelated search performance
  optimization. Such optimization is separate work for a separate session
  explicitly requested by the user. Variable benchmark timings alone do not
  authorize unrelated search changes.
- When a search performance sample exceeds three seconds, retain the timing
  and relevant evidence, and report it to the user for future dedicated
  optimization work. Do not start optimizing search during unrelated feature
  implementation in response to that result. Report failed timings honestly;
  this reporting rule does not turn them into passes.
- Separate representative-usage measurements from stress tests. Representative
  cases must follow the actual UI's page sizes, request pattern and plausible
  data distribution. For the classification browsing tree, use 50-item batches
  and about 100 immediate child aggregations per tested parent aggregation; distribute
  roots across classifications instead of concentrating the repository in one
  branch. This is a test profile, not an application limit.
- Require bounded interactive page requests to finish within three seconds,
  including 50/100-item pages from a classification containing 50,000 roots.
  A stress label or large total collection does not exempt a paged request.
  Unpaged bulk listings/exports and throughput stress tests need separately
  stated budgets; do not apply the page-response limit to returning all 50,000
  items at once. Record/report page-limit failures without starting unrelated
  optimization. Report
  sample counts, median, p95, maximum and every above-target sample, with
  dataset, concurrency and host conditions. Compare regressions only across
  equivalent profiles and conditions. Do not infer normal UI latency from a
  deliberately extreme branch or batch size.
- In both profiles, correct results, permissions, ranking, deterministic order,
  complete pagination and bounded responses are mandatory. Separate correctness
  failures from timing observations. Keep historical samples and stress cases;
  adding a representative profile must not erase earlier findings.
- Before optimizing search/filter SQL, read
  [the PostgreSQL optimization lessons](docs/postgresql-search-optimization-lessons.md)
  and [the benchmark history and acceptance decision](docs/search-performance-benchmarks.md).
  Preserve the measured cause, failed approaches and validation conditions;
  do not apply a prior query's planner workarounds without new plan evidence.
- These rules apply to every search, filter, count, selector and paginated list
  in Wathiq, including Global Search, Advanced Search, records and aggregations.
- Perform text matching, relevance scoring, authorization, filtering, sorting
  and page selection in PostgreSQL. Never download candidates to evaluate or
  rank them in Python or the WebUI.
- Use indexable predicates to find candidates before expensive enrichment.
  Resolve effective roles, privileges, clearance, contextual grants and inherited
  ACL sources as sets shared across each SQL branch. Do not call the same authorization
  function repeatedly per hit, file, chunk, count or projection. Reuse the
  canonical batch authorization implementation and verify equivalent decisions.
- Never parse the same phrase for each document or chunk. Reuse parsed queries
  for scoring and fixed-configuration predicates for candidate selection. Use the
  existing full-text indexes where selective. Inspect actual execution plans;
  an index existing or an SQL statement containing LIMIT is not performance proof.
- Apply authorization before the result cap. Preserve complete ranked results,
  deterministic tie-breaking and current permissions on every page. Never meet
  a timing target by cutting off candidates before ranking or weakening access.
- Global Search, Advanced Search/saved execution, and aggregation/record page
  filters share one `search_results_cache` slot per login session and connected
  NiceGUI `client.tab_id`, with user, list-ID and query-fingerprint checks. Do not
  introduce a per-screen cache or a page-construction UUID. Paging must reuse
  submitted criteria and silently rebuild a replaced/expired list. Relationship
  selectors must not replace the tab's slot. See the Advanced Search cache contract.
- Fetch snippets, capabilities and display details only for the returned page.
  Avoid one API/database round trip per hit and repeated full searches for paging.
- A result cap bounds output, not necessarily database work. Verify broad matches,
  empty matches, selective criteria, denied access and realistic data volumes.
- Changes to search SQL, indexes, permissions or result processing must run the
  repeatable correctness/performance gate in `tools/check_search_performance.py`.
  Its disposable fixture exceeds 50,000 aggregations and 150,000 records.
  Keep the 1,000-result cap where applicable. Label representative and stress
  profiles and evaluate/report their timings according to the rules above;
  averages and medians must not conceal individual above-target samples.
- Extend performance coverage to each new or changed search/filter flow and its
  worst-case criteria. A passing benchmark for an unrelated endpoint is not
  evidence that the changed flow is fast.
- Preserve a report of dataset sizes, query criteria, exact expected counts,
  ranked IDs/scores, all response timings, execution plans and database cleanup.
  Record PostgreSQL's JIT availability and compilation time: a local build
  without LLVM can hide seconds of compilation in the production Linux build.
  Preserve the search-scoped JIT setting and its pooled-connection restoration
  tests; do not change server-wide planner settings to make a benchmark pass.
  Fix correctness failures before declaring verification complete. Report slow
  timings for separately authorized optimization; do not claim an unmeasured
  representative profile is fast or convert a target overrun into a pass. See
  `docs/search-performance.md` for the reproducible procedure and measurement scope.
- Also run `tools/check_large_text_search_performance.py` for full-text scoring
  or evidence changes. Its fixed corpus is mostly single-chunk files, with
  10/100-chunk outliers and larger vectors. Small repetitive vectors can hide
  TOAST reads, repeated scoring and unnecessary headline generation. Inspect
  actual loops at chunk and metadata score-producing nodes: an estimated single candidate
  must never rescore an entire batch for every actual candidate. Preserve
  chunk-local matching and the explicit multi-chunk limitations in the spec.
- The user accepted the 14 November 2026 compressed-storage baseline as good
  enough for now, with the documented latency exception in specification
  revision 0.44. Do not reopen that tuning round solely because its retained
  samples exceed 3 seconds. This exception does not weaken future gates, excuse
  new regressions or turn a failed sample into a pass. Preserve the failures
  and keep MAIN/LZ4 rather than adopting the uncompressed experiment.
- Physical vector-storage changes must preserve lexemes, positions, weights,
  configurations and exact scores. Verify actual `pg_column_compression` values;
  a column policy does not rewrite existing or copied compressed datums. Test
  populated upgrades and overflow-sized vectors, document rewrite locking/space
  and maintenance, and compare complete API timings before adopting new indexes
  or memory allowances. Less spill alone is not a performance pass.

## Physical space performance

- After any change to space management, run the
  [large space benchmark](docs/physical-space-release.md#space-performance-check-after-each-change).
  Use `PYTHONPATH=. backend/services/api/.venv/bin/python tools/check_space_performance.py`.
  Keep the 78,524-space Site and the separate populated API fixture.
- Run the browser measurements without other test suites on the same host.
  Compare equivalent runs. Keep the original baseline and the new report.
  Report each regression, each sample above three seconds, and database cleanup.
  Do not replace the baseline or change a threshold to make a run pass.

## Canonical database SQL

- SQL files must contain portable PostgreSQL SQL only. Never put `psql`
  meta-commands such as `\\i`, `\\ir`, `\\set`, or `\\copy` in any `.sql` file.
- `database/schema.sql` is the complete, self-contained latest schema for a new
  empty database. It must never include, invoke, or otherwise depend on a
  migration file.
- A new empty database is initialized from `database/schema.sql` alone.
- Migration scripts exist only to upgrade an existing database containing
  data. Repeat required DDL in `schema.sql`; do not make the canonical schema
  execute migrations.
- Seed scripts are separate from schema creation and migrations. They must
  target the latest canonical schema, must not be invoked by `schema.sql`, and
  must not be disguised as migrations even when SQL must be repeated.
- Event-history rows created by seed scripts or seed utilities must use source
  `seeding`; source `migration` is reserved for actual database upgrades.

## Dates and times in Wathiq

For each new feature or change, follow the
[date, time and timezone contract](specs/internationalization-and-user-preferences.md#10-date-time-and-timezone-contract)
from the WebUI through the API to PostgreSQL and back.

- Identify each value as a calendar date, local date and time, instant, or
  duration. Keep calendar dates as `YYYY-MM-DD` and PostgreSQL `date`.
  Do not apply a timezone to a calendar date.
- Use the shared WebUI locale services and the user's effective IANA working
  timezone for local input and display. Do not use the device or server
  timezone. Reject a time that does not exist. If a time occurs twice, ask
  the user to select the earlier or later occurrence. Show localized errors.
- Send instants to the API in RFC 3339 format with an explicit offset.
  Reject instants without an offset. Return UTC with `Z`. Use PostgreSQL
  `timestamptz` and UTC sessions. Preserve the instant and its precision when
  users open, edit, save or share data.
- Apply these rules to filters, ranges, lists, saved queries and paging.
  Test the complete round trip in English and Arabic. Include a non-UTC
  timezone, a date boundary, and daylight-saving gaps and overlaps where
  applicable. Verify the stored value and the displayed value.

## When to require a reason in Wathiq

Keep mandatory reasons for exceptions, discrepancies, adverse decisions and
unusual interventions. Apply this principle to all new and changed Wathiq
interfaces. Follow the [WebUI guidance on reasons](docs/webui-design-language.md#85-when-to-require-a-reason).

- For a routine action, omit the reason field when the action and its recorded
  details explain the change. Do not ask users to repeat a known cause.
- Require an explanation when the decision or exception needs information
  that the system cannot supply. Ask a specific question. Make useful extra
  context optional.
- Preserve the full audit trail even when there is no explanation. Never
  insert filler text. Test routine actions and exceptions in English and Arabic.
- Follow the approved feature specification. If it conflicts with this
  principle, identify the conflict and obtain approval before changing it.

## WebUI layout and RTL troubleshooting

- Start layout and RTL troubleshooting with standard NiceGUI components,
  documented configuration, layout APIs, and supported direction settings.
  Explore and exhaust applicable NiceGUI solutions before using lower-level
  Quasar primitives or custom/bare CSS overrides.
- For tricky or persistent layout/RTL problems, use the in-app browser to
  reproduce and inspect the rendered UI before changing layout code. Inspect
  component structure, effective direction, computed styles, and dimensions;
  do not randomly change CSS to see whether it works.
- Base each fix on an observed cause. If a Quasar or CSS fallback is necessary,
  document the NiceGUI options investigated and why they cannot solve it, keep
  the fallback narrowly scoped, and verify the result in both LTR and RTL.
- For every new or changed field, follow the
  [bilingual field placement contract](docs/webui-design-language.md#192-field-placement-in-english-and-rtl-interfaces).
  Verify labels, placeholders, hints, leading icons and trailing controls in
  English and Arabic, including open menus and focused or populated fields.
  Apply technical-value direction to the value itself.
- Follow the detailed troubleshooting order in
  `docs/webui-design-language.md` section 19.1.

## Frontend table design

- Never introduce a raw or default-styled NiceGUI `ui.table`.
- Before adding or changing a table, inspect a comparable Wathiq table and
  reuse its established presentation and interaction pattern.
- User-facing tables must use Wathiq's standard light-blue headers, borders,
  spacing, typography, action treatment, filtering where relevant, sortable
  columns, pagination controls, and deliberate empty/loading/error states.
- UI table work is incomplete until its rendered appearance has been compared
  with existing Wathiq tables in a live browser.

## WebUI performance

- All work under `frontend/webui` and its supporting API routes must follow the
  normative `docs/webui-performance.md` contract.
- Do not reintroduce catalogue parsing on message-render paths, duplicate page
  requests, serial independent requests, destructive dashboard loading states,
  or optional assets on the initial authenticated critical path.
- Never perform synchronous database/pool/lock waits on an async request's
  event loop. Keep authentication's complete transaction and cleanup in its
  worker thread; preserve session-update serialization without conflicting
  unnecessarily with search-cache foreign-key references. Changes here require
  concurrent lock-wait and revocation regressions, not just single-request tests.
- Every new cache must define its scope, key, freshness policy, invalidation,
  failure behavior, and identity/language isolation.
- Performance-sensitive UI work is incomplete until repeated navigation,
  background-task abandonment, data freshness after mutation, and both LTR and
  RTL behavior have been verified.
- Never call `api.list(resource)` for a tenant-grown collection such as users,
  roles, organization units, classifications, aggregations, records, or holds.
  Use true server pagination or a bounded type-ahead selector. A client-side
  pagination control over a 100/500-row download is not pagination.
- Apply authorization, submitted filters and deterministic sorting on the server
  before selecting each page. A page-size limit applies to one response.
  Every matching row must remain reachable unless the screen's approved
  contract explicitly limits the full result set.
- For filters with Search or Apply, keep draft inputs separate from the last
  submitted query. Paging uses the submitted query and changes only the page.
  A new submission starts at the first page. Regression tests must exercise
  paging with edited but unsubmitted controls and reach results beyond any
  cap being removed. See [the pagination contract](docs/webui-performance.md#paginated-results-and-submitted-filters).
- Relationship controls must use bounded remote search, retain selected values,
  and fetch individual selected IDs when needed. Hierarchy views must page each
  branch independently; never download a complete hierarchy to calculate one
  row's inherited state.

## Translation artifacts during WebUI development

- Before adding, changing, or removing any user-visible WebUI text, read and
  follow sections 7.5 and 7.8.1–7.8.4 of
  `specs/internationalization-and-user-preferences.md`.
- Treat `frontend/webui/i18n/messages.ar.generated.json` as the canonical merge
  base. It may contain administrator-curated translations promoted through the
  Translation Administration export workflow; it is not disposable generated
  output.
- Merge by `message_key`. Preserve administrator-authored, imported, reviewed,
  and published wording and provenance. Generate only missing new keys or
  explicitly invalidated machine-generated values. Never regenerate the whole
  artifact over curated translations.
- Always provide generated Arabic drafts for untranslated active UI keys in
  the same change; do not leave English source copies for later translation.
  For the authorized local `demo` database, use the explicit Arabic seed utility
  with `--missing-only` to fill missing drafts after catalogue synchronization.
  Preserve all existing translations and leave drafts unpublished for review.
- Keep retired message keys out of the checked-in English and translated
  catalogues. Let sync deprecate their database definitions and preserve
  published translations, publication metadata, and audit history.
- Keep `frontend/webui/i18n/messages.en.json` sorted lexicographically by the
  complete contextual `message_key` after every catalogue edit. Reorder every
  maintained language artifact to that exact sequence without changing its
  text or provenance. Source discovery, insertion, database, and merge order are
  never valid catalogue ordering rules.
- Database-only administrator edits are invisible to source control until a
  complete export is deliberately promoted to the checked-in artifact. If a
  newer export is known to exist but is unavailable, stop artifact replacement
  and obtain it rather than overwriting those edits.
- UI work is incomplete until English and maintained-language active-key
  coverage agrees and placeholder, blank, terminology, stale-key, provenance,
  and artifact-hash checks pass. State the artifact/key changes and remaining
  review requirements in the implementation handoff.
