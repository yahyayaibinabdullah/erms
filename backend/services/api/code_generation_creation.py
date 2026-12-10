"""One transactional generator batch for authorized final resource creation.

Adapters resolve existing resource/type/role rules first. Collect every item
before apply(), so a separate-record drop locks all counters in one stable
order rather than acquiring later counters while holding earlier ones.
"""

from dataclasses import dataclass, field, replace
from decimal import Decimal
import hashlib
import json
import re
from typing import Callable

from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from .typed_metadata import TypeValueTaken
from .code_generation import CodeGenerationError, GenerationContext, counter_key, is_blank_text, next_serial, render
from .code_generation_store import (
    PRIMARY_TARGET_FIELDS, PRIMARY_TEXT_FIELDS, CounterState, LockedGenerator, allocate_locked, available_serial,
    lock_counters, lock_creation_bindings, read_counter,
)


def generation_context(
    c: Connection, *, parent_id: int | None, classification_id: int | None,
    owner_org_unit_id: int | None, role_id: int | None,
) -> GenerationContext:
    """One server snapshot/instant, existing owning unit and selected Create for."""
    row=c.execute("""WITH RECURSIVE lineage AS (
        SELECT id,parent_aggregation_id,classification_id FROM aggregations WHERE id=%s
        UNION ALL SELECT ancestor.id,ancestor.parent_aggregation_id,ancestor.classification_id
        FROM aggregations ancestor JOIN lineage child ON ancestor.id=child.parent_aggregation_id
        ), root AS (SELECT classification_id FROM lineage WHERE parent_aggregation_id IS NULL)
        SELECT statement_timestamp() AS instant,settings.value#>>'{}' AS working_timezone,
        parent.id AS parent_aggregation_id,parent.aggregation_number AS parent_aggregation_number,
        classification.id AS classification_id,classification.code AS classification_code,
        scheme.code AS classification_scheme_code,owner.id AS org_unit_id,owner.code AS org_unit_code,role.code AS role_code
        FROM application_settings settings
        LEFT JOIN aggregations parent ON parent.id=%s
        LEFT JOIN root ON true
        LEFT JOIN classifications classification ON classification.id=CASE WHEN parent.id IS NULL THEN %s ELSE root.classification_id END
        LEFT JOIN classification_schemes scheme ON scheme.id=classification.classification_scheme_id
        LEFT JOIN org_units owner ON owner.id=coalesce(parent.owning_org_unit_id,%s)
        LEFT JOIN roles role ON role.id=%s
        WHERE settings.key='DEFAULT_WORKING_TIMEZONE'""",(parent_id,parent_id,classification_id,owner_org_unit_id,role_id)).fetchone()
    return GenerationContext(**row)


def validate_intent(kind: str, intent: dict) -> dict:
    if not isinstance(intent,dict) or any(key not in PRIMARY_TARGET_FIELDS[kind] for key in intent):
        raise CodeGenerationError("code_generator_invalid",field="generation_intent")
    for value in intent.values():
        if not isinstance(value,dict) or value.get("source") not in {"generator","legacy"}:
            raise CodeGenerationError("code_generator_invalid",field="generation_intent")
        source=value["source"]
        allowed = {"source", "generator_id"} if source == "generator" else {"source"}
        if source == "generator" and "source_fingerprint" in value:
            if not isinstance(value["source_fingerprint"], str) or not re.fullmatch("[0-9a-f]{64}", value["source_fingerprint"]):
                raise CodeGenerationError("code_generator_invalid", field="generation_intent")
            allowed.add("source_fingerprint")
        if set(value) != allowed:
            raise CodeGenerationError("code_generator_invalid",field="generation_intent")
        if source=="generator" and (type(value["generator_id"]) is not int or value["generator_id"]<=0):
            raise CodeGenerationError("code_generator_invalid",field="generation_intent")
    return intent


def normalize_create_text(kind: str, values: dict, intent: dict, *, draft: bool=False) -> dict:
    """Preserve the create models' manual trimming and exact automatic literals."""
    validate_intent(kind,intent)
    for key in PRIMARY_TEXT_FIELDS[kind]:
        value=values.get(key)
        if key!="description" and isinstance(value,str) and intent.get(key,{}).get("source")!="generator":
            values[key]=value.strip()
        if draft and key in {"record_number","title"} and key in values and is_blank_text(values[key]):
            values[key]=None
            intent.pop(key,None)
    return values


@dataclass
class CreationItem:
    values: dict
    raw: str
    intent: dict
    generated: dict[str,str] = field(default_factory=dict)


@dataclass(frozen=True)
class RequestedValue:
    item: int
    definition: LockedGenerator
    chosen_code: str | None


def placement_source(connection,primary_values,code):
    side="current" if code=="CURRENT_LOCATION" else "assigned"
    space_id=primary_values.get(side+"_space_id")
    box_id=primary_values.get(side+"_box_id")
    if type(box_id) is int and box_id>0:
        box=connection.execute(f"""SELECT b.{side}_space_id AS id FROM physical_boxes b
            JOIN spaces s ON s.id=b.{side}_space_id WHERE b.id=%s AND space_site_access(s.site_id,'aggregation.location.change')""",
            (box_id,)).fetchone()
        if not box or (space_id is not None and space_id!=box["id"]):
            return None
        space_id=box["id"]
    if type(space_id) is not int or space_id<=0:
        return None
    row=connection.execute("""SELECT space_full_address(s.id) AS address FROM spaces s
        JOIN space_sites cfg ON cfg.id=s.site_id JOIN space_hierarchies h ON h.id=s.hierarchy_id
        WHERE s.id=%s AND cfg.publication='published' AND s.space_type=h.levels[cardinality(h.levels)]
            AND space_site_access(s.site_id,'aggregation.location.change')""",(space_id,)).fetchone()
    return row["address"] if row else None


def item_context(context, definition, primary_values, raw, connection=None):
    tokens = definition.config.source_tokens
    if not tokens:
        return context
    typed = (json.loads(raw, parse_int=Decimal, parse_float=Decimal).get("field_values", {})
             if any(token.startswith("TYPE.") for token in tokens) else {})
    if not isinstance(typed, dict):
        raise CodeGenerationError("code_generator_invalid", field="field_values")
    sources = {}
    for token in tokens:
        namespace, code = token.split(".")
        value = (primary_values.get(code.lower()) if namespace == "PRIMARY" else
                 typed.get(str(definition.source_fields[token])))
        if token in ("PRIMARY.CURRENT_LOCATION","PRIMARY.ASSIGNED_LOCATION") and connection is not None:
            value=placement_source(connection,primary_values,code)
        sources[token] = value if isinstance(value, str) else None
    return replace(context, source_values=sources)


def source_fingerprint(context):
    if not context.source_values:
        return None
    encoded = json.dumps(context.source_values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


class CreationBatch:
    def __init__(self, c: Connection, kind: str, type_id: int | None, context: Callable[[],GenerationContext]):
        self.c=c
        self.kind=kind
        self.definitions=lock_creation_bindings(c,kind,type_id)
        self._context=context
        self._resolved_context=None
        self.items: list[CreationItem]=[]
        self.manual_values: dict[int, list[str]] = {}
        self.requested: list[RequestedValue]=[]

    @property
    def context(self):
        if self._resolved_context is None:
            self._resolved_context=self._context()
        return self._resolved_context

    def add(self, values: dict, raw: str, *, intent: dict | None=None) -> CreationItem:
        """Static defaults are already merged; required-value validation follows apply."""
        intent=validate_intent(self.kind,{} if intent is None else intent)
        primary={g.primary_field:g for g in self.definitions if g.primary_field is not None}
        for key,origin in intent.items():
            if is_blank_text(values.get(key)):
                continue
            definition=primary.get(key)
            if ((origin["source"]=="generator" and (definition is None or definition.id!=origin["generator_id"]))
                or origin["source"]=="legacy" and definition is not None):
                raise CodeGenerationError("code_generator_recommendation_conflict")
        item=CreationItem(values,raw,intent)
        index=len(self.items)
        self.items.append(item)
        typed=[g.field_id for g in self.definitions if g.field_id is not None]
        blanks={}
        if typed:
            blanks={row["id"]:row for row in self.c.execute("""SELECT id, value #>> '{}' AS text_value,
                value IS NULL OR value='null'::jsonb OR
                (jsonb_typeof(value)='string' AND NOT resource_type_has_text(value#>>'{}')) AS blank
                FROM unnest(%s::bigint[]) AS requested(id) LEFT JOIN LATERAL (
                    SELECT %s::jsonb->'field_values'->id::text AS value) input ON true""",(typed,raw)).fetchall()}
        for definition in self.definitions:
            key=definition.primary_field
            chosen=None
            if key is not None:
                value=values.get(key)
                automatic=intent.get(key,{}).get("source")=="generator"
                if not is_blank_text(value) and not automatic:
                    continue
                if automatic and not is_blank_text(value):
                    chosen=value
            elif not blanks[definition.field_id]["blank"]:
                if definition.unique_field:
                    self.manual_values.setdefault(definition.field_id, []).append(blanks[definition.field_id]["text_value"])
                continue
            self.requested.append(RequestedValue(index,definition,chosen))
        return item

    def _values(self, *, allocate: bool) -> list[dict[str,str]]:
        results=[{} for _ in self.items]
        if not self.requested:
            return results
        context=self.context
        keys = {r.definition.id: counter_key(r.definition.config, context)
                for r in self.requested if r.definition.config.has_serial}
        desired = [(r.definition, keys[r.definition.id]) for r in self.requested if r.definition.id in keys]
        states=lock_counters(self.c,desired) if allocate else {
            (identity,key):read_counter(self.c,identity,key) for identity,key in
            sorted({(definition.id,key) for definition,key in desired},key=lambda pair:(pair[0],pair[1].scope_kind,pair[1].scope_id,pair[1].reset_frequency,pair[1].period_bucket))}
        reserved = {key: values.copy() for key, values in self.manual_values.items()}
        for request in self.requested:
            definition = request.definition
            item = self.items[request.item]
            context = item_context(self.context, definition, item.values, item.raw,self.c)
            if request.chosen_code is not None:
                original = item.intent[definition.primary_field].get("source_fingerprint")
                if original != source_fingerprint(context):
                    raise CodeGenerationError("code_generator_recommendation_conflict")
            target = definition.primary_field or str(definition.field_id)
            if not definition.config.has_serial:
                value = render(definition.config, context)
                if request.chosen_code is not None and request.chosen_code != value:
                    raise CodeGenerationError("code_generator_recommendation_conflict")
                results[request.item][target] = value
                continue
            key = keys[definition.id]
            state=states[definition.id,key]
            options = {"reserved": reserved.setdefault(definition.field_id, [])} if definition.unique_field else {}
            if allocate:
                code,updated=allocate_locked(self.c,definition,context,state,chosen_code=request.chosen_code, **options)
            else:
                serial=available_serial(self.c,definition,context,next_serial(definition.config,state.last_serial,state.forward_next), **options)
                code=render(definition.config,context,serial)
                if request.chosen_code is not None and code!=request.chosen_code:
                    raise CodeGenerationError("code_generator_recommendation_conflict")
                updated=CounterState(key,serial,None,state.version)
            if definition.unique_field:
                reserved[definition.field_id].append(code)
            states[definition.id,key]=updated
            results[request.item][target]=code
        return results

    def preview(self) -> list[dict[str,str]]:
        """Non-consuming live candidates for preparation, never a reservation."""
        return self._values(allocate=False)

    def apply(self, *, prepared_values: list[dict[str,str]] | None=None) -> None:
        results=self._values(allocate=True)
        if prepared_values is not None and any(
            any(values.get(key)!=value for key,value in expected.items())
            for values,expected in zip(results,prepared_values,strict=True)
        ):
            raise CodeGenerationError("code_generator_recommendation_conflict")
        for item,values in zip(self.items,results,strict=True):
            typed={}
            for key,value in values.items():
                if key in PRIMARY_TARGET_FIELDS[self.kind]:
                    item.values[key]=value
                else:
                    typed[key]=value
            if typed:
                item.raw=self.c.execute("""SELECT jsonb_set(%s::jsonb,'{field_values}',
                    coalesce(%s::jsonb->'field_values','{}'::jsonb)||%s::jsonb,true)::text AS raw""",
                    (item.raw,item.raw,Jsonb(typed))).fetchone()["raw"]
            item.generated=values

    def number_source(self, index: int) -> str | None:
        number="record_number" if self.kind=="record" else "aggregation_number"
        requested=next((entry for entry in self.requested if entry.item==index and entry.definition.primary_field==number),None)
        if requested is None:
            return None
        if requested.chosen_code is not None:
            return "chosen"
        return "blank" if requested.definition.config.has_serial else "fixed"

    def validate_primary(self) -> None:
        number="record_number" if self.kind=="record" else "aggregation_number"
        for item in self.items:
            for key in (number,"title"):
                if is_blank_text(item.values.get(key)):
                    raise CodeGenerationError("code_generator_required_value",field=key)
            for key in ("assigned_location","current_location"):
                value=item.values.get(key)
                if value is not None and (is_blank_text(value) or len(value)>200):
                    raise CodeGenerationError("code_generator_required_value",field=key)


def persist_batch(c: Connection, batch: CreationBatch, type_id: int | None, store, *, prepared_values=None):
    """Persist resources and all generated fields atomically, retrying only new numbers.

    store(index,item,prepared_metadata) may only perform transactional persistence;
    uploads and conversion must already be prepared before entering this loop.
    """
    constraint="records_record_number_key" if batch.kind=="record" else "aggregations_aggregation_number_key"
    while True:
        index=None
        try:
            with c.transaction():
                batch.apply(prepared_values=prepared_values)
                batch.validate_primary()
                prepared=[typed_creation(c,batch.kind,type_id,item.raw) for item in batch.items]
                results=[]
                for index,(item,metadata) in enumerate(zip(batch.items,prepared,strict=True)):
                    results.append(store(index,item,metadata))
                return results
        except TypeValueTaken as error:
            # A manual writer can claim an automatically selected value after lookup.
            # Roll back the batch and counters, then read the newly committed holder.
            if not any(r.item == index and r.definition.field_id == error.field_id
                       and r.definition.config.has_serial for r in batch.requested):
                raise
        except UniqueViolation as error:
            if error.diag.constraint_name!=constraint or index is None:
                raise
            source=batch.number_source(index)
            if source=="chosen" or prepared_values is not None:
                raise CodeGenerationError("code_generator_recommendation_conflict") from None
            if source=="fixed":
                raise CodeGenerationError("code_generator_number_taken") from None
            if source!="blank":
                raise
            # Recompute the entire batch after the savepoint rollback. This
            # preserves its order and rolls back every other generated field.


def typed_creation(c,kind,type_id,raw):
    from .typed_metadata import validate_creation
    return validate_creation(c,kind,type_id,raw)
