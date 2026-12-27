"""Check staged choices and late replies in the read-only space picker."""
import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.advanced_search_spaces import BASE, PAGE_SIZE, render_space_condition
from frontend.webui.physical_space_messages import space_text as t


pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.asyncio


def click(user, attribute, index=0):
    buttons = [e for e in user.client.elements.values() if isinstance(e, ui.button) and attribute in e.props]
    buttons[index].mark("action")
    user.find(marker="action").click()
    buttons[index].mark()


def branch(key, address, kind="shelf"):
    return {"id": key, "name": "Archive " + address, "full_address": address, "space_type": kind,
            "levels": ["site", "shelf"]}


async def test_space_list_loads_one_branch_and_waits_for_confirmation(user):
    node = {"field": "effective_assigned_location", "operator": "in", "value": []}
    changed = Mock()
    api = Mock(request=AsyncMock(side_effect=[
        {"items": [branch(5, "A", "site")], "has_more": False},
        {"items": [branch(6, "A/S1"), branch(7, "A/S2")], "has_more": False},
    ]))

    @ui.page("/location-list")
    def page():
        render_space_condition(api, node, changed, str, lambda: True)

    await user.open("/location-list")
    api.request.assert_not_awaited()
    click(user, "data-browse-spaces")
    await user.should_see("Archive A")
    click(user, "data-space-option")
    await user.should_see("Archive A/S1")
    assert api.request.await_args_list[-1].args == ("GET", BASE + "/nodes")
    assert api.request.await_args_list[-1].kwargs["params"] == {"limit": PAGE_SIZE, "offset": 0, "parent_id": 5}
    click(user, "data-space-option")
    click(user, "data-space-option", 1)
    assert node["value"] == []
    changed.assert_not_called()
    click(user, "data-apply-spaces")
    await user.should_see("+1")
    assert node["value"] == [6, 7]
    changed.assert_called_once()
    click(user, "data-clear-space")
    assert node["value"] == []


async def test_cancel_discards_changes_to_a_saved_selection(user):
    node = {"field": "effective_current_location", "operator": "in", "value": [6]}
    changed = Mock()
    api = Mock(request=AsyncMock(side_effect=[
        {"items": [{"id": 6, "address": "A/S1"}]},
        {"items": [branch(5, "A", "site")], "has_more": False},
        {"items": [branch(6, "A/S1"), branch(7, "A/S2")], "has_more": False},
    ]))

    @ui.page("/location-cancel")
    def page():
        render_space_condition(api, node, changed, str, lambda: True)

    await user.open("/location-cancel")
    await user.should_see("A/S1")
    click(user, "data-browse-spaces")
    await user.should_see("Archive A")
    click(user, "data-space-option")
    await user.should_see("Archive A/S2")
    click(user, "data-space-option")
    click(user, "data-space-option", 1)
    click(user, "data-cancel-spaces")
    await user.should_see("A/S1")
    assert node["value"] == [6]
    changed.assert_not_called()


async def test_earlier_address_reply_cannot_restore_a_cleared_condition(user):
    started, finish = asyncio.Event(), asyncio.Event()

    async def restore(method, path, params):
        assert (method, path) == ("GET", BASE + "/addresses")
        assert params["space_id"] == list(range(1, 101))
        started.set()
        await finish.wait()
        return {"items": [{"id": 1, "address": "A/S1"}]}

    node = {"field": "effective_current_location", "operator": "not_in", "value": list(range(1, 101))}
    api = Mock(request=AsyncMock(side_effect=restore))

    @ui.page("/location-restore")
    def page():
        render_space_condition(api, node, lambda: None, str, lambda: True)

    await user.open("/location-restore")
    await asyncio.wait_for(started.wait(), 2)
    click(user, "data-clear-space")
    finish.set()
    await asyncio.sleep(0)
    await user.should_see(t("browse_locations"))
    assert node["value"] == []
    api.request.assert_awaited_once()
