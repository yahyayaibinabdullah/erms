BEGIN;

SELECT set_config('app.user_id','',true), set_config('app.actor_type','automated_process',true),
       set_config('app.event_source','migration',true), set_config('app.actor_name','Database migration 166',true);

CREATE OR REPLACE FUNCTION public.application_setting_value_valid(p_key text, p_value jsonb, p_secret bytea) RETURNS boolean
    LANGUAGE sql STABLE
    AS $_$
 SELECT COALESCE(CASE p_key
 WHEN 'WORKING_DAYS' THEN p_secret IS NULL AND CASE WHEN jsonb_typeof(p_value)='array' THEN
      jsonb_array_length(p_value) BETWEEN 1 AND 7 AND
      (SELECT count(DISTINCT d)=jsonb_array_length(p_value) AND bool_and(d::text ~ '^[1-7]$')
       FROM jsonb_array_elements(p_value) d) ELSE false END
 WHEN 'WORKING_START_HOUR' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 23)
 WHEN 'WORKING_END_HOUR' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 24)
 WHEN 'ACK_REMINDER_HOURS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 8759)
 WHEN 'ACK_ADMIN_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 364)
 WHEN 'ACK_MANAGER_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 2 AND 365)
 WHEN 'DEFAULT_WORKING_TIMEZONE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND EXISTS(SELECT 1 FROM pg_timezone_names WHERE name=p_value#>>'{}'))
 WHEN 'DEFAULT_ROOT_AGGREGATION_MEDIUM' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') IN ('digital','physical','mixed'))
 WHEN 'REVIEW_WARNING_WINDOW_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'MAX_UPLOAD_SIZE_BYTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SITE_EXPORT_DOWNLOAD_PERIOD_HOURS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND ((DATE '9999-12-30' - CURRENT_DATE)::bigint * 24))
 WHEN 'CONTENT_SEGMENT_SIZE_BYTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 67108864)
 WHEN 'CONTENT_SEGMENT_CHECKSUMS_ENABLED' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='boolean')
 WHEN 'CONTENT_UPLOAD_SESSION_TTL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CONTENT_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DOCUMENT_CONVERSION_TIMEOUT_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'MAX_RENDITION_SIZE_BYTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_IDLE_MINUTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_ABSOLUTE_HOURS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_LOCKOUT_ATTEMPTS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_LOCKOUT_MINUTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_PASSWORD_MIN_LENGTH' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 8 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_RETENTION_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_CLEANUP_BATCH_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_FAVOURITE_ITEM_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_RECENT_ITEM_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_RECENT_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_REVIEW_PREVIEW_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CLASSIFICATION_RECENT_SELECTION_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'USER_DETAILS_SESSION_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CHILD_AGGREGATION_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 100)
 WHEN 'CONTAINED_RECORD_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 100)
 WHEN 'SEARCH_RESULTS_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 100)
 WHEN 'MESSAGES_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 50)
 WHEN 'FULL_TEXT_SEARCH_ENABLED' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='boolean')
 WHEN 'CONTENT_INDEXING_SCHEDULING_ENABLED' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='boolean')
 WHEN 'CONTENT_INDEXING_HISTORY_RETENTION_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'CONTENT_INDEXING_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CONTENT_INDEXING_CLEANUP_BATCH_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'TEXT_INDEXER_CREDENTIAL_HISTORY_RETENTION_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'TEXT_INDEXER_RATE_LIMIT_PER_MINUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SEARCH_RATE_LIMIT_PER_MINUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'MANUAL_REINDEX_RATE_LIMIT_PER_MINUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUDIT_TRAIL_SEARCH_RESULT_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SEARCH_RESULT_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 5000)
 WHEN 'GLOBAL_SEARCH_CACHE_IDLE_MINUTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'GLOBAL_SEARCH_CACHE_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'GLOBAL_SEARCH_CACHE_CLEANUP_BATCH_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DISPOSITION_DESTRUCTION_REVIEW_ROUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') IN ('standard','simplified','records_manager_only'))
 WHEN 'DISPOSITION_CLASSIFICATION_SCHEME_ID' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)))
 WHEN 'DISPOSITION_UPLOADED_EVIDENCE_CLASSIFICATION_ID' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)))
 WHEN 'DISPOSITION_GENERATED_REPORTS_CLASSIFICATION_ID' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)))
 WHEN 'DISPOSITION_EXTERNAL_AUTHORITY_NAME' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')
 WHEN 'DISPOSITION_EXTERNAL_AUTHORITY_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'DISPOSITION_DESTRUCTION_REMINDER_MONTHS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SMTP_HOST' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'SMTP_PORT' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 65535)))
 WHEN 'SMTP_SECURITY' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') IN ('starttls','implicit_tls'))))
 WHEN 'SMTP_AUTH_ENABLED' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='boolean')))
 WHEN 'SMTP_USERNAME' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'SMTP_PASSWORD' THEN p_value='null'::jsonb AND (p_secret IS NULL OR convert_from(p_secret,'UTF8') ~ '^fernet:v1:[A-Za-z0-9_=-]+$')
 WHEN 'SMTP_SENDER_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'SMTP_SENDER_NAME' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'SMTP_REPLY_TO_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'SMTP_TIMEOUT_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DISPOSITION_RECORDS_UNIT_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'DISPOSITION_RECORDS_UNIT_PHONE' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'DISPOSITION_ORGANIZATION_NAME' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'DISPOSITION_REQUEST_LANGUAGE' THEN p_secret IS NULL AND jsonb_typeof(p_value)='string' AND p_value#>>'{}' IN ('manager_preference','arabic_first_bilingual')
 ELSE false END,false)
$_$;

CREATE OR REPLACE FUNCTION public.application_settings_set_valid() RETURNS boolean
    LANGUAGE sql STABLE
    AS $$
 WITH dest AS (
  SELECT (SELECT value FROM application_settings WHERE key='DISPOSITION_CLASSIFICATION_SCHEME_ID') AS scheme
 ), auth AS (
  SELECT (SELECT value FROM application_settings WHERE key='SMTP_AUTH_ENABLED') AS enabled,
   (SELECT value FROM application_settings WHERE key='SMTP_USERNAME') AS username,
   (SELECT protected_secret IS NOT NULL FROM application_settings WHERE key='SMTP_PASSWORD') AS password_set
 )
 SELECT (SELECT
   (v->>'ACK_MANAGER_DAYS')::int > (v->>'ACK_ADMIN_DAYS')::int AND
   (v->>'ACK_REMINDER_HOURS')::int < (v->>'ACK_ADMIN_DAYS')::int *
     ((v->>'WORKING_END_HOUR')::int-(v->>'WORKING_START_HOUR')::int)
   FROM (SELECT jsonb_object_agg(key,value) AS v FROM application_settings
         WHERE key IN ('ACK_MANAGER_DAYS','ACK_ADMIN_DAYS','ACK_REMINDER_HOURS','WORKING_START_HOUR','WORKING_END_HOUR')) cfg)
 AND NOT EXISTS(
  SELECT 1 FROM application_settings s LEFT JOIN classifications c ON c.id=s.classification_reference_id
  CROSS JOIN dest WHERE s.classification_reference_id IS NOT NULL AND
   (dest.scheme='null'::jsonb OR NOT c.is_terminal OR c.classification_scheme_id<>(dest.scheme#>>'{}')::bigint)
 ) AND NOT EXISTS(SELECT 1 FROM auth WHERE enabled='true'::jsonb
  AND (username='null'::jsonb OR NOT password_set))

$$;

INSERT INTO public.application_settings(key,value) VALUES
 ('WORKING_DAYS','[1, 2, 3, 4]'::jsonb),
 ('WORKING_START_HOUR','8'::jsonb),
 ('WORKING_END_HOUR','15'::jsonb),
 ('ACK_REMINDER_HOURS','4'::jsonb),
 ('ACK_ADMIN_DAYS','1'::jsonb),
 ('ACK_MANAGER_DAYS','2'::jsonb) ON CONFLICT (key) DO NOTHING;

ALTER TABLE public.physical_request_lines
    DROP CONSTRAINT request_state_valid,
    DROP CONSTRAINT request_allocation_valid,
    DROP CONSTRAINT request_custody_dates,
    DROP CONSTRAINT request_exclusive_allocation,
    ADD CONSTRAINT request_state_valid CHECK (state IN ('submitted','under_review','awaiting_approval','approved',
        'preparing','in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received','reshelved','rejected','cancelled')),
    ADD CONSTRAINT request_allocation_valid CHECK (
        (state IN ('approved','preparing','in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received','reshelved')
            AND allocation_end IS NOT NULL AND allocation_end>starts_at
            AND num_nonnulls(approved_days,approved_deadline)=1 AND approver_id IS NOT NULL)
        OR (state IN ('submitted','under_review','awaiting_approval','cancelled','rejected')
            AND num_nonnulls(allocation_end,approved_days,approved_deadline)=0)),
    ADD CONSTRAINT request_custody_dates CHECK (
        (state IN ('in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received','reshelved'))=(dispatched_at IS NOT NULL)
        AND (due_at IS NOT NULL)=(dispatched_at IS NOT NULL) AND due_at>dispatched_at
        AND (state IN ('received','reshelved'))=(received_at IS NOT NULL) AND received_at>=dispatched_at),
    ADD CONSTRAINT request_exclusive_allocation EXCLUDE USING gist
        (unit_id WITH =,tstzrange(starts_at,allocation_end,'[)') WITH &&)
        WHERE (state IN ('approved','preparing','in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received'));

ALTER TABLE public.physical_loan_alarms DROP CONSTRAINT physical_loan_alarms_kind_check,
    ADD CONSTRAINT physical_loan_alarms_kind_check CHECK (kind IN
        ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation'));

DROP INDEX public.physical_unit_outstanding;
CREATE UNIQUE INDEX physical_unit_outstanding ON public.physical_request_lines(unit_id)
    WHERE state IN ('in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received');

DROP INDEX public.physical_active_loans_by_aggregation;
CREATE INDEX physical_active_loans_by_aggregation ON public.physical_request_lines(aggregation_id)
    WHERE state IN ('in_transit', 'awaiting_acknowledgement', 'delivery_disputed', 'on_loan', 'return_in_transit', 'received');

-- Count only the part of each local shift that follows the delivery report.
CREATE FUNCTION public.physical_working_deadline(p_start timestamptz,p_hours integer,p_days integer[],
    p_open integer,p_close integer,p_zone text) RETURNS timestamptz LANGUAGE plpgsql STABLE STRICT AS $$
DECLARE
    d date:=(p_start AT TIME ZONE p_zone)::date;
    remaining interval:=p_hours*interval '1 hour';
    first_instant timestamptz;
    last_instant timestamptz;
BEGIN
    IF NOT coalesce(p_days && ARRAY[1,2,3,4,5,6,7],false) OR p_open>=p_close OR p_hours<1 THEN
        RAISE EXCEPTION 'Invalid working hours' USING ERRCODE='23514';
    END IF;
    LOOP
        IF extract(isodow FROM d)::integer=ANY(p_days) THEN
            first_instant:=greatest(p_start,(d+p_open*interval '1 hour') AT TIME ZONE p_zone);
            last_instant:=(d+p_close*interval '1 hour') AT TIME ZONE p_zone;
            IF last_instant>first_instant THEN
                IF remaining<=last_instant-first_instant THEN RETURN first_instant+remaining; END IF;
                remaining:=remaining-(last_instant-first_instant);
            END IF;
        END IF;
        d:=d+1;
    END LOOP;
END $$;

CREATE FUNCTION public.schedule_physical_acknowledgement(line public.physical_request_lines)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO public.physical_loan_alarms(line_id,kind,scheduled_at)
    SELECT line.id,alarm.kind,public.physical_working_deadline(line.updated_at,alarm.hours,
        st.ack_workdays,st.ack_start_hour,st.ack_end_hour,
        coalesce((SELECT value#>>'{}' FROM public.application_settings WHERE key='DEFAULT_WORKING_TIMEZONE'),'Asia/Dubai'))
    FROM (SELECT ARRAY(SELECT jsonb_array_elements_text(v->'WORKING_DAYS')::integer) AS ack_workdays,
          (v->>'WORKING_START_HOUR')::int AS ack_start_hour,(v->>'WORKING_END_HOUR')::int AS ack_end_hour,
          (v->>'ACK_REMINDER_HOURS')::int AS ack_reminder_hours,(v->>'ACK_ADMIN_DAYS')::int AS ack_admin_days,
          (v->>'ACK_MANAGER_DAYS')::int AS ack_manager_days
          FROM (SELECT jsonb_object_agg(key,value) AS v FROM public.application_settings
                WHERE key IN ('WORKING_DAYS','WORKING_START_HOUR','WORKING_END_HOUR',
                              'ACK_REMINDER_HOURS','ACK_ADMIN_DAYS','ACK_MANAGER_DAYS')) cfg) st
    CROSS JOIN LATERAL (VALUES
        ('ack_reminder',st.ack_reminder_hours),
        ('ack_admin',st.ack_admin_days*(st.ack_end_hour-st.ack_start_hour)),
        ('ack_escalation',st.ack_manager_days*(st.ack_end_hour-st.ack_start_hour))
    ) AS alarm(kind,hours)
    ON CONFLICT DO NOTHING
$$;

CREATE OR REPLACE FUNCTION public.physical_request_line_visible(p_user bigint,p_line bigint)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT FROM public.physical_request_lines l JOIN public.physical_requests h ON h.id=l.request_id
      WHERE l.id=p_line AND public.user_can_view_aggregation(p_user,l.aggregation_id) AND
        (p_user IN (h.requester_id,l.recipient_id) OR public.physical_request_staff(p_user,l.site_id,'physical_requests.manage')
         OR public.physical_request_staff(p_user,l.site_id,'physical_requests.view_all')
         OR (l.state IN ('approved','preparing','in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received','reshelved')
              AND public.physical_loan_worker(p_user,l.site_id,l.aggregation_id))
         OR (l.referred AND public.physical_request_staff(p_user,l.site_id,'physical_requests.approve')
             AND (l.referral IS NULL OR l.referral->'people' @> jsonb_build_array(jsonb_build_object('id',p_user))))))
$$;

CREATE OR REPLACE FUNCTION public.physical_request_outstanding(p_unit bigint,p_current bigint,p_start timestamptz)
RETURNS TABLE(line_id bigint,can_book boolean) LANGUAGE sql STABLE AS $$
    SELECT l.id, l.state IN ('on_loan','return_in_transit')
        AND p_start>statement_timestamp() AND p_start>=l.allocation_end
    FROM public.physical_request_lines l
    JOIN public.physical_custody c ON c.line_id=l.id AND c.aggregation_id=l.unit_id AND c.received_at IS NULL
    WHERE p_current=-3 AND l.unit_id=p_unit
      AND l.state IN ('in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received')
$$;

CREATE OR REPLACE FUNCTION public.guard_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    who bigint := public.current_user_id();
    requester bigint;
    authority_code text;
    scope record;
    people jsonb;
BEGIN
    IF NEW.action IS DISTINCT FROM 'refer' AND TG_OP<>'DELETE' THEN
        IF TG_OP='INSERT' OR NEW.action IN ('amend','request_dates') THEN
            NEW.referral:=NULL;
            NEW.referred_to_id:=NULL;
        ELSE
            NEW.referral:=OLD.referral;
            NEW.referred_to_id:=OLD.referred_to_id;
        END IF;
    END IF;
    IF TG_OP='UPDATE' AND NEW.action IN ('approve','reject','cancel') THEN
        NEW.decision_by_id:=who;
    ELSIF TG_OP='UPDATE' THEN
        NEW.decision_by_id:=CASE WHEN NEW.action NOT IN ('amend','request_dates') THEN OLD.decision_by_id END;
    ELSIF TG_OP='INSERT' THEN
        NEW.decision_by_id:=NULL;
    END IF;
    IF TG_OP='UPDATE' AND NEW.action IN ('pick','dispatch','handover','acknowledge','non_receipt','resend_ack','redeliver','failed_delivery','return_transit','receive','reshelve',
        'extend','approve_extension','reject_extension','recall') THEN
        PERFORM public.guard_physical_loan_change(OLD,NEW);
        RETURN NEW;
    END IF;
    IF TG_OP='UPDATE' AND (OLD.dispatched_at IS NOT NULL OR (OLD.state='preparing' AND NEW.action NOT IN ('cancel','amend','request_dates'))) THEN
        RAISE EXCEPTION 'Use the loan workflow' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN
        IF EXISTS (SELECT FROM public.disposition_retained_records WHERE resource_kind='aggregation'
                   AND resource_id IN (OLD.aggregation_id,OLD.unit_id)) THEN RETURN OLD; END IF;
    ELSIF public.current_user_id() IS NOT NULL AND
        current_setting('app.physical_request_action',true)=NEW.action THEN
        SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=NEW.request_id;
        IF NOT public.user_can_view_aggregation(who,NEW.aggregation_id) THEN
            RAISE EXCEPTION 'Physical request access denied' USING ERRCODE='42501';
        END IF;
        IF NEW.action IN ('submit','accept','amend') OR (NEW.action='cancel' AND who=requester) THEN
            IF requester<>who THEN RAISE EXCEPTION 'Requester required' USING ERRCODE='42501'; END IF;
        ELSIF NEW.action='request_dates' THEN
            IF NOT coalesce(public.physical_loan_worker(who,OLD.site_id,OLD.aggregation_id)
                     AND public.physical_loan_worker(who,OLD.site_id,OLD.unit_id),false) THEN
                RAISE EXCEPTION 'Worker authority required' USING ERRCODE='42501';
            END IF;
            -- Only the reviewer can send these dates to the requester.
            IF NEW.proposed_start IS NULL OR NEW.proposed_start<=clock_timestamp()
               OR NEW.proposed_end<=NEW.proposed_start
               OR NEW.worker_id IS DISTINCT FROM who OR NEW.self_approval OR NEW.approver_id IS NOT NULL
               OR (to_jsonb(NEW)-ARRAY['state','version','action','reason','updated_at','worker_id','proposed_start',
                   'proposed_end','proposed_return','approver_id','self_approval','approved_deadline','approved_days',
                   'allocation_end','decision_by_id','referral','referred_to_id'])
                 IS DISTINCT FROM
                  (to_jsonb(OLD)-ARRAY['state','version','action','reason','updated_at','worker_id','proposed_start',
                   'proposed_end','proposed_return','approver_id','self_approval','approved_deadline','approved_days',
                   'allocation_end','decision_by_id','referral','referred_to_id']) THEN
                RAISE EXCEPTION 'Invalid date request' USING ERRCODE='23514';
            END IF;
        ELSE
            authority_code:=CASE WHEN OLD.state='awaiting_approval' AND NEW.action IN ('approve','reject')
                THEN 'physical_requests.approve' ELSE 'physical_requests.manage' END;
            IF NOT public.physical_request_staff(who,OLD.site_id,authority_code)
                OR NOT public.physical_request_staff(who,NEW.site_id,authority_code) THEN
                RAISE EXCEPTION 'Site authority required' USING ERRCODE='42501';
            END IF;
        END IF;
        IF NEW.action NOT IN ('cancel','reject') THEN
            SELECT * INTO scope FROM public.physical_request_binding(NEW.aggregation_id);
            IF NOT FOUND OR (NEW.unit_id,NEW.site_id) IS DISTINCT FROM (scope.unit_id,scope.site_id)
              OR NOT public.physical_request_people_allowed(requester,NEW.recipient_id,NEW.aggregation_id) THEN
                RAISE EXCEPTION 'Invalid physical request item or recipient' USING ERRCODE='23514';
            END IF;
        END IF;
        IF NEW.action='refer' THEN
            SELECT jsonb_agg(jsonb_build_object('id',p.id,'role_id',p.role_id,
                        'name',u.name,'role',r.name) ORDER BY u.name,u.id)
            INTO people FROM public.physical_request_approvers(NEW.site_id,NEW.aggregation_id,requester) p
            JOIN public.users u ON u.id=p.id JOIN public.roles r ON r.id=p.role_id
            WHERE NEW.referred_to_id IS NULL OR p.id=NEW.referred_to_id;
            IF people IS NULL OR NEW.proposed_start IS NOT NULL OR NOT NEW.referred
               OR NEW.manager_id IS DISTINCT FROM who THEN
                RAISE EXCEPTION 'No eligible approval destination' USING ERRCODE='23514';
            END IF;
            NEW.referral:=jsonb_build_object('by_id',who,'at',NEW.updated_at,'reason',NEW.reason,
                'people',people,'version',NEW.version);
        ELSIF NEW.action IN ('approve','reject') AND OLD.state='awaiting_approval'
           AND OLD.referral IS NOT NULL AND NOT (OLD.referral->'people' @> jsonb_build_array(jsonb_build_object('id',who))) THEN
            RAISE EXCEPTION 'Referral assignment required' USING ERRCODE='42501';
        END IF;
        -- Cancellation and rejection do not load the location record.
        IF NEW.action='approve' THEN
            IF coalesce(scope.current_id,0)<1 AND NOT EXISTS (
                SELECT FROM public.physical_request_outstanding(scope.unit_id,scope.current_id,NEW.starts_at)
                WHERE can_book
            ) THEN
                RAISE EXCEPTION 'Item unavailable for approval' USING ERRCODE='23514';
            END IF;
            IF (NEW.approver_id<>who
                OR NEW.self_approval IS DISTINCT FROM (who=requester)
                OR (who=requester AND NOT EXISTS (SELECT FROM public.aggregations a WHERE a.id=NEW.aggregation_id
                     AND public.user_has_governance_clearance(who,a.security_level_id)))) THEN
                RAISE EXCEPTION 'Invalid physical request approval' USING ERRCODE='23514';
            END IF;
        END IF;
        IF TG_OP='UPDATE' AND (NEW.purpose<>OLD.purpose OR NEW.instructions<>OLD.instructions
           OR (OLD.referred AND NOT NEW.referred)
           OR (NEW.recipient_id<>OLD.recipient_id AND NEW.action<>'amend')
           OR ((NEW.starts_at,NEW.ends_at,NEW.return_at) IS DISTINCT FROM (OLD.starts_at,OLD.ends_at,OLD.return_at)
               AND NEW.action NOT IN ('amend','accept'))
           OR (NEW.action='accept' AND (NEW.starts_at,NEW.ends_at,NEW.return_at)
               IS DISTINCT FROM (OLD.proposed_start,OLD.proposed_end,OLD.proposed_return))) THEN
            RAISE EXCEPTION 'Invalid change to request terms' USING ERRCODE='23514';
        END IF;
        IF TG_OP='INSERT' AND NEW.action='submit' AND NEW.version=1 AND NEW.state='submitted' THEN
            IF NEW.starts_at>=NEW.ends_at OR NEW.ends_at<clock_timestamp() THEN
                RAISE EXCEPTION 'Invalid delivery window at submission'
                    USING ERRCODE='23514', CONSTRAINT='physical_request_submit_window';
            END IF;
            RETURN NEW;
        END IF;
        IF TG_OP='UPDATE' AND OLD.state NOT IN ('cancelled','rejected') AND NEW.version=OLD.version+1
          AND (NEW.id,NEW.request_id,NEW.aggregation_id)=(OLD.id,OLD.request_id,OLD.aggregation_id)
          AND (CASE NEW.action
              WHEN 'review' THEN OLD.state='submitted' AND NEW.state='under_review'
              WHEN 'request_dates' THEN OLD.state IN ('approved','preparing') AND NEW.state='under_review'
              WHEN 'queue' THEN OLD.action<>'request_dates' AND OLD.state='under_review' AND NEW.state='under_review'
              WHEN 'propose' THEN OLD.state='under_review' AND NEW.state='under_review'
              WHEN 'accept' THEN OLD.action<>'request_dates' AND OLD.proposed_start IS NOT NULL AND NEW.state='under_review'
              WHEN 'refer' THEN OLD.state='under_review' AND NEW.state='awaiting_approval'
              WHEN 'approve' THEN NEW.state='approved' AND OLD.proposed_start IS NULL AND
                  (OLD.state='awaiting_approval' OR (OLD.state='under_review' AND NOT OLD.referred))
              WHEN 'reject' THEN OLD.state IN ('under_review','awaiting_approval') AND NEW.state='rejected'
              WHEN 'cancel' THEN NEW.state='cancelled'
              WHEN 'amend' THEN NEW.state='submitted'
              ELSE false END) THEN RETURN NEW; END IF;
    END IF;
    RAISE EXCEPTION 'Invalid physical request transition' USING ERRCODE='23514';
END $$;

CREATE OR REPLACE FUNCTION public.require_physical_request_explanation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE required boolean;
BEGIN
    IF NEW.reason IS NOT NULL AND NEW.reason ~ '[^[:space:]]' THEN RETURN NEW; END IF;
    required := NEW.action IN ('submit','reject','request_dates','failed_delivery','reject_extension','non_receipt','resend_ack','redeliver');
    IF NEW.action='cancel' THEN
        SELECT requester_id <> public.current_user_id()
        INTO STRICT required FROM public.physical_requests WHERE id=NEW.request_id;
    ELSIF NEW.action='amend' THEN
        required := OLD.state IN ('approved','preparing');
    ELSIF NEW.action='recall' THEN
        required := OLD.due_at > statement_timestamp();
    END IF;
    IF required THEN
        RAISE EXCEPTION 'An explanation is required for this physical request action' USING ERRCODE='23514';
    END IF;
    NEW.reason := NULL;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.record_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE requester bigint;
BEGIN
    SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=NEW.request_id;
    INSERT INTO public.event_history(entity_type,entity_id,operation,actor_type,actor_user_id,source,request_id,
        correlation_id,after_state)
    SELECT 'aggregation',NEW.aggregation_id,'PHYSICAL_REQUEST_'||upper(NEW.action),'user',public.current_user_id(),
        coalesce(nullif(current_setting('app.event_source',true),''),'api'),
        nullif(current_setting('app.request_id',true),'')::uuid,nullif(current_setting('app.correlation_id',true),'')::uuid,
        to_jsonb(NEW)-'reason'-'unit_id'||jsonb_build_object('physical_request_line_id',NEW.id,
            'requester_id',requester,'request_reason',NEW.reason)
        || coalesce((SELECT jsonb_build_object('custodian_id',cs.custodian_id,'taken_to',cs.taken_to,
            'last_space_id',cs.last_space_id,'current_site_id',sp.site_id) FROM public.physical_custody cs
            LEFT JOIN public.spaces sp ON sp.id=cs.last_space_id WHERE cs.line_id=NEW.id),'{}'::jsonb);
    -- Keep both events. Send the notice with the proposal in the same transaction.
    IF NEW.action='request_dates' AND current_setting('app.physical_request_direct_proposal',true)='on' THEN
        RETURN NEW;
    END IF;
    IF NEW.action IN ('dispatch','approve_extension','receive') THEN PERFORM public.refresh_physical_loan_alarms(NEW); END IF;
    IF NEW.action IN ('handover','resend_ack','non_receipt','redeliver','acknowledge') THEN
        DELETE FROM public.physical_loan_alarms WHERE line_id=NEW.id AND kind IN ('ack_reminder','ack_admin','ack_escalation');
        DELETE FROM public.physical_request_notices WHERE line_id=NEW.id AND sent_at IS NULL
            AND kind IN ('ack_required','ack_reminder','ack_admin','ack_escalation');
        IF NEW.action IN ('handover','resend_ack') THEN
            PERFORM public.schedule_physical_acknowledgement(NEW);
        END IF;
        IF NEW.state IN ('awaiting_acknowledgement','delivery_disputed') THEN
            DELETE FROM public.physical_request_notices WHERE line_id=NEW.id AND sent_at IS NULL
                AND user_id=NEW.recipient_id AND kind IN ('advance','due','overdue');
        END IF;
        PERFORM public.notify_physical_loan(NEW.id,CASE
            WHEN NEW.action IN ('handover','resend_ack') THEN 'ack_required'
            WHEN NEW.action='acknowledge' THEN 'handover' ELSE NEW.action END);
        RETURN NEW;
    END IF;
    IF NEW.action IN ('pick','dispatch','failed_delivery','return_transit','receive','reshelve','extend','approve_extension','reject_extension','recall') THEN
        PERFORM public.notify_physical_loan(NEW.id,NEW.action);
        RETURN NEW;
    END IF;
    INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id)
    WITH people AS (
        SELECT unnest(ARRAY[requester,NEW.recipient_id,NEW.manager_id,NEW.worker_id,NEW.approver_id]) AS id
        UNION SELECT a.user_id FROM public.space_site_grants g JOIN public.user_role_assignments a ON a.role_id=g.role_id
        WHERE g.site_id=NEW.site_id AND g.permission_code='physical_requests.manage'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
          AND public.role_effectively_active(g.role_id) AND public.user_has_global_privilege(a.user_id,g.permission_code)
        UNION SELECT p.id FROM jsonb_to_recordset(NEW.referral->'people') AS p(id bigint)
        WHERE NEW.action IN ('refer','approve','reject','cancel')
    ) SELECT NEW.id,NEW.version,kind,u.id,public.current_user_id() FROM people JOIN public.users u USING(id)
    CROSS JOIN LATERAL (SELECT CASE WHEN NEW.action='submit' THEN 'submitted' WHEN NEW.action='refer' THEN 'referred'
        WHEN NEW.action IN ('approve','reject','cancel') THEN 'decision' ELSE 'changed' END AS kind
        UNION ALL SELECT 'conflict' WHERE NEW.action IN ('submit','queue','amend','propose') AND EXISTS (
         SELECT FROM public.physical_request_lines other WHERE other.unit_id=NEW.unit_id AND other.id<>NEW.id
           AND other.state NOT IN ('cancelled','rejected') AND other.starts_at<coalesce(NEW.proposed_return,NEW.return_at)
           AND coalesce(other.allocation_end,other.return_at)>coalesce(NEW.proposed_start,NEW.starts_at))) kinds
    WHERE u.status='active' AND u.account_type='person'
       AND public.user_can_view_aggregation(u.id,NEW.aggregation_id);
    IF NEW.action IN ('submit','propose','accept','amend') THEN
        -- Each participant receives the reference to their own request.
        INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id)
        SELECT other.id,other.version,'conflict',u.id,public.current_user_id()
        FROM public.physical_request_lines other JOIN public.physical_requests h ON h.id=other.request_id
        JOIN public.users u ON u.id IN (h.requester_id,other.recipient_id)
        WHERE other.unit_id=NEW.unit_id AND other.id<>NEW.id AND other.state NOT IN ('cancelled','rejected')
          AND other.starts_at<coalesce(NEW.proposed_return,NEW.return_at)
          AND coalesce(other.allocation_end,other.return_at)>coalesce(NEW.proposed_start,NEW.starts_at)
          AND u.status='active' AND u.account_type='person' AND public.user_can_view_aggregation(u.id,other.aggregation_id)
          AND NOT EXISTS(SELECT FROM public.physical_request_notices n WHERE n.line_id=NEW.id
              AND n.version=NEW.version AND n.kind='conflict' AND n.user_id=u.id)
        ON CONFLICT DO NOTHING;
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.notify_physical_loan(p_line bigint,p_kind text,p_at timestamptz DEFAULT NULL)
RETURNS void LANGUAGE sql AS $$
    WITH line AS (SELECT l.*,h.requester_id FROM public.physical_request_lines l JOIN public.physical_requests h ON h.id=l.request_id
        WHERE l.id=p_line), people AS (
        SELECT unnest(ARRAY[l.requester_id,l.recipient_id,l.manager_id,l.approver_id,l.sender_id,l.handed_to_id,l.received_by_id,l.worker_id,c.custodian_id]) AS id
        FROM line l LEFT JOIN public.physical_custody c ON c.line_id=l.id WHERE p_kind NOT IN ('escalation','review_required','ack_required','ack_reminder','ack_admin','ack_escalation','non_receipt')
        UNION SELECT recipient_id FROM line WHERE p_kind IN ('ack_required','ack_reminder')
        UNION SELECT unnest(ARRAY[sender_id,worker_id,manager_id]) FROM line WHERE p_kind='non_receipt'
        UNION SELECT manager_id FROM line WHERE p_kind='ack_admin'
        UNION SELECT a.user_id FROM line l JOIN public.space_site_grants g ON g.site_id=l.site_id
        JOIN public.user_role_assignments a ON a.role_id=g.role_id WHERE g.permission_code IN ('physical_requests.manage','spaces.administer')
            AND p_kind NOT IN ('escalation','ack_required','ack_reminder','ack_escalation') AND public.physical_request_staff(a.user_id,l.site_id,g.permission_code)
        UNION SELECT a.user_id FROM line l JOIN public.roles r ON r.is_information_governance
        JOIN public.user_role_assignments a ON a.role_id=r.id WHERE p_kind IN ('escalation','non_receipt','ack_escalation') AND public.physical_escalation_manager(a.user_id,l.aggregation_id,l.site_id)
    ) INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id,occurrence)
    SELECT l.id,l.version,p_kind,u.id,CASE WHEN p_kind IN ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation') THEN NULL ELSE public.current_user_id() END,p_at
    FROM line l CROSS JOIN people JOIN public.users u ON u.id=people.id AND u.status='active' AND u.account_type='person'
    WHERE public.user_can_view_aggregation(u.id,l.aggregation_id)
      AND NOT (p_kind IN ('advance','due','overdue') AND u.id=l.recipient_id
               AND l.state IN ('awaiting_acknowledgement','delivery_disputed'))
    ON CONFLICT DO NOTHING
$$;

CREATE OR REPLACE FUNCTION public.guard_physical_loan_change(prior public.physical_request_lines, next public.physical_request_lines)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE who bigint:=public.current_user_id(); requester bigint; allowed boolean; custody public.physical_custody;
BEGIN
    IF who IS NULL OR current_setting('app.physical_request_action',true) IS DISTINCT FROM next.action
       OR next.version<>prior.version+1 OR (next.id,next.request_id,next.aggregation_id,next.unit_id,next.site_id,next.recipient_id,
          next.starts_at,next.ends_at,next.approver_id,next.approved_deadline,next.approved_days,next.referred)
          IS DISTINCT FROM (prior.id,prior.request_id,prior.aggregation_id,prior.unit_id,prior.site_id,prior.recipient_id,
          prior.starts_at,prior.ends_at,prior.approver_id,prior.approved_deadline,prior.approved_days,prior.referred) THEN
        RAISE EXCEPTION 'Invalid loan command' USING ERRCODE='23514';
    END IF;
    SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=next.request_id;
    IF current_setting('app.physical_recipient',true)='yes' THEN
        -- Keep the worker and the approved terms. Only the recipient can give this evidence.
        allowed:=who=prior.recipient_id AND public.physical_request_line_visible(who,prior.id)
            AND public.user_can_view_aggregation(who,prior.unit_id)
            AND (to_jsonb(next)-ARRAY['state','version','action','updated_at','reason','handed_to_id',
                                      'next_action','requested_extension'])
                = (to_jsonb(prior)-ARRAY['state','version','action','updated_at','reason','handed_to_id',
                                         'next_action','requested_extension'])
            AND (next.action='acknowledge' OR next.handed_to_id IS NOT DISTINCT FROM prior.handed_to_id)
            AND (next.action='extend' OR next.requested_extension IS NOT DISTINCT FROM prior.requested_extension)
            AND CASE next.action
                WHEN 'acknowledge' THEN prior.state IN ('in_transit','awaiting_acknowledgement') AND next.next_action IS NULL
                WHEN 'non_receipt' THEN prior.state IN ('in_transit','awaiting_acknowledgement') AND next.next_action IS NULL
                WHEN 'return_transit' THEN prior.state='on_loan' AND next.next_action IS NULL
                WHEN 'extend' THEN prior.state='on_loan' AND prior.requested_extension IS NULL
                    AND prior.recalled_at IS NULL AND next.next_action IS NOT DISTINCT FROM prior.next_action
                ELSE false END;
    ELSIF next.action IN ('acknowledge','non_receipt') THEN
        allowed:=false;
    ELSIF next.action IN ('resend_ack','redeliver') THEN
        allowed:=public.physical_request_staff(who,next.site_id,'physical_requests.manage')
            AND public.user_can_view_aggregation(who,prior.aggregation_id)
            AND public.user_can_view_aggregation(who,prior.unit_id)
            AND (to_jsonb(next)-ARRAY['state','version','action','updated_at','reason','next_action'])
              = (to_jsonb(prior)-ARRAY['state','version','action','updated_at','reason','next_action']);
    ELSIF next.action IN ('recall','extend','approve_extension','reject_extension') THEN
        allowed:=public.physical_request_staff(who,next.site_id,CASE WHEN prior.referred AND next.action IN ('approve_extension','reject_extension')
               THEN 'physical_requests.approve' ELSE 'physical_requests.manage' END)
               AND public.user_can_view_aggregation(who,next.aggregation_id)
               AND (next.action NOT IN ('approve_extension','reject_extension') OR NOT prior.referred
                    OR prior.referral IS NULL OR prior.referral->'people' @> jsonb_build_array(jsonb_build_object('id',who)));
    ELSE
        allowed:=public.physical_loan_worker(who,next.site_id,next.aggregation_id) AND public.physical_loan_worker(who,next.site_id,next.unit_id)
            AND next.worker_id=who;
    END IF;
    IF NOT coalesce(allowed,false) THEN RAISE EXCEPTION 'Loan authority required' USING ERRCODE='42501'; END IF;
    IF next.action IN ('dispatch','pick','handover','acknowledge','approve_extension') AND
        (NOT public.physical_request_people_allowed(requester,next.recipient_id,next.aggregation_id)
         OR NOT disposition_private.physical_item_remaining('aggregations',next.aggregation_id)
         OR NOT disposition_private.physical_item_remaining('aggregations',next.unit_id)
         OR NOT public.user_can_view_aggregation(next.recipient_id,next.unit_id)) THEN
        RAISE EXCEPTION 'Loan is unavailable' USING ERRCODE='23514';
    END IF;
    SELECT * INTO custody FROM public.physical_custody WHERE line_id=next.id;
    allowed:=CASE next.action
        WHEN 'pick' THEN prior.state='approved' AND next.state='preparing'
          AND EXISTS (SELECT FROM public.physical_location_ids(prior.unit_id) WHERE current_id>0)
          AND NOT EXISTS (SELECT FROM public.physical_custody WHERE aggregation_id=prior.unit_id AND received_at IS NULL)
        WHEN 'dispatch' THEN prior.state IN ('approved','preparing') AND next.state='in_transit' AND next.sender_id=who
          AND next.dispatched_at BETWEEN prior.starts_at AND prior.ends_at AND custody.received_at IS NULL
          AND custody.dispatched_at=next.dispatched_at AND custody.aggregation_id=next.unit_id
          AND EXISTS (SELECT FROM public.aggregations WHERE id=next.unit_id AND current_space_id=-3 AND current_box_id IS NULL)
        WHEN 'handover' THEN prior.state='in_transit' AND next.state='awaiting_acknowledgement'
          AND next.handed_to_id IS NULL AND next.next_action IS NULL AND custody.line_id=next.id
          AND custody.received_at IS NULL AND next.due_at=prior.due_at AND next.dispatched_at=prior.dispatched_at
          AND (to_jsonb(next)-ARRAY['state','version','action','updated_at','reason','worker_id','next_action','observed_at'])
            = (to_jsonb(prior)-ARRAY['state','version','action','updated_at','reason','worker_id','next_action','observed_at'])
        WHEN 'non_receipt' THEN next.state='delivery_disputed' AND custody.line_id=next.id AND custody.received_at IS NULL
        WHEN 'resend_ack' THEN prior.state='delivery_disputed' AND next.state='awaiting_acknowledgement' AND next.next_action IS NULL
        WHEN 'redeliver' THEN prior.state='delivery_disputed' AND next.state='in_transit' AND btrim(next.next_action)<>''
        WHEN 'acknowledge' THEN next.state='on_loan' AND next.handed_to_id=next.recipient_id
          AND custody.custodian_id=next.recipient_id
        WHEN 'failed_delivery' THEN prior.state='in_transit' AND next.state=prior.state AND btrim(next.next_action)<>''
        WHEN 'return_transit' THEN prior.state IN ('in_transit','on_loan') AND next.state='return_in_transit'
        WHEN 'receive' THEN prior.state IN ('on_loan','in_transit','return_in_transit') AND next.state='received'
          AND next.received_by_id=who AND btrim(next.condition_on_return)<>''
        WHEN 'reshelve' THEN prior.state='received' AND next.state='reshelved' AND custody.received_at IS NOT NULL
          AND EXISTS (SELECT FROM public.physical_location_ids(next.unit_id) WHERE current_id=assigned_id AND current_id>0)
        WHEN 'recall' THEN prior.state='on_loan' AND next.state=prior.state
          AND prior.recalled_at IS NULL AND next.recalled_at IS NOT NULL
          AND prior.requested_extension IS NULL AND next.requested_extension IS NULL
          AND next.due_at IS NOT DISTINCT FROM prior.due_at
        WHEN 'extend' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state
          AND prior.recalled_at IS NULL AND prior.requested_extension IS NULL AND next.requested_extension>prior.due_at
        WHEN 'reject_extension' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state
          AND prior.requested_extension IS NOT NULL AND next.requested_extension IS NULL
          AND next.due_at IS NOT DISTINCT FROM prior.due_at
        WHEN 'approve_extension' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state
          AND next.due_at=prior.requested_extension AND next.requested_extension IS NULL
          AND (who<>requester OR public.user_has_governance_clearance(who,(SELECT security_level_id FROM public.aggregations WHERE id=next.aggregation_id)))
        ELSE false END;
    IF NOT coalesce(allowed,false) THEN RAISE EXCEPTION 'Invalid loan transition' USING ERRCODE='23514'; END IF;
END $$;

CREATE OR REPLACE FUNCTION public.protect_loan_placement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.current_space_id,OLD.current_box_id) IS DISTINCT FROM (NEW.current_space_id,NEW.current_box_id)
        AND EXISTS(SELECT FROM public.physical_request_lines WHERE unit_id=NEW.id AND state IN ('in_transit','awaiting_acknowledgement','delivery_disputed','on_loan','return_in_transit','received'))
        AND current_setting('app.physical_custody_change',true) IS DISTINCT FROM 'authorized'
        AND disposition_private.physical_item_remaining('aggregations',NEW.id)
        AND NOT disposition_private.destruction_active('finalize',disposition_private.root_id(NEW.id)) THEN
        RAISE EXCEPTION 'Use the loan return workflow' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.guard_loan_custody() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item public.physical_request_lines; key bigint; operation text:=current_setting('app.physical_request_action',true);
BEGIN
    key:=CASE WHEN TG_OP='INSERT' THEN NEW.line_id ELSE OLD.line_id END;
    IF key IS NULL THEN
        IF TG_OP='UPDATE' AND NEW.line_id IS NOT NULL THEN
            RAISE EXCEPTION 'Start a new loan custody record' USING ERRCODE='23514';
        END IF;
        IF TG_OP='DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END IF;
    IF TG_OP='DELETE' THEN
        IF disposition_private.destruction_active('finalize',disposition_private.root_id(OLD.aggregation_id))
            OR EXISTS(SELECT FROM public.disposition_retained_records WHERE resource_kind='aggregation' AND resource_id=OLD.aggregation_id)
            THEN RETURN OLD; END IF;
        RAISE EXCEPTION 'Keep loan custody evidence' USING ERRCODE='23514';
    END IF;
    SELECT * INTO item FROM public.physical_request_lines WHERE id=key;
    IF TG_OP='UPDATE' AND operation='handover' AND
       (item.state<>'in_transit' OR to_jsonb(NEW)-'taken_to'<>to_jsonb(OLD)-'taken_to') THEN
        RAISE EXCEPTION 'Only the recipient can accept custody' USING ERRCODE='23514';
    END IF;
    IF current_setting('app.physical_recipient',true)='yes' THEN
        IF TG_OP='UPDATE' AND operation='acknowledge' AND item.state IN ('in_transit','awaiting_acknowledgement')
           AND current_setting('app.physical_loan_line',true)=key::text
           AND public.current_user_id()=item.recipient_id AND NEW.custodian_id=item.recipient_id
           AND public.physical_request_line_visible(item.recipient_id,item.id)
           AND public.user_can_view_aggregation(item.recipient_id,item.unit_id)
           AND OLD.received_at IS NULL AND to_jsonb(NEW)-'custodian_id'=to_jsonb(OLD)-'custodian_id' THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'Invalid recipient custody change' USING ERRCODE='23514';
    END IF;
    IF current_setting('app.physical_loan_line',true) IS DISTINCT FROM key::text OR NEW.line_id IS DISTINCT FROM key
        OR NEW.aggregation_id IS DISTINCT FROM item.unit_id OR operation IS NULL
        OR NOT public.physical_loan_worker(public.current_user_id(),item.site_id,item.unit_id)
        OR NOT public.physical_loan_worker(public.current_user_id(),item.site_id,item.aggregation_id)
        OR (TG_OP='INSERT' AND operation<>'dispatch')
        OR (TG_OP='UPDATE' AND (operation NOT IN ('handover','return_transit','receive','reshelve')
            OR NEW.dispatched_at<>OLD.dispatched_at OR (OLD.received_at IS NOT NULL AND operation<>'reshelve'))) THEN
        RAISE EXCEPTION 'Use the loan custody command' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.check_digital_medium_storage() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT FROM public.physical_custody WHERE aggregation_id = OLD.id AND received_at IS NULL)
       OR EXISTS (SELECT FROM public.physical_request_lines
                  WHERE (aggregation_id = OLD.id OR unit_id = OLD.id)
                    AND state IN ('in_transit', 'awaiting_acknowledgement', 'delivery_disputed', 'on_loan', 'return_in_transit', 'received')) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'aggregation_medium_active_loan',
            MESSAGE = 'Complete the loan return before changing the medium to Digital.';
    END IF;
    IF num_nonnulls(OLD.current_space_id, OLD.assigned_space_id, OLD.current_box_id, OLD.assigned_box_id,
                    NEW.current_space_id, NEW.assigned_space_id, NEW.current_box_id, NEW.assigned_box_id) > 0 THEN
        RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'aggregation_medium_storage_assigned',
            MESSAGE = 'Clear the physical location and box assignments before changing the medium to Digital.';
    END IF;
    RETURN NEW;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('166_physical_delivery_acknowledgement');

COMMIT;
