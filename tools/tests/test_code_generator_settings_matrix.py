"""Specification-level oracles for pattern eligibility, formatting and simulated counters."""

from datetime import date
from itertools import combinations, product

import pytest

from backend.services.api.code_generation import (
    RESETS, SCENARIOS, SCOPES, TOKENS, CodeGenerationError, GeneratorConfig, preview_sequence,
)
from tools.tests.test_code_generation_engine import context


# Expected literal values are independent of parse_pattern and the production renderer.
TOKEN_VALUES = {
    "YYYY": "2026", "YY": "26", "MM": "11", "DD": "26", "DATE": "20261126",
    "PARENT_AGGREGATION_NUMBER": "FIN-12", "CLASSIFICATION_CODE": "3110",
    "CLASSIFICATION_SCHEME_CODE": "WTH", "ORG_UNIT_CODE": "FIN", "ROLE_CODE": "FIN-OFFICER",
}
SCOPES_TO_TEST = ("generator", "parent_aggregation", "classification", "org_unit")
RESETS_TO_TEST = ("never", "yearly", "monthly")
SIMULATIONS = ("same_scope", "different_scopes", "month_transition", "year_transition", "combined")


def test_settings_inventory():
    # A new selector option or placeholder must extend this matrix.
    assert TOKENS == {*TOKEN_VALUES, "SERIAL"}
    assert SCOPES == set(SCOPES_TO_TEST)
    assert RESETS == set(RESETS_TO_TEST)
    assert SCENARIOS == set(SIMULATIONS)


def ineligible_setting(tokens, scope, reset, unique):
    year = any(token in tokens for token in ("YYYY", "YY", "DATE"))
    month = "MM" in tokens or "DATE" in tokens
    if (reset == "yearly" and not year) or (reset == "monthly" and not (year and month)):
        return "reset_frequency"
    required = {
        "generator": (), "org_unit": ("ORG_UNIT_CODE",),
        "parent_aggregation": ("PARENT_AGGREGATION_NUMBER",) if unique else (),
        "classification": ("CLASSIFICATION_CODE", "CLASSIFICATION_SCHEME_CODE") if unique else (),
    }
    if not all(token in tokens for token in required[scope]):
        return "scope"
    return None


def placeholder_examples():
    """Build expected output from token meanings, independently of the production parser."""
    for size in range(len(TOKEN_VALUES) + 1):
        for tokens in combinations(TOKEN_VALUES, size):
            parts = ["{" + token + "}" for token in tokens]
            expected = [TOKEN_VALUES[token] for token in tokens]
            position = size // 2
            parts.insert(position, "{SERIAL}")
            expected.insert(position, "009")
            yield tokens, "{{م}}/" + "/".join(parts), "{م}/" + "/".join(expected)


# Counter scenarios use distinct identifiers for each kind of scope. Some scenarios
# revisit the first owner, or advance time for an owner first seen earlier.
@pytest.mark.parametrize("scenario,scope,reset", product(SIMULATIONS, SCOPES_TO_TEST, RESETS_TO_TEST))
def test_five_value_simulator_with_numeric_and_length_boundaries(scenario, scope, reset):
    first = context()
    second = context(parent_aggregation_id=42, classification_id=43, org_unit_id=44,
                     parent_aggregation_number="P2", classification_code="C2", org_unit_code="U2")
    owners = [False, False, True, False, True] if scenario in ("different_scopes", "combined") else [False] * 5
    days = [date(2028, 2, 29)] * 5
    if scenario == "year_transition" or (scenario == "combined" and reset != "monthly"):
        days = [date(2028, 12, 31)] * 3 + [date(2029, 1, 1)] * 2
    elif scenario in ("month_transition", "combined"):
        days = [date(2028, 2, 29)] * 3 + [date(2028, 3, 1)] * 2
    history = {}
    occurrence = {}
    expected_rows = []
    for day, use_second in zip(days, owners, strict=True):
        org = "U2" if use_second else "FIN"
        parent = "P2" if use_second else "FIN-12"
        classification = "C2" if use_second else "3110"
        scope_id = {"generator": 0, "parent_aggregation": 42 if use_second else 12,
                    "classification": 43 if use_second else 31, "org_unit": 44 if use_second else 7}[scope]
        period = {"never": date.min, "yearly": date(day.year, 1, 1), "monthly": day.replace(day=1)}[reset]
        count = occurrence.get((scope_id, period), 0)
        changed = scope_id in history and history[scope_id] != period
        expected_rows.append((day, scope_id, period, changed, count,
                              f"{day:%Y%m%d}/{org}/{parent}/WTH/{classification}/"))
        history[scope_id] = period
        occurrence[scope_id, period] = count + 1

    for start, step, width in product((0, 1, 9, 10, 10**35), (1, 10, 10**20), (None, 0, 1, 2, 4)):
        expected = []
        for day, identity, period, changed, count, prefix in expected_rows:
            serial = str(start + step * count)
            expected.append((day, identity, period, changed, serial, prefix + serial.zfill(width or 0)))
        longest = max(len(row[-1]) for row in expected)
        for margin in (-1, 0, 1):
            maximum = longest + margin
            settings = dict(name="Matrix", pattern="{DATE}/{ORG_UNIT_CODE}/{PARENT_AGGREGATION_NUMBER}/"
                            "{CLASSIFICATION_SCHEME_CODE}/{CLASSIFICATION_CODE}/{SERIAL}",
                            scope=scope, reset_frequency=reset, start=str(start), increment=str(step),
                            padding_width=width, max_code_length=maximum)
            config = GeneratorConfig.from_mapping(settings, globally_unique_number=True, field_max_length=maximum)
            case = (start, step, width, maximum)
            if margin < 0:
                with pytest.raises(CodeGenerationError) as error:
                    preview_sequence(config, first, second, scenario, sample_date=date(2028, 2, 29))
                assert error.value.code == "code_generator_length_exceeded", case
                continue
            actual = preview_sequence(config, first, second, scenario, sample_date=date(2028, 2, 29))
            assert [(r.date, r.scope_id, r.period_bucket, r.reset, r.serial, r.value) for r in actual] == expected, case
            assert all(r.scope_kind == scope for r in actual), case
