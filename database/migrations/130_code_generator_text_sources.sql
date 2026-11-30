BEGIN;
CREATE OR REPLACE FUNCTION public.code_generator_parts(pattern text)
RETURNS TABLE(literal text, placeholder text)
LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE pos integer := 1; ending integer; pair text; buffer text := ''; token text; serials integer := 0;
BEGIN
    WHILE pos <= char_length(pattern) LOOP
        pair := substr(pattern,pos,2);
        IF pair IN ('{{','}}') THEN
            buffer := buffer || substr(pair,1,1); pos := pos+2;
        ELSIF substr(pattern,pos,1)='{' THEN
            IF buffer<>'' THEN literal:=buffer; placeholder:=NULL; RETURN NEXT; buffer:=''; END IF;
            ending:=strpos(substr(pattern,pos+1),'}');
            IF ending=0 THEN RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514'; END IF;
            token:=substr(pattern,pos+1,ending-1);
            IF token NOT IN ('YYYY','YY','MM','DD','DATE','PARENT_AGGREGATION_NUMBER',
                             'CLASSIFICATION_CODE','CLASSIFICATION_SCHEME_CODE','ORG_UNIT_CODE','ROLE_CODE','SERIAL') AND NOT (
                split_part(token,'.',1) IN ('PRIMARY','TYPE') AND
                token = split_part(token,'.',1) || '.' || public.resource_field_code(split_part(token,'.',2)) AND
                split_part(token,'.',2) <> '') THEN
                RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514';
            END IF;
            IF token='SERIAL' THEN serials:=serials+1; END IF;
            literal:=''; placeholder:=token; RETURN NEXT; pos:=pos+ending+1;
        ELSIF substr(pattern,pos,1)='}' THEN
            RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514';
        ELSE buffer:=buffer || substr(pattern,pos,1); pos:=pos+1;
        END IF;
    END LOOP;
    IF buffer<>'' THEN literal:=buffer; placeholder:=NULL; RETURN NEXT; END IF;
    IF serials<>1 THEN RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514'; END IF;
END $$;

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
    IF NEW.primary_field IN ('record_number','aggregation_number') AND
       ((NEW.scope='parent_aggregation' AND NOT 'PARENT_AGGREGATION_NUMBER'=ANY(tokens)) OR
        (NEW.scope='classification' AND NOT tokens @> ARRAY['CLASSIFICATION_SCHEME_CODE','CLASSIFICATION_CODE'])) THEN
        RAISE EXCEPTION 'code_generator_invalid_scope' USING ERRCODE='23514';
    END IF;
    NEW.version:=CASE WHEN TG_OP='INSERT' THEN 1 ELSE OLD.version+1 END;
    NEW.date_updated:=CURRENT_TIMESTAMP; NEW.updated_by_user_id:=current_user_id();
    RETURN NEW;
END $$;

CREATE TABLE public.code_generator_field_sources (
    generator_id bigint NOT NULL REFERENCES public.code_generators(id) ON DELETE CASCADE,
    kind text NOT NULL,
    type_id bigint NOT NULL,
    field_id bigint NOT NULL,
    code text NOT NULL,
    data_type text NOT NULL DEFAULT 'text' CHECK (data_type='text'),
    PRIMARY KEY (generator_id,field_id),
    FOREIGN KEY (kind,type_id,field_id,data_type) REFERENCES public.resource_type_fields(kind,type_id,id,data_type),
    FOREIGN KEY (kind,type_id,code) REFERENCES public.resource_type_fields(kind,type_id,code)
);
CREATE INDEX code_generator_field_sources_field ON public.code_generator_field_sources(field_id);

CREATE FUNCTION public.sync_code_generator_field_sources() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE token text; source_id bigint; code_value text;
BEGIN
    IF TG_OP='UPDATE' AND (OLD.pattern,OLD.kind,OLD.type_id,OLD.field_id,OLD.primary_field,OLD.retired_target)
        IS NOT DISTINCT FROM (NEW.pattern,NEW.kind,NEW.type_id,NEW.field_id,NEW.primary_field,NEW.retired_target)
    THEN RETURN NEW; END IF;
    DELETE FROM public.code_generator_field_sources WHERE generator_id=NEW.id;
    IF NEW.retired_target IS NOT NULL OR strpos(NEW.pattern,'.')=0 THEN RETURN NEW; END IF;
    FOR token IN SELECT DISTINCT placeholder FROM public.code_generator_parts(NEW.pattern)
                 WHERE strpos(placeholder,'.')>0 ORDER BY placeholder LOOP
        code_value := split_part(token,'.',2);
        IF split_part(token,'.',1)='PRIMARY' THEN
            IF code_value=upper(NEW.primary_field) OR NOT (
                code_value IN ('TITLE','DESCRIPTION') OR
                (NEW.kind='record' AND code_value='RECORD_NUMBER') OR
                (NEW.kind='aggregation' AND code_value IN ('AGGREGATION_NUMBER','ASSIGNED_LOCATION','CURRENT_LOCATION'))
            ) THEN RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514'; END IF;
        ELSE
            SELECT id INTO source_id FROM public.resource_type_fields
                WHERE kind=NEW.kind AND type_id=NEW.type_id AND code=code_value AND data_type='text'
                  AND id IS DISTINCT FROM NEW.field_id FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514'; END IF;
            INSERT INTO public.code_generator_field_sources(generator_id,kind,type_id,field_id,code)
                VALUES(NEW.id,NEW.kind,NEW.type_id,source_id,code_value);
        END IF;
    END LOOP;
    RETURN NEW;
END $$;
CREATE TRIGGER code_generators_field_sources AFTER INSERT OR UPDATE ON public.code_generators
    FOR EACH ROW EXECUTE FUNCTION public.sync_code_generator_field_sources();

CREATE OR REPLACE FUNCTION public.guard_generated_field_definition() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE blockers text;
BEGIN
    IF TG_OP='UPDATE' AND (NEW.data_type,NEW.max_length,NEW.code) IS NOT DISTINCT FROM (OLD.data_type,OLD.max_length,OLD.code) THEN
        RETURN NEW;
    END IF;
    -- An old snapshot can miss a committed generator-limit increase. Only a
    -- reduction needs this current-read check; compatible increases and label
    -- changes keep their existing behavior. Do not lock generator rows here:
    -- their writers can already be waiting for this field row.
    IF TG_OP='UPDATE' AND NEW.max_length<OLD.max_length AND
       current_setting('transaction_isolation') NOT IN ('read committed','read uncommitted') THEN
        RAISE EXCEPTION 'code_generator_current_snapshot_required' USING ERRCODE='40001';
    END IF;
    PERFORM pg_advisory_xact_lock(code_generator_binding_key(OLD.kind,NULL,OLD.id));
    IF TG_OP='DELETE' OR NEW.data_type<>'text' OR NEW.code<>OLD.code THEN
        SELECT string_agg(name, ', ' ORDER BY name,id) INTO blockers
          FROM code_generators g WHERE
            (g.field_id=OLD.id AND (TG_OP='DELETE' OR NEW.data_type<>'text')) OR
            EXISTS(SELECT FROM code_generator_field_sources s WHERE s.field_id=OLD.id AND s.generator_id=g.id);
        IF blockers IS NOT NULL THEN
            RAISE EXCEPTION USING MESSAGE=CASE WHEN TG_OP='UPDATE' AND NEW.code<>OLD.code AND NEW.data_type=OLD.data_type
                THEN 'code_generator_field_code_protected' ELSE 'code_generator_field_protected' END, ERRCODE='23514',
                DETAIL=jsonb_build_object('field',OLD.name,'generators',blockers)::text;
        END IF;
    END IF;
    IF TG_OP='UPDATE' AND EXISTS(SELECT FROM code_generators WHERE field_id=OLD.id AND max_code_length>NEW.max_length) THEN
        RAISE EXCEPTION 'code_generator_incompatible_field' USING ERRCODE='23514';
    END IF;
    RETURN CASE WHEN TG_OP='DELETE' THEN OLD ELSE NEW END;
END $$;
DROP TRIGGER resource_fields_generator_guard ON public.resource_type_fields;
CREATE TRIGGER resource_fields_generator_guard BEFORE DELETE OR UPDATE OF data_type,max_length,code ON public.resource_type_fields
    FOR EACH ROW EXECUTE FUNCTION public.guard_generated_field_definition();
INSERT INTO public.schema_migrations(version) VALUES ('130_code_generator_text_sources');
COMMIT;
