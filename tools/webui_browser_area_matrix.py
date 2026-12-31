"""Verify both group placement methods and exact destinations in Chrome."""

from uuid import uuid4

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from tools.check_webui_browser import plain
from tools.webui_browser_area import finish_order

BASE = "/api/v1/physical-spaces"
LEVELS = ("site", "building", "floor", "room", "bay", "row", "shelf", "slot")


def check_matrix(page, role, level, contact, wording, button, wait_for_selection):
    """Use the API only for fixture setup and an independent check of each saved box."""
    ids = {}
    kinds = {}
    boxes = []
    homes = []
    current = []

    def post(path, data=None, headers=None):
        result = page.api.post(BASE + path, json=data, headers=headers or {})
        assert result.is_success, (path, result.text)
        return result.json()

    def version(node):
        return {"If-Match": str(page.api.get(f"{BASE}/nodes/{node}").json()["version"])}

    def site(code, levels, branches, *, slots_per_shelf=2):
        data = dict(
            levels=levels,
            creating_role_id=role,
            code=code,
            name=code,
            security_level_id=level,
            storage_order=1,
            address="Archive Road",
            telephone="+971 123",
            contact_user_id=contact,
            box_usage="required",
        )
        if levels[-1] == "shelf":
            data["terminal_limit"] = 4
        ids[code] = post("/sites", data)["id"]
        kinds[code] = "site"

        def add(parent, label, position):
            address = parent + "/" + label
            body = dict(code=label, name=label, storage_order=position, security_level_id=level)
            ids[address] = post(f"/nodes/{ids[parent]}/children", body, version(ids[parent]))["id"]
            kinds[address] = levels[address.count("/")]
            return address

        for branch in range(1, branches + 1):
            parent = code
            if "building" in levels:
                parent = add(code, f"BL0{branch}", branch)
                for label in ("FL01", "RM01", "BY01"):
                    parent = add(parent, label, 1)
            row = add(
                parent,
                "RW01" if "building" in levels else f"RW0{branch}",
                1 if "building" in levels else branch,
            )
            for n in (1, 2):
                shelf = add(row, f"SH0{n}", n)
                if levels[-1] == "slot":
                    for slot in range(1, slots_per_shelf + 1):
                        add(shelf, f"SL{slot:02d}", slot)
        post(f"/sites/{ids[code]}/publish", headers=version(ids[code]))

    def place(address):
        sid = ids[address.split("/")[0]]
        box = post(f"/sites/{sid}/boxes", headers={"Idempotency-Key": str(uuid4())})
        url = f"/boxes/{box['id']}"
        data = dict(current_space_id=ids[address], assigned_space_id=ids[address], reason="Initial placement")
        preview = post(url + "/placement-preview", data)
        post(
            url + "/placement",
            dict(data, review_token=preview["review_token"]),
            {"If-Match": str(box["version"]), "Idempotency-Key": str(uuid4())},
        )
        boxes.append(box)
        homes.append(address)
        current.append(address)

    def open_site(code):
        root = page.one("[data-space-tree] button", code + " · " + code)
        if root.get_attribute("aria-current") != "true":
            page.activate(root)
        wait_for_selection(code)
        button("open_details")
        button("holdings")

    def press(scope, selector):
        page.one(selector, scope=scope).send_keys(Keys.ENTER)

    def pick(work, field, address, browse=False):
        if field is not None:
            press(work, f"[data-bulk-open={field}]")
        picker = page.one("[data-bulk-picker]")
        if browse:
            page.one("[aria-current=location]", scope=picker)
            if kinds[address] == "site":
                button("sites", picker)
                selector = f'[data-space-choice=site][aria-label^="{address} "]'
                page.wait.until(lambda _: page.visible("[data-space-choice=site]", picker))
                if not page.visible(selector, picker):
                    press(picker, "[data-bulk-next]")
                press(picker, selector)
            else:
                parent, *children = address.split("/")
                for child in children:
                    parent += "/" + child
                    press(picker, f'[data-space-choice={kinds[parent]}][aria-label^="{child} "]')
            page.one("[aria-current=location]", address.split("/")[-1], scope=picker)
        else:
            press(picker, "[data-bulk-option=search]")
            page.one("[data-bulk-empty]", scope=picker)
            start = len(page.events("requests-started.jsonl"))
            field_box = page.visible("[data-bulk-filters] .q-field", picker)[0]
            field_box.find_element(By.CSS_SELECTOR, "input").send_keys(address, Keys.ENTER)
            press(picker, f'[data-space-choice={kinds[address]}][aria-label^="{address} "]')
        use = "mo_slot_use" if field is None and kinds[address]=="slot" else "bulk_use"
        page.wait.until(
            lambda _: address in picker.text and page.button(wording(use), picker).is_enabled()
        )
        button(use, picker)
        page.wait.until(lambda _: not page.visible("[data-bulk-picker]"))
        if field is not None:
            page.one(f"[data-bulk-open={field}] [dir=ltr]", address, scope=work)
        if not browse:
            reads = [
                r for r in page.events("requests-started.jsonl")[start:] if r["path"] == BASE + "/bulk/spaces"
            ]
            assert len(reads) == 1, reads

    def move(source, destination, method, expected):
        # Track all boxes. A Shelf move must leave the box on the other Shelf in place.
        moving = [i for i, old in enumerate(current) if old == source or old.startswith(source + "/")]
        assert len(moving) == len(expected) and moving, (moving, source, expected)
        label = (
            kinds[source]
            + " to "
            + (kinds[destination] if destination else "multiple shelves")
            + " "
            + method
        )
        with page.check(label):
            record = page.report["checks"][-1]
            record.update(source=source, destination=destination, expected=expected)
            page.one("[data-space-panel=holdings][aria-busy=false]")
            button("holdings_bulk")
            work = page.one("[data-bulk-assignment]")
            if source != root:
                pick(work, "source", source, browse=kinds[source] == "site")
            else:
                page.one("[data-bulk-open=source] [dir=ltr]", source, scope=work)
            if method == "manual":
                button("bulk_per_item", work)
                for i, address in zip(moving, expected, strict=True):
                    page.one("[dir=ltr]", boxes[i]["code"], scope=work)
                    controls = [
                        item
                        for item in page.visible("button", work)
                        if item.text.endswith(wording("mo_item_choose"))
                    ]
                    assert controls, work.text
                    controls[0].send_keys(Keys.ENTER)
                    pick(work, None, address)
                    page.one("[dir=ltr]", address, scope=work)
                button("mo_item_use", work)
            else:
                pick(work, "destination", destination, browse=method == "relative")
            if method in ("manual", "exact"):
                assert not page.visible("[data-bulk-strategy]", work)
            else:
                choices = page.one("[data-bulk-strategy]", scope=work)
                if kinds[source] == kinds[destination]:
                    assert not page.button(wording("review_move"), work).is_enabled()
                    for key in ("relative", "available"):
                        page.one(f"[data-bulk-option={key}]", scope=choices)
                    press(choices, f"[data-bulk-option={method}]")
                else:
                    assert method == "available" and wording("bulk_available") in choices.text
                    assert not page.visible("[data-bulk-option=relative]", choices)
            page.wait.until(lambda _: page.button(wording("review_move"), work).is_enabled())
            button("review_move", work)
            confirm = page.one("[data-review-confirm]", scope=work)
            assert wording("mo_inspect") in plain(confirm.text), repr(confirm.text)
            if method in ("relative", "available"):
                assert wording("bulk_" + method) in plain(work.text), work.text
            assert len(page.visible("[data-review-row=box]", work)) == len(moving)
            if method == "manual" or kinds[source] == "site":
                page.capture("matrix-" + page.language + "-" + method, target=work)
            for i, address in zip(moving, expected, strict=True):
                press(work, f"""[data-review-row=box][data-review-id="{boxes[i]['id']}"]""")
                detail = page.one("[data-review-screen=detail]", scope=work)
                assert not page.visible("[data-review-confirm]", work)
                for text in (boxes[i]["code"], current[i], address, homes[i]):
                    assert text in detail.text, (text, detail.text)
                press(work, "[data-review-list]")
                page.one("[data-review-screen=list]", scope=work)
            press(work, "[data-review-confirm]")
            finish_order(page, len(moving))
            for i, address in zip(moving, expected, strict=True):
                current[i] = address
            record["saved"] = []
            for i, box in enumerate(boxes):
                saved = page.api.get(f"{BASE}/boxes/{box['id']}").json()
                pair = (saved["current_space_id"], saved["assigned_space_id"])
                assert pair == (ids[current[i]], ids[homes[i]]), (label, pair, current[i], homes[i])
                record["saved"].append(dict(box=box["code"], current=current[i], assigned=homes[i]))

    def large_review(code, language):
        """Check all four pages, the packed member, and the single group confirmation."""
        source = code + "/RW01/SH01"
        target = code + "/RW02/SH01"
        site(code, ("site", "row", "shelf", "slot"), 2, slots_per_shelf=20)
        for n in range(1, 21):
            place(source + f"/SL{n:02d}")
        fixture = page.api.get("/api/v1/aggregations", params={"limit": 50})
        fixture.raise_for_status()
        unit = next(row for row in fixture.json() if row["aggregation_number"] == "PACK-" + language)
        path = f"/api/v1/aggregations/{unit['id']}"
        page.api.post(path + "/location", headers={"If-Match": str(page.api.get(path).json()["version"])},
                      json=dict(current_box_id=boxes[0]["id"], assigned_box_id=boxes[0]["id"],
                                reason="Initial placement")).raise_for_status()
        page.activate(page.one("button.erms-nav-link", wording("title")))
        page.one("button[data-space-open-title]")
        open_site(code)
        button("holdings_bulk")
        work = page.one("[data-bulk-assignment]")
        pick(work, "source", source)
        pick(work, "destination", target)
        press(work, "[data-bulk-option=relative]")
        start = len(page.events("requests-started.jsonl"))
        button("review_move", work)
        page.one("[data-review-screen=list]", scope=work)
        assert wording("mo_inspect") in plain(page.one("[data-review-confirm]", scope=work).text)
        assert "40" in page.one("[data-review-spaces]", scope=work).text
        assert len(page.visible("[data-box-picture=closed]", work)) == 5
        page.capture("group-20-" + language, target=work)
        if page.args.browser in {"chrome", "edge"}:
            page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                "width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": False})
            try:
                page.wait.until(lambda _: page.driver.execute_script("return innerWidth === 390"))
                page.capture("group-narrow-" + language, target=work)
                assert page.driver.execute_script("""
                    const panel = arguments[0], list = panel.querySelector('[data-review-screen=list]');
                    return list.scrollWidth <= list.clientWidth + 1 &&
                        panel.querySelector('[data-review-confirm]').getBoundingClientRect().bottom <= innerHeight;
                """, work)
            finally:
                page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
        press(work, "[data-review-spaces]")
        page.one("[data-review-screen=capacity]", scope=work)
        assert wording("bulk_review_reserved") in plain(work.text), work.text
        page.capture("group-capacity-" + language, target=work)
        assert len(page.visible("[data-review-capacity]", work)) == 2
        page.activate(page.one("[data-review-breakdown] .q-item", scope=work))
        page.wait.until(lambda _: len(page.visible("[data-review-capacity]", work)) == 7)
        press(work, "[data-space-next]")
        page.one("[data-review-capacity] [dir=ltr]", source + "/SL06", scope=work)
        press(work, "[data-review-list]")
        press(work, f"""[data-review-row=box][data-review-id="{boxes[0]['id']}"]""")
        row = page.one("[data-review-aggregation]", scope=work)
        assert "PACK-" + language in row.text
        row.send_keys(Keys.ENTER)
        page.one("[data-review-aggregation][aria-expanded=true]", scope=work)
        page.capture("group-member-" + language, target=work)
        press(work, "[data-review-list]")
        for index in range(4):
            if index:
                press(work, "[data-space-next]")
            page.one(f"""[data-review-row=box][data-review-id="{boxes[index * 5]['id']}"]""", scope=work)
            rows = page.visible("[data-review-row=box]", work)
            assert [int(r.get_attribute("data-review-id")) for r in rows] == [
                b["id"] for b in boxes[index * 5:index * 5 + 5]]
        press(work, f"""[data-review-row=box][data-review-id="{boxes[-1]['id']}"]""")
        assert target + "/SL20" in page.one("[data-review-screen=detail]", scope=work).text
        assert not page.one("[data-review-next]", scope=work).is_enabled()
        press(work, "[data-review-previous]")
        page.one("[data-review-screen=detail] [dir=ltr]", boxes[-2]["code"], scope=work)
        press(work, "[data-review-list]")
        page.one(f"""[data-review-row=box][data-review-id="{boxes[-2]['id']}"]""", scope=work)
        press(work, "[data-review-confirm]")
        finish_order(page, 20)
        events = [r["path"] for r in page.events("requests-started.jsonl")[start:] if "/bulk/" in r["path"]]
        assert events == [BASE + "/bulk/preview"], events
        for i, box in enumerate(boxes, 1):
            saved = page.api.get(f"{BASE}/boxes/{box['id']}").json()
            assert saved["current_space_id"] == ids[target + f"/SL{i:02d}"]
            assert saved["assigned_space_id"] == ids[source + f"/SL{i:02d}"]
        assert page.api.get(path).json()["current_box_id"] == boxes[0]["id"]
        button("back_tree")

    for language in ("en", "ar"):
        if page.language != language:
            page.language_change(language, on_settings=False)
        with page.check("Review and move 20 boxes with a packed aggregation"):
            boxes.clear()
            homes.clear()
            current.clear()
            large_review("BATCH-" + language.upper(), language)
        boxes.clear()
        homes.clear()
        current.clear()
        root, other, short = [prefix + "-" + language.upper() for prefix in ("GROUP", "MIRROR", "FINAL")]
        left = root + "/BL01/FL01/RM01/BY01/RW01"
        right = left.replace("BL01", "BL02")

        def slots(row, number):
            return [row + f"/SH0{s}/SL0{number}" for s in (1, 2)]

        with page.check("Open group assignment at the Site"):
            site(root, LEVELS, 2)
            site(other, LEVELS, 1)
            site(short, ("site", "row", "shelf"), 2)
            for home in slots(left, 2):
                place(home)
            page.activate(page.one("button.erms-nav-link", wording("title")))
            page.one("button[data-space-open-title]")
            open_site(root)

        move(root, other, "relative", slots(left.replace(root, other), 2))
        move(other, root, "available", slots(left, 1))
        for depth in range(1, 6):
            source = "/".join(left.split("/")[: depth + 1])
            target = "/".join(right.split("/")[: depth + 1])
            move(source, target, "relative", slots(right, 1))
            move(target, source, "available", slots(left, 1))
        move(left + "/SH01", right + "/SH01", "relative", slots(right, 1)[:1])
        move(right + "/SH01", left + "/SH01", "available", slots(left, 1)[:1])

        # The two home reservations force the return to use two different Shelves.
        room = left.split("/BY")[0]
        bay = right.split("/RW")[0]
        pair = [right + "/SH01/SL01", right + "/SH01/SL02"]
        move(room, bay, "available", pair)
        move(bay, left, "available", slots(left, 1))
        move(left, right + "/SH01", "available", pair)
        move(right + "/SH01", room, "available", slots(left, 1))
        move(left, None, "manual", slots(right, 2))
        move(slots(right, 2)[0], slots(left, 1)[0], "exact", slots(left, 1)[:1])
        button("back_tree")
        with page.check("Open a Site with terminal Shelves"):
            place(short + "/RW01/SH01")
            open_site(short)
        move(short + "/RW01/SH01", short + "/RW02/SH01", "exact", [short + "/RW02/SH01"])
        move(short + "/RW02", short + "/RW01/SH02", "exact", [short + "/RW01/SH02"])
        button("back_tree")
