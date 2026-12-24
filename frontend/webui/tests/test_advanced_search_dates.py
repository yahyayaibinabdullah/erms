"""Check the Advanced Search date contract in both interface languages."""
from contextvars import ContextVar
from copy import deepcopy
import json
from pathlib import Path

import pytest
from nicegui import Client, ui

from frontend.webui import locale_services
from frontend.webui.advanced_search_date_controls import SearchDateInput, render_search_dates
from frontend.webui.advanced_search_dates import SearchDateError, search_date_input, search_instant
from frontend.webui.advanced_search_model import (
    ADVANCED_SEARCH_FIELDS, advanced_search_node_from_expression, compile_advanced_search_node,
)
from frontend.webui.i18n_catalogue import clear_active_messages, set_active_messages
from frontend.webui.type_controls import literal

CATALOGUE = Path(__file__).parents[1] / "i18n"
AR = {row["message_key"]: row["translated_text"] for row in
      json.loads((CATALOGUE / "messages.ar.generated.json").read_text())["items"]}
EN = {row["message_key"]: row["default_text"] for row in
      json.loads((CATALOGUE / "messages.en.json").read_text())}
FIELDS = [(resource, name) for resource, fields in ADVANCED_SEARCH_FIELDS.items()
          for name, (_, kind, _) in fields.items() if kind == "datetime"]
LOCAL = "2025-01-01T08:25"
UTC = "2025-01-01T04:25:00Z"


@pytest.fixture(params=["en", "ar"])
def language(request, monkeypatch):
    monkeypatch.setattr(locale_services, "_active_locale", ContextVar("test_locale", default=None))
    locale_services.set_locale_context(request.param, "Asia/Dubai")
    set_active_messages(AR if request.param == "ar" else {})
    try:
        yield request.param
    finally:
        set_active_messages({})


@pytest.fixture
def client(language):
    session = Client(ui.page("/advanced-date-check"), request=None)
    try:
        with session:
            set_active_messages(AR if language == "ar" else {})
            locale_services.set_locale_context(language, "Asia/Dubai")
            yield session
    finally:
        clear_active_messages(session.id)
        locale_services.clear_locale_context(session.id)
        session.delete()


def condition(field, operator, value):
    return {"type": "condition", "kind": "structured", "field": field, "operator": operator, "value": value}


@pytest.mark.parametrize("resource,field", FIELDS)
@pytest.mark.parametrize("operator", ["eq", "ne", "lt", "lte", "gt", "gte", "between", "in", "not_in"])
def test_all_metadata_dates_convert_without_mutating_the_draft(language, resource, field, operator):
    assert len(FIELDS) == 9
    many = operator in {"between", "in", "not_in"}
    values = [LOCAL, "2025-01-02T00:10:03.123456+04:00"] if many else LOCAL
    tree = {"operator": "and", "children": [condition(field, operator, values)]}
    before = deepcopy(tree)
    result = compile_advanced_search_node(tree, resource)
    assert result == {"and": [{"field": field, "operator": operator,
                               "value": [UTC, "2025-01-01T20:10:03.123456Z"] if many else UTC}]}
    assert tree == before
    assert compile_advanced_search_node(advanced_search_node_from_expression(result), resource) == result


def test_null_operators_and_calendar_dates_are_unchanged(language):
    for op in ("is_null", "is_not_null"):
        assert compile_advanced_search_node(condition("date_closed", op, None), "aggregations") == {
            "field": "date_closed", "operator": op,
        }
    for kind, raw, expected in [
        ("date", "2025-01-01", "2025-01-01"),
        ("datetime", LOCAL, "2025-01-01T04:25:00+00:00"),
    ]:
        leaf = {"field": "type.1.field.2", "operator": "eq", "value": literal(kind, raw)}
        assert leaf["value"] == expected
        assert compile_advanced_search_node(advanced_search_node_from_expression(leaf), "records") == leaf


@pytest.mark.parametrize("bad", ["2025-01-01", "2025-02-29T14:30", "2025-01-01T25:01",
                                 "2025-01-01T01:01+00:75", "invalid", 42])
def test_invalid_date_never_reaches_the_request(client, language, bad):
    with pytest.raises(SearchDateError) as raised:
        search_instant(bad)
    template = (AR if language == "ar" else EN)["advanced_search.validation.datetime"]
    assert str(raised.value) == template.format(example="\u20682025-01-31 14:30\u2069")


def test_reopen_in_another_timezone_preserves_the_instant_and_precision(client, language):
    saved = {"field": "date_opened", "operator": "gt", "value": "2025-01-01T08:25:31.123456+04:00"}
    node = advanced_search_node_from_expression(saved)
    original = compile_advanced_search_node(node, "aggregations")
    locale_services.set_locale_context(language, "America/New_York")
    field, = render_search_dates(node, lambda: None)
    assert field.control.value == "2024-12-31T23:25:31.123"
    assert field.value == "2025-01-01T04:25:31.123456Z"
    assert compile_advanced_search_node(node, "aggregations") == original
    field.control.value = "2024-12-31T23:26"
    assert node["value"] == "2025-01-01T04:26:00Z"
    field.control.value = "2024-12-31T23:25:31.123456"
    assert compile_advanced_search_node(node, "aggregations") == original
    assert saved["value"] == "2025-01-01T08:25:31.123456+04:00"


def test_range_editor_starts_empty_and_validates_instant_order(client, language):
    node = condition("date_opened", "between", [])
    start, end = render_search_dates(node, lambda: None)
    end.control.value = LOCAL
    with pytest.raises(ValueError):
        compile_advanced_search_node(node, "aggregations")
    start.control.value = "2025-01-01T09:25"
    assert end.error == (AR if language == "ar" else EN)["advanced_search.validation.datetime_range"]
    with pytest.raises(SearchDateError):
        compile_advanced_search_node(node, "aggregations")
    start.control.value = "2025-01-01T00:01"
    assert not end.error
    assert compile_advanced_search_node(node, "aggregations")["value"] == ["2024-12-31T20:01:00Z", UTC]
    start.control.value = "2025-01-01T09:25"
    start.control.value = None
    assert start.error and not end.error


@pytest.mark.parametrize("choice,expected", [("earlier", "05:30"), ("later", "06:30")])
def test_gap_overlap_and_saved_occurrence(client, language, choice, expected):
    locale_services.set_locale_context(language, "America/New_York")
    node = condition("date_opened", "gt", "")
    field, = render_search_dates(node, lambda: None)
    field.control.value = "2025-03-09T02:30"
    assert "America/New_York" in field.error
    with pytest.raises(SearchDateError):
        compile_advanced_search_node(node, "aggregations")
    field.control.value = "2025-11-02T01:30"
    radio = next(e for e in field.choices.descendants() if isinstance(e, ui.radio))
    assert radio.options[choice] == (AR if language == "ar" else EN)["advanced_search.datetime." + choice]
    radio.value = choice
    assert not field.error
    assert node["value"] == f"2025-11-02T{expected}:00Z"
    reopened, = render_search_dates(node, lambda: None)
    assert reopened.control.value == "2025-11-02T01:30"
    assert reopened.value == node["value"] and not reopened.error


def test_multiple_occurrences_are_independent_and_never_truncated(client, language):
    locale_services.set_locale_context(language, "America/New_York")
    node = condition("date_opened", "in", [])
    field, = render_search_dates(node, lambda: None)
    field.control.value = "2025-11-02T01:30, 2025-11-02T01:30"
    for choice in ("earlier", "later"):
        radio = next(e for e in field.choices.descendants() if isinstance(e, ui.radio))
        radio.value = choice
    assert compile_advanced_search_node(node, "aggregations")["value"] == [
        "2025-11-02T05:30:00Z", "2025-11-02T06:30:00Z",
    ]
    assert not field.error
    field.control.value = ",".join([LOCAL] * 101)
    assert field.error
    with pytest.raises(SearchDateError):
        compile_advanced_search_node(node, "aggregations")


def test_optional_administration_date_can_be_cleared(client):
    field = SearchDateInput("Filter")
    field.control.value = LOCAL
    assert field.value == UTC
    assert search_date_input(field.value) == LOCAL
    field.control.value = None
    assert not field.value and not field.error
