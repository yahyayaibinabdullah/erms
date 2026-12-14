# Compatible aggregation medium changes

The compatible medium changes were approved on 29 October 2026. The storage and
loan checks were approved on 14 December 2026. See [the resource-medium specification,
section 8.1](../specs/resource-medium-vital-status-review-and-location.md#81-aggregation-medium-changes--approved-29-october-2026).

An authorized user can edit the medium of an open aggregation containing
records when the resulting hierarchy remains compatible. A reason is required.
The change records `MEDIUM_CHANGED`, including the actor, reason and old/new
values. Existing permissions, holds, closure rules and version checks apply.

| Contents and proposed change | Result |
| --- | --- |
| Physical records; Physical → Mixed | Allowed |
| Digital records; Digital → Mixed | Allowed |
| Only digital records, no storage assignment or active loan, Mixed → Digital | Allowed |
| Only physical records; Mixed → Physical | Allowed |
| Any physical/mixed record; Mixed → Digital | Rejected |
| Any digital/mixed record; Mixed → Physical | Rejected |
| Physical records; Physical → Digital | Rejected |
| Digital records; Digital → Physical | Rejected |
| Empty root aggregation with no storage assignment or active loan, any medium change | Allowed |
| Explicit current or assigned location or box, Physical or Mixed → Digital | Rejected |
| Active physical loan, Physical or Mixed → Digital | Rejected until staff complete the return and clear any explicit storage assignments |
| Child aggregation whose medium would differ from its parent | Rejected |
| Incompatible record draft | Rejected |

Child aggregations must continue to match their parent. Mixed permits records
of any medium; Digital and Physical permit matching records only. Validation
covers the complete subtree and its drafts. Descendants, digital components
and drafts are never converted, deleted or discarded automatically.

For a change to Digital, check both locations and both box assignments on the aggregation.
Missing and Outside registered spaces count as explicit locations. An inherited location
alone does not block the change. Approval alone does not start a loan. After dispatch,
the loan blocks the change until staff confirm reshelving. If the requested aggregation
and the dispatched unit differ, the loan check applies to both. Changing between Physical
and Mixed keeps existing assignments.

The editor reports a specific localized error and marks Medium for medium
incompatibility. Missing reasons have their own message. Failed saves preserve
entered values; selecting another medium clears the field error. Internal SQL
and hidden resource identities are not shown.

## Implementation and upgrade

Existing PATCH contracts remain unchanged: `medium`, `If-Match`, and
`X-Change-Reason`. The replacement incompatibility code is
`aggregation_medium_contents_conflict`; existing parent, record and component
conflict codes retain their meaning. The obsolete empty-only rejection is no
longer emitted.

Apply `database/migrations/092_compatible_aggregation_medium_changes.sql` to
existing installations before restarting the API and WebUI. It replaces the
hierarchy trigger function and adds the shared compatibility predicate; it does
not rewrite resource data. It is safe to reapply. New installations use the
complete standalone `database/schema.sql`; version bookkeeping is separate in
`database/baseline.sql`.

For a database with Spaces, apply [migration 147](../database/migrations/147_digital_medium_storage.sql)
after migration 146. It checks future medium changes and dispatches. Existing locations,
boxes, and loan history keep their values.

API validation and the PostgreSQL trigger use the same predicate. Existing
parent row locks serialize record/draft/child writers against medium changes;
after waiting, validation observes the committed contents. There are no new
settings, privileges, endpoints, caches or extra frontend requests.

Synchronize the UI catalogue, then explicitly seed Arabic with
`database/seeds/004_seed_generated_arabic_ui_translations.py --missing-only`.
Review the two new Arabic drafts, `resource_medium.error.active_loan` and
`resource_medium.error.storage_assigned`, before publication.

## Requirement traceability

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Compatible non-empty changes, no implicit conversion | `main.py::update_aggregation`; SQL `aggregation_medium_contents_compatible` | `test_compatible_medium_changes.py`: 3×3 record matrix, four pure-medium transitions, six empty-root transitions, digital contents/components unchanged, child/draft rejection |
| Preserve reason, actor and optimistic updates | Existing metadata authorization/update path and `MEDIUM_CHANGED` | Audit assertion; existing `test_api.py` medium/version/closed-resource regressions |
| Database authority and concurrent validation | `enforce_aggregation_medium_hierarchy`, parent row locks | Concurrent insert/change in both orders; migration idempotence/data preservation; canonical/migration parity |
| Clear bilingual errors and visible field feedback | `app.py::error_message`, `highlight_medium_error`, medium change listener; EN/AR catalogues | `test_medium_validation.py`; live editor verification |
| Block a change to Digital during a loan or while storage is assigned | Database checks `check_digital_medium_storage` and `check_custody_medium`. The API returns a storage or loan error. | `test_digital_medium_storage.py` and `test_medium_validation.py` |

See [verification evidence](verification/compatible-medium-changes.md).
