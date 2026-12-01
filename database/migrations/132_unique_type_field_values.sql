BEGIN;

CREATE FUNCTION public.resource_unique_text(input text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
RETURN nullif(normalize(btrim(input, U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000')), '');

CREATE TYPE public.resource_unique_key AS (field_id bigint, literal public.resource_field_literal);

CREATE FUNCTION public.resource_unique_value(field bigint, literal public.resource_field_literal)
RETURNS public.resource_unique_key LANGUAGE plpgsql IMMUTABLE STRICT PARALLEL SAFE AS $$
BEGIN
    IF literal.text_value IS NOT NULL THEN
        literal.text_value := public.resource_unique_text(literal.text_value);
        IF literal.text_value IS NULL THEN RETURN NULL; END IF;
    END IF;
    RETURN ROW(field,literal)::public.resource_unique_key;
END $$;

ALTER TABLE public.resource_type_fields
    ADD COLUMN unique_values boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT resource_field_unique_default CHECK
        (NOT unique_values OR default_value IS NOT DISTINCT FROM NULL OR
         public.resource_unique_value(id,default_value) IS NOT DISTINCT FROM NULL),
    ADD CONSTRAINT resource_field_unique_setting UNIQUE (id,unique_values);

-- Propagate a setting change atomically, including its check on existing rows.
-- The FK also prevents a concurrent writer from using an obsolete setting.
ALTER TABLE public.resource_type_values
    ADD COLUMN unique_values boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT resource_value_unique_setting FOREIGN KEY (field_id,unique_values)
        REFERENCES public.resource_type_fields (id,unique_values) ON UPDATE CASCADE;

CREATE FUNCTION public.resource_value_inherit_uniqueness() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT unique_values INTO NEW.unique_values
    FROM public.resource_type_fields WHERE id=NEW.field_id FOR KEY SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Unknown type field' USING ERRCODE='23503';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER inherit_value_uniqueness BEFORE INSERT OR UPDATE OF field_id ON public.resource_type_values
    FOR EACH ROW EXECUTE FUNCTION public.resource_value_inherit_uniqueness();

-- A hash exclusion index stores a fixed-size key and PostgreSQL rechecks
-- equality against the complete typed value, even on a hash collision.
ALTER TABLE public.record_type_values ADD CONSTRAINT record_type_value_taken
    EXCLUDE USING hash (public.resource_unique_value(field_id,value) WITH =)
    WHERE (unique_values AND public.resource_unique_value(field_id,value) IS DISTINCT FROM NULL);
ALTER TABLE public.aggregation_type_values ADD CONSTRAINT aggregation_type_value_taken
    EXCLUDE USING hash (public.resource_unique_value(field_id,value) WITH =)
    WHERE (unique_values AND public.resource_unique_value(field_id,value) IS DISTINCT FROM NULL);

CREATE FUNCTION public.code_generator_unique_scope_ok(scope text, tokens text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN CASE scope
    WHEN 'parent_aggregation' THEN coalesce('PARENT_AGGREGATION_NUMBER'=ANY(tokens),false)
    WHEN 'classification' THEN coalesce(tokens @> ARRAY['CLASSIFICATION_SCHEME_CODE','CLASSIFICATION_CODE'],false)
    ELSE true END;

CREATE OR REPLACE FUNCTION public.guard_code_generator() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_field bigint; old_kind text; old_primary text; guard_key bigint; tokens text[]; minimum_length integer;
        field public.resource_type_fields%ROWTYPE; installer boolean; source_codes text[];
BEGIN
    installer:=current_user_id() IS NULL AND coalesce(current_setting('app.event_source',true),'') IN ('seeding','migration');
    IF NOT installer AND (NOT coalesce(user_has_global_privilege(current_user_id(),'app.settings.manage'),false) OR
        NOT EXISTS(SELECT FROM users WHERE id=current_user_id() AND account_type='person' AND status='active')) THEN
        RAISE EXCEPTION 'code_generator_access_denied' USING ERRCODE='42501';
    END IF;
    IF TG_OP<>'INSERT' AND NOT installer AND NOT resource_type_has_text(coalesce(current_setting('app.change_reason',true),'')) THEN
        RAISE EXCEPTION 'code_generator_reason_required' USING ERRCODE='23514';
    END IF;
    IF TG_OP<>'INSERT' THEN old_field:=OLD.field_id; old_kind:=OLD.kind; old_primary:=OLD.primary_field; END IF;
    -- Lock targets and source fields in the same order as creation, before binding guards.
    IF TG_OP<>'DELETE' AND NEW.retired_target IS NULL AND strpos(NEW.pattern,'{TYPE.')>0 THEN
        SELECT array_agg(split_part(placeholder,'.',2)) INTO source_codes
          FROM code_generator_parts(NEW.pattern) WHERE split_part(placeholder,'.',1)='TYPE';
    END IF;
    PERFORM id FROM resource_type_fields WHERE id=ANY(array_remove(ARRAY[old_field,
        CASE WHEN TG_OP<>'DELETE' THEN NEW.field_id END],NULL))
        OR (kind=NEW.kind AND type_id=NEW.type_id AND code=ANY(source_codes))
        ORDER BY id FOR SHARE;
    FOR guard_key IN SELECT DISTINCT key FROM unnest(ARRAY[
        code_generator_binding_key(old_kind,old_primary,old_field),
        CASE WHEN TG_OP<>'DELETE' THEN code_generator_binding_key(NEW.kind,NEW.primary_field,NEW.field_id) END
    ]) key WHERE key IS NOT NULL ORDER BY key LOOP
        PERFORM pg_advisory_xact_lock(guard_key);
    END LOOP;
    IF TG_OP<>'INSERT' AND OLD.retired_target IS NOT NULL THEN
        RAISE EXCEPTION 'code_generator_retired' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    IF NEW.retired_target IS NOT NULL THEN
        IF TG_OP<>'UPDATE' THEN
            RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514';
        END IF;
        -- Wait for any final counter write after acquiring the target locks.
        PERFORM id FROM code_generators WHERE id=OLD.id FOR UPDATE;
        -- Use the stored definition, never caller-supplied historical settings.
        NEW:=OLD;
        NEW.retired_target:=code_generator_snapshot(OLD)->'target_snapshot';
        IF OLD.primary_field IS NULL AND OLD.field_id IS NULL THEN
            -- An older installation may already have detached this definition.
            SELECT coalesce((
                SELECT before_state->'target_snapshot' FROM event_history
                WHERE entity_type='code_generator' AND entity_id=OLD.id
                  AND (before_state->>'primary_field' IS NOT NULL OR before_state->>'field_id' IS NOT NULL)
                ORDER BY id DESC LIMIT 1
            ),NEW.retired_target) INTO NEW.retired_target;
        END IF;
        NEW.enabled:=false;
        NEW.primary_field:=NULL;
        NEW.type_id:=NULL;
        NEW.field_id:=NULL;
        NEW.applies_to:='all';
    ELSIF TG_OP='UPDATE' AND (OLD.primary_field IS NOT NULL OR OLD.field_id IS NOT NULL)
           AND NEW.primary_field IS NULL AND NEW.field_id IS NULL THEN
        RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514';
    END IF;
    IF TG_OP='UPDATE' AND NEW.id IS DISTINCT FROM OLD.id THEN
        RAISE EXCEPTION 'code_generator_identity_immutable' USING ERRCODE='23514';
    END IF;
    IF NEW.field_id IS NOT NULL THEN
        SELECT * INTO field FROM resource_type_fields WHERE id=NEW.field_id;
        IF NOT FOUND OR (field.kind,field.type_id,field.data_type) IS DISTINCT FROM (NEW.kind,NEW.type_id,'text'::text) THEN
            RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514';
        END IF;
        IF NEW.max_code_length>field.max_length THEN
            RAISE EXCEPTION 'code_generator_length_exceeded' USING ERRCODE='23514';
        END IF;
    ELSIF NEW.primary_field IN ('assigned_location','current_location') AND NEW.max_code_length>200 THEN
        RAISE EXCEPTION 'code_generator_length_exceeded' USING ERRCODE='23514';
    END IF;
    SELECT array_agg(placeholder) FILTER(WHERE placeholder IS NOT NULL),
           sum(CASE WHEN placeholder IS NULL THEN char_length(literal)
                    WHEN placeholder='SERIAL' THEN greatest(NEW.padding_width,char_length(trunc(NEW.start)::text))
                    WHEN placeholder='YYYY' THEN 4 WHEN placeholder IN ('YY','MM','DD') THEN 2
                    WHEN placeholder='DATE' THEN 8 ELSE 1 END)
      INTO tokens,minimum_length FROM code_generator_parts(NEW.pattern);
    IF NOT coalesce('SERIAL'=ANY(tokens),false) THEN
        NEW.scope:='generator'; NEW.reset_frequency:='never'; NEW.start:=1; NEW.increment:=1; NEW.padding_width:=0;
    END IF;
    IF minimum_length>NEW.max_code_length THEN RAISE EXCEPTION 'code_generator_length_exceeded' USING ERRCODE='23514'; END IF;
    IF NEW.reset_frequency IN ('yearly','monthly') AND NOT tokens && ARRAY['YYYY','YY','DATE'] THEN
        RAISE EXCEPTION 'code_generator_invalid_reset' USING ERRCODE='23514';
    END IF;
    IF NEW.reset_frequency='monthly' AND NOT tokens && ARRAY['MM','DATE'] THEN
        RAISE EXCEPTION 'code_generator_invalid_reset' USING ERRCODE='23514';
    END IF;
    IF NEW.scope='org_unit' AND NOT 'ORG_UNIT_CODE'=ANY(tokens) THEN
        RAISE EXCEPTION 'code_generator_invalid_scope' USING ERRCODE='23514';
    END IF;
    IF (NEW.primary_field IN ('record_number','aggregation_number') OR field.unique_values)
       AND NOT public.code_generator_unique_scope_ok(NEW.scope,tokens) THEN
        RAISE EXCEPTION 'code_generator_invalid_scope' USING ERRCODE='23514';
    END IF;
    NEW.version:=CASE WHEN TG_OP='INSERT' THEN 1 ELSE OLD.version+1 END;
    NEW.date_updated:=CURRENT_TIMESTAMP; NEW.updated_by_user_id:=current_user_id();
    RETURN NEW;
END $$;

CREATE FUNCTION public.resource_field_check_unique_generator() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT FROM public.code_generators g WHERE g.field_id=NEW.id
        AND NOT public.code_generator_unique_scope_ok(g.scope,
            ARRAY(SELECT placeholder FROM public.code_generator_parts(g.pattern) WHERE placeholder IS NOT NULL))) THEN
        RAISE EXCEPTION 'Incompatible generator scope' USING ERRCODE='23514', CONSTRAINT='resource_field_unique_scope';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER check_unique_generator AFTER UPDATE OF unique_values ON public.resource_type_fields
    FOR EACH ROW WHEN (NEW.unique_values AND NOT OLD.unique_values)
    EXECUTE FUNCTION public.resource_field_check_unique_generator();

INSERT INTO public.schema_migrations(version) VALUES ('132_unique_type_field_values');
COMMIT;
