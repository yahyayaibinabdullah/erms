"""Select the Bay itself and check the final box positions in both languages."""

from urllib.parse import parse_qs
from uuid import uuid4

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys


def finish_order(page, count):
    """Release the reviewed plan. Check each trip before and after the handover."""
    page.one("[data-move-release]").send_keys(Keys.ENTER)
    page.wait.until(lambda _: not page.visible("[data-bulk-assignment]"))
    version = 1
    for trip, first in enumerate(range(0, count, 5), 1):
        if trip > 1:
            page.one('[data-work-trip="1"]').send_keys(Keys.ENTER)
        for stage, index in (("pick", 0), ("place", 1)):
            scope = page.one(f'[data-order-work][data-order-trip="{trip}"][data-order-version="{version}"]')
            if scope.get_attribute("data-order-stage") != stage:
                page.visible("[data-work-tabs] button", scope)[index].send_keys(Keys.ENTER)
            page.wait.until(lambda _: page.visible(f'[data-order-stage="{stage}"] [data-move-unit]'))
            if count == 1 and page.args.scope == "physical-orders":
                page.capture(f"work-{stage}-{page.language}", target=scope)
                if stage == "pick":
                    page.one("[data-order-print]").send_keys(Keys.ENTER)
                    sheet = page.one("[data-paper-preview]")
                    page.one("[data-paper-submit]")
                    page.capture("picklist-preview-" + page.language, target=sheet)
                    page.one("[data-work-back]").send_keys(Keys.ENTER)
                    page.wait.until(lambda _: not page.visible("[data-paper-preview]"))
                    assert scope.get_attribute("data-order-version") == str(version)
            units = page.visible("[data-move-unit]", scope)
            assert len(units) == min(5, count - first)
            for unit in units:
                unit.send_keys(Keys.SPACE)
            page.wait.until(lambda _: page.one("[data-work-review]").is_enabled())
            page.one("[data-work-review]").send_keys(Keys.ENTER)
            page.one("[data-work-verified]").send_keys(Keys.SPACE)
            page.one("[data-work-submit]").send_keys(Keys.ENTER)
            version += 1
            page.one(f'[data-order-work][data-order-version="{version}"]')
    page.one("[data-work-close]").send_keys(Keys.ENTER)
    page.wait.until(lambda _: not page.visible("[data-order-work]"))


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

    def make_bay(room, number, size=3):
        bay = child(room, f"BY0{number}", number)
        shelf = child(child(bay, "RW01"), "SH01")
        return [child(shelf, f"SL{i:02d}", i) for i in range(1, size + 1)]

    def press(scope, selector):
        page.one(selector, scope=scope).send_keys(Keys.ENTER)

    for language in ("en", "ar"):
        if page.language != language:
            page.language_change(language, on_settings=False)
        with page.check(language + " select a Bay as a destination and confirm both placement methods"):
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
            if page.args.scope == "physical-orders":
                sample = make_bay(room, 3, 5)
                make_bay(room, 4, 10)
            post(f"/sites/{sid}/publish", headers=version(sid))
            if page.args.scope == "physical-orders":
                for place in sample:
                    unit = post(f"/sites/{sid}/boxes", headers={"Idempotency-Key": str(uuid4())})
                    path = f"/boxes/{unit['id']}"
                    location = dict(
                        current_space_id=place, assigned_space_id=place, reason="Initial placement"
                    )
                    preview = post(path + "/placement-preview", location)
                    post(
                        path + "/placement",
                        dict(location, review_token=preview["review_token"]),
                        {"If-Match": str(unit["version"]), "Idempotency-Key": str(uuid4())},
                    )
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
            if page.args.scope == "physical-orders":
                with page.check("Plan five boxes together and check five different slots"):
                    page.activate(page.one("button[data-space-child=room] [dir=ltr]", "RM01"))
                    wait_for_selection(code + "/RM01")
                    page.activate(page.one("button[data-space-child=bay] [dir=ltr]", "BY03"))
                    wait_for_selection(code + "/RM01/BY03")
                    button("open_details")
                    button("holdings")
                    button("holdings_bulk")
                    work = page.one("[data-bulk-assignment]")
                    press(work, "[data-bulk-open=destination]")
                    picker = page.one("[data-bulk-picker]")
                    press(picker, "[data-space-choice=room]")
                    press(picker, '[data-space-choice=bay][aria-label^="BY04 "]')
                    page.one("[data-space-choice=row]", scope=picker)
                    button("bulk_use", picker)
                    page.one("[data-bulk-strategy]", scope=work)
                    press(work, "[data-plan=recommend_run]")
                    page.wait.until(lambda _: len(page.visible("[data-bulk-run]", work)) == 5)
                    page.capture("five-range-" + language, target=work)
                    press(work, "[data-range-accept]")
                    press(work, "[data-plan=bulk_per_item]")
                    page.wait.until(lambda _: len(page.visible("[data-item-target]", work)) == 5)
                    page.capture("five-items-" + language, target=work)
                    page.visible("[data-item-choose]", work)[0].send_keys(Keys.ENTER)
                    picker = page.one("[data-bulk-picker]")
                    locked = page.one('[data-space-choice=slot][aria-label*="/SL02 "]', scope=picker)
                    assert not locked.is_enabled()
                    press(picker, '[data-space-choice=slot][aria-label*="/SL06 "]')
                    page.capture("five-slot-" + language, target=picker)
                    button("mo_slot_use", picker)
                    button("loc_back", work)
                    press(work, "[data-plan=bulk_branches]")
                    press(work, "[data-map-branch]")
                    picker = page.one("[data-bulk-picker]")
                    press(picker, "[data-space-choice=row]")
                    press(picker, "[data-space-choice=shelf]")
                    page.wait.until(lambda _: page.visible("[data-space-choice=slot]", picker))
                    button("bulk_use", picker)
                    page.one("[data-change-branch]", scope=work)
                    page.capture("five-map-" + language, target=work)
                    press(work, "[data-branches-auto]")
                    page.wait.until(lambda _: len(page.visible("[data-item-target]", work)) == 5)
                    for i in range(1, 6):
                        page.one(
                            f'[dir=ltr][aria-label="{code}/RM01/BY04/RW01/SH01/SL0{i}"]',
                            f"SH01/SL0{i}",
                            scope=work,
                        )
                    page.capture("five-allocated-" + language, target=work)
                    press(work, "[data-use-destinations]")
                    button("review_move", work)
                    page.one("[data-review-confirm]", scope=work)
                    button("loc_back", work)
                    button("bulk_cancel", work)
                    page.wait.until(lambda _: not page.visible("[data-bulk-assignment]"))
                    button("back_tree")
                    page.activate(page.one("[data-space-tree] button", code + " · " + code))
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
                    reads = [
                        r
                        for r in page.events("requests-started.jsonl")[start:]
                        if r["path"] == base + "/bulk/spaces"
                    ]
                    assert len(reads) == 1, reads
                button("bulk_use", picker)
                page.one("[data-bulk-strategy]", scope=work)
                assert not page.button(wording("review_move"), work).is_enabled()
                if strategy == "relative":
                    with page.check(
                        language + " choose a range, edit a slot and allocate inside a mapped shelf"
                    ):
                        press(work, "[data-plan=recommend_run]")
                        page.one("[data-range-map]", scope=work)
                        page.wait.until(lambda _: len(page.visible("[data-bulk-run]", work)) == 3)
                        page.visible("[data-bulk-run]", work)[1].send_keys(Keys.ENTER)
                        page.one('[data-bulk-run][aria-pressed=true][aria-label$="SL02"]', scope=work)
                        page.capture("range-" + language, target=work)
                        press(work, "[data-range-accept]")
                        page.one("[data-range-map]", scope=work)
                        page.one("[data-plan=bulk_per_item]", scope=work)
                        button("review_move", work)
                        press(work, "[data-review-row=box]")
                        assert (
                            address + "/RW01/SH01/SL02"
                            in page.one("[data-review-screen=detail]", scope=work).text
                        )
                        press(work, "[data-review-list]")
                        button("loc_back", work)
                        press(work, "[data-plan=bulk_per_item]")
                        page.one("[data-item-target]", scope=work)
                        page.capture("per-item-" + language, target=work)
                        press(work, "[data-item-choose]")
                        slot_picker = page.one("[data-bulk-picker]")
                        press(slot_picker, '[data-space-choice=slot][aria-label*="/SL01 "]')
                        page.capture("slot-picker-" + language, target=slot_picker)
                        button("mo_slot_use", slot_picker)
                        page.one("[dir=ltr]", address + "/RW01/SH01/SL01", scope=work)
                        button("loc_back", work)
                        page.one("[data-range-map]", scope=work)
                        press(work, "[data-plan=bulk_branches]")
                        press(work, "[data-map-branch]")
                        branch_picker = page.one("[data-bulk-picker]")
                        press(branch_picker, "[data-space-choice=row]")
                        press(branch_picker, "[data-space-choice=shelf]")
                        page.wait.until(lambda _: page.visible("[data-space-choice=slot]", branch_picker))
                        button("bulk_use", branch_picker)
                        page.one("[data-change-branch]", scope=work)
                        page.capture("mapped-" + language, target=work)
                        press(work, "[data-branches-auto]")
                        page.one("[dir=ltr]", address + "/RW01/SH01/SL01", scope=work)
                        page.capture("allocated-" + language, target=work)
                        press(work, "[data-use-destinations]")
                        button("review_move", work)
                        page.one("[data-review-confirm]", scope=work)
                        button("loc_back", work)
                        button("bulk_reset", work)
                        press(work, "[data-bulk-open=destination]")
                        picker = page.one("[data-bulk-picker]")
                        press(picker, "[data-space-choice=room]")
                        press(picker, f'[data-space-choice=bay][aria-label^="{destination} "]')
                        page.one("[data-space-choice=row]", scope=picker)
                        button("bulk_use", picker)
                press(work, f"[data-bulk-option={strategy}]")
                page.wait.until(lambda _: page.button(wording("review_move"), work).is_enabled())
                page.capture("strategy-" + strategy + "-" + language, target=work)
                button("review_move", work)
                page.one("[data-review-confirm]", scope=work)
                slot = "SL03" if strategy == "relative" else "SL01"
                assert wording("bulk_" + strategy) in work.text
                press(work, "[data-review-row=box]")
                assert (
                    address + "/RW01/SH01/" + slot in page.one("[data-review-screen=detail]", scope=work).text
                )
                press(work, "[data-review-list]")
                button("loc_back", work)
                page.one(f"[data-bulk-option={strategy}][aria-pressed=true]", scope=work)
                button("review_move", work)
                page.one("[data-review-confirm]", scope=work)
                page.capture("review-" + strategy + "-" + language, target=work)
                press(work, "[data-review-confirm]")
                if strategy == "relative" and page.args.scope == "physical-orders":
                    with page.check("Review a competing hold and recover the original plan"):
                        page.one("[data-move-release]")
                        rival = post(f"/sites/{sid}/boxes", headers={"Idempotency-Key": str(uuid4())})
                        item = dict(kind="box", id=rival["id"])
                        plan = dict(mode="move", items=[item], mappings=[dict(item, destination_id=expected)])
                        plan["review_token"] = post("/bulk/preview", plan)["review_token"]
                        held = post("/moves", dict(proposal=plan), {"Idempotency-Key": str(uuid4())})
                        page.one("[data-move-release]").send_keys(Keys.ENTER)
                        panel = page.one("[data-order-conflicts]")
                        page.wait.until(
                            lambda _: box["code"] in panel.text
                            and f"MV-{held['id']:03d}" in panel.text
                            and address + "/RW01/SH01/" + slot in panel.text
                        )
                        assert rival["code"] not in panel.text
                        assert page.api.get(base + url).json()["current_space_id"] == a[2]
                        page.capture("move-conflict-" + language, target=panel)
                        post(
                            f"/moves/{held['id']}/actions",
                            dict(
                                action="cancel",
                                version=held["version"],
                                revision=held["revision"],
                                confirmed=True,
                                reason="Withdraw competing trip",
                            ),
                            {"Idempotency-Key": str(uuid4())},
                        )
                        press(panel, "button")
                        page.one("[data-bulk-option=relative][aria-pressed=true]", scope=work)
                        button("review_move", work)
                        press(work, "[data-review-confirm]")
                finish_order(page, 1)
                saved = page.api.get(base + url).json()
                assert (saved["current_space_id"], saved["assigned_space_id"]) == (expected, a[2])
                button("back_tree")
        with page.check("Find the completed move in the order list and check its history"):
            page.activate(page.one("[data-boxes]"))
            boxes = page.one("[data-box-directory]")
            page.wait.until(lambda _: page.visible("[data-box-row]", boxes))
            page.capture("box-directory-" + language, target=boxes)
            page.activate(page.one("[data-moves]"))
            board = page.one("[data-move-orders]")
            press(board, "[data-order-filters]")
            page.one("[data-order-extra]", scope=board)
            page.capture("order-filters-" + language, target=board)
            page.check_dialog_field_layout(board)
            workers = page.field(wording("mo_worker"))
            workers.send_keys(Keys.ARROW_DOWN)
            page.wait.until(lambda _: page.visible('[role="option"]'))
            workers.send_keys(Keys.ESCAPE)
            press(board, "[data-order-filters]")
            press(board, "[data-order-new]")
            picker = page.one("[data-bulk-picker]")
            press(picker, "[data-bulk-option=search]")
            page.one("[data-bulk-empty]", scope=picker)
            start = len(page.events("requests-started.jsonl"))
            assert len(page.visible("[data-bulk-filters] .q-field", picker)) == 2
            press(picker, "[data-space-filters]")
            page.one("[data-space-extra]", scope=picker)
            assert len(page.visible("[data-bulk-filters] .q-field", picker)) == 4
            assert not page.one("[data-bulk-search]", scope=picker).is_enabled()
            page.capture("order-search-" + language, target=picker)
            assert not any(
                r["path"] == base + "/bulk/spaces" for r in page.events("requests-started.jsonl")[start:]
            )
            fields = page.visible("[data-bulk-filters] .q-field", picker)
            fields[-1].click()
            security = page.api.get(
                base + "/bulk/filters", params={"kind": "security", "selected_id": level}
            ).json()["items"][0]
            level_choice = page.wait.until(
                lambda _: next(
                    (el for el in page.visible(".q-menu [role=option]") if security["name"] in el.text), False
                )
            )
            level_choice.click()
            page.wait.until(lambda _: page.one("[data-bulk-search]", scope=picker).is_enabled())
            press(picker, "[data-space-filters]")
            page.one('[data-space-filters][aria-expanded="false"]', scope=picker)
            assert "1" in page.one("[data-space-filters]", scope=picker).text
            search_text = fields[0].find_element(By.CSS_SELECTOR, "input")
            search_text.send_keys(code, Keys.ENTER)
            page.wait.until(lambda _: len(page.visible("[data-bulk-locate]", picker)) == 5)
            press(picker, "[data-space-filters]")
            press(picker, "[data-reset-options]")
            press(picker, "[data-bulk-next]")
            page.wait.until(
                lambda _: any(el.text == "2" for el in page.visible("[aria-current=page]", picker))
            )
            reads = [
                parse_qs(r["query"])
                for r in page.events("requests-started.jsonl")[start:]
                if r["path"] == base + "/bulk/spaces"
            ]
            assert len(reads) == 2 and [q["offset"] for q in reads] == [["0"], ["5"]], reads
            assert all(
                q["q"] == [code] and q["ceiling_id"] == [str(level)] and q["limit"] == ["5"] for q in reads
            ), reads
            button("finder_clear", picker)
            page.one("[data-bulk-empty]", scope=picker)
            assert not page.one("[data-bulk-search]", scope=picker).is_enabled()
            search_text.send_keys(code + "/RM01/BY01", Keys.ENTER)
            press(picker, "[data-space-choice=bay]")
            page.wait.until(lambda _: page.button(wording("bulk_use"), picker).is_enabled())
            button("bulk_use", picker)
            draft = page.one("[data-bulk-assignment]")
            assert not page.visible("[data-bulk-option=home]", draft)
            page.capture("new-order-" + language, target=draft)
            button("bulk_cancel", draft)
            page.wait.until(lambda _: not page.visible("[data-bulk-assignment]"))
            query = page.field(wording("mo_query"))
            query.send_keys(box["code"], Keys.ENTER)
            page.wait.until(
                lambda _: len(page.visible("[data-move-open]", board)) == 2
                and code in board.text
                and wording("mo_complete") in board.text
            )
            orders = page.visible("[data-move-open]", board)
            expected = [item.text for item in orders]
            page.capture("orders-" + language, target=board)
            page.check_dialog_field_layout(board)
            original = page.driver.get_window_size()
            try:
                page.driver.set_window_size(390, 940)
                page.capture("order-narrow-" + language, target=board)
                page.check_dialog_field_layout(board)
                assert page.driver.execute_script(
                    "return arguments[0].scrollWidth <= arguments[0].clientWidth + 1", board
                )
            finally:
                page.driver.set_window_size(original["width"], original["height"])
            orders[0].send_keys(Keys.ENTER)
            work = page.one("[data-order-work][data-order-stage=pick]")
            assert box["code"] in work.text and not page.visible("[data-work-review]", work)
            page.visible("[data-work-tabs] button", work)[2].send_keys(Keys.ENTER)
            page.one("[data-order-stage=history]")
            page.wait.until(lambda _: all(wording(name) in work.text for name in ("mo_pick", "mo_place")))
            page.capture("order-history-" + language, target=work)
            press(work, "[data-work-close]")
            page.wait.until(lambda _: not page.visible("[data-order-work]"))
            assert [item.text for item in page.visible("[data-move-open]", board)] == expected
            assert query.get_attribute("value") == box["code"]
            page.activate(page.one("[data-sites]"))
