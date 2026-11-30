"""Validate every categorical configuration and exercise its target and counter through HTTP."""

from dataclasses import replace
from datetime import date, datetime, timezone
from itertools import product

import pytest

from backend.services.api import main
from backend.services.api.code_generation import CodeGenerationError, render
from backend.services.api.code_generation_creation import CreationBatch, generation_context
from backend.services.api.code_generation_store import PRIMARY_TEXT_FIELDS, lock_creation_bindings
from backend.services.api.code_generator_routes import Configuration, configuration
from tools.tests.test_code_generation_engine import context
from tools.tests.test_code_generator_settings_matrix import (
    RESETS_TO_TEST, SCOPES_TO_TEST, ineligible_setting, placeholder_examples,
)

from .test_code_generator_applicability import typed
from .test_code_generator_database import c, generator
from .test_code_generator_routes import PATH


PRIMARY = {
    "record": ("record_number", "title", "description"),
    "aggregation": ("aggregation_number", "title", "description", "assigned_location", "current_location"),
}
TARGETS = [
    (kind, field, applies_to)
    for kind, fields in PRIMARY.items()
    for field in (*fields, None)
    for applies_to in (("type",) if field is None else ("all", "untyped", "type"))
]


def test_settings_and_primary_field_inventory():
    assert set(Configuration.model_fields) == {
        "name", "kind", "primary_field", "type_id", "applies_to", "field_id", "pattern", "start",
        "increment", "scope", "reset_frequency", "padding_width", "max_code_length", "enabled",
    }
    assert {kind: set(fields) for kind, fields in PRIMARY.items()} == {
        kind: set(fields) for kind, fields in PRIMARY_TEXT_FIELDS.items()
    }


def target_fixture(c, kind, field):
    selected = typed(c, kind)
    field_id = None
    if field is None:
        field_id = c.execute(
            """INSERT INTO resource_type_fields(kind,type_id,name,display_order,data_type,max_length)
               VALUES(%s,%s,'Reference',1,'text',160) RETURNING id""", (kind, selected),
        ).fetchone()["id"]
    return selected, field_id


@pytest.mark.parametrize("kind,field,applies_to", TARGETS)
def test_every_placeholder_set_with_every_target_setting(c, kind, field, applies_to):
    selected, field_id = target_fixture(c, kind, field)
    unique = field in ("aggregation_number", "record_number")
    source = context()
    for tokens, pattern, expected in placeholder_examples():
        for scope, reset, enabled in product(SCOPES_TO_TEST, RESETS_TO_TEST, (True, False)):
            case = (tokens, scope, reset, enabled)
            body = Configuration(
                name="أرقام", kind=kind, primary_field=field, field_id=field_id,
                applies_to=applies_to, type_id=selected if applies_to == "type" else None,
                scope=scope, reset_frequency=reset, enabled=enabled, pattern=pattern,
                start=9, increment=10, padding_width=3, max_code_length=160,
            )
            rejected = ineligible_setting(tokens, scope, reset, unique)
            if rejected:
                with pytest.raises(CodeGenerationError) as error:
                    configuration(c, body)
                assert error.value.field == rejected, case
            else:
                config, values = configuration(c, body)
                assert values["enabled"] is enabled and values["applies_to"] == applies_to, case
                assert render(config, source, config.start) == expected, case
                assert config.warnings == (("two_digit_year_repeats",) if "YY" in tokens else ()), case


@pytest.mark.parametrize("kind,field,applies_to", TARGETS)
def test_settings_through_configuration_and_creation(client, c, aggregation, monkeypatch, kind, field, applies_to):
    # Only freeze the instant. Resolve parent, classification, owner, role and timezone normally.
    def fixed_context(*args, **kwargs):
        actual = generation_context(*args, **kwargs)
        return replace(actual, instant=datetime(2028, 2, 29, 21, tzinfo=timezone.utc))

    monkeypatch.setattr(main, "generation_context", fixed_context)
    local_day = date(2028, 3, 1)  # UTC+4 in the fixture's working timezone.
    selected, field_id = target_fixture(c, kind, field)
    other = typed(c, kind)
    c.commit()
    number = f"{kind}_number"
    parent_key = "aggregation_id" if kind == "record" else "parent_aggregation_id"
    for scope, reset in product(SCOPES_TO_TEST, RESETS_TO_TEST):
        # Unique literal per series prevents an earlier test allocation from occupying its first code.
        prefix = f"{scope}-{reset}"
        config = {
            "kind": kind, "name": prefix, "primary_field": field, "field_id": field_id,
            "applies_to": applies_to, "type_id": selected if applies_to == "type" else None,
            "pattern": prefix + "/{PARENT_AGGREGATION_NUMBER}/{CLASSIFICATION_SCHEME_CODE}/"
                       "{CLASSIFICATION_CODE}/{ORG_UNIT_CODE}/{ROLE_CODE}/{YYYY}/{MM}/{SERIAL}",
            "scope": scope, "reset_frequency": reset, "start": "9", "increment": "10",
            "padding_width": 2, "max_code_length": 160, "enabled": True,
        }
        saved = client.post(PATH, json=config)
        assert saved.status_code == 201, (prefix, saved.text)
        row = saved.json()
        for enabled in (True, False):
            if not enabled:
                response = client.put(
                    f"{PATH}/{row['id']}", json={**config, "enabled": False},
                    headers={"If-Match": str(row["version"]), "X-Change-Reason": "Pause this sequence"},
                )
                assert response.status_code == 200, (prefix, response.text)
            for identity in (None, selected, other):
                matches = applies_to == "all" or (
                    identity is None if applies_to == "untyped" else identity == selected
                )
                bound = [definition.id for definition in lock_creation_bindings(c, kind, identity)]
                assert bound == ([row["id"]] if enabled and matches else []), (prefix, enabled, identity)
            c.commit()  # Release the inspection locks before calling the modification routes.
            for index in (0, 1) if enabled else (0,):
                body = {number: f"manual-{prefix}-{enabled}-{index}", "title": "Manual title",
                        parent_key: aggregation["id"]}
                if applies_to == "type" or (applies_to == "all" and index == 1):
                    body["type_id"] = selected
                body.pop(field, None)
                creation = client.post(f"/api/v1/{kind}s", json=body)
                if not enabled and field in (number, "title"):
                    assert creation.status_code == 422, (prefix, creation.text)
                    detail = creation.json()["detail"]
                    assert (detail["code"], detail["field"]) == ("code_generator_required_value", field), detail
                    continue
                assert creation.status_code == 201, (prefix, enabled, creation.text)
                item = creation.json()
                value = item[field] if field else item["field_values"].get(str(field_id))
                if enabled:
                    expected = (f"{prefix}/AGG-001/TEST/TEST-01/test-root/system-administrator/"
                                f"{local_day:%Y/%m}/{9 + index * 10:02}")
                    assert value == expected, (prefix, enabled, field)
                else:
                    assert not value, (prefix, field, value)
            counters = c.execute(
                """SELECT scope_kind,scope_id,reset_frequency,period_bucket,last_serial
                   FROM code_generator_counters WHERE generator_id=%s""", (row["id"],),
            ).fetchall()
            identity = {"generator": 0, "parent_aggregation": aggregation["id"],
                        "classification": aggregation["classification_id"], "org_unit": aggregation["owning_org_unit_id"]}
            period = {"never": date.min, "yearly": local_day.replace(month=1, day=1),
                      "monthly": local_day.replace(day=1)}
            assert counters == [dict(scope_kind=scope, scope_id=identity[scope], reset_frequency=reset,
                                     period_bucket=period[reset], last_serial=19)], (prefix, enabled)


@pytest.mark.parametrize("kind,applies_to", product(PRIMARY, ("all", "untyped", "type")))
def test_stored_counters_across_scopes_months_and_years(c, aggregation, kind, applies_to):
    """Allocate all matching fields together, then cross calendar boundaries and revisit each scope."""
    selected, field_id = target_fixture(c, kind, None)
    second_org = c.execute(
        "INSERT INTO org_units(code,name) VALUES('BRANCH','Branch') RETURNING id"
    ).fetchone()["id"]
    second_class = c.execute(
        """INSERT INTO classifications(classification_scheme_id,code,title,is_terminal)
           SELECT classification_scheme_id,'SECOND','Second',true FROM classifications WHERE id=%s
           RETURNING id""", (aggregation["classification_id"],),
    ).fetchone()["id"]
    c.execute(
        """INSERT INTO classification_retention_rules
           (classification_id,current_period_years,intermediate_period_years,final_disposition)
           VALUES(%s,5,0,'destruction')""", (second_class,),
    )
    c.execute("SELECT set_config('app.creator_acl_role_id','1',true)")
    second_parent = c.execute(
        """INSERT INTO aggregations(aggregation_number,title,owning_org_unit_id,classification_id)
           VALUES('P2','Second parent',%s,%s) RETURNING id""", (second_org, second_class),
    ).fetchone()["id"]
    parents = (aggregation["id"], second_parent)
    placements = [(0, date(2027, 12, 31)), (1, date(2027, 12, 31)), (0, date(2027, 12, 31)),
                  (0, date(2028, 1, 1)), (1, date(2028, 1, 1)), (0, date(2028, 2, 1)),
                  (0, date(2028, 2, 2)), (0, date(2028, 12, 31)), (0, date(2029, 1, 1))]
    targets = [*PRIMARY[kind]]
    if applies_to == "type":
        targets.append(None)
    for scope, reset in product(SCOPES_TO_TEST, RESETS_TO_TEST):
        with c.transaction(force_rollback=True):
            for target in targets:
                generator(c, name=f"Sequence for {target or field_id}", kind=kind, primary_field=target,
                          applies_to=applies_to, type_id=selected if applies_to == "type" else None,
                          field_id=None if target else field_id, scope=scope, reset_frequency=reset,
                          pattern="{PARENT_AGGREGATION_NUMBER}/{CLASSIFICATION_SCHEME_CODE}/{CLASSIFICATION_CODE}/"
                                  "{ORG_UNIT_CODE}/{DATE}/{SERIAL}", padding_width=3)
            counts = {}
            for owner, day in placements:
                period = {"never": date.min, "yearly": day.replace(month=1, day=1),
                          "monthly": day.replace(day=1)}[reset]
                bucket = (0 if scope == "generator" else owner, period)
                counts[bucket] = counts.get(bucket, 0) + 1
                actual = generation_context(c, parent_id=parents[owner], classification_id=None,
                                            owner_org_unit_id=None, role_id=1)
                instant = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
                snapshot = replace(actual, instant=instant)
                type_id = None if applies_to == "untyped" else selected
                batch = CreationBatch(c, kind, type_id, lambda: snapshot)
                item = batch.add({}, "{}")
                prefix = ("AGG-001/TEST/TEST-01/test-root", "P2/TEST/SECOND/BRANCH")[owner]
                expected = f"{prefix}/{day:%Y%m%d}/{counts[bucket] * 10:03}"
                outputs = {key or str(field_id): expected for key in targets}
                assert batch.preview() == [outputs], (scope, reset, owner, day)
                batch.apply()
                assert item.generated == outputs, (scope, reset, owner, day)
