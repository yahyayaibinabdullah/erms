BEGIN;

DROP TRIGGER IF EXISTS roles_default_profile ON public.roles;
DROP FUNCTION IF EXISTS public.default_role_profile();

INSERT INTO public.schema_migrations(version) VALUES ('145_require_explicit_role_profile');
COMMIT;
