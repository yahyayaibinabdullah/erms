-- Registers the installation's version. It executes no historical migrations.
-- Fresh-install bookkeeping: these versions are INCLUDED in the canonical schema.
-- This does not execute upgrades. Never apply this file to an older database.
BEGIN;
DO $$
BEGIN
    IF to_regclass('pg_temp.erms_fresh_install') IS NULL THEN
        RAISE EXCEPTION 'Baseline requires the fresh-install transaction; use tools/initialize_database.py';
    END IF;
    IF EXISTS (SELECT 1 FROM public.schema_migrations) THEN
        RAISE EXCEPTION 'Schema baseline is already recorded';
    END IF;
END
$$;
INSERT INTO schema_migrations(version) VALUES
 ('049_resource_relationships'),
 ('050_application_settings'),
 ('051_database_indexing_policy'),
 ('052_application_settings_reference_audit'),
 ('053_disposition_foundation'),
 ('054_disposition_eligibility'),
 ('055_disposition_membership'),
 ('056_disposition_artifacts'),
 ('057_disposition_templates'),
 ('058_disposition_routing'),
 ('059_disposition_review'),
 ('060_disposition_approval'),
 ('061_disposition_review_save'),
 ('062_disposition_external_approval'),
 ('063_disposition_communications'),
 ('064_disposition_physical'),
 ('065_disposition_recovery'),
 ('066_disposition_destruction_runs'),
 ('067_disposition_content_erasure'),
 ('068_disposition_retained_records'),
 ('069_disposition_completion'),
 ('070_disposition_decision_minimization'),
 ('071_remove_destruction_release_gates'),
 ('072_acceleration_closes_root'),
 ('073_file_administrator_profile'),
 ('077_acceleration_eligibility_protections'),
 ('078_disposition_job_creation'),
 ('079_disposition_admission_reason'),
 ('080_fix_held_component_trigger'),
 ('081_organization_wide_disposition_templates'),
 ('082_unified_review_comments'),
 ('083_single_eligible_reviewer'),
 ('084_reasonless_task_claim'),
 ('085_prevent_duplicate_review_proposals'),
 ('086_intermediate_review_completion'),
 ('087_manager_request_email'),
 ('088_request_presentation_settings'),
 ('089_governance_terminal_search'),
 ('090_unify_user_translation_authorization'),
 ('091_explicit_certificate_task_completion'),
 ('092_compatible_aggregation_medium_changes'),
 ('093_restore_reopened_job_members'),
 ('094_simplified_review_additions'),
 ('095_required_job_preparer'),
 ('096_immediate_proposals_optional_reasons'),
 ('097_bulk_disposition_audit_link'),
 ('098_dashboard_resource_activity_index'),
 ('099_dashboard_content_activity_index'),
 ('100_dashboard_component_storage_index'),
 ('101_dashboard_live_resource_indexes'),
 ('102_dashboard_nonterminal_resource_indexes'),
 ('103_standard_destruction_owner_roles'),
 ('104_remaining_review_readiness'),
 ('105_background_disposition_operations'),
 ('106_final_certificate_task_queue'),
 ('107_global_search_result_cache'),
 ('108_search_application_settings'),
 ('109_search_candidate_indexes'),
 ('110_search_cache_cleanup_settings'),
 ('111_shared_search_results_cache'),
 ('112_search_vector_storage'),
 ('113_aggregation_listing_page_sizes'),
 ('114_message_draft_completion_choice'),
 ('115_messages_page_size'),
 ('118_converted_preview_renditions'),
 ('119_resource_types'),
 ('120_resource_type_access'),
 ('121_type_text_search'),
 ('122_resource_field_positions'),
 ('123_resource_type_everyone'),
 ('124_type_privilege_categories'),
 ('125_type_administration_privilege_codes'),
 ('126_custom_code_generators'),
 ('127_code_generator_applicability'),
 ('128_resource_field_codes'),
 ('129_code_generator_retirement');
DROP TABLE pg_temp.erms_fresh_install;
COMMIT;
