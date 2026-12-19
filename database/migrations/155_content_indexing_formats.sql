BEGIN;

-- Block new uploads during the change. Keep reads available.
LOCK TABLE public.digital_components IN SHARE ROW EXCLUSIVE MODE;

CREATE OR REPLACE FUNCTION public.content_indexing_mime_types() RETURNS text[]
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
    AS $$
    SELECT ARRAY[
        'application/pdf',
        'application/rtf',
        'application/msword',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/vnd.ms-excel',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'application/vnd.ms-powerpoint',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        'application/vnd.oasis.opendocument.text',
        'application/vnd.oasis.opendocument.spreadsheet',
        'application/vnd.oasis.opendocument.presentation',
        'message/rfc822',
        'application/vnd.ms-outlook',
        'text/plain',
        'text/csv',
        'text/html',
        'application/xhtml+xml',
        'application/xml',
        'text/xml',
        'text/markdown',
        'image/png',
        'image/jpeg',
        'image/tiff'
    ]::text[]
$$;

CREATE OR REPLACE FUNCTION public.schedule_component_content_indexing() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE
    active_set digital_component_content_sets%ROWTYPE;
    schedule_trigger text;
    supported boolean := NEW.mime_type = ANY(public.content_indexing_mime_types());
BEGIN
    IF NEW.content_status<>'available' OR NEW.active_content_set_id IS NULL THEN
        UPDATE digital_component_search_documents SET status='stale',date_updated=CURRENT_TIMESTAMP
         WHERE digital_component_id=NEW.id;
        RETURN NEW;
    END IF;
    SELECT * INTO STRICT active_set FROM digital_component_content_sets
     WHERE id=NEW.active_content_set_id AND digital_component_id=NEW.id AND status='active';
    schedule_trigger:=CASE WHEN TG_OP='INSERT' OR OLD.active_content_set_id IS NULL THEN 'upload' ELSE 'replacement' END;
    UPDATE digital_component_search_documents SET status='stale',date_updated=CURRENT_TIMESTAMP
     WHERE digital_component_id=NEW.id AND content_set_id IS DISTINCT FROM active_set.id;
    INSERT INTO digital_component_search_documents(
        digital_component_id,record_id,content_set_id,content_checksum_algo,content_checksum_value,
        status,extraction_config_version,index_config_version,date_updated
    ) VALUES (NEW.id,NEW.record_id,active_set.id,active_set.checksum_algo,active_set.checksum_value,
              CASE WHEN supported THEN 'pending' ELSE 'unsupported' END,
              'tika-4.0.0-ocr-eng-ara-v1','fts-content-v1',CURRENT_TIMESTAMP)
    ON CONFLICT(digital_component_id) DO UPDATE SET
        record_id=EXCLUDED.record_id,content_set_id=EXCLUDED.content_set_id,
        content_checksum_algo=EXCLUDED.content_checksum_algo,
        content_checksum_value=EXCLUDED.content_checksum_value,status=EXCLUDED.status,
        detected_mime_type=NULL,detected_language=NULL,extractor_name=NULL,extractor_version=NULL,
        last_attempt_at=NULL,
        extraction_config_version=EXCLUDED.extraction_config_version,
        index_config_version=EXCLUDED.index_config_version,indexed_at=NULL,
        last_error_code=NULL,last_error_summary=NULL,date_updated=CURRENT_TIMESTAMP;
    IF NOT supported OR coalesce(nullif(current_setting('app.content_indexing_scheduling_enabled',true),''),
        (SELECT value#>>'{}' FROM application_settings WHERE key='CONTENT_INDEXING_SCHEDULING_ENABLED'))::boolean IS DISTINCT FROM true THEN
        RETURN NEW;
    END IF;
    INSERT INTO content_indexing_jobs(
        digital_component_id,record_id,content_set_id,content_checksum_algo,content_checksum_value,
        trigger,extraction_config_version,index_config_version,extractor_version,required_capabilities
    ) VALUES (NEW.id,NEW.record_id,active_set.id,active_set.checksum_algo,active_set.checksum_value,
              schedule_trigger,'tika-4.0.0-ocr-eng-ara-v1','fts-content-v1','4.0.0',
              jsonb_build_object('mime_type',NEW.mime_type,'max_input_bytes',52428800))
    ON CONFLICT(digital_component_id,content_set_id,extraction_config_version,index_config_version,extractor_version)
        WHERE status IN ('queued','leased') DO NOTHING;
    RETURN NEW;
END $$;

-- Retain the original job and its queue time. Do not create a worker attempt.
UPDATE public.content_indexing_jobs AS job
   SET status='unsupported',completed_at=CURRENT_TIMESTAMP,date_updated=CURRENT_TIMESTAMP
 WHERE job.status='queued' AND job.attempt_no=0 AND job.lease_generation=0
   AND job.started_at IS NULL
   AND job.extraction_config_version='tika-4.0.0-ocr-eng-ara-v1'
   AND job.index_config_version='fts-content-v1' AND job.extractor_version='4.0.0'
   AND NOT ((job.required_capabilities->>'mime_type') = ANY(public.content_indexing_mime_types()));

-- A component can have a pending document without a job if scheduling was off.
-- Keep published indexes, active leases and previous attempts intact.
UPDATE public.digital_component_search_documents AS document
   SET status='unsupported',date_updated=CURRENT_TIMESTAMP,detected_mime_type=NULL
  FROM public.digital_components AS component
  JOIN public.digital_component_content_sets AS content ON content.id=component.active_content_set_id
 WHERE document.digital_component_id=component.id AND document.content_set_id=content.id
   AND component.content_status='available' AND content.status='active'
   AND document.status='pending' AND document.indexed_at IS NULL
   AND document.extraction_config_version='tika-4.0.0-ocr-eng-ara-v1'
   AND document.index_config_version='fts-content-v1'
   AND NOT (component.mime_type = ANY(public.content_indexing_mime_types()))
   AND NOT EXISTS (
       SELECT FROM public.content_indexing_jobs AS job
        WHERE job.digital_component_id=component.id AND job.content_set_id=content.id
          AND job.status IN ('queued','leased')
   );

INSERT INTO public.schema_migrations(version) VALUES ('155_content_indexing_formats')
ON CONFLICT DO NOTHING;
COMMIT;
