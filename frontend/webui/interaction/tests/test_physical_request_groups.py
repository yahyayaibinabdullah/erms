"""Check the action counts and the picklist before a worker confirms a change."""

from asyncio import Event, wait_for
import json
from pathlib import Path
from unittest.mock import Mock, AsyncMock

import pytest
from nicegui import ui
from frontend.webui.locale_services import set_locale_context
from frontend.webui.physical_request_group_views import (
    group_dialog,
    batches,
    recipient_actions,
)
from frontend.webui.physical_request_screen import actions
from frontend.webui.physical_request_views import tr

pytest_plugins = ["nicegui.testing.user_plugin"]


def request_language(language):
    from frontend.webui.i18n_catalogue import set_active_messages

    set_locale_context(language, "Asia/Dubai")
    if language == "ar":
        path = Path(__file__).parents[2] / "i18n/messages.ar.generated.json"
        set_active_messages({r["message_key"]: r["translated_text"] for r in json.loads(path.read_text())["items"]})


def unit(n, state):
    return dict(
        id=n,
        request_id=44,
        version=2,
        state=state,
        action="review",
        title=f"Document {n}",
        aggregation_number=f"A-{n}",
        unit_code=f"A-{n}",
        site_name="Archive",
        site_id=2,
        purpose="Procurement audit",
        recipient="Employee",
        recipient_id=7,
        requester="Requester",
        starts_at="2030-04-01T09:00Z",
        ends_at="2030-04-01T10:00Z",
        return_at="2030-04-06T09:00Z",
        home_address="Site/A1",
        home_box=None,
        pick_address="Site/A1",
        pick_box=None,
        instructions="Desk 14",
        loan_days=4,
        own=False,
        manage=True,
        governance=False,
        decide=True,
        eligible=True,
        in_storage=True,
        participants_eligible=True,
        competing=False,
        proposed_start=None,
        requested_extension=None,
        can_fulfil=True,
        is_recipient=False,
        referred=False,
        recalled_at=None,
        next_action=None,
        dispatched_at=None,
        approved_days=4 if state == "approved" else None,
    )


def test_separate_actions():
    rows = [
        unit(1, "preparing"),
        unit(2, "preparing"),
        unit(3, "under_review"),
        unit(4, "approved"),
    ]
    rows[1]["recipient_id"] = 8
    groups = [
        (name, [r["id"] for r in items])
        for name, items, _ in batches(rows, "staff", actions)
    ]
    assert [r for op, r in groups if op == "dispatch"] == [[1], [2]]
    assert ("approve", [3]) in groups and ("pick", [4]) in groups
    assert not list(batches(rows, "mine", actions))
    recipient = unit(5, "in_transit")
    recipient["is_recipient"] = True
    for state in ("in_transit", "awaiting_acknowledgement"):
        recipient["state"] = state
        assert recipient_actions(recipient) == ["acknowledge", "non_receipt"]
    recipient["state"] = "delivery_disputed"
    assert recipient_actions(recipient) == []
    recipient["state"] = "on_loan"
    assert recipient_actions(recipient) == ["return_transit", "extend"]


@pytest.mark.asyncio
async def test_group_selection_and_pick(user, monkeypatch):
    rows = [unit(1, "approved"), unit(2, "approved"), unit(3, "under_review")]
    request = AsyncMock(return_value={"items": rows[:2]})
    page = Mock(
        inbox_link=None,
        api=Mock(request=request),
        format_time=str,
        active=lambda: True,
        user=dict(name="Worker"),
        show_group=AsyncMock(),
    )
    page.table.load = AsyncMock()
    done = Event()
    page.show_group.side_effect = lambda key: done.set()

    @ui.page("/groups")
    def show():
        set_locale_context("en", "Asia/Dubai")
        page.container = ui.column()
        group_dialog(page, dict(items=rows, total=3), actions, 0, None, "staff")

    await user.open("/groups")
    await user.should_see("Procurement audit")
    await user.should_see("Create picklist (2)")
    user.find(kind=ui.button, content=tr("group_clear")).click()
    await user.should_not_see("Create picklist (2)")
    user.find(kind=ui.button, content=tr("group_all")).click()
    await user.should_see("Create picklist (2)")
    user.find(kind=ui.button, content="Create picklist (2)").click()
    await user.should_see(tr("group_picklist"))
    request.return_value = dict(items=rows[:2], offset=0, matched=1)
    user.find(kind=ui.input, content=tr("group_scan")).type("A-1")
    user.find(kind=ui.button, content=tr("group_check")).click()
    await user.should_see("1 / 2")
    meter = user.find(kind=ui.linear_progress).elements.pop()
    assert meter.value == 0.5 and not list(meter)
    await user.should_not_see(kind=ui.textarea)

    async def render(script, *, timeout):
        # The background task must use the client that opened the dialog.
        assert ui.context.client is page.container.client
        return 1

    monkeypatch.setattr(ui, "run_javascript", render)
    request.return_value = b"%PDF-test"
    user.find(kind=ui.button, content=tr("pick_print_list")).click()
    await user.should_see(kind=ui.pagination)
    for key in ("pick_print", "pick_pdf"):
        buttons = user.find(kind=ui.button, content=tr(key)).elements
        assert [b.enabled for b in buttons if b.text == tr(key)] == [True]
    user.find(kind=ui.button, content=tr("group_picklist")).click()
    await user.should_see("1 / 2")
    user.find(kind=ui.button, content=tr("group_confirm_pick")).click()
    await wait_for(done.wait(), timeout=3)
    page.show_group.assert_awaited_once_with(44)
    assert request.await_args.kwargs["json"]["lines"] == [{"id": 1, "version": 2}]


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
async def test_picklist_loading_back_and_error(user, language, monkeypatch):
    from frontend.webui.api_client import ApiError
    from frontend.webui.physical_picklist import preview

    started, stopped = Event(), Event()

    async def request(*args, **kwargs):
        if started.is_set():
            raise ApiError(503, {"code": "req_pick_convert"})
        started.set()
        try:
            await Event().wait()
        finally:
            stopped.set()

    page = Mock(inbox_link=None, api=Mock(request=AsyncMock(side_effect=request)), active=lambda: True)
    rows = [unit(1, "approved"), unit(2, "approved")]
    render = AsyncMock()
    monkeypatch.setattr(ui, "run_javascript", render)
    request_language(language)

    @ui.page("/print")
    def show():
        request_language(language)
        page.container = ui.column()
        with ui.dialog() as parent, ui.card():
            button = ui.button("Open", on_click=lambda: preview(page, rows, parent, button))
        parent.open()

    await user.open("/print")
    user.find(kind=ui.button, content="Open").click()
    await wait_for(started.wait(), timeout=3)
    await user.should_see(tr("pick_preparing"))
    dialog = next(d for d in user.find(kind=ui.dialog).elements if d.parent_slot.parent is page.container)
    for key in ("pick_pdf", "pick_print"):
        assert not user.find(kind=ui.button, content=tr(key)).elements.pop().enabled
    user.find(kind=ui.button, content=tr("group_picklist")).click()
    await wait_for(stopped.wait(), timeout=3)
    # The simulator does not send the browser's hide event.
    assert not dialog.value
    dialog.delete()
    user.find(kind=ui.button, content="Open").click()
    await user.should_see(tr("pick_convert"))
    status = user.find(kind=ui.label, content=tr("pick_preparing")).elements.pop()
    assert not status.parent_slot.parent.visible
    assert page.api.request.await_count == 2
    render.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
async def test_cancel_review_restores_selection_and_page(user, language):
    rows = [unit(i, "submitted") for i in range(1, 51)]

    def load(method, path, params=None, json=None):
        assert method == "GET" and path.endswith("/groups/44")
        start = params["offset"]
        return dict(
            items=rows[start : start + params["limit"]], total=50, revision="v1"
        )

    req = AsyncMock(side_effect=load)
    page = Mock(inbox_link=None, api=Mock(request=req), format_time=str, active=lambda: True)

    @ui.page("/review")
    def show():
        set_locale_context(language, "Asia/Dubai")
        page.container = ui.column()
        data = dict(
            items=rows[:5],
            total=50,
            review_count=50,
            revision="v1",
            review_selection=rows,
        )
        group_dialog(page, data, actions, 0, None, "staff")

    await user.open("/review")

    def click(label):
        user.find(kind=ui.button, content=label).click()

    await user.should_see("Document 5")
    await user.should_not_see("Document 6")
    click(tr("review") + " (50)")
    assert req.await_count == 0
    await user.should_see(tr("approve") + " (50)")
    click(tr("reject") + " (50)")
    await user.should_see(kind=ui.textarea)
    reason = user.find(kind=ui.textarea)
    reason.type("One reason for the batch")
    user.find(kind=ui.pagination).elements.pop().value = 2
    await user.should_see("Document 6")
    assert (
        user.find(kind=ui.textarea).elements.pop().value == "One reason for the batch"
    )
    user.find(kind=ui.select).elements.pop().value = 10
    await user.should_see("Document 4")
    await user.should_see("Document 10")
    assert (
        user.find(kind=ui.textarea).elements.pop().value == "One reason for the batch"
    )
    click(tr("route_back"))
    master = next(
        b for b in user.find(kind=ui.checkbox).elements if "data-mark-page" in b.props
    )
    master.value = False
    await user.should_see(tr("approve") + " (40)")
    click(tr("review_all", count=50))
    await user.should_see(tr("approve") + " (50)")
    click(tr("group_clear"))
    click(tr("review_cancel"))
    await user.should_see(tr("review") + " (50)")
    await user.should_see("Document 1")
    await user.should_not_see("Document 6")
    await user.should_not_see(tr("under_review"))
    assert req.await_count == 2
    assert [call.kwargs["params"] for call in req.await_args_list] == [
        dict(scope="staff", limit=5, offset=5),
        dict(scope="staff", limit=10, offset=0),
    ]
    assert user.find(kind=ui.select).elements.pop().value == 5


@pytest.mark.asyncio
async def test_confirm_selection_once(user):
    rows = [unit(1, "submitted"), unit(2, "under_review")]
    request = AsyncMock(return_value=dict(line_ids=[1, 2]))
    done = Event()
    page = Mock(
        inbox_link=None,
        api=Mock(request=request),
        format_time=str,
        active=lambda: True,
        show_group=AsyncMock(side_effect=lambda *a, **kw: done.set()),
    )
    page.table.load = AsyncMock()

    @ui.page("/decide")
    def show():
        set_locale_context("en", "Asia/Dubai")
        page.container = ui.column()
        group_dialog(page, dict(items=rows, total=2), actions, 0, None, "staff")

    await user.open("/decide")
    user.find(kind=ui.button, content="Review selected (2)").click()
    user.find(kind=ui.button, content="Reject (2)").click()
    await user.should_see(tr("review_reason", count=2))
    assert not request.called
    user.find(kind=ui.textarea).type("No longer needed")
    user.find(kind=ui.button, content="Confirm rejection (2)").click()
    await wait_for(done.wait(), timeout=3)
    assert request.await_count == 1
    command = request.await_args.kwargs["json"]
    assert command["action"] == "reject" and command["begin_review"]
    assert command["reason"] == "No longer needed"
    assert command["lines"] == [dict(id=i, version=2) for i in (1, 2)]


@pytest.mark.asyncio
async def test_referral_rechecks_the_selected_people(user):
    rows = [unit(1, "submitted"), unit(2, "submitted")]
    updated = Event()

    async def route(method, path, params=None, json=None):
        if len(json["lines"]) == 1:
            updated.set()
        assert method == "POST" and path.endswith("/approvers")
        people = [
            dict(id=i, name="Person " + str(i), role="Manager")
            for i in range(1, 4 - len(json["lines"]))
        ]
        return dict(items=people, total=len(people), site_id=2)

    request = AsyncMock(side_effect=route)
    page = Mock(inbox_link=None, api=Mock(request=request), format_time=str, active=lambda: True)

    @ui.page("/route")
    def show():
        set_locale_context("en", "Asia/Dubai")
        page.container = ui.column()
        group_dialog(page, dict(items=rows, total=2), actions, 0, None, "staff")

    await user.open("/route")
    user.find(kind=ui.button, content="Start review (2)").click()
    user.find(kind=ui.button, content="Refer for approval (2)").click()
    await user.should_see("Person 1 · Manager")
    user.find(kind=ui.textarea).type("Please verify the date")
    item = next(
        x
        for x in user.find(kind=ui.checkbox).elements
        if x.props.get("aria-label") == "Document 2"
    )
    item.value = False
    await wait_for(updated.wait(), timeout=3)
    assert user.find(kind=ui.select).elements.pop().options[2] == "Person 2 · Manager"
    assert user.find(kind=ui.select).elements.pop().value == 1
    assert user.find(kind=ui.textarea).elements.pop().value == "Please verify the date"
    user.find(kind=ui.button, content="Cancel review").click()
    await user.should_see("Start review (2)")
    assert request.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("own", [False, True])
async def test_review_retry_retains_approval_terms_without_explanation(user, own):
    from frontend.webui.api_client import ApiError
    from frontend.webui.physical_request_screen import Requests
    from frontend.webui.physical_space_messages import space_text

    row = dict(unit(1, "submitted"), own=own, governance=own)
    done = Event()
    request = AsyncMock(
        side_effect=[ApiError(409, {"code": "request_overlap"}), dict(line_ids=[1])]
    )
    page = Mock(
        inbox_link=None,
        api=Mock(request=request),
        format_time=str,
        active=lambda: True,
        show=AsyncMock(side_effect=lambda *a, **kw: done.set()),
    )
    page.date_input = lambda *args, **kwargs: Requests.date_input(page, *args, **kwargs)
    page.table.load = AsyncMock()

    @ui.page("/retry")
    def show():
        set_locale_context("en", "Asia/Dubai")
        page.container = ui.column()
        group_dialog(
            page, dict(items=[row], total=1), actions, 0, None, "staff", from_item=True
        )

    await user.open("/retry")
    user.find(kind=ui.button, content=tr("approve")).click()
    await user.should_see(kind=ui.button, content=tr("review_confirm_approve"))
    await user.should_not_see(kind=ui.textarea)
    if own:
        await user.should_see(tr("self_request"))
    else:
        await user.should_not_see(tr("self_request"))
    terms = next(
        c
        for c in user.find(kind=ui.select).elements
        if "data-return-options" in c.props
    )
    terms.value = "fixed"
    user.find(kind=ui.button, content=tr("review_confirm_approve")).click()
    await user.should_see(space_text("request_overlap"))
    await user.should_not_see(kind=ui.textarea)
    user.find(kind=ui.button, content=tr("review_confirm_approve")).click()
    await wait_for(done.wait(), timeout=3)
    assert request.await_args_list[0] == request.await_args_list[1]
    assert "reason" not in request.await_args.kwargs["json"]
    assert (
        request.await_args.kwargs["json"]["approved_deadline"] == "2030-04-06T09:00:00Z"
    )


@pytest.mark.parametrize(
    ("minute", "issue"),
    [
        (-1, "pick_early"),
        (0, None),
        (60, None),
        (61, "pick_missed"),
        (120, "pick_return_passed"),
    ],
)
def test_dispatch_limits(minute, issue):
    from datetime import datetime, timedelta, timezone
    from frontend.webui.physical_dispatch_dates import dispatch_issue

    start = datetime(2026, 12, 22, 5, 9, tzinfo=timezone.utc)
    row = dict(
        starts_at="2026-12-22T09:09:00+04:00",
        ends_at="2026-12-22T10:09:00+04:00",
        approved_deadline="2026-12-22T11:09:00+04:00",
    )
    result = dispatch_issue(row, start + timedelta(minutes=minute))
    assert (result and result[0]) == issue


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("cause", [None, "dates_passed", "dates_missed", "mixed"])
@pytest.mark.parametrize("review_count", [0, 1, 2])
async def test_worker_sends_one_reason_and_local_dates(user, language, cause, review_count):
    from datetime import datetime, timezone
    from frontend.webui.physical_dispatch_dates import change_dates
    from frontend.webui.physical_request_screen import Requests

    rows = [unit(1, "preparing"), unit(2, "preparing")]
    for i, row in enumerate(rows):
        row["manage"] = i < review_count
    if cause:
        for row in rows:
            row.update(starts_at="2020-04-01T09:00Z", ends_at="2020-04-01T10:00Z")
        if cause in ("dates_passed", "mixed"):
            rows[0]["approved_deadline"] = "2020-04-03T09:00Z"
        if cause == "dates_passed":
            rows[1]["approved_deadline"] = "2020-04-04T09:00Z"
    done = Event()
    controls = {}
    request = AsyncMock(return_value={"line_ids": [1, 2]})
    page = Mock(inbox_link=None, api=Mock(request=request), format_time=str, active=lambda: True)
    page.table.load = AsyncMock(side_effect=lambda: done.set())

    def date_input(key, value, required):
        pair = Requests.date_input(page, key, value, required)
        controls[key] = pair[0]
        return pair

    page.date_input = date_input
    parent = Mock()

    request_language(language)

    @ui.page("/worker-dates")
    def show():
        request_language(language)
        page.container = ui.column()
        change_dates(page, rows, parent)

    await user.open("/worker-dates")
    send = tr(("pick_send", "mixed_send", "direct_send")[review_count])
    await user.should_see(send)
    hint = (tr("pick_hold"), tr("mixed_dates", count=1, total=2), tr("direct_dates"))
    await user.should_see(hint[review_count])
    submit = user.find(kind=ui.button, content=send)
    automatic = cause in ("dates_passed", "dates_missed")
    assert next(iter(submit.elements)).enabled == automatic
    if automatic:
        await user.should_see(tr(cause))
        await user.should_not_see(kind=ui.textarea)
    else:
        field = next(iter(user.find(kind=ui.textarea).elements))
        assert not field.value
        field.set_value(" ")
        assert not next(iter(submit.elements)).enabled
        field.set_value("")
    controls["starts_at"].value = "2030-04-02T13:00"
    controls["ends_at"].value = "2030-04-02T17:00"
    controls["return_at"].value = "2030-04-08T09:30"
    if not automatic:
        user.find(kind=ui.textarea).type("Delivery office closed")
    submit.click()
    await wait_for(done.wait(), timeout=3)
    parent.close.assert_called_once()
    request.assert_awaited_once()
    sent = request.await_args.kwargs["json"]
    assert sent["action"] == "request_dates"
    if automatic:
        assert "reason" not in sent
    else:
        assert sent["reason"] == "Delivery office closed"
    assert sent["lines"] == [{"id": 1, "version": 2}, {"id": 2, "version": 2}]
    start = datetime.fromisoformat(sent["window"]["starts_at"])
    assert start == datetime(2030, 4, 2, 9, tzinfo=timezone.utc)


def test_delivery_batches_and_permissions():
    rows = [unit(i, "preparing") for i in range(1, 5)]
    rows[1]["ends_at"] = "2030-04-02T09:00Z"
    rows[2]["can_fulfil"] = False
    rows[3]["site_changed"] = True
    rows.append(unit(5, "in_transit"))
    rows.append(unit(6, "approved"))

    def date_batches(scope):
        return [
            [r["id"] for r in group]
            for op, group, _ in batches(rows, scope, actions)
            if op == "request_dates"
        ]

    assert not date_batches("mine")
    assert date_batches("staff") == [[1], [2], [6]]


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
async def test_inline_dispatch_clock_and_selection(user, monkeypatch, language):
    from datetime import datetime, timezone
    from frontend.webui import physical_delivery_window as windows
    from frontend.webui.locale_services import format_instant
    from frontend.webui.physical_request_screen import Requests

    rows = [unit(1, "preparing"), unit(2, "preparing")]
    request = AsyncMock()
    page = Mock(inbox_link=None, api=Mock(request=request), active=lambda: True)
    page.format_time = lambda value: format_instant(value, "Asia/Dubai", language)
    page.date_input = lambda *a, **kw: Requests.date_input(page, *a, **kw)
    clock = Mock(wraps=datetime)
    clock.now.return_value = datetime(2030, 4, 1, 8, 59, tzinfo=timezone.utc)
    monkeypatch.setattr(windows, "datetime", clock)

    @ui.page("/window")
    def show():
        set_locale_context(language, "Asia/Dubai")
        page.container = ui.column()
        group_dialog(page, dict(items=rows, total=2), actions, 0, None, "staff")

    await user.open("/window")
    await user.should_see(tr("window_upcoming"))
    await user.should_see(
        tr(
            "window_opens_today",
            time=page.format_time(rows[0]["starts_at"]).split(", ")[1],
        )
    )

    def dispatch():
        return next(
            b
            for b in user.find(kind=ui.button).elements
            if b.props.get("data-group-action") == "dispatch"
        )

    assert not dispatch().enabled
    assert (
        len([x for x in user.client.elements.values() if "data-window" in x.props]) == 1
    )
    user.find(kind=ui.button, content=tr("request_dates")).click()
    await user.should_see(tr("direct_send"))
    user.find(kind=ui.button, content=tr("route_back")).click()
    await user.should_see(tr("review_total", count=2, total=2))
    user.find(kind=ui.button, content=tr("review_hide")).click()
    await user.should_not_see(tr("window_starts"))
    await user.should_see(tr("request_dates"))
    user.find(kind=ui.button, content=tr("review_show")).click()
    await user.should_see(tr("window_ends"))
    clock.now.return_value = datetime(2030, 4, 1, 9, 0, tzinfo=timezone.utc)
    await user.should_see(tr("window_open"), retries=45)
    assert dispatch().enabled
    user.find(kind=ui.button, content=tr("group_clear")).click()
    await user.should_see(tr("review_total", count=0, total=2))
    assert not dispatch().enabled
    (dates,) = user.find(kind=ui.button, content=tr("request_dates")).elements
    assert not dates.enabled
    user.find(kind=ui.button, content=tr("group_all")).click()
    await user.should_see(tr("review_total", count=2, total=2))
    assert dispatch().enabled
    clock.now.return_value = datetime(2030, 4, 1, 10, 1, tzinfo=timezone.utc)
    await user.should_see(tr("window_expired"), retries=45)
    assert not dispatch().enabled
    await user.should_see(
        tr(
            "window_closed_today",
            time=page.format_time(rows[0]["ends_at"]).split(", ")[1],
        )
    )
    request.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("split", [True, False])
async def test_dispatch_time_is_recorded_and_scoped(user, split):
    rows = [unit(1, "in_transit"), unit(2, "in_transit")]
    for row in rows:
        row.update(
            starts_at="2020-04-01T09:00Z",
            ends_at="2020-04-01T10:00Z",
            dispatched_at="2020-04-01T09:41Z",
        )
    page = Mock(inbox_link=None, format_time=str, active=lambda: True)

    @ui.page("/dispatched")
    def show():
        set_locale_context("en", "Asia/Dubai")
        page.container = ui.column()
        group_dialog(
            page,
            dict(items=rows, total=6, different_dispatches=split),
            actions,
            0,
            None,
            "staff",
        )

    await user.open("/dispatched")
    await user.should_see(tr("window_dispatched") + " · " + rows[0]["dispatched_at"])
    await user.should_see(tr("window_expired"))
    await user.should_not_see(tr("request_dates"))
    await user.should_not_see(tr("dispatch") + " (2)")
    await user.should_see(tr("group_handover") + " (2)")
    assert sum(
        "data-dispatch-stamp" in el.props for el in user.client.elements.values()
    ) == (0 if split else 1)
    assert sum(
        "data-item-dispatch" in el.props for el in user.client.elements.values()
    ) == (2 if split else 0)


@pytest.mark.parametrize("state", ["approved", "preparing"])
def test_approval_does_not_make_a_loan_available_for_handling(state):
    from frontend.webui.physical_request_group_views import options, state_label

    row = dict(
        unit(1, state), in_storage=False, awaiting_reshelving=True, can_book_ahead=True
    )
    assert not {"pick", "dispatch", "request_dates"}.intersection(
        options("staff", row, actions)
    )
    assert state_label("approved", True) == tr("approved")
    assert state_label("approved", False) == tr("group_ready")
    row.update(in_storage=True, awaiting_reshelving=False)
    assert ("pick" if state == "approved" else "dispatch") in options(
        "staff", row, actions
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
async def test_advance_booking_and_restricted_link(user, language):
    rows = [
        dict(
            unit(n, "under_review"),
            in_storage=False,
            action="accept",
            awaiting_reshelving=True,
            can_book_ahead=n == 1,
            competing=n == 2,
            outstanding=None,
        )
        for n in (1, 2)
    ]
    rows[0]["outstanding"] = dict(id=23, request_id=19, state="return_in_transit")
    opened = Event()
    page = Mock(
        inbox_link=None,
        active=lambda: True,
        format_time=str,
        show=AsyncMock(side_effect=lambda *a, **k: opened.set()),
    )

    @ui.page("/advance")
    def show():
        set_locale_context(language, "Asia/Dubai")
        page.container = ui.column()
        group_dialog(page, dict(items=rows, total=2), actions, 0, None, "staff")

    await user.open("/advance")
    await user.should_see(tr("dates_accepted"))
    await user.should_see(tr("booking_ahead"))
    await user.should_see(tr("booking_conflict"))
    await user.should_see(tr("booking_out"))
    await user.should_see(tr("return_in_transit"))
    user.find(kind=ui.button, content=tr("booking_open", number=19)).click()
    await wait_for(opened.wait(), timeout=3)
    page.show.assert_awaited_once_with(23, item=True)
    user.find(kind=ui.button, content=tr("review_continue") + " (2)").click()
    await user.should_see(tr("approve") + " (1)")
    await user.should_not_see(tr("approve") + " (2)")


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("action", ["extend", "refer"])
async def test_optional_request_notes(user, language, action):
    from frontend.webui.physical_loan_dialogs import form
    from frontend.webui.physical_request_screen import Requests

    finished = Event()
    rows = [dict(unit(i, "submitted" if action == "refer" else "on_loan"),
                 is_recipient=True, due_at="2030-04-06T09:00Z") for i in (1, 2)]
    commands = []

    async def send(method, path, json, params=None):
        if path.endswith("/approvers"):
            return dict(items=[dict(id=1, name="Approver", role="Manager")], total=1, site_id=2)
        commands.append(json)
        return {"line_ids": [1, 2]}

    page = Mock(inbox_link=None, api=Mock(request=send), format_time=str, active=lambda: True,
                show_group=AsyncMock(side_effect=lambda *args, **kw: finished.set()))
    page.table.load = AsyncMock()
    page.date_input = lambda *args, **kw: Requests.date_input(page, *args, **kw)
    request_language(language)

    @ui.page("/notes")
    def show():
        request_language(language)
        page.container = ui.column()
        if action == "refer":
            group_dialog(page, dict(items=rows, total=2), actions, 0, None, "staff")
        else:
            form(page, rows, action, recipient=True)

    await user.open("/notes")
    if action == "refer":
        user.find(kind=ui.button, content=tr("review") + " (2)").click()
        user.find(kind=ui.button, content=tr("refer") + " (2)").click()
        await user.should_see("Approver · Manager")
        marker = "data-save-decision"
    else:
        next(e for e in user.find(kind=ui.input).elements if e.props.get("type") == "datetime-local").value = "2030-04-10T13:00"
        marker = "data-confirm-handling"
    note, = user.find(kind=ui.textarea).elements
    assert not note.props.get("aria-required")
    button = next(e for e in user.find(kind=ui.button).elements if marker in e.props)
    assert button.enabled
    button.mark("submit")
    user.find(marker="submit").click()
    await wait_for(finished.wait(), timeout=3)
    command, = commands
    assert command["action"] == action and "reason" not in command
    assert len(command["lines"]) == 2
    if action == "extend":
        assert command["deadline"] == "2030-04-10T09:00:00Z"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("action", ["request_dates", "propose"])
async def test_pending_dates_explain_the_next_step_once(user, language, action):
    from frontend.webui.physical_request_views import date_guidance

    rows = [
        dict(unit(n, "under_review"), action=action, proposed_start="2030-05-01T08:00Z",
             proposed_end="2030-05-02T08:00Z", proposed_return="2030-05-06T08:00Z")
        for n in (1, 2)
    ]
    page = Mock(inbox_link=None, active=lambda: True, format_time=str)
    request_language(language)

    @ui.page("/pending-dates")
    def show():
        request_language(language)
        page.container = ui.column()
        group_dialog(page, dict(items=rows, total=2), actions, 0, None, "staff")

    await user.open("/pending-dates")
    user.find(kind=ui.button, content=tr("review_continue") + " (2)").click()
    label = tr("send_suggestion" if action == "request_dates" else "wait_requester")
    await user.should_see(label)
    assert len(user.find(kind=ui.label, content=label).elements) == 1
    await user.should_see(tr("propose") + " (2)")
    await user.should_not_see(tr("approve") + " (2)")
    requester = dict(rows[0], own=True, manage=False)
    assert ("accept" in actions(requester)) == (action == "propose")
    assert date_guidance(requester) == (
        "wait_reviewer" if action == "request_dates" else "accept_to_continue"
    )


@pytest.mark.parametrize("language", ["en", "ar"])
def test_submit_window_in_working_timezone(language):
    from frontend.webui.api_client import ApiError
    from frontend.webui.physical_request_wizard import read_window

    def read(start, end, first=None, last=None, original=None):
        return read_window({
            "starts_at": (Mock(value=start), Mock(value=first)),
            "ends_at": (Mock(value=end), Mock(value=last)),
            "return_at": (Mock(value="2031-01-01T12:00"), Mock(value=None)),
        }, create=original is None, original=original)

    set_locale_context(language, "Asia/Dubai")
    assert read("2030-04-01T00:01", "2030-04-01T01:02")["starts_at"] == "2030-03-31T20:01:00Z"
    saved = dict(starts_at="2030-03-31T20:01:01.123456Z", ends_at="2030-03-31T21:03:04Z")
    result = read("2030-04-01T00:01", "2030-04-01T01:02", original=saved)
    assert result["starts_at"] == saved["starts_at"]
    assert result["ends_at"] == "2030-03-31T21:02:00Z"
    for start, end in [
        ("2030-04-01T09:00", "2030-04-01T09:00"),
        ("2030-04-01T09:00", "2030-04-01T08:59"),
        ("2020-04-01T09:00", "2020-04-01T09:01"),
    ]:
        with pytest.raises(ApiError) as failure:
            read(start, end)
        assert failure.value.detail["code"] == "req_submission_window"
    set_locale_context(language, "America/New_York")
    with pytest.raises(ApiError) as gap:
        read("2030-03-10T02:30", "2030-03-10T04:00")
    assert "message_key" in gap.value.detail
    repeated = "2030-11-03T01:30"
    with pytest.raises(ApiError) as overlap:
        read(repeated, repeated)
    assert overlap.value.detail["message_key"].endswith(".ambiguous")
    values = read(repeated, repeated, "earlier", "later")
    assert values["starts_at"] == "2030-11-03T05:30:00Z"
    assert values["ends_at"] == "2030-11-03T06:30:00Z"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("review,scope", [(True, "staff"), (False, "mine")])
async def test_grouped_inbox_card(user, language, review, scope):
    from frontend.webui.physical_referral import mail_panel

    opened = Event()
    open_request = AsyncMock(side_effect=lambda *args: opened.set())
    expected = {}
    card = dict(
        available=True, affected_count=100, review=review, own=True, event_action=None,
        purpose="Annual review", id=17, request_id=44, kind="reshelve",
        state="reshelved", mixed_state=False, complete=not review,
        requester="Amani", site_name="Archive", mixed_window=True,
        referral_count=None, fixed_deadline=True, deadline_count=2,
        earliest_return="2027-01-02", latest_return="2027-01-08",
    )

    @ui.page("/notice")
    def show():
        request_language(language)
        expected.update(
            count=tr("ext_affected", count=100),
            dates=tr("mail_dates", count=2),
            action=tr("mail_decide" if review else "mail_reshelved"),
            link=tr("mail_group"),
        )
        mail_panel(dict(physical_request=card, id=9), str, open_request, lambda: True)

    await user.open("/notice")
    await user.should_see(expected["count"])
    await user.should_see("Annual review")
    await user.should_see(expected["dates"])
    await user.should_see("2027-01-02 – 2027-01-08")
    await user.should_see(expected["action"])
    user.find(kind=ui.button, content=expected["link"]).click()
    await wait_for(opened.wait(), timeout=3)
    open_request.assert_awaited_once_with((44, scope), 9)
