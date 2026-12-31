"""Exercise physical space administration in the disposable browser fixture."""


def seed_spaces(*, request_browser=False):
    import psycopg
    from tools.seed_webui_regression import disposable_url
    with psycopg.connect(disposable_url()) as connection:
        connection.execute("SELECT set_config('app.event_source','seeding',true)")
        if request_browser:
            connection.execute("""INSERT INTO users(name,email)
                SELECT 'Zed '||n,'zed'||n||'@test.invalid' FROM generate_series(1,6) n""")
        role = connection.execute("""INSERT INTO roles(code,name,org_unit_id,profile_id,security_level_id)
            SELECT 'ARCHIVE','Archive manager',r.org_unit_id,p.id,r.security_level_id
            FROM roles r CROSS JOIN profiles p WHERE r.code='admin' AND p.code='SPACE_MANAGER' RETURNING id""").fetchone()[0]
        connection.execute("""INSERT INTO user_role_assignments(role_id,user_id)
            SELECT %s,id FROM users WHERE email='admin@test.invalid'""",(role,))
        connection.execute("SELECT set_config('app.user_id',(SELECT id::text FROM users WHERE email='admin@test.invalid'),true)")
        if request_browser:
            connection.execute("""INSERT INTO user_role_assignments(role_id,user_id)
                SELECT %s,id FROM users WHERE email IN ('zed1@test.invalid','zed2@test.invalid')""",(role,))
            connection.execute("""INSERT INTO user_credentials(user_id,password_hash,must_change_password)
                SELECT reviewer.id,c.password_hash,false FROM users reviewer CROSS JOIN users admin
                JOIN user_credentials c ON c.user_id=admin.id
                WHERE reviewer.email='zed1@test.invalid' AND admin.email='admin@test.invalid'""")
        for language in ("en","ar"):
            item=connection.execute("""INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,medium)
                   SELECT %s,%s,c.id,r.org_unit_id,'physical' FROM classifications c CROSS JOIN roles r
                   WHERE c.is_terminal AND r.id=%s ORDER BY c.id LIMIT 1 RETURNING id""",
                   ("PACK-"+language,"Packing "+language,role)).fetchone()[0]
            connection.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
                   SELECT %s,'role',%s,id FROM permissions WHERE code IN ('aggregation.view','aggregation.location.change','aggregation.physical_request.create','aggregation.physical_request.fulfil')
                   ON CONFLICT DO NOTHING""",(item,role))
            if request_browser:
                for n in range(1,11):
                    other=connection.execute("""INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,medium)
                           SELECT %s,%s,c.id,r.org_unit_id,'physical' FROM classifications c CROSS JOIN roles r
                           WHERE c.is_terminal AND r.id=%s ORDER BY c.id LIMIT 1 RETURNING id""",
                           (f"GROUP-{language}-{n}",f"Purchase {n} {language}",role)).fetchone()[0]
                    connection.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
                           SELECT %s,'role',%s,id FROM permissions WHERE code IN ('aggregation.view','aggregation.location.change','aggregation.physical_request.create','aggregation.physical_request.fulfil')
                           ON CONFLICT DO NOTHING""",(other,role))
            connection.execute("""INSERT INTO records(aggregation_id,record_number,title,medium,date_originated)
                VALUES (%s,%s,%s,'physical',now())""",
                (item, "2026/047/"+language.upper(), "Delivery receipt" if language == "en" else "إيصال التسليم"))



def enable_site_notices(feature="space-wizard"):
    import psycopg
    from psycopg.rows import dict_row
    from backend.services.api.messaging.notification_registry import initialize_registry
    from tools.configure_hold_notifications import configure
    from tools.seed_webui_regression import disposable_url

    initialize_registry()
    with psycopg.connect(disposable_url(), row_factory=dict_row) as c:
        admin = c.execute("SELECT id FROM users WHERE email='admin@test.invalid'").fetchone()["id"]
        c.execute("SELECT set_config('app.user_id',%s,true),set_config('app.event_source','seeding',true)", (str(admin),))
        configure(c, admin, "Archive operations", feature)


def check_placement_review(page, editor, language, wording, address, old_address):
    """Check the home comparison and confirmation before and after scrolling."""
    page.wait.until(lambda _: wording("loc_proposed") in editor.text)
    for key in ("loc_existing", "loc_new_home", "loc_replace"):
        assert wording(key) in editor.text
    assert old_address in page.one("[data-existing-home]", scope=editor).text
    assert address in page.one("[data-new-home]", scope=editor).text

    def check_layout(narrow):
        page.wait.until(lambda _: page.driver.execute_script("""
            const [card, rtl, narrow] = arguments;
            const details = card.querySelector('[data-placement-details]');
            const bounds = selector => card.querySelector(selector).getBoundingClientRect();
            const footer = bounds('[data-placement-footer]');
            const box = bounds('[data-placement-confirm] .q-checkbox__inner');
            const label = bounds('[data-placement-confirm] .q-checkbox__label');
            const save = bounds('[data-placement-save]');
            const oldHome = bounds('[data-existing-home]');
            const newHome = bounds('[data-new-home]');
            return details.scrollWidth <= details.clientWidth + 1 &&
                details.getBoundingClientRect().bottom <= footer.top + 1 &&
                box.top >= footer.top && label.bottom <= save.top && save.bottom <= innerHeight &&
                (box.left > label.left) === rtl &&
                (narrow ? newHome.top >= oldHome.bottom && details.scrollHeight > details.clientHeight
                        : (newHome.left < oldHome.left) === rtl && newHome.top < oldHome.bottom);
        """, editor, language == "ar", narrow))

    check_layout(False)
    editor.screenshot(str(page.args.output / ("placement-review-" + language + ".png")))
    if page.args.browser in {"chrome", "edge"}:
        page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width": 375, "height": 667, "deviceScaleFactor": 1, "mobile": False})
        try:
            check_layout(True)
            editor.screenshot(str(page.args.output / ("placement-footer-" + language + ".png")))
            page.driver.execute_script("""
                const body = arguments[0].querySelector('[data-placement-details]');
                body.scrollTop = body.scrollHeight;
            """, editor)
            check_layout(True)
            editor.screenshot(str(page.args.output / ("placement-homes-" + language + ".png")))
        finally:
            page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
        check_layout(False)


def check_site_actions_without_wizard(page, wording):
    actions = page.one("[data-space-actions]")
    page.button(wording("edit_site_levels"), actions)
    assert wording("wizard") not in actions.text


def check_spaces(page):
    from urllib.parse import parse_qs

    from tools.check_webui_browser import plain
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support.expected_conditions import staleness_of

    base = "/api/v1/physical-spaces"
    def choose(kind,query):
        response = page.api.get(f"{base}/setup-options/{kind}",params={"q":query})
        response.raise_for_status()
        return response.json()["items"][0]["id"]

    role = choose("creating-roles","ARCHIVE")
    level = choose("security","")
    contact = choose("contacts","admin@test.invalid")
    def wording(key):
        return page.t("spaces.ui."+key)
    if page.args.scope == "physical-grid":
        check_space_grid(page, role, level, contact, wording)
        return
    if page.args.scope == "physical-tabs":
        from tools.webui_space_tab_timings import measure_tabs
        measure_tabs(page, role, level, contact, wording)
        return
    if page.args.scope == "physical-finder":
        check_storage_finder(page, role, level, contact, wording)
        return
    def check_icon(element, kind, label_selector):
        # Check the loaded shape and its position beside the visible text.
        script = """
            const [element, kind, selector, rtl] = arguments;
            const use = element.querySelector('svg use');
            const label = element.querySelector(selector);
            if (!use || !label || use.href.baseVal !== '/static/physical-spaces/levels.svg#' + kind)
                return false;
            const shape = use.getBBox();
            const icon = use.closest('.q-icon').getBoundingClientRect();
            const text = label.getBoundingClientRect();
            return shape.width > 0 && shape.height > 0 && icon.width > 0 && text.width > 0 &&
                (rtl ? icon.left >= text.right - 1 : icon.right <= text.left + 1);
        """
        page.wait.until(lambda _:page.driver.execute_script(script,element() if callable(element) else element,
                        kind,label_selector,page.language=="ar"),
                        f"Expected the {kind} icon before its label in {page.language}")
    def check_level_menu(levels):
        for kind in levels:
            item = page.one(".q-menu [role=option]",wording(kind))
            check_icon(item,kind,".q-item__label")
    def activate_picker(control):
        # Wait for the moving dialog to put the button under its click target.
        page.wait.until(lambda _:page.driver.execute_script("""
            const button = arguments[0], rect = button.getBoundingClientRect();
            const popup = button.closest('.q-dialog__inner');
            return !popup.getAnimations().length &&
                button.contains(document.elementFromPoint(rect.x+rect.width/2, rect.y+rect.height/2));
        """,control))
        page.activate(control)
    def close_level_menu():
        ActionChains(page.driver).send_keys(Keys.ESCAPE).perform()
        page.wait.until(lambda _:not page.visible(".q-menu [role=option]"))
    def check_tree_selection(kind, code, name):
        def selected():
            return page.one('[data-space-tree] button[aria-current="true"]', code+" · "+name)
        assert plain(selected().accessible_name) == wording(kind)+" · "+code+" · "+name
        check_icon(selected,kind,".nicegui-grid > div")
        check_icon(lambda:page.one("[data-space-heading]"),kind,"[data-space-title]")
    def button(key,scope=None):
        if key in ("properties","holdings","history"):
            control = page.one(f'button[data-space-tab="{key}"]',scope=scope)
        elif key == "open_details":
            control = page.one("button[data-space-open]", scope=scope)
        elif key == "place_box":
            control = page.one("button[data-place-box]", scope=scope)
        elif key=="req_approve":
            control=page.one("[data-item-action=approve]",scope=scope)
        elif key=="close":
            control=page.wait.until(lambda _:next((e for e in page.visible("button",scope)
                if plain(e.text).casefold()==wording(key).casefold()),None))
        else:
            control=page.button(wording(key),scope)
        if key in ("properties","holdings","history") or (scope is not None and
                page.driver.execute_script("return !!arguments[0].closest('.q-dialog')",control)):
            # A dialog can still move while its controls become visible. Use native keyboard activation.
            control.send_keys(Keys.ENTER)
        else:
            page.activate(control)
        if key in ("properties","holdings","history","open_details"):
            target="properties" if key=="open_details" else key
            page.one(f'[data-space-tab="{target}"][aria-pressed="true"]')
            page.one(f'[data-space-panel="{target}"][aria-busy=false]')
            assert not page.visible("[data-space-tree]")
        if key=="close" and scope is not None:
            page.wait.until(lambda _:staleness_of(scope)(page.driver) or not scope.is_displayed())
    def holdings_group(key):
        selector = f'button[data-holdings-group="{key}"]'
        if not page.visible(selector+'[aria-pressed=true]'):
            page.activate(page.one(selector))
        page.one(selector+'[aria-pressed=true]')
        return page.one('[data-space-panel=holdings][aria-busy=false]')
    def register_here():
        button("holdings_register", page.one("[data-holdings-actions]"))
        form = page.one("[data-holdings-register]")
        page.check_dialog_field_layout(form)
        button("holdings_register", form)
        page.wait.until(lambda _:not page.visible("[data-holdings-register]"))
        page.one("button[data-holdings-group=waiting][aria-pressed=true]")
    def dialog():
        return page.one(".q-dialog .q-card")
    def finish_resize():
        from tools.webui_browser_shell import record_resize_notifications
        # Let Chrome deliver the viewport resize events before the next dialog check.
        page.driver.execute_async_script("""
            const done = arguments[0];
            requestAnimationFrame(() => requestAnimationFrame(() => done()));
        """)
        record_resize_notifications(page)
    def check_assignment_options(*, checked=False, narrow=False):
        start = len(page.events("requests-started.jsonl"))
        if narrow:
            button("holdings_menu")
            button("holdings_bulk", dialog())
        else:
            button("holdings_bulk")
        waiting_dialog = page.one("[data-holdings-bulk]")
        choice = page.one("[data-waiting-choice]", scope=waiting_dialog)
        if checked:
            page.activate(choice)
            page.wait.until(lambda _: page.button(wording("holdings_review"), waiting_dialog).is_enabled())
            button("holdings_advanced", waiting_dialog)
        else:
            page.click(wording("holdings_advanced"), waiting_dialog)
        page.wait.until(lambda _: not page.visible("[data-holdings-bulk]"))
        options = page.one("[data-bulk-assignment]")
        page.button(wording("recommend_run"), options)
        if not checked and not narrow:
            page.capture("holdings-options-"+page.language, target=options)
        assert len(page.visible("[data-bulk-art]", options)) == (1 if narrow else 2)
        if not checked:
            page.one("[data-bulk-open=source]", scope=options).send_keys(Keys.ENTER)
            picker = page.one("[data-bulk-picker]")
            page.wait.until(lambda _: page.visible("[data-space-choice]", picker))
            page.capture("bulk-picker-"+page.language+("-narrow" if narrow else ""), target=picker)
            page.one("[data-bulk-option=search]", scope=picker).send_keys(Keys.ENTER)
            page.one("[data-bulk-empty]", scope=picker)
            assert wording("bulk_source_search") in plain(picker.text)
            assert not page.visible("[data-bulk-locate]", picker)
            assert not page.one("[data-bulk-search]", scope=picker).is_enabled()
            fields = page.visible("[data-bulk-filters] .q-field", picker)
            assert len(fields) == 2
            before_open = len(page.events("requests-started.jsonl"))
            page.one("[data-space-filters]", scope=picker).send_keys(Keys.ENTER)
            page.one("[data-space-extra]", scope=picker)
            fields = page.visible("[data-bulk-filters] .q-field", picker)
            assert len(fields) == 4 and all(field.size["width"] >= 92 for field in fields)
            assert not any(r["path"].endswith("/bulk/spaces") for r in page.events("requests-started.jsonl")[before_open:])
            if not narrow:
                fields[-1].click()
                levels = page.wait.until(lambda _: page.visible(".q-menu [role=option]"))
                levels[0].click()
                page.wait.until(lambda _: page.one("[data-bulk-search]", scope=picker).is_enabled())
                assert not page.visible("[data-bulk-locate]", picker)
            edit = fields[0].find_element(By.CSS_SELECTOR, "input")
            edit.send_keys("SH", Keys.ENTER)
            page.wait.until(lambda _: len(page.visible("[data-bulk-locate]", picker)) == 5)
            page.check_dialog_field_layout(picker)
            before = fields[0].rect["y"]
            region = page.one("[data-bulk-scroll] .q-scrollarea__container", scope=picker)
            distance = page.driver.execute_script(
                "arguments[0].scrollTop=arguments[0].scrollHeight;return arguments[0].scrollTop", region)
            assert distance > 0 and fields[0].rect["y"] == before
            if not narrow:
                # Paging must use the submitted search. Keep an edit in the input.
                edit.send_keys(Keys.HOME, Keys.SHIFT, Keys.END, Keys.NULL, "no-such-space")
                page.one("[data-bulk-next]", scope=picker).send_keys(Keys.ENTER)
                page.wait.until(lambda _: len(page.visible("[data-bulk-locate]", picker)) == 5 and
                                any(el.text == "2" for el in page.visible("[aria-current=page]", picker)))
                assert edit.get_attribute("value") == "no-such-space"
                edit.send_keys(Keys.ENTER)
                page.wait.until(lambda _: wording("no_locations") in picker.text)
                button("finder_clear", picker)
                page.one("[data-bulk-empty]", scope=picker)
                assert not page.one("[data-bulk-search]", scope=picker).is_enabled()
            page.capture("bulk-search-"+page.language+("-narrow" if narrow else ""), target=picker)
            button("bulk_cancel", picker)
            page.wait.until(lambda _: not page.visible("[data-bulk-picker]"))
            page.one("[data-bulk-option=items]", scope=options).send_keys(Keys.ENTER)
            page.one("[data-unit-empty]", scope=options)
            assert not page.one("[data-unit-search]", scope=options).is_enabled()
            page.one("input[data-unit-query],[data-unit-query] input", scope=options).send_keys(placed_code, Keys.ENTER)
            page.activate(page.one("[data-unit-check]", scope=options))
            page.wait.until(lambda _: page.one("[data-unit-accept]", scope=options).is_enabled())
            summary = page.one("[data-unit-filter-summary]", scope=options)
            # Check the code itself. The heading can wrap on a narrow screen.
            assert page.driver.execute_script("""
                const [label, code] = arguments;
                const walker = document.createTreeWalker(label, NodeFilter.SHOW_TEXT);
                let node;
                while ((node = walker.nextNode()) && !node.data.includes(code)) {}
                if (!node) return false;
                const start = node.data.indexOf(code);
                const range = document.createRange();
                range.setStart(node, start);
                range.setEnd(node, start + code.length);
                const lines = Array.from(range.getClientRects());
                const bounds = label.getBoundingClientRect();
                return lines.length > 0 && lines.every(rect =>
                    Math.abs(rect.top - lines[0].top) < 1 &&
                    rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1);
            """, summary, placed_code), summary.text
            page.capture("bulk-boxes-"+page.language+("-narrow" if narrow else ""), target=options)
            page.one("[data-bulk-option=aggregation]", scope=options).send_keys(Keys.ENTER)
            page.one("[data-unit-empty]", scope=options)
            page.one("[data-bulk-option=browse]", scope=options).send_keys(Keys.ENTER)
            def tree_choice(kind, code):
                return page.wait.until(lambda _: next((item for item in page.visible(
                    f"[data-unit-node={kind}]", options) if code in item.text), None))
            scheme = tree_choice("scheme", "T01")
            assert len(page.visible("[data-unit-node=scheme]", options)) == 4
            page.capture("bulk-schemes-"+page.language+("-narrow" if narrow else ""), target=options)
            scheme.send_keys(Keys.ENTER)
            tree_choice("classification", "B01").send_keys(Keys.ENTER)
            tree_choice("leaf", "C01").send_keys(Keys.ENTER)
            page.one("[data-unit-empty]", scope=options)
            page.one("[data-unit-summary]", scope=options).send_keys(Keys.ENTER)
            page.wait.until(lambda _: placed_code in options.text)
            page.one("[data-unit-accept]", scope=options).send_keys(Keys.ENTER)
            page.wait.until(lambda _: page.visible("[data-bulk-open=destination]", options))
        if checked:
            # A branch opens its children. Only the explicit choice updates the draft.
            page.one("[data-bulk-open=destination]", scope=options).send_keys(Keys.ENTER)
            target = page.one("[data-bulk-picker]")
            rooms = page.wait.until(lambda _: page.visible("[data-space-choice=room]", target))
            rooms[0].send_keys(Keys.ENTER)
            shelves = page.wait.until(lambda _: page.visible("[data-space-choice=shelf]", target))
            destination = shelves[0].get_attribute("aria-label").split(" · ")[0]
            shelves[0].send_keys(Keys.ENTER)
            page.wait.until(lambda _: page.button(wording("bulk_use"), target).is_enabled())
            button("bulk_use", target)
            page.wait.until(lambda _: not page.visible("[data-bulk-picker]") and destination in options.text)
            page.one("[data-bulk-option=home]", scope=options).send_keys(Keys.ENTER)
            page.wait.until(lambda _: wording("bulk_hint_home") in options.text)
            assert not page.button(wording("review_move"), options).is_enabled()
            page.check_dialog_field_layout(options)
        button("bulk_cancel", options)
        page.wait.until(lambda _: not page.visible(".q-dialog"))
        lookups = [parse_qs(event["query"]) for event in page.events("requests-started.jsonl")[start:]
                   if event["path"] == base + "/bulk/filters"]
        assert not any(q.get("kind") == ["site"] and "selected_id" in q for q in lookups), lookups
    def field(key):
        def find(_):
            for control in page.visible(".q-field",dialog()):
                expected = wording(key)
                if control.find_elements(By.CSS_SELECTOR,'[aria-required="true"]') or control.get_attribute("aria-required") == "true":
                    expected = page.t("webui.field_input.text.label_29445dc3").format(label=expected)
                if any(plain(label.text)==expected for label in control.find_elements(By.CSS_SELECTOR,".q-field__label")):
                    return control
        return page.wait.until(find)
    def enter(key,value):
        control = field(key).find_element(By.CSS_SELECTOR,"input")
        page.select_field_text(control)
        control.send_keys(value)
    def option(key,text):
        control = field(key)
        control.click()
        page.wait.until(lambda _:page.visible(".q-menu [role=option]"))
        if text:
            control.find_element(By.CSS_SELECTOR,"input").send_keys(text)
        def choose_visible(_):
            for item in page.visible(".q-menu [role=option]"):
                if not text or text.casefold() in plain(item.text).casefold():
                    item.click()
                    return True
            return False
        page.wait.until(choose_visible)
        page.wait.until(lambda _:not page.visible(".q-menu [role=option]"))
    def within_pane(key):
        button(key,page.one("[data-space-summary]"))
    def translated_fields(form,language):
        page.activate(page.one(".q-expansion-item .q-item__label",
                               page.t("entity_translation_editor.expansion.title"),scope=form))
        page.activate(page.field(page.t("webui.open_editor.select.language_a1337600")))
        page.activate(page.one("[role=option]","العربية · Arabic" if language=="ar" else "English · English"))
        result = {}
        for key,selector in (("name","input"),("description","textarea")):
            label = page.t("entity_translation_editor.input."+key)
            result[key] = page.wait.until(lambda _:next((f.find_element(By.CSS_SELECTOR,selector)
                for f in page.visible(".q-expansion-item .q-field",form)
                if any(plain(el.text)==label for el in f.find_elements(By.CSS_SELECTOR,".q-field__label"))
                and f.find_element(By.CSS_SELECTOR,selector).is_enabled()),None))
        return result
    def wait_for_selection(address):
        page.wait.until(lambda _:not page.visible(".q-dialog") and any(
            plain(node.text)==address for node in page.visible("[data-space-summary] [dir=ltr]")))
    if page.args.scope == "physical-orders":
        from tools.webui_browser_area import check_area
        check_area(page, role, level, contact, wording, button, wait_for_selection)
        return
    if page.args.scope == "physical-area":
        from tools.webui_browser_area import check_area
        from tools.webui_browser_area_matrix import check_matrix
        check_matrix(page, role, level, contact, wording, button, wait_for_selection)
        check_area(page, role, level, contact, wording, button, wait_for_selection)
        return
    def review_levels(address, total, levels):
        review = page.one("[data-space-wizard-review]")
        assert page.one("[data-wizard-total]", scope=review).text == f"{total:,}"
        assert [row.get_attribute("data-wizard-level") for row in page.visible("[data-wizard-level]", review)] == levels
        assert page.one("[data-wizard-address]").get_attribute("textContent") == address
        assert page.one('[data-wizard-level][aria-pressed="true"]').get_attribute("data-wizard-level") == levels[-1]
        assert page.driver.execute_script("""
            const matrix = document.querySelector('[data-wizard-levels]').getBoundingClientRect();
            const focus = document.querySelector('[data-wizard-focus]').getBoundingClientRect();
            return arguments[0] ? matrix.left >= focus.right : matrix.right <= focus.left
        """, page.language == "ar")
    if page.args.scope == "physical-wizard":
        check_wizard(page, role, level, contact, wording, button, dialog, review_levels)
        return
    if page.args.scope == "physical-spaces":
        page.activate(page.one("button.erms-nav-link", wording("title")))
        for language in ("en", "ar"):
            if language != page.language:
                page.language_change(language, on_settings=False)
            with page.check("empty Sites workspace and box navigation"):
                empty = page.one("[data-empty-sites]")
                assert wording("empty_site_setup") in empty.text
                assert not page.visible("[data-space-summary]") and not page.visible("[data-space-tree]")
                create = page.button(wording("create_site"), empty)
                upload = page.button(wording("transfer_import"), empty)
                assert page.driver.execute_script("""
                    const [first, second, sites, boxes, rtl] = arguments;
                    function precedes(start, end) {
                        const a = start.getBoundingClientRect(), b = end.getBoundingClientRect();
                        return Math.abs(a.top - b.top) < 2 && (rtl ? a.left >= b.right : a.right <= b.left);
                    }
                    return precedes(first, second) && precedes(sites, boxes);
                """, create, upload, page.one("[data-sites]"), page.one("[data-boxes]"), language == "ar")
                page.capture("empty-sites-"+language)
                if page.args.browser in {"chrome", "edge"}:
                    from tools.webui_browser_shell import record_resize_notifications
                    page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                        "width":375, "height":812, "deviceScaleFactor":1, "mobile":False})
                    try:
                        page.wait.until(lambda _:page.driver.execute_script("""
                            const [panel, create, upload] = Array.from(arguments, el => el.getBoundingClientRect());
                            return innerWidth === 375 && panel.right <= innerWidth + 1 && panel.left >= -1 &&
                                create.bottom <= upload.top && Math.abs(create.width - upload.width) < 2;
                        """, empty, create, upload))
                        page.capture("empty-sites-narrow-"+language, target=empty)
                    finally:
                        page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
                        record_resize_notifications(page)
                page.activate(page.one("[data-boxes]"))
                page.one("[data-box-directory]")
                page.activate(page.one("[data-sites]"))
                page.one("[data-empty-sites]")
        page.language_change("en", on_settings=False)
    for language in ("en","ar"):
        if language=="ar":
            with page.check("switch to Arabic from the space detail page"):
                page.language_change(language,on_settings=False)
                page.one("button.erms-nav-link",wording("title"))
        code = "ST-"+language.upper()
        name = "Archive "+language
        room = "RM01 · Room 1"
        operation={"physical-transfer":"download a Site and review, cancel, and confirm its import",
                   "physical-scanning":"scanner framing, focus, recovery and confirmation",
                   "physical-requests":"request, approve, dispatch and return physical items"}.get(
                       page.args.scope,"browse Site, edit settings, and save")
        if page.args.scope == "physical-placement":
            with page.check(language+" register and label a box without selecting a Site"):
                page.activate(page.one("button.erms-nav-link",wording("title")))
                tree_button = page.button(wording("back_tree")) if page.visible("[data-space-tab]") else None
                if tree_button:
                    page.activate(tree_button)
                page.activate(page.one("[data-boxes]"))
                directory = page.one("[data-box-directory]")
                if language == "ar":
                    page.wait.until(lambda _: page.visible("[data-box-row]", directory))
                previous_codes = {row.find_element(By.CSS_SELECTOR, "[data-box-code]").text
                                  for row in page.visible("[data-box-row]", directory)}
                button("register_box_unknown",page.one("[data-space-workspace]"))
                registration = page.one("[data-box-registration]")
                choice = page.one("[role=radio]","ARCHIVE · Archive manager",registration)
                choice.send_keys(Keys.SPACE)
                reference = "OFFICE-27" if language == "en" else "وارد-٢٧"
                page.field(wording("external_reference")).send_keys(reference)
                page.check_dialog_field_layout(registration)
                button("register_box_unknown",registration)
                opened = page.one("[data-space-box-details]")
                box_number = page.one('[role=heading][aria-level="2"]', scope=opened).text
                page.see(wording("awaiting_placement"))
                assert reference in opened.text
                button("scan_print",opened)
                label = page.one("[data-scan-label]")
                assert len(page.visible(".q-img", label)) == 2
                button("close",label)
                button("close",opened)
                directory = page.one("[data-box-directory]")
                assert page.field(wording("finder_title")).get_attribute("value") == ""
                page.one("[data-box-code]",box_number,directory)
                rows = {row.find_element(By.CSS_SELECTOR, "[data-box-code]").text: row
                        for row in page.visible("[data-box-row]", directory)}
                assert set(rows) == previous_codes | {box_number}
                row = rows[box_number]
                code_label = page.one("[data-box-code]", scope=row)
                address_label = page.one("[data-box-location=current]", scope=row)
                assert reference in page.one("[data-box-reference]", scope=row).text
                assert wording("holdings_unassigned") in page.one("[data-box-location=assigned]", scope=row).text
                assert wording("awaiting_placement") in address_label.text
                assert wording("directory_no_limit") in page.one("[data-box-capacity]", scope=row).text
                page.wait.until(lambda _: page.driver.execute_script(
                    "return arguments[0].querySelector('[data-box-picture] svg use')?.getBBox().width > 0", row))
                assert page.driver.execute_script("""
                    const [code, address, rtl] = arguments;
                    const a = code.getBoundingClientRect(), b = address.getBoundingClientRect();
                    return rtl ? b.right < a.left : a.right < b.left;
                """, code_label, address_label, language == "ar")
                page.capture("boxes-"+language, target=directory)
                page.activate(address_label)
                opened = page.one("[data-space-box-details]")
                assert box_number in opened.text and wording("holdings_empty_contents") in opened.text
                assert wording("registering_role") in opened.text and wording("box_registered_at") in opened.text
                button("close", opened)
                row.send_keys(Keys.ENTER)
                button("close", page.one("[data-space-box-details]"))
                if page.args.browser in {"chrome","edge"}:
                    page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                        "width":375, "height":812, "deviceScaleFactor":1, "mobile":False})
                    try:
                        page.wait.until(lambda _:page.driver.execute_script("""
                            const [panel, row, code, current]=arguments;
                            return innerWidth === 375 && panel.scrollWidth <= panel.clientWidth+1 &&
                                row.scrollWidth <= row.clientWidth+1 &&
                                current.getBoundingClientRect().top > code.getBoundingClientRect().bottom;
                        """, directory,row,code_label,address_label))
                        page.capture("boxes-narrow-"+language, target=directory)
                    finally:
                        page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
                        finish_resize()
                if page.one("[data-box-sort=code]").get_attribute("aria-pressed") != "true":
                    page.activate(page.one("[data-box-sort=code]"))
                page.activate(page.one("[data-box-sort=code][aria-pressed=true]"))
                page.wait.until(lambda _:page.driver.execute_script("""
                    return document.querySelector('[data-box-code]')?.textContent === arguments[0] &&
                        document.querySelector('[data-box-sort=code]')?.textContent.includes('arrow_downward')
                """, box_number))
                page.activate(page.one("[data-box-code]",box_number))
                opened = page.one("[data-space-box-details]")
                button("pack_item",opened)
                packing = page.one("[data-box-pack]")
                page.one("input[data-pack-search]", scope=packing).send_keys("PACK-")
                page.wait.until(lambda _:len(page.visible("[data-pack-item]", packing)) == 2)
                page.activate(page.one("[data-pack-item] [dir=ltr]","PACK-en",packing))
                button("pack_labels",packing)
                scan = page.one("input[data-pack-code]",scope=packing)
                scan.send_keys("PACK-ar",Keys.ENTER)
                page.see(wording("pack_added"))
                scan.send_keys("PACK-ar",Keys.ENTER)
                page.see(wording("pack_duplicate"))
                button("pack_back_search",packing)
                page.wait.until(lambda _:len(page.visible('[data-pack-item] [aria-checked=true]',packing))==2)
                page.capture("batch-select-"+language,target=packing)
                button("pack_review",packing)
                page.one("[data-pack-save]",scope=packing)
                assert not page.visible("textarea",scope=packing)
                page.wait.until(lambda _:page.one("[data-pack-save]",scope=packing).is_enabled())
                assert len(page.visible("[data-pack-selected]",packing))==2
                page.capture("batch-review-"+language,target=packing)
                page.activate(page.one("[data-pack-back]",scope=packing))
                page.activate(page.one("[data-pack-review]",scope=packing))
                page.wait.until(lambda _:page.one("[data-pack-save]",scope=packing).is_enabled())
                assert not page.visible("textarea",scope=packing)
                page.click(page.t("common.action.cancel"),packing)
                page.wait.until(lambda _:not page.visible("[data-box-pack]"))
                button("close",opened)
                page.activate(page.one("[data-sites]"))
        with page.check(operation):
            site_fields = {
                "levels":["site","room","shelf"],
                "creating_role_id":role,"code":code,"name":name,"security_level_id":level,"storage_order":1,
                "address":"Archive Road","telephone":"+971 123","contact_user_id":contact,"box_usage":"optional","terminal_limit":4}
            if page.args.scope == "physical-spaces" and language == "en":
                for order, (other_code, other_name) in enumerate((
                        ("ST02", "Khor Fakkan Archive"), ("ST03", "Kalba Records Store")), start=2):
                    page.api.post(base+"/sites", json={**site_fields, "code":other_code, "name":other_name,
                                                       "storage_order":order}).raise_for_status()
            if page.args.scope=="physical-requests":
                site_fields["terminal_limit"]=11
            result = page.api.post(base+"/sites", json=site_fields)
            result.raise_for_status()
            site = result.json()
            if page.args.scope=="physical-transfer":
                page.settings()
                page.tab("content")
                control = page.one('[data-setting-key="SITE_EXPORT_DOWNLOAD_PERIOD_HOURS"]')
                assert page.t("settings.field.site_export_download_period_hours.label") in plain(control.text)
                assert page.t("settings.field.site_export_download_period_hours.description") in plain(control.text)
                number = page.one("input", scope=control)
                assert number.get_attribute("value") == "24"
                page.activate(number)
                page.capture("site-download-period-"+language, target=control)
                check_site_transfer(page,site,wording,button,option,enter,language)
                continue
            if page.args.scope=="physical-requests":
                check_request_queue(page,site,level,contact,language,wording,button)
                continue
            if page.args.scope=="physical-scanning":
                check_scan_workbench(page,site,level,wording,button,language)
                continue
            page.activate(page.one("button.erms-nav-link",wording("title")))
            # Wait for the first preview. Do not select its Site twice.
            page.one("button[data-space-open-title]")
            site_button = page.one("[data-space-tree] button", code+" · "+name)
            if site_button.get_attribute("aria-current") != "true":
                page.activate(site_button)
            wait_for_selection(site["full_address"])
            check_tree_selection("site",code,name)
            page.activate(page.one("button[data-space-open-title]"))
            page.one('[data-space-panel="properties"][aria-busy=false]')
            check_icon(page.one("[data-space-heading]"),"site","[data-space-title]")
            page.see(wording("terminal_limit_shelf").upper())
            page.see(wording("reminder_schedule").upper())
            schedule = " · ".join((wording("reminder_days_few").format(days=3),
                                   wording("reminder_one_day"), wording("reminder_at_deadline")))
            assert schedule in plain(page.text())
            assert wording("reminder_days_before") not in plain(page.text())
            button("edit")
            form = dialog()
            assert field("terminal_limit_shelf").find_element(By.CSS_SELECTOR,"input").get_attribute("value") == "4"
            assert field("reminder_days_before").find_element(By.CSS_SELECTOR,"input").get_attribute("value") == "3, 1, 0"
            translated_name = translated_fields(form,language)["name"]
            name = "أرشيف الشارقة" if language == "ar" else "Central records store"
            translated_name.send_keys(name, Keys.TAB)
            page.check_dialog_field_layout(form)
            loan = next(field for field in page.visible(".q-field",form) if wording("loan_days") in plain(field.text))
            element = loan.find_element(By.CSS_SELECTOR,"input")
            element.send_keys(Keys.COMMAND,"a")
            element.send_keys("8")
            page.click(page.t("common.action.save"),form)
            page.wait.until(lambda _:not page.visible(".q-dialog"))
            saved = page.api.get(f"{base}/nodes/{site['id']}").json()
            assert saved["site_settings"]["loan_days"] == 8
            assert saved["name"] == site["name"] and saved["translations"][language]["name"] == name
            check_tree_selection("site",code,name)
        if page.args.scope in ("physical-spaces", "site-administration"):
            with page.check("review Site history, permissions, export, and label"):
                button("open_details")
                heading = page.one("[data-space-heading]")
                controls = [b.id for b in page.visible("[data-space-tab]")]
                button("history")
                assert page.one("[data-space-heading]").id == heading.id
                assert not page.visible("[data-space-actions]")
                assert not page.visible("[data-space-tree]")
                assert not page.visible("[data-space-summary]")
                assert name in page.one("[data-space-heading]").text
                page.wait.until(lambda _:page.visible(".audit-event"))
                history_rows = page.api.get(f"{base}/nodes/{site['id']}/history").json()["items"]
                assert any(history_rows[-1]["correlation_id"][:8] in e.text for e in page.visible("[data-audit-correlation]"))
                size = page.one("[data-space-page-size]")
                page.activate(size)
                page.wait.until(lambda _:next((e for e in page.visible("[role=option]") if plain(e.text)=="5"),None)).click()
                page.wait.until(lambda _:len(page.visible(".audit-event"))==5)
                first = page.visible(".audit-event")[0].text
                button("next")
                page.wait.until(lambda _:page.visible(".audit-event") and page.visible(".audit-event")[0].text!=first)
                button("previous")
                first_row = page.wait.until(lambda _:next((r for r in page.visible(".audit-event") if r.text==first),None))
                assert page.driver.execute_script("""
                    const row=arguments[0], rtl=arguments[1];
                    const icon=row.querySelector('.q-avatar').getBoundingClientRect();
                    const details=row.querySelector('button:last-child').getBoundingClientRect();
                    return rtl ? icon.left>=details.right : icon.right<=details.left;
                """,first_row,language=="ar")
                page.capture("site-history-"+language)
                page.activate(first_row)
                detail = dialog()
                assert name in page.one("[data-space-identity]",scope=detail).text
                page.one(".erms-page-table",scope=detail)
                assert wording("web_application") in detail.text
                page.capture("site-event-"+language,target=detail)
                technical = page.t("disposition.ui.history_technical")
                page.activate(page.one(".q-expansion-item .q-item__label",technical,scope=detail))
                ids = {str(history_rows[0][key]) for key in ("request_id","correlation_id","transaction_id")}
                page.wait.until(lambda _:ids.issubset({e.text for e in page.visible("[dir=ltr]",detail)}))
                button("back_to_history",detail)
                page.wait.until(lambda _:not page.visible(".q-dialog"))
                button("holdings")
                assert not page.visible("[data-space-actions]")
                page.see(wording("no_holdings"))
                page.control(path=f"{base}/nodes/{site['id']}", query="part=capacity", hold=True)
                try:
                    button("properties")
                    fields = page.one("[data-space-properties]")
                    assert wording("reminder_schedule").upper() in fields.text
                    page.one("[data-space-actions]")
                    pending = page.one("[data-space-capacity][aria-busy=true]")
                    assert len(page.visible(".q-skeleton", pending)) == 5
                    top = fields.rect["y"]
                    columns = [cell.rect["x"] for cell in page.visible("[data-space-measure]", pending)]
                    page.capture("properties-loading-" + language)
                finally:
                    page.control()
                page.one("[data-space-capacity][aria-busy=false]")
                assert page.one("[data-space-properties]").id == fields.id
                assert fields.rect["y"] == top
                assert [cell.rect["x"] for cell in page.visible("[data-space-measure]")] == columns
                page.capture("properties-ready-" + language)
                assert [b.id for b in page.visible("[data-space-tab]")] == controls
                assert page.one("[data-space-heading]").id == heading.id
                page.one("[data-space-actions]")
                button("permissions")
                grants = page.one("[data-site-grants]")
                assert name in page.one("[data-space-identity]",scope=grants).text
                assert len(page.visible("[data-grant-role]",grants))==1
                assert len(page.visible("[data-grant]",grants))==7
                page.capture("site-permissions-"+language,target=grants)
                if page.args.browser in ("chrome","edge"):
                    from tools.webui_browser_shell import record_resize_notifications
                    page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                        {"width":375,"height":812,"deviceScaleFactor":1,"mobile":False})
                    try:
                        page.wait.until(lambda _:page.driver.execute_script("""
                            const [card,role,check]=Array.from(arguments,e=>e.getBoundingClientRect());
                            return card.left>=0 && card.right<=innerWidth+1 && role.bottom<=check.top;
                        """,grants,page.visible("[data-grant-role]",grants)[0],page.visible("[data-grant]",grants)[0]))
                        page.capture("site-permissions-narrow-"+language,target=grants)
                    finally:
                        page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride",{})
                        record_resize_notifications(page)
                page.click(page.t("common.action.cancel"),grants)
                button("transfer_export")
                export = page.one("[data-site-export]")
                assert name in page.one("[data-space-identity]",scope=export).text
                assert [c.get_attribute("aria-checked") for c in page.visible("[role=checkbox]",export)]==["false","false"]
                page.capture("site-export-"+language,target=export)
                page.click(page.t("common.action.cancel"),export)
                button("scan_print")
                artwork = page.one("[data-scan-label]")
                assert name in artwork.text and artwork.text.splitlines().count(code)==1
                assert len(page.visible(".q-img",artwork))==2
                assert code in [e.text for e in page.visible("[dir=ltr]",artwork)]
                page.capture("site-label-"+language,target=artwork)
                if page.args.scope=="site-administration":
                    old = page.one("[data-scan-identifier]",scope=artwork).text
                    assert old.startswith("W1-S-")
                    button("scan_retire",artwork)
                    warning = page.one("[data-retire-confirm]")
                    assert name in page.one("[data-space-identity]",scope=warning).text
                    page.click(page.t("common.action.cancel"),warning)
                    page.wait.until(lambda _:not page.visible("[data-retire-confirm]"))
                    assert page.one("[data-scan-identifier]",scope=artwork).text==old
                    button("scan_retire",artwork)
                    button("scan_retire",page.one("[data-retire-confirm]"))
                    page.wait.until(lambda _:any(e.text.startswith("W1-S-") and e.text!=old
                        for e in page.visible("[data-scan-identifier]")))
                    artwork = page.one("[data-scan-label]")
                    assert name in artwork.text
                button("close",artwork)
                button("back_tree")
            if page.args.scope=="site-administration":
                with page.check("create and edit a translated room"):
                    page.click(wording("add_type").format(kind=wording("room")),page.one("[data-space-summary]"))
                    enter("name","Room 1")
                    enter("code","RM01")
                    room_name = "غرفة المطالعة" if language=="ar" else "Reading room"
                    description = "غرفة مطالعة الملفات" if language=="ar" else "Room for reading files"
                    controls = translated_fields(dialog(),language)
                    controls["name"].send_keys(room_name,Keys.TAB)
                    controls["description"].send_keys(description,Keys.TAB)
                    page.check_dialog_field_layout(dialog())
                    page.click(page.t("common.action.save"),dialog())
                    wait_for_selection(code+"/RM01")
                    check_tree_selection("room","RM01",room_name)
                    within_pane("edit")
                    controls = translated_fields(dialog(),language)
                    assert controls["name"].get_attribute("value")==room_name
                    assert controls["description"].get_attribute("value")==description
                    controls["description"].send_keys(" 2",Keys.TAB)
                    page.click(page.t("common.action.save"),dialog())
                    wait_for_selection(code+"/RM01")
                    within_pane("open_details")
                    page.see(description+" 2")
                    button("back_tree")
                continue
        with page.check(language+" register an empty box before building the Site"):
            button("open_details")
            button("holdings")
            holdings_group("waiting")
            page.see(wording("no_registered_boxes"))
            register_here()
            def registered(_):
                rows = page.api.get(f"{base}/sites/{site['id']}/boxes").json()["items"]
                return rows[0]["code"] if len(rows)==1 else False
            box_code = page.wait.until(registered)
            page.click(box_code)
            page.see(wording("registration_site"))
            page.see(page.t("entity_metadata.field.current_location"))
            page.see(page.t("entity_metadata.field.assigned_location"))
            button("delete",page.one("[data-space-box-details]"))
            page.click(page.t("common.action.cancel"),page.one("[data-space-box-delete]"))
            page.wait.until(lambda _:not page.visible("[data-space-box-delete]"))
            button("close",page.one("[data-space-box-details]"))
            button("history")
            page.see(box_code)
            button("holdings")
            page.click(box_code)
            button("delete",page.one("[data-space-box-details]"))
            button("delete",page.one("[data-space-box-delete]"))
            page.see(wording("no_registered_boxes"))
            button("history")
            page.see(wording("history_delete").format(subject=wording("physical_box")))
            page.see(box_code)
            button("back_tree")
            page.see(wording("no_children"))
        with page.check(language+" generate the hierarchy and browse its spaces"):
            button("wizard")
            form = dialog()
            room_count, shelf_count = page.visible("input[type=number]",form)
            for control, value in ((room_count,"2"),(shelf_count,"26")):
                page.select_field_text(control)
                control.send_keys(value)
            button("review",form)
            review_levels(site["full_address"]+"/RM01/SH01", 54, ["room", "shelf"])
            page.capture("space-wizard-"+language)
            page.button(wording("generate"),form).send_keys(Keys.ENTER)
            page.wait.until(lambda _:not page.visible(".q-dialog"))
            page.wait.until(lambda _:room in page.text())
            page.click(room,page.one("[data-space-tree]"))
            page.see(site["full_address"]+"/RM01")
            button("open_details")
            button("history")
            page.see(wording("history_create").format(subject=wording("room")))
            button("back_tree")
            page.see(site["full_address"]+"/RM01")
            page.one('[data-space-tree] button[aria-current="true"]', room)
            button("open_details")
            button("holdings")
            page.see(wording("no_holdings"))
            button("back_tree")
            page.see(site["full_address"]+"/RM01")
            if page.args.scope == "physical-spaces":
                page.one('[data-space-tree] button[aria-current="true"]', room)
                for other in ("Khor Fakkan Archive", "Kalba Records Store"):
                    page.one("[data-space-tree] button", other)
            page.capture("space-tree-"+language)
            page.click(code+" · "+name)
            button("publish")
            button("publish",dialog())
            page.see(wording("published"))
            check_site_actions_without_wizard(page, wording)
        with page.check(language+" place a box and pack a physical aggregation"):
            button("open_details")
            button("holdings")
            register_here()
            placed_code=page.wait.until(registered)
            waiting = holdings_group("waiting")
            page.see(placed_code)
            page.capture("holdings-waiting-"+language, target=waiting)
            page.errors()
            check_assignment_options()
            check_assignment_options(checked=True)
            if page.args.browser in {"chrome", "edge"}:
                page.errors()
                page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                    "width": 375, "height": 812, "deviceScaleFactor": 1, "mobile": False})
                try:
                    finish_resize()
                    check_assignment_options(narrow=True)
                    page.errors()
                finally:
                    page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
                    finish_resize()
            button("holdings_bulk")
            bulk = page.one("[data-holdings-bulk]")
            page.activate(page.one("[data-waiting-choice]", scope=bulk))
            page.wait.until(lambda _:page.button(wording("holdings_review"),bulk).is_enabled())
            button("holdings_review",bulk)
            proposed = page.one("[data-proposed-locations]")
            assert placed_code in proposed.text and site["full_address"]+"/RM01/" in proposed.text
            button("previous",proposed)
            page.wait.until(lambda _:not page.visible("[data-proposed-locations]"))
            button("close",bulk)
            if page.args.scope == "physical-placement":
                page.drawer("aggregations")
                page.fill(page.t("webui.index.input.search_by_number_title_or_description_e21ed520"),"PACK-"+language)
                page.click(page.t("webui.index.button.search_4d02b714"),page.one(".erms-shared-control.items-end"))
                page.activate(page.one('button[aria-label="Open aggregation"]',scope=page.one(".compact-result-item")))
                page.click(page.t("resource_details.details"),page.one(".resource-detail-header"))
                details = page.one(".q-dialog__inner > .q-card")
                page.activate(page.one(".resource-advanced-actions .q-item__label",scope=details))
                page.click(page.t("webui.open_aggregation.button.location_5c67a431"),details)
                current_button = page.one('[data-location-picker="current-space"]')
                movement = current_button.find_element(By.XPATH,"ancestor::*[contains(@class,'q-card')][1]")
                activate_picker(current_button)
                selector = page.one("[data-location-search]")
                page.one(".q-item",scope=page.one("[data-other-locations]",scope=selector)).send_keys(Keys.ENTER)
                button("mark_missing",selector)
                button("loc_use",selector)
                page.click(wording("review_move"),movement)
                summary = page.one('[data-movement-side="current"]',scope=movement)
                assert wording("not_recorded") in summary.text and wording("missing") in summary.text
                assert not page.visible('[data-movement-side="assigned"]',scope=movement)
                details = page.one("[data-movement-impact]",scope=movement)
                assert "2026/047/"+language.upper() in details.text
                save = page.button(page.t("common.action.save"),movement)
                assert not save.is_enabled()
                assert page.driver.execute_script("""
                    const [card, summary, save, rtl] = arguments;
                    const precedes = (first, second) => {
                        const a = first.getBoundingClientRect(), b = second.getBoundingClientRect();
                        return rtl ? a.left >= b.right - 1 : a.right <= b.left + 1;
                    };
                    const header = card.querySelector('[data-movement-header]');
                    const [before, after] = summary.querySelector('.nicegui-grid').children;
                    const item = card.querySelector('[role=listitem]');
                    const footer = save.parentElement;
                    const back = [...footer.querySelectorAll('button')].find(b => b !== save && b.offsetWidth);
                    return precedes(header.firstElementChild, header.lastElementChild) &&
                        precedes(before, after) && precedes(item.firstElementChild, item.lastElementChild) &&
                        precedes(back, save) && precedes(save.querySelector('.q-icon'), save.querySelector('.block'));
                """, movement, summary, save, language == "ar"), f"Review layout in {language}"
                page.capture("movement-review-"+language,target=movement)
                movement.screenshot(str(page.args.output/("movement-dialog-"+language+".png")))
                if page.args.browser in {"chrome","edge"}:
                    from tools.webui_browser_shell import record_resize_notifications
                    page.errors()
                    page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                        "width":375, "height":812, "deviceScaleFactor":1, "mobile":False})
                    try:
                        page.wait.until(lambda _:page.driver.execute_script(
                            "const [card,section,btn]=arguments;const [a,b]=section.querySelectorAll(':scope > .nicegui-grid > div');"
                            "return innerWidth===375 && a && b && a.getBoundingClientRect().bottom<=b.getBoundingClientRect().top+1 && "
                            "card.scrollWidth<=card.clientWidth+1 && btn.getBoundingClientRect().bottom<=innerHeight;",
                            movement,summary,save))
                        page.capture("movement-review-narrow-"+language,target=movement)
                    finally:
                        page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
                        page.driver.execute_async_script(
                            "const done=arguments[0]; requestAnimationFrame(()=>requestAnimationFrame(()=>done()));")
                        record_resize_notifications(page)
                button("loc_back",movement)
                page.wait.until(lambda _:page.visible('[data-location-picker="current-space"]',scope=movement))
                for side in ("assigned","current"):
                    activate_picker(page.one(f'[data-location-picker="{side}-space"]',scope=movement))
                    selector = page.one("[data-location-search]")
                    root_button = page.button(code+" · "+name,selector)
                    page.one('[data-location-art="site"]',scope=root_button)
                    page.activate(root_button)
                    page.wait.until(staleness_of(root_button))
                    page.one('[data-location-art="site"]',scope=selector)
                    assert page.driver.execute_script("""
                        const [panel, rtl] = arguments;
                        const before = (a,b) => {
                            const x = a.getBoundingClientRect(), y = b.getBoundingClientRect();
                            return rtl ? x.left >= y.right - 1 : x.right <= y.left + 1;
                        };
                        const [space,box] = panel.querySelectorAll('.q-tab');
                        const art = panel.querySelector('[data-location-art="site"]');
                        const head = panel.querySelector('[role=heading]').parentElement.parentElement;
                        return getComputedStyle(head).direction === (rtl ? 'rtl' : 'ltr') &&
                            before(head.firstElementChild, head.lastElementChild) && before(space,box) &&
                            before(art,art.nextElementSibling);
                    """,selector,language=="ar")
                    page.capture("location-rooms-"+language+"-"+side,target=selector)
                    selector.screenshot(str(page.args.output/("location-rooms-"+language+"-"+side+".png")))
                    other = page.one("[data-other-locations]", scope=selector)
                    header = page.one(".q-item", scope=other)
                    header.send_keys(Keys.ENTER)
                    page.wait.until(lambda _:wording("missing_reason_hint") in other.text)
                    assert len(page.visible("hr",selector)) >= 2 and page.button(wording("mark_missing"),other)
                    assert len(page.visible(".q-card--bordered",other)) == 2
                    page.capture("other-location-choices-"+language, target=selector)
                    header.send_keys(Keys.ENTER)
                    page.activate(page.one(".q-tab",wording("by_box"),selector))
                    query = page.field(wording("loc_box_query"))
                    page.one("[data-register-box]", scope=selector)
                    first_box = page.wait.until(lambda _: page.visible("[data-box-choice]", selector))[0]
                    query.send_keys("BX000",Keys.ENTER)
                    page.wait.until(staleness_of(first_box))
                    page.wait.until(lambda _:len(page.visible("[data-box-choice]",selector))>=2)
                    if placed_code not in selector.text:
                        button("next",selector)
                    page.wait.until(lambda _:placed_code in selector.text)
                    page.check_dialog_field_layout(selector)
                    if side == "assigned":
                        page.wait.until(lambda _:wording("loc_no_home") in selector.text)
                        assert wording("loc_assign") in selector.text
                        selector.screenshot(str(page.args.output/("location-boxes-"+language+".png")))
                    else:
                        page.wait.until(lambda _:wording("awaiting_placement") in selector.text)
                        page.capture("transport-box-picker-"+language,target=selector)
                        page.select_field_text(query)
                        query.send_keys("no-such-box",Keys.ENTER)
                        page.wait.until(lambda _:wording("no_locations") in selector.text)
                    before = {r["code"] for r in page.api.get(f"{base}/sites/{site['id']}/boxes").json()["items"]}
                    button("register_box",selector)
                    registration = page.one("[data-box-registration]")
                    target_site = page.one("[role=radio]", code+" · "+name,registration)
                    target_site.send_keys(Keys.SPACE)
                    page.check_dialog_field_layout(registration,require_fields=False)
                    page.capture("inline-box-registration-"+language,target=registration)
                    button("register_box",registration)
                    def new_code(_):
                        codes = {r["code"] for r in page.api.get(f"{base}/sites/{site['id']}/boxes").json()["items"]}
                        return next(iter(codes-before),None)
                    created_code = page.wait.until(new_code)
                    if side == "assigned":
                        assigned_code = created_code
                        button("loc_assign",selector)
                        home = page.one("[data-box-placement]")
                        page.button(wording("close"),home).send_keys(Keys.ENTER)
                        page.wait.until(lambda _:not page.visible("[data-box-placement]"))
                        button("loc_assign",selector)
                        home = page.one("[data-box-placement]")
                        activate_picker(page.one('[data-location-picker="assigned-space"]',scope=home))
                        locations = page.wait.until(lambda _:next((n for n in page.visible("[data-location-search]") if n!=selector),None))
                        address = site["full_address"]+"/RM02/SH26"
                        search_field = locations.find_element(By.CSS_SELECTOR,"input")
                        search_field.send_keys(address)
                        button("find_location",locations)
                        page.one("button [dir=ltr]",address,locations).find_element(By.XPATH,"ancestor::button").send_keys(Keys.ENTER)
                        page.wait.until(lambda _:page.one("[data-use-location]",scope=locations).is_enabled())
                        button("loc_use",locations)
                        page.wait.until(lambda _:address in home.text)
                        assert not page.visible("textarea",scope=home)
                        button("loc_review_home",home)
                        save_home = page.one("[data-placement-save]",scope=home)
                        page.wait.until(lambda _:save_home.is_enabled())
                        save_home.send_keys(Keys.ENTER)
                        page.wait.until(lambda _:not page.visible("[data-box-placement]"))
                        page.wait.until(lambda _:page.one("[data-use-location]",scope=selector).is_enabled())
                        button("loc_use",selector)
                    else:
                        placed_code = created_code
                        page.wait.until(lambda _: created_code in selector.text)
                        button("loc_select_box",selector)
                    page.wait.until(lambda _:created_code in movement.text)
                    page.wait.until(lambda _:not page.visible("[data-location-search]"))
                page.one("[data-packing-route]", scope=movement)
                assert not page.visible("textarea", scope=movement)
                assert not page.visible("[data-packing-review]")
                button("review_move",movement)
                page.one("[data-movement-comparison]", scope=movement)
                assert not page.visible("textarea", scope=movement)
                save = page.button(page.t("common.action.save"), movement)
                page.wait.until(lambda _: save.is_enabled())
                page.capture("location-pack-review-"+language, target=movement)
                button("loc_back", movement)
                page.one("[data-packing-route]", scope=movement)
                button("review_move", movement)
                page.one("[data-movement-comparison]", scope=movement)
                assert not page.visible("textarea", scope=movement)
                page.wait.until(lambda _: save.is_enabled())
                page.click(page.t("common.action.save"),movement)
                page.wait.until(lambda _:staleness_of(movement)(page.driver) or not movement.is_displayed())
                page.one('button[data-metadata-box="current"]', placed_code)
                def check_metadata_boxes(inherited):
                    metadata = page.one(".resource-details-dialog .q-card")
                    page.activate(page.one(".q-item__label", page.t("resource_details.advanced_metadata"), metadata))
                    for side, number, location in (("current", placed_code, wording("awaiting_placement")),
                                                   ("assigned", assigned_code, address)):
                        selector = f'.q-expansion-item button[data-metadata-box="{side}"]'
                        link = page.one(selector, number, metadata)
                        cell = link.find_element(By.XPATH, "ancestor::*[contains(@class,'detail-field')][1]")
                        page.driver.execute_script("arguments[0].scrollIntoView({block:'center'})", cell)
                        page.wait.until(lambda _: location in plain(cell.text))
                        if inherited:
                            page.wait.until(lambda _: "PACK-"+language in plain(cell.text))
                        assert page.driver.execute_script("""
                            const [link, rtl] = arguments;
                            const icon = link.querySelector('.q-icon').getBoundingClientRect();
                            const code = link.querySelector('[dir=ltr]');
                            const rect = code.getBoundingClientRect();
                            return getComputedStyle(code).direction === 'ltr' &&
                                (rtl ? icon.left >= rect.right - 1 : icon.right <= rect.left + 1);
                        """, link, language == "ar")
                        link.send_keys(Keys.ENTER)
                        box_dialog = page.one("[data-space-box-details]")
                        assert number in box_dialog.text and location in box_dialog.text
                        button("close", box_dialog)
                    page.capture(("record-" if inherited else "")+"metadata-boxes-"+language, target=cell)
                    metadata.find_element(By.CSS_SELECTOR, "button").send_keys(Keys.ENTER)
                    page.wait.until(lambda _: not page.visible(".resource-details-dialog .q-card"))

                check_metadata_boxes(False)
                page.activate(page.one('.resource-contents-section button[aria-label="Open record"]'))
                page.wait.until(lambda _: any("2026/047/"+language.upper() in h.text
                                              for h in page.visible(".resource-detail-header")))
                page.click(page.t("resource_details.details"),page.one(".resource-detail-header"))
                check_metadata_boxes(True)
                # Wait for the new client to load its language before navigation can cancel that request.
                def bootstraps():
                    return sum(e["path"] == "/api/v1/i18n/bootstrap" and e["status"] == 200
                               for e in page.events())
                previous = bootstraps()
                page.reload()
                page.wait.until(lambda _: bootstraps() > previous)
                page.activate(page.one("button.erms-nav-link",wording("title")))
                page.wait.until(lambda _:page.visible("[data-space-summary] [data-space-open]") or page.visible("[data-space-tab]"))
                if page.visible("[data-space-tree]"):
                    if not page.visible('[data-space-tree] button[aria-current="true"]', scope=None) or not any(
                            plain(e.text) == site["full_address"] for e in page.visible("[data-space-summary] [dir=ltr]")):
                        page.click(code+" · "+name, page.one("[data-space-tree]"))
                    wait_for_selection(site["full_address"])
                    within_pane("open_details")
                button("holdings")
                holdings_group("waiting")
            page.click(placed_code)
            button("place_box",page.one("[data-space-box-details]"))
            editor=page.one("[data-box-placement]")
            address=site["full_address"]+"/RM01/SH01"
            page.one('[data-placement-mode="temporary"][aria-checked="true"]',scope=editor)
            activate_picker(page.one('[data-placement-mode="permanent"]',scope=editor))
            page.one('[data-placement-mode="permanent"][aria-checked="true"]',scope=editor)
            activate_picker(page.one('[data-location-picker="current-space"]',scope=editor))
            selector=page.one("[data-location-search]")
            button("loc_filters",selector)
            kind_filter=page.one(".q-select",scope=selector)
            page.wait.until(lambda _:page.visible("button [dir=ltr]",selector) and page.driver.execute_script(
                "return !arguments[0].closest('.q-dialog__inner').getAnimations().length",selector))
            page.activate(kind_filter.find_element(By.CSS_SELECTOR,".q-field__control"))
            check_level_menu(("site","building","floor","room","bay","row","shelf","slot"))
            page.capture("space-type-menu-"+language)
            page.one(".q-menu [role=option]",wording("shelf")).click()
            check_icon(kind_filter,"shelf",".q-field__native .inline-flex > span")
            selector.find_element(By.CSS_SELECTOR,"input").send_keys(address)
            page.click(wording("find_location"),selector)
            result = page.one("button [dir=ltr]",address,selector).find_element(By.XPATH,"ancestor::button")
            check_icon(result,"shelf","[dir=ltr]")
            page.activate(result)
            page.wait.until(lambda _:page.one("[data-use-location]",scope=selector).is_enabled())
            button("loc_use",selector)
            page.wait.until(lambda _:not page.visible("[data-location-search]"))
            assert page.one("[data-placement-review]",scope=editor).is_enabled()
            page.capture("place-box-"+language,target=editor)
            editor.screenshot(str(page.args.output/("place-box-"+language+".png")))
            page.wait.until(lambda _:page.one("[data-placement-review]",scope=editor).is_enabled())
            button("loc_review",editor)
            page.see(wording("affected_members"))
            if page.args.scope=="physical-placement":
                page.wait.until(lambda _:"PACK-"+language in editor.text)
                check_placement_review(page, editor, language, wording, address, site["full_address"]+"/RM02/SH26")
            save_box=page.one("[data-placement-save]",scope=editor)
            assert not save_box.is_enabled()
            page.activate(page.one("[data-placement-confirm]",scope=editor))
            page.wait.until(lambda _:save_box.is_enabled())
            page.activate(save_box)
            page.wait.until(lambda _:not page.visible("[data-box-placement]"))
            # The location picker has already packed this member in the placement journey.
            if page.args.scope != "physical-placement":
                page.click(placed_code)
                button("pack_item",page.one("[data-space-box-details]"))
                packing=page.one("[data-box-pack]")
                control = page.one("input[data-pack-search]", scope=packing)
                control.send_keys("PACK-"+language)
                page.wait.until(lambda _:len(page.visible("[data-pack-item]", packing))==1)
                page.activate(page.one("[data-pack-item] [dir=ltr]", "PACK-"+language, packing))
                page.activate(page.one("[data-pack-review]",scope=packing))
                page.one("[data-pack-save]",scope=packing)
                assert not page.visible("textarea",scope=packing)
                page.activate(page.one("[data-pack-save]",scope=packing))
                page.see(wording("pack_done"))
                page.one("[data-pack-summary]",scope=packing)
                button("close",packing)
                page.wait.until(lambda _:not page.visible("[data-box-pack]"))
            panel = holdings_group("aggregations")
            page.see("PACK-"+language)
            assert page.driver.execute_script("""
                const [panel, rtl] = arguments;
                const figures = [...panel.querySelectorAll('[data-holdings-group] [data-holdings-picture]')];
                const cards = [...panel.querySelectorAll('[data-holdings-group]')];
                return figures.length === 3 && figures.every(f => f.getBoundingClientRect().width >= 60) &&
                    (cards[0].getBoundingClientRect().left > cards[1].getBoundingClientRect().left) === rtl;
            """, panel, language == "ar")
            page.capture("holdings-aggregations-"+language, target=panel)
            if page.args.browser in {"chrome","edge"}:
                page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                    "width":375, "height":812, "deviceScaleFactor":1, "mobile":False})
                try:
                    page.wait.until(lambda _:page.driver.execute_script("""
                        const panel=arguments[0], row=panel.querySelector('[data-holding-row]');
                        return innerWidth === 375 && panel.scrollWidth <= panel.clientWidth+1 &&
                            row.scrollWidth <= row.clientWidth+1 && getComputedStyle(row).display === 'grid'
                    """, panel))
                    page.driver.execute_script("arguments[0].scrollIntoView({block:'center'})",panel)
                    panel.screenshot(str(page.args.output/("holdings-narrow-"+language+".png")))
                finally:
                    page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
            page.activate(page.one("[data-holding-row] button", scope=panel))
            details = page.one("[data-holding-aggregation]")
            assert placed_code in details.text and "PACK-"+language in details.text
            button("close", details)
            holdings_group("boxes")
            page.click(placed_code)
            container=page.one("[data-space-box-details]")
            page.wait.until(lambda _:"PACK-"+language in container.text)
            member = page.one("[role=listitem]", scope=container)
            assert all(value in member.text for value in ("PACK-"+language, "Packing "+language,
                       wording("occupied"), wording("reserved")))
            assert page.driver.execute_script("""
                const [box, rtl] = arguments;
                const cells = [...box.querySelector('[data-box-facts]').children].map(e => e.getBoundingClientRect());
                return cells.length === 5 && cells[0].top === cells[1].top &&
                    (rtl ? cells[0].left >= cells[1].right : cells[0].right <= cells[1].left);
            """, container, language == "ar")
            page.capture("box-holdings-"+language, target=container)
            container.screenshot(str(page.args.output/("box-details-"+language+".png")))
            if page.args.browser in {"chrome", "edge"}:
                from tools.webui_browser_shell import record_resize_notifications
                page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                    "width":375, "height":812, "deviceScaleFactor":1, "mobile":False})
                try:
                    page.wait.until(lambda _:page.driver.execute_script("""
                        const box = arguments[0], cells = box.querySelector('[data-box-facts]').children;
                        return innerWidth === 375 && box.scrollWidth <= box.clientWidth + 1 &&
                            cells[0].getBoundingClientRect().bottom <= cells[1].getBoundingClientRect().top;
                    """, container))
                    page.capture("box-holdings-narrow-"+language, target=container)
                    container.screenshot(str(page.args.output/("box-details-narrow-"+language+".png")))
                finally:
                    page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
                    record_resize_notifications(page)
            button("close",container)
            page.wait.until(lambda _:not page.visible("[data-space-box-details]"))
            button("back_tree")
            page.activate(page.one("button[data-space-child=room] [dir=ltr]", "RM01"))
            wait_for_selection(site["full_address"]+"/RM01")
            pane=page.one("[data-space-summary]")
            page.activate(page.one("button[data-space-child=shelf] [dir=ltr]", "SH01", scope=pane))
            wait_for_selection(address)
            page.wait.until(lambda _:all(text in page.one("[data-space-summary]").text for text in (placed_code,"PACK-"+language)))
            contents = page.one("[data-immediate-list]")
            page.capture("immediate-contents-"+language, target=contents)
            page.one("[data-contents-aggregation]", scope=contents).send_keys(Keys.ENTER)
            detail = page.one("[data-holding-aggregation]")
            assert "PACK-"+language in detail.text and placed_code in detail.text
            page.capture("immediate-detail-"+language, target=detail)
            button("close", detail)
            page.wait.until(lambda _: not page.visible("[data-holding-aggregation]"))
            toggle = page.one("[data-contents-toggle]", scope=contents)
            toggle.send_keys(Keys.ENTER)
            page.wait.until(lambda _: not page.visible("[data-contents-aggregation]", contents))
            toggle.send_keys(Keys.ENTER)
            page.one("[data-contents-aggregation]", scope=contents)
        with page.check(language+" review a contiguous assignment and confirm the exact destination"):
            button("open_details")
            button("holdings")
            button("holdings_bulk")
            work=page.one("[data-bulk-assignment]")
            page.check_dialog_field_layout(work)
            button("recommend_run",work)
            next_address=site["full_address"]+"/RM01/SH02"
            page.button(next_address,work).send_keys(Keys.ENTER)
            page.one("[data-range-accept]",scope=work).send_keys(Keys.ENTER)
            page.wait.until(lambda _:wording("capacity_needed") in work.text)
            assert not page.visible("textarea",scope=work)
            button("review_move",work)
            page.wait.until(lambda _:page.one("[data-review-confirm]", scope=work).is_enabled())
            page.capture("bulk-review-"+language)
            from tools.webui_browser_area import finish_order
            count = len(page.visible("[data-review-row]",work))
            page.activate(page.one("[data-review-confirm]", scope=work))
            finish_order(page, count)
            button("back_tree")
            page.click(code+" · "+name,page.one("[data-space-tree]"))
            wait_for_selection(site["full_address"])
            button("open_details")
            button("holdings")
            page.click(placed_code)
            detail=page.one("[data-space-box-details]")
            assert next_address in detail.text and address in detail.text
            button("close",detail)
        with page.check(language+" replace the box and inspect its transferred contents"):
            previous_codes={r["code"] for r in page.api.get(f"{base}/sites/{site['id']}/boxes").json()["items"]}
            register_here()
            fresh_code=page.wait.until(lambda _:next((r["code"] for r in
                page.api.get(f"{base}/sites/{site['id']}/boxes").json()["items"] if r["code"] not in previous_codes),None))
            holdings_group("boxes")
            page.click(placed_code)
            button("replace_box",page.one("[data-space-box-details]"))
            form=page.one("[data-replace-box]")
            page.check_dialog_field_layout(form)
            button("choose_box",form)
            picker=page.one("[data-bulk-box-picker]")
            choice=page.button(fresh_code,picker)
            page.wait.until(lambda _:page.driver.execute_script(
                "const e=arguments[0], r=e.getBoundingClientRect();"
                "return !e.closest('.q-dialog__inner').getAnimations().length && "
                "e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))",choice))
            choice.click()
            page.wait.until(lambda _:not page.visible("[data-bulk-box-picker]") and fresh_code in form.text)
            note=form.find_element(By.CSS_SELECTOR,"textarea")
            note.click()
            note.send_keys("Replace a torn box")
            page.wait.until(lambda _:note.get_attribute("value")=="Replace a torn box")
            button("review_move",form)
            page.wait.until(lambda _:page.button(wording("confirm_assignment"),form).is_enabled())
            button("confirm_assignment",form)
            page.wait.until(lambda _:not page.visible("[data-replace-box]"))
            page.click(fresh_code)
            detail=page.one("[data-space-box-details]")
            assert "PACK-"+language in detail.text and next_address in detail.text
            page.button(placed_code,detail).send_keys(Keys.ENTER)
            page.wait.until(lambda _:any(wording("replaced_by") in e.text for e in page.visible("[data-space-box-details]")))
            detail=page.one("[data-space-box-details]")
            page.button(fresh_code,detail).send_keys(Keys.ENTER)
            page.wait.until(lambda _:any(wording("replaces_box") in e.text for e in page.visible("[data-space-box-details]")))
            button("close",page.one("[data-space-box-details]"))
            button("back_tree")
        if page.args.scope=="physical-placement":
            with page.check(language+" compare the locations and capacity of the replacement box"):
                page.activate(page.one("[data-boxes]"))
                page.activate(page.one("[data-box-sort=capacity]"))
                page.one("[data-box-sort=capacity][aria-pressed=true]")
                page.activate(page.one("[data-box-sort=capacity]"))
                page.wait.until(lambda _:page.driver.execute_script("""
                    return document.querySelector('[data-box-sort=capacity]')?.textContent.includes('arrow_downward')
                """))
                row = page.one("[data-box-code]", fresh_code).find_element(By.XPATH,"./ancestor::button")
                addresses = [cell.get_attribute("textContent") for cell in page.visible("[data-box-address]",row)]
                assert addresses == [address, next_address], addresses
                meter = page.one("[data-box-meter]", scope=row)
                description = plain(meter.get_attribute("aria-label"))
                assert description == wording("directory_meter").format(occupied=1, reserved=0, available=3), description
                page.one("[data-box-picture=packed]", scope=row)
                page.capture("box-capacity-"+language,target=page.one("[data-box-directory]"))
                row.send_keys(Keys.ENTER)
                opened = page.one("[data-space-box-details]")
                assert plain(page.one("[data-box-meter]",scope=opened).get_attribute("aria-label")) == description
                button("close",opened)
                page.activate(page.one("[data-box-sort=code]"))
                page.one("[data-box-sort=code][aria-pressed=true]")
                page.activate(page.one("[data-sites]"))
            continue
        with page.check(language+" create a Site and cancel a child editor"):
            button("create_site")
            enter("name","Manual Site "+language)
            enter("code","MAN-"+language)
            enter("address","Archive Street")
            enter("telephone","+971 02")
            option("creating_role","ARCHIVE")
            option("security","")
            option("contact","admin@test.invalid")
            field("box_usage").click()
            page.one("[role=option]",wording("optional")).click()
            field("terminal_limit_site")
            field("descendant_levels").click()
            check_level_menu(("building","floor","room","bay","row","shelf","slot"))
            page.one("[role=option]",wording("room")).click()
            close_level_menu()
            enter("terminal_limit_room","100")
            field("descendant_levels").click()
            page.one("[role=option]",wording("shelf")).click()
            close_level_menu()
            assert field("terminal_limit_shelf").find_element(By.CSS_SELECTOR,"input").get_attribute("value") == ""
            enter("terminal_limit_shelf","20")
            field("descendant_levels").find_element(By.CSS_SELECTOR,".q-select__dropdown-icon").click()
            page.one("[role=option]",wording("shelf")).click()
            close_level_menu()
            assert field("terminal_limit_room").find_element(By.CSS_SELECTOR,"input").get_attribute("value") == ""
            field("descendant_levels").find_element(By.CSS_SELECTOR,".q-select__dropdown-icon").click()
            page.one("[role=option]",wording("shelf")).click()
            close_level_menu()
            enter("terminal_limit_shelf","20")
            field("descendant_levels").find_element(By.CSS_SELECTOR,".q-select__dropdown-icon").click()
            page.one("[role=option]",wording("slot")).click()
            close_level_menu()
            page.wait.until(lambda _:wording("terminal_limit_shelf") not in dialog().text)
            field("descendant_levels").find_element(By.CSS_SELECTOR,".q-select__dropdown-icon").click()
            page.one("[role=option]",wording("slot")).click()
            page.one("[role=option]",wording("room")).click()
            close_level_menu()
            assert field("terminal_limit_shelf").find_element(By.CSS_SELECTOR,"input").get_attribute("value") == ""
            page.activate(field("description").find_element(By.CSS_SELECTOR,"input"))
            assert not page.visible(".q-menu [role=option]")
            chip = page.one(".q-chip__content",wording("shelf"),field("descendant_levels")).find_element(By.XPATH,"..")
            check_icon(chip,"shelf",".q-chip__content")
            chip.find_element(By.CSS_SELECTOR,".q-chip__icon--remove").click()
            page.wait.until(lambda _:not page.visible(".q-chip",field("descendant_levels")))
            assert not page.visible(".q-menu [role=option]")
            field("descendant_levels").click()
            page.one("[role=option]",wording("shelf")).click()
            close_level_menu()
            page.click(page.t("common.action.save"),dialog())
            page.wait.until(lambda _:not page.visible(".q-dialog"))
            wait_for_selection("MAN-"+language)
            summary = page.one("[data-space-summary]")
            add = wording("add_type").format(kind=wording("shelf"))
            page.click(add,summary)
            enter("name","Unconfirmed shelf")
            page.click(page.t("common.action.cancel"),dialog())
            page.see(wording("no_children"))
            page.click(add,summary)
            enter("name","First shelf")
            enter("code","SH01")
            page.click(page.t("common.action.save"),dialog())
            wait_for_selection("MAN-"+language+"/SH01")
            page.driver.refresh()
            wait_for_selection("MAN-"+language+"/SH01")
            within_pane("edit")
            enter("name","Shelf West")
            page.one(".q-toggle",wording("inactive"),dialog()).click()
            enter("deactivation_reason","Roof repair")
            page.click(page.t("common.action.save"),dialog())
            wait_for_selection("MAN-"+language+"/SH01")
            page.see("Roof repair")
            page.driver.set_window_size(560,850)
            button("toggle_tree")
            page.wait.until(lambda _:not page.visible("[data-space-tree]"))
            button("toggle_tree")
            page.wait.until(lambda _:page.visible("[data-space-tree]"))
            page.driver.set_window_size(1440,1100)
            within_pane("delete")
            button("delete",dialog())
            wait_for_selection("MAN-"+language)
            page.see(wording("no_children"))
            within_pane("publish")
            button("publish",dialog())
            page.see(wording("publication_requires_terminal"))
            page.click(page.t("common.action.cancel"),dialog())
        with page.check(language+" preview a change to the Site levels and edit Site grants"):
            within_pane("edit_site_levels")
            types = ("building", "floor", "room", "bay", "row", "shelf", "slot")
            field("descendant_levels").click()
            for kind in types:
                if kind != "shelf":
                    page.one("[role=option]",wording(kind)).click()
            close_level_menu()
            for kind in types:
                chip = page.one(".q-chip__content",wording(kind),field("descendant_levels")).find_element(By.XPATH,"..")
                check_icon(chip,kind,".q-chip__content")
            button("review",dialog())
            page.wait.until(lambda _:page.button(page.t("common.action.save"),dialog()).is_enabled())
            page.click(page.t("common.action.save"),dialog())
            wait_for_selection("MAN-"+language)
            within_pane("edit")
            field("box_limit")
            assert all(wording("terminal_limit_"+kind) not in dialog().text for kind in ("site", *types[:-1]))
            page.click(page.t("common.action.cancel"),dialog())
            wait_for_selection("MAN-"+language)
            within_pane("permissions")
            page.see("Archive manager")
            button("add_role",dialog())
            option("role","officer")
            button("select_role",dialog())
            page.wait.until(lambda _:any("Test officer" in plain(row.text)
                for row in page.visible('[data-grant-role][aria-pressed="true"]',dialog())))
            page.one('[data-grant="spaces.view"]',scope=dialog()).click()
            page.click(page.t("common.action.save"),dialog())
            wait_for_selection("MAN-"+language)
            within_pane("permissions")
            page.activate(page.wait.until(lambda _:next((e for e in page.visible("[data-grant-role]",dialog()) if "Test officer" in plain(e.text)),None)))
            page.wait.until(lambda _:any("Test officer" in plain(row.text)
                for row in page.visible('[data-grant-role][aria-pressed="true"]',dialog())))
            selected = page.one('[data-grant="spaces.view"]',scope=dialog())
            assert selected.get_attribute("aria-checked")=="true"
            selected.click()
            page.click(page.t("common.action.save"),dialog())
            wait_for_selection("MAN-"+language)
        with page.check(language+" create and edit all descendant types"):
            parent_address = "MAN-"+language
            for kind,code in zip(types,("BL01","F01","RM01","BY01","RW01","SH01","SL01")):
                label = wording("add_type").format(kind=wording(kind))
                page.click(label,page.one("[data-space-summary]"))
                check_icon(page.one("[data-space-heading]",scope=dialog()),kind,":scope > div")
                enter("name",kind)
                enter("code",code)
                page.click(page.t("common.action.save"),dialog())
                address = parent_address+"/"+code
                wait_for_selection(address)
                check_tree_selection(kind,code,kind)
                if kind == "building":
                    page.click("MAN-"+language+" · Manual Site "+language,page.one("[data-space-tree]"))
                    wait_for_selection(parent_address)
                    page.click(label,page.one("[data-space-summary]"))
                    enter("name","Second building")
                    enter("code",code)
                    page.click(page.t("common.action.save"),dialog())
                    page.see(wording("duplicate_code"))
                    assert field("name").find_element(By.CSS_SELECTOR,"input").get_attribute("value")=="Second building"
                    page.click(page.t("common.action.cancel"),dialog())
                    page.click(code+" · "+kind,page.one("[data-space-tree]"))
                    wait_for_selection(address)
                within_pane("edit")
                enter("name",kind+" West")
                enter("code",code+"W")
                page.click(page.t("common.action.save"),dialog())
                parent_address = address+"W"
                wait_for_selection(parent_address)
                page.see(kind+" West")
            within_pane("open_details")
            button("history")
            page.see(wording("history_update").format(subject=wording("slot")))
            page.see(parent_address)

def check_scan_workbench(page,site,level,wording,button,language):
    """Use real browser keyboard events and recover the staged inventory."""
    from selenium.webdriver.common.keys import Keys
    from uuid import uuid4
    base="/api/v1/physical-spaces"
    api=page.api
    node=f"{base}/nodes/{site['id']}"
    room=api.post(node+"/children",headers={"If-Match":str(site["version"])},
                  json=dict(code="R01",name="Room",security_level_id=level,storage_order=1))
    room.raise_for_status()
    shelf=api.post(f"{base}/nodes/{room.json()['id']}/children",headers={"If-Match":str(room.json()["version"])},
             json=dict(code="S01",name="Shelf",security_level_id=level,storage_order=1))
    shelf.raise_for_status()
    api.post(f"{base}/sites/{site['id']}/publish",headers={"If-Match":str(api.get(node).json()["version"])}).raise_for_status()
    def code(kind,key=""):
        r=api.post(f"{base}/labels/{kind}"+(f"/{key}" if key else ""))
        r.raise_for_status()
        return r.json()["payload"]
    place=code("space",site["id"])
    badge=code("worker")
    page.activate(page.one("button.erms-nav-link",wording("title")))
    page.one("button[data-space-open-title]")
    selected=page.one("[data-space-tree] button",site["code"]+" · "+site["name"])
    if selected.get_attribute("aria-current")!="true":
        page.activate(selected)
    page.one("[data-space-open-title] [dir=ltr]", site["code"])
    button("open_details")
    button("scan_workbench")
    dialog=lambda:page.one("[data-scan-workbench]")
    frame=lambda:page.one("input[data-scan-frame],[data-scan-frame] input")
    def capture(step):
        page.wait.until(lambda _:page.driver.execute_script("return document.fonts.status==='loaded'"))
        assert page.driver.execute_script("return arguments[0].scrollWidth<=arguments[0].clientWidth+1",dialog())
        page.one("[data-scanner-name]")
        page.wait.until(lambda _:page.driver.execute_script(
            "return arguments[0].getAnimations({subtree:true}).every(a=>a.playState!=='running')", dialog()))
        dialog().screenshot(str(page.args.output/f"scanner-{step}-{language}.png"))
    def close():
        page.activate(page.one("[data-scanner-close]"))
        page.wait.until(lambda _:not page.visible("[data-scan-workbench]"))
    def select(key):
        page.activate(page.one(f"button[data-scan-option={key}]"))
        page.one(f"button[data-scan-option={key}][aria-pressed=true]")
    page.activate(page.one("button[data-scan-action=inventory]"))
    select("only")
    page.see(wording("scanner_only_label"))
    select("tree")
    page.see(wording("scanner_tree_label"))
    page.check_dialog_field_layout(dialog())
    capture("inventory")
    page.wait.until(lambda _:page.driver.switch_to.active_element==frame())
    assert page.driver.execute_script("return getComputedStyle(arguments[0]).direction",frame())=="ltr"
    frame().send_keys(place[:7])
    assert wording("scan_step_space") in dialog().text
    frame().send_keys(place[7:],Keys.ENTER)
    page.see(wording("scanner_inventory_title"))
    frame().send_keys("unknown",Keys.ENTER,"another",Keys.ENTER)
    page.wait.until(lambda _:wording("scan_unresolved")+" · 2" in dialog().text)
    close()
    button("scan_workbench")
    candidates=lambda:[b for b in page.visible("button",dialog()) if wording("scan_step_items") in b.text]
    page.activate(page.wait.until(lambda _:next(iter(candidates()),None)))
    page.see(wording("scan_unresolved")+" · 2")
    button("scan_finish",dialog())
    page.see(wording("scanner_badge_title"))
    capture("badge")
    frame().send_keys(place,Keys.ENTER)
    page.see(wording("scan_own_badge"))
    frame().send_keys(badge,Keys.ENTER)
    page.one("[data-scan-totals]")
    page.one("[data-scan-confirm]")
    capture("review")
    button("scanner_save",dialog())
    page.see(wording("scanner_inventory_saved"))
    close()
    button("history")
    button("scan_details")
    page.see(wording("scan_unresolved")+" · 2")
    button("close",page.one(".q-dialog .q-card"))
    button("properties")
    box=api.post(f"{base}/sites/{site['id']}/boxes",headers={"Idempotency-Key":str(uuid4())})
    box.raise_for_status()
    box_label=code("box",box.json()["id"])
    target=code("space",shelf.json()["id"])
    button("scan_workbench")
    page.activate(page.one("button[data-scan-action=move]"))
    page.see(wording("scanner_destination_title"))
    capture("movement")
    select("home")
    page.see(wording("scanner_home_label"))
    select("relocate")
    size=page.driver.get_window_size()
    try:
        page.driver.set_window_size(480, 850)
        frame().send_keys(target[:8])
        page.check_dialog_field_layout(dialog())
        capture("narrow")
    finally:
        page.driver.set_window_size(size["width"],size["height"])
    frame().send_keys(target[8:],Keys.ENTER)
    page.see(wording("scanner_items_title"))
    frame().send_keys(box_label,Keys.ENTER)
    page.see(box.json()["code"])
    capture("items")
    button("scan_another",dialog())
    page.see(wording("scan_resume_items"))
    button("scan_resume_items",dialog())
    page.see(wording("scanner_items_title"))
    frame().send_keys(box_label,Keys.ENTER)
    page.see(wording("scan_duplicate"))
    button("scan_finish",dialog())
    page.see(wording("scanner_badge_title"))
    frame().send_keys(badge,Keys.ENTER)
    assert page.one("textarea",scope=dialog()).get_attribute("aria-required") != "true"
    assert not page.visible("[data-scan-confirm]")
    button("scanner_review",dialog())
    physical=page.one("[data-scan-physical]")
    assert not page.one("[data-scan-confirm]").is_enabled()
    page.activate(physical)
    page.wait.until(lambda _:page.one("[data-scan-confirm]").is_enabled())
    capture("changes")
    button("scanner_confirm_move",dialog())
    page.see(wording("scanner_move_saved"))
    capture("done")
    saved=api.get(f"{base}/boxes/{box.json()['id']}").json()
    assert saved["current_space_id"]==saved["assigned_space_id"]==shelf.json()["id"]
    button("scanner_new",dialog())
    page.activate(page.one("button[data-scan-action=move]"))
    frame().send_keys(target)
    button("scanner_continue",dialog())
    page.see(wording("scanner_items_title"))
    button("scan_discard",dialog())
    page.activate(page.one("[data-scan-discard]"))
    page.one("button[data-scan-action=inventory]")
    close()
    button("scan_print")
    artwork=page.one("[data-scan-label]")
    page.see(place)
    assert len(page.visible(".q-img",artwork))==2
    button("scan_retire",artwork)
    confirmation = page.one("[data-retire-confirm]")
    page.see(wording("scan_retire_warning"))
    page.click(page.t("common.action.cancel"),confirmation)
    page.wait.until(lambda _:not page.visible("[data-retire-confirm]"))
    assert code("space",site["id"]) == place
    button("scan_retire",artwork)
    confirmation = page.one("[data-retire-confirm]")
    page.capture("retire-identifier-"+page.language,target=confirmation)
    button("scan_retire",confirmation)
    page.wait.until(lambda _:not page.visible("[data-retire-confirm]"))
    replacement=code("space",site["id"])
    assert replacement != place
    page.see(replacement)
    button("close", page.one("[data-scan-label]"))


def dialog_ready(driver, control):
    return driver.execute_script("""
        const dialog = arguments[0].closest('.q-dialog');
        return !dialog || !dialog.getAnimations({subtree:true})
            .some(a=>a.playState==="running" && a.effect.getTiming().iterations!==Infinity)
    """, control)


def request_click(page, find_control):
    from selenium.webdriver.common.by import By
    from selenium.common.exceptions import ElementClickInterceptedException

    def click_when_ready(driver):
        if driver.find_elements(By.CSS_SELECTOR, ".q-notification"):
            return False
        # The queue can replace the row while a notice is visible.
        try:
            control = find_control()
            if not dialog_ready(driver, control):
                return False
            page.activate(control)
        except ElementClickInterceptedException:
            return False
        return True

    page.wait.until(click_when_ready)


def check_delivery_location_layout(page, form, language, stage):
    """Check the delivery location at the normal width and on a narrow screen."""
    page.check_dialog_field_layout(form, require_fields=False)
    page.capture("delivery-location-"+stage+"-"+language, target=form)
    if page.args.browser not in {"chrome","edge"}:
        return
    page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
        "width":390,"height":844,"deviceScaleFactor":1,"mobile":False})
    try:
        page.wait.until(lambda _:page.driver.execute_script(
            "return innerWidth===390 && arguments[0].scrollWidth<=arguments[0].clientWidth+1",form))
        page.check_dialog_field_layout(form, require_fields=False)
        page.capture("delivery-location-narrow-"+stage+"-"+language, target=form)
    finally:
        page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
    page.wait.until(lambda _:page.driver.execute_script("return innerWidth>390"))


def check_physical_request_settings(page, language):
    """Check the shared delivery calendar in the active language."""
    from selenium.webdriver.common.keys import Keys
    from tools.check_webui_browser import plain

    page.settings()
    page.tab("general")
    zone = page.one('[data-setting-key="DEFAULT_WORKING_TIMEZONE"]')
    saved_zone = page.one("input", scope=zone).get_property("value")
    assert saved_zone
    page.wait.until(lambda _: not page.visible('[data-setting-key="ACK_REMINDER_HOURS"]'))
    page.one('[role="heading"]', page.t("settings.general.calendar"))
    page.capture("general-calendar-" + language)
    reads = len(page.settings_reads())
    for field, value in (("WORKING_DAYS", page.t("settings.choice.monday")),
                         ("WORKING_START_HOUR", "08:00"), ("WORKING_END_HOUR", "15:00")):
        control = page.one(f'[data-setting-key="{field}"]')
        assert value in plain(control.text)
        page.check_dialog_field_layout(control)
        select = page.one(".q-select .q-field__control", scope=control)
        page.activate(select)
        menu = page.one(".q-menu")
        page.check_dialog_field_layout(control)
        if field == "WORKING_DAYS":
            assert len(page.visible(".q-chip", control)) == 4
            page.wait.until(lambda _: page.t("settings.choice.sunday") in plain(menu.text))
            page.capture("physical-working-days-" + language)
        page.driver.switch_to.active_element.send_keys(Keys.ESCAPE)
        page.wait.until(lambda _: not page.visible(".q-menu"))
    page.tab("physical_requests")
    page.one("[data-delivery-timezone]", saved_zone)
    assert page.t("settings.choice.monday") in plain(page.one("[data-delivery-days]").text)
    page.one("[data-delivery-hours]", "08:00 – 15:00")
    page.wait.until(lambda _: not page.visible(
        '[data-setting-key="DEFAULT_WORKING_TIMEZONE"], [data-setting-key="WORKING_DAYS"]'))
    for text in ("calendar", "escalation"):
        page.one('[role="heading"]', page.t("settings.physical_requests." + text))
    page.capture("physical-calendar-" + language)
    for field in ("ACK_REMINDER_HOURS", "ACK_ADMIN_DAYS", "ACK_MANAGER_DAYS"):
        group = page.one(f'[data-setting-key="{field}"]')
        assert page.t("settings.field." + field.lower() + ".label") in plain(group.text)
        page.activate(page.one("input", scope=group))
        page.check_dialog_field_layout(group)
    page.activate(page.one("[data-edit-calendar]", page.t("settings.physical_requests.edit_calendar")))
    page.one('[data-setting-key="WORKING_DAYS"]')
    page.wait.until(lambda _: not page.visible('[data-setting-key="ACK_REMINDER_HOURS"]'))
    assert plain(page.one('[role=tab][aria-selected=true]').text) == page.t('settings.category.general')
    assert len(page.settings_reads()) == reads


def check_request_queue(page,site,level,contact,language,wording,button):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys

    from tools.check_webui_browser import plain

    check_physical_request_settings(page, language)
    if page.args.browser in {"chrome", "edge"}:
        page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": False})
        try:
            page.wait.until(lambda _: page.driver.execute_script("return innerWidth === 390"))
            for category in ("general", "physical_requests"):
                if category == "physical_requests":
                    page.tab(category)
                    page.one("[data-delivery-hours]")
                    page.wait.until(lambda _: not page.visible('[data-setting-key="WORKING_DAYS"]'))
                for field in page.visible("[data-setting-key]"):
                    page.check_dialog_field_layout(field)
                    assert page.driver.execute_script(
                        "return arguments[0].scrollWidth <= arguments[0].clientWidth + 1", field)
                page.capture(category + "-calendar-narrow-" + language)
        finally:
            page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
        page.wait.until(lambda _: page.driver.execute_script("return innerWidth > 390"))

    def check_queue_spacing():
        table = page.one(".erms-page-table")
        bounds = page.driver.execute_script("""
            const table = arguments[0], card = table.closest('.erms-card').getBoundingClientRect();
            const rows = [...table.parentElement.children].map(e => e.getBoundingClientRect())
                .filter(r => r.width && r.height);
            const grid = table.getBoundingClientRect();
            return {
                insets: [rows[0].top - card.top, card.bottom - rows.at(-1).bottom,
                         grid.left - card.left, card.right - grid.right],
                gaps: rows.slice(1).map((r, i) => r.top - rows[i].bottom),
                aligned: [rows[0], rows[1], rows.at(-1)].every(r =>
                    Math.abs(r.left - grid.left) < 2 && Math.abs(r.right - grid.right) < 2),
                fits: card.width <= document.documentElement.clientWidth
            };
        """, table)
        assert all(14 <= inset <= 22 for inset in bounds["insets"]), bounds
        assert all(gap >= 8 for gap in bounds["gaps"]), bounds
        assert bounds["aligned"] and bounds["fits"], bounds
        page.check_dialog_field_layout(page.one(".physical-request-queue"))

    storage="/api/v1/physical-spaces"
    requests="/api/v1/physical-requests"
    sid=site["id"]
    node=f"{storage}/nodes/{sid}"
    def child(parent,code):
        path=f"{storage}/nodes/{parent}"
        r=page.api.post(path+"/children",headers={"If-Match":str(page.api.get(path).json()["version"])},
            json=dict(code=code,name=code,storage_order=1,security_level_id=level))
        r.raise_for_status()
        return r.json()["id"]
    if not page.api.get(requests).json()["has_published_site"]:
        page.activate(page.one("button.erms-nav-link",wording("req_heading")))
        page.see(wording("req_no_sites"))
        assert not page.one("[data-new-request]").is_enabled()
        page.capture("physical-requests-unpublished-"+language)
        page.activate(page.one("button.erms-nav-link",wording("title")))
        page.one("[data-space-tree]")
    shelf=child(child(sid,"R01"),"S01")
    page.api.post(f"{storage}/sites/{sid}/publish",headers={"If-Match":str(page.api.get(node).json()["version"])}).raise_for_status()
    fixture=page.api.get("/api/v1/aggregations",params={"limit":50})
    fixture.raise_for_status()
    item=next(row["id"] for row in fixture.json() if row["aggregation_number"]=="PACK-"+language)
    path=f"/api/v1/aggregations/{item}"
    page.api.post(path+"/location",headers={"If-Match":str(page.api.get(path).json()["version"])},
                  json=dict(current_space_id=shelf,assigned_space_id=shelf,reason="Reading room")).raise_for_status()
    page.activate(page.one("button.erms-nav-link",wording("req_heading")))
    check_queue_spacing()
    page.capture("physical-requests-"+language)
    if page.args.browser in {"chrome", "edge"}:
        page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width":390, "height":844, "deviceScaleFactor":1, "mobile":False})
        try:
            page.wait.until(lambda _:page.driver.execute_script(
                "return innerWidth === 390 && document.querySelector('.physical-request-queue').clientWidth > 280"))
            check_queue_spacing()
            page.capture("physical-requests-narrow-"+language)
        finally:
            page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
    page.wait.until(lambda _:page.one("[data-new-request]").is_enabled())
    button("req_new")
    form=page.one("[data-request-form]")
    page.check_dialog_field_layout(form)
    assert page.driver.execute_script("""
        const first = arguments[0].querySelector('[aria-current="step"]')
        const last = first.parentElement.lastElementChild
        const rtl = getComputedStyle(first).direction === 'rtl'
        return rtl === arguments[1] && getComputedStyle(first.parentElement).flexDirection === 'row'
            && (first.getBoundingClientRect().x > last.getBoundingClientRect().x) === rtl
        """, form, language=="ar")
    def field(key):
        return page.wait.until(lambda _:next((el for el in page.visible(".q-field",form) if
            any(plain(l.text).removesuffix(" *")==wording("req_"+key) for l in el.find_elements(By.CSS_SELECTOR,".q-field__label"))),None))
    def choose(kind,query,key,*,expanded=False):
        selector=f"[data-picker={kind}] input"
        request_click(page, lambda:page.one(selector,scope=form))
        page.one(selector,scope=form).send_keys(query)
        row=page.one(f"[data-match='{key}']",scope=form)
        page.check_dialog_field_layout(form)
        if expanded:
            page.activate(page.one(f"[data-picker={kind}] [data-show-results]",scope=form))
            results=page.one("[data-request-results]")
            target=f"[data-result='{key}']"
            page.one(target,scope=results)
            page.check_dialog_field_layout(results)
            if kind=="recipients":
                assert any(not b.is_enabled() for b in page.visible("[data-result]",results))
                typed=page.one("input[type=text]",scope=results)
                typed.send_keys("unsubmitted")
                page.activate(page.one("button",wording("next"),scope=results))
                page.wait.until(lambda _:not page.visible(target,results) and page.visible("[data-result]",results))
                typed.send_keys(Keys.BACKSPACE*len("unsubmitted"))
                page.activate(page.one(".q-checkbox",scope=results))
                page.wait.until(lambda _:page.visible(target,results) and all(
                    b.is_enabled() for b in page.visible("[data-result]",results)))
            page.one(target,scope=results).send_keys(Keys.ENTER)
            page.one(target+"[aria-pressed=true]",scope=results)
            page.capture("physical-request-search-"+kind+"-"+language)
            page.activate(page.one("[data-apply-items]",scope=results))
        else:
            page.activate(row)
        page.one(f"[data-picker={kind}] [data-choice='{key}']",scope=form)
    def advance():
        page.one("[data-advance]",scope=form).send_keys(Keys.ENTER)
    person=f"[data-picker=recipients] [data-choice='{contact}']"
    assert "admin@test.invalid" in page.one(person,scope=form).text
    page.capture("physical-request-choices-"+language)
    page.activate(page.one("[data-picker=recipients] [data-remove]",scope=form))
    page.activate(page.one("[data-myself]",scope=form))
    page.activate(page.one("[data-picker=recipients] [data-remove]",scope=form))
    choose("recipients","admin@",contact)
    quick=page.one("[data-picker=items] input",scope=form)
    quick.send_keys("Test")
    blocked=page.one("[data-picker=items] [data-match][aria-disabled=true]",scope=form)
    assert "TEST-AGG" in blocked.text and wording("req_location_required") in blocked.text
    page.capture("physical-request-unavailable-"+language)
    quick.send_keys(Keys.BACKSPACE * 4)
    choose("items","PACK-"+language,item,expanded=True)
    page.activate(page.one("[data-picker=recipients] [data-remove]",scope=form))
    page.one("[data-myself]",scope=form)
    choose("recipients","@test.invalid",contact,expanded=True)
    page.activate(page.one("[data-picker=items] [data-remove]",scope=form))
    page.wait.until(lambda _:not page.visible("[data-picker=items] [data-remove]",form))
    page.activate(page.one("[data-picker=items] [data-browse]",scope=form))
    terminal=page.one(".advanced-relationship-tree-content","TERM")
    page.activate(terminal.find_element(By.XPATH,"../button"))
    page.activate(page.one(f"[data-choose-item='{item}']"))
    page.one(f"[data-choose-item='{item}'][aria-pressed=true]")
    page.capture("physical-request-classification-"+language)
    page.activate(page.one("[data-apply-items]"))
    page.one(f"[data-picker=items] [data-choice='{item}']",scope=form)
    page.activate(page.one("[data-picker=recipients] [data-browse]",scope=form))
    # Use the keyboard while the recipient dialog opens.
    for code in ("WEBUI-TEST", "ARCHIVE"):
        disclosure=page.one(f'#organization-browser-tree .organization-browser-disclosure[aria-label*="{code}"]')
        if disclosure.get_attribute("aria-expanded")!="true":
            disclosure.send_keys(Keys.ENTER)
    page.activate(page.one(f'[id^="organization-browser-node-user-{contact}-"] .organization-browser-content'))
    page.capture("physical-request-organization-"+language)
    tree=page.one("#organization-browser-tree")
    dialog=tree.find_element(By.XPATH,"ancestor::*[contains(@class,'q-card')][1]")
    page.activate(page.one("button.q-btn--unelevated",scope=dialog))
    page.wait.until(lambda _:not page.visible("#organization-browser-tree"))
    advance()
    field("starts_at")
    page.check_dialog_field_layout(form)
    def set_time(key, v):
        inp=field(key).find_element(By.CSS_SELECTOR,"input")
        page.driver.execute_script("""Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(arguments[0],arguments[1]);
            arguments[0].dispatchEvent(new Event('input',{bubbles:true}));arguments[0].dispatchEvent(new Event('change',{bubbles:true}));""",inp,v)
    set_time("starts_at","2020-06-01T09:00")
    set_time("ends_at","2020-06-01T09:00")
    set_time("return_at","2030-06-05T14:00")
    field("purpose").find_element(By.CSS_SELECTOR,"textarea").send_keys("Inspect "+language)
    advance()
    page.one('[role="alert"]',wording("req_submission_window"),scope=form)
    assert not page.visible("[data-edit]",form)
    page.capture("physical-invalid-window-"+language,target=form)
    set_time("ends_at","2030-06-01T10:00")
    advance()
    page.one("[data-edit='0']",scope=form)
    page.capture("physical-request-review-"+language)
    page.activate(page.one("[data-edit='0']",scope=form))
    page.one(person,scope=form)
    page.one(f"[data-picker=items] [data-choice='{item}']",scope=form)
    advance()
    field("purpose")
    advance()
    page.one("[data-edit='0']",scope=form)
    advance()
    def check_narrow_dates(scope):
        # Limit the queue width. A second phone emulation can close the navigation drawer.
        queue=page.one(".physical-request-queue")
        old=page.driver.execute_script("""
            const queue=arguments[0], old=queue.style.maxWidth;
            queue.style.maxWidth='320px';
            return old;
        """,queue)
        try:
            page.wait.until(lambda _:page.driver.execute_script("""
                const cell=document.querySelector('.erms-page-table tbody [data-return-cell]');
                const table=cell.closest('table').parentElement, row=cell.closest('tr');
                const values=[...row.querySelectorAll('[data-return-value], .request-date-caption, .q-checkbox')];
                const bounds=table.getBoundingClientRect();
                return table.clientWidth<=320 && table.scrollWidth<=table.clientWidth+1 &&
                    values.length >= 3 && values.every(v=>{
                        const r=v.getBoundingClientRect();
                        return r.width>0 && r.left>=bounds.left && r.right<=bounds.right;
                    });
            """))
            page.capture("physical-request-narrow-"+scope+"-"+language,target=queue)
        finally:
            page.driver.execute_script("arguments[0].style.maxWidth=arguments[1]",queue,old)
            page.wait.until(lambda _: page.driver.execute_script("""
                const table = document.querySelector('.physical-request-queue .q-table');
                return table && getComputedStyle(table).display === 'table';
            """))

    def open_first_cell(selector):
        # The queue can replace the row when the view changes. Use the current cell.
        def open_row(_):
            page.activate(page.one(".erms-page-table tbody tr:first-child "+selector))
            return True
        page.wait.until(open_row)

    def check_return(detail, label):
        panel=page.one("[data-return-panel]",scope=detail)
        page.one("[data-return-label]",wording("req_return_"+label),scope=panel)
        value=page.one("[data-return-value]",scope=panel).text
        marks=panel.find_elements(By.CSS_SELECTOR,"svg text")
        assert len(marks)==2 and all(e.get_attribute("textContent") for e in marks)
        number=marks[1].get_attribute("textContent")
        assert number in value and value!="—",value
        # The queue can replace the row while the details dialog opens.
        cell=".erms-page-table tbody tr:first-child [data-return-cell] "
        page.one(cell+"[data-return-label]",wording("req_return_"+label))
        page.wait.until(lambda _: page.one(cell+"[data-return-value]").text == value)
        # Wait for the dialog to finish opening before measuring the calendar.
        page.wait.until(lambda _:page.driver.execute_script("""
            const panel = arguments[0], icon = panel.querySelector('svg').getBoundingClientRect(),
                  date = panel.querySelector('[data-return-value]').getBoundingClientRect();
            return !panel.closest('.q-dialog__inner').getAnimations().length &&
                icon.width > 40 && (arguments[1] ? icon.left >= date.right : icon.right <= date.left)
                && panel.scrollWidth <= panel.clientWidth + 1;
            """, panel, language=="ar"))
        return value

    detail=page.one("[data-request-detail]")
    page.see("Inspect "+language)
    proposal=check_return(detail,"proposed")
    page.capture("physical-request-detail-"+language)
    button("close",detail)
    page.wait.until(lambda _:not page.visible("[data-request-detail]"))
    page.capture("physical-request-dates-"+language)
    check_narrow_dates("mine")
    open_first_cell("[data-return-cell]")
    detail=page.one('[data-request-detail="submitted"]')
    button("req_review",detail)
    group_view=page.one("[data-request-group]")
    page.wait.until(lambda _:not page.visible("[data-request-detail]"))
    page.capture("physical-review-single-"+language,target=group_view)
    assert not page.visible("[data-request-form]",group_view)
    assert not page.visible("[data-mark-page]",group_view)
    page.activate(page.one("[data-cancel-review]",scope=group_view))
    detail=page.one('[data-request-detail="submitted"]')
    page.wait.until(lambda _:not page.visible("[data-request-group]"))
    panel=page.one("[data-return-panel]",scope=detail)
    page.one("[data-return-label]",wording("req_return_proposed"),scope=panel)
    assert page.one("[data-return-value]",scope=panel).text==proposal
    button("req_review",detail)
    page.activate(page.one("[data-group-action=refer]"))
    form=page.one('[data-request-form="refer"]')
    picker=page.one("[data-review-person]",scope=form)
    page.wait.until(lambda _:wording("req_route_all") in plain(picker.text))
    page.activate(picker)
    page.wait.until(lambda _:len(page.visible(".q-menu .q-item"))==3)
    page.capture("physical-request-approvers-"+language)
    choices=page.visible(".q-menu .q-item")
    assert len(choices)==3,form.text
    page.activate(choices[1])
    reason=page.one("textarea",scope=form)
    reason.send_keys("Check this request")
    page.wait.until(lambda _:reason.get_attribute("value")=="Check this request")
    page.check_dialog_field_layout(form)
    page.capture("physical-request-referral-"+language)
    page.activate(page.one("[data-review-back]",scope=form))
    page.activate(page.one("[data-group-action=approve]"))
    form=page.one('[data-request-form="approve"]')
    page.one("[data-self-approval]",wording("req_self_request"),scope=form)
    assert not page.visible("textarea",form)
    page.wait.until(lambda _:page.one("[data-save-decision]",scope=form).is_enabled())
    page.capture("physical-request-approve-"+language)
    page.one("[data-save-decision]",scope=form).send_keys(Keys.ENTER)
    destination="Reading room" if language=="en" else "قاعة المطالعة"
    actual="Desk 4" if language=="en" else "المكتب ٤"
    for action,state in (("pick","approved"),("dispatch","preparing"),("handover","in_transit"),("receive","on_loan"),("reshelve","received")):
        detail=page.one(f'[data-request-detail="{state}"]')
        if state in ("approved","preparing","in_transit"):
            page.one("[data-window-clock]",scope=detail)
            page.one("[data-window-status]",wording("req_window_open"),detail)
            assert bool(page.visible("[data-item-action=request_dates]",detail)) == (state!="in_transit")
        if state=="received":
            assert not page.visible("[data-return-panel]",detail)
            assert not page.visible(".erms-page-table tbody tr:first-child [data-return-label]")
        else:
            approved=state in ("approved","preparing")
            assert check_return(detail,"approved" if approved else "due")!=proposal
            if approved:
                assert wording("req_return_at_dispatch") in plain(detail.text)
            if state in ("approved","on_loan"):
                page.capture("physical-request-"+state+"-"+language)
        button("req_"+action,detail)
        form=page.one(f'[data-loan-form="{action}"]')
        page.check_dialog_field_layout(form,require_fields=False)
        def return_field(key):
            return page.one(f'[data-return-field="{key}"] textarea,textarea[data-return-field="{key}"]',scope=form)
        assert not page.visible('[data-return-field="reason"],[data-explanation]',form)
        if action=="handover":
            assert len(page.visible("[data-verify-delivery]",form))==1
            assert not page.one("[data-confirm-handling]",scope=form).is_enabled()
            assert not page.visible("textarea", form)
            page.one("[data-delivery-location]",destination,form)
            check_delivery_location_layout(page,form,language,"summary")
            page.capture("physical-handover-one-"+language,target=form)
            request_click(page,lambda:page.one("[data-edit-location]",wording("req_edit_delivery_location"),form))
            place=field("delivery_location").find_element(By.CSS_SELECTOR,"textarea")
            assert place.get_attribute("value")==destination
            page.select_field_text(place)
            place.send_keys(actual)
            page.wait.until(lambda _:place.get_attribute("value")==actual)
            check_delivery_location_layout(page,form,language,"edit")
        if action=="dispatch":
            place=field("delivery_location").find_element(By.CSS_SELECTOR,"textarea")
            assert not place.get_attribute("value")
            request_click(page,lambda:place)
            page.check_dialog_field_layout(form)
            place.send_keys(destination)
            check_delivery_location_layout(page,form,language,"dispatch")
        if action=="receive":
            return_field("condition").send_keys("Good")
            return_field("staging_area").send_keys("Desk 17")
            assert not page.visible(".q-select",form)
        if action in ("receive","reshelve"):
            page.one("[data-return-item]",scope=form)
            if action=="reshelve":
                page.one("[data-return-destination]",scope=form)
                page.see("Desk 17")
                assert not page.one("[data-confirm-handling]",scope=form).is_enabled()
            page.capture("physical-"+action+"-"+language,target=form)
        if language=="ar":
            button("req_receipt_scan" if action in ("receive","reshelve") else "req_use_scanner",form)
            frame=page.one("input[data-scan-frame],[data-scan-frame] input",scope=form)
            def scan(kind,key=None):
                response=page.api.post(storage+"/labels/"+kind+(f"/{key}" if key else ""))
                response.raise_for_status()
                frame.send_keys(response.json()["payload"],Keys.ENTER)
            if action=="reshelve":
                scan("space",shelf)
                page.see(wording("scan_step_items"))
            scan("aggregation",item)
            page.see("1 / 1")
            if action=="handover":
                scan("worker")
                page.wait.until(lambda _:page.one(".q-checkbox",scope=form).get_attribute("aria-checked")=="true")
            button("req_finish_items",form)
            page.see(wording("scan_step_badge"))
            scan("worker")
            page.see(wording("scan_step_review"))
        elif action=="pick":
            page.activate(page.one("[data-mark-all]",scope=form))
            page.wait.until(lambda _:"1 / 1" in page.one("[data-picked-count]",scope=form).text)
        elif action in ("handover","reshelve"):
            page.activate(page.one(".q-checkbox",scope=form))
            page.wait.until(lambda _:page.one(".q-checkbox",scope=form).get_attribute("aria-checked")=="true")
        page.wait.until(lambda _:page.one("[data-confirm-handling]",scope=form).is_enabled())
        page.activate(page.one("[data-confirm-handling]",scope=form))
        if action=="handover":
            pending=page.one('[data-request-detail="awaiting_acknowledgement"]')
            page.capture("physical-awaiting-receipt-"+language,target=pending)
            page.activate(page.one("[data-item-action=acknowledge]",scope=pending))
            receipt=page.one('[data-loan-form="acknowledge"]')
            assert not page.one("[data-confirm-handling]",scope=receipt).is_enabled()
            page.activate(page.one("[data-confirm-receipt]",scope=receipt))
            page.wait.until(lambda _:page.one("[data-confirm-handling]",scope=receipt).is_enabled())
            page.activate(page.one("[data-confirm-handling]",scope=receipt))
            loan=page.one('[data-request-detail="on_loan"]')
            page.wait.until(lambda _:actual in plain(loan.text) and
                            wording("req_delivery_location").casefold() in plain(loan.text).casefold())
            assert page.api.get(f"{requests}/aggregations/{item}/custody").json()["taken_to"]==actual
        if action in ("receive","reshelve"):
            result=page.one("[data-return-success]")
            page.one("[data-return-details]",scope=result)
            if action=="receive":
                page.see("Desk 17")
                page.one("[data-open-reshelving]",scope=result)
            page.activate(page.one("[data-return-details]",scope=result))
    detail=page.one('[data-request-detail="reshelved"]')
    button("close",detail)
    page.activate(page.one("[data-staff]"))
    page.one(".erms-page-table tbody tr:first-child [data-request-title=staff] bdi.text-weight-bold","Inspect "+language)
    check_queue_spacing()
    page.capture("physical-request-staff-"+language)
    check_narrow_dates("staff")
    open_first_cell("td:nth-child(3)")
    button("close",page.one("[data-request-detail]"))
    table=page.one(".erms-page-table")
    assert page.driver.execute_script("return getComputedStyle(arguments[0]).direction",table)==("rtl" if language=="ar" else "ltr")
    from uuid import uuid4
    response=page.api.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=[item],recipient_id=contact,
        purpose="Referral "+language,starts_at="2031-01-01T09:00Z",ends_at="2031-01-01T12:00Z",
        return_at="2031-01-04T09:00Z"))
    response.raise_for_status()
    line=response.json()["line_ids"][0]
    page.api.post(f"{requests}/lines/{line}/decisions",json=dict(
        command_id=str(uuid4()),action="review",reason="Check referral",version=1)).raise_for_status()
    page.activate(page.one("button.erms-nav-link",wording("title")))
    page.activate(page.one("button.erms-nav-link",wording("req_heading")))
    page.see("Referral "+language)
    page.activate(page.one(".erms-page-table tbody tr:first-child [data-return-cell]"))
    detail=page.one('[data-request-detail="under_review"]')
    button("req_refer",detail)
    form=page.one('[data-request-form="refer"]')
    page.one("[data-approver='0'] [aria-checked=true]",scope=form)
    field("why_refer").find_element(By.CSS_SELECTOR,"textarea").send_keys("Please review")
    page.wait.until(lambda _:page.one("[data-send-referral]",scope=form).is_enabled())
    page.one("[data-send-referral]",scope=form).send_keys(Keys.ENTER)
    detail=page.one('[data-request-detail="awaiting_approval"]')
    panel=page.one("[data-referral]",scope=detail)
    assert all(value in panel.text for value in ("Zed 1","Zed 2","Please review")),panel.text
    page.capture("physical-request-referred-"+language)
    button("close",detail)

    # Use a second person. The sender does not get a copy of a routine referral.
    import httpx
    from tools.check_webui_browser import PASSWORD

    def incoming(ids, refer=False):
        with httpx.Client(base_url=page.args.api, trust_env=False, timeout=30) as other:
            other.post("/api/v1/auth/login", json=dict(email="zed1@test.invalid", password=PASSWORD)).raise_for_status()
            other.headers["X-CSRF-Token"] = other.cookies["erms_csrf"]
            owner = other.get("/api/v1/auth/me").json()["user"]["id"]
            response = other.post(requests, json=dict(command_id=str(uuid4()), aggregation_ids=ids,
                recipient_id=owner, purpose="Inbox "+language, starts_at="2033-01-01T09:00Z",
                ends_at="2033-01-02T12:00Z", return_at="2033-01-04T09:00Z"))
            response.raise_for_status()
            result = response.json()
            if refer:
                for version, action in enumerate(("review", "refer"), 1):
                    other.post(f"{requests}/lines/{result['line_ids'][0]}/decisions", json=dict(
                        command_id=str(uuid4()), action=action, reason="Please review", version=version,
                        **({"referred_to_id":contact} if action=="refer" else {}))).raise_for_status()
            return result["id"]

    def open_notice(key, kind):
        def delivered(_):
            inbox="/api/v1/messages/inbox"
            rows=page.api.get(inbox).json()["items"]
            for n, row in enumerate(rows):
                card=page.api.get(inbox+"/"+row["id"]).json().get("physical_request") or {}
                if card.get("request_id")==key and card.get("kind")==kind:
                    return n+1
            return False

        position=page.wait.until(delivered)
        page.activate(page.one("button.erms-nav-link",page.t("messaging.navigation.inbox")))
        page.wait.until(lambda _:len(page.visible(".mailbox-message-row"))>=position)
        page.activate(page.visible(".mailbox-message-row")[position-1])
        return page.one("[data-request-card]")

    card=open_notice(incoming([item], refer=True), "referred")
    assert "PACK-"+language in card.text and "Please review" not in card.text
    page.capture("physical-request-inbox-"+language)
    page.activate(page.one("[data-request-link]",scope=card))
    detail=page.one('[data-request-detail="awaiting_approval"]')
    page.one("[data-referral]","Please review",detail)
    button("req_mail_back",detail)
    page.one("[data-request-card]")

    # Check one request with three items. Keep the existing wizard checks above.
    units=[row["id"] for row in fixture.json() if row["aggregation_number"].startswith("GROUP-"+language+"-")]
    assert len(units)==10
    for unit in units:
        path=f"/api/v1/aggregations/{unit}"
        page.api.post(path+"/location",headers={"If-Match":str(page.api.get(path).json()["version"])},
                  json=dict(current_space_id=shelf,assigned_space_id=shelf,reason="Grouped handling")).raise_for_status()
    key=incoming(units[:3])
    card=open_notice(key,"submitted")
    assert "Inbox "+language in card.text and "GROUP-"+language not in card.text
    page.capture("physical-request-group-inbox-"+language)
    page.activate(page.one("[data-request-link]",scope=card))
    detail=page.one(f"[data-request-group='{key}']")
    button("req_mail_back",detail)
    page.one("[data-request-card]")
    result=page.api.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=units[:3],recipient_id=contact,
        purpose="Procurement audit "+language,starts_at="2020-01-01T09:00Z",ends_at="2030-01-01T12:00Z",
        return_at="2030-01-04T09:00Z",instructions="Desk 14"))
    result.raise_for_status()
    group=result.json()["id"]
    page.activate(page.one("button.erms-nav-link",wording("req_heading")))
    page.activate(page.one("[data-staff]"))
    # The same request can be first in both queues. Wait for the new rows.
    target=".erms-page-table tbody tr:first-child [data-request-title={}] bdi.text-weight-bold"
    page.one(target.format("staff"),"Procurement audit "+language)
    page.capture("physical-groups-queue-"+language)
    page.activate(page.one(target.format("staff")))
    def action(name,n):
        selector=f'[data-group-action="{name}"]'
        # The selection can replace the button. Read its current count on each check.
        return page.wait.until(lambda _:next(
            (b for b in page.visible(selector) if f"({n})" in plain(b.text)),False))
    detail=page.one(f'[data-request-group="{group}"]')
    assert len(page.visible("[data-group-line]",detail))==3
    page.capture("physical-groups-detail-"+language,target=detail)
    request_click(page, lambda: action("review",3))
    action("approve",3)
    page.activate(page.visible("[data-group-line] .q-checkbox")[-1])
    action("approve",2)
    page.activate(page.one("[data-cancel-review]"))
    request_click(page, lambda: action("review",3))
    action("approve",3)
    page.capture("physical-groups-review-"+language)
    page.activate(page.visible("[data-group-line] .q-checkbox")[-1])
    page.wait.until(lambda _:any("2" in b.text for b in page.visible("[data-group-action=approve]")))
    request_click(page, lambda: action("approve",2))
    form=page.one('[data-request-form="approve"]')
    page.one("[data-self-approval]",wording("req_self_request"),scope=form)
    assert not page.visible("textarea",form)
    page.wait.until(lambda _:page.one("[data-save-decision]",scope=form).is_enabled())
    page.activate(page.one("[data-save-decision]",scope=form))
    action("pick",2)
    action("review",1)
    page.capture("physical-groups-mixed-"+language)
    request_click(page, lambda: action("pick",2))
    form=page.one('[data-loan-form="pick"]')
    page.activate(page.one("[data-mark-all]"))
    page.wait.until(lambda _:"2 / 2" in page.one("[data-picked-count]").text)
    page.capture("physical-groups-pick-"+language,target=form)
    page.activate(page.one("[data-print-picklist]",scope=form))
    preview=page.one("[data-pick-preview]")
    page.one("[data-pick-paper][data-rendered='1'] canvas",scope=preview)
    assert page.one("[data-pick-print]",scope=preview).is_enabled()
    page.capture("physical-picklist-preview-"+language,target=preview)
    page.activate(page.one("[data-preview-back]",scope=preview))
    page.wait.until(lambda _:not page.visible("[data-pick-preview]"))
    assert "2 / 2" in page.one("[data-picked-count]").text
    request_click(page, lambda: page.one("[data-view-dates]",scope=form))
    dates=page.one("[data-delivery-summary]")
    request_click(page, lambda: page.one("[data-change-dates]",scope=dates))
    change=page.one("[data-request-dates]")
    page.check_dialog_field_layout(change)
    page.capture("physical-dates-"+language,target=change)
    request_click(page, lambda: page.one("[data-dates-back]",scope=change))
    page.wait.until(lambda _:not page.visible("[data-request-dates]"))
    button("req_route_back",dates)
    page.wait.until(lambda _:not page.visible("[data-delivery-summary]"))
    assert not page.visible("textarea",form)
    page.activate(page.one("[data-confirm-handling]",scope=form))
    assert action("dispatch",2).is_enabled()
    page.one("[data-window-status]",wording("req_window_open"))
    request_click(page, lambda: action("request_dates",2))
    change=page.one("[data-request-dates]")
    # Check both eligible items after the dialog opens. The third item still needs review.
    page.wait.until(lambda driver: dialog_ready(driver, change))
    assert all(f"GROUP-{language}-{i}" in change.text for i in (1,2))
    assert f"GROUP-{language}-3" not in change.text
    page.one("[data-dates-send]",wording("req_direct_send"),scope=change)
    assert wording("req_direct_dates") in plain(change.text)
    page.check_dialog_field_layout(change)
    page.capture("physical-window-change-"+language,target=change)
    page.one("[data-dates-back]",scope=change).send_keys(Keys.ENTER)
    page.wait.until(lambda _:not page.visible("[data-request-dates]"))
    request_click(page, lambda: action("dispatch",2))
    form=page.one('[data-loan-form="dispatch"]')
    assert wording("req_group_partial") in plain(form.text)
    assert len(page.visible("textarea",form))==1
    page.capture("physical-groups-dispatch-"+language,target=form)
    page.activate(page.one("[data-confirm-handling]",scope=form))
    action("handover",2)
    assert len(page.visible("[data-group-line]"))==3
    assert len(page.visible("[data-item-dispatch]"))==2
    assert not page.visible("[data-dispatch-stamp], [data-group-action=request_dates]")
    request_click(page, lambda: page.one("[data-group-history] .q-item"))
    page.wait.until(lambda _:"GROUP-"+language in page.one("[data-group-history]").text)
    button("req_staff",page.one("[data-request-group]"))
    page.activate(page.one('.q-tab[name=mine], [data-mine]'))
    page.activate(page.one(target.format("mine"),"Procurement audit "+language))
    request_click(page, lambda: action("acknowledge",2))
    form=page.one('[data-loan-form="acknowledge"]')
    page.activate(page.one(".q-checkbox",scope=form))
    assert not page.visible("textarea",form)
    page.wait.until(lambda _:page.one("[data-confirm-handling]",scope=form).is_enabled())
    page.activate(page.one("[data-confirm-handling]",scope=form))
    action("return_transit",2)
    action("extend",2)
    button("req_mine",page.one("[data-request-group]"))

    # Keep the review controls and the reason visible when the user changes pages.
    large=page.api.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=units,recipient_id=contact,
        purpose="Financial audit "+language,starts_at="2035-01-01T09:00Z",ends_at="2035-01-02T12:00Z",
        return_at="2035-01-10T09:00Z"))
    large.raise_for_status()
    page.activate(page.one("[data-staff]"))
    page.activate(page.one(target.format("staff"),"Financial audit "+language))
    view=page.one(f'[data-request-group="{large.json()["id"]}"]')
    assert len(page.visible("[data-group-line]",view))==5
    request_click(page, lambda: action("review",10))
    # Both views have a page check box. Wait for the review controls first.
    action("refer",10)
    page.activate(page.one("[data-mark-page]"))
    action("approve",5)
    page.activate(page.one("[data-mark-page]"))
    request_click(page, lambda: action("refer",10))
    form=page.one('[data-request-form="refer"]')
    page.wait.until(lambda _:wording("req_route_all") in plain(form.text))
    reason=page.one("textarea",scope=form)
    reason.send_keys("One reason for this selection")
    pager=page.one(".q-pagination",scope=view)
    page.activate(next(b for b in page.visible("button",pager) if b.text.strip()=="2"))
    page.one(f'[data-group-line="{large.json()["line_ids"][5]}"]',scope=view)
    assert reason.get_attribute("value")=="One reason for this selection"
    assert page.driver.execute_script("""
        const pane=arguments[0], table=pane.querySelector('[data-request-table]');
        const footer=pane.querySelector('.q-pagination').getBoundingClientRect();
        return table.scrollWidth<=table.clientWidth+1 && footer.bottom<=innerHeight && pane.scrollWidth<=pane.clientWidth+1
    """,view)
    page.wait.until(lambda _:not page.driver.find_elements(By.CSS_SELECTOR,".q-notification"))
    page.capture("physical-review-paged-"+language,target=view)
    page.activate(page.one("[data-review-back]",scope=form))
    request_click(page, lambda: action("propose",10))
    form=page.one('[data-request-form="propose"]')
    page.check_dialog_field_layout(form)
    page.capture("physical-review-dates-"+language,target=view)
    page.activate(page.one("[data-cancel-review]"))
    action("review",10)
    assert len(page.visible("[data-group-line]",view))==5
    assert page.visible("[data-group-line]",view)[0].get_attribute("data-group-line")==str(large.json()["line_ids"][0])
    check=page.api.get(f'{requests}/groups/{large.json()["id"]}',params={"scope":"staff"})
    assert check.json()["states"]==["submitted"]
    button("req_staff",view)

    check_loan_decisions(page,units,contact,language,wording,button,action,target)


def check_loan_decisions(page,units,contact,language,wording,button,action,target):
    """Check the deadlines and return actions for a delivery of two items."""
    from uuid import uuid4
    from selenium.webdriver.common.by import By
    from tools.check_webui_browser import plain

    requests="/api/v1/physical-requests"
    title="Delivery window "+language
    delivery=page.api.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=units[3:5],
        recipient_id=contact,purpose=title,starts_at="2020-01-01T09:00Z",ends_at="2030-01-01T12:00Z",
        return_at="2030-01-04T09:00Z",instructions="Desk 14"))
    delivery.raise_for_status()
    path=f'{requests}/groups/{delivery.json()["id"]}'
    for op in ("approve","pick","dispatch","extend"):
        rows=page.api.get(path,params=dict(scope="staff")).json()["items"]
        body=dict(command_id=str(uuid4()),action=op,reason="Check delivery times",
                  lines=[dict(id=r["id"],version=r["version"]) for r in rows])
        if op=="approve":
            body["begin_review"]=True
        if op=="dispatch":
            body["taken_to"]="Building 8"
        if op=="extend":
            body["deadline"]="2030-01-12T09:00Z"
        page.api.post(path+("/decisions" if op=="approve" else "/handling"),json=body).raise_for_status()
    # Wait for the new request in both queues. A message can cover the tab.
    page.wait.until(lambda _:not page.visible(".q-notification"))
    page.activate(page.one("[data-mine]"))
    page.one(target.format("mine"),title)
    page.one("[data-extension-pending]",wording("req_extension_pending"))
    assert not page.visible("[data-extension-filter]")
    page.wait.until(lambda _:not page.visible(".q-notification"))
    page.activate(page.one("[data-staff]"))
    page.one(target.format("staff"),title)
    page.one("[data-extension-pending]",wording("req_extension_pending"))
    page.wait.until(lambda _:not page.visible(".q-notification"))
    queue=page.one(".physical-request-queue")
    page.activate(page.one("[data-extension-filter]",wording("req_extension_filter")))
    page.activate(page.one("button",wording("req_search"),scope=queue))
    page.wait.until(lambda _:len(page.visible("[data-request-title=staff]"))==1)
    page.capture("physical-extension-queue-"+language)
    page.activate(page.one("[data-extension-filter]"))
    page.activate(page.one("button",wording("req_search"),scope=queue))
    page.wait.until(lambda _:len(page.visible("[data-request-title=staff]"))>1)
    page.activate(page.one(target.format("staff"),title))
    view=page.one(f'[data-request-group="{delivery.json()["id"]}"]')
    summary=page.one("[data-extension-summary]",scope=view)
    for label in ("req_extension_pending","req_extension_authority","req_requested_extension"):
        assert wording(label) in plain(summary.text), summary.text
    stamp=page.one("[data-dispatch-stamp]",scope=view)
    assert wording("req_window_dispatched")+" · " in plain(stamp.text)
    page.one("[data-window-status]",wording("req_window_open"),view)
    assert len(page.visible("[data-window]",view))==1
    assert not page.visible("[data-group-action=dispatch], [data-group-action=request_dates]",view)
    action("handover",2)
    assert not page.visible("[data-group-action=recall]",view)
    page.capture("physical-window-"+language,target=view)
    if page.args.browser in {"chrome","edge"}:
        page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width":390,"height":844,"deviceScaleFactor":1,"mobile":False})
        try:
            page.wait.until(lambda _:page.driver.execute_script(
                "return innerWidth===390 && arguments[0].scrollWidth<=arguments[0].clientWidth+1",view))
            page.capture("physical-window-narrow-"+language,target=view)
        finally:
            page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
        page.wait.until(lambda _:page.driver.execute_script("return innerWidth>390"))
    def check_deadline_labels(form, proposed):
        # The Arabic explanation also contains the text of the current deadline label.
        summary=page.one("[data-extension-dates]",scope=form)
        labels=[plain(line) for line in summary.text.splitlines()]
        assert labels.count(wording("req_ext_current"))==1, labels
        assert labels.count(wording("req_requested_extension"))==int(proposed), labels

    def confirm_reopened(form):
        # The button can appear before the dialog stops moving.
        save=page.one("[data-confirm-handling]",scope=form)
        page.wait.until(lambda _:save.is_enabled() and page.driver.execute_script("""
            const button=arguments[0], rect=button.getBoundingClientRect();
            return !button.closest('.q-dialog__inner').getAnimations().length &&
                !document.querySelector('.q-notification') &&
                button.contains(document.elementFromPoint(rect.x+rect.width/2, rect.y+rect.height/2));
        """,save))
        page.activate(save)

    request_click(page, lambda: action("approve_extension",2))
    approval='[data-loan-form="approve_extension"]'
    form=page.one(approval)
    check_deadline_labels(form,True)
    for row in rows:
        assert row["aggregation_number"] in plain(page.one("[data-extension-items]",scope=form).text)
    save=page.one("[data-confirm-handling]",scope=form)
    page.one("[data-self-approval]",wording("req_self_extension"),scope=form)
    assert not page.visible("textarea",form)
    page.wait.until(lambda _:save.is_enabled())
    page.check_dialog_field_layout(form,require_fields=False)
    page.capture("physical-extension-"+language,target=form)
    button("req_route_back",form)
    page.wait.until(lambda _:not page.visible(approval))
    request_click(page, lambda: action("approve_extension",2))
    form=page.one(approval)
    page.one("[data-self-approval]",wording("req_self_extension"),scope=form)
    assert not page.visible("textarea",form)
    confirm_reopened(form)
    page.wait.until(lambda _:any(wording("req_ext_approved") in plain(e.text)
        for e in page.visible("[data-request-group] [role=status]")))
    view=page.one("[data-request-group]")
    checked=page.api.get(path,params=dict(scope="staff")).json()["items"]
    assert len(checked)==2 and all(row["requested_extension"] is None and
        row["due_at"].startswith("2030-01-12T09:00") for row in checked)
    assert not page.visible("[data-group-action=recall]",view)

    def loan_command(op, **fields):
        current=page.api.get(path,params=dict(scope="staff")).json()["items"]
        body=dict(command_id=str(uuid4()),action=op,reason="Check the return",
                  lines=[dict(id=r["id"],version=r["version"]) for r in current],**fields)
        page.api.post(path+"/handling",json=body).raise_for_status()

    def wait_for_notices():
        # The test user receives notices for each item in each role.
        page.wait.until(lambda _:not page.driver.find_elements(By.CSS_SELECTOR,".q-notification"))

    def reopen():
        wait_for_notices()
        button("req_staff",page.one("[data-request-group]"))
        page.wait.until(lambda _:not page.visible("[data-request-group]"))
        request_click(page, lambda:page.one(target.format("staff"),title))
        return page.one(f'[data-request-group="{delivery.json()["id"]}"]')

    def recipient_delivery(count, report=False):
        wait_for_notices()
        button("req_staff",page.one("[data-request-group]"))
        page.wait.until(lambda _:not page.visible("[data-request-group]"))
        request_click(page,lambda:page.one("[data-mine]"))
        request_click(page,lambda:page.one(target.format("mine"),title))
        if report:
            request_click(page,lambda:action("non_receipt",count))
            report_form=page.one('[data-loan-form="non_receipt"]')
            assert not page.one("[data-confirm-handling]",scope=report_form).is_enabled()
            page.one("textarea",scope=report_form).send_keys("No delivery at reception" if language=="en" else "لم تصل الوثائق إلى الاستقبال")
            page.check_dialog_field_layout(report_form)
            page.capture("physical-non-receipt-"+language,target=report_form)
            confirm_reopened(report_form)
            page.wait.until(lambda _:wording("req_delivery_disputed") in plain(page.one("[data-request-group]").text))
        else:
            request_click(page,lambda:action("acknowledge",count))
            ack=page.one('[data-loan-form="acknowledge"]')
            assert not page.visible("textarea",ack)
            if count>5:
                request_click(page,lambda:page.one("[data-acknowledge-toggle]",scope=ack))
                page.one("[data-acknowledge-table]",scope=ack)
            page.activate(page.one("[data-confirm-receipt]",scope=ack))
            page.capture("physical-acknowledge-"+str(count)+"-"+language,target=ack)
            confirm_reopened(ack)
            action("return_transit",count if count<=5 else 5)
        wait_for_notices()
        button("req_mine",page.one("[data-request-group]"))
        page.wait.until(lambda _:not page.visible("[data-request-group]"))
        request_click(page,lambda:page.one("[data-staff]"))
        request_click(page,lambda:page.one(target.format("staff"),title))
        page.one("[data-request-group]")

    request_click(page, lambda: action("handover",2))
    selector='[data-loan-form="handover"]'
    form=page.one(selector)
    assert len(page.visible(".q-checkbox",form))==1
    assert "Building 8" in plain(page.one("[data-delivery-location]",scope=form).text)
    request_click(page,lambda:page.one("[data-edit-location]",scope=form))
    page.one("textarea",scope=form).send_keys(" change")
    request_click(page,lambda:page.one("[data-cancel-location]",wording("req_cancel_location_edit"),form))
    assert "Building 8" in plain(page.one("[data-delivery-location]",scope=form).text)
    assert not page.visible("textarea",form)
    check=page.one("[data-verify-delivery]",scope=form)
    assert check.get_attribute("aria-checked")=="false"
    assert not page.one("[data-confirm-handling]",scope=form).is_enabled()
    for row in rows:
        assert row["aggregation_number"] in plain(page.one("[data-handover-items]",scope=form).text)
        assert row["recipient"] in plain(check.text)
    page.activate(check)
    page.wait.until(lambda _:page.one("[data-confirm-handling]",scope=form).is_enabled())
    page.check_dialog_field_layout(form,require_fields=False)
    page.capture("physical-handover-two-"+language,target=form)
    button("req_route_back",form)
    page.wait.until(lambda _:not page.visible(selector))
    request_click(page, lambda: action("handover",2))
    form=page.one(selector)
    assert page.one("[data-verify-delivery]",scope=form).get_attribute("aria-checked")=="false"
    page.activate(page.one("[data-verify-delivery]",scope=form))
    confirm_reopened(form)
    page.wait.until(lambda _:not page.visible(selector))
    page.one(f'[data-request-group="{delivery.json()["id"]}"]')
    current=page.api.get(path,params=dict(scope="staff")).json()["items"]
    assert len(current)==2 and all(r["state"]=="awaiting_acknowledgement" and r["taken_to"]=="Building 8" for r in current)
    recipient_delivery(2,report=True)
    action("redeliver",2)
    request_click(page,lambda:action("resend_ack",2))
    resolution=page.one('[data-loan-form="resend_ack"]')
    assert not page.one("[data-confirm-handling]",scope=resolution).is_enabled()
    page.one("textarea",scope=resolution).send_keys("Located at reception" if language=="en" else "عُثر عليها في الاستقبال")
    page.check_dialog_field_layout(resolution)
    page.capture("physical-resend-ack-"+language,target=resolution)
    confirm_reopened(resolution)
    page.wait.until(lambda _:wording("req_awaiting_acknowledgement") in plain(page.one("[data-request-group]").text))
    recipient_delivery(2)
    current=page.api.get(path,params=dict(scope="staff")).json()["items"]
    assert all(r["state"]=="on_loan" and r["taken_to"]=="Building 8" for r in current)
    loan_command("extend",deadline="2030-01-15T09:00Z")
    view=reopen()
    assert not page.visible("[data-group-action=recall]",view)
    text="Audit in progress" if language=="en" else "التدقيق جارٍ"
    for op,notice in (("reject_extension","req_loan_rejected"),("recall","req_loan_recalled")):
        request_click(page, lambda:action(op,2))
        selector=f'[data-loan-form="{op}"]'
        form=page.one(selector)
        check_deadline_labels(form,op=="reject_extension")
        assert not page.visible("[data-self-approval]",form)
        assert not page.one("[data-confirm-handling]",scope=form).is_enabled()
        reason=page.one("textarea",scope=form)
        reason.send_keys(text)
        page.wait.until(lambda _:page.one("[data-confirm-handling]",scope=form).is_enabled())
        assert reason==page.driver.switch_to.active_element
        page.check_dialog_field_layout(form)
        wait_for_notices()
        page.capture("physical-"+op+"-"+language,target=form)
        button("req_route_back",form)
        page.wait.until(lambda _:not page.visible(selector))
        request_click(page, lambda:action(op,2))
        form=page.one(selector)
        assert page.one("textarea",scope=form).get_attribute("value")==text
        confirm_reopened(form)
        page.wait.until(lambda _:any(wording(notice) in plain(e.text)
            for e in page.visible("[data-request-group] [role=status]")))
        view=page.one("[data-request-group]")
        current=page.api.get(path,params=dict(scope="staff")).json()["items"]
        assert len(current)==2 and all(row["requested_extension"] is None and
            row["due_at"].startswith("2030-01-12T09:00") and row["state"]=="on_loan"
            and bool(row["recalled_at"])==(op=="recall") for row in current)
    assert not page.visible("[data-group-action=recall]",view)
    loan_command("return_transit")
    view=reopen()
    action("receive",2)
    assert not page.visible("[data-group-action=recall]",view)
    wait_for_notices()
    page.capture("physical-return-transit-"+language,target=view)
    button("req_staff",view)
    page.wait.until(lambda _:not page.visible("[data-request-group]"))

    # Accept new dates while the first loan is still in return transit.
    title="Next booking "+language
    future=page.api.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=units[3:4],
        recipient_id=contact,purpose=title,starts_at="2030-02-01T09:00Z",ends_at="2030-02-02T09:00Z",
        return_at="2030-02-05T09:00Z"))
    future.raise_for_status()
    key=future.json()["line_ids"][0]
    for version,op in enumerate(("review","propose","accept"),1):
        body=dict(command_id=str(uuid4()),action=op,version=version)
        if op=="propose":
            body.update(reason="Allow time for the return",window=dict(starts_at="2030-02-07T09:00Z",
                        ends_at="2030-02-08T09:00Z",return_at="2030-02-12T09:00Z"))
        page.api.post(f"{requests}/lines/{key}/decisions",json=body).raise_for_status()
    request_click(page, lambda:page.one("[data-mine]"))
    request_click(page, lambda:page.one(target.format("mine"),title))
    detail=page.one('[data-request-detail="under_review"]')
    page.one("[data-item-action=approve]",scope=detail)
    assert wording("req_dates_accepted") in plain(detail.text)
    assert wording("req_booking_ahead") in plain(detail.text)
    wait_for_notices()
    page.capture("physical-advance-"+language,target=detail)
    request_click(page, lambda:page.one("[data-booking-link]",scope=detail))
    old=page.one('[data-request-detail="return_in_transit"]')
    page.one("[data-item-action=receive]",scope=old)
    button("close",old)
    request_click(page, lambda:page.one("[data-item-action=approve]",scope=detail))
    form=page.one('[data-request-form="approve"]')
    page.one("[data-self-approval]",wording("req_self_request"),scope=form)
    assert not page.visible("textarea",form)
    assert page.one("[data-save-decision]",scope=form).is_enabled()
    page.check_dialog_field_layout(form,require_fields=False)
    page.capture("physical-self-request-"+language,target=form)
    button("req_route_back",form)
    button("close",page.one('[data-request-detail="under_review"]'))
    request_click(page, lambda:page.one("[data-staff]"))
    request_click(page, lambda:page.one(target.format("staff"),title))
    view=page.one('[data-request-group]')
    page.one("[data-dates-accepted]",scope=view)
    page.one("[data-booking-link]",scope=view)
    request_click(page, lambda:page.one("[data-group-action=review]",scope=view))
    page.one("[data-group-action=approve]",scope=view)
    page.capture("physical-advance-staff-"+language,target=view)
    page.activate(page.one("[data-cancel-review]",scope=view))
    button("req_staff",view)

    # A reviewer who also picks items can send dates in one action.
    title="Revised delivery "+language
    created=page.api.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=units[6:8],
        recipient_id=contact,purpose=title,starts_at="2031-03-01T09:00Z",
        ends_at="2031-03-02T09:00Z",return_at="2031-03-05T09:00Z"))
    created.raise_for_status()
    group=created.json()["id"]
    path=f"{requests}/groups/{group}"
    page.api.post(path+"/decisions",json=dict(command_id=str(uuid4()),begin_review=True,
        action="approve",lines=[dict(id=i,version=1) for i in created.json()["line_ids"]])).raise_for_status()
    request_click(page,lambda:page.one("[data-mine]"))
    page.one(target.format("mine"),title)
    request_click(page,lambda:page.one("[data-staff]"))
    request_click(page,lambda:page.one(target.format("staff"),title))
    request_click(page,lambda:page.one("[data-group-action=request_dates]"))
    change=page.one("[data-request-dates]")
    values=page.visible('input[type="datetime-local"]',change)
    assert len(values)==3
    for field,value in zip(values,("2031-03-04T09:00","2031-03-05T09:00","2031-03-09T09:00")):
        page.driver.execute_script("""Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(arguments[0],arguments[1]);
            arguments[0].dispatchEvent(new Event('input',{bubbles:true}));arguments[0].dispatchEvent(new Event('change',{bubbles:true}));""",field,value)
    page.one("textarea",scope=change).send_keys("Office closed")
    request_click(page,lambda:page.one("[data-dates-send]",wording("req_direct_send"),scope=change))
    page.wait.until(lambda _:not page.visible("[data-request-dates]"))
    wait_for_notices()
    revised=page.api.get(path,params=dict(scope="staff")).json()["items"]
    assert len(revised)==2 and all(r["action"]=="propose" and r["state"]=="under_review" for r in revised)
    request_click(page,lambda:page.one("[data-mine]"))
    request_click(page,lambda:page.one(target.format("mine"),title))
    view=page.one(f'[data-request-group="{group}"]')
    page.one("[data-date-guidance]",wording("req_accept_to_continue"),scope=view)
    action("accept",2)
    assert not page.visible("[data-group-action=approve]",view)
    page.capture("physical-request-proposal-"+language,target=view)
    button("req_mine",view)

    # Check the complete selection across two pages of the same dispatch.
    wait_for_notices()
    title="One delivery "+language
    batch=page.api.post(requests,json=dict(command_id=str(uuid4()),aggregation_ids=units[2:3]+units[5:],
        recipient_id=contact,purpose=title,starts_at="2026-01-01T09:00Z",
        ends_at="2030-01-01T12:00Z",return_at="2030-01-04T09:00Z",instructions="Desk 17"))
    batch.raise_for_status()
    group=batch.json()["id"]
    path=f"{requests}/groups/{group}"
    page.api.post(path+"/decisions",json=dict(command_id=str(uuid4()),begin_review=True,
        action="approve",lines=[dict(id=i,version=1) for i in batch.json()["line_ids"]])).raise_for_status()
    loan_command("pick")
    loan_command("dispatch")
    rows=page.api.get(path,params=dict(scope="staff")).json()["items"]
    assert len(rows)==6
    request_click(page,lambda:page.one("[data-staff]"))
    request_click(page,lambda:page.one(target.format("staff"),title))
    view=page.one(f'[data-request-group="{group}"]')
    action("handover",5)
    pager=page.one(".q-pagination",scope=view)
    page.activate(next(b for b in page.visible("button",pager) if b.text.strip()=="2"))
    page.one(f'[data-group-line="{rows[5]["id"]}"]',scope=view)
    page.activate(page.one("[data-mark-page]",scope=view))
    request_click(page,lambda:action("handover",6))
    form=page.one('[data-loan-form="handover"]')
    page.one("[data-delivery-location]",wording("req_receipt_none"),form)
    check=page.one("[data-verify-delivery]",scope=form)
    assert len(page.visible(".q-checkbox",form))==1
    assert "6" in plain(check.text) and not page.visible("[data-handover-table]",form)
    page.activate(check)
    request_click(page,lambda:page.one("[data-handover-toggle]",scope=form))
    table=page.one("[data-handover-table]",scope=form)
    assert len(page.visible('[role=row]',table))==6
    page.check_dialog_field_layout(form)
    page.capture("physical-handover-paged-"+language,target=form)
    page.activate(page.one('[data-handover-items] button[aria-label="'+wording("next")+'"]',scope=form))
    page.wait.until(lambda _:rows[-1]["aggregation_number"] in plain(page.one("[data-handover-table]",scope=form).text))
    field=page.one("input[data-handover-search],[data-handover-search] input",scope=form)
    field.send_keys(rows[0]["aggregation_number"])
    page.wait.until(lambda _:rows[0]["aggregation_number"] in plain(page.one("[data-handover-table]",scope=form).text))
    assert check.get_attribute("aria-checked")=="true"
    page.check_dialog_field_layout(form)
    page.capture("physical-handover-search-"+language,target=form)
    confirm_reopened(form)
    page.wait.until(lambda _:not page.visible('[data-loan-form="handover"]'))
    latest=page.api.get(path,params=dict(scope="staff")).json()["items"]
    assert len(latest)==6 and all(r["state"]=="awaiting_acknowledgement" for r in latest)
    page.wait.until(lambda _:wording("req_awaiting_acknowledgement") in plain(page.one("[data-request-group]").text))
    recipient_delivery(6)
    latest=page.api.get(path,params=dict(scope="staff")).json()["items"]
    assert all(r["state"]=="on_loan" for r in latest)
    # Wait for the delivery notices before the next language starts.
    page.one(f'[data-request-group="{group}"] [data-group-action=recall]')
    wait_for_notices()
    button("req_staff",page.one(f'[data-request-group="{group}"]'))


def check_site_transfer(page, site, wording, button, option, enter, language):
    import json
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys

    base = "/api/v1/physical-spaces"
    code, name = site["code"], site["name"]
    page.activate(page.one("button.erms-nav-link", wording("title")))
    page.click(code+" · "+name)
    page.see(site["full_address"])
    button("open_details")
    with TemporaryDirectory() as folder:
        file = Path(folder) / f"site-{site['id']}.json"
        if hasattr(page.driver, "execute_cdp_cmd"):
            page.driver.execute_cdp_cmd("Browser.setDownloadBehavior", {"behavior":"allow","downloadPath":folder})
        button("transfer_export")
        form = page.one("[data-site-export]")
        for checkbox in form.find_elements(By.CSS_SELECTOR, "[role=checkbox]"):
            assert checkbox.get_attribute("aria-checked") == "false"
            if language=="en":
                checkbox.send_keys(Keys.SPACE)
        button("transfer_prepare", form)
        progress = page.one("[data-transfer-progress]")
        page.see(wording("transfer_download_deadline"))
        deadline = page.one("[data-transfer-deadline]", scope=progress).text
        assert deadline.count(":") == 2
        assert any("/" in e.text or e.text == "UTC" for e in page.visible("[dir=ltr]", progress))
        page.capture("site-transfer-ready-"+language)
        button("transfer_download", progress)
        page.wait.until(lambda _:not page.visible(".q-dialog"))
        if hasattr(page.driver, "execute_cdp_cmd"):
            page.wait.until(lambda _:file.exists() and file.stat().st_size)
        else:
            data=page.api.post(f"{base}/sites/{site['id']}/export",json={"include_contact":language=="en","include_security":language=="en"})
            data.raise_for_status()
            file.write_bytes(data.content)
        data=json.loads(file.read_bytes())
        assert bool(data["settings"]["contact_email"])==bool(data["security_levels"])==(language=="en")
        button("back_tree")
        button("transfer_list")
        page.see(wording("transfer_download_deadline"))
        assert deadline == page.visible("[data-transfer-deadline]")[0].text
        button("close", page.one("[data-transfer-progress]"))
        page.wait.until(lambda _:not page.visible(".q-dialog"))
        for cancel in (True,False):
            button("transfer_import")
            form = page.one("[data-site-import]")
            option("creating_role","ARCHIVE")
            form.find_element(By.CSS_SELECTOR, "input[type=file]").send_keys(str(file))
            page.wait.until(lambda _:file.name in form.text and page.button(wording("transfer_preview"),form).is_enabled())
            button("transfer_preview",form)
            page.see(wording("transfer_site_conflict"))
            enter("transfer_site_code",code+"-COPY")
            if language=="ar":
                page.see(wording("transfer_blank"))
                option("contact","admin@test.invalid")
                levels=page.api.get(base+"/setup-options/security",params={"selected_id":site["security_level_id"]})
                levels.raise_for_status()
                option("security",levels.json()["items"][0]["code"])
            button("transfer_preview",form)
            confirm=page.button(wording("transfer_confirm"),form)
            page.wait.until(lambda _: confirm.is_enabled())
            page.see(wording("transfer_matched" if language=="en" else "transfer_blank"))
            page.check_dialog_field_layout(form)
            if cancel:
                page.click(page.t("common.action.cancel"),form)
                page.wait.until(lambda _:not page.visible(".q-dialog"))
                rows=page.api.get(base+"/nodes").json()["items"]
                assert not any(r["code"]==code+"-COPY" for r in rows)
            else:
                button("transfer_confirm",form)
                page.wait.until(lambda _:not page.visible(".q-dialog"))
                page.see(site["full_address"]+"-COPY")
                rows=page.api.get(base+"/nodes").json()["items"]
                assert next(r for r in rows if r["code"]==code+"-COPY")["publication"]=="draft"


def check_wizard(page, role, level, contact, wording, button, dialog, review_levels):
    """Check wizard progress in both languages. Build one large Site."""
    from selenium.webdriver.common.keys import Keys
    from tools.webui_browser_shell import record_resize_notifications
    from tools.webui_space_tab_timings import wait_for_hierarchy

    levels = ["building", "floor", "room", "bay", "row", "shelf", "slot"]
    address = "BL/BL01/F01/RM01/BY01/RW01/SH01/SL01"
    sites = {}
    for code, types, usage, limit in (("BL", levels, "required", None),
                                      ("AW", levels[2:], "required", None),
                                      ("ST", [], "optional", 4),
                                      ("EN", ["room", "shelf"], "optional", 4),
                                      ("AR", ["room", "shelf"], "optional", 4)):
        response = page.api.post("/api/v1/physical-spaces/sites", json={
            "creating_role_id":role, "code":code, "name":"Amana Wathaiq",
            "levels":["site", *types], "security_level_id":level, "storage_order":1,
            "address":"Archive Road", "telephone":"123", "contact_user_id":contact,
            "box_usage":usage, "terminal_limit":limit, "translations":{"ar":{"name":"أمانة الوثائق"}}})
        response.raise_for_status()
        sites[code] = response.json()["id"]

    def count_fields(form, expected):
        def all_visible(_):
            fields = page.visible("input[type=number]", form)
            return fields if len(fields) == expected else False
        return page.wait.until(all_visible)

    def select_site(code):
        name = "أمانة الوثائق" if page.language == "ar" else "Amana Wathaiq"
        current = page.one('[data-space-tree] button[aria-current="true"]')
        if current.text != code + " · " + name:
            page.activate(page.one("[data-space-tree] button", code + " · " + name))
        page.wait.until(lambda _: any(node.text == code for node in page.visible("[data-space-summary] [dir=ltr]")))
        return name

    def open_wizard(code, counts):
        name = select_site(code)
        button("wizard")
        form = dialog()
        inputs = count_fields(form, len(counts))
        for control, count in zip(inputs, counts, strict=True):
            page.select_field_text(control)
            control.send_keys(str(count))
        page.check_dialog_field_layout(form)
        if code == "BL":
            page.capture("wizard-counts-"+page.language)
        button("review",form)
        page.one("[data-wizard-levels]")
        assert name in page.one("[data-space-wizard-review] [data-space-identity]").text
        return form

    page.activate(page.one("button.erms-nav-link", wording("title")))
    for language in ("en", "ar"):
        if language != page.language:
            page.language_change(language, on_settings=False)
        with page.check("hide the wizard when the Site has no levels below it"):
            select_site("ST")
            check_site_actions_without_wizard(page, wording)
            button("open_details")
            check_site_actions_without_wizard(page, wording)
            button("back_tree")
        with page.check("review all levels and select each illustration"):
            form = open_wizard("BL", [1,1,4,10,2,20,48])
            review_levels(address, 78526, levels)
            assert page.one("[data-wizard-capacity]").text == "307,200"
            page.capture("wizard-all-"+language)
            for kind, code in zip(levels, address.split("/")[1:], strict=True):
                row = page.one(f'[data-wizard-level="{kind}"]')
                row.send_keys(Keys.ENTER)
                page.wait.until(lambda _: row.get_attribute("aria-pressed") == "true" and
                                page.driver.execute_script("""
                    const use = document.querySelector('[data-wizard-picture] use');
                    const active = document.querySelector('[data-wizard-address] .font-bold');
                    return use && use.href.baseVal.endsWith('#'+arguments[0]) && use.getBBox().width > 0 &&
                        active && active.textContent === arguments[1];
                """, kind, code), f"Missing illustration or highlight for {kind}")
                page.see(wording("wizard_one_"+kind))
                if kind in ("building", "floor", "room"):
                    page.capture("wizard-"+kind+"-"+language)
                if kind == "shelf":
                    assert "192" in page.one("[data-wizard-focus]").text
                    page.capture("wizard-shelf-"+language)
            page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                                         {"width":375,"height":812,"deviceScaleFactor":1,"mobile":False})
            try:
                page.capture("wizard-narrow-"+language)
                assert page.driver.execute_script(
                    "return arguments[0].scrollWidth <= arguments[0].clientWidth + 1", form)
            finally:
                page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
                page.wait.until(lambda _:page.driver.execute_script("return innerWidth > 800"))
                record_resize_notifications(page)
            page.button(page.t("common.action.cancel"), form).send_keys(Keys.ENTER)
            page.wait.until(lambda _:not page.visible(".q-dialog"))
        with page.check("review the five-level Site without generating its spaces"):
            form = open_wizard("AW", [4,10,2,20,48])
            review_levels("AW/RM01/BY01/RW01/SH01/SL01", 78524, levels[2:])
            assert "76,800" in page.one('[data-wizard-level="slot"]').text
            assert page.one("[data-wizard-capacity]").text == "307,200"
            page.capture("wizard-review-"+language)
            page.button(page.t("common.action.cancel"), form).send_keys(Keys.ENTER)
            page.wait.until(lambda _:not page.visible(".q-dialog"))
        with page.check("edit counts, review a shelf limit and confirm"):
            code = language.upper()
            form = open_wizard(code, [2,25])
            review_levels(code+"/RM01/SH01", 52, ["room","shelf"])
            button("wizard_edit",form)
            room, shelf = count_fields(form, 2)
            assert int(room.get_attribute("value")) == 2
            page.select_field_text(shelf)
            shelf.send_keys("26")
            button("review", form)
            review_levels(code+"/RM01/SH01", 54, ["room","shelf"])
            assert page.one("[data-wizard-capacity]").text == "208"
            page.capture("wizard-short-"+language)
            button("generate", form)
            panel = page.one("[data-wizard-progress]", scope=form)
            assert wording("wizard_continue") in panel.text
            page.one("[data-wizard-tree]")
            page.wait.until(lambda _:not page.visible(".q-dialog"))
            page.wait.until(lambda _: "RM01" in page.one("[data-space-tree]").text)
            assert not page.visible("[data-wizard-progress]")
            check_site_actions_without_wizard(page, wording)
            button("open_details")
            check_site_actions_without_wizard(page, wording)
            button("back_tree")
    with page.check("create 78,524 spaces, leave the Site and recover progress"):
        form = open_wizard("AW", [4,10,2,20,48])
        button("generate", form)
        page.one("[data-wizard-progress]", scope=form)
        button("wizard_background", form)
        page.wait.until(lambda _:not page.visible(".q-dialog"))
        page.one("[data-wizard-tree]")
        summary = page.one("[data-space-summary]")
        assert not page.button(wording("wizard"),summary).is_enabled()
        page.activate(page.one("[data-space-tree] button", "BL · أمانة الوثائق"))
        page.wait.until(lambda _:not page.visible("[data-wizard-progress]"))
        page.activate(page.one("[data-space-tree] button", "AW · أمانة الوثائق"))
        page.wait.until(lambda _: any("78,524" in el.text and "%" in el.text
                                      for el in page.visible("[data-wizard-progress]")))
        page.capture("wizard-running-ar")
        assert wait_for_hierarchy(page.api, f"/api/v1/physical-spaces/sites/{sites['AW']}/wizard") == 78524
        page.wait.until(lambda _:not page.visible("[data-wizard-progress]"))
        page.wait.until(lambda _: "RM04" in page.one("[data-space-tree]").text)
        assert not page.visible("[data-wizard-tree]")
        check_site_actions_without_wizard(page, wording)


def check_storage_finder(page, role, level, contact, wording):
    from uuid import uuid4
    from selenium.webdriver.common.keys import Keys
    from tools.webui_browser_shell import dismiss_drawer

    base = "/api/v1/physical-spaces"

    def create(path, **kwargs):
        reply = page.api.post(base + path, **kwargs)
        reply.raise_for_status()
        return reply.json()

    shelves = []
    for site_code in ("AW","RS"):
        site = create("/sites", json={
            "creating_role_id":role, "code":site_code, "name":site_code+" Archive",
            "levels":["site","shelf"], "security_level_id":level, "storage_order":1,
            "address":"Archive Road", "telephone":"123", "contact_user_id":contact,"box_usage":"optional"})
        shelves.append(create(f"/nodes/{site['id']}/children", headers={"If-Match":str(site["version"])},
            json={"code":"SH04","name":"Correspondence shelf","storage_order":1,"security_level_id":level,
                  "translations":{"ar":{"name":"رف المراسلات"}}}))
    box = create("/boxes", headers={"Idempotency-Key":str(uuid4())},
                 json={"registering_role_id":role, "external_reference":"OUT-7"})
    space_label = create(f"/labels/space/{shelves[0]['id']}")["payload"]
    box_label = create(f"/labels/box/{box['id']}")["payload"]

    def enter(term):
        control = page.field(wording("finder_title"))
        page.select_field_text(control)
        control.send_keys(term, Keys.ENTER)

    def find_shelves():
        # A language change can restore the previous search before the next submission.
        previous = {pane.id for pane in page.visible("[data-finder-results]")}
        enter("SH04")
        return page.wait.until(lambda _: next((
            pane for pane in page.visible("[data-finder-results]")
            if pane.id not in previous and len(page.visible("[data-finder-row]", pane)) == 2
        ), False))

    page.activate(page.one("button.erms-nav-link",wording("title")))
    for language in ("en","ar"):
        if language != page.language:
            page.language_change(language, on_settings=False)
        with page.check("find repeated shelf codes and scan both label types"):
            results = find_shelves()
            assert all(address in results.text for address in ("AW/SH04","RS/SH04"))
            assert ("رف المراسلات" if language == "ar" else "Correspondence shelf") in results.text
            page.check_dialog_field_layout(page.one("[data-space-finder]"))
            page.capture("storage-finder-"+language, target=page.one("[data-space-workspace]"))
            page.activate(page.visible("[data-finder-row]", results)[1])
            page.one('[data-space-tab="properties"][aria-pressed=true]')
            page.see("RS/SH04")
            page.activate(page.one("[data-space-tab=history]"))
            page.one("[data-space-panel=history][aria-busy=false]")
            page.see("RS/SH04")
            page.click(wording("finder_back"))
            page.one("[data-finder-results]")
            enter(space_label)
            page.one('[data-space-tab="properties"][aria-pressed=true]')
            page.see("AW/SH04")
            page.field(wording("finder_title")).send_keys(box_label, Keys.ENTER)
            dialog = page.one("[data-space-box-details]")
            assert box["code"] in dialog.text and "OUT-7" in dialog.text
            page.button(wording("close"),dialog).send_keys(Keys.ENTER)
            page.wait.until(lambda _:not page.visible("[data-space-box-details]"))
            enter("W1-S-"+uuid4().hex)
            page.see(wording("scan_unavailable"))
            page.click(wording("finder_clear"))
            page.one("[data-box-directory]")
            page.errors()
        with page.check("use the finder in a narrow window"):
            url = page.driver.current_url
            size = page.driver.get_window_size()
            page.driver.get("about:blank")
            page.driver.set_window_size(500, 850)
            try:
                page.driver.get(url)
                page.one("[data-space-finder]")
                if page.visible(".q-drawer__backdrop"):
                    dismiss_drawer(page)
                page.wait.until(lambda _: not page.visible(".q-drawer__backdrop"))
                results = find_shelves()
                page.check_dialog_field_layout(page.one("[data-space-finder]"))
                widths = page.driver.execute_script(
                    "return [arguments[0].scrollWidth, arguments[0].clientWidth]", results)
                assert 0 < widths[1] <= 500 and widths[0] <= widths[1] + 1, widths
                page.errors()
            finally:
                page.driver.get("about:blank")
                page.driver.set_window_size(size["width"], size["height"])
                page.driver.get(url)


def check_space_grid(page, role, level, contact, wording):
    from contextlib import contextmanager
    from uuid import uuid4
    from tools.webui_space_tab_timings import BASE, _create_site
    from tools.webui_browser_shell import record_resize_notifications

    fields = dict(creating_role_id=role, contact_user_id=contact, security_level_id=level,
                  address="Sample", telephone="1234", box_usage="required", box_limit=4)
    with page.check("Build a draft with twenty shelves and forty-eight slots per shelf"):
        _create_site(page.api, fields, "AW", 1, dict(room=4, bay=2, row=2, shelf=20, slot=48))
        levels = dict(building=1, floor=1, room=1, bay=1, row=1, shelf=1, slot=2)
        _create_site(page.api, fields, "KAL", 2, levels)
        site = next(s for s in page.api.get(BASE + "/nodes").raise_for_status().json()["items"] if s["code"] == "KAL")
        sites = f"{BASE}/sites/{site['id']}"
        page.api.post(sites + "/publish", headers={"If-Match": str(site["version"])}).raise_for_status()
        box = page.api.post(sites + "/boxes", headers={"Idempotency-Key": str(uuid4())}).raise_for_status().json()
        slot = page.api.get(BASE + "/find", params={"q": "KAL/BL01/F01/RM01/BY01/RW01/SH01/SL01"}).raise_for_status()
        payload = dict(current_space_id=slot.json()["direct"]["id"], reason="Store the first box")
        path = f"{BASE}/boxes/{box['id']}/placement"
        review = page.api.post(path + "-preview", json=payload).raise_for_status().json()
        page.api.post(path, json=dict(payload, review_token=review["review_token"]),
                      headers={"Idempotency-Key": str(uuid4()), "If-Match": str(box["version"])}).raise_for_status()
        page.activate(page.one("button.erms-nav-link", wording("title")))
        page.one("button[data-space-open-title]")

    def check_picture(symbol):
        page.wait.until(lambda _: page.driver.execute_script("""
            const picture = document.querySelector('[data-space-capacity][aria-busy=false] [data-space-illustration] use');
            if (!picture || !picture.href.baseVal.endsWith('#' + arguments[0])) return false;
            const shape = picture.getBBox();
            const bounds = picture.getBoundingClientRect();
            return shape.width > 0 && shape.height > 0 && bounds.width > 60 && bounds.height > 40;
        """, symbol), f"Missing storage illustration for {symbol}")

    def grid(kind, size):
        selector = f"[data-space-grid] button[data-space-child={kind}]"
        page.wait.until(lambda _: len(page.visible(selector)) == size)
        return page.visible(selector)

    @contextmanager
    def narrow_panel(selector):
        page.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width": 375, "height": 812, "deviceScaleFactor": 1, "mobile": False})
        try:
            panel = page.one(selector)
            page.wait.until(lambda _: page.driver.execute_script("""
                const r = arguments[0].getBoundingClientRect();
                return r.right <= innerWidth + 1 && r.left >= -1;
            """, panel))
            yield panel
        finally:
            page.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
            record_resize_notifications(page)

    for language in ("en", "ar"):
        if page.language != language:
            page.language_change(language, on_settings=False)
            # Wait for the saved selection. The browser rebuilds the tree to show it.
            page.one("[data-space-tree] button[aria-current=true]")
            page.activate(page.one("[data-space-tree] button", "AW · Archive AW"))
        with page.check(language + " space preview, grouped actions and linked title"):
            grid("room", 4)
            check_picture("site")
            assert page.one("[data-space-meter] > span").rect["height"] > 0
            summary = page.one("[data-space-summary]")
            page.capture("compact-site-" + language, target=summary)
            assert page.driver.execute_script("""
                const [a, b, rtl] = arguments;
                const panel = a.getBoundingClientRect(), facts = b.getBoundingClientRect();
                return rtl ? panel.right < facts.left : panel.left > facts.right;
            """, page.one("[data-space-actions]"), page.one("[data-space-capacity]"), language == "ar")
            page.activate(page.one("button[data-space-open-title]"))
            page.one("[data-space-properties]")
            check_picture("site")
            page.capture("compact-properties-" + language, target=page.one("[data-space-capacity]"))
            if page.args.browser in {"chrome", "edge"}:
                with narrow_panel("[data-space-capacity]") as panel:
                    check_picture("site")
                    page.capture("capacity-site-narrow-" + language, target=panel)
            page.click(wording("back_tree"))
            for kind, size in (("room", 4), ("bay", 2), ("row", 2)):
                page.activate(grid(kind, size)[0])
                check_picture(kind + "-empty")
        with page.check(language + " compact shelves, complete slot paging and selection"):
            shelves = grid("shelf", 20)
            assert len({b.rect["y"] for b in shelves}) <= 5
            page.capture("compact-shelves-" + language, target=page.one("[data-space-summary]"))
            page.activate(shelves[0])
            first = grid("slot", 24)
            check_picture("shelf-empty")
            assert "SL01" in first[0].text and "SL24" in first[-1].text
            page.capture("compact-slots-" + language, target=page.one("[data-space-summary]"))
            page.activate(page.one("button[data-space-next]"))
            page.wait.until(lambda _: "SL48" in page.one("[data-space-grid]").text)
            second = grid("slot", 24)
            assert "SL25" in second[0].text and "SL48" in second[-1].text
            page.activate(page.one("button[data-space-open]"))
            page.one("[data-space-properties]")
            page.one("button[data-space-parent]", "Row 1")
            check_picture("shelf-empty")
            page.click(wording("back_tree"))
            page.activate(page.one("button[data-space-child=slot]", "SL48"))
            page.one("[data-space-heading] [dir=ltr]", "AW/RM01/BY01/RW01/SH01/SL48")
            page.one("[data-space-tree] button[aria-current=true]", "SL48 · Slot 48")
            check_picture("slot-empty")
        if page.args.browser in {"chrome", "edge"}:
            with page.check(language + " narrow action panel"):
                with narrow_panel("[data-space-summary]") as summary:
                    page.capture("compact-narrow-" + language, target=summary)
                    page.click(wording("space_actions"), summary)
                    page.one(".q-dialog [data-space-actions]")
                    page.capture("compact-actions-" + language)
                    page.activate(page.one(".q-dialog button", "close"))
                    page.wait.until(lambda _: not page.visible(".q-dialog"))
        with page.check(language + " storage illustrations for all levels with a box in the first slot"):
            page.activate(page.one("[data-space-tree] button", "KAL · Archive KAL"))
            for kind in ("site", *levels):
                if kind != "site":
                    page.activate(grid(kind, levels[kind])[0])
                check_picture(kind)
                panel = page.one("[data-space-capacity]")
                assert page.one("[data-space-measure=occupied]", scope=panel).text == "1"
                panel.screenshot(str(page.args.output / f"capacity-{kind}-{language}.png"))
            page.activate(page.one("button[data-space-open-title]"))
            page.one("[data-space-properties]")
            check_picture("slot")
            page.click(wording("back_tree"))
            page.one("[data-space-tree]")


def seed_search_locations():
    """Create two rooms with similar codes and enough shelves for a second page."""
    import psycopg
    from tools.seed_webui_regression import disposable_url

    seed_spaces()
    with psycopg.connect(disposable_url()) as db:
        db.execute("SELECT set_config('app.event_source','seeding',true)")
        user = db.execute("SELECT id FROM users WHERE email='admin@test.invalid'").fetchone()[0]
        db.execute("SELECT set_config('app.user_id',%s,true)", (str(user),))
        hierarchy = db.execute("""INSERT INTO space_hierarchies(levels)
            VALUES(ARRAY['site','room','shelf']) RETURNING id""").fetchone()[0]
        site = db.execute("""INSERT INTO spaces(hierarchy_id,space_type,code,name,storage_order,security_level_id)
            VALUES(%s,'site','LOOKUP','Search archive',1,1) RETURNING id""", (hierarchy,)).fetchone()[0]
        db.execute("""INSERT INTO space_sites(id,address,telephone,contact_user_id,box_usage)
            VALUES(%s,'Main street','1234',%s,'optional')""", (site, user))
        db.execute("""INSERT INTO space_site_grants(site_id,role_id,permission_code)
            SELECT %s,r.id,p.code FROM roles r CROSS JOIN space_site_permissions p WHERE r.code='ARCHIVE'""", (site,))
        for index in (1,10):
            room = db.execute("""INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
                VALUES(%s,%s,'room',%s,%s,%s,1) RETURNING id""",
                (hierarchy,site,f"RM{index}",f"Room {index}",index)).fetchone()[0]
            db.execute("""INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
                SELECT %s,%s,'shelf','SH'||n,'Shelf '||n,n,1 FROM generate_series(1,7) n""", (hierarchy,room))
        db.execute("""UPDATE space_sites SET publication='published',published_at=now(),published_by=%s
            WHERE id=%s""", (user,site))
        db.execute("SELECT set_config('app.location_change_authorized','authorized',true),set_config('app.change_reason','Search fixture',true)")
        db.execute("""UPDATE aggregations a SET current_space_id=s.id, assigned_space_id=s.id
            FROM spaces s WHERE s.site_id=%s AND space_full_address(s.id)=
            CASE a.aggregation_number WHEN 'PACK-en' THEN 'LOOKUP/RM1/SH1'
                                      WHEN 'PACK-ar' THEN 'LOOKUP/RM10/SH7' END""", (site,))
