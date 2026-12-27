from frontend.webui.tests.search_sources import search_sources
from frontend.webui.tests.record_sources import record_sources
import pytest
from pathlib import Path
from frontend.webui.tests.aggregation_sources import aggregation_sources
from frontend.webui.tests.localization_assertions import with_english_messages

from frontend.webui.advanced_search_model import advanced_search_depth
from frontend.webui.advanced_search_model import advanced_search_has_positive_full_text
from frontend.webui.advanced_search_model import advanced_search_leaf_count
from frontend.webui.advanced_search_model import advanced_search_node_from_expression
from frontend.webui.advanced_search_model import advanced_search_operators
from frontend.webui.advanced_search_model import advanced_search_field_options
from frontend.webui.advanced_search_model import advanced_search_empty_value
from frontend.webui.advanced_search_model import advanced_search_has_component_field
from frontend.webui.advanced_search_model import compile_advanced_search_node


APP_SOURCE = with_english_messages(
    (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8") + aggregation_sources() + record_sources() + search_sources()
)


SELECTOR_SOURCE = with_english_messages((Path(__file__).parents[1] / 'entity_selectors.py').read_text())
CLASSIFICATION_SOURCE = with_english_messages((Path(__file__).parents[1] / 'classification_selectors.py').read_text())
COMPACT_SOURCE = with_english_messages((Path(__file__).parents[1] / 'compact_resource_view.py').read_text())

def test_nested_builder_compiles_existing_boolean_and_full_text_grammar():
    tree = {"type": "group", "operator": "and", "children": [
        {"type": "condition", "kind": "structured", "field": "date_originated", "operator": "between", "value": ["2026-01-01T00:00:00Z", "2026-12-31T23:59:59Z"]},
        {"type": "group", "operator": "or", "children": [
            {"type": "condition", "kind": "structured", "field": "title", "operator": "contains_ci", "value": "budget"},
            {"type": "group", "operator": "not", "children": [
                {"type": "condition", "kind": "full_text", "query": "draft", "sources": ["metadata", "components"]},
            ]},
        ]},
    ]}
    assert compile_advanced_search_node(tree, "records") == {"and": [
        {"field": "date_originated", "operator": "between", "value": ["2026-01-01T00:00:00Z", "2026-12-31T23:59:59Z"]},
        {"or": [
            {"field": "title", "operator": "contains_ci", "value": "budget"},
            {"not": {"full_text": {"query": "draft", "sources": ["metadata", "components"]}}},
        ]},
    ]}
    assert advanced_search_leaf_count(tree) == 3
    assert advanced_search_depth(tree) == 4
    assert not advanced_search_has_positive_full_text(tree)
    tree["children"].append({"type": "condition", "kind": "full_text", "query": "approved"})
    assert advanced_search_has_positive_full_text(tree)


def test_builder_rejects_incomplete_nodes_and_filters_operators_by_type():
    with pytest.raises(ValueError, match="full-text"):
        compile_advanced_search_node({"type": "condition", "kind": "full_text", "query": ""}, "records")
    with pytest.raises(ValueError, match="Boolean group"):
        compile_advanced_search_node({"type": "group", "operator": "and", "children": []}, "records")
    assert "contains_ci" in advanced_search_operators("text", False)
    assert "contains_ci" not in advanced_search_operators("datetime", False)
    assert "is_null" in advanced_search_operators("text", True)


def test_canonical_saved_expression_round_trips_into_builder_tree():
    expression = {"and": [
        {"field": "title", "operator": "contains_ci", "value": "budget"},
        {"not": {"full_text": {"query": "draft", "sources": ["metadata"]}}},
    ]}
    tree = advanced_search_node_from_expression(expression)
    assert compile_advanced_search_node(tree, "records") == expression


def test_component_metadata_fields_use_the_existing_leaf_shape_and_are_grouped():
    tree = {"type": "group", "operator": "and", "children": [
        {"type": "condition", "kind": "structured", "field": "component.file_name", "operator": "starts_with_ci", "value": "A"},
        {"type": "condition", "kind": "structured", "field": "component.size_in_bytes", "operator": "lt", "value": 100},
    ]}
    assert compile_advanced_search_node(tree, "records") == {"and": [
        {"field": "component.file_name", "operator": "starts_with_ci", "value": "A"},
        {"field": "component.size_in_bytes", "operator": "lt", "value": 100},
    ]}
    options = advanced_search_field_options("records")
    assert options["title"].replace("\u2068", "").replace("\u2069", "") == "Record — Title"
    assert options["component.file_name"].replace("\u2068", "").replace("\u2069", "") == "Digital component — File name"


def test_component_metadata_fields_are_not_available_for_aggregations():
    with pytest.raises(ValueError, match="Choose a field"):
        compile_advanced_search_node({
            "type": "condition", "kind": "structured",
            "field": "component.file_name", "operator": "eq", "value": "a.pdf",
        }, "aggregations")


def test_typed_controls_use_valid_empty_values_before_user_selection():
    assert advanced_search_empty_value("security_level_id", "eq", "integer") is None
    assert advanced_search_empty_value("component.size_in_bytes", "gt", "integer") is None
    assert advanced_search_empty_value("is_vital", "eq", "boolean") is None
    assert advanced_search_empty_value("description", "contains_ci", "text") == ""
    assert advanced_search_empty_value("component.size_in_bytes", "between", "integer") == []


def test_component_guidance_is_contextual_to_component_conditions():
    assert not advanced_search_has_component_field({
        "type": "condition", "kind": "structured", "field": "title",
    })
    assert advanced_search_has_component_field({
        "type": "group", "operator": "and", "children": [
            {"type": "condition", "kind": "structured", "field": "title"},
            {"type": "condition", "kind": "structured", "field": "component.file_name"},
        ],
    })


def test_advanced_search_restores_the_workspace_across_result_drill_down():
    assert 'restored_workspace = advanced_search_state.get("advanced_search_workspace")' in APP_SOURCE
    assert 'workspace["last_result"] = copy.deepcopy(result)' in APP_SOURCE
    assert 'advanced_search_state["advanced_search_workspace"] = copy.deepcopy(workspace)' in APP_SOURCE
    assert APP_SOURCE.count('state.pop("discard_navigation_guard", None)') + APP_SOURCE.count("discard_navigation_guard()") >= 4
    assert 'render_results(workspace["last_result"])' in APP_SOURCE
    assert 'workspace["return_anchor"] = f"compact-result-records-{int(identifier)}"' in APP_SOURCE
    assert 'workspace["return_anchor"] = f"compact-result-aggregations-{int(identifier)}"' in APP_SOURCE
    assert 'restore_compact_result_anchor(workspace.pop("return_anchor", None))' in APP_SOURCE
    assert 'set_advanced_result_expansion(identifier, expanded)' in APP_SOURCE


def test_search_builder_precedes_secondary_saved_search_actions():
    advanced_search = APP_SOURCE[APP_SOURCE.index("async def select_advanced_search"):]
    assert advanced_search.index('ui.label("Criteria")') < advanced_search.index('ui.button("Save search"')
    assert advanced_search.index('ui.button("Open saved search"') < advanced_search.index('results_host = ui.column()')
    assert 'ui.input("Search name")' not in advanced_search[:advanced_search.index("async def save_search")]
    assert 'advanced-search-workspace-layout' in advanced_search
    assert 'advanced-search-saved-panel' in advanced_search
    assert 'This query has not been saved.' in advanced_search


def test_saved_search_browser_warns_only_when_a_replacement_is_selected():
    advanced_search = APP_SOURCE[APP_SOURCE.index("async def open_saved_search_dialog"):]
    before_selector = advanced_search[:advanced_search.index("async def select_saved_search")]
    selector = advanced_search[
        advanced_search.index("async def select_saved_search"):
        advanced_search.index("async def load_saved_page")
    ]
    assert "confirm_discard_changes" not in before_selector
    assert 'confirm_discard_changes("open another saved search")' in selector


def test_save_as_is_available_only_for_an_opened_saved_search():
    assert 'save_as_button.set_visibility(has_save and saved is not None)' in APP_SOURCE


def test_updating_an_open_saved_search_is_direct_and_reason_free():
    save_search = APP_SOURCE[
        APP_SOURCE.index("async def save_search"):
        APP_SOURCE.index("async def open_saved_search_dialog")
    ]
    direct_update = save_search[
        save_search.index("if not creating and not edit_details:"):
        save_search.index("can_manage_audience")
    ]
    assert "await api.update_saved_search(" in direct_update
    assert "reason_control" not in save_search
    assert "a_reason_is_required_when_updating" not in save_search


def test_saved_search_metadata_has_an_explicit_edit_details_action():
    advanced_search = APP_SOURCE[APP_SOURCE.index("async def select_advanced_search"):]
    assert 'edit_details_button = ui.button(' in advanced_search
    assert '"Edit metadata"' in advanced_search
    assert 'icon="edit"' in advanced_search
    assert ').props("outline no-caps")' in advanced_search
    assert 'save_search(save_as=False, edit_details=True)' in advanced_search
    assert 'if not creating and not edit_details:' in advanced_search
    assert 'edit_details_button.set_visibility(' in advanced_search


def test_saved_search_category_is_committed_and_can_be_updated_reliably():
    assert 'autocomplete=list(workspace.get("category_suggestions") or [])' in APP_SOURCE
    assert 'new-value-mode=add-unique' not in APP_SOURCE
    assert 'save_button.text = "Update saved search" if saved is not None else "Save search"' in APP_SOURCE
    assert 'f"Category: {saved.get(\'category\') or \'Uncategorized\'}"' in APP_SOURCE
    assert '"category": str(workspace.get("search_category") or "").strip() or None' in APP_SOURCE
    assert 'workspace["search_category"] = str(category_control.value or "").strip() or None' in APP_SOURCE
    assert 'workspace["search_category"] = search_category.value' not in APP_SOURCE
    assert 'search_category = ui.select([], value=workspace["search_category"])' not in APP_SOURCE
    assert 'search_category = ui.input(value=str(workspace.get("search_category") or ""))' in APP_SOURCE


def test_restored_advanced_search_selectors_reject_stale_values_before_rendering():
    assert 'if workspace.get("sort_direction") not in {"asc", "desc"}:' in APP_SOURCE
    assert 'if workspace.get("limit") not in {25, 50, 100}:' in APP_SOURCE
    assert 'load_selected_roles(selected_role_ids)' in APP_SOURCE
    assert 'load_selected_units(selected_unit_ids)' in APP_SOURCE
    assert 'selected_loader(int(value))' in SELECTOR_SOURCE
    assert 'if not active() or getattr(control, "_deleted", False):' in SELECTOR_SOURCE


def test_restored_relationship_values_are_resolved_to_localized_labels():
    assert 'async def resolve_selected_options()' in SELECTOR_SOURCE
    assert 'else api.get(resource, int(value))) for value in selected_values' in SELECTOR_SOURCE
    assert 'include_level_number=resource == "security-levels"' in SELECTOR_SOURCE
    assert 'level_label=security_level_label' in SELECTOR_SOURCE
    assert 'selected_label = str(node.get("_value_label") or "…")' in APP_SOURCE
    assert '({int(selected_value): selected_label} if selected_value is not None else {})' in APP_SOURCE
    assert '"_value_label", options[int(condition["value"])]' in APP_SOURCE
    assert 'dict(control.options or {}).get(event.value, "")' in APP_SOURCE
    assert '({int(selected_value): str(selected_value)} if selected_value is not None else {})' not in APP_SOURCE

    assert compile_advanced_search_node({
        "type": "condition", "kind": "structured",
        "field": "security_level_id", "operator": "eq", "value": 1,
        "_value_label": "G · عام · المستوى 1",
    }, "records") == {
        "field": "security_level_id", "operator": "eq", "value": 1,
    }


def test_open_saved_search_uses_the_approved_search_first_layout():
    dialog = APP_SOURCE[APP_SOURCE.index("async def open_saved_search_dialog"):]
    assert 'ui.input("Search saved searches")' in dialog
    assert 'ui.button("Filters", icon="tune")' in dialog
    assert 'with ui.tabs(value="all")' in dialog
    assert 'ui.tab("owned", label="Mine")' in dialog
    assert 'ui.tab("shared_with_me", label="Shared with me")' in dialog
    assert 'advanced_filters.set_visibility(False)' in dialog
    assert 'for item in page["items"]:' in dialog
    assert 'for category_name, items in categories.items()' not in dialog


def test_relevance_sort_refreshes_when_full_text_becomes_valid():
    assert 'node.__setitem__("query", event.value or ""),' in APP_SOURCE
    query_handler = APP_SOURCE[APP_SOURCE.index('node.__setitem__("query", event.value or ""),'):]
    assert 'update_search_enabled(), refresh_sort_options(), persist_workspace(),' in query_handler[:300]
    sources_handler = APP_SOURCE[APP_SOURCE.index('node.__setitem__("sources", event.value or []),'):]
    assert 'update_search_enabled(), refresh_sort_options(), persist_workspace(),' in sources_handler[:300]


def test_saved_search_dialog_never_uses_system_inventory():
    advanced_search = APP_SOURCE[APP_SOURCE.index("async def select_advanced_search"):]
    dialog = advanced_search[advanced_search.index("async def open_saved_search_dialog"):]
    assert "administrator = False" in dialog
    assert 'administrative_all = administrator and scope == "all"' in dialog
    assert 'api.saved_search_administration(**params) if administrative_all' in dialog
    assert 'ui.button("Administration"' not in advanced_search
    assert 'Saved-search administration' not in dialog


def test_advanced_search_uses_clearable_catalogues_and_classification_aggregation_browser():
    assert '"medium": {"digital": "advanced_search.value.digital", "physical": "advanced_search.value.physical", "mixed": "advanced_search.value.mixed"}' in APP_SOURCE
    assert '"component.content_status": {' in APP_SOURCE
    assert 'and advanced_search_has_component_field(workspace["root"])' in APP_SOURCE
    assert 'Browse classification and aggregation hierarchy' in APP_SOURCE
    assert 'f"classification-schemes/{scheme_id}/roots"' in APP_SOURCE
    assert '"advanced-relationship-tree-row w-full rounded-lg py-1 pe-2 hover:bg-blue-50"' in APP_SOURCE
    assert '"advanced-relationship-tree-children w-auto gap-0"' in APP_SOURCE
    assert '.advanced-relationship-tree-expander { grid-area: expander; }' in APP_SOURCE
    assert 'html[dir="rtl"] .advanced-relationship-tree-row {' in APP_SOURCE
    assert 'icon=tree_expander_icon(expanded)' in APP_SOURCE
    assert ').props("outlined dense clearable")' in APP_SOURCE
    assert 'if selected_value not in controlled_options:' in APP_SOURCE
    assert "one file you are allowed to access must meet every file condition" in APP_SOURCE
    assert 'style_status_chip_select(value_control)' in APP_SOURCE
    assert '<q-chip outline color="primary" icon="task_alt"' in APP_SOURCE


def test_record_component_attributions_supply_matching_components_and_capabilities():
    assert "Preview digital component" in APP_SOURCE
    assert 'for component in search_meta.get("matching_components", [])' in APP_SOURCE
    assert 'workspace["record_capabilities"] = {' in APP_SOURCE


def test_advanced_search_builder_and_results_use_compact_aligned_layouts():
    assert 'advanced-search-condition w-full p-2' in APP_SOURCE
    assert 'advanced-search-group w-full p-2' in APP_SOURCE
    assert 'advanced-search-condition-actions items-center gap-0 self-end' in APP_SOURCE
    assert 'compact-result-list w-full gap-0' in APP_SOURCE
    assert 'render_compact_resource_result(' in APP_SOURCE
    assert '.compact-result-row {' in APP_SOURCE
    assert 'grid-template-areas: "identity actions";' in APP_SOURCE
    assert 'with ui.element("div").classes("compact-result-identity"):' in COMPACT_SOURCE
    rtl_result_layout = APP_SOURCE.split('html[dir="rtl"] .compact-result-row {', 1)[1].split('}', 1)[0]
    assert 'grid-template-areas: "actions identity";' in rtl_result_layout
    rtl_identity_layout = APP_SOURCE.split('html[dir="rtl"] .compact-result-identity {', 1)[1].split('}', 1)[0]
    assert 'grid-template-areas: "title type";' in rtl_identity_layout
    assert 'justify-content: end;' in rtl_identity_layout
    assert 'compact-result-primary w-full items-center no-wrap' in COMPACT_SOURCE
    rtl_result_title_row = APP_SOURCE.rsplit('html[dir="rtl"] .compact-result-primary,', 1)[1].split('}', 1)[0]
    assert 'justify-content: flex-start !important;' in rtl_result_title_row
    assert 'width: auto !important;' in rtl_result_title_row
    assert 'justify-self: start !important;' in rtl_result_title_row
    assert "compact-result-parent" not in APP_SOURCE
    assert 'html[dir="rtl"] .compact-result-indicators { order: -1; }' in APP_SOURCE
    rtl_result_actions = APP_SOURCE.split('html[dir="rtl"] .compact-result-actions {', 1)[1].split('}', 1)[0]
    assert 'flex-direction: row !important;' in rtl_result_actions
    assert '.compact-result-type {' in APP_SOURCE
    assert '.compact-result-actions { grid-area: actions; flex-wrap: nowrap; gap: 0; }' in APP_SOURCE
    assert 'ui.button(icon=tree_expander_icon(False))' in COMPACT_SOURCE


def test_advanced_search_builder_mirrors_its_structure_in_rtl():
    for class_name in (
        "advanced-search-target-row",
        "advanced-search-sort-row",
        "advanced-search-submit-row",
        "advanced-search-group-toolbar",
        "advanced-search-condition-row",
    ):
        assert class_name in APP_SOURCE
    assert '[dir="rtl"] .advanced-search-condition-row' in APP_SOURCE
    assert 'flex-direction: row-reverse !important' in APP_SOURCE
    assert 'border-right-width: 4px !important' in APP_SOURCE
    assert 'advanced-search-technical-value' in APP_SOURCE
    assert 'advanced-search-auto-value' in APP_SOURCE


def test_each_advanced_search_preview_is_attributed_to_its_component():
    result_renderer = APP_SOURCE[
        APP_SOURCE.index("def render_results(result:"):
        APP_SOURCE.index("async def open_advanced_record")
    ]
    assert 'components=matching_components if uses_full_text else None' in result_renderer
    assert 'component_total=component_count' in result_renderer
    assert 'record_capabilities.get("list_components")' in result_renderer
    assert 'record_capabilities.get("has_previewable_component")' in result_renderer


def test_advanced_results_include_medium_and_component_indicators_without_parent_link():
    result_renderer = APP_SOURCE[
        APP_SOURCE.index("def render_results(result:"):
        APP_SOURCE.index("async def open_advanced_record")
    ]
    assert "show_medium=True" in result_renderer
    assert "parent_aggregation=" not in result_renderer
    assert "open_advanced_parent" not in result_renderer
    assert 'workspace["aggregation_contexts"]' not in APP_SOURCE
    assert "components_are_matches=uses_full_text" in result_renderer
    assert 'metadata_matched=bool(search_meta.get("metadata_matched"))' in result_renderer
    assert "content_matched=bool(matching_components)" in result_renderer


def test_global_and_advanced_search_open_actions_are_icon_only():
    assert 'ui.button("Open record", icon="open_in_new"' not in APP_SOURCE
    assert 'ui.button("Open aggregation", icon="open_in_new"' not in APP_SOURCE


def test_classification_browse_selectors_sort_each_level_by_code():
    code_order = '''rows.sort(key=lambda item: (
                    str(item.get("code") or "").casefold(), int(item.get("id") or 0),
                ))'''
    assert ' '.join(CLASSIFICATION_SOURCE.split()).count(' '.join(code_order.split())) >= 2


def test_classification_browse_selectors_mirror_navigation_icons_in_rtl():
    assert CLASSIFICATION_SOURCE.count(
        'ui.icon("check_circle" if classification["is_terminal"] else tree_expander_icon(False)'
    ) == 1
    assert CLASSIFICATION_SOURCE.count(
        'ui.icon("check_circle" if item["is_terminal"] else tree_expander_icon(False)'
    ) == 1
    assert CLASSIFICATION_SOURCE.count(
        'icon="arrow_forward" if direction() == "rtl" else "arrow_back"'
    ) >= 2
    assert 'set_direction=lambda value: current_direction.__setitem__("value", value)' in APP_SOURCE
    direction_source=(Path(__file__).parents[1]/"account_localization.py").read_text()
    assert "normalized = normalize_direction(direction)" in direction_source
    assert "set_direction(normalized)" in direction_source
    assert "aria-label='Open {'record' if is_record else 'aggregation'}'" in COMPACT_SOURCE


@pytest.mark.parametrize('resource',['records','aggregations'])
def test_disposition_filter_available_only_for_governance_and_compiles_existing_statuses(resource):
    assert 'disposition_status' not in advanced_search_field_options(resource)
    assert 'disposition_status' in advanced_search_field_options(resource,can_manage_disposition=True)
    for code in (10,11,12):
        expression=compile_advanced_search_node({'type':'condition','kind':'structured','field':'disposition_status','operator':'eq','value':code},resource)
        assert expression=={'field':'disposition_status','operator':'eq','value':code}


def test_effective_retention_filters_round_trip_and_validate_typed_values():
    from frontend.webui.app import ADVANCED_SEARCH_CONTROLLED_VALUES
    from frontend.webui.advanced_search_model import ADVANCED_SEARCH_FIELDS
    prefix = 'effective_retention.'
    fields = {prefix+'current_period_years', prefix+'intermediate_period_years', prefix+'final_disposition'}
    assert fields <= advanced_search_field_options('aggregations').keys()
    assert not fields & advanced_search_field_options('records').keys()
    expression = {'and': [
        {'field': prefix+'current_period_years', 'operator': 'between', 'value': [0, 2]},
        {'field': prefix+'intermediate_period_years', 'operator': 'gte', 'value': 5},
        {'field': prefix+'final_disposition', 'operator': 'in', 'value': ['destruction', 'selective_preservation']},
    ]}
    assert compile_advanced_search_node(advanced_search_node_from_expression(expression), 'aggregations') == expression
    action_kind = ADVANCED_SEARCH_FIELDS['aggregations'][prefix+'final_disposition'][1]
    assert set(advanced_search_operators(action_kind, False)) == {'eq','ne','in','not_in'}
    assert len(ADVANCED_SEARCH_CONTROLLED_VALUES[prefix+'final_disposition']) == 4
    assert advanced_search_empty_value(prefix+'final_disposition','eq',action_kind) is None
    converted = advanced_search_node_from_expression({'field':prefix+'current_period_years','operator':'in','value':['0','5']})
    assert compile_advanced_search_node(converted,'aggregations')['value'] == [0,5]


@pytest.mark.parametrize('field,operator,value', [
    ('current_period_years','eq',-1), ('current_period_years','eq',1.5),
    ('current_period_years','eq',True), ('current_period_years','in',['1.5']),
    ('intermediate_period_years','between',[0,-1]),
    ('final_disposition','eq','invalid'), ('final_disposition','in',['destruction','invalid']),
    ('final_disposition','contains_ci','destruction'), ('final_disposition','gt','destruction'),
])
def test_effective_retention_builder_rejects_invalid_values_and_operators(field,operator,value):
    node=advanced_search_node_from_expression({'field':'effective_retention.'+field,'operator':operator,'value':value})
    with pytest.raises(ValueError):
        compile_advanced_search_node(node,'aggregations')
    with pytest.raises(ValueError):
        compile_advanced_search_node(node,'records')


@pytest.mark.parametrize("resource", ["records", "aggregations"])
def test_space_operators_are_limited_to_effective_locations(resource):
    from frontend.webui.advanced_search_model import ADVANCED_SEARCH_FIELDS

    for field, (_, kind, nullable) in ADVANCED_SEARCH_FIELDS[resource].items():
        operators = set(advanced_search_operators(kind, nullable))
        if field in {"effective_current_location", "effective_assigned_location"}:
            assert kind == "space"
            assert operators == {"eq", "ne", "within", "not_within", "in", "not_in", "is_null", "is_not_null"}
            for operator in operators:
                leaf = {"field": field, "operator": operator}
                if operator not in {"is_null", "is_not_null"}:
                    leaf["value"] = [7, 11] if operator in {"in", "not_in"} else 7
                node = advanced_search_node_from_expression(leaf)
                assert compile_advanced_search_node(node, resource) == leaf
        else:
            assert operators.isdisjoint({"within", "not_within"})
            if kind == "text":
                assert {"contains_ci", "starts_with_ci", "ends_with_ci"} <= operators


@pytest.mark.parametrize("operator,value", [
    ("eq", "A/RM1"), ("within", -2), ("not_within", False), ("in", [1, "RM10"]),
    ("not_in", list(range(1, 102))), ("contains_ci", "RM1"), ("eq", -2.0), ("eq", -3), ("eq", "Awaiting box placement"),
])
def test_assigned_space_condition_rejects_invalid_values(operator, value):
    node = advanced_search_node_from_expression({"field": "effective_assigned_location",
                                                  "operator": operator, "value": value})
    with pytest.raises(ValueError):
        compile_advanced_search_node(node, "aggregations")
