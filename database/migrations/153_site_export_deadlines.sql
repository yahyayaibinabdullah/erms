BEGIN;

ALTER TABLE public.space_operations ADD COLUMN download_expires_at timestamptz;
-- Keep the original deadline for every export that has already finished.
UPDATE public.space_operations SET download_expires_at=finished_at + interval '24 hours'
WHERE kind='export' AND state='succeeded';
ALTER TABLE public.space_operations ADD CONSTRAINT export_deadline CHECK (
        (kind='export' AND state='succeeded') = (download_expires_at IS NOT NULL)
        AND (download_expires_at IS NULL OR download_expires_at > finished_at)
    );

-- Add the deadline to the notification contract. Preserve custom templates and pending drafts.
DO $$
DECLARE
    code constant text := 'spaces.export_succeeded';
    previous system_notification_configuration_versions%ROWTYPE;
    active_id uuid;
    new_id uuid := gen_random_uuid();
    actor bigint := current_user_id();
    correlation uuid := gen_random_uuid();
    reason constant text := 'Show the download deadline in Site export notifications';
    body_en constant text := '<p>Open Physical spaces and select Site transfers. Download the file for Site {site_code} before {expires_at} ({timezone}).</p>';
    body_ar constant text := '<p>افتح المساحات المادية واختر عمليات نقل المواقع. نزّل ملف الموقع {site_code} قبل {expires_at} ({timezone}).</p>';
BEGIN
    UPDATE system_notification_producers SET contract_version=2,
        contract_definition=jsonb_set(contract_definition,'{placeholders}',
            contract_definition->'placeholders' ||
            '{"expires_at":{"type":"datetime","max_length":1000},"timezone":{"type":"text","max_length":1000}}'::jsonb)
    WHERE producer_code=code AND contract_version=1
    RETURNING active_configuration_version_id INTO active_id;
    IF active_id IS NULL THEN
        RETURN;
    END IF;

    SELECT * INTO previous FROM system_notification_configuration_versions WHERE id=active_id;
    IF previous.version<>1 OR previous.change_reason<>'Install approved space-wizard notification templates'
        OR previous.audience_mode<>'requester'
        OR EXISTS (SELECT 1 FROM system_notification_configuration_versions WHERE producer_code=code AND version>1)
        OR (SELECT count(*) FROM system_notification_configuration_translations
            WHERE configuration_version_id=active_id)<>2
        OR (SELECT count(*) FROM system_notification_configuration_translations
            WHERE configuration_version_id=active_id AND review_status='published' AND
                ((language_tag='en' AND subject_template='Site file ready' AND body_template_rich_text='<p>Open Physical spaces and select Site transfers to download the file for Site {site_code} within 24 hours.</p>')
                OR (language_tag='ar' AND subject_template='ملف الموقع جاهز' AND body_template_rich_text='<p>افتح المساحات المادية وحدد عمليات نقل المواقع لتنزيل ملف الموقع {site_code} خلال 24 ساعة.</p>')))<>2
    THEN
        RETURN;
    END IF;

    IF NOT EXISTS (SELECT FROM users WHERE id=actor AND status='active' AND account_type='person'
        AND user_has_global_privilege(id,'messaging.notifications.administer')) THEN
        RAISE EXCEPTION 'Set app.user_id to the approving notification administrator before migration 153';
    END IF;
    INSERT INTO system_notification_configuration_versions
        (id,producer_code,version,enabled,subject_template,body_template_rich_text,priority,
         audience_mode,resource_presentation,operational_owner,change_reason,created_by_user_id)
    VALUES (new_id,code,previous.version+1,previous.enabled,previous.subject_template,body_en,previous.priority,
            previous.audience_mode,previous.resource_presentation,previous.operational_owner,reason,actor);
    INSERT INTO system_notification_configuration_translations
        (configuration_version_id,language_tag,subject_template,body_template_rich_text,
         review_status,reviewed_by_user_id,reviewed_at)
    SELECT new_id,language_tag,subject_template,CASE WHEN language_tag='en' THEN body_en ELSE body_ar END,
           'published',actor,CURRENT_TIMESTAMP
    FROM system_notification_configuration_translations WHERE configuration_version_id=active_id;
    UPDATE system_notification_producers SET active_configuration_version_id=new_id WHERE producer_code=code;
    INSERT INTO event_history
        (entity_type,entity_id,operation,actor_user_id,actor_type,source,reason,correlation_id,metadata,changed_fields)
    SELECT 'system_notification',0,event.operation,actor,'user','migration',reason,correlation,
           jsonb_build_object('producer_code',code,'configuration_version_id',new_id,
               'migration_version','153_site_export_deadlines','changed_fields',event.changed_fields),event.changed_fields
    FROM (VALUES
        ('NOTIFICATION_CONFIGURATION_SAVED',ARRAY['templates']),
        ('NOTIFICATION_CONFIGURATION_ACTIVATED',ARRAY['active_configuration_version_id'])
    ) AS event(operation,changed_fields);
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('153_site_export_deadlines');
COMMIT;
