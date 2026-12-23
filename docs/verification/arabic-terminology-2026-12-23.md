# Arabic UI terminology verification, 23 December 2026

[Sections 7.5, 7.8 and 21.1 of the specification](../../specs/internationalization-and-user-preferences.md)
apply to this change.

## Scope

The [Arabic catalogue](../../frontend/webui/i18n/messages.ar.generated.json)
has 37 corrections. Each entry retains its previous text and source information.
The other 5,545 entries and the English catalogue did not change. No keys were
added or removed. No administrator export replaced the catalogue.

The approved terms are **وثق**, **التعليق القانوني** and **الوثائق الحيوية**.
Use **وثيقة حيوية** for one vital record. The two relationship messages
apply to all aggregations.

## Verification

- All 5,582 keys matched in both languages and had the same order.
- The reference, placeholder, blank text, source, history and file hash checks passed.
- The terminology checker verified 1,176 uses of 37 rules.
- All 116 tests passed. There were 36 terminology tests, 47 WebUI tests
  and 33 API and catalogue tests. The preservation test also passed after
  the final changes. Both disposable databases were removed.
- The standard sync on `demo6` protected all 5,582 entries. A separate update
  checked the previous text and version of each approved entry. It saved
  37 drafts. A new connection verified all 37 drafts and 37 history entries.
  Six unrelated local differences stayed unchanged.
- The published Arabic revision stayed at 479. An administrator must review
  and publish the 37 drafts in Translation Administration to make them visible.

## Approved corrections (12)

- `disposition.ui.certificate_download_hint`
- `disposition.ui.completion_external_copies_warning`
- `localization.artifact.export.guidance`
- `localization.artifact.export.summary`
- `localization.artifact.import.guidance`
- `localization.generation.review.guidance`
- `preferences.guidance.personal`
- `webui.index.button.continue_to_wathiq_9cc920d0`
- `webui.select_role_details.label.this_is_a_platform_managed_service_role_fo_846ede9b`
- `relationships.ui.aggregation`
- `relationships.ui.catalogue_help`
- `webui.hold_reason_dialog.remove_all_confirmation`

## Approved improvements (5)

- `advanced_search.field.vital_record`
- `entity_metadata.field.vital_record`
- `webui.change_vital.checkbox.vital_record_1d96a258`
- `webui.render_compact_resource_result.tooltip.vital_record_9db00737`
- `webui.select_record_details.label.vital_record_26408a5c`

## Additional legal hold spelling corrections (20)

- `disposition.ui.blockers_holds_more`
- `disposition.ui.held`
- `disposition.ui.history_held`
- `disposition.ui.hold_ids`
- `navigation.item.holds`
- `privilege.holds.administer.description`
- `privilege.holds.administer.name`
- `privilege.holds.held_items.manage_all.description`
- `privilege.holds.held_items.manage_all.name`
- `webui.load_explanation.label.an_effective_legal_hold_prevents_this_reso_bc46e497`
- `webui.open_hold_editor.button.save_hold_c7de035c`
- `webui.open_hold_editor.label.edit_hold_246b8e35`
- `webui.persist.notify.hold_updated_c8aae53f`
- `webui.remove.notify.aggregation_removed_from_all_directly_assi_dfa06ec9`
- `webui.remove.notify.direct_hold_assignment_removed_bd41d0bd`
- `webui.remove.notify.held_item_removed_180da70b`
- `webui.remove.notify.hold_deleted_b2ed1745`
- `webui.remove.notify.record_removed_from_all_directly_assigned_3c5f5d03`
- `webui.render_compact_resource_result.tooltip.on_effective_legal_hold_07877134`
- `webui.show_effective_holds_dialog.label.effective_legal_holds_d0741f24`

## Reviewed entries that stayed unchanged (4)

- `dashboard.metric.vital_records`
- `webui.select_organization_unit_details.label.vital_record_count_vital_records_a2c63104`
- `code_generation.ui.precedence_examples`
- `messaging.reply.subject_prefix`
