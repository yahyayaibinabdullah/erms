"""Check the space editor for each level and clear branches after a grant change."""
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.i18n_catalogue import render_message
from frontend.webui.physical_space_browser import SpaceBrowser
from frontend.webui.physical_space_dialogs import LEVELS
from frontend.webui.physical_space_messages import space_text


pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.asyncio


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
