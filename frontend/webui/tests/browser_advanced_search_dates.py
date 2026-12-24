#!/usr/bin/env python3
"""Use this file as --browser-python with the disposable WebUI integration runner.

Put the browser virtual environment first on PATH. Select Chrome and the
advanced-search scope. The runner supplies the API, browser and output paths.
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
from urllib.parse import parse_qs
from uuid import uuid4

from selenium.webdriver.common.keys import Keys

from tools.check_webui_browser import Acceptance, create_driver, plain
from tools.webui_browser_advanced_search import saved_search_dialog
from tools.webui_browser_shell import record_resize_notifications


SEARCH = "webui.select_advanced_search.button.search_97989f23"
NEXT = "webui.select_advanced_search.accessible_name.next_page_d75b42e2"
SAVE = "webui.refresh_saved_actions.text.save_search_76b8ff5b"
UPDATE = "webui.refresh_saved_actions.text.update_saved_search_31788e51"
TARGET = "webui.select_advanced_search.select.search_for_410f853e"
FIELD = "webui.render_condition.select.field_02092225"
OPERATOR = "webui.render_condition.select.operator_e4a90ad3"
DATE = ".advanced-search-condition input[type=datetime-local]"


def fixture(page):
    response = page.api.post("/api/v1/aggregations/search", json={"limit": 1})
    response.raise_for_status()
    first, = response.json()["items"]
    for i in range(25):
        response = page.api.post("/api/v1/aggregations", headers={
            "Idempotency-Key": str(uuid4()), "X-Event-Source": "seeding",
        }, json={
            "aggregation_number": f"DATE-{i}", "title": f"Date fixture {i}",
            "classification_id": first["classification_id"], "medium": "physical",
            "date_opened": "2025-01-01T04:25:01Z" if i == 24 else "2026-01-01T00:00:00Z",
        })
        response.raise_for_status()
    return response.json()["id"]


def select(page, label, option):
    page.field(page.t(label)).send_keys(Keys.ENTER)
    # The Arabic label for the negative operator ends with the positive label.
    if label == FIELD:
        page.one("[role=option]", page.t(option)).click()
    else:
        page.wait.until(lambda _: next((item for item in page.visible("[role=option]")
                                        if plain(item.text) == page.t(option)), None)).click()
    page.wait.until(lambda _: not page.visible("[role=listbox]"))


def fill_date(page, field, value):
    # Native date segment order depends on the browser locale.
    page.driver.execute_script("""
        const [input, value] = arguments;
        input.focus();
        input.value = value;
        input.dispatchEvent(new Event('input', {bubbles:true}));
        input.dispatchEvent(new Event('change', {bubbles:true}));
    """, field, value)
    assert field.get_attribute("value") == value


def check_layout(page, field):
    layout = page.driver.execute_script("""
        const input = arguments[0], field = input.closest('.q-field');
        const label = field.querySelector('.q-field__label').getBoundingClientRect();
        const clear = field.querySelector('.q-field__append');
        const box = field.getBoundingClientRect();
        return {start:label.left - box.left, end:box.right - label.right,
          width:box.width, clear:clear && clear.getBoundingClientRect().x - box.left,
          order:getComputedStyle(input,'::-webkit-calendar-picker-indicator').order,
          viewport:innerWidth, input:input.getBoundingClientRect().width};
    """, field)
    page.report.setdefault("date_layout", []).append({**layout, "language": page.language})
    rtl = page.language == "ar"
    assert layout["end" if rtl else "start"] < 24, layout
    if layout["clear"] is not None:
        assert (layout["clear"] < layout["width"] / 2) == rtl, layout
    assert layout["input"] > 165, layout


def check_dates(page, last_id):
    t = page.t
    def click(key, scope=None):
        page.click(t(key), scope)

    def results():
        return page.visible(".compact-result-item")

    def execute():
        click(SEARCH, page.one(".advanced-search-submit-row"))

    name = "Dates-" + page.language
    with page.check("Range and list errors identify the date control and block submission"):
        page.drawer("advanced_search")
        page.one(".advanced-search-page")
        select(page, TARGET, "advanced_search.resource.aggregations")
        select(page, FIELD, "advanced_search.field.date_opened")
        select(page, OPERATOR, "advanced_search.operator.between")
        page.wait.until(lambda _: len(page.visible(DATE)) == 2)
        start, end = page.visible(DATE)
        fill_date(page, start, "2025-01-01T08:25")
        fill_date(page, end, "2025-01-01T08:24")
        page.see(t("advanced_search.validation.datetime_range"))
        assert not page.button(t(SAVE)).is_enabled()
        assert not page.button(t(SEARCH), page.one(".advanced-search-submit-row")).is_enabled()
        page.one(".advanced-search-condition .q-field--error")
        fill_date(page, end, "2025-01-01T08:27")
        page.wait.until(lambda _: page.button(t(SAVE)).is_enabled())
        execute()
        page.wait.until(lambda _: len(results()) == 1)
        assert results()[0].get_attribute("id") == f"compact-result-aggregations-{last_id}"
        select(page, OPERATOR, "advanced_search.operator.is_one_of")
        values = page.field(t("webui.render_condition.input.values_comma_separated_c3e84e2f"))
        values.send_keys("2025-02-29 08:25")
        page.see(t("advanced_search.validation.datetime").format(example="2025-01-31 14:30"))
        assert not page.button(t(SAVE)).is_enabled()
        page.capture("date-validation-" + page.language, target=values)
        assert values.get_attribute("value") == "2025-02-29 08:25"
        page.select_field_text(values)
        values.send_keys("2025-01-01 08:25:01, 2026-01-01 04:00")
        page.wait.until(lambda _: page.button(t(SAVE)).is_enabled())
        assert values.get_attribute("value") == "2025-01-01 08:25:01, 2026-01-01 04:00"
        execute()
        page.wait.until(lambda _: len(results()) == 25)
        assert page.button(t(NEXT)).is_enabled()
        click("webui.select_advanced_search.button.reset_507afbb7", page.one(".advanced-search-submit-row"))
        page.wait.until(lambda _: not results())
    with page.check("Date opened after 08:25 in Dubai and paging with a draft"):
        select(page, FIELD, "advanced_search.field.date_opened")
        select(page, OPERATOR, "advanced_search.operator.greater_than")
        date = page.one(DATE)
        check_layout(page, date)
        fill_date(page, date, "2025-01-01T08:25")
        page.wait.until(lambda _: page.button(t(SAVE)).is_enabled())
        check_layout(page, date)
        page.capture("date-desktop-" + page.language, target=date)
        page.errors()
        page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width": 375, "height": 840, "deviceScaleFactor": 1, "mobile": False,
        })
        try:
            page.capture("date-narrow-" + page.language, target=date)
            check_layout(page, date)
        finally:
            page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
            page.driver.execute_async_script("""
                const done = arguments[0];
                requestAnimationFrame(() => requestAnimationFrame(() => done()));
            """)
            record_resize_notifications(page)
        execute()
        page.wait.until(lambda _: len(results()) == 25)
        fill_date(page, date, "2027-01-01T08:25")
        click(NEXT)
        page.wait.until(lambda _: len(results()) == 1)
        assert results()[0].get_attribute("id") == f"compact-result-aggregations-{last_id}"
        assert date.get_attribute("value") == "2027-01-01T08:25"
        fill_date(page, date, "2025-01-01T08:25")
    with page.check("Saved date retains its instant on create, edit, reopen and execute"):
        click(SAVE)
        dialog = saved_search_dialog(page)
        page.fill(t("webui.save_search.input.name_76ae569a"), name)
        click("webui.save_search.button.save_53b01f94", dialog)
        page.wait.until(lambda _: not page.visible(".q-dialog__inner > .q-card"))
        page.button(t(UPDATE))
        response = page.api.get("/api/v1/saved-searches", params={"q": name, "scope": "owned"})
        response.raise_for_status()
        saved, = response.json()["items"]
        path = f"/api/v1/saved-searches/{saved['id']}"
        def stored():
            return page.api.get(path).json()["definition"]["request"]["where"]["and"][0]["value"]
        assert datetime.fromisoformat(stored()) == datetime.fromisoformat("2025-01-01T04:25:00Z")
        fill_date(page, page.one(DATE), "2025-01-01T08:26")
        click(UPDATE)
        page.wait.until(lambda _: datetime.fromisoformat(stored()) == datetime.fromisoformat("2025-01-01T04:26:00Z"))
        click("webui.select_advanced_search.button.open_saved_search_8bef667f")
        dialog = saved_search_dialog(page)
        card = page.wait.until(lambda _: next((c for c in page.visible(".q-card", dialog)
            if any(plain(label.text) == name for label in c.find_elements("css selector", ".font-semibold"))), False))
        click("webui.load_saved_page.button.open_2606a7e0", card)
        page.wait.until(lambda _: not page.visible(".q-dialog__inner > .q-card"))
        assert page.one(DATE).get_attribute("value") == "2025-01-01T08:26"
        start = len(page.events())
        execute()
        page.wait.until(lambda _: len(results()) == 25)
        assert not page.button(t(NEXT)).is_enabled()
        assert any(e["path"] == path + "/execute" and e["status"] == 200 for e in page.events()[start:])
        page.drawer("dashboard")
        page.one(".dashboard-overview-primary")
    with page.check("Saved search administration uses the same UTC boundaries"):
        click("privilege.search.saved_search.administrator.name")
        for key, value in (("created_from", "2025-01-01T00:15"), ("created_before", "2030-01-01T03:30")):
            control = page.field(t("saved_search.administration.filter." + key))
            fill_date(page, control, value)
        start = len(page.events())
        click("webui.open_saved_search_dialog.button.apply_filters_63a71659")
        event = page.wait.until(lambda _: next((e for e in page.events()[start:]
            if e["path"] == "/api/v1/saved-searches/administration" and "created_from" in e["query"]), None))
        params = parse_qs(event["query"])
        assert params["created_from"] == ["2024-12-31T20:15:00Z"]
        assert params["created_before"] == ["2029-12-31T23:30:00Z"]
        assert event["status"] == 200
        page.see(name)
        page.errors()


def main():
    connection = dict(item.split("=", 1) for item in shlex.split(os.environ["DATABASE_URL"]))
    assert connection["dbname"].startswith("erms_webui_test_")
    assert os.environ["MESSAGING_LISTENER_DATABASE_URL"] == os.environ["DATABASE_URL"]
    parser = argparse.ArgumentParser()
    for key in ("browser", "url", "api", "scope"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args, _ = parser.parse_known_args()
    args.maildev_url = None
    driver = create_driver(args.browser, args.output)
    try:
        page = Acceptance(driver, args)
        version = page.api.get("/api/v1/preferences").json()["version"]
        page.api.put("/api/v1/preferences", headers={"If-Match": str(version)},
                     json={"working_timezone": "Asia/Dubai", "language_tag": "en"}).raise_for_status()
        driver.execute_cdp_cmd("Emulation.setTimezoneOverride", {"timezoneId": "America/New_York"})
        driver.set_window_size(1440, 1100)
        driver.get(args.url + "/")
        page.login()
        last_id = fixture(page)
        check_dates(page, last_id)
        page.settings()
        page.language_change("ar")
        check_dates(page, last_id)
        page.report["complete"] = True
        (args.output / "browser-results.json").write_text(json.dumps(page.report, indent=2))
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
