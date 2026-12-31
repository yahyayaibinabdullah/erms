"""Check SPM-05 proposal boundaries and the immediate contents of a terminal space."""

import asyncio
from itertools import permutations
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from frontend.webui.physical_bulk_form import Assignment, target
from frontend.webui.physical_bulk_picker import BULK, filter_field, picker_params, space_query, unavailable
from frontend.webui.physical_bulk_items import ItemPicker, Tab, discard, projected, read_page
from frontend.webui.physical_immediate_contents import grouped_rows, read_contents
from frontend.webui.physical_space_levels import LEVELS


def source():
    # Holdings has a compact header. It can omit the hierarchy and the short code.
    return dict(
        id=3, site_id=1, space_type="room", name="Room", full_address="S/A", localized={"name": "قاعة"}
    )


def unit(current, assigned, *, present=True, home=True):
    return dict(present=present, home=home, current={"box_id": current}, assigned={"box_id": assigned})


def test_render_only_visible_memberships_on_the_claimed_side():
    box = {"id": 2}
    same = unit(2, 2)
    away = unit(8, 2, present=False)
    visitor = unit(2, 8, home=False)
    separate = [unit(2, 8), unit(2, None), unit(None, None), unit(8, 8)]
    groups, others = grouped_rows([box], [same, *separate, away, visitor])
    assert groups == [(box, [same, away, visitor])]
    assert others == separate


def test_holdings_requests_are_bounded_and_independent_of_the_number_of_items():
    api = AsyncMock()
    totals = {"boxes": 1, "aggregations": 100}
    api.request.side_effect = [{"items": [], "totals": totals}, {"items": [{"id": 20}], "totals": totals}]
    assert asyncio.run(read_contents(api, 31, 3)) == ([], [{"id": 20}], totals)
    calls = api.request.call_args_list
    assert all(call.args == ("GET", "/api/v1/physical-spaces/nodes/31/holdings") for call in calls)
    assert [call.kwargs["params"] for call in calls] == [
        dict(view=kind, offset=15, limit=5, sort="code") for kind in ("boxes", "aggregations")
    ]


def test_browse_uses_child_pages_and_search_keeps_its_submitted_criteria():
    applied = {"q": "RM01", "kind": "room", "site_id": 1}
    assert picker_params(applied, {"id": 7}, 2) == dict(applied, limit=5, offset=10)
    assert picker_params({}, None, 0) == dict(limit=5, offset=0)
    assert picker_params(None, None, 1) == dict(browse=True, limit=6, offset=6)
    assert picker_params(None, {"id": 7, "child_type": "slot"}, 3) == dict(
        browse=True, parent_id=7, limit=12, offset=36
    )
    assert applied == {"q": "RM01", "kind": "room", "site_id": 1}


@pytest.mark.parametrize("mode", ("move", "home", "relocate"))
def test_no_implicit_destination_or_confirmation(mode):
    d = Assignment(source())
    assert d.source["name"] == "قاعة"
    d.mode, d.note, d.match = mode, "  note ", "both"
    assert not d.proposal()["branches"]
    d.destination = {"id": 9}
    proposal = d.proposal()
    assert proposal["mode"] == mode and not proposal["physical_confirmed"]
    assert proposal["match"] == "both" and proposal["subtree"]
    assert proposal["branches"] == [{"source_id": 3, "destination_id": 9}]
    assert proposal.get("reason") == (None if mode == "move" else "note")


def test_distinct_branch_and_per_item_mappings_do_not_infer_a_target():
    d = Assignment(source())
    d.branches = [({"id": 1}, {"id": 2})]
    assert not d.proposal()["mappings"]
    d.mappings["box", 11] = target(dict(kind="box", id=11, code="BX11"), dict(id=23, address="S/A/2"))
    p = d.proposal()
    assert p["mappings"] == [dict(kind="box", id=11, destination_id=23)]
    assert p["branches"] == [dict(source_id=1, destination_id=2)]
    d.scope = {"id": 7}
    assert d.proposal()["recommendation_scope"] == 7
    d.clear_targets()
    assert not any(d.proposal()[k] for k in ("mappings", "branches", "recommendation_scope"))


def test_explicit_selection_preserves_grouping_and_does_not_change_the_reviewed_body():
    d = Assignment(source())
    d.method = "items"
    d.selected = {("aggregation", 4): "A", ("box", 9): "B"}
    d.grouping = {4: 9}
    d.destination = {"id": 12}
    p = d.proposal()
    d.grouping.clear()
    assert p["grouping"] == {4: 9} and "source_id" not in p
    assert p["mappings"] == [dict(kind=k, id=i, destination_id=12) for k, i in d.selected]


def test_site_is_a_scope_and_never_a_space_search_by_itself():
    assert not space_query("  ", None, None, 1)
    assert space_query("  ", None, 2, 1) == dict(site_id=1, ceiling_id=2)
    assert space_query(" AB ", "room", 3, None) == dict(q="AB", kind="room", ceiling_id=3)


def test_site_filter_uses_the_known_code_only_for_the_selected_site(bilingual_client):
    client, _ = bilingual_client
    browser = SimpleNamespace(api=AsyncMock(), bind_selector=Mock())
    with client:
        field = filter_field(browser, "site", 7, "ST-A")
    loaders = browser.bind_selector.call_args.kwargs
    assert field.options == {7: "ST-A"}
    assert asyncio.run(loaders["selected_loader"](7)) == {"id": 7, "code": "ST-A"}
    browser.api.request.assert_not_called()

    other = {"id": 8, "code": "ST-B"}
    browser.api.request.return_value = {"items": [other]}
    assert asyncio.run(loaders["selected_loader"](8)) == other
    browser.api.request.assert_awaited_once_with(
        "GET", BULK + "/filters", params=dict(kind="site", selected_id=8)
    )
    assert asyncio.run(loaders["page_loader"]("ST-B")) == {"items": [other]}
    browser.api.request.assert_awaited_with("GET", BULK + "/filters", params=dict(kind="site", q="ST-B"))

    with client:
        filter_field(browser, "site", 8, "")
    resolve = browser.bind_selector.call_args.kwargs["selected_loader"]
    assert asyncio.run(resolve(8)) == other
    browser.api.request.assert_awaited_with("GET", BULK + "/filters", params=dict(kind="site", selected_id=8))


def test_browse_keeps_full_slots_as_sources_and_blocks_loose_items_in_slots():
    slot = dict(is_terminal=True, available=0, active=True, space_type="slot", box_usage="required")
    assert unavailable(slot, False) and not unavailable(slot, True)
    slot.update(available=1)
    assert unavailable(slot, False, loose=True) and not unavailable(slot, False, boxed=True)
    assert unavailable(dict(slot, active=False), False)
    assert unavailable(dict(slot, space_type="shelf", box_usage="not_used"), False, boxed=True)


@pytest.mark.parametrize("kind", ["aggregation", "box"])
def test_empty_unit_search_never_calls_the_api_and_paging_uses_submitted_values(kind):
    api = AsyncMock()
    tab = Tab(3, "A", text=" ")
    assert not tab.submit()
    assert asyncio.run(read_page(api, kind, tab, 0)) is None
    api.request.assert_not_called()
    tab.text = " test "
    assert tab.submit()
    tab.text, tab.site = "new query", None
    asyncio.run(read_page(api, kind, tab, 2))
    assert api.request.call_args.kwargs["params"] == dict(kind=kind, site_id=3, q="test", limit=5, offset=10)
    assert tab.submit() and tab.page == 0 and tab.applied == {"q": "new query"}


def test_show_schemes_before_roots_children_and_aggregations():
    api = AsyncMock()
    api.browse_schemes.return_value = list(range(5))
    tab = Tab(7, "AB", mode="browse")
    page = asyncio.run(read_page(api, "aggregation", tab, 1))
    assert page == dict(nodes="scheme", items=list(range(4)), has_more=True)
    api.browse_schemes.assert_awaited_once_with(limit=5, offset=4)
    api.request.assert_not_called()
    api.browse_page.return_value = {"items": [], "next_cursor": "next"}
    tab.branch.append(dict(type="scheme", id=13))
    asyncio.run(read_page(api, "aggregation", tab, 0))
    api.browse_page.assert_awaited_once_with("classification-schemes/13/roots", cursor=None, limit=6)
    tab.branch.append(dict(type="classification", id=25))
    tab.cursors.append("next")
    asyncio.run(read_page(api, "aggregation", tab, 1))
    api.browse_page.assert_awaited_with("classifications/25/children", cursor="next", limit=6)
    api.request.assert_not_called()
    for node, field in (("leaf", "classification_id"), ("parent", "parent_id")):
        tab.branch.append(dict(type=node, id=38))
        asyncio.run(read_page(api, "aggregation", tab, 0))
        assert api.request.call_args.kwargs["params"] == {
            "kind": "aggregation",
            "limit": 5,
            "site_id": 7,
            field: 38,
            "offset": 0,
        }


def test_selecting_does_not_pack_or_apply_a_move():
    draft = Assignment(source())
    draft.destination = {"id": 9}
    form = SimpleNamespace(draft=draft, main=Mock(), site=1, site_code="S")
    picker = ItemPicker(form)
    box = {"code": "BX", "id": 5, "used": 1}
    picker.chosen["box", 5] = box
    picker.chosen["aggregation", 2] = dict(unit(5, None), code="A")
    picker.chosen["aggregation", 3] = dict(unit(None, None), code="B")
    assert not picker.links and draft.destination == {"id": 9} and draft.method == "source"
    picker.links.update({2: 5, 3: 5})
    assert projected(box, picker.chosen, picker.links) == 2
    picker.accept()
    assert draft.method == "items" and draft.destination is None
    assert draft.group()["grouping"] == {2: 5, 3: 5}
    edit = ItemPicker(form)
    discard(edit.chosen, edit.links, ("aggregation", 2))
    assert edit.links == {3: 5}
    discard(edit.chosen, edit.links, ("box", 5))
    assert not edit.links and len(draft.grouping) == 2

def test_missing_settings_do_not_stop_collection_navigation():
    from frontend.webui.personal_resource_views import build_personal_resource_views

    views = build_personal_resource_views(
        Mock(), Mock(), get_configuration=lambda: None, render_table=Mock(),
        open_aggregation=Mock(), show_record_details=Mock(), toggle_favourite=Mock(),
        error_message=Mock(), format_timestamp=Mock(), personal_dialog_list_height=Mock(),
    )
    views.render_entity_favourites_section(SimpleNamespace(key="records"))
    views.render_resource_personal_sections(SimpleNamespace(key="aggregations"))


def test_timeout_feedback_preserves_other_errors(bilingual_client):
    from frontend.webui.api_client import ApiError
    from frontend.webui.physical_bulk_picker import selector_error
    from frontend.webui.physical_space_messages import space_text

    browser = SimpleNamespace(error_text=Mock(return_value="unavailable"))
    assert selector_error(browser, ApiError(504, "selector_timeout")) == space_text("bulk_timeout")
    assert selector_error(browser, ApiError(503, "unavailable")) == "unavailable"



@pytest.mark.parametrize("level", LEVELS[:-1])
def test_area_requires_a_method_and_never_becomes_a_terminal_mapping(level):
    d = Assignment(dict(source(), space_type=level))
    d.set_destination(dict(id=9, space_type=level, is_terminal=False))
    assert d.can_preserve and not d.strategy and "placement" not in d.proposal()
    for strategy in ("relative", "available"):
        d.strategy = strategy
        data = d.proposal()
        assert data["placement"] == dict(strategy=strategy, destination_id=9)
        assert not data["branches"] and not data["mappings"] and not data["recommendation_scope"]
    d.set_destination(dict(id=7, space_type="slot", is_terminal=True))
    assert "placement" not in d.proposal() and not d.strategy
    assert d.proposal()["branches"] == [dict(source_id=3, destination_id=7)]
    d.clear_targets()
    assert not d.area and not d.can_preserve


@pytest.mark.parametrize("origin,target_level", permutations(LEVELS[:-1], 2))
def test_cross_level_area_only_uses_available_positions(origin, target_level):
    d = Assignment(dict(source(), space_type=origin, levels=LEVELS))
    d.set_destination(dict(id=4, space_type=target_level, is_terminal=False))
    proposal = d.proposal()
    assert not d.can_preserve
    assert proposal["placement"] == dict(strategy="available", destination_id=4)
    assert not proposal["mappings"] and not proposal["branches"]


@pytest.mark.parametrize("origin,target_level", [("row", "shelf"), ("shelf", "shelf"), ("slot", "slot")])
def test_lowest_configured_level_uses_an_exact_destination(origin, target_level):
    levels = LEVELS[:LEVELS.index(target_level) + 1]
    d = Assignment(dict(source(), space_type=origin, levels=levels))
    d.set_destination(dict(id=4, space_type=target_level, is_terminal=True))
    assert not d.area and not d.can_preserve
    assert "placement" not in d.proposal()
    assert d.proposal()["branches"] == [dict(source_id=3, destination_id=4)]


def test_available_positions_without_a_matching_origin():
    d = Assignment(source())
    d.method = "items"
    d.selected = {("box", 7): "BX7"}
    d.set_destination(dict(id=9, space_type="room", is_terminal=False))
    assert not d.can_preserve and d.proposal()["placement"] == dict(strategy="available", destination_id=9)
    assert d.proposal()["items"] == [dict(kind="box", id=7)]

def test_reopen_one_branch_preserves_exact_slots_and_review_scope():
    from frontend.webui.physical_moves import restore
    from frontend.webui.physical_bulk_destinations import Destinations

    draft = Assignment(source())
    branch = dict(source_id=3, destination_id=10)
    mappings = [dict(kind="box",id=i,destination_id=i+10) for i in range(1, 21)]
    proposal = dict(draft.proposal(), branches=[branch], mappings=mappings, mapped_only=True,
                    grouping={}, recommendation_scope=None)
    destinations = [dict(id=i+10,space_type="slot",address=f"S/B/SL{i:02}") for i in range(1,21)]
    room = dict(id=10,space_type="room",terminal="slot",address="S/B")
    form = SimpleNamespace(draft=draft,main=Mock())
    asyncio.run(restore(form,dict(proposal=proposal,edit_spaces=[draft.source,room,*destinations])))
    assert draft.destination is None
    assert draft.proposal()["mappings"] == mappings
    assert draft.proposal()["branches"] == [branch] and draft.proposal()["mapped_only"]
    rows = [dict(m,branch=[draft.source]) for m in mappings]
    plan = Destinations(form,rows)
    assert all(plan.constraint(row) == room for row in rows)
    plan.edits.pop(("box", 17))
    assert len(draft.mappings) == 20
    draft.clear_targets()
    assert not draft.mapped_only and not draft.mappings and not draft.branches


def test_edit_range_as_manual_only_after_an_address_changes():
    from frontend.webui.physical_bulk_destinations import Destinations, ordered_span

    draft = Assignment(source())
    form = SimpleNamespace(draft=draft,main=Mock())
    draft.scope = dict(id=10,address="S/B")
    rows = [dict(kind="box",id=i,code=f"BX{i:06}",destination_id=10+i,
                 address=f"S/B/SH01/SL{i:02}") for i in range(1, 6)]
    assert ordered_span(dict(mappings=rows, ordered=[11,12,13,14,15]))=="S/B/SH01/SL01 – SL05"
    draft.mappings = {("box",r["id"]):r for r in rows}
    Destinations(form,rows).save()
    assert draft.proposal()["recommendation_scope"]==10
    plan = Destinations(form,rows)
    plan.edits["box",5] = dict(rows[-1],destination_id=22,address="S/B/SH02/SL02")
    plan.save()
    assert draft.proposal()["recommendation_scope"] is None
    assert draft.proposal()["mappings"][-1]["destination_id"]==22


def test_default_range_area_can_be_used_after_an_explicit_switch_to_available():
    from frontend.webui.physical_bulk_form import BulkAssignment

    form = BulkAssignment(SimpleNamespace(pages={}), dict(source(), levels=["site","room","slot"]), 1)
    assert form.site_area["name"] == "S" and form.site_area["terminal"]=="slot"
    form.draft.set_destination(form.site_area)
    assert form.draft.proposal()["placement"] == dict(strategy="available", destination_id=1)
    one_level = dict(source(),space_type="site",id=1,levels=["site"],full_address="S")
    assert BulkAssignment(SimpleNamespace(pages={}), one_level, 1).site_area["is_terminal"]
