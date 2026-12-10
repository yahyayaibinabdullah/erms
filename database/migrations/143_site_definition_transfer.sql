BEGIN;

ALTER TABLE public.space_hierarchies ADD COLUMN translations jsonb CHECK (jsonb_typeof(translations)='object');

CREATE TRIGGER validate_space_hierarchies_translations BEFORE INSERT OR UPDATE OF translations ON public.space_hierarchies
    FOR EACH ROW EXECUTE FUNCTION public.validate_multilingual_entity_translations();

ALTER TABLE public.spaces ADD COLUMN translations jsonb CHECK (jsonb_typeof(translations)='object');

CREATE TRIGGER validate_spaces_translations BEFORE INSERT OR UPDATE OF translations ON public.spaces
    FOR EACH ROW EXECUTE FUNCTION public.validate_multilingual_entity_translations();

INSERT INTO public.schema_migrations(version) VALUES ('143_site_definition_transfer');
COMMIT;
