"""Check the controls and the exact requests for one trip in both languages."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nicegui import ui

from frontend.webui.i18n_catalogue import set_active_messages
from frontend.webui.locale_services import format_instant, set_locale_context
from frontend.webui.physical_moves import Orders, URL, label

pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("language", ["en", "ar"])
async def test_pick_and_place(user, language):
    actions = []
    show_issue = False
    trips = []
    line = dict(
        number=1,
        kind="box",
        code="BX000004",
        state="pending",
        members=[],
        origin="AW/RM1",
        address="AW/RM2",
        issue=None,
    )

    async def request(method, path, **opts):
        stage = line["state"]
        if method == "POST":
            assert path == URL + "/4/actions" and opts["headers"]["Idempotency-Key"]
            body = opts["json"]
            assert body["version"] == len(actions) + 1 and body["numbers"] == [1]
            assert body["confirmed"] and not body["reason"]
            actions.append(body["action"])
            line["state"] = "transit" if body["action"] == "pick" else "placed"
            return {}
        info = dict(
            id=4,
            worker="Rana",
            updated_at="2026-12-31T21:00:00Z",
            state={"pending": "released", "transit": "active", "placed": "complete"}[stage],
            total=1,
            review_due=stage == "pending",
            issue=False,
        )
        if path == URL:
            return dict(
                has_more=False,
                counts={"all": 1, "mine": 1},
                items=[
                    dict(
                        info,
                        transit=int(stage == "transit"),
                        box_count=1,
                        placed=int(stage == "placed"),
                        origin="AW/RM1",
                        destination="AW/RM2",
                    )
                ],
            )
        trips.append(opts["params"])
        if show_issue:
            info.update(issue=True, first_issue=dict(code="OTHER", reason="Shelf blocked", trip=2, page=2))
        return dict(
            info,
            version=len(actions) + 1,
            revision=1,
            mine=True,
            manage=False,
            trips=2 if show_issue else 1,
            trip=opts["params"]["trip"],
            trip_count=1,
            mode="move",
            held=int(stage != "placed"),
            issued=[],
            counts={k: int(stage == k) for k in ("pending", "transit", "placed")},
            has_more=False,
            items=[line.copy()],
        )

    browser = SimpleNamespace(
        api=SimpleNamespace(request=AsyncMock(side_effect=request)),
        revision=1,
        bind_selector=lambda *a, **kw: None,
        active=lambda: True,
        current=lambda _: True,
        workspace_view="moves",
        format_time=lambda value: format_instant(value, "Asia/Dubai", language),
        error_text=str,
    )
    orders = Orders(browser, {})

    @ui.page("/orders")
    async def page():
        set_locale_context(language, "Asia/Dubai")
        if language == "ar":
            data = json.loads((Path(__file__).parents[2] / "i18n/messages.ar.generated.json").read_text())
            set_active_messages({r["message_key"]: r["translated_text"] for r in data["items"]})
        browser.body = ui.column()
        await orders.open()

    await user.open("/orders")

    def element(attr):
        (target,) = [e for e in user.client.elements.values() if attr in e.props and not e.is_deleted]
        return target

    def press(attr):
        element(attr).mark(attr)
        user.find(marker=attr).click()

    async def wait_stage(stage, version):
        for _ in range(100):
            if any(
                e.props.get("data-order-stage") == stage
                and str(e.props.get("data-order-version")) == str(version)
                for e in user.client.elements.values()
                if not e.is_deleted
            ):
                return
            await asyncio.sleep(0.02)
        raise AssertionError(
            (
                stage,
                version,
                trips,
                actions,
                [
                    (dict(e.props), e.is_deleted)
                    for e in user.client.elements.values()
                    if "data-order-work" in e.props
                ],
            )
        )

    await user.should_see("MV-004")
    with user:
        due = label("review_due")
    await user.should_see(due)
    await user.should_see("1 يناير 2027, 01:00 ص" if language == "ar" else "1 Jan 2027, 01:00 AM")
    with user:
        orders.start.value = orders.end.value = "2027-01-01"
        await orders.submit()
        assert orders.query["start"] == "2026-12-31T20:00:00+00:00"
        assert orders.query["end"] == "2027-01-01T20:00:00+00:00"
        orders.q.value = "unsent"
        await orders.switch(True)
        assert "unsent" not in orders.query.values()
        await orders.change_sort("worker", None)
        assert "unsent" not in orders.query.values()
    show_issue = True
    press("data-move-open")
    await user.should_see("Shelf blocked")
    press("data-review-issue")
    for _ in range(100):
        if trips and trips[-1] == dict(trip=2, page=2, view="pick"):
            break
        await asyncio.sleep(0.02)
    assert trips[-1] == dict(trip=2, page=2, view="pick")
    show_issue = False
    current = next(
        e
        for e in user.client.elements.values()
        if not e.is_deleted and str(e.props.get("data-work-trip")) == "-1"
    )
    current.mark("previous-trip")
    user.find(marker="previous-trip").click()
    await user.should_not_see("Shelf blocked")
    await user.should_see("BX000004")
    press("data-order-print")
    await user.should_see("وثق · قائمة النقل / Wathiq · Move picklist")
    assert not actions
    press("data-work-back")
    for action, version in (("pick", 1), ("place", 2)):
        if action == "place":
            tab = next(
                e
                for e in user.client.elements.values()
                if not e.is_deleted and e.props.get("data-move-switch") == "place_tab"
            )
            tab.mark("place-tab")
            user.find(marker="place-tab").click()
        await wait_stage(action, version)
        assert not element("data-work-review").enabled
        press("data-select-page")
        assert element("data-move-unit").value
        press("data-move-unit")
        assert not element("data-select-page").value
        assert not element("data-work-review").enabled
        press("data-move-unit")
        assert element("data-work-review").enabled
        press("data-work-review")
        with user:
            caption = label("confirm_" + action)
        await user.should_see(caption)
        press("data-work-verified")
        press("data-work-submit")
        await wait_stage(action, version + 1)
    assert actions == ["pick", "place"]
    assert trips[-1] == dict(trip=1, page=1, view="place")
    assert not any("data-move-unit" in e.props for e in user.client.elements.values() if not e.is_deleted)


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize(("date", "hours"), [("2027-03-14", 23), ("2027-11-07", 25)])
async def test_order_filters_cover_local_day_when_clocks_change(language, date, hours):
    from datetime import datetime, timedelta
    from frontend.webui.physical_moves import instant

    set_locale_context(language, "America/New_York")
    start = datetime.fromisoformat(instant(date, 0))
    end = datetime.fromisoformat(instant(date, 1))
    assert start.date().isoformat() == date
    assert end - start == timedelta(hours=hours)
