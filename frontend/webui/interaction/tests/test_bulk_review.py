"""Exercise the review without a database. The server supplies a single fixed proposal."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.i18n_catalogue import set_active_messages
from frontend.webui.locale_services import set_locale_context
from frontend.webui.physical_bulk_form import BulkAssignment
from frontend.webui.physical_space_messages import space_text as t

pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.asyncio


def fixture(count, mode):
    items, spaces = [], []
    for i in range(1, count + 1):
        before = dict(current_address=f"ST/R1/S{i}", current_space_id=i,
                      assigned_address=f"ST/R1/S{i}", assigned_space_id=i)
        after = before.copy()
        for side in ("assigned", "current"):
            if mode == "move" and side == "assigned" or mode == "home" and side == "current":
                continue
            after.update({side + "_address": f"ST/R2/S{i}", side + "_space_id": 100 + i})
        items.append(dict(kind="box", code=f"BX{i:06}", id=i, before=before, after=after))
        for k in range(4):
            records = [dict(number=f"D{j}", title=f"Title {j}", entity_type="record") for j in range(7)]
            items.append(dict(kind="aggregation", id=i * 10 + k, code=f"AG-{i}-{k}",
                              before=dict(before, current_box_id=i, assigned_box_id=i),
                              after=dict(after, current_box_id=i, assigned_box_id=i),
                              inherited=records, inherited_count=7))
        for space, room in ((i, "R1"), (i + 100, "R2")):
            values = dict(id=space, occupied=int(room == "R1"), reserved=int(room == "R1"), available=int(room == "R2"))
            changed = dict(values)
            if mode != "home":
                changed["occupied"] = int(room == "R2")
            if mode != "move":
                changed["reserved"] = int(room == "R2")
            changed["available"] = int(not (changed["occupied"] or changed["reserved"]))
            spaces.append(dict(address=f"ST/{room}/S{i}", before=values, after=changed))
    return dict(mode=mode, lines=[dict(level="slot",limit=1)]*count, review_token="immutable-preview", count=len(items), items=items, spaces=spaces)


async def open_review(user, language, strategy, result, *, retry=False):
    api = AsyncMock()
    responses = [result]
    if retry:
        responses.append(ApiError(503, "Please retry"))
    api.request.side_effect = [*responses, {"id": 7, "count": len(result["items"])}]
    saved = asyncio.Event()
    site = dict(code="ST", id=1, levels=["site", "room", "slot"], name="Archive")
    browser = SimpleNamespace(api=api, bind_selector=lambda *a, **kw: None, pages={None: (0, dict(items=[site]))}, error_text=str,
                              current=lambda _: True, moves=AsyncMock(side_effect=lambda: saved.set()), workspace_view="moves",
                              order_list=SimpleNamespace(work=AsyncMock()), details=AsyncMock(side_effect=lambda _: saved.set()))

    @ui.page("/bulk-review")
    def page():
        set_locale_context(language, "Asia/Dubai")
        if language == "ar":
            data = json.loads((Path(__file__).parents[2] / "i18n/messages.ar.generated.json").read_text())
            set_active_messages({r["message_key"]: r["translated_text"] for r in data["items"]})
        form = BulkAssignment(browser, dict(site_id=1, id=2, space_type="room", full_address="ST/R1", name="Room 1"), 1)
        form.draft.mode = result["mode"]
        form.draft.set_destination(dict(id=3, name="Room 2", address="ST/R2", is_terminal=False, space_type="room"))
        form.draft.strategy = strategy
        ui.button("Open", on_click=form.open)

    await user.open("/bulk-review")

    def text(key, **values):
        with user:
            return t(key, **values)

    def click(text):
        matches = user.find(kind=ui.button, content=text).elements
        target, = [button for button in matches if button.text == text]
        target.mark("target")
        user.find(marker="target", kind=ui.button, content=text).click()

    def controls(attr):
        return [e for e in user.client.elements.values() if attr in e.props and not e.is_deleted]

    click("Open")
    await user.should_see(text("review_move"))
    click(text("review_move"))
    await user.should_see("BX000001")
    return api, saved, text, click, controls


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("strategy", ["relative", "available"])
@pytest.mark.parametrize(("count", "mode"), [(1, "home"), (2, "relocate"), (10, "move"), (20, "move")])
async def test_browse_then_confirm_original_group(user, language, strategy, count, mode):
    result = fixture(count, mode)
    api, saved, text, click, controls = await open_review(user, language, strategy, result)
    assert len(controls("data-review-row")) == min(count, 5)
    save, = controls("data-review-confirm")
    assert save.enabled
    if mode != "home":
        assert save.text == text("mo_inspect")
    if count > 5:
        for page_number in range(2, count // 5 + 1):
            click(str(page_number))
            await user.should_see(f"BX{page_number*5:06}")
        await user.should_not_see("BX000001")
    user.find(kind=ui.button, content=text("bulk_review_slots") + f" ({count * 2})").click()
    await user.should_see(text("bulk_review_source"))
    assert not save.parent_slot.parent.visible
    click(text("bulk_review_all_boxes"))
    await user.should_see(f"BX{count:06}")
    controls("data-review-row")[-1].mark("last-box")
    user.find(marker="last-box").click()
    await user.should_see(f"ST/R2/S{count}")
    await user.should_see(f"AG-{count}-0")
    assert len(controls("data-review-aggregation")) == 4
    await user.should_not_see("Title 0")
    controls("data-review-aggregation")[0].mark("first-member")
    user.find(marker="first-member").click()
    await user.should_see("Title 0")
    await user.should_not_see("Title 6")
    click("2")
    await user.should_see("Title 6")
    click(text("bulk_review_all_boxes"))
    await user.should_see(f"BX{count:06}")
    assert api.request.await_count == 1
    click(save.text)
    if mode != "home":
        await user.should_see(text("mo_release"))
        click(text("mo_release"))
    await asyncio.wait_for(saved.wait(), timeout=3)
    preview, confirm = api.request.await_args_list
    assert confirm.args[1].endswith("/bulk/confirm" if mode=="home" else "/moves")
    assert preview.kwargs["json"]["placement"] == dict(strategy=strategy, destination_id=3)
    body = confirm.kwargs["json"]
    if mode != "home":
        assert body["release"] and body["trip_size"] == 5
        body = body["proposal"]
    assert body == dict(preview.kwargs["json"], review_token=result["review_token"])


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_separate_aggregation_partial_list_and_confirm_retry(user, language):
    result = fixture(1, "move")
    loose = result["items"][-1]
    for stage in ("before", "after"):
        loose[stage].update(current_box_id=None, assigned_box_id=None)
    loose["inherited_count"] = 80
    loose["inherited"][0]["entity_type"] = "aggregation"
    api, saved, text, click, controls = await open_review(user, language, "available", result, retry=True)
    box, aggregation = controls("data-review-row")
    assert box.props["data-review-row"] == "box"
    assert aggregation.props["data-review-row"] == "aggregation"
    aggregation.mark("loose-item")
    user.find(marker="loose-item").click()
    await user.should_see(text("bulk_review_item_index", number=2, count=2))
    toggle, = controls("data-review-aggregation")
    toggle.mark("effects")
    user.find(marker="effects").click()
    await user.should_see(text("movement_sample", shown=7, total=80))
    await user.should_see("Title 0")
    details, = [e for e in toggle.parent_slot.parent if isinstance(e, ui.column)]
    assert details.visible and toggle.props["aria-expanded"] == "true"
    user.find(marker="effects").click()
    assert not details.visible and toggle.props["aria-expanded"] == "false"
    click(text("bulk_review_all_items"))
    await user.should_see("BX000001")
    click(text("mo_inspect"))
    await user.should_see(text("mo_release"))
    click(text("mo_release"))
    await user.should_see("Please retry")
    click(text("mo_release"))
    await asyncio.wait_for(saved.wait(), timeout=3)
    preview, first, second = api.request.await_args_list
    assert first.kwargs["json"]["proposal"] == dict(preview.kwargs["json"], review_token=result["review_token"])
    assert first.kwargs["headers"]["Idempotency-Key"]
    assert first == second


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_held_destination_identifies_only_affected_box(user, language):
    result = fixture(2, "move")
    result["lines"] = [
        dict(kind="box", id=i, code=f"BX{i:06d}", level="slot", limit=1, destination=100+i, address=f"ST/R2/S{i}")
        for i in (1, 2)
    ]
    api, saved, text, click, controls = await open_review(user, language, "available", result)
    detail = dict(message_key="spaces.ui.mo_conflict", conflicts=[dict(kind="box", id=2, order_id=7)])
    api.request.side_effect = [ApiError(409, detail)]
    click(text("mo_inspect"))
    await user.should_see(text("mo_release"))
    click(text("mo_release"))
    await user.should_see(text("mo_conflict"))
    await user.should_see("MV-007")
    panel, = controls("data-order-conflicts")
    labels = {e.text for e in panel.descendants() if isinstance(e, ui.label)}
    assert {"BX000002", "ST/R2/S2", "MV-007"} <= labels
    assert labels.isdisjoint({"BX000001", "ST/R2/S1"})
    assert api.request.await_args.kwargs["json"]["reviewed"] == [
        dict(kind="box", id=i, destination_id=100+i) for i in (1, 2)
    ]
    click(text("bulk_assignment"))
    await user.should_see(text("review_move"))
    assert not saved.is_set()
