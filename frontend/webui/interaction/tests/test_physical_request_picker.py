"""Check selection changes while a physical request is open."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.locale_services import set_locale_context
from frontend.webui.physical_request_picker import Picker, Selection
from frontend.webui.physical_request_screen import Requests
from frontend.webui.physical_request_views import tr
from frontend.webui.physical_request_wizard import request_form

pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("state", ["submitted", "approved"])
async def test_amendment_keeps_recipient_and_item(user, state):
    line = dict(
        state=state,
        aggregation_id=12,
        title="Signed contracts",
        aggregation_number="AW-12",
        recipient_id=42,
        recipient="Other worker",
        starts_at="2030-04-01T09:00Z",
        ends_at="2030-04-01T12:00Z",
        return_at="2030-04-03T09:00Z",
    )
    request = AsyncMock(return_value={"eligible": True})

    @ui.page("/amend-physical")
    def page():
        set_locale_context("en", "Asia/Dubai")
        with ui.column() as container:
            screen = Requests(
                Mock(request=request),
                container,
                lambda: True,
                None,
                str,
                str,
                set(),
                dict(id=7, name="Requester"),
                None,
                None,
            )
            ui.button("Open amendment", on_click=lambda: request_form(screen, line))

    await user.open("/amend-physical")
    user.find(kind=ui.button, content="Open amendment").click()
    await user.should_see("Other worker")
    await user.should_see("Signed contracts")
    user.find(kind=ui.button, content=tr("continue")).click()
    await user.should_see(tr("review_request"))
    if state == "approved":
        await user.should_see(tr("why_amend"))
    else:
        await user.should_not_see(kind=ui.textarea)
    request.assert_awaited_once_with(
        "POST",
        "/api/v1/physical-requests/check-selection",
        json={"aggregation_ids": [12], "recipient_id": 42},
    )


async def test_late_results_do_not_replace_selection(user):
    waiting, release = asyncio.Event(), asyncio.Event()
    first = dict(id=1, title="Old result", aggregation_number="A-1")
    second = dict(id=2, title="Selected archive", aggregation_number="A-2")

    async def load(*args, **kwargs):
        waiting.set()
        await release.wait()
        return dict(items=[first], has_more=False, total=1)

    @ui.page("/request-choices")
    def page():
        nonlocal picker
        screen = Mock(api=Mock(request=load), privileges=set())
        picker = Picker(screen, lambda: True, "items", [], single=False)

    picker = None
    await user.open("/request-choices")
    with user:
        task = asyncio.create_task(picker.search())
        await asyncio.wait_for(waiting.wait(), 2)
        picker.choose(second)
        release.set()
        await task
        changes = Selection(picker)
        changes.toggle(first, lambda: None)
        assert list(changes.pending) == [2, 1]
        assert list(picker.selected) == [2]
        assert not picker.results.visible
    await user.should_see("Selected archive")
    await user.should_not_see("Old result")


async def test_changed_items_invalidate_recipient_results(user):
    first = dict(id=11, title="Signed order", aggregation_number="AW-11")
    second = dict(id=17, title="Contract", aggregation_number="AW-17")
    person = dict(id=7, name="Test worker", email="worker@test.invalid")
    request = AsyncMock(return_value=dict(items=[person], total=1, has_more=False))
    items = recipient = None

    @ui.page("/request-eligibility")
    def page():
        nonlocal items, recipient
        screen = Mock(api=Mock(request=request), privileges=set(), user=person)
        items = Picker(screen, lambda: True, "items", [first], single=False)
        recipient = Picker(screen, lambda: True, "recipients", [], items=items)

    await user.open("/request-eligibility")
    with user:
        await recipient.search()
        assert recipient.results.visible
        assert request.await_args.kwargs["params"]["aggregation_ids"] == [11]
        items.choose(second)
        assert not recipient.results.visible
        await recipient.search()
        assert request.await_args.kwargs["params"]["aggregation_ids"] == [11, 17]
