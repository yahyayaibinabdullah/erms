"""Check the space editors, location choices, and access to branches."""
import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.i18n_catalogue import render_message, set_active_messages
from frontend.webui.physical_location_controls import MetadataLocations, movement_fields
from frontend.webui.physical_space_browser import SpaceBrowser
from frontend.webui.physical_space_dialogs import LEVELS, hierarchy_editor, space_editor, space_wizard
from frontend.webui.physical_space_messages import space_text


pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.asyncio


async def test_aggregation_sheet_uses_the_printed_identifier_without_location(user, monkeypatch):
    from frontend.webui.locale_services import set_locale_context
    from frontend.webui.physical_scan_workbench import print_dialog

    label = dict(kind="aggregation", code="SA-1111/2026/1", name="Mutable title",
                 address="Awaiting box placement", home="AW/SH01", box_code="BX000002",
                 qr="qr.svg", bars="bars.svg", payload="W1-A-1234")

    @ui.page("/aggregation-label")
    def page():
        set_locale_context("en", "Asia/Dubai")
        ui.button("Open label", on_click=lambda: print_dialog(label))

    await user.open("/aggregation-label")
    user.find(kind=ui.button, content="Open label").click()
    await user.should_see(label["code"])
    for field in ("name", "address", "home", "box_code"):
        await user.should_not_see(label[field])
    user.find(kind=ui.button, content=space_text("scan_sheet", size="A4")).click()
    await user.should_see(space_text("scan_single"))
    frame, = [e for e in user.client.elements.values() if e.props.get("data-label-sheet")]
    sheet = frame.props["srcdoc"]
    assert sheet.count(label["code"]) == sheet.count(label["payload"]) == 4
    assert sheet.count("qr.svg") == sheet.count("bars.svg") == 4
    assert all(label[key] not in sheet for key in ("name", "address", "home", "box_code"))
    user.find(kind=ui.button, content=space_text("scan_single")).click()
    await user.should_see(label["code"])
    done = asyncio.Event()
    printed = AsyncMock(side_effect=lambda _: done.set())
    monkeypatch.setattr(ui, "run_javascript", printed)
    user.find(kind=ui.button, content=space_text("scan_print")).click()
    await asyncio.wait_for(done.wait(), timeout=2)
    assert json.JSONDecoder().raw_decode(printed.await_args.args[0].split("f.srcdoc=", 1)[1])[0] == sheet


async def test_child_selector_paging_cancel_confirm_review_and_change_destination(user, monkeypatch):
    from frontend.webui.aggregation_movement_dialog import open_movement_dialog

    item = dict(id=12, version=3, current_space_id=4, current_location="CA/SH04", effective_current_location="CA/SH04")
    origin = dict(id=4, name="Shelf 4", space_type="shelf", address="CA/SH04")
    rows = [dict(id=i, version=i+1, code=f"A/{i}", title=f"Folder {i}") for i in range(1, 6)]
    targets = iter([9, 11])
    pages = []
    api = AsyncMock()

    async def choose(api, label, context, item, parent, apply, *args, **kwargs):
        key = next(targets)
        apply(key, f"CA/SH{key:02}", node=dict(name=f"Shelf {key}", space_type="shelf"))

    def reply(method, path, **kwargs):
        if path.endswith("accompanying-options"):
            params = kwargs["params"]
            start = params["offset"]
            pages.append(start)
            assert params["limit"] == 4
            return dict(origin=origin, items=rows[start:start+4], has_more=len(rows) > start+4, total=len(rows))
        assert path.endswith("location-preview")
        selected = kwargs["json"]["accompanying"]
        if kwargs["json"]["current_space_id"] == 11:
            assert selected == [{"id": 1, "version": 2}]
            rows.clear()
            raise ApiError(412, "Child changed")
        assert selected == [{"id":1,"version":2}, {"id":5,"version":6}]
        return dict(current_address="CA/SH09", assigned_address=None, affected_descendant_count=3,
                    affected_descendants=[dict(entity_type="aggregation", entity_id=1, title="Folder 1", number="A/1"),
                                          dict(entity_type="record", entity_id=1, title="Receipt", number="R/1"),
                                          dict(entity_type="aggregation", entity_id=5, title="Folder 5", number="A/5")],
                    review_token="reviewed")

    monkeypatch.setattr("frontend.webui.aggregation_location_picker.choose_placement", choose)
    api.request.side_effect = reply

    @ui.page("/children")
    def page():
        ui.button("Open movement", on_click=lambda: open_movement_dialog(api, item, str, AsyncMock()))

    def click(prop, key):
        with user:
            target = next(e for e in user.client.elements.values() if e.props.get(prop) == key)
            target.mark("test-target")
        user.find(marker="test-target").click()
        target.mark()

    def toggle(key):
        with user:
            check = next(e for e in user.find(ui.checkbox).elements if e.props["aria-label"].endswith(f"A/{key}"))
            check.set_value(not check.value)

    def finish_picker(text):
        with user:
            picker = next(e for e in user.find(ui.card).elements if e.props.get("data-child-selector"))
            picker.parent_slot.parent.mark("child-dialog")
            button = next(e for e in picker.descendants() if isinstance(e, ui.button) and e.text == text)
            button.mark("finish-selection")
        user.find(marker="finish-selection").click()
        # The test client does not send the browser hide event.
        user.find(marker="child-dialog").trigger("hide")

    await user.open("/children")
    user.find(kind=ui.button, content="Open movement").click()
    await user.should_see(space_text("review_move"))
    await user.should_not_see(space_text("accompanying"))
    click("data-location-picker", "current-space")
    await user.should_see(space_text("move_children_count", count=5))
    click("data-select-children", True)
    await user.should_see("Folder 1")
    toggle(1)
    user.find(kind=ui.button, content=space_text("next")).click()
    await user.should_see("Folder 5")
    toggle(5)
    finish_picker(space_text("move_children_confirm"))
    await user.should_see(space_text("move_children_summary", count=2, total=5))
    click("data-select-children", True)
    await user.should_see("Folder 1")
    toggle(1)
    finish_picker(render_message("common.action.cancel"))
    await user.should_not_see("Folder 1")
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see("Receipt")
    await user.should_see("Folder 5")
    assert pages == [0, 4]
    user.find(kind=ui.button, content=space_text("loc_back")).click()
    await user.should_see(space_text("move_children_summary", count=2, total=5))
    click("data-location-picker", "current-space")
    await user.should_see(space_text("move_children_count", count=5))
    assert pages == [0, 4, 0]
    click("data-select-children", True)
    await user.should_see("Folder 1")
    toggle(1)
    finish_picker(space_text("move_children_confirm"))
    await user.should_see(space_text("move_children_summary", count=1, total=5))
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see("Child changed")
    await user.should_not_see(space_text("accompanying"))
    assert pages == [0, 4, 0, 0]
    api.change_aggregation_location.assert_not_awaited()


def movement_language(language):
    from frontend.webui.locale_services import set_locale_context

    set_locale_context(language, "Asia/Dubai")
    if language == "ar":
        catalogue = Path(__file__).parents[2] / "i18n/messages.ar.generated.json"
        set_active_messages({r["message_key"]: r["translated_text"] for r in json.loads(catalogue.read_text())["items"]})


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_pack_list_across_pages_without_a_reason_and_start_fresh(user, language):
    from frontend.webui.physical_packing import PackingDialog

    box = dict(id=4, version=3, code="BX000004", box_limit=2, assigned_space_id=None,
               can_pack_current=True, full=False)
    rows = [dict(id=i, version=i+1, code=f"AG-{i}", title=f"Report {i}",
                 boxed=False, present=False, home=False) for i in range(1, 6)]
    members = dict(total=0, restricted=False, items=[], has_more=False)
    saves, pages = [], []
    pair = dict(mode="move", box_version=3, items=[dict(id=1, version=2), dict(id=5, version=6)])

    def reply(method, path, **kwargs):
        assert path.startswith("/api/v1/physical-spaces/boxes/4")
        if path.endswith("/packing-options"):
            start = kwargs["params"]["offset"]
            pages.append(start)
            return dict(items=rows[start:start+4], total=5, has_more=start == 0)
        if path.endswith("/packing-preview"):
            assert kwargs["json"] == pair
            return dict(used=0, box_limit=2, review_token="reviewed", affected_count=0)
        if path.endswith("/pack"):
            assert method == "POST" and kwargs["headers"]["Idempotency-Key"]
            saves.append(kwargs["json"])
            members.update(total=2, items=[dict(rows[i], present=True) for i in (0, 4)])
            return dict(count=2)
        if path.endswith("/members"):
            assert kwargs["params"] == dict(limit=4, offset=0, first=[1, 5])
            return members
        assert path.endswith("/4")
        return dict(box, box_limit=4)

    browser = Mock(api=AsyncMock(), current=lambda _: True)
    browser.api.request.side_effect = reply
    dialog = PackingDialog(browser, box, members, Mock(), 1)

    @ui.page("/batch")
    def page():
        movement_language(language)
        ui.button("Open", on_click=dialog.open)

    movement_language(language)
    await user.open("/batch")
    user.find(kind=ui.button, content="Open").click()
    await user.should_see("Report 1")
    with user:
        next(e for e in user.client.elements.values() if "data-pack-next" in e.props).mark("next")
        next(e for e in user.client.elements.values() if isinstance(e, ui.checkbox)).set_value(True)
    user.find(marker="next").click()
    await user.should_see("Report 5")
    user.find(kind=ui.checkbox).click()
    await user.should_see(space_text("pack_filled"))
    assert pages == [0, 4]
    user.find(kind=ui.button, content=space_text("pack_review")).click()
    await user.should_see(kind=ui.button, content=space_text("pack_save"))
    await user.should_not_see(kind=ui.textarea)
    assert dialog.primary.enabled and not saves
    user.find(kind=ui.button, content=space_text("pack_save")).click()
    await user.should_see(space_text("pack_done"))
    await user.should_see(space_text("pack_just"))
    assert saves == [dict(pair, review_token="reviewed")]
    user.find(kind=ui.button, content=space_text("pack_more")).click()
    await user.should_see(space_text("pack_select"))
    assert not dialog.chosen and not dialog.reason.value and not dialog.approved


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_one_packing_review_needs_no_reason(user, language):
    from frontend.webui.aggregation_movement_dialog import open_movement_dialog

    api, finished = AsyncMock(), asyncio.Event()
    pending = "Awaiting box placement"
    item = dict(id=41, version=2, current_box_id=2, current_box_code="BX000002",
                current_location=pending, effective_current_location=pending)
    origin = dict(id=None, box_id=2, name="BX000002", space_type="box", address=pending)
    boxes = [dict(id=i, code=f"BX{i:06d}", address=None, space_id=None, box_limit=4,
                  packed=packed, blocked_full=i == 3, restriction="no_capacity" if i == 3 else None)
             for i, packed in ((2, 1), (3, None), (4, 0))]
    preview = []

    def reply(method, path, **kwargs):
        if path.endswith("/box-registration-options"):
            return dict(items=[], has_more=False)
        if path.endswith("/box-options"):
            return dict(items=boxes, has_more=False)
        if path.endswith("/accompanying-options"):
            child = dict(id=42, version=7, title="Child file", code="A/2", current_address=pending,
                         current_box_code="BX000003")
            return dict(total=1, origin=origin, items=[child], has_more=False)
        assert method == "POST" and path.endswith("/location-preview")
        assert kwargs["json"] == dict(current_box_id=4)
        preview.append(str(len(preview)+1))
        return dict(current_address=pending, current_box_code="BX000004", assigned_address=None,
                    affected_descendant_count=1, affected_descendants=[
                        dict(entity_type="record", entity_id=13, title="Receipt", number="R/1")],
                    review_token=preview[-1])

    api.request.side_effect = reply

    @ui.page("/one-review")
    def page():
        movement_language(language)
        ui.button("Start", on_click=lambda: open_movement_dialog(
            api, item, str, AsyncMock(side_effect=lambda _: finished.set())))

    movement_language(language)
    await user.open("/one-review")
    user.find(kind=ui.button, content="Start").click()
    await user.should_see(space_text("review_move"))
    with user:
        next(e for e in user.client.elements.values() if e.props.get("data-location-picker") == "current-space").mark("box")
    user.find(marker="box").click()
    await user.should_see(space_text("current_box"))
    pick = user.find(kind=ui.button, content=space_text("loc_select_box"))
    assert len(pick.elements) == 1
    pick.click()
    await user.should_see(space_text("loc_change_box"))
    await user.should_see(space_text("move_unsaved"))
    await user.should_see(space_text("accompanying"))
    await user.should_not_see(kind=ui.textarea)
    assert not preview
    api.change_aggregation_location.assert_not_awaited()
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see(space_text("move_child_stays", title="Child file", box="BX000003"))
    await user.should_see(space_text("loc_fraction", count=1, limit=4))
    await user.should_see(space_text("move_records") + " (1)")
    save = render_message("common.action.save")
    button, = user.find(kind=ui.button, content=save).elements
    await user.should_not_see(kind=ui.textarea)
    assert button.enabled
    user.find(kind=ui.button, content=space_text("loc_back")).click()
    await user.should_see(space_text("move_unsaved"))
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see(space_text("move_records") + " (1)")
    await user.should_not_see(kind=ui.textarea)
    assert button.enabled
    api.change_aggregation_location.assert_not_awaited()
    user.find(kind=ui.button, content=save).click()
    await asyncio.wait_for(finished.wait(), timeout=2)
    api.change_aggregation_location.assert_awaited_once()
    assert api.change_aggregation_location.await_args.args == (
        41, 2, dict(current_box_id=4, review_token="2"))


async def test_child_selection_between_unplaced_boxes(user, monkeypatch):
    from frontend.webui.aggregation_movement_dialog import open_movement_dialog

    api, saved = AsyncMock(), asyncio.Event()
    pending = "Awaiting box placement"
    item = dict(id=41, version=2, current_box_id=2, current_box_code="BX000002",
                current_location=pending, effective_current_location=pending)
    row = dict(id=42, version=7, title="Child file", code="A/2", current_address=pending,
               current_box_code="BX000003")
    origin = dict(id=None, box_id=2, name="BX000002", space_type="box", address=pending)
    targets = iter([2, 4, 5])
    requested = []

    async def choose(api, label, context, item, parent, apply, *args, **kwargs):
        target = next(targets)
        apply(None, None, target, f"BX{target:06d}")

    def reply(method, path, **kwargs):
        if path.endswith("accompanying-options"):
            params = kwargs["params"]
            assert params["offset"] == 0 and params["limit"] == 4
            requested.append(params["destination_box_id"])
            return dict(total=1, origin=origin, items=[row], has_more=False)
        assert path.endswith("/location-preview")
        assert kwargs["json"] == dict(current_box_id=4, accompanying=[dict(id=42,version=7)])
        return dict(current_address=pending, current_box_code="BX000004", assigned_address=None,
                    affected_descendant_count=1, affected_descendants=[
                        dict(entity_type="aggregation",entity_id=42,title=row["title"],number=row["code"])],
                    review_token="checked")

    monkeypatch.setattr("frontend.webui.aggregation_location_picker.choose_placement", choose)
    api.request.side_effect = reply

    @ui.page("/repack")
    def page():
        ui.button("Repack",on_click=lambda: open_movement_dialog(api,item,str,AsyncMock(side_effect=lambda _:saved.set())))

    await user.open("/repack")
    user.find(kind=ui.button,content="Repack").click()
    await user.should_see(space_text("review_move"))
    with user:
        next(e for e in user.client.elements.values() if e.props.get("data-location-picker")=="current-space").mark("pick")
    user.find(marker="pick").click()
    await user.should_not_see(space_text("accompanying"))
    user.find(marker="pick").click()
    await user.should_see(space_text("move_children_box_help"))
    with user:
        next(e for e in user.client.elements.values() if e.props.get("data-select-children")).mark("children")
    user.find(marker="children").click()
    await user.should_see("BX000003")
    await user.should_see(space_text("move_children_box_choose"))
    with user:
        next(iter(user.find(ui.checkbox).elements)).set_value(True)
        picker = next(e for e in user.find(ui.card).elements if e.props.get("data-child-selector"))
        picker.parent_slot.parent.mark("repack-picker")
    user.find(kind=ui.button,content=space_text("move_children_confirm")).click()
    user.find(marker="repack-picker").trigger("hide")
    await user.should_see(space_text("move_children_summary", count=1, total=1))
    user.find(kind=ui.button,content=space_text("review_move")).click()
    await user.should_see("Child file")
    await user.should_see("BX000003")
    await user.should_see("BX000004")
    api.change_aggregation_location.assert_not_awaited()
    user.find(kind=ui.button,content=space_text("loc_back")).click()
    user.find(marker="pick").click()
    await user.should_see(space_text("move_children_count", count=1))
    await user.should_not_see(space_text("move_children_summary", count=1, total=1))
    assert requested == [4,5]
    assert not saved.is_set()


async def test_movable_box_label_omits_locations_in_preview_and_on_paper(user, monkeypatch):
    from frontend.webui.physical_scan_workbench import print_dialog

    label = dict(kind="box", code="BX000002", address="AW/RM02/SH04", home="RS/SH07",
                 payload="W1-B-1234", qr="qr.svg", bars="bars.svg")
    complete = asyncio.Event()
    printed = AsyncMock(side_effect=lambda _script: complete.set())

    @ui.page("/box-label-preview")
    def page():
        ui.button("Open label", on_click=lambda: print_dialog(label))

    await user.open("/box-label-preview")
    user.find(kind=ui.button, content="Open label").click()
    await user.should_see(label["code"])
    await user.should_not_see(label["address"])
    await user.should_not_see(label["home"])
    monkeypatch.setattr(ui, "run_javascript", printed)
    user.find(kind=ui.button, content=space_text("scan_print")).click()
    await asyncio.wait_for(complete.wait(), timeout=2)
    script = printed.await_args.args[0]
    sheet, _ = json.JSONDecoder().raw_decode(script.split("f.srcdoc=", 1)[1])
    assert label["address"] not in sheet and label["home"] not in sheet
    assert sheet.count(label["code"]) == sheet.count(label["payload"]) == 4
    assert sheet.count('src="qr.svg"') == sheet.count('src="bars.svg"') == 4


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("policy", ["required", "optional"])
async def test_home_note_rules_and_back(user, language, policy):
    from frontend.webui.aggregation_movement_dialog import open_movement_dialog

    movement_language(language)
    api = AsyncMock()
    item = dict(id=12, version=3, assigned_space_id=9, assigned_location="ST/SH01",
                effective_assigned_location="ST/SH01")
    finished = asyncio.Event()
    api.request.return_value = dict(current_address=None, assigned_address=None if policy == "required" else "ST/SH02",
                                    affected_descendant_count=0, affected_descendants=[], review_token="checked",
                                    reason_policy=policy)

    @ui.page("/home-notes")
    def page():
        movement_language(language)
        ui.button("Open", on_click=lambda: open_movement_dialog(
            api, item, str, AsyncMock(side_effect=lambda _: finished.set())))

    await user.open("/home-notes")
    user.find(kind=ui.button, content="Open").click()
    await user.should_see(space_text("review_move"))
    target = None if policy == "required" else 10
    with user:
        side = next(e for e in user.client.elements.values() if e.props.get("data-placement-side") == "assigned")
        control = next(e for e in side.descendants() if isinstance(e, ui.select))
        if target:
            control.set_options({9: "ST/SH01", target: "ST/SH02"})
        control.set_value(target)
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see(kind=ui.textarea)
    field, = user.find(kind=ui.textarea).elements
    save, = user.find(kind=ui.button, content=render_message("common.action.save")).elements
    assert field.props.get("aria-required") == (policy == "required")
    label = "سبب التغيير" if language == "ar" else "Reason for the change"
    assert field.props["label"] == label + (" *" if policy == "required" else "")
    assert save.enabled == (policy == "optional")
    field.value = "  "
    assert save.enabled == (policy == "optional")
    note = "تحرير الحجز" if language == "ar" else "Release the reservation"
    field.value = note
    assert save.enabled
    user.find(kind=ui.button, content=space_text("loc_back")).click()
    await user.should_not_see(kind=ui.textarea)
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see(kind=ui.textarea)
    assert field.value == note and save.enabled
    user.find(kind=ui.button, content=render_message("common.action.save")).click()
    await asyncio.wait_for(finished.wait(), timeout=2)
    assert api.change_aggregation_location.await_args.args == (
        12, 3, dict(assigned_space_id=target, reason=note, review_token="checked"))


async def test_movement_review_shows_inheritance_and_limits_the_item_list(user):
    from frontend.webui.aggregation_movement_dialog import open_movement_dialog

    api = AsyncMock()
    address = "ST01/RM02/SH04"
    item = {"id": 12, "version": 3, "parent_aggregation_id": 5,
            "current_space_id": 9, "current_location": address, "effective_current_location": address}
    rows = [{"entity_type":"record","number":f"R/{i}","title":f"Receipt {i}"} for i in range(50)]
    api.request.return_value = {"current_address":address, "assigned_address":None, "affected_descendant_count":57,
                                "affected_descendants":rows, "review_token":"reviewed"}
    finished = asyncio.Event()
    on_saved = AsyncMock(side_effect=lambda _item: finished.set())

    @ui.page("/review-inheritance")
    def page():
        ui.button("Open movement", on_click=lambda:open_movement_dialog(api, item, str, on_saved))

    await user.open("/review-inheritance")
    user.find(kind=ui.button, content="Open movement").click()
    await user.should_see(space_text("review_move"))
    with user:
        side = next(e for e in user.client.elements.values() if e.props.get("data-placement-side") == "current")
        next(e for e in side.descendants() if isinstance(e, ui.select)).set_value(None)
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see(space_text("movement_sample", shown=50, total=57))
    await user.should_see(space_text("same_current_location"))
    await user.should_see("Receipt 49")
    assert len([row for row in user.find(kind=ui.row).elements if row.props.get("role") == "listitem"]) == 50
    save = render_message("common.action.save")
    save_button, = user.find(kind=ui.button, content=save).elements
    assert save_button.enabled
    await user.should_not_see(kind=ui.textarea)
    user.find(kind=ui.button, content=space_text("loc_back")).click()
    await user.should_not_see("Receipt 49")
    user.find(kind=ui.button, content=space_text("review_move")).click()
    await user.should_see("Receipt 49")
    assert save_button.enabled
    user.find(kind=ui.button, content=save).click()
    await asyncio.wait_for(finished.wait(), timeout=2)
    assert not any(dialog.value for dialog in user.find(ui.dialog).elements)
    args, kwargs = api.change_aggregation_location.await_args
    assert args == (12, 3, {"current_space_id":None, "review_token":"reviewed"})
    assert kwargs["command_id"]
    on_saved.assert_awaited_once()


async def test_inline_registration_requires_confirmation_and_reuses_command_on_retry(user):
    from frontend.webui.aggregation_location_picker import register_in_picker

    api = AsyncMock()
    api.request.side_effect = [ApiError(503, "Try again"), {"id": 8, "code": "BX000008"}]
    finished = asyncio.Event()
    registered = AsyncMock(side_effect=lambda _box: finished.set())
    available = {"items": [{"id": 4, "code": "ST04", "name": "Archive"}], "has_more": False}

    @ui.page("/register-in-picker")
    def page():
        ui.button("Open picker", on_click=lambda: register_in_picker(
            api, {"side": "current"}, available, registered, str))

    await user.open("/register-in-picker")
    user.find(kind=ui.button, content="Open picker").click()
    user.find(kind=ui.button, content=render_message("common.action.cancel")).click()
    api.request.assert_not_awaited()
    user.find(kind=ui.button, content="Open picker").click()
    user.find(kind=ui.input, content=space_text("external_reference")).type("  ARCH-27  ")
    user.find(kind=ui.button, content=space_text("register_box")).click()
    await user.should_see("Try again")
    user.find(kind=ui.button, content=space_text("register_box")).click()
    await asyncio.wait_for(finished.wait(), timeout=2)
    assert not any(dialog.value for dialog in user.find(ui.dialog).elements)
    first, retry = api.request.await_args_list
    assert first == retry
    assert first.args == ("POST", "/api/v1/physical-spaces/sites/4/boxes")
    assert first.kwargs["json"] == {"external_reference": "ARCH-27"}
    registered.assert_awaited_once_with({"id": 8, "code": "BX000008"})


async def test_by_box_keeps_arabic_search_label_without_registration_access(user):
    api = AsyncMock()
    api.request.return_value = {"items": [], "has_more": False}
    ar = json.loads((Path(__file__).parents[2] / "i18n/messages.ar.generated.json").read_text())
    messages = {row["message_key"]: row["translated_text"] for row in ar["items"]}

    @ui.page("/view-boxes")
    def page():
        set_active_messages(messages)
        with ui.column() as form:
            movement_fields(api, {}, unit=True, error_text=str)
        next(b for b in form.descendants() if b.props.get("data-location-picker")=="current-space").mark("pick")

    await user.open("/view-boxes")
    user.find(marker="pick").click()
    await user.should_see(kind=ui.tabs)
    with user:
        next(iter(user.find(ui.tabs).elements)).set_value("box")
    await user.should_see(kind=ui.input, content=messages["spaces.ui.loc_box_query"])
    await user.should_not_see(kind=ui.button, content=messages["spaces.ui.register_box"])
    assert any(call.args[1].endswith("/box-registration-options") for call in api.request.await_args_list)


@pytest.mark.parametrize("existing", [False, True])
async def test_register_in_by_box_when_no_site_exists(user, existing):
    from frontend.webui.aggregation_location_picker import placement_control

    api = AsyncMock()
    selection = {}
    box = {"id":42, "code":"BX000042", "space_id":None, "address":None, "restriction":None}
    def reply(method, path, **kwargs):
        if path.endswith("/box-registration-options"):
            return {"items":[], "has_more":False, "before_site":True}
        if path.endswith("/packing-roles"):
            return {"items":[{"id":7, "code":"OFFICE", "name":"Sending office"}], "has_more":False}
        if method == "POST":
            assert path.endswith("/boxes") and kwargs["json"] == {"registering_role_id":7}
            assert kwargs["headers"]["Idempotency-Key"]
            return box
        return {"items":[box] if kwargs["params"].get("q") == box["code"] else [], "has_more":False}
    api.request.side_effect = reply

    @ui.page("/box-before-site")
    def page():
        with ui.column() as form:
            selection.update(placement_control(api, {"id":3} if existing else {}, "current", error_text=str))
        next(e for e in form.descendants() if e.props.get("data-location-picker")).mark("open-picker")

    await user.open("/box-before-site")
    user.find(marker="open-picker").click()
    await user.should_see(kind=ui.tabs)
    with user:
        next(iter(user.find(ui.tabs).elements)).set_value("box")
    await user.should_see(kind=ui.button, content=space_text("register_box"))
    user.find(kind=ui.button, content=space_text("register_box")).click()
    await user.should_see("OFFICE · Sending office")
    dialog = next(e for e in user.client.elements.values() if "data-box-registration" in e.props)
    confirm = next(e for e in dialog.descendants() if isinstance(e, ui.button) and e.text == space_text("register_box"))
    assert confirm.enabled
    confirm.mark("register-role-box")
    user.find(marker="register-role-box").click()
    await user.should_see("BX000042")
    assert selection["current_box_id"].value is None
    changed = asyncio.Event()
    selection["current_box_id"].on_value_change(changed.set)
    user.find(kind=ui.button, content=space_text("loc_select_box")).click()
    await asyncio.wait_for(changed.wait(), timeout=2)
    assert not any(dialog.value for dialog in user.find(ui.dialog).elements)
    assert selection["current_box_id"].value == 42 and selection["current_space_id"].value is None


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("has_parent", [True, False])
async def test_location_choice_explains_what_clearing_changes(user, language, has_parent):
    api = AsyncMock()
    api.request.return_value = {"items": [], "has_more": False}
    api.get.return_value = {"effective_current_location": "ST01/RM02/SH04"}
    controls = {}

    @ui.page("/edit-locations")
    def page():
        if language == "ar":
            catalogue = Path(__file__).parents[2] / "i18n/messages.ar.generated.json"
            set_active_messages({row["message_key"]: row["translated_text"]
                                 for row in json.loads(catalogue.read_text())["items"]})
        item = {"parent_aggregation_id": 10 if has_parent else None, "current_space_id": -2,
                "effective_assigned_location": "Main / Shelf 7" if has_parent else None}
        with ui.column() as form:
            controls.update(movement_fields(api, item, unit=True, error_text=str))
        for button in form.descendants():
            if button.props.get("data-location-picker") == "current-space":
                button.mark("pick-current-space")

    await user.open("/edit-locations")
    with user:
        current = space_text("same_current_location")
        assigned = space_text("same_assigned_location")
        clear = space_text("clear_location")
        use = space_text("loc_use")
    assigned_hint = assigned if has_parent else None
    if has_parent:
        assert controls["assigned_space_id"].props["display-value"] == "Main / Shelf 7"
    assert controls["assigned_space_id"].props.get("hint") == assigned_hint
    assert controls["current_space_id"].props.get("hint") is None
    assert controls["current_box_id"].props.get("hint") is None
    assert controls["assigned_box_id"].props.get("hint") is None
    user.find(marker="pick-current-space").click()
    await user.should_see(current if has_parent else clear)
    with user:
        group = next(e for e in user.find(ui.expansion).elements if "data-other-locations" in e.props)
        group.open()
    if has_parent:
        await user.should_see("ST01/RM02/SH04")
        api.get.assert_awaited_once_with("aggregations", 10)
    else:
        api.get.assert_not_awaited()
    choices = {b.props.get("aria-label"): b for b in user.find(ui.button).elements}
    assert assigned not in choices
    assert (clear if has_parent else current) not in choices
    with user:
        choices[current if has_parent else clear].mark("other-choice")
    user.find(marker="other-choice").click()
    assert controls["current_space_id"].value == -2
    user.find(kind=ui.button, content=use).click()
    assert controls["current_space_id"].value is None
    assert controls["current_space_id"].props.get("hint") == (current if has_parent else None)
    with user:
        controls["assigned_box_id"].set_options({1: "BX001"}, value=1)
        assert controls["assigned_space_id"].props.get("hint") is None
        assert controls["current_space_id"].props.get("hint") == (current if has_parent else None)
        controls["assigned_box_id"].set_value(None)
        assert controls["assigned_space_id"].props.get("hint") == assigned_hint


@pytest.mark.parametrize("limit", [None, 1, 2, 100])
async def test_wizard_uses_room_limit_and_only_one_example_address(user, limit):
    api = AsyncMock()
    node = dict(id=7, code="ST", name="Archive", security_name="General", security_level_id=3)
    settings = dict(box_usage="not_used", box_limit=4, terminal_limit=limit)
    levels = ["building", "room"]
    api.request.side_effect = [
        dict(site=dict(version=8, site_settings=settings), hierarchy_version=6, levels=levels),
        dict(levels=levels, settings=settings, children_per_parent=dict(building=2, room=10),
             totals=dict(building=2, room=20), total=22, aggregation_capacity=limit * 20 if limit else None,
             example_addresses=["ST/BL01/RM01", "ST/BL02/RM10"], addresses=["ST/BL02"], has_more=True),
    ]

    @ui.page("/wizard")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, Mock())
        await space_wizard(browser, node)

    await user.open("/wizard")
    with user:
        fields = [e for e in user.client.elements.values() if isinstance(e, ui.number)]
        building, room = fields
        building.set_value(2)
        room.set_value(10)
    user.find(kind=ui.button, content=space_text("review")).click()
    await user.should_see(space_text("wizard_one_room"))
    await user.should_see(space_text("not_used"))
    await user.should_not_see("ST/BL02")
    await user.should_not_see(space_text("next"))
    with user:
        rows = {e.props["data-wizard-level"]: e for e in user.find(ui.button).elements
                if "data-wizard-level" in e.props}
        assert set(rows) == set(levels)
        assert rows["room"].props["aria-pressed"] == "true"
        rows["building"].mark("building")
        panel = next(e for e in user.client.elements.values() if "data-wizard-focus" in e.props)
        labels = [e.text for e in panel.descendants() if isinstance(e, ui.label)]
        assert (f"{limit * 20:,}" if limit else space_text("unknown")) in labels
        if limit == 1:
            assert space_text("wizard_aggregations_one", number="1") in labels
        if limit == 2:
            assert space_text("wizard_aggregations_two") in labels
    user.find(marker="building").click()
    await user.should_see(space_text("wizard_one_building"))
    assert rows["building"].props["aria-pressed"] == "true"
    assert rows["room"].props["aria-pressed"] == "false"
    if limit:
        form = "few" if limit == 1 else "other"
        await user.should_see(space_text("wizard_aggregations_"+form, number=f"{limit * 10:,}"))
    else:
        assert [e.text for e in panel.descendants() if isinstance(e, ui.label)].count(space_text("unknown")) == 2
    user.find(kind=ui.button, content=render_message("common.action.cancel")).click()
    assert api.request.await_count == 2
    api.request.assert_awaited_with(
        "POST", "/api/v1/physical-spaces/sites/7/wizard/preview", params={"limit": 1},
        json={"hierarchy_version":6, "security_level_id":3, "children_per_parent":{"building":2,"room":10}},
        headers={"If-Match":"8"}, _cancellable_read=True)


async def test_wizard_discards_a_review_if_the_count_changes_during_preview(user):
    api = AsyncMock()
    node = dict(id=7, code="ST", name="Archive", security_name="General", security_level_id=3)
    settings = dict(box_usage="required", box_limit=2, terminal_limit=None)
    started = asyncio.Event()
    release = asyncio.Event()
    finished = asyncio.Event()

    async def reply(method, path, **kwargs):
        if method == "GET":
            return dict(site=dict(version=8, site_settings=settings), hierarchy_version=6, levels=["slot"])
        started.set()
        await release.wait()
        finished.set()
        return dict(levels=["slot"], settings=settings, children_per_parent=dict(slot=1),
                    totals=dict(slot=1), total=1, aggregation_capacity=2, example_addresses=["ST/SL01"])

    api.request.side_effect = reply

    @ui.page("/wizard-edit")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, Mock())
        await space_wizard(browser, node)

    await user.open("/wizard-edit")
    user.find(kind=ui.button, content=space_text("review")).click()
    await asyncio.wait_for(started.wait(), 2)
    with user:
        field, = user.find(ui.number).elements
        field.set_value(3)
    release.set()
    await asyncio.wait_for(finished.wait(), 2)
    await user.should_see(space_text("configure"))
    await user.should_not_see(kind=ui.button, content=space_text("generate"))
    assert api.request.await_count == 2


@pytest.mark.parametrize("save_with_slots", [False, True])
async def test_site_limit_follows_the_lowest_level(user, save_with_slots):
    api = AsyncMock()
    api.request.return_value = {"id": 1, "parent_id": None}
    saved = asyncio.Event()

    @ui.page("/new-site")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, Mock())
        browser.refreshed = AsyncMock(side_effect=lambda *args, **kwargs: saved.set())
        await space_editor(browser, "create", None)

    await user.open("/new-site")
    await user.should_see(render_message("webui.open_editor.label.required_fields_73ed8b5b"))
    await user.should_not_see(kind=ui.switch, content=space_text("inactive"))
    with user:
        def required_label(name):
            return render_message("webui.field_input.text.label_29445dc3", label=space_text(name))

        marked = {c.label for c in user.client.elements.values() if c.props.get("aria-required") == "true"}
        assert marked == {required_label(name) for name in (
            "name", "code", "address", "telephone", "creating_role", "contact", "security",
            "storage_order", "box_usage", "box_limit", "loan_days", "overdue_reminder_days", "escalation_days")}
        inputs = {control.label: control for control in user.find(ui.input).elements if control.enabled}
        for name in ("name", "code", "address", "telephone"):
            inputs[required_label(name)].set_value("Test")
        selects = {control.label: control for control in user.find(ui.select).elements}
        for name in ("creating_role", "contact", "security"):
            selects[required_label(name)].set_options({1: "Test"}, value=1)
        selects[required_label("box_usage")].set_value("optional")
        levels = selects[space_text("descendant_levels")]
        capacity = next(n for n in user.find(ui.number).elements if n.label == space_text("terminal_limit_site"))
        for level in LEVELS[1:-1]:
            levels.set_value([level])
            assert capacity.visible and capacity.label == space_text("terminal_limit_" + level)
        capacity.set_value(20)
        levels.set_value(["shelf", "room"])
        assert capacity.value == 20
        levels.set_value(["room"])
        assert capacity.value is None
        capacity.set_value(100)
        levels.set_value(["room", "shelf"])
        assert capacity.value is None
        capacity.set_value(20)
        levels.set_value(["slot", "room", "shelf"])
        assert not capacity.visible and capacity.value is None
        if not save_with_slots:
            levels.set_value(["room", "shelf"])
            assert capacity.visible and capacity.value is None
        user.find(kind=ui.button, content=render_message("common.action.save")).click()
    await asyncio.wait_for(saved.wait(), timeout=2)
    submitted = api.request.await_args.kwargs["json"]
    assert not submitted.get("deactivated") and submitted.get("deactivation_reason") is None
    if save_with_slots:
        assert submitted["levels"] == ["site", "room", "shelf", "slot"]
        assert "terminal_limit" not in submitted
    else:
        assert submitted["levels"] == ["site", "room", "shelf"]
        assert submitted["terminal_limit"] is None


async def test_site_levels_explain_when_saving_will_clear_the_limit(user):
    api = AsyncMock()
    site = {"id": 1, "space_type":"site", "name":"Central Archives", "full_address":"CA", "hierarchy_version": 1, "levels": ["site", "room", "shelf"],
            "site_settings": {"terminal_limit": 20}}

    @ui.page("/site-levels")
    def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, Mock())
        hierarchy_editor(browser, site)

    await user.open("/site-levels")
    notice = space_text("setting_change", field=space_text("terminal_limit_shelf"), old="20", new=space_text("unknown"))
    await user.should_not_see(notice)
    with user:
        levels, = user.find(ui.select).elements
        levels.set_value(["room"])
    await user.should_see(notice)
    with user:
        levels.set_value(["room", "shelf"])
    await user.should_not_see(notice)
    user.find(kind=ui.button, content=render_message("common.action.cancel")).click()
    api.request.assert_not_awaited()


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("admin, has_children, levels, visible", [
    (True, False, ["site", "room"], True),
    (False, False, ["site", "room"], False),
    (True, True, ["site", "room"], False),
    (True, False, ["site"], False),
])
async def test_site_wizard_action(user, language, admin, has_children, levels, visible):
    api = AsyncMock()

    @ui.page("/site-actions")
    def page():
        if language == "ar":
            catalogue = Path(__file__).parents[2] / "i18n/messages.ar.generated.json"
            set_active_messages({row["message_key"]: row["translated_text"]
                                 for row in json.loads(catalogue.read_text())["items"]})
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, Mock())
        browser.actions(dict(id=7, space_type="site", publication="published", can_administer=admin,
                             has_children=has_children, levels=levels))

    await user.open("/site-actions")
    with user:
        buttons = {button.text for button in user.find(ui.button).elements}
        assert space_text("scan_print") in buttons
        assert (space_text("wizard") in buttons) == visible
        assert (space_text("edit_site_levels") in buttons) == admin
    api.request.assert_not_awaited()


@pytest.mark.parametrize("index", range(len(LEVELS)))
async def test_open_and_cancel_editor_from_node_actions(user, index):
    api = AsyncMock()
    site = index == 0

    @ui.page("/space-editor")
    def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, Mock())
        if site:
            browser.pages[None] = (0, {"items": [], "has_more": False})
            browser.layout()
        else:
            parent = {
                "id": 7, "site_id": 1, "security_level_id": 1, "security_name": "Public",
                "space_type": LEVELS[index - 1], "levels": LEVELS, "can_administer": True,
                "full_address": "H/S", "publication": "draft", "has_children": False,
            }
            browser.actions(parent)

    await user.open("/space-editor")
    label = space_text("add_type", kind=space_text(LEVELS[index]))
    user.find(kind=ui.button, content=space_text("create_site") if site else label).click()
    await user.should_see(kind=ui.input, content=space_text("name"))
    dialog, = user.find(ui.dialog).elements
    assert dialog.value
    user.find(kind=ui.input, content=space_text("name")).type("Discard this draft")
    await user.should_see(render_message("entity_translation_editor.expansion.title"))
    user.find(kind=ui.button, content=render_message("common.action.cancel")).click()
    assert not dialog.value
    api.request.assert_not_awaited()
    if site:
        api.request.return_value = {"max_bytes": 52428800}
        user.find(kind=ui.button, content=space_text("transfer_import")).click()
        await user.should_see(space_text("transfer_hint"))
        user.find(kind=ui.button, content=render_message("common.action.cancel")).click()
        await user.should_see(space_text("empty_site_setup"))
        api.request.assert_awaited_once_with("GET", "/api/v1/physical-spaces/transfers", params={"limit": 1})


async def test_space_tab_selection_precedes_data_and_ignores_late_responses(user):
    view = {}
    api = AsyncMock()
    started, release = asyncio.Event(), asyncio.Event()
    node = dict(id=7, space_type="room", name="West room", publication="draft",
                inactive_reason=None, full_address="ST/R1")
    async def read(method, path, *, params):
        if path.endswith("/7"):
            assert method == "GET" and params["part"] in ("properties", "capacity")
            return node if params["part"] == "properties" else {"slot_count": 12}
        assert method == "GET"
        if path.endswith("/history"):
            assert params == {"limit": 50, "offset": 0}
            started.set()
            await release.wait()
            return {"space": node, "items": [], "total": 0, "has_more": False}
        assert path.endswith("/7/holdings")
        assert params == dict(limit=5,offset=0,view="boxes",sort="code",descending=False)
        return {"space": dict(node, name="Renamed room"), "totals": {"boxes":0,"aggregations":0}, "items": [], "has_more": False}

    api.request.side_effect = read

    @ui.page("/space-tabs")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, False, Mock())
        browser.actions = browser.measures = browser.properties = Mock()
        view["browser"] = browser
        await browser.details("properties", space_id=7)

    await user.open("/space-tabs")
    browser = view["browser"]
    controls = browser.detail_buttons.copy()
    panel = browser.detail_panel
    with user:
        late = asyncio.create_task(browser.details("history"))
        await asyncio.wait_for(started.wait(), 2)
        assert controls["history"].props["aria-pressed"] == "true"
        assert panel.props["aria-busy"] == "true"
        await browser.details("holdings")
        release.set()
        await late
    assert browser.detail_buttons == controls and browser.detail_panel is panel
    assert panel.props["aria-busy"] == "false"
    assert controls["holdings"].props["aria-pressed"] == "true"
    api.get.assert_not_awaited()
    assert api.request.await_count == 4
    await user.should_see("Renamed room")
    await user.should_see(space_text("no_holdings"))

    api.request.side_effect = ApiError(404, "Space unavailable")
    with user:
        await browser.details("history")
    await user.should_not_see("Renamed room")
    await user.should_not_see(space_text("no_holdings"))
    assert panel.props["aria-busy"] == "false"
    api.request.side_effect = read
    with user:
        await browser.details("properties")
    assert api.request.await_count == 7
    await user.should_see("West room")


@pytest.mark.parametrize("result", ["success", "leave", "unavailable", "revoked"])
async def test_space_properties_are_usable_while_capacity_loads(user, result):
    api = AsyncMock()
    view = {}
    ready, release = asyncio.Event(), asyncio.Event()
    node = dict(id=7, space_type="room", name="West room", publication="draft", code="R1",
                levels=["site", "room", "slot"], inactive_reason=None, full_address="ST/R1",
                storage_order=1, description="Review this room", security_name="General")

    async def read(method, path, *, params):
        if path.endswith("/holdings"):
            return {"space": node, "totals": {"boxes":0,"aggregations":0}, "items": [], "has_more": False}
        assert method == "GET" and path == "/api/v1/physical-spaces/nodes/7"
        if params == {"part": "properties"}:
            return node
        assert params == {"part": "capacity"}
        await release.wait()
        if result in ("unavailable", "revoked"):
            raise ApiError(503 if result == "unavailable" else 404, "No capacity data")
        return dict(slot_count=76800, occupied=10, reserved=10, available=76790, full=False)

    api.request.side_effect = read

    @ui.page("/progressive-properties")
    def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, False, lambda _: ready.set())
        browser.actions = Mock()
        view["browser"] = browser

    await user.open("/progressive-properties")
    browser = view["browser"]
    with user:
        load = asyncio.create_task(browser.details("properties", space_id=7))
        await asyncio.wait_for(ready.wait(), 2)
        assert not load.done()
        browser.actions.assert_called_once_with(node)
        await user.should_see("Review this room")
        await user.should_see(ui.skeleton)
        await user.should_not_see("76,800")
        picture, = [e for e in user.find(ui.icon).elements if "data-space-illustration" in e.props]
        assert "capacity.svg#room-empty|" in picture.name
        if result == "leave":
            await browser.details("holdings")
        release.set()
        await load
    await user.should_not_see(ui.skeleton)
    if result == "success":
        await user.should_see("76,800")
        await user.should_see("76,790")
        assert "capacity.svg#room|" in picture.name
    elif result == "leave":
        assert picture.is_deleted
        await user.should_see(space_text("no_holdings"))
        await user.should_not_see("76,800")
    elif result == "revoked":
        await user.should_not_see("Review this room")
        await user.should_not_see("West room")
    else:
        await user.should_see("Review this room")
        await user.should_see(space_text("unknown"))
        assert "capacity.svg#room-empty|" in picture.name


@pytest.mark.parametrize("tab", ["history", "holdings"])
async def test_restore_space_tab_without_a_properties_request(user, tab):
    api = AsyncMock()
    site = dict(id=1, code="ST", name="Store", space_type="site", levels=["site", "room"])
    room = dict(id=7, code="R1", name="West room", space_type="room", levels=site["levels"],
                publication="draft", inactive_reason=None, full_address="ST/R1")
    api.request.return_value = {"space": room, "totals": {"boxes":0,"aggregations":0}, "items": [], "total": 0, "has_more": False}
    remember = Mock()

    @ui.page("/restore-space-tab")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, False, remember,
                               render_history=Mock())
        browser.branch = AsyncMock(side_effect=[
            {"items": [site], "has_more": False}, {"items": [room], "has_more": False},
        ])
        await browser.open({"tab": tab, "selected": 7, "page": 2, "branches": {"1": 0}})

    await user.open("/restore-space-tab")
    await user.should_see("West room")
    api.get.assert_not_awaited()
    api.request.assert_awaited_once_with("GET", f"/api/v1/physical-spaces/nodes/7/{tab}",
                                         params={"limit": 50, "offset": 0} if tab == "history" else
                                         dict(limit=5,offset=0,view="boxes",sort="code",descending=False))
    saved = remember.call_args.args[0]
    assert saved["branches"] == {"1": 0} and saved["page"] == 2 and saved["tab"] == tab


async def test_refresh_removes_inaccessible_branch_and_selection(user):
    view = {}

    @ui.page("/refresh-spaces")
    def page():
        view["browser"] = SpaceBrowser(AsyncMock(), ui.column(), lambda: True, Mock(),
                                       str, str, True, Mock())

    await user.open("/refresh-spaces")
    browser = view["browser"]
    browser.pages = {7: (0, {"items": [{"id": 8, "name": "Private room"}]})}
    browser.expanded.add(7)
    browser.selected = {"id": 8}
    browser.branch = AsyncMock(side_effect=[
        {"offset": 0, "items": [], "has_more": False}, ApiError(404, "Space unavailable"),
    ])
    with user:
        await browser.refreshed()
    assert set(browser.pages) == {None}
    assert not browser.expanded
    assert browser.selected is None
    assert browser.remember.call_args.args[0]["selected"] is None


async def test_empty_site_view_without_administration(user):
    api = AsyncMock()
    api.request.return_value = {"offset": 0, "items": [], "has_more": False}

    @ui.page("/empty-site-view")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, False, Mock())
        await browser.open()

    await user.open("/empty-site-view")
    await user.should_see(space_text("no_sites"))
    await user.should_see(space_text("boxes"))
    for key in ("create_site", "transfer_import", "empty_site_setup", "select_space"):
        await user.should_not_see(space_text(key))


@pytest.mark.parametrize("language", ["en","ar"])
async def test_holdings_pages_and_box_visibility(user, language):
    api = AsyncMock()
    view = {}
    site = dict(id=1, site_id=1, code="ST", name="Store", space_type="site", full_address="ST",
                publication="published", inactive_reason=None)
    requests = []

    async def read(method, path, *, params):
        assert method == "GET"
        if path.endswith("/holdings"):
            return dict(space=site, totals={"boxes":0, "aggregations":0}, items=[], has_more=False)
        assert path.endswith("/sites/1/boxes")
        if params["view"] == "counts":
            return {"total":6, "items":[]}
        requests.append(params)
        rows = [dict(id=i,code=f"BX{i:06}",date_created="16 Dec 2026",member_count=0,
                     restricted=False,full=False) for i in range(1,7)]
        rows[1].update(full=True,restricted=True)
        rows[2].update(full=True,restricted=True,member_count=1)
        start = params["offset"]
        return dict(total=6, items=rows[start:start+5], has_more=not start)

    api.request.side_effect = read

    @ui.page("/holdings")
    async def page():
        if language == "ar":
            catalogue = Path(__file__).parents[2] / "i18n/messages.ar.generated.json"
            set_active_messages({row["message_key"]: row["translated_text"]
                                 for row in json.loads(catalogue.read_text())["items"]})
        browser = SpaceBrowser(api, ui.column(), lambda: True, None, str, str, False, Mock())
        view["browser"] = browser
        await browser.details("holdings", space_id=1)

    await user.open("/holdings")
    browser = view["browser"]
    with user:
        await browser.holdings.switch("waiting")
        rows = [r for r in browser.detail_panel.descendants() if "data-holding-row" in r.props]
        assert len(rows) == 5
        for index, key in enumerate(("holdings_empty_contents","holdings_restricted","holdings_partial")):
            labels = [e.text for e in rows[index].descendants() if isinstance(e, (ui.label, ui.badge))]
            assert space_text(key) in labels
            assert (space_text("full") in labels) == (index != 0)
            assert (space_text("holdings_empty_contents") in labels) == (index == 0)
        await browser.holdings.go_page(1)
        await browser.holdings.switch("aggregations")
        await browser.holdings.switch("waiting")
    await user.should_see("BX000006")
    with user:
        await browser.holdings.switch("waiting", order=("contents",True))
    assert [params["offset"] for params in requests] == [0,5,5,0]
    assert requests[-1] == dict(view="waiting",limit=5,offset=0,sort="contents",descending=True)


def directory_entry(identity, **values):
    return {"id": identity, "code": f"BX{identity:06}", "current_address": None, "assigned_address": None,
            "external_reference": None, "occupied": 0, "reserved": 0, "box_limit": None,
            "full": None, "restricted": False, **values}


async def test_late_box_page_cannot_replace_a_new_order(user):
    api = AsyncMock()
    started, release = asyncio.Event(), asyncio.Event()

    async def reply(method, path, *, params):
        if params["sort"] == "code":
            started.set()
            await release.wait()
            return {"items": [directory_entry(1)], "total": 1}
        return {"items": [directory_entry(2)], "total": 1}

    api.request.side_effect = reply

    @ui.page("/box-order")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, False, Mock())
        previous = asyncio.create_task(browser.directory())
        await asyncio.wait_for(started.wait(), timeout=2)
        browser.box_order = ("current", True)
        await browser.directory()
        release.set()
        await previous

    await user.open("/box-order")
    await user.should_see("BX000002")
    await user.should_not_see("BX000001")


async def test_box_directory_displays_authorized_capacity_and_sorts_before_paging(user):
    api = AsyncMock()
    rows = [
        directory_entry(1, current_name="Shelf 3", assigned_name="Shelf 3", assigned_address="AW/SH03",
                        current_address="AW/SH03", external_reference="FIN-26", occupied=2, reserved=1, box_limit=4),
        directory_entry(2, full=True, restricted=True, has_visible=False, occupied=None, reserved=None),
        directory_entry(3, full=False, restricted=True, has_visible=True, occupied=None, reserved=None),
        directory_entry(4, occupied=1),
        directory_entry(5, occupied=300, reserved=2, box_limit=1000),
    ]
    api.request.side_effect = [{"items":rows,"total":10}, {"items":[directory_entry(6, box_limit=4)],"total":1}]
    saved = Mock()

    @ui.page("/box-readings")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, False, saved)
        await browser.directory(1, "BX")

    await user.open("/box-readings")
    for text in ("FIN-26", "Shelf 3", space_text("directory_same"), space_text("directory_fraction", count=3, limit=4),
                 space_text("directory_no_limit"), space_text("holdings_restricted"), space_text("holdings_partial"),
                 space_text("full")):
        await user.should_see(text)
    await user.should_not_see(space_text("loc_empty"))
    elements = user.client.elements.values()
    address, = [e for e in elements if "data-box-address" in e.props]
    assert "".join(part.text for part in address.descendants()) == "AW/SH03"
    meters = [e for e in elements if "data-box-meter" in e.props]
    assert len(meters) == 2
    assert meters[0].props["aria-label"] == space_text("directory_meter", occupied=2, reserved=1, available=1)
    assert [len(list(m.descendants())) for m in meters] == [4, 3]
    assert [e.props["data-box-picture"] for e in elements if "data-box-picture" in e.props] == [
        "packed", "closed", "closed", "packed", "packed"]
    next(e for e in elements if e.props.get("data-box-sort") == "capacity").mark("capacity-sort")
    user.find(marker="capacity-sort").click()
    await user.should_see("BX000006")
    await user.should_see(space_text("loc_empty"))
    assert saved.call_args.args[0]["box_order"] == ("capacity", False)
    assert api.request.await_count == 2
    assert api.request.await_args.kwargs["params"] == dict(q="BX", limit=5, offset=0, sort="capacity", descending=False)


@pytest.mark.parametrize(("page_index", "query"), [(0, ""), (1, "BX")])
async def test_box_registration_refreshes_the_same_directory_page(user, page_index, query):
    api, remember = AsyncMock(), Mock()
    previous = directory_entry(52)
    created = {**directory_entry(53),
               "site_id": None, "registering_role_id": 7, "registering_role_name": "Sending office",
               "date_created": "2026-12-18", "can_move": False, "can_delete": False}
    reads = []

    def reply(method, path, **kwargs):
        if path.endswith("/creating-roles"):
            return {"items": [{"id": 7, "code": "OFFICE", "name": "Sending office"}], "has_more": False}
        if path.endswith("/boxes/53/members"):
            return {"items": [], "has_more": False}
        if path.endswith("/boxes/53") or method == "POST":
            return created
        assert path.endswith("/boxes")
        reads.append(kwargs["params"])
        rows = [previous] if len(reads) == 1 else [previous, created]
        return {"items": rows, "total": page_index * 5 + len(rows), "has_more": False}

    api.request.side_effect = reply

    @ui.page("/register-from-directory")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, remember)
        await browser.directory(page_index, query)

    await user.open("/register-from-directory")
    await user.should_see(previous["code"])
    user.find(kind=ui.button, content=space_text("register_box_unknown")).click()
    await user.should_see("OFFICE · Sending office")
    dialog = next(e for e in user.client.elements.values() if "data-box-registration" in e.props)
    confirm = next(e for e in dialog.descendants() if isinstance(e, ui.button) and e.text == space_text("register_box_unknown"))
    confirm.mark("register-in-directory")
    user.find(marker="register-in-directory").click()
    await user.should_see(space_text("box_registered_at"))
    assert reads == [dict(q=query, offset=page_index * 5, limit=5, sort="code", descending=False)] * 2
    saved = remember.call_args.args[0]
    assert (saved["box_page"], saved["box_query"]) == (page_index, query)
    user.find(kind=ui.button, content=space_text("close")).click()
    await user.should_see(previous["code"])
    await user.should_see(created["code"])
    field, = user.find(kind=ui.input, content=space_text("finder_title")).elements
    assert field.value == query


async def test_box_directory_keeps_submitted_filter_and_read_only_box_members(user):
    api = AsyncMock()
    box = {**directory_entry(51), "current_name":"Shelf 5", "assigned_name":"Shelf 8",
           "site_id": 4, "date_created": "2026-12-14",
           "registration_address": "ST04", "current_address": "ST04/SH05", "assigned_address": "ST04/SH08",
           "can_move": False, "can_delete": False}
    api.request.side_effect = [
        {"items": [{**box, "code": "BX000001", "id": 1}], "total":6, "has_more": True},
        {"items": [box], "total":6, "has_more": False},
        box,
        {"items": [{"code": "F01", "title": "Currently in box", "present": True, "home": False},
                   {"code": "F02", "title": "Away on loan", "present": False, "home": True}], "has_more": False},
    ]

    @ui.page("/read-box-directory")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, False, Mock())
        await browser.directory(0, "BX")

    await user.open("/read-box-directory")
    user.find(ui.input).type("999")
    next(e for e in user.client.elements.values() if "data-space-next" in e.props).mark("next-box-page")
    user.find(marker="next-box-page").click()
    await user.should_see("BX000051")
    assert api.request.await_args.kwargs["params"] == dict(q="BX", limit=5, offset=5, sort="code", descending=False)
    with user:
        next(button for button in user.find(ui.button).elements if "data-box-row" in button.props).mark("box-row")
    user.find(marker="box-row").click()
    await user.should_see("Away on loan")
    rows = [element for element in user.find(ui.column).elements if element.props.get("role") == "listitem"]
    assert [[child.text for child in row.descendants() if isinstance(child, ui.badge)] for row in
            sorted(rows, key=lambda e: e.id)] == [[space_text("occupied")], [space_text("reserved")]]
    for key in ("replace_box", "pack_item", "place_box", "delete"):
        await user.should_not_see(kind=ui.button, content=space_text(key))


async def test_finder_pages_the_submitted_query_and_ignores_a_late_reply(user):
    api = AsyncMock()
    pending, release = asyncio.Event(), asyncio.Event()
    def shelf(code):
        return {"kind":"space","space_type":"shelf","id":1,"code":code,
                "name":code,"context_name":"Room","address":"ST01/"+code}

    async def reply(method, path, *, params):
        if path.endswith("/boxes"):
            return {"items":[],"has_more":False}
        assert path.endswith("/find")
        if params["q"] == "late":
            pending.set()
            await release.wait()
            return {"items":[shelf("Late result")],"total":1,"direct":None,"has_more":False}
        assert params["q"] == "SH"
        return {"items":[shelf("SH051" if params["offset"] else "SH001")],
                "total":51,"has_more":params["offset"]==0,"direct":None}
    api.request.side_effect = reply

    @ui.page("/find-by-code")
    async def page():
        browser = SpaceBrowser(api, ui.column(), lambda:True, None, str, str, False, Mock())
        await browser.directory()

    await user.open("/find-by-code")
    field = user.find(kind=ui.input, content=space_text("finder_title"))
    field.type("SH")
    user.find(kind=ui.button, content=space_text("find_location")).click()
    await user.should_see("SH001")
    field.type("draft")
    user.find(kind=ui.button, content=space_text("next")).click()
    await user.should_see("SH051")
    assert api.request.await_args.kwargs["params"]["offset"] == 50
    with user:
        next(iter(field.elements)).set_value("late")
    user.find(kind=ui.button, content=space_text("find_location")).click()
    await asyncio.wait_for(pending.wait(), 2)
    user.find(kind=ui.button, content=space_text("finder_clear")).click()
    await user.should_see(space_text("no_boxes"))
    release.set()
    await user.should_not_see("Late result")


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("record", [False, True])
async def test_metadata_boxes_follow_each_source_and_open_in_place(user, language, record):
    api = AsyncMock()
    waiting = "Awaiting box placement"
    address = "AW/RM01/SH03"
    sources = {
        11: dict(id=11, aggregation_number="A/11", title="Shipment", current_location=waiting,
                 current_box_id=5, current_box_code="BX000005", can_view_current_box=True),
        12: dict(id=12, aggregation_number="A/12", title="Parent", assigned_location=address,
                 assigned_box_id=6, assigned_box_code="BX000006", can_view_assigned_box=True),
    }
    item = dict(id=11 if record else 13, effective_current_location=waiting, effective_assigned_location=address,
                effective_current_location_source_aggregation_id=11, effective_assigned_location_source_aggregation_id=12)

    async def read(method, path, **kwargs):
        assert method == "GET"
        if path.endswith("/members"):
            return {"items": [], "has_more": False}
        number = int(path.split("/")[-1])
        return dict(id=number, code=f"BX{number:06d}", site_id=2, registration_address="AW",
                    date_created="2026-12-18", current_address=None, assigned_address=address if number == 6 else None,
                    external_reference=f"Reference {number}", can_move=True, can_delete=False, can_edit_reference=True)

    api.request.side_effect = read

    @ui.page("/metadata-locations")
    def page():
        if language == "ar":
            catalogue = Path(__file__).parents[2] / "i18n/messages.ar.generated.json"
            set_active_messages({row["message_key"]: row["translated_text"]
                                 for row in json.loads(catalogue.read_text())["items"]})
        with ui.dialog() as dialog, ui.card():
            locations = MetadataLocations(api, lambda: True, str, str)
            for side in ("current", "assigned"):
                with ui.column():
                    locations.location(side, item, sources, record=record)
        dialog.open()

    await user.open("/metadata-locations")
    with user:
        close = space_text("close")
        waiting_text = space_text("awaiting_placement")
        place = space_text("place_box")
    for text in (waiting_text, address, "Shipment", "Parent"):
        await user.should_see(text)
    api.request.assert_not_awaited()
    for number in (5, 6, 5):
        with user:
            button = next(b for b in user.find(ui.button).elements
                          if b.props.get("data-metadata-box") == ("current" if number == 5 else "assigned"))
            assert any(isinstance(child, ui.label) and child.text == f"BX{number:06d}" and
                       child.props["dir"] == "ltr" for child in button.descendants())
            button.mark("open-box")
        user.find(marker="open-box").click()
        await user.should_see(f"Reference {number}")
        await user.should_not_see(kind=ui.button, content=place)
        with user:
            detail = next(d for d in user.find(ui.dialog).elements if d.value and d.props.get("aria-label") == f"BX{number:06d}")
            next(b for b in detail.descendants() if isinstance(b, ui.button) and b.text == close).mark("close-box")
        user.find(marker="close-box").click()
        assert not detail.value
        # The test client does not send the browser hide event.
        detail.delete()
        button.mark()
    assert api.request.await_count == 6


async def test_metadata_box_links_fail_closed(user):
    api = AsyncMock()
    direct = dict(id=9, assigned_location="AW/SH01", effective_assigned_location="AW/SH01",
                  effective_assigned_location_source_aggregation_id=9, assigned_box_code="BX000009", assigned_box_id=9)
    protected = dict(id=10, effective_current_location="AW/SH02", effective_current_location_source_aggregation_id=None)
    source = dict(id=11, current_location="AW/SH03", current_box_code="BX000011", current_box_id=11,
                  can_view_current_box=True, title="Changed", aggregation_number="A/11")

    @ui.page("/protected-metadata")
    def page():
        locations = MetadataLocations(api, lambda: True, str, str)
        locations.location("assigned", direct, {})
        locations.location("current", protected, {11: source})
        locations.location("current", {**protected, "effective_current_location_source_aggregation_id": 11}, {11: source})

    await user.open("/protected-metadata")
    await user.should_see("BX000009")
    await user.should_see("AW/SH01")
    await user.should_not_see("BX000011")
    await user.should_not_see(kind=ui.button)
    api.request.assert_not_awaited()


async def test_metadata_box_does_not_open_after_revocation_or_dismissal(user):
    api = AsyncMock()
    pending, release = asyncio.Event(), asyncio.Event()
    owner = {}

    async def read(method, path, **kwargs):
        if path.endswith("/members"):
            return {"items": [], "has_more": False}
        if api.request.await_count == 1:
            raise ApiError(404, "Box not found")
        pending.set()
        await release.wait()
        return dict(id=8, code="BX000008", site_id=2, registration_address="AW", date_created="2026-12-18",
                    current_address="AW/SH01", assigned_address=None, external_reference="Late details")

    api.request.side_effect = read

    @ui.page("/metadata-box-access")
    def page():
        with ui.dialog() as dialog, ui.card():
            owner["dialog"] = dialog
            locations = MetadataLocations(api, lambda: True, str, str)
            locations.box("current", dict(current_box_id=8, current_box_code="BX000008", can_view_current_box=True))
        dialog.open()

    await user.open("/metadata-box-access")
    user.find(kind=ui.button).click()
    await user.should_see("Box not found")
    user.find(kind=ui.button).click()
    await asyncio.wait_for(pending.wait(), timeout=2)
    owner["dialog"].close()
    release.set()
    await user.should_not_see("Late details")
    assert api.request.await_count == 4


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_administrator_can_edit_box_reference_from_details(user, language):
    api = AsyncMock()
    box = {"id": 17, "code": "BX000017", "site_id": None, "version": 3,
           "registering_role_id": 4, "registering_role_name": "Dispatch",
           "date_created": "2026-12-15", "current_address": None, "assigned_address": None,
           "can_move": False, "can_delete": False, "can_edit_reference": True, "external_reference": None}
    members = {"items": [], "has_more": False}
    updated = {**box, "version": 4, "external_reference": "وارد-27"}
    api.request.side_effect = [box, members, None,
                               {"items":[{**directory_entry(17), **updated}], "total":1}, updated, members]

    @ui.page("/edit-box-reference")
    def page():
        if language == "ar":
            catalogue = Path(__file__).parents[2] / "i18n/messages.ar.generated.json"
            set_active_messages({row["message_key"]: row["translated_text"]
                                 for row in json.loads(catalogue.read_text())["items"]})
        browser = SpaceBrowser(api, ui.column(), lambda: True, None, str, str, False, Mock())
        browser.tab = "boxes"
        ui.button("Open box", on_click=lambda: browser.box_details(None, box["id"], browser.revision))

    await user.open("/edit-box-reference")
    user.find(kind=ui.button, content="Open box").click()
    await user.should_see("BX000017")
    with user:
        edit = next(button for button in user.find(ui.button).elements if button.props.get("icon") == "edit")
        edit.mark("edit-reference")
        caption = space_text("external_reference")
        save = render_message("common.action.save")
    user.find(marker="edit-reference").click()
    user.find(kind=ui.input, content=caption).type("وارد-27")
    user.find(kind=ui.button, content=save).click()
    await user.should_see(kind=ui.label, content="وارد-27")
    assert api.request.await_args_list[2].args == ("PUT", "/api/v1/physical-spaces/boxes/17/external-reference")
    assert api.request.await_args_list[2].kwargs == {"json": {"external_reference": "وارد-27"}, "headers": {"If-Match": "3"}}
    assert api.request.await_args_list[3].args == ("GET", "/api/v1/physical-spaces/boxes")
    assert any(e.text == "وارد-27" for e in user.client.elements.values() if "data-box-reference" in e.props)


async def test_terminal_summary_shows_the_paged_holdings(user):
    api=AsyncMock()
    node={"id":7,"space_type":"slot","levels":["site","slot"]}
    api.get.return_value=node
    totals = dict(boxes=1, aggregations=1)
    box = dict(kind="box", id=5, code="BX000005", present=True, home=True)
    unit = dict(kind="aggregation", id=10, code="FILE-12", title="File 12", present=True,
                home=False, current=dict(box_id=5), assigned={})
    api.request.side_effect = [dict(items=[item], totals=totals, has_more=False) for item in (box, unit)]
    @ui.page("/slot-contents")
    async def slot_contents():
        pane=ui.column()
        browser=SpaceBrowser(api,pane,lambda:True,None,str,str,False,lambda _:None)
        browser.pages={1:(0,{"items":[node]})}
        browser.pane=pane
        browser.paint_tree=browser.actions=browser.heading=browser.measures=lambda *args:None
        await browser.select(7)
    await user.open("/slot-contents")
    await user.should_see("BX000005")
    await user.should_see("FILE-12")
    await user.should_see("File 12")
    assert api.request.await_count == 2
    for view in ("boxes", "aggregations"):
        api.request.assert_any_await("GET", "/api/v1/physical-spaces/nodes/7/holdings",
                                     params=dict(view=view, offset=0, limit=5, sort="code"))


async def test_permissions_stage_multiple_roles_and_cancel(user):
    from frontend.webui.physical_site_permissions import site_grants

    node = {"id":3, "space_type":"site", "name":"Archive", "localized":{"name":"Central Archive"}, "full_address":"AW"}
    roles = [{"role_id":1, "name":"Administrator", "permissions":["spaces.administer"]},
             {"role_id":2, "name":"Loan desk", "permissions":["spaces.view"]}]
    api = AsyncMock()
    api.request.return_value = {"items":roles,"has_more":False}
    saved = asyncio.Event()
    browser = Mock(api=api,active=lambda:True,refreshed=AsyncMock(side_effect=lambda _:saved.set()))
    opened = asyncio.Event()

    @ui.page("/grants-by-role")
    def page():
        async def open_grants():
            await site_grants(browser,node)
            opened.set()
        ui.button("Open grants",on_click=open_grants)

    await user.open("/grants-by-role")
    user.find(kind=ui.button,content="Open grants").click()
    await asyncio.wait_for(opened.wait(),2)
    opened.clear()
    await user.should_see("Central Archive")
    await user.should_see("Loan desk")

    def element(attribute,value):
        dialog = next(e for e in user.client.elements.values() if isinstance(e,ui.dialog) and e.value)
        return next(e for e in dialog.descendants() if e.props.get(attribute)==value)

    with user:
        element("data-grant","spaces.view").set_value(True)
    element("data-grant-role","2").mark("loan-desk-role")
    user.find(marker="loan-desk-role").click()
    await user.should_see(space_text("req_heading"))
    with user:
        element("data-grant","physical_requests.fulfil").set_value(True)
    user.find(kind=ui.button,content=render_message("common.action.save")).click()
    await asyncio.wait_for(saved.wait(),2)
    api.request.assert_awaited_with("PATCH","/api/v1/physical-spaces/sites/3/grants",json=[
        {"role_id":1,"previous":["spaces.administer"],"permissions":["spaces.administer","spaces.view"]},
        {"role_id":2,"previous":["spaces.view"],"permissions":["physical_requests.fulfil","spaces.view"]}])
    user.find(kind=ui.button,content="Open grants").click()
    await asyncio.wait_for(opened.wait(),2)
    with user:
        element("data-grant","spaces.administer").set_value(False)
    user.find(kind=ui.button,content=render_message("common.action.cancel")).click()
    assert not any(isinstance(e,ui.dialog) and e.value for e in user.client.elements.values())
    assert sum(call.args[0]=="PATCH" for call in api.request.await_args_list)==1


async def test_grid_uses_one_page_and_displays_both_claims(user):
    from frontend.webui.physical_space_capacity import proportions
    from frontend.webui.physical_space_grid import GRID_SIZE, _states

    api = AsyncMock()
    node = dict(id=5, name="Shelf 05", full_address="AW/SH05", space_type="shelf", can_administer=False,
                publication="published", inactive_reason=None, levels=["site", "shelf", "slot"],
                slot_count=25, terminal_count=25, occupied=8, reserved=6, available=13, full=False)
    assert proportions(node, node) == (25, (8, 4, 13))
    assert proportions(node, dict(slot_count=25, occupied=None, reserved=None, available=None)) == (25, None)
    assert _states(dict(space_type="slot", occupied=True, reserved=True)) == ("occupied", "reserved")
    assert _states(dict(space_type="slot", occupied=None, reserved=None)) == ("unknown",)
    api.get.return_value = node
    slots = [dict(id=i+10, space_type="slot", name=f"Slot {i}", code=f"SL{i:02d}", levels=node["levels"],
                  occupied=i <= 8, reserved=7 <= i <= 12) for i in range(1, 26)]
    api.request.side_effect = [dict(items=slots[:24], total=25, has_more=True),
                               dict(items=slots[24:], total=25, has_more=False)]

    @ui.page("/space-grid")
    async def page():
        pane = ui.column()
        browser = SpaceBrowser(api, pane, lambda: True, None, str, str, False, lambda _: None)
        browser.pane = pane
        await browser.select(5)

    await user.open("/space-grid")
    await user.should_see("SL24")
    await user.should_not_see("SL25")
    following, = [b for b in user.find(ui.button).elements if "data-space-next" in b.props]
    following.mark("next-slot-page")
    user.find(marker="next-slot-page").click()
    await user.should_see("SL25")
    await user.should_not_see("SL24")
    api.get.assert_awaited_once_with("physical-spaces/nodes", 5)
    assert [c.kwargs["params"] for c in api.request.await_args_list] == [
        dict(offset=start, limit=GRID_SIZE, parent_id=5) for start in (0, 24)]


async def test_capacity_distinguishes_free_places_from_placement_status():
    from frontend.webui.physical_space_capacity import placement, proportions

    node = dict(space_type="room", levels=["site", "room", "slot"], publication="draft")
    empty = dict(terminal_count=10, slot_count=10, occupied=0, reserved=0, available=10)
    assert placement(node, empty)[1] == space_text("ineligible")
    node.update(publication="published")
    assert placement(node, empty)[1] == space_text("slots_only")
    assert placement(node, {})[1] == space_text("unknown")
    assert placement(node, dict(empty, reserved=10, available=0))[2] == space_text("slots_in_use")
    node.update(space_type="slot")
    assert placement(node, dict(empty, slot_count=1, terminal_count=1, available=1))[1] == space_text("eligible")
    node.update(space_type="room", levels=["site", "room"], terminal_limit=4)
    assert proportions(node, dict(terminal_count=2, occupied=2, reserved=1, available=6)) == (8, (2, 0, 6))


@pytest.mark.parametrize("level", LEVELS)
async def test_capacity_illustrates_the_selected_level_and_only_visible_occupancy(user, level):
    from frontend.webui.physical_space_capacity import capacity

    view = {}
    counts = dict(terminal_count=1, slot_count=1, occupied=0, reserved=1, available=0, full=False)

    @ui.page("/capacity-picture")
    def page():
        view["show"] = capacity(dict(counts, space_type=level, levels=LEVELS, publication="published"))

    await user.open("/capacity-picture")
    picture, = [e for e in user.find(ui.icon).elements if "data-space-illustration" in e.props]
    fixed = level in ("site", "building", "floor")
    path = "/static/physical-spaces/" + ("wizard.svg" if level in ("building", "floor") else "capacity.svg")
    base = f"svguse:{path}#{level}"
    unoccupied = base if fixed else base + "-empty"
    assert picture.name == unoccupied + "|0 0 116 94"
    with user:
        view["show"](dict(counts, occupied=1, full=True))
        assert picture.name == base + "|0 0 116 94"
        view["show"](dict(counts, occupied=None, reserved=None, available=None, full=None))
        assert picture.name == unoccupied + "|0 0 116 94"


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_box_home_removal_requires_an_explanation(user, language):
    from frontend.webui import physical_location_views as view
    from frontend.webui.physical_location_controls import box_placement_dialog

    movement_language(language)
    api = AsyncMock()
    finished = asyncio.Event()
    api.request.side_effect = [
        dict(version=1, review_token="token", affected_members=0, members=[],
             packed=0, prior_homes=0, replaced_homes=0, assigned_address=None, current_address=None),
        {},
    ]

    @ui.page("/clear-home")
    def page():
        movement_language(language)
        ui.button("Open", on_click=lambda: box_placement_dialog(
            api, dict(id=2, code="BX000002", assigned_space_id=9, assigned_address="AW/SH"),
            str, AsyncMock(side_effect=finished.set)))

    await user.open("/clear-home")
    user.find(kind=ui.button, content="Open").click()
    await user.should_see(space_text("loc_how"))
    user.find(kind=ui.button, content=space_text("clear_location") + " · " + view.caption("assigned")).click()
    user.find(kind=ui.button, content=space_text("loc_review")).click()
    await user.should_see(kind=ui.textarea)
    note, = user.find(kind=ui.textarea).elements
    save = next(e for e in user.find(ui.button).elements if "data-placement-save" in e.props)
    assert note.props["aria-required"] and not save.enabled
    note.value = "  "
    assert not save.enabled
    note.value = "تحرير الحجز" if language == "ar" else "Release reservation"
    assert save.enabled
    save.mark("save")
    user.find(marker="save").click()
    await asyncio.wait_for(finished.wait(), timeout=2)
    assert api.request.await_args.kwargs["json"] == dict(
        assigned_space_id=None, reason=note.value, review_token="token")


@pytest.mark.parametrize("mode,old_home", [
    ("temporary", "OLD/SH01"),
    ("permanent", "OLD/SH01"),
    ("permanent", None),
    ("permanent", "AW/SL01"),
])
async def test_box_placement_requires_review_and_physical_confirmation(user, mode, old_home):
    from frontend.webui.physical_location_controls import box_placement_dialog

    api = AsyncMock()
    saved = asyncio.Event()
    box = dict(id=2, code="BX000002")
    target = dict(
        id=42,
        code="SL01",
        name="Slot 1",
        site_name="Archive",
        address="AW/SL01",
        is_terminal=True,
        space_type="slot",
        box_usage="required",
        ceiling="TS",
    )
    replaced = mode == "permanent" and old_home not in (None, target["address"])
    count = 1 if old_home else 4
    impact = dict(
        version=7,
        review_token="approval",
        packed=count,
        affected_members=count,
        prior_homes=int(bool(old_home)),
        replaced_homes=int(replaced),
        current_address="AW/SL01",
        assigned_address="AW/SL01" if mode == "permanent" else None,
        members=[dict(present=True, code=f"AG{i}", old_address=old_home) for i in range(count)],
    )
    api.request.side_effect = [impact, impact, {}]

    @ui.page("/review-placement")
    def page():
        ui.button(
            "Open",
            on_click=lambda: box_placement_dialog(
                api,
                box,
                str,
                AsyncMock(side_effect=saved.set),
                destination=target,
                members=dict(packed_count=count, reserved_count=int(bool(old_home))),
            ),
        )

    await user.open("/review-placement")
    user.find(kind=ui.button, content="Open").click()
    await user.should_see("AW/SL01")
    with user:
        buttons = {b.props.get("data-placement-mode"): b for b in user.find(ui.button).elements}
        assert buttons["temporary"].props["aria-checked"] == "true"
        assert buttons["permanent"].props["aria-checked"] == "false"
        buttons[mode].mark("mode")
    user.find(marker="mode").click()
    await user.should_not_see(space_text("loc_replace"))
    assert buttons[mode].props["aria-checked"] == "true"
    await user.should_not_see(kind=ui.textarea)
    user.find(kind=ui.button, content=space_text("loc_review")).click()
    await user.should_see(space_text("loc_proposed"))
    await user.should_see(space_text("loc_new_home"))
    if replaced:
        await user.should_see(space_text("loc_replace"))
        assert not user.find(kind=ui.textarea).elements.pop().props.get("aria-required")
    else:
        await user.should_not_see(space_text("loc_replace"))
        await user.should_not_see(kind=ui.textarea)
    rows = [e for e in user.client.elements.values() if "data-placement-member" in e.props]
    assert len(rows) == count
    for row in rows:
        for field, value in (
            ("data-existing-home", old_home or space_text("holdings_unassigned")),
            ("data-new-home", old_home if mode == "temporary" else target["address"]),
        ):
            cell = next(e for e in row.descendants() if field in e.props)
            assert any(e.text == value for e in cell.descendants() if isinstance(e, ui.label))
    save = next(e for e in user.find(ui.button).elements if "data-placement-save" in e.props)
    assert not save.enabled
    user.find(kind=ui.checkbox).click()
    assert save.enabled
    user.find(kind=ui.button, content=space_text("loc_back")).click()
    await user.should_see(space_text("loc_how"))
    user.find(kind=ui.button, content=space_text("loc_review")).click()
    await user.should_see(space_text("loc_proposed"))
    assert not save.enabled
    user.find(kind=ui.checkbox).click()
    assert save.enabled
    save.mark("save")
    user.find(marker="save").click()
    await asyncio.wait_for(saved.wait(), timeout=2)
    review, repeat, commit = api.request.await_args_list
    assert review == repeat
    payload = review.kwargs["json"]
    assert "reason" not in payload
    assert payload["placement_mode"] == mode
    assert (payload.get("assigned_space_id") == 42) == (mode == "permanent")
    assert commit.kwargs["json"] == dict(payload, physical_confirmed=True, review_token="approval")
    assert commit.kwargs["headers"]["If-Match"] == "7"


@pytest.mark.parametrize("mode", ["temporary", "permanent", "home"])
async def test_placement_compares_restricted_and_unassigned_homes(user, mode):
    from frontend.webui.box_placement_dialog import member_list

    @ui.page("/placement-members")
    def page():
        member_list([
            dict(code="A", present=mode == "temporary", restricted=True, old_address="PRIVATE/01"),
            dict(code="B", present=True, old_address=None),
        ], mode=mode, assigned_address="NEW/SL01")

    await user.open("/placement-members")
    await user.should_see(space_text("holdings_restricted"))
    await user.should_not_see("PRIVATE/01")
    cells = [e for e in user.client.elements.values() if "data-new-home" in e.props]
    values = [list(cell.descendants())[-1].text for cell in cells]
    if mode == "temporary":
        assert values == [space_text("holdings_restricted"), space_text("holdings_unassigned")]
    else:
        await user.should_see(space_text("loc_away"))
        assert values == ["NEW/SL01", "NEW/SL01"]


async def test_pack_from_assigned_changes_current_only_and_keeps_search_page(user):
    api = AsyncMock()
    controls = {}
    box = dict(id=5, code="BX000005", address=None, space_id=None, can_place=True)

    def reply(method, path, params):
        if path.endswith("/box-registration-options") or path.endswith("/placement-options"):
            return dict(items=[], has_more=False)
        result = dict(
            box, external_reference="Last" if params.get("offset") else "Filtered" if params.get("q") else "First"
        )
        return dict(
            items=[dict(result, restriction="no_box_home" if params["side"] == "assigned" else None)],
            has_more=not params.get("offset"),
        )

    api.request.side_effect = reply

    @ui.page("/pack-from-assigned")
    def page():
        with ui.column() as form:
            controls.update(
                movement_fields(
                    api, dict(id=15, assigned_space_id=9, assigned_address="Old/SH"), unit=True, error_text=str
                )
            )
        next(e for e in form.descendants() if e.props.get("data-location-picker") == "assigned-space").mark("open")

    await user.open("/pack-from-assigned")
    user.find(marker="open").click()
    await user.should_see(kind=ui.tabs)
    with user:
        next(iter(user.find(ui.tabs).elements)).set_value("box")
    await user.should_see("BX000005")
    user.find(kind=ui.input, content=space_text("loc_box_query")).type("BX000")
    user.find(kind=ui.button, content=space_text("find_location")).click()
    await user.should_see("Filtered")
    user.find(kind=ui.input, content=space_text("loc_box_query")).type("9")
    with user:
        next(e for e in user.find(ui.button).elements if e.props.get("aria-label") == space_text("next")).mark(
            "next-page"
        )
    user.find(marker="next-page").click()
    await user.should_see("Last")
    changed = asyncio.Event()
    controls["current_box_id"].on_value_change(changed.set)
    user.find(kind=ui.button, content=space_text("loc_select_box")).click()
    await asyncio.wait_for(changed.wait(), timeout=2)
    assert not any(dialog.value for dialog in user.find(ui.dialog).elements)
    assert controls["current_box_id"].value == 5 and controls["current_space_id"].value is None
    assert controls["assigned_space_id"].value == 9 and controls["assigned_box_id"].value is None
    assert any(
        call.kwargs["params"].get("offset") == 4 and call.kwargs["params"]["q"] == "BX000"
        for call in api.request.await_args_list
    )
    assert all(call.args[0] == "GET" for call in api.request.await_args_list)


async def test_home_picker_keeps_this_box_slot_and_blocks_a_different_box(user):
    from frontend.webui.aggregation_location_picker import choose_placement

    api = AsyncMock()
    selected = asyncio.get_running_loop().create_future()
    box = dict(id=2, code="BX000002", current_space_id=42)
    site = dict(
        id=1,
        code="AW",
        name="Archive",
        address="AW",
        is_terminal=False,
        space_type="site",
        child_type="slot",
        child_count=2,
        box_usage="required",
        ceiling="TS",
    )
    own = dict(
        id=42,
        code="SL01",
        name="Slot 1",
        address="AW/SL01",
        is_terminal=True,
        space_type="slot",
        available=0,
        slot_box=None,
        active=True,
        box_usage="required",
        ceiling="TS",
    )
    other = dict(own, id=43, code="SL02", name="Slot 2", address="AW/SL02", slot_box="BX000003")
    api.request.side_effect = [dict(items=[site], has_more=False), dict(items=[own, other], has_more=False)]

    @ui.page("/assign-box-home")
    def page():
        async def open_picker():
            await choose_placement(
                api,
                "Assigned location",
                {"side": "assigned"},
                box,
                None,
                selected.set_result,
                str,
                destination_box=box,
            )

        ui.button("Open", on_click=open_picker)

    def choice(label):
        return next(b for b in user.find(ui.button).elements if b.props.get("aria-label") == label)

    await user.open("/assign-box-home")
    user.find(kind=ui.button, content="Open").click()
    await user.should_see("Archive")
    choice("AW · Archive").mark("site")
    user.find(marker="site").click()
    await user.should_see("SL02")
    assert not choice("SL02 · Slot 2").enabled
    choice("SL01 · Slot 1").mark("own")
    user.find(marker="own").click()
    await user.should_see("AW/SL01")
    assert not selected.done()
    user.find(kind=ui.button, content=space_text("loc_use")).click()
    assert await asyncio.wait_for(selected, timeout=2) == own
    assert [call.kwargs["params"]["limit"] for call in api.request.await_args_list] == [6, 12]
