BEGIN;

SELECT set_config('app.event_source', 'migration', true),
       set_config('app.actor_type', 'automated_process', true),
       set_config('app.change_reason', 'Grant the seven Spaces privileges to All privileges', true);

WITH target AS (
    SELECT id FROM public.profiles WHERE code = 'ALL_PRIVS' FOR UPDATE
), added AS (
    INSERT INTO public.profile_privileges (profile_id, privilege_id)
    SELECT (SELECT id FROM target), (SELECT id FROM public.privileges WHERE code = requested.code)
    FROM (VALUES
        ('spaces.view'),
        ('spaces.administer'),
        ('physical_requests.create'),
        ('physical_requests.manage'),
        ('physical_requests.approve'),
        ('physical_requests.fulfil'),
        ('physical_requests.view_all')
    ) AS requested(code)
    ON CONFLICT (profile_id, privilege_id) DO NOTHING
    RETURNING profile_id
)
UPDATE public.profiles SET version = version + 1, date_updated = CURRENT_TIMESTAMP
WHERE id IN (SELECT profile_id FROM added);

INSERT INTO public.schema_migrations(version) VALUES ('144_all_privs_spaces');
COMMIT;
