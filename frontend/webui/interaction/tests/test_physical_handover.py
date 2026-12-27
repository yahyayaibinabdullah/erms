"""Check one identity verification for a complete delivery."""

from asyncio import sleep
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.interaction.tests.test_physical_request_groups import (
    request_language,
    unit,
)
from frontend.webui.physical_loan_dialogs import form
from frontend.webui.physical_request_group_views import batches, refs
from frontend.webui.physical_request_screen import actions
from frontend.webui.physical_request_views import tr
from frontend.webui.physical_space_messages import space_text as t

pytest_plugins = ["nicegui.testing.user_plugin"]


def in_transit(n):
    return dict(unit(n, "in_transit"), dispatched_at="2030-04-01T09:15:00Z")


def mount(rows, request, language, action="handover"):
    page = Mock(
        api=Mock(request=request),
        format_time=str,
        active=lambda: True,
        show_group=AsyncMock(),
    )
    page.table.load = AsyncMock()

    request_language(language)

    @ui.page("/delivery")
    def render():
        request_language(language)
        page.container = ui.column()
        form(page, rows, action, recipient=action in ("acknowledge", "non_receipt"))

    return page


def confirmation(user):
    return next(
        b
        for b in user.find(kind=ui.button).elements
        if "data-confirm-handling" in b.props
    )


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("original", [None, "Office 1"])
@pytest.mark.parametrize("change", ["cancel", "blank", "correct"])
async def test_edit_delivery_location_only_on_confirm(user, language, original, change):
    rows = [dict(in_transit(i), taken_to=original) for i in (1, 2)]
    request = AsyncMock()
    mount(rows, request, language)
    await user.open("/delivery")
    await user.should_see(tr("delivery_location"))
    await user.should_see(original or tr("receipt_none"))
    await user.should_not_see(tr("taken_to"))
    await user.should_not_see(kind=ui.textarea)
    (check,) = user.find(kind=ui.checkbox).elements
    check.set_value(True)
    user.find(marker="edit-location").click()
    await user.should_see(kind=ui.textarea)
    (field,) = user.find(kind=ui.textarea).elements
    assert field.value == (original or "")
    actual = "Room 3" if language == "en" else "القاعة ٣"
    field.set_value("  " if change == "blank" else " " + actual + " ")
    if change == "cancel":
        user.find(marker="cancel-location").click()
        await user.should_not_see(kind=ui.textarea)
        await user.should_see(original or tr("receipt_none"))
    assert check.value and confirmation(user).enabled and not request.called
    user.find(kind=ui.button, content=tr("group_handover")).click()
    await sleep(0)
    assert request.await_count == 1
    body = request.await_args.kwargs["json"]
    assert body["lines"] == refs(rows) and body["recipient_id"] == 7
    if change == "correct":
        assert body["taken_to"] == actual
    else:
        assert "taken_to" not in body


def test_different_dispatches_and_namesakes_are_separate():
    rows = [
        in_transit(1),
        in_transit(2),
        dict(in_transit(3), recipient_id=8),
        dict(in_transit(4), dispatched_at="2030-04-01T09:15:01Z"),
    ]
    deliveries = [
        [r["id"] for r in group]
        for op, group, _ in batches(rows, "staff", actions)
        if op == "handover"
    ]
    assert deliveries == [[1, 2], [3], [4]]


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("count", [1, 2, 3])
async def test_verify_once_for_a_manual_delivery(user, language, count):
    rows = [in_transit(n + 1) for n in range(count)]
    request = AsyncMock()
    page = mount(rows, request, language)
    await user.open("/delivery")
    await user.should_see(
        tr("handover_one", name="Employee")
        if count == 1
        else tr("handover_all", name="Employee", count=count)
    )
    for r in rows:
        await user.should_see(r["aggregation_number"])
    (check,) = user.find(kind=ui.checkbox).elements
    save = confirmation(user)
    assert not check.value and not save.enabled
    check.set_value(True)
    assert save.enabled
    check.set_value(False)
    assert not save.enabled and not request.called
    check.set_value(True)
    user.find(kind=ui.button, content=tr("group_handover")).click()
    await sleep(0)
    assert request.await_count == 1
    assert request.await_args.args[1].endswith("/44/handling")
    body = request.await_args.kwargs["json"]
    assert body["recipient_id"] == 7 and body["lines"] == refs(rows)
    assert body["action"] == "handover" and "reason" not in body
    page.table.load.assert_awaited_once()
    page.show_group.assert_awaited_once_with(44)


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_handover_selection_survives_twenty_pages_and_search(user, language):
    rows = [dict(in_transit(n + 1), taken_to="Room 4") for n in range(100)]
    saved = []

    async def read(method, path, json, **kwargs):
        assert method == "POST" and json["lines"] == refs(rows)
        if path.endswith("/handling"):
            saved.append(json)
            return {}
        assert path.endswith("/44/handover-items") and kwargs["_cancellable_read"]
        if json["offset"] is None:
            return dict(total=0, items=[])
        if json["q"] == "A-100":
            return dict(total=1, items=rows[-1:])
        if json["q"]:
            return dict(total=0, items=[])
        offset = json["offset"]
        return dict(total=100, items=rows[offset : offset + 5])

    request = AsyncMock(side_effect=read)
    mount(rows, request, language)
    await user.open("/delivery")
    await user.should_see(tr("ext_view", count=100))
    await user.should_see("Room 4")
    await user.should_not_see("Document 1")
    (check,) = user.find(kind=ui.checkbox).elements
    check.set_value(True)
    user.find(marker="edit-location").click()
    await user.should_see(kind=ui.textarea)
    (place,) = user.find(kind=ui.textarea).elements
    place.set_value("Room 5")
    user.find(kind=ui.button, content=tr("ext_view", count=100)).click()
    for n in range(1, 21):
        await user.should_see(tr("ext_page", page=n, pages=20))
        await user.should_see("Document " + str(n * 5))
        assert request.await_args.kwargs["json"]["offset"] == (n - 1) * 5
        if n != 20:
            user.find(marker="extension-next").click()
    search = next(
        i
        for i in user.find(kind=ui.input).elements
        if "data-handover-search" in i.props
    )
    search.set_value("absent")
    await user.should_see(tr("ext_empty"))
    search.set_value("A-100")
    await user.should_see("Document 100")
    assert request.await_args.kwargs["json"]["offset"] == 0
    assert check.value and confirmation(user).enabled
    user.find(kind=ui.button, content=tr("group_handover")).click()
    await sleep(0)
    assert (
        len(saved) == 1
        and saved[0]["recipient_id"] == 7
        and saved[0]["taken_to"] == "Room 5"
        and saved[0]["lines"] == refs(rows)
    )


async def test_preview_failure_blocks_confirmation(user):
    request = AsyncMock(
        side_effect=[
            ApiError(412, {"code": "request_changed"}),
            dict(total=0, items=[]),
        ]
    )
    mount([in_transit(i) for i in range(1, 5)], request, "en")
    await user.open("/delivery")
    await user.should_see(t("request_changed"))
    (check,) = user.find(kind=ui.checkbox).elements
    check.set_value(True)
    assert not confirmation(user).enabled
    user.find(kind=ui.button, content=t("pack_retry")).click()
    await user.should_not_see(t("request_changed"))
    assert confirmation(user).enabled


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_recipient_badge_does_not_replace_item_or_worker_scans(user, language):
    rows = [in_transit(1), in_transit(2)]
    lines = [
        dict(r, scanned=(r["id"] == 1), space_id=None, box_id=None) for r in refs(rows)
    ]
    request = AsyncMock(
        return_value=dict(
            id="test", version=5, step="items", lines=lines, recipient_verified=True
        )
    )
    mount(rows, request, language)
    await user.open("/delivery")
    user.find(kind=ui.button, content=tr("use_scanner")).click()
    await user.should_see("1 / 2")
    await user.should_see(t("scan_found"))
    await user.should_see(t("scan_unscanned"))
    (check,) = user.find(kind=ui.checkbox).elements
    assert check.value and not check.enabled and not confirmation(user).enabled
    assert request.await_args.kwargs["json"] == dict(
        action="handover", lines=refs(rows)
    )


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("action", ["acknowledge", "non_receipt", "resend_ack", "redeliver"])
@pytest.mark.parametrize("count", [1, 2, 100])
async def test_delivery_response(user, language, action, count):
    personal = action in ("acknowledge", "non_receipt")
    state = "awaiting_acknowledgement" if personal else "delivery_disputed"
    rows = [dict(in_transit(i), state=state, is_recipient=personal) for i in range(1, count + 1)]
    saved = []

    async def record(method, path, json, **kwargs):
        assert method == "POST" and json["lines"] == refs(rows)
        assert json["action"] == action
        if path.endswith("/44/handover-items"):
            offset = json["offset"]
            return dict(total=count, items=rows[offset:offset + 5]) if offset is not None else dict(total=0, items=[])
        assert path.endswith("/44/recipient" if personal else "/44/handling")
        saved.append(json)
        return {}

    mount(rows, AsyncMock(side_effect=record), language, action)
    await user.open("/delivery")
    assert not confirmation(user).enabled
    if count == 100:
        await user.should_see(tr("ext_view", count=100))
        user.find(kind=ui.button, content=tr("ext_view", count=100)).click()
        await user.should_see(tr("ext_page", page=1, pages=20))
        user.find(marker="extension-next").click()
        await user.should_see("Document 10")
    if action == "acknowledge":
        (check,) = user.find(kind=ui.checkbox).elements
        check.set_value(True)
    else:
        fields = user.find(kind=ui.textarea).elements
        assert len(fields) == (2 if action == "redeliver" else 1)
        for control in fields:
            control.set_value("Check the desk" if language == "en" else "تحقق من المكتب")
    assert confirmation(user).enabled
    user.find(kind=ui.button, content=tr("group_acknowledge" if action == "acknowledge" else action)).click()
    await sleep(0)
    assert len(saved) == 1 and bool(saved[0].get("reason")) == (action != "acknowledge")


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("action", ["acknowledge", "non_receipt"])
async def test_busy_receipt_keeps_the_original_command(user, language, action):
    rows = [dict(in_transit(i), state="awaiting_acknowledgement", is_recipient=True) for i in (1, 2)]
    request = AsyncMock(side_effect=[ApiError(409, {"code": "request_busy"}), {}])
    page = mount(rows, request, language, action)
    await user.open("/delivery")
    if action == "acknowledge":
        (control,) = user.find(kind=ui.checkbox).elements
        control.set_value(True)
    else:
        (control,) = user.find(kind=ui.textarea).elements
        control.set_value("Both folders are missing" if language == "en" else "لم أستلم أيًا من الملفين")
    label = tr("group_acknowledge" if action == "acknowledge" else action)
    user.find(kind=ui.button, content=label).click()
    await user.should_see(t("request_busy"))
    await user.should_not_see(t("request_changed"))
    assert control.value and confirmation(user).enabled
    page.table.load.assert_not_awaited()
    user.find(kind=ui.button, content=label).click()
    await sleep(0)
    first, second = request.await_args_list
    assert first.kwargs["json"] == second.kwargs["json"]
    assert first.kwargs["json"]["lines"] == refs(rows)
    page.table.load.assert_awaited_once()
