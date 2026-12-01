-- The existing partial unique indexes enforce identical enabled bindings.
-- Existing definitions, counters and issued values require no rewrite.
BEGIN;
ALTER TABLE public.code_generators DROP CONSTRAINT code_generators_primary_overlap;
INSERT INTO public.schema_migrations(version) VALUES ('133_code_generator_precedence');
COMMIT;
