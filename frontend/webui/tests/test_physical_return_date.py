"""Check return dates in the request queues and the item dialog."""

import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from frontend.webui.i18n_catalogue import (
    ISOLATE_END,
    ISOLATE_START,
    set_active_messages,
)
from frontend.webui.locale_services import format_instant, set_locale_context
from frontend.webui.physical_return_date import calendar_art, deadline_hint, return_date

PROPOSAL = "2026-12-31T21:41:00+00:00"
FIXED = "2026-12-29T16:15:00+00:00"


@pytest.fixture(autouse=True)
def reset_language():
    set_active_messages({})
    set_locale_context("en", "Asia/Dubai")
    yield
    set_active_messages({})
    set_locale_context("en", "UTC")


def arabic():
    source = Path(__file__).parents[1] / "i18n/messages.ar.generated.json"
    set_active_messages(
        {
            i["message_key"]: i["translated_text"]
            for i in json.loads(source.read_text())["items"]
            if i["message_key"].startswith("spaces.ui.req_")
        }
    )
    set_locale_context("ar", "Asia/Dubai")


def marks(display, days=None):
    svg = ElementTree.fromstring(calendar_art(display, days))
    assert svg.attrib["aria-hidden"] == "true"
    return [e.text for e in svg.iter("text")]


@pytest.mark.parametrize("state", ["submitted", "under_review", "awaiting_approval"])
def test_proposal_in_working_zone(state):
    row = dict(state=state, return_at=PROPOSAL, proposed_return=FIXED)
    for language, month, label in [("en", "Jan", "Proposed"), ("ar", "يناير", "مقترح")]:
        if language == "ar":
            arabic()
        display = return_date(row, lambda t: format_instant(t, "Asia/Dubai", language))
        assert display.label == label
        assert display.value.startswith(f"1 {month} 2027")
        assert marks(display) == [month.upper(), "1"]


@pytest.mark.parametrize(
    "days,unit",
    [(1, "يوم واحد"), (2, "يومين"), (4, "4 أيام"), (12, "12 يومًا"), (100, "100 يوم")],
)
def test_duration_without_a_deadline(days, unit):
    row = dict(state="preparing", return_at=PROPOSAL, approved_days=days)
    display = return_date(row, str)
    number = str(days) if days < 3 else f"{ISOLATE_START}{days}{ISOLATE_END}"
    assert display.value == f"{number} day{'s' if days != 1 else ''} after dispatch"
    assert display.label == "Approved" and display.instant is None
    assert marks(display, days) == ["DAY" if days == 1 else "DAYS", str(days)]
    arabic()
    assert (
        return_date(row, str).value
        == f"بعد {unit.replace(str(days), number)} من الإرسال"
    )


def test_fixed_date_deadline_extension_and_receipt():
    row = dict(state="approved", return_at=PROPOSAL, approved_deadline=FIXED)
    approved = return_date(row, str)
    assert approved.label == "Approved" and approved.value == FIXED
    assert marks(approved) == ["DEC", "29"]
    row.update(state="in_transit", due_at=FIXED)
    assert return_date(row, str).label == "Due"
    assert deadline_hint(row) == "return_due_hint"
    row.update(state="on_loan", due_at=PROPOSAL)
    assert deadline_hint(row) == "return_extended_hint"
    row.update(state="return_in_transit", overdue=True)
    late = return_date(row, str)
    assert late.icon == "warning_amber" and late.value == PROPOSAL
    assert deadline_hint(row) == "return_late_hint"
    for state in ("received", "reshelved"):
        closed = return_date(dict(row, state=state, overdue=False), str)
        assert not closed.label and closed.value == PROPOSAL


def test_duration_after_dispatch_and_extension():
    row = dict(
        state="on_loan",
        dispatched_at="2026-12-25T16:15:00Z",
        approved_days=4,
        due_at=FIXED,
    )
    assert deadline_hint(row) == "return_after_dispatch_hint"
    assert return_date(row, str).value == FIXED
    row["due_at"] = PROPOSAL
    assert deadline_hint(row) == "return_extended_hint"


@pytest.mark.parametrize("state", ["cancelled", "rejected"])
def test_closed_without_dispatch(state):
    display = return_date(dict(state=state, return_at=PROPOSAL), str)
    assert display.value == "—" and not display.label
