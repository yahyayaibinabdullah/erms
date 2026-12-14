"""Check the space editors, location choices, and access to branches."""
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.i18n_catalogue import render_message, set_active_messages
from frontend.webui.physical_location_controls import movement_fields
from frontend.webui.physical_space_browser import SpaceBrowser
from frontend.webui.physical_space_dialogs import LEVELS
from frontend.webui.physical_space_messages import space_text


pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("has_parent", [True, False])
async def test_location_choice_explains_what_clearing_changes(user, language, has_parent):
    api = AsyncMock()
    api.request.return_value = {"items": [], "has_more": False}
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
    if has_parent:
        await user.should_see(kind=ui.label, content=assigned + " · Main / Shelf 7")
    else:
        await user.should_not_see(kind=ui.label, content=assigned)
    user.find(marker="pick-current-space").click()
    await user.should_see(kind=ui.button, content=current if has_parent else clear)
    await user.should_not_see(kind=ui.button, content=assigned)
    await user.should_not_see(kind=ui.button, content=clear if has_parent else current)
    user.find(kind=ui.button, content=current if has_parent else clear).click()
    assert controls["current_space_id"].value is None


@pytest.mark.parametrize("index", range(len(LEVELS)))
async def test_open_and_cancel_editor_from_node_actions(user, index):
    api = AsyncMock()
    site = index == 0

    @ui.page("/space-editor")
    def page():
        browser = SpaceBrowser(api, ui.column(), lambda: True, Mock(), str, str, True, Mock())
        if site:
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
    user.find(kind=ui.button, content=render_message("common.action.cancel")).click()
    assert not dialog.value
    api.request.assert_not_awaited()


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


async def test_terminal_summary_shows_the_paged_holdings(user):
    api=AsyncMock()
    node={"id":7,"space_type":"slot","levels":["site","slot"]}
    api.get.return_value=node
    api.request.return_value={"items":[{"kind":"box","id":5,"code":"BX000005","present":True,"home":True},
                                      {"kind":"aggregation","id":10,"code":"FILE-12","present":True,"home":False}],"has_more":False}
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
    api.request.assert_awaited_once_with("GET","/api/v1/physical-spaces/nodes/7/holdings",params={"offset":0,"limit":50})
