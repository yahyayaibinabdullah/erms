"""Check the return deadline summary, the inspection pages and the decision scope."""

from asyncio import Event, wait_for, sleep
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.locale_services import format_instant, set_locale_context
from frontend.webui.physical_extension import duration
from frontend.webui.physical_loan_dialogs import allowed, form
from frontend.webui.physical_request_group_views import (
    batches,
    refs,
    return_hint,
    recipient_actions,
)
from frontend.webui.physical_request_screen import actions
from frontend.webui.physical_request_views import tr
from frontend.webui.physical_space_messages import space_text as t
from frontend.webui.interaction.tests.test_physical_request_groups import unit

pytest_plugins = ["nicegui.testing.user_plugin"]
CURRENT = "2030-12-25T09:09:00+04:00"
OTHER = "2030-12-26T09:09:00+04:00"
PROPOSED = "2030-12-28T12:53:00+04:00"


def loan(i, due=CURRENT):
    return dict(
        unit(i, "on_loan"),
        own=True,
        governance=True,
        due_at=due,
        requested_extension=PROPOSED,
    )


def test_elapsed_time_and_terms():
    def plain(text):
        return text.replace("\u2068", "").replace("\u2069", "")

    assert plain(duration(CURRENT, PROPOSED)) == "3 days, 3 hours and 44 minutes"
    assert plain(duration(OTHER, PROPOSED, True)) == "2d 3h 44m"
    assert duration("2030-03-10T01:30-05:00", "2030-03-10T03:30-04:00") == "1 hour"
    assert duration("2030-12-28T12:52:59+04:00", PROPOSED) == tr("ext_less")
    rows = [
        loan(1),
        loan(2, OTHER),
        dict(loan(3), requested_extension="2031-01-01T10:00Z"),
    ]
    for decision in ("approve_extension", "reject_extension"):
        groups = [
            refs(items)
            for action, items, _ in batches(rows, "staff", actions)
            if action == decision
        ]
        assert groups == [refs(rows[:2]), refs(rows[2:])]


def test_return_eligibility_and_hints():
    rows = [
        dict(loan(n), requested_extension=None, state=state, is_recipient=True)
        for n, state in enumerate(
            ("on_loan", "in_transit", "return_in_transit", "on_loan", "on_loan"), 1
        )
    ]
    rows[3]["recalled_at"] = CURRENT
    rows[4]["requested_extension"] = PROPOSED
    assert ["recall" in allowed(row) for row in rows] == [
        True,
        False,
        False,
        False,
        False,
    ]
    assert allowed(rows[2]) == ["receive"]
    assert "extend" not in allowed(rows[3]) + allowed(rows[4])
    assert recipient_actions(rows[3]) == ["return_transit"]
    assert "recall" not in allowed(dict(rows[0], manage=False))
    assert not allowed(dict(rows[4], referred=True, manage=False, decide=True, can_fulfil=False))
    assert "reject_extension" in allowed(dict(rows[4], own=True, governance=False))
    assert "approve_extension" not in allowed(dict(rows[4], own=True, governance=False))
    assert "reject_extension" not in allowed(dict(rows[4], state="return_in_transit"))
    assert return_hint(rows) == tr("loan_eligible")
    for row, key in zip(
        rows[1:4], ("loan_outbound", "loan_inbound", "loan_already"), strict=True
    ):
        assert return_hint([row]) == tr(key)
    groups = {op: refs(items) for op, items, _ in batches(rows, "staff", actions)}
    assert groups["recall"] == refs(rows[:1])
    assert groups["reject_extension"] == refs(rows[4:])
    assert groups["receive"] == refs(rows[2:3])
    assert groups["handover"] == groups["failed_delivery"] == refs(rows[1:2])


def mount(rows, request, lang, action="approve_extension"):
    page = Mock(
        api=Mock(request=request),
        format_time=lambda value: format_instant(value, "Asia/Dubai", lang),
        active=lambda: True,
        show_group=AsyncMock(),
    )
    page.table.load = AsyncMock()
    notes = {}

    @ui.page("/extension")
    def open_approval():
        set_locale_context(lang, "Asia/Dubai")
        page.container = ui.column()
        with ui.dialog() as parent, ui.card():

            def show():
                form(page, rows, action, parent=parent, notes=notes)

            ui.button("Open approval", on_click=show)
        parent.open()
        show()

    return page


@pytest.mark.parametrize("count,lang", [(1, "en"), (2, "en"), (2, "ar")])
@pytest.mark.parametrize("action", ["approve_extension", "reject_extension", "recall"])
async def test_small_selection(user, count, lang, action):
    rows = [loan(i) for i in range(1, count + 1)]
    if action == "recall":
        for row in rows:
            row["requested_extension"] = None
    request = AsyncMock()
    page = mount(rows, request, lang, action)
    await user.open("/extension")
    await user.should_see(tr("ext_current"))
    if action == "recall":
        await user.should_not_see(tr("requested_extension"))
        await user.should_see(
            tr("loan_recall_one" if count == 1 else "loan_recall_same")
        )
    else:
        await user.should_see(tr("requested_extension"))
        await user.should_see(page.format_time(PROPOSED).split(", ")[0])
        if action == "reject_extension":
            await user.should_see(tr("loan_reject_same"))
    assert len(user.find(content=tr("ext_current")).elements) == 1
    await user.should_see("Document " + str(count))
    assert not request.called
    button = tr(action) + f" ({count})"
    if action == "approve_extension":
        await user.should_see(tr("self_extension"))
        await user.should_not_see(kind=ui.textarea)
        assert user.find(kind=ui.button, content=button).elements.pop().enabled
    else:
        await user.should_not_see(tr("self_extension"))
        reason = user.find(kind=ui.textarea)
        reason.type("   ")
        assert not user.find(kind=ui.button, content=button).elements.pop().enabled
        reason.type("Audit")
    user.find(kind=ui.button, content=tr("route_back")).click()
    await sleep(0)
    # The test client does not send the browser hide event.
    previous = next(d for d in user.find(kind=ui.dialog).elements if not d.value)
    previous.clear()
    await user.should_see("Open approval")
    user.find(kind=ui.button, content="Open approval").click()
    if action == "approve_extension":
        await user.should_see(tr("self_extension"))
        await user.should_not_see(kind=ui.textarea)
    else:
        await user.should_see(kind=ui.textarea)
        assert user.find(kind=ui.textarea).elements.pop().value.strip() == "Audit"
    assert not request.called
    user.find(kind=ui.button, content=button).click()
    await sleep(0)
    assert all(not d.value for d in user.find(kind=ui.dialog).elements)
    assert request.await_count == 1
    body = request.await_args.kwargs["json"]
    assert body["lines"] == refs(rows)
    if action == "approve_extension":
        assert "reason" not in body
    else:
        assert body["reason"].strip() == "Audit"
    assert body["action"] == action
    page.show_group.assert_awaited_once()
    assert page.show_group.await_args.args == (44,)
    feedback = page.show_group.await_args.kwargs["feedback"]
    if action == "approve_extension":
        assert tr("ext_approved") in feedback and page.format_time(PROPOSED) in feedback
    else:
        assert (
            tr("loan_recalled" if action == "recall" else "loan_rejected") in feedback
        )
        assert (
            page.format_time(CURRENT) in feedback
            and page.format_time(PROPOSED) not in feedback
        )


async def test_separate_times_and_overdue_warning(user):
    early = "2020-12-25T09:00:00+04:00"
    later = "2020-12-25T12:00:00+04:00"
    request = AsyncMock()
    page = mount([loan(1, early), loan(2, later)], request, "en")
    await user.open("/extension")
    await user.should_see(tr("ext_late"))
    for due in (early, later):
        await user.should_see(page.format_time(due))
    assert not request.called


async def test_deadline_pages_and_stale_search(user):
    dates = [f"2030-12-{day}T10:00:00+04:00" for day in range(20, 24)]
    rows = [loan(i, due) for i, due in enumerate(dates, 1)]
    groups = [dict(n=1, due_at=due, requested_extension=PROPOSED) for due in dates]
    started, release, finished = Event(), Event(), Event()

    async def read(method, path, json, **kwargs):
        start = json["group_offset"]
        matches = rows
        if json["q"] == "old":
            started.set()
            await release.wait()
            matches = rows[:1]
            finished.set()
        elif json["q"]:
            matches = rows[-1:]
        return dict(
            groups=groups[start : start + 3],
            group_total=4,
            total=len(matches),
            items=[] if json["offset"] is None else matches,
        )

    request = AsyncMock(side_effect=read)
    mount(rows, request, "en")
    await user.open("/extension")
    await user.should_see(tr("ext_page", page=1, pages=2))
    user.find(marker="extension-next").click()
    await user.should_see(tr("ext_page", page=2, pages=2))
    assert request.await_args.kwargs["json"]["group_offset"] == 3
    user.find(kind=ui.button, content=tr("ext_view", count=4)).click()
    await user.should_see("Document 1")
    search = next(
        s
        for s in user.find(kind=ui.input).elements
        if "data-extension-search" in s.props
    )
    search.set_value("old")
    await wait_for(started.wait(), 3)
    search.set_value("new")
    await user.should_not_see("Document 1")
    release.set()
    await wait_for(finished.wait(), 3)
    await user.should_see("Document 4")
    await user.should_not_see("Document 1")


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("action", ["approve_extension", "reject_extension", "recall"])
async def test_inspect_group_and_confirm_all(user, lang, action):
    rows = [loan(i, CURRENT if i <= 85 else OTHER) for i in range(1, 101)]
    groups = [
        dict(n=85, due_at=CURRENT, requested_extension=PROPOSED),
        dict(n=15, due_at=OTHER, requested_extension=PROPOSED),
    ]
    if action == "recall":
        for row in rows + groups:
            row["requested_extension"] = None
    done = Event()

    def read(method, path, json, **kwargs):
        assert json["action"] == action
        assert json["lines"] == refs(rows)
        if path.endswith("/handling"):
            if action == "approve_extension":
                assert "reason" not in json
            else:
                assert json["reason"] == "Annual audit"
            done.set()
            return {}
        assert method == "POST" and path.endswith("/44/extension-items")
        selected = {OTHER: rows[85:], CURRENT: rows[:85]}.get(json["due_at"], rows)
        start = json["offset"]
        if json["q"]:
            selected = [rows[-1]] if json["q"] == "A-100" else []
        return dict(
            groups=groups,
            group_total=2,
            items=[] if start is None else selected[start : start + 5],
            total=len(selected),
        )

    request = AsyncMock(side_effect=read)
    mount(rows, request, lang, action)
    await user.open("/extension")
    await user.should_see(tr("ext_deadlines"))
    if action == "recall":
        await user.should_not_see(tr("ext_after"))
        await user.should_see(tr("loan_recall_many"))
    elif action == "reject_extension":
        await user.should_see(tr("ext_after"))
        await user.should_see(tr("loan_reject_many"))
    await user.should_not_see("Document 1")
    assert request.await_args.kwargs["json"]["offset"] is None
    if action == "approve_extension":
        await user.should_see(tr("self_extension"))
        await user.should_not_see(kind=ui.textarea)
    else:
        reason = user.find(kind=ui.textarea)
        reason.type("Annual audit")
    user.find(kind=ui.button, content="15").click()
    await user.should_see("Document 86")
    await user.should_not_see("Document 91")
    user.find(marker="extension-next").click()
    await user.should_see("Document 91")
    assert request.await_args.kwargs["json"]["offset"] == 5
    search = next(
        s
        for s in user.find(kind=ui.input).elements
        if "data-extension-search" in s.props
    )
    search.set_value("absent")
    await user.should_see(tr("ext_empty"))
    search.set_value("A-100")
    await user.should_see("Document 100")
    assert request.await_args.kwargs["json"]["offset"] == 0
    user.find(kind=ui.button, content=tr("ext_all", total=100)).click()
    await user.should_see("Document 5")
    assert request.await_args.kwargs["json"]["due_at"] is None
    user.find(kind=ui.button, content="85").click()
    await user.should_see(tr("ext_page", page=1, pages=17))
    if action == "approve_extension":
        assert len(user.find(content=tr("self_extension")).elements) == 1
    else:
        assert user.find(kind=ui.textarea).elements == reason.elements
    user.find(kind=ui.button, content=tr(action) + " (100)").click()
    await wait_for(done.wait(), 3)


async def test_read_failure_and_retry(user):
    rows = [loan(i) for i in range(1, 5)]
    request = AsyncMock(
        side_effect=[
            ApiError(412, {"code": "request_changed"}),
            dict(
                groups=[dict(n=4, due_at=CURRENT, requested_extension=PROPOSED)],
                group_total=1,
                total=0,
                items=[],
            ),
        ]
    )
    mount(rows, request, "en")
    await user.open("/extension")
    await user.should_see(t("request_changed"))
    await user.should_not_see(kind=ui.textarea)
    assert (
        not user.find(kind=ui.button, content=tr("approve_extension") + " (4)")
        .elements.pop()
        .enabled
    )
    user.find(kind=ui.button, content=t("pack_retry")).click()
    await user.should_see(tr("ext_current"))
    assert (
        user.find(kind=ui.button, content=tr("approve_extension") + " (4)")
        .elements.pop()
        .enabled
    )


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("action", ["approve_extension", "recall"])
async def test_routine_deadline_decision_without_explanation(user, lang, action):
    rows = [dict(loan(1, "2022-12-25T09:09:00+04:00"), own=False)]
    if action == "recall":
        rows[0]["requested_extension"] = None
    request = AsyncMock()
    mount(rows, request, lang, action)
    await user.open("/extension")
    await user.should_see(tr("ext_current"))
    await user.should_not_see(kind=ui.textarea)
    await user.should_not_see(tr("self_extension"))
    user.find(kind=ui.button, content=tr(action) + " (1)").click()
    await sleep(0)
    request.assert_awaited_once()
    assert "reason" not in request.await_args.kwargs["json"]


def test_explanation_for_selected_items():
    from datetime import datetime, timezone
    from frontend.webui.physical_request_views import explanation_key

    row = dict(loan(1), own=False)
    for action in (
        "amend",
        "review",
        "approve",
        "accept",
        "pick",
        "dispatch",
        "handover",
        "acknowledge",
        "approve_extension",
        "return_transit",
        "receive",
        "reshelve",
    ):
        assert explanation_key(action, [row]) is None
    for action in ("approve", "approve_extension"):
        assert explanation_key(action, [loan(2)]) is None
    assert explanation_key("cancel", [loan(2)]) is None
    assert explanation_key("cancel", [row]) == "why_cancel"
    for state in ("approved", "preparing"):
        assert explanation_key("amend", [dict(row, state=state)]) == "why_amend"
    assert explanation_key("propose", [row]) == "date_note"
    for action in ("refer", "reject", "failed_delivery", "extend", "reject_extension"):
        assert explanation_key(action, [row])
    now = datetime.fromisoformat(CURRENT).astimezone(timezone.utc)
    assert explanation_key("recall", [row], now) is None
    assert explanation_key("recall", [row, loan(2, OTHER)], now) == "why_early"


def test_current_site_manager_decides_after_referral():
    item = dict(loan(1), referred=True, own=False, decide=False, can_fulfil=False)
    assert allowed(item) == ["approve_extension", "reject_extension"]
    assert allowed(dict(item, decide=True, manage=False)) == []
    assert allowed(dict(item, own=True, governance=False)) == ["reject_extension"]
    assert allowed(dict(item, state="return_in_transit")) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
async def test_pending_extension_summary(user, language):
    from frontend.webui.physical_request_group_views import group_dialog
    from frontend.webui.interaction.tests.test_physical_request_groups import request_language

    rows = [dict(loan(i), referred=True, decide=False, own=False) for i in (1, 2)]
    page = Mock(inbox_link=None, active=lambda: True, format_time=str)
    labels = {}

    @ui.page("/extension-summary")
    def show():
        request_language(language)
        for k in ("extension_authority", "extension_pending", "approve_extension", "reject_extension"):
            labels[k] = tr(k)
        page.container = ui.column()
        group_dialog(page, dict(items=rows, total=2, extension_count=2, extension_deadline=PROPOSED),
                     actions, 0, None, "staff")

    await user.open("/extension-summary")
    await user.should_see(labels["extension_authority"])
    await user.should_see(labels["extension_pending"] + " (2)")
    await user.should_see(PROPOSED)
    for k in ("approve_extension", "reject_extension"):
        await user.should_see(labels[k] + " (2)")


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("count", [1, 2])
async def test_extension_message_opens_staff_decision(user, language, count):
    from frontend.webui.physical_referral import mail_panel
    from frontend.webui.interaction.tests.test_physical_request_groups import request_language

    opened = Event()
    follow = AsyncMock(side_effect=lambda *args: opened.set())
    card = dict(loan(1), available=True, affected_count=count, review=False, event_action="extend",
                kind="extend", mixed_state=False, complete=False, mixed_window=False,
                referral_count=None, fixed_deadline=True, deadline_count=1, earliest_return=CURRENT,
                extension_count=count, extension_deadline=PROPOSED)
    labels = {}

    @ui.page("/extension-message")
    def show():
        request_language(language)
        labels["link"] = tr("extension_review")
        mail_panel(dict(physical_request=card, id=13), str, follow, lambda: True)

    await user.open("/extension-message")
    await user.should_see(PROPOSED)
    user.find(kind=ui.button, content=labels["link"]).click()
    await wait_for(opened.wait(), timeout=3)
    follow.assert_awaited_once_with((44, "staff"), 13)


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ar"])
async def test_staff_extension_filter_uses_submitted_criteria(user, language):
    from frontend.webui.physical_request_screen import Requests
    from frontend.webui.interaction.tests.test_physical_request_groups import request_language

    sent = []
    screens = []
    loaded = Event()

    async def fetch(method, path, params):
        assert method == "GET" and path.endswith("/groups")
        sent.append(params)
        loaded.set()
        return dict(items=[], mine_count=0, staff_count=26, total=26)

    @ui.page("/staff-extensions")
    async def show():
        request_language(language)
        screen = Requests(Mock(request=fetch), ui.column(), lambda: True, None, str, str,
                          {"physical_requests.manage"}, dict(name="Worker"), None, None)
        screens.append((screen, tr("search")))
        screen.scope = "staff"
        await screen.open()

    await user.open("/staff-extensions")
    screen, search = screens[0]
    assert screen.extension_filter.visible and not sent[-1].get("extension_pending")
    screen.extension_filter.set_value(True)
    loaded.clear()
    user.find(kind=ui.button, content=search).click()
    await wait_for(loaded.wait(), timeout=3)
    assert sent[-1]["extension_pending"] and sent[-1]["offset"] == 0
    screen.extension_filter.set_value(False)
    screen.table.page = 2
    await screen.table.load()
    assert sent[-1]["extension_pending"] and sent[-1]["offset"] == 25
    await screen.switch(Mock(value="mine"))
    assert not screen.extension_filter.visible
    assert "extension_pending" not in sent[-1] and sent[-1]["offset"] == 0
