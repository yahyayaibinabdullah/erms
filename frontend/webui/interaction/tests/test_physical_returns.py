"""Verify receipt, independent storage checks, and partial batches."""

from asyncio import Event, create_task, wait_for
from unittest.mock import AsyncMock, Mock

import pytest
from nicegui import ui

from frontend.webui.api_client import ApiError
from frontend.webui.locale_services import set_locale_context
from frontend.webui.physical_loan_dialogs import form
from frontend.webui.physical_request_group_views import group_dialog, label_for, refs
from frontend.webui.physical_request_screen import actions
from frontend.webui.physical_request_views import tr
from frontend.webui.interaction.tests.test_physical_request_groups import unit

pytest_plugins = ["nicegui.testing.user_plugin"]


@pytest.mark.parametrize(
    "action,state", [("receive", "return_in_transit"), ("reshelve", "received")]
)
async def test_all_pages_in_request_details(user, action, state):
    rows = [unit(i, state) for i in range(1, 101)]
    minimal = [
        dict(
            id=r["id"],
            request_id=44,
            version=2,
            state=state,
            site_id=2,
            aggregation_number=r["aggregation_number"],
            selection_total=100,
        )
        for r in rows
    ]
    page = Mock(format_time=str, active=lambda: True)
    page.api.request = AsyncMock()

    @ui.page("/group")
    def show():
        set_locale_context("en", "Asia/Dubai")
        page.container = ui.column()
        group_dialog(
            page,
            dict(items=rows[:5], total=100, return_selection=minimal),
            actions,
            0,
            None,
            "staff",
        )

    await user.open("/group")
    label = label_for(action) + " (100)"
    await user.should_see(label)
    user.find(kind=ui.button, content=tr("group_clear")).click()
    await user.should_not_see(label)
    user.find(kind=ui.button, content=tr("review_all", count=100)).click()
    await user.should_see(label)
    assert not page.api.request.called
    page.api.request.return_value = dict(
        items=[],
        total=0,
        groups=[],
        group_total=0,
        received_by="Receiver",
        staging_area=None,
        different_workers=False,
        different_areas=False,
    )
    user.find(kind=ui.button, content=label).click()
    if action == "receive":
        await user.should_see(tr("receipt_view", count=100))
        assert not page.api.request.called
    else:
        await user.should_see("Receiver")
        assert page.api.request.await_args.kwargs["json"]["lines"] == refs(rows)


def setup_dialog(n, action, language):
    rows = [
        unit(i, "received" if action == "reshelve" else "return_in_transit")
        for i in range(1, n + 1)
    ]
    calls = []

    async def request(method, path, json, **options):
        assert method == "POST"
        calls.append((path, json))
        if path.endswith("/handling"):
            return {"line_ids": [r["id"] for r in json["lines"]]}
        assert path.endswith("/return-items")
        selected = [
            r for r in rows if r["id"] in {line["id"] for line in json["lines"]}
        ]
        shelf = json["action"] == "reshelve"
        groups = []
        size = 4 if n > 3 else 1
        if shelf:
            for i in range(0, len(selected), size):
                groups.append(
                    dict(
                        group_id=i + 1,
                        space_id=30 + i,
                        space_name=f"Shelf {i+1}",
                        box_id=50 + i if i != 1 else None,
                        box=f"BX{i+1}" if i != 1 else None,
                        address=f"AW/S{i+1}",
                        ids=[r["id"] for r in selected[i : i + size]],
                    )
                )
        offset = json["offset"]
        start = json["group_offset"]
        if shelf and len(selected) > 3:
            selected = [
                r
                for r in selected
                if any(
                    r["id"] in g["ids"] and g["group_id"] == json["group_id"]
                    for g in groups
                )
            ]
        return dict(
            items=selected[offset : offset + 5],
            total=len(selected),
            groups=groups[start : start + 4],
            group_total=len(groups),
            received_by="Worker",
            different_workers=False,
            staging_area="Desk 17",
            different_areas=False,
        )

    page = Mock(active=lambda: True, show_group=AsyncMock())
    page.table.load = AsyncMock()
    page.api.request = AsyncMock(side_effect=request)

    @ui.page("/returns")
    def show():
        set_locale_context(language, "Asia/Dubai")
        page.container = ui.column()
        page.panel = form(page, rows, action)

    return page, calls


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("n", [1, 2, 100])
async def test_receipt_without_placement(user, lang, n):
    page, calls = setup_dialog(n, "receive", lang)
    await user.open("/returns")
    panel = page.panel
    if n == 100:
        await user.should_see(tr("receipt_view", count=n))
        assert not calls
        await panel.disclosure()
        assert len(panel.data["items"]) == 5
        await panel.load(95)
        assert panel.data["items"][-1]["id"] == 100
        panel.mark([100], {}, False)
        await panel.disclosure()
    else:
        await user.should_see("Document 1")
    assert not panel.save.enabled
    assert "reason" not in panel.fields
    panel.fields["condition"].set_value("Complete")
    panel.fields["staging_area"].set_value("  Desk 17  ")
    assert panel.save.enabled
    await panel.confirm()
    await user.should_see(tr("receipt_received"))
    path, body = calls[-1]
    assert path.endswith("/handling") and body["action"] == "receive"
    assert body["staging_area"] == "Desk 17" and "reason" not in body
    assert body["lines"] == refs(panel.rows[: min(99, n)])
    assert page.table.load.await_count == 1
    user.find(kind=ui.button, content=tr("receipt_open", count=min(99, n))).click()
    await user.should_see("AW/S1")
    assert calls[-1][1]["action"] == "reshelve"
    assert all(r["version"] == 3 for r in calls[-1][1]["lines"])
    assert sum(p.endswith("/handling") for p, _ in calls) == 1


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("n", [1, 2, 100])
async def test_separate_home_checks(user, lang, n):
    page, calls = setup_dialog(n, "reshelve", lang)
    await user.open("/returns")
    await user.should_see("AW/S1")
    panel = page.panel
    assert not panel.save.enabled and not panel.checked
    assert not panel.fields
    if n == 100:
        assert len(panel.data["groups"]) == 4 and not panel.data["items"]
        await panel.expand(1)
        await user.should_see("Document 1")
        await panel.move(24)
        assert panel.data["groups"][0]["ids"] == [97, 98, 99, 100]
        await panel.move(0)
    first = min(user.find(kind=ui.checkbox).elements, key=lambda e: e.id)
    first.set_value(True)
    expected = 4 if n == 100 else 1
    assert len(panel.checked) == expected
    if n == 2:
        await user.should_see("AW/S2")
        last = max(user.find(kind=ui.checkbox).elements, key=lambda e: e.id)
        last.set_value(True)
        expected = 2
    if n == 100:
        await panel.move(4)
        assert len(panel.checked) == 4
    assert panel.save.enabled
    await panel.confirm()
    await user.should_see(tr("receipt_placed"))
    path, body = calls[-1]
    assert path.endswith("/handling") and body["action"] == "reshelve"
    assert {"reason", "condition", "staging_area"}.isdisjoint(body)
    assert len(body["lines"]) == expected
    assert body["lines"][0] == dict(id=1, version=2, space_id=30, box_id=50)
    if n == 2:
        assert body["lines"][1] == dict(id=2, version=2, space_id=31, box_id=None)


async def test_late_page_and_retry_keep_checks(user):
    page, calls = setup_dialog(100, "reshelve", "en")
    await user.open("/returns")
    await user.should_see("AW/S1")
    panel = page.panel
    assert "reason" not in panel.fields
    panel.mark([1], dict(space_id=30, box_id=50), True)
    first = page.api.request.side_effect
    pending, release = Event(), Event()

    async def read(method, path, json, **options):
        if json["group_offset"] == 4:
            pending.set()
            await release.wait()
        if json["group_offset"] == 12:
            raise ApiError(412, {"code": "request_changed"})
        return await first(method, path, json, **options)

    page.api.request.side_effect = read
    earlier = create_task(panel.move(4))
    await wait_for(pending.wait(), 2)
    assert not panel.save.enabled
    await panel.move(8)
    release.set()
    await earlier
    await user.should_see("AW/S33")
    await user.should_not_see("AW/S17")
    await panel.move(12)
    assert not panel.save.enabled and not panel.context.visible
    page.api.request.side_effect = first
    await panel.retry()
    await user.should_see("AW/S49")
    assert panel.save.enabled and list(panel.checked) == [1]
    assert "reason" not in panel.fields
    assert all(path.endswith("/return-items") for path, _ in calls)
