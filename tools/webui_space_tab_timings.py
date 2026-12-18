"""Measure tab selection, usable fields and final counts on a disposable hierarchy."""
import json
import time
from uuid import uuid4


BASE = "/api/v1/physical-spaces"


def _create_site(api, fields, code, order, counts):
    response = api.post(BASE + "/sites", json={
        **fields, "levels": ["site", *counts], "code": code,
        "name": "Archive " + code, "storage_order": order,
    })
    response.raise_for_status()
    path = f"{BASE}/sites/{response.json()['id']}/wizard"
    request = api.post(path + "/confirm", headers={"If-Match": "1", "Idempotency-Key": str(uuid4())},
                       json={"children_per_parent": counts, "security_level_id": fields["security_level_id"],
                             "hierarchy_version": 1})
    assert request.status_code == 202, request.text
    return wait_for_hierarchy(api, path)


def wait_for_hierarchy(api, path):
    """Wait for the background job separately from the browser response."""
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        time.sleep(1)
        work = api.get(path + "/status").json()
        if work["state"] == "succeeded":
            return work["processed"]
        assert work["state"] != "failed", work
    raise TimeoutError("The test hierarchy did not finish in time")


def _measure(page, tab, selection, empty):
    # Wait for the preceding button animation before starting the browser clock.
    time.sleep(0.24)
    before = len(page.events())
    sample = page.driver.execute_async_script("""
        const [tab, empty, expectedSlots, done] = arguments;
        const button = document.querySelector('[data-space-tab="' + tab + '"]');
        const heading = document.querySelector('[data-space-heading]');
        const start = performance.now();
        let selected = null, dom = null, paint = null;
        function tick() {
            const active = button.getAttribute('aria-pressed') === 'true';
            const now = Math.round(performance.now() - start);
            if (active && selected === null) selected = now;
            const panel = document.querySelector('[data-space-panel="' + tab + '"][aria-busy=false]');
            const ready = active && panel && (tab === 'history' ? panel.querySelector('[data-space-page-size]') :
                    tab === 'properties' ? panel.querySelector('[data-space-actions]') &&
                        panel.querySelector('[data-space-properties]')?.innerText.trim() :
                    panel.innerText.includes(empty));
            if (ready && dom === null) {
                dom = now;
                requestAnimationFrame(() => {paint = Math.round(performance.now() - start)});
            }
            const complete = tab !== 'properties' ||
                panel?.querySelector('[data-space-capacity][aria-busy=false] [data-space-measure=slots]')
                    ?.querySelector('[dir="ltr"]')?.innerText.trim() === expectedSlots.toLocaleString('en-US');
            if (ready && complete) {
                requestAnimationFrame(() => done({
                    selected, dom, paint, complete: Math.round(performance.now() - start),
                    retained: heading.isConnected && button.isConnected
                }));
            } else if (now > 37500) done({timeout: true});
            else requestAnimationFrame(tick);
        }
        button.click();
        tick();
    """, tab, empty, {"Site": 76800, "Room": 19200, "Small Site": 4}[selection])
    calls = [(e["path"] + ("?" + e["query"] if e["query"].startswith("part=") else ""),
              e["milliseconds"], e["status"]) for e in page.events()[before:]
             if e["path"].startswith(BASE)]
    with (page.args.output / "tab-clicks.jsonl").open("a") as output:
        print(json.dumps(dict(tab=tab, selection=selection, api=calls, **sample)), file=output)
    assert sample.get("retained"), (selection, tab, sample)
    assert all(status == 200 for _, _, status in calls)
    if tab == "properties":
        assert sorted(path.partition("?")[2] for path, _, _ in calls) == ["part=capacity", "part=properties"]
    else:
        assert len(calls) == (2 if tab == "holdings" and selection != "Room" else 1), calls
        assert all(path.endswith(("/" + tab, "/boxes")) for path, _, _ in calls), calls


def measure_tabs(page, role, level, contact, wording):
    with page.check("Measure Properties, Holdings and Event history on large and small Sites"):
        fields = dict(creating_role_id=role, contact_user_id=contact, security_level_id=level,
                      address="Sample", telephone="1234", box_usage="required", box_limit=4)
        assert _create_site(page.api, fields, "AW", 1, dict(room=4, bay=10, row=2, shelf=20, slot=48)) == 78524
        assert _create_site(page.api, fields, "ST", 2, dict(room=1, shelf=2, slot=2)) == 7
        page.activate(page.one("button.erms-nav-link", wording("title")))
        page.see("Archive AW")
        summary = "[data-space-summary] [data-space-heading]"
        page.one(summary)
        page.driver.set_script_timeout(42)
        tree = "[data-space-tree] button"
        for selection, code in (("Site", "AW"), ("Room", "RM01"), ("Small Site", "ST")):
            if selection == "Room" and not any("RM01" in b.text for b in page.visible(tree)):
                page.activate(page.visible(tree + "[aria-expanded=false]")[0])
            if selection != "Site":
                page.activate(page.wait.until(lambda _: next(
                    (b for b in page.visible(tree) if code + " ·" in b.text), False)))
                name = "Archive ST" if code == "ST" else "Room 1"
                page.wait.until(lambda _: name in page.one(summary).text)
            page.activate(page.one("button[data-space-open]"))
            page.one("[data-space-tab=properties]")
            page.one("[data-space-capacity][aria-busy=false]")
            for _ in range(3):
                for tab in ("history", "holdings", "properties"):
                    _measure(page, tab, selection, wording("no_holdings"))
            page.click(wording("back_tree"))
            page.one(summary)
