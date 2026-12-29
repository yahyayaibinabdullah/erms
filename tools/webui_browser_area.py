"""Select the Bay itself and check the final box positions in both languages."""

from uuid import uuid4

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys


def check_area(page, role, level, contact, wording, button, wait_for_selection):
    base = "/api/v1/physical-spaces"

    def post(path, data=None, headers=None):
        result = page.api.post(base + path, json=data, headers=headers or {})
        result.raise_for_status()
        return result.json()

    def version(node):
        return {"If-Match": str(page.api.get(f"{base}/nodes/{node}").json()["version"])}

    def child(parent, code, order=1):
        return post(
            f"/nodes/{parent}/children",
            dict(code=code, name=code, storage_order=order, security_level_id=level),
            version(parent),
        )["id"]

    def make_bay(room, number):
        bay = child(room, f"BY0{number}", number)
        shelf = child(child(bay, "RW01"), "SH01")
        return [child(shelf, f"SL0{i}", i) for i in (1, 2, 3)]

    def press(scope, selector):
        page.one(selector, scope=scope).send_keys(Keys.ENTER)

    for language in ("en", "ar"):
        with page.check(language + " select a Bay as a destination and confirm both placement methods"):
            if page.language != language:
                page.language_change(language, on_settings=False)
            code = "AREA-" + language.upper()
            site = post(
                "/sites",
                dict(
                    levels=["site", "room", "bay", "row", "shelf", "slot"],
                    creating_role_id=role,
                    code=code,
                    name=code,
                    security_level_id=level,
                    storage_order=1,
                    address="Archive Road",
                    telephone="+971 123",
                    contact_user_id=contact,
                    box_usage="required",
                ),
            )
            sid = site["id"]
            room = child(sid, "RM01")
            a, b = make_bay(room, 1), make_bay(room, 2)
            post(f"/sites/{sid}/publish", headers=version(sid))
            box = post(f"/sites/{sid}/boxes", headers={"Idempotency-Key": str(uuid4())})
            url = f"/boxes/{box['id']}"
            data = dict(current_space_id=a[2], assigned_space_id=a[2], reason="Initial placement")
            preview = post(url + "/placement-preview", data)
            post(
                url + "/placement",
                dict(data, review_token=preview["review_token"]),
                {"If-Match": str(box["version"]), "Idempotency-Key": str(uuid4())},
            )
            page.activate(page.one("button.erms-nav-link", wording("title")))
            page.one("button[data-space-open-title]")
            site_button = page.one("[data-space-tree] button", code + " · " + code)
            if site_button.get_attribute("aria-current") != "true":
                page.activate(site_button)
            wait_for_selection(code)
            for strategy, source, destination, expected in (
                ("relative", "BY01", "BY02", b[2]),
                ("available", "BY02", "BY01", a[0]),
            ):
                if strategy == "available":
                    page.activate(page.one("[data-space-tree] button", code + " · " + code))
                    wait_for_selection(code)
                page.activate(page.one("button[data-space-child=room] [dir=ltr]", "RM01"))
                wait_for_selection(code + "/RM01")
                page.activate(page.one("button[data-space-child=bay] [dir=ltr]", source))
                wait_for_selection(code + "/RM01/" + source)
                button("open_details")
                button("holdings")
                button("holdings_bulk")
                work = page.one("[data-bulk-assignment]")
                press(work, "[data-bulk-open=destination]")
                picker = page.one("[data-bulk-picker]")
                address = code + "/RM01/" + destination
                if strategy == "relative":
                    press(picker, "[data-space-choice=room]")
                    press(picker, f'[data-space-choice=bay][aria-label^="{destination} "]')
                    page.one("[data-space-choice=row]", scope=picker)
                else:
                    press(picker, "[data-bulk-option=search]")
                    page.one("[data-bulk-empty]", scope=picker)
                    start = len(page.events("requests-started.jsonl"))
                    fields = page.visible("[data-bulk-filters] .q-field", picker)
                    fields[0].find_element(By.CSS_SELECTOR, "input").send_keys(destination, Keys.ENTER)
                    press(picker, "[data-space-choice=bay]")
                page.wait.until(
                    lambda _: address in picker.text and page.button(wording("bulk_use"), picker).is_enabled()
                )
                page.capture("bay-" + strategy + "-" + language, target=picker)
                if strategy == "available":
                    reads = [r for r in page.events("requests-started.jsonl")[start:]
                             if r["path"] == base + "/bulk/spaces"]
                    assert len(reads) == 1, reads
                button("bulk_use", picker)
                page.one("[data-bulk-strategy]", scope=work)
                assert not page.button(wording("review_move"), work).is_enabled()
                press(work, f"[data-bulk-option={strategy}]")
                page.wait.until(lambda _: page.button(wording("review_move"), work).is_enabled())
                page.capture("strategy-" + strategy + "-" + language, target=work)
                button("review_move", work)
                page.button(wording("confirm_assignment"), work)
                slot = "SL03" if strategy == "relative" else "SL01"
                assert address + "/RW01/SH01/" + slot in work.text
                assert wording("bulk_" + strategy) in work.text
                button("loc_back", work)
                page.one(f"[data-bulk-option={strategy}][aria-pressed=true]", scope=work)
                button("review_move", work)
                page.button(wording("confirm_assignment"), work)
                page.capture("review-" + strategy + "-" + language, target=work)
                button("confirm_assignment", work)
                page.wait.until(lambda _: not page.visible("[data-bulk-assignment]"))
                saved = page.api.get(base + url).json()
                assert (saved["current_space_id"], saved["assigned_space_id"]) == (expected, a[2])
                button("back_tree")
