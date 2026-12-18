"""Exercise metadata administration, rendering and search through the assembled WebUI."""
from uuid import uuid4

import re
from time import perf_counter


def seed_language():
    from tools.seed_webui_regression import disposable_url
    import psycopg

    with psycopg.connect(disposable_url()) as c:
        c.execute(
            "SELECT set_config('app.event_source','seeding',true), set_config('app.change_reason','Third language for the disposable UI fixture',true)"
        )
        c.execute(
            """INSERT INTO supported_languages(language_tag,english_name,native_name,direction,is_enabled)
            VALUES('fr','French','Français','ltr',true) ON CONFLICT(language_tag) DO NOTHING"""
        )
        c.execute("""INSERT INTO roles(code,name,org_unit_id,profile_id,security_level_id)
            SELECT 'picker-'||n, 'Picker '||lpad(n::text,2,'0'), r.org_unit_id,r.profile_id,r.security_level_id
            FROM (SELECT * FROM roles WHERE org_unit_id IS NOT NULL ORDER BY id LIMIT 1) r
            CROSS JOIN generate_series(1,32) n""")


def check_role_access_removal(page):
    def t(key):
        return page.t("resource_types.ui." + key)

    for language in ("en", "ar"):
        if page.language != language:
            page.settings()
            page.language_change(language)
        for kind in ("aggregation", "record"):
            with page.check(kind + " role access removal, cancellation and remaining grants"):
                root = "/api/v1/" + kind + "-types"
                name = f"Role access {kind} {language}"
                response = page.api.post(root, json={"name": name})
                response.raise_for_status()
                owner = response.json()
                path = f"{root}/{owner['id']}"
                roles = page.api.get(path + "/role-options", params={"scope": "available", "q": "picker-32"}).json()
                role = roles["items"][0]
                def grants(scope):
                    return {r["id"] for r in page.api.get(path + "/role-options", params={
                        "scope": scope, "limit": 100}).json()["items"]}

                page.activate(page.one("button.erms-nav-link", t(kind + "_catalogue")))
                owner_row = page.wait.until(lambda _: next((r for r in page.visible(".erms-page-table tbody tr")
                                                            if name in r.text), None))
                page.click(t("access"), scope=owner_row)
                policy = page.one(".q-dialog__inner > .q-card")
                everyone = page.t("webui.render_principals.label.everyone_8d69f084")
                page.click(t("add"), scope=policy)
                picker = page.wait.until(lambda _: next((card for card in page.visible(".q-dialog__inner > .q-card")
                                                        if card != policy), None))

                def checkbox(name, control):
                    row = page.wait.until(lambda _: next((r for r in page.visible(".erms-page-table tbody tr", picker)
                                                         if name in r.text), None))
                    return page.one("[role=checkbox]", t(control), scope=row)

                page.activate(checkbox(everyone, "select"))
                assert checkbox(everyone, "see").get_attribute("aria-checked") == "true"
                assert checkbox(everyone, "use").get_attribute("aria-checked") == "false"
                page.click(page.t("relationships.ui.next"), scope=picker)
                named = role["name"]
                assert checkbox(named, "use").get_attribute("aria-disabled") == "true"
                for selected_state in (True, False, True):
                    page.activate(checkbox(named, "select"))
                    see = checkbox(named, "see")
                    assert see.get_attribute("aria-checked") == str(selected_state).lower()
                    assert see.get_attribute("aria-disabled") == "true"
                    if selected_state:
                        use = checkbox(named, "use")
                        assert use.get_attribute("aria-checked") == "false"
                        page.activate(use)
                page.click(page.t("relationships.ui.previous"), scope=picker)
                assert checkbox(everyone, "select").get_attribute("aria-checked") == "true"
                assert checkbox(everyone, "use").get_attribute("aria-checked") == "false"
                if kind == "record":
                    page.capture("add-roles-" + language)
                page.click(t("add") + " (2)", scope=picker)
                page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1)
                for role_label, identity in [(role["name"], role["id"]), (everyone, "everyone")]:
                    original = grants("granted")
                    row = page.wait.until(lambda _: next((r for r in page.visible(".erms-page-table tbody tr", policy)
                                                         if role_label in r.text), None))
                    page.click(t("edit"), scope=row)
                    editor = page.wait.until(lambda _: next((card for card in page.visible(".q-dialog__inner > .q-card")
                                                            if card != policy and role_label in card.text), None))
                    see = page.one("[role=checkbox]", t("see"), scope=editor)
                    assert see.get_attribute("aria-checked") == "true"
                    assert see.get_attribute("aria-disabled") == "true"
                    page.activate(page.one("[role=checkbox]", t("use"), scope=editor))
                    page.click(t("save"), scope=editor)
                    page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1)
                    saved = page.api.get(path + "/role-options", params={"scope": "granted"}).json()["items"]
                    edited = next(grant for grant in saved if grant["id"] == identity)
                    assert edited["can_see"] and edited["can_use"] == (identity == "everyone")
                    for confirm in (False, True):
                        row = page.wait.until(lambda _: next((r for r in page.visible(".erms-page-table tbody tr", policy)
                                                             if role_label in r.text), None))
                        page.click(t("remove_access"), scope=row)
                        prompt = page.wait.until(lambda _: next((card for card in page.visible(".q-dialog__inner > .q-card")
                                                                if card != policy and role_label in card.text and name in card.text), None))
                        if kind == "record" and identity == role["id"] and not confirm:
                            page.capture("remove-role-access-" + language)
                        page.click(t("remove_access") if confirm else t("cancel"), scope=prompt)
                        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1)
                        if confirm:
                            page.wait.until(lambda _: role_label not in policy.text)
                        assert grants("granted") == (original - {identity} if confirm else original)
                    assert identity in grants("available")
                page.click(t("close"), scope=policy)
                page.wait.until(lambda _: not page.visible(".q-dialog__inner > .q-card"))


def check_creation_buttons(page):
    for language in ("en", "ar"):
        if language != page.language:
            page.settings()
            page.language_change(language)
        with page.check("Add has four rounded corners when there are no usable types"):
            for kind in ("record", "aggregation"):
                before = len(page.events())
                page.drawer(kind + "s")
                page.one(".erms-page-title-row", page.t("navigation.item." + kind + "s"))
                path = "/api/v1/" + kind + "-types/options"
                page.wait.until(lambda _: any(e["path"] == path and e["status"] == 200
                                              for e in page.events()[before:]))
                button = page.button(page.t("webui.index.button.add_5cee7302"), page.one(".erms-content"))
                corners = page.driver.execute_script("""
                    const style = getComputedStyle(arguments[0]);
                    return [style.borderTopLeftRadius, style.borderTopRightRadius,
                            style.borderBottomLeftRadius, style.borderBottomRightRadius].map(parseFloat);
                """, button)
                assert min(corners) > 0 and len(set(corners)) == 1, corners
                assert not page.visible(".erms-content button[aria-haspopup=menu]")
                if kind == "record":
                    page.capture("add-without-types-" + language)

    for kind in ("aggregation", "record"):
        owner = page.api.post("/api/v1/" + kind + "-types", json={
            "name": "Employee file", "translations": {"ar": {"name": "ملف الموظف"}},
        })
        owner.raise_for_status()
        definition = owner.json()
        page.api.post("/api/v1/code-generators", json={
            "name": kind + " title", "kind": kind, "primary_field": "title", "type_id": definition["id"],
            "pattern": "TEST/{SERIAL}", "max_code_length": 50,
        }).raise_for_status()
        page.api.post(f"/api/v1/{kind}-types/{definition['id']}/fields", json={
            "name": "Date joined", "translations": {"ar": {"name": "تاريخ الانضمام"}},
            "data_type": "date", "display_order": 1,
        }, headers={"If-Match": str(definition["version"])}).raise_for_status()

    for lang, owner_label in (("en", "Employee file"), ("ar", "ملف الموظف")):
        if lang != page.language:
            page.settings()
            page.language_change(lang)
        for kind in ("aggregation", "record"):
            with page.check(kind + " Add opens an untyped editor and its type menu opens a typed editor"):
                check_split_button(page, kind, lang, owner_label)


def check_date_field_layout(page, dialog, lang):
    fields = page.visible('input[type=date], input[type=datetime-local]', scope=dialog)
    assert fields, "The creation dialog must contain editable dates"
    for field in fields:
        label_inset = page.driver.execute_script("""
            const input = arguments[0], box = input.getBoundingClientRect();
            const label = input.closest('.q-field').querySelector('.q-field__label').getBoundingClientRect();
            return arguments[1] === 'ar' ? box.right - label.right : label.left - box.left;
        """, field, lang)
        assert abs(label_inset) < 3, (lang, label_inset)
        if page.args.browser in {"chrome", "edge"}:
            # Measure the real icon and text inside Chromium's native date editor.
            cdp = page.driver.execute_cdp_cmd
            document = cdp("DOM.getDocument", {})["root"]
            node = cdp("DOM.querySelector", {"nodeId": document["nodeId"], "selector": "#" + field.get_attribute("id")})
            native = cdp("DOM.describeNode", {**node, "depth": -1, "pierce": True})["node"]["shadowRoots"][0]
            bounds = {}
            pending = [native]
            while pending:
                child = pending.pop()
                pending.extend(child.get("children", []))
                attrs = child.get("attributes", [])
                pseudo = dict(zip(attrs[::2], attrs[1::2])).get("pseudo")
                if pseudo in {"-webkit-calendar-picker-indicator", "-webkit-datetime-edit-fields-wrapper"}:
                    box = cdp("DOM.getBoxModel", {"backendNodeId": child["backendNodeId"]})["model"]["border"]
                    bounds[pseudo] = (min(box[::2]), max(box[::2]))
            icon, segments = bounds["-webkit-calendar-picker-indicator"], bounds["-webkit-datetime-edit-fields-wrapper"]
            assert (icon[1] <= segments[0] if lang == "ar" else segments[1] <= icon[0]), (lang, bounds)


def check_aggregation_storage_visibility(page, dialog):
    medium_label = page.t("webui.field_input.text.label_29445dc3").format(label=page.t("entity_metadata.field.medium"))
    def choose(field_label, option):
        label = page.one(".q-field__label", field_label, scope=dialog)
        page.activate(page.driver.execute_script("return arguments[0].closest('.q-field__control')", label))
        page.activate(page.one(".q-menu .q-item", option))

    choose(medium_label, page.t("webui.field_input.select.physical_c583106a"))
    section = page.one("[data-aggregation-storage]", scope=dialog)
    header = page.one("[aria-expanded=false]", scope=section)
    assert page.t("spaces.ui.physical_storage") in header.text
    assert not page.visible("[data-location-picker]", scope=dialog)
    page.capture("physical-storage-collapsed-" + page.language, target=section)
    page.activate(header)
    fields = [page.one(".q-field__label", page.t(key), scope=dialog) for key in (
        "entity_metadata.field.current_location", "entity_metadata.field.assigned_location",
        "spaces.ui.move_reason",
    )]
    pickers = page.visible("[data-location-picker]", scope=dialog)
    assert len(pickers) == 2
    assert page.t("spaces.ui.creation_inherit_locations") not in section.text
    assert page.t("spaces.ui.same_current_location") not in section.text
    page.activate(page.one('[data-location-picker="current-space"]', scope=section))
    picker = page.one("[data-location-search]")
    assert page.t("spaces.ui.same_current_location") not in picker.text
    page.activate(page.one(".q-expansion-item__container > .q-item", page.t("spaces.ui.other_locations"), scope=picker))
    page.click(page.t("spaces.ui.mark_missing"), scope=picker)
    page.wait.until(lambda _: page.one("[data-use-location]", scope=picker).is_enabled())
    page.click(page.t("spaces.ui.loc_use"), scope=picker)
    page.wait.until(lambda _: not page.visible("[data-location-search]"))
    page.activate(header)
    page.wait.until(lambda _: not fields[0].is_displayed())
    page.activate(header)
    page.wait.until(lambda _: fields[0].is_displayed())
    choose(medium_label, page.t("webui.field_input.select.digital_a8c0d87b"))
    page.wait.until(lambda _: not section.is_displayed())
    choose(medium_label, page.t("webui.field_input.select.mixed_3c647345"))
    page.wait.until(lambda _: all(element.is_displayed() for element in fields + pickers))
    assert page.t("spaces.ui.missing") in fields[0].find_element("xpath", "ancestor::label").text
    page.capture("physical-storage-expanded-" + page.language, target=section)


def check_split_button(page, kind, lang, owner_label):
    from selenium.webdriver.common.action_chains import ActionChains

    def t(key):
        return page.t("resource_types.ui." + key)

    def dialog():
        return page.one(".q-dialog__inner > .q-card")

    page.drawer(kind + "s")
    # Both collection entry points use the same editor for shortcuts.
    page.one(".erms-page-title-row", page.t("navigation.item." + kind + "s"))
    cancel = page.t("webui.open_record_draft_editor.button.cancel_draft_84ea17b5"
                    if kind == "record" else "webui.open_editor.button.cancel_c07bff03")
    page.click(page.t("webui.index.button.add_5cee7302"), scope=page.one(".erms-content"))
    default_form = dialog()
    type_section = page.one(".type-metadata-section", scope=default_form)
    assert page.button(t("type") + " · " + t("unset"), scope=type_section).is_enabled()
    if kind == "record":
        role_label = page.t("webui.open_record_draft_editor.select.create_for_857b2d59")
        empty_role = page.one(".q-field--disabled .q-field__label", role_label, scope=default_form)
        assert empty_role.is_displayed()
    else:
        check_aggregation_storage_visibility(page, default_form)
    page.check_dialog_field_layout(default_form)
    suggest = page.button(page.t("webui.number_conflict.suggest"), scope=default_form)
    geometry = page.driver.execute_script("""
        const button = arguments[0], field = button.closest('.q-field');
        const row = field.querySelector('.q-field__control');
        const input = field.querySelector('input').getBoundingClientRect();
        const action = button.getBoundingClientRect();
        return {direction: getComputedStyle(row).direction, flow: getComputedStyle(row).flexDirection,
                inputLeft: input.left, inputRight: input.right,
                actionLeft: action.left, actionRight: action.right};
    """, suggest)
    if lang == "ar":
        assert geometry["actionRight"] <= geometry["inputLeft"] + 1, geometry
    else:
        assert geometry["inputRight"] <= geometry["actionLeft"] + 1, geometry
    page.click(cancel, scope=default_form)
    page.wait.until(lambda _: not page.visible(".q-dialog__inner > .q-card"))
    arrow = page.one('button[aria-haspopup=menu][aria-label="' + t(kind + "_catalogue") + '"]',
                     scope=page.one(".erms-content"))
    primary_x, arrow_x = page.driver.execute_script("""
        const arrow=arguments[0], primary=arrow.closest('.q-btn-group').querySelector('button');
        return [primary.getBoundingClientRect().x, arrow.getBoundingClientRect().x];
    """, arrow)
    assert (primary_x < arrow_x) == (lang == "en")
    # Quasar's default group styles round physical corners. In RTL
    # this can round the seam while leaving both outside edges square.
    corners = page.driver.execute_script("""
        const buttons = [...arguments[0].closest('.q-btn-group').querySelectorAll('button')];
        return buttons.map(button => {
            const css = getComputedStyle(button);
            return [css.borderStartStartRadius, css.borderStartEndRadius].map(parseFloat);
        });
    """, arrow)
    assert corners[0][0] > 0 and corners[0][1] == 0, corners
    assert corners[1][0] == 0 and corners[1][1] > 0, corners
    ActionChains(page.driver).move_to_element(arrow).perform()
    page.one(".q-tooltip", t(kind + "_catalogue"))
    page.activate(arrow)
    item = page.one(".q-menu .q-item", owner_label)
    edge = "right" if lang == "en" else "left"

    def menu_aligned(_):
        return page.driver.execute_script("""
            const [trigger, item, edge] = arguments;
            const button = trigger.getBoundingClientRect();
            const menu = item.closest('.q-menu').getBoundingClientRect();
            const width = document.documentElement.clientWidth;
            return Math.abs(menu[edge] - button[edge]) < 2
                && Math.abs(menu.top - button.bottom) < 2
                && menu.left >= 0 && menu.right <= width;
        """, arrow, item, edge) and not page.visible(".q-tooltip")

    page.wait.until(menu_aligned, "The type list must open inward below Add with its choices unobstructed")
    if kind == "aggregation":
        page.capture("add-type-menu-" + lang)
    page.activate(item)
    create_dialog = dialog()
    create_section = page.one(".type-metadata-section", scope=create_dialog)
    page.wait.until(lambda _: owner_label in create_section.text)
    if page.args.scope == "creation-buttons":
        page.one("input[type=date]", scope=create_section)
        if kind == "record":
            # Generator hints require an authorized destination for record creation.
            from selenium.webdriver.common.keys import Keys
            parent = page.field(page.t("webui.field_input.text.label_29445dc3").format(
                label=page.t("entity_metadata.field.aggregation")))
            page.activate(parent)
            parent.send_keys("TEST-AGG")
            option = page.wait.until(lambda _: next((item for item in page.visible(".q-menu [role=option]")
                                                    if "TEST-AGG" in item.text), None))
            leading = option.find_element("css selector", ".q-item__section--side")
            value = option.find_element("css selector", ".q-item__section--main")
            assert (leading.rect["x"] < value.rect["x"]) == (lang == "en")
            started = len(page.events())
            parent.send_keys(Keys.ARROW_DOWN, Keys.ENTER)
            request = page.wait.until(lambda _: next((e for e in page.events()[started:]
                if e["path"] == "/api/v1/creation-role-options" and "parent_aggregation_id=" in e["query"]
                and e["status"] == 200), None))
            expected = page.api.get(request["path"] + "?" + request["query"])
            expected.raise_for_status()
            roles = expected.json()
            assert roles, "The fixture parent must have an eligible creator role"
            role_field = page.one(".q-field__label", role_label, scope=create_dialog).find_element(
                "xpath", "ancestor::label[1]")
            if len(roles) == 1:
                page.wait.until(lambda _: roles[0]["label"] in role_field.text
                                and "q-field--readonly" in role_field.get_attribute("class"))
            else:
                page.activate(role_field)
                page.wait.until(lambda _: {item.text for item in page.visible(".q-menu [role=option]")}
                                == {role["label"] for role in roles})
                page.driver.switch_to.active_element.send_keys(Keys.ESCAPE)
        bolt = page.one(".q-field__label button[aria-expanded]", scope=create_dialog)
        title_field = bolt.find_element("xpath", "ancestor::label[1]")
        title_field.find_element("css selector", "input,textarea").send_keys("123")
        page.check_dialog_field_layout(create_dialog)
        page.capture(kind + "-title-" + lang, target=title_field)
        if page.args.browser in {"chrome", "edge"}:
            from tools.webui_browser_shell import record_resize_notifications
            cdp = page.driver.execute_cdp_cmd
            cdp("Emulation.setDeviceMetricsOverride", {
                "width": 375, "height": 812, "deviceScaleFactor": 1, "mobile": False,
            })
            try:
                page.wait.until(lambda _: page.driver.execute_script("return innerWidth") == 375)
                page.check_dialog_field_layout(create_dialog)
                check_date_field_layout(page, create_dialog, lang)
                page.capture(kind + "-title-narrow-" + lang, target=title_field)
            finally:
                cdp("Emulation.clearDeviceMetricsOverride", {})
            record_resize_notifications(page)
    page.check_dialog_field_layout(create_dialog)
    check_date_field_layout(page, create_dialog, lang)
    page.click(cancel, scope=create_dialog)
    page.wait.until(lambda _: not page.visible(".q-dialog__inner > .q-card"))


def check_types(page):
    from selenium.webdriver.common.keys import Keys

    def t(key):
        if key in {"earlier", "later"}:
            message = {"earlier": "webui.render_component_cards.tooltip.move_earlier_0de89c72",
                       "later": "webui.render_component_cards.tooltip.move_later_71077211"}
            return page.t(message[key])
        return page.t("resource_types.ui." + key)

    def dialog():
        return page.wait.until(
            lambda _: (page.visible(".q-dialog__inner > .q-card") or [False])[-1]
        )

    def row(label, container=None):
        return page.wait.until(
            lambda _: next(
                (
                    r
                    for r in page.visible(".erms-page-table tbody tr", container)
                    if label in r.text
                ),
                False,
            )
        )

    def action(key, scope):
        page.click(t(key), scope=scope)

    def row_action(key, name, container=None):
        # Vue can replace a visible row as its page finishes rendering. Resolve
        # the row and its button together on each WebDriver poll.
        def click_current(_):
            for item in page.visible(".erms-page-table tbody tr", container):
                if name in item.text:
                    for button in page.visible("button", item):
                        if button.get_attribute("aria-label") == t(key) and button.is_enabled():
                            page.activate(button)
                            return True
            return False

        page.wait.until(click_current, f"Missing {key} action on {name}")

    def enter(kind):
        old_tables = {table.id for table in page.visible(".erms-page-table")}
        page.activate(page.one("button.erms-nav-link", t(kind + "_catalogue")))
        page.wait.until(lambda _: any(table.id not in old_tables for table in page.visible(".erms-page-table")))

    def choose(label):
        page.activate(page.one("[role=option]", label))

    def type_data(kind):
        root = "/api/v1/" + kind + "-types"

        def post(path, body, code=201):
            headers = (
                {
                    "If-Match": str(
                        page.api.get(root + "/" + str(owner["id"])).json()["version"]
                    )
                }
                if path != root
                else {}
            )
            response = page.api.post(path, json=body, headers=headers)
            assert response.status_code == code, response.text
            return response.json()

        owner = post(
            root, {"name": "Permit", "translations": {"ar": {"name": "تصريح"}}}
        )
        fields = root + f"/{owner['id']}/fields"
        f = post(
            fields,
            {
                "name": "Grade",
                "data_type": "single_choice",
                "display_order": 0,
                "translations": {"ar": {"name": "درجة"}},
            },
        )
        choice = post(
            fields + f"/{f['id']}/choices",
            {
                "name": "Standard",
                "display_order": 1,
                "translations": {"ar": {"name": "عادي"}},
            },
        )
        post(
            fields,
            {
                "name": "Note",
                "data_type": "text",
                "display_order": 2,
                "max_length": 700,
                "default": "literal",
                "required": True,
            },
        )
        return owner, f, choice

    fixtures = {kind: type_data(kind) for kind in ("aggregation", "record")}
    root = page.api.post(
        "/api/v1/aggregations/search",
        json={
            "where": {
                "field": "aggregation_number",
                "operator": "eq",
                "value": "TEST-AGG",
            },
            "limit": 1,
        },
    ).json()["items"][0]
    agg_owner, agg_field, agg_choice = fixtures["aggregation"]
    current = page.api.get(f"/api/v1/aggregations/{root['id']}").json()
    page.api.patch(
        f"/api/v1/aggregations/{root['id']}",
        headers={"If-Match": str(current["version"])},
        json={
            "type_id": agg_owner["id"],
            "field_values": {str(agg_field["id"]): agg_choice["id"]},
        },
    ).raise_for_status()
    records = page.api.post(
        "/api/v1/records", headers={'Idempotency-Key': str(uuid4()), 'X-Event-Source': 'seeding'},
        json={
            "aggregation_id": root["id"],
            "record_number": "TYPED-001",
            "title": "Permit document",
            "medium": "physical",
            "date_originated": "2026-01-01T00:00:00Z",
            "type_id": fixtures["record"][0]["id"],
            "field_values": {
                str(fixtures["record"][1]["id"]): fixtures["record"][2]["id"]
            },
        },
    )
    records.raise_for_status()
    for kind, (owner, _, _) in fixtures.items():
        url = f"/api/v1/{kind}-types/{owner['id']}"
        note = next(row for row in page.api.get(url + "/fields").json() if row["name"] == "Note")
        page.api.put(f"{url}/fields/{note['id']}", headers={"If-Match": str(page.api.get(url).json()["version"])},
                     json={"name":"Note","data_type":"text","max_length":700,"required":True,
                           "unique_values":True}).raise_for_status()
        parent_key = "aggregation_id" if kind == "record" else "parent_aggregation_id"
        page.api.post(f"/api/v1/{kind}s",headers={"Idempotency-Key":str(uuid4())},
                      json={parent_key:root["id"],kind+"_number":"UF-HELD","title":"Occupied reference",
                            "type_id":owner["id"],"field_values":{str(note["id"]):"already held"}}).raise_for_status()
    owner, field, choice = fixtures["record"]
    sort_key = f"type.{owner['id']}.field.{field['id']}"
    saved = page.api.post(
        "/api/v1/saved-searches",
        json={
            "name": "Typed permit lookup",
            "audience_mode": "private",
            "definition": {
                "schema_version": 1,
                "resource_type": "record",
                "max_results": 1000,
                "request": {
                    "where": {
                        "and": [
                            {
                                "field": "title",
                                "operator": "contains_ci",
                                "value": "Permit",
                            },
                            {
                                "field": sort_key,
                                "operator": "eq",
                                "value": choice["id"],
                            },
                        ]
                    },
                    "sort": [{"field": sort_key, "direction": "desc"}],
                    "limit": 25,
                    "offset": 0,
                },
            },
        },
    )
    saved.raise_for_status()

    def check_field_editor(lang, fields):
        def check_flags(name, required, unique):
            def displayed_flags(_):
                field_row = row(name, fields)
                headers = fields.find_elements("css selector", ".erms-page-table thead th")
                cells = field_row.find_elements("css selector", "td")
                return {header.text: cell.text for header, cell in zip(headers, cells, strict=True)}

            by_label = page.wait.until(displayed_flags)
            assert by_label[t("required")] == t("yes" if required else "no")
            assert by_label[t("unique")] == t("yes" if unique else "no")

        check_flags("Note", True, True)
        action("add", fields)
        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
        field_name = "Keyboard limit " + lang
        page.fill(t("name"), field_name)
        page.check_dialog_field_layout(dialog())
        code_label = page.t("entity_metadata.field.code")
        page.fill(code_label, "browser / code")
        order = page.field(t("order"))
        assert [order.get_attribute(key) for key in ("type", "min", "max", "value")] == ["number", "1", "3", "3"]
        page.activate(order)
        order.send_keys(Keys.BACKSPACE, "0-.e4")
        assert order.get_property("value") == ""
        action("save", dialog())
        page.see(t("invalid"))
        page.activate(order)
        order.send_keys("2", "9")
        assert order.get_property("value") == "2"
        order.send_keys(Keys.ARROW_UP, Keys.ARROW_UP)
        assert order.get_property("value") == "3"
        maximum = page.field(t("maximum"))
        assert maximum.get_attribute("type") == "number"
        assert maximum.get_attribute("step") == "1"
        assert maximum.get_attribute("value") == "255"
        page.fill(t("default"), "abc")
        page.activate(maximum)
        maximum.send_keys("1024")
        page.wait.until(lambda _: maximum.get_attribute("value") == "1024",
                        "Typing directly should replace the initial suggestion")
        page.select_field_text(maximum)
        maximum.send_keys(Keys.BACKSPACE)
        action("save", dialog())
        page.see(t("invalid"))
        page.activate(maximum)
        maximum.send_keys("abcd")
        assert maximum.get_attribute("value") == ""
        maximum.send_keys("11--")
        assert maximum.get_property("value") == "11", "Hyphens must leave the entered digits intact"
        maximum.send_keys("+.eE")
        assert maximum.get_property("value") == "11"
        assert not page.driver.execute_script("return arguments[0].validity.badInput", maximum)
        # Check the complete transferred string without touching the user's clipboard.
        for event in ("paste", "drop"):
            for text, allowed in (("1e3", False), ("2048", True)):
                assert page.driver.execute_script("""
                    const [field, name, text] = arguments;
                    const transfer = new DataTransfer();
                    transfer.setData('text/plain', text);
                    const init = {bubbles: true, cancelable: true};
                    const event = name === 'paste'
                        ? new ClipboardEvent(name, {...init, clipboardData: transfer})
                        : new DragEvent(name, {...init, dataTransfer: transfer});
                    return field.dispatchEvent(event);
                """, maximum, event, text) == allowed
        page.select_field_text(maximum)
        maximum.send_keys("2147483647")
        assert maximum.get_property("value") == "2147483647"
        maximum.send_keys("0", Keys.ARROW_UP)
        assert maximum.get_property("value") == "2147483647"
        # Replacing the last digit must validate the resulting number.
        maximum.send_keys(Keys.END, Keys.SHIFT, Keys.ARROW_LEFT, Keys.NULL, "6")
        assert maximum.get_property("value") == "2147483646"
        maximum.send_keys(Keys.END, Keys.SHIFT, Keys.ARROW_LEFT, Keys.NULL, "8")
        assert maximum.get_property("value") == "2147483646"
        # Insert a complete string in one browser edit, as with paste.
        for digits, expected in (("2147483648", "2147483646"), ("2147483647", "2147483647")):
            page.select_field_text(maximum)
            page.driver.execute_script("document.execCommand('insertText', false, arguments[0])", digits)
            assert maximum.get_property("value") == expected
        page.select_field_text(maximum)
        maximum.send_keys(Keys.BACKSPACE, "0")
        assert maximum.get_property("value") == ""
        page.select_field_text(maximum)
        maximum.send_keys("1024")
        maximum.send_keys(Keys.ARROW_UP)
        page.wait.until(lambda _: maximum.get_attribute("value") == "1025")
        maximum.send_keys(Keys.ARROW_DOWN)
        page.wait.until(lambda _: maximum.get_attribute("value") == "1024")
        page.wait.until(lambda _: page.field(t("default")).tag_name == "textarea")
        assert page.field(t("default")).get_attribute("value") == "abc"
        action("save", dialog())
        def wait_position(position):
            page.wait.until(lambda _: row(field_name, fields).find_elements("css selector", "td")[1].text == str(position))

        wait_position(3)
        check_flags(field_name, False, False)
        assert "BROWSER_CODE" in row(field_name, fields).text
        assert page.driver.execute_script("""
            const table = arguments[0].querySelector('.q-table__middle');
            return table.scrollWidth <= table.clientWidth + 1;
        """, fields), "Field codes and actions should fit together at desktop width"
        page.capture("type-field-codes-" + lang)
        row_action("earlier", field_name, fields)
        wait_position(2)
        row_action("later", field_name, fields)
        wait_position(3)
        # Show just the test field. Its editor still has all three positions.
        search = fields.find_element("css selector", "input[type=text]")
        search.send_keys(field_name, Keys.ENTER)
        page.wait.until(lambda _: len(page.visible(".erms-page-table tbody tr", fields)) == 1)
        row_action("edit", field_name, fields)
        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
        order = page.field(t("order"))
        assert order.get_attribute("max") == "3"
        page.select_field_text(order)
        page.driver.execute_script("document.execCommand('insertText', false, '4')")
        assert order.get_property("value") == "3"
        assert page.field(t("maximum")).get_attribute("value") == "1024"
        assert page.field(code_label).get_property("value") == "BROWSER_CODE"
        page.fill(code_label, "grade")
        action("save", dialog())
        page.see(t("code_taken"))
        page.fill(code_label, "edited - code")
        assert page.field(t("default")).get_attribute("value") == "abc"
        page.fill(t("order"), "1")
        page.fill(t("maximum"), "255")
        page.wait.until(lambda _: page.field(t("default")).tag_name == "input")
        assert page.field(t("default")).get_attribute("value") == "abc"
        action("save", dialog())
        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1)
        wait_position(1)
        assert "EDITED_CODE" in row(field_name, fields).text
        row_action("edit", field_name, fields)
        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
        unique = page.one("[role=checkbox]", t("unique"), scope=dialog())
        page.activate(unique)
        action("save", dialog())
        page.see(t("unique_default"))
        page.fill(t("default"), "")
        action("save", dialog())
        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1)
        check_flags(field_name, False, True)
        row_action("edit", field_name, fields)
        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
        assert page.one("[role=checkbox]", t("unique"), scope=dialog()).get_attribute("aria-checked") == "true"
        action("cancel", dialog())
        row_action("delete", field_name, fields)
        page.see(t("delete_confirm"))
        action("delete", dialog())
        page.wait.until(lambda _: field_name not in fields.text)
        page.select_field_text(search)
        search.send_keys(Keys.BACKSPACE, Keys.ENTER)
        page.wait.until(lambda _: len(page.visible(".erms-page-table tbody tr", fields)) == 2)

    def check_typed_defaults(fields):
        action("add", fields)
        page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
        page.fill(t("name"), "Input regression")
        def open_select(key):
            control = page.wait.until(lambda _: next((item for item in page.visible(".q-select", dialog())
                if item.find_element("css selector", ".q-field__label").text == t(key)), False))
            page.activate(control)

        def select_type(dtype):
            open_select("data_type")
            choose(t(dtype))

        page.fill(t("maximum"), "2")
        value = page.field(t("default"))
        value.send_keys("abx")
        assert value.get_property("value") == "ab"
        for dtype, valid, appended, invalid in (
            ("integer", "-9223372036854775808", "1", "-"),
            ("decimal", "-1.234567890123456789e-2", "x", "1e-"),
        ):
            select_type(dtype)
            value = page.field(t("default"))
            page.wait.until(lambda _: value.get_attribute("inputmode") == ("numeric" if dtype == "integer" else "decimal"))
            value.send_keys(valid)
            value.send_keys(appended)
            assert value.get_property("value") == valid
            page.select_field_text(value)
            value.send_keys(invalid)
            action("save", dialog())
            page.see(t("invalid"))
        for dtype, native_type, valid, invalid in (
            ("date", "date", "2028-02-29", "2027-02-29"),
            ("datetime", "datetime-local", "2028-02-29T13:14", "2028-02-29T25:14"),
        ):
            select_type(dtype)
            value = page.field(t("default"))
            assert value.get_attribute("type") == native_type
            for typed, expected in ((invalid, ""), (valid, valid)):
                assert page.driver.execute_script("arguments[0].value=arguments[1]; return arguments[0].value",
                                                  value, typed) == expected
        select_type("boolean")
        open_select("default")
        choose(t("no"))
        select_type("single_choice")
        page.see(t("default_choice"))
        action("cancel", dialog())

    def table_style():
        header = page.one(".erms-page-table thead tr")
        return page.driver.execute_script(
            """
            const cell=arguments[0].querySelector('th'), style=getComputedStyle(cell);
            return [style.backgroundColor,style.fontFamily,style.paddingInlineStart];
        """,
            header,
        )

    for lang in ("en", "ar"):
        if lang == "ar":
            page.settings()
            page.language_change("ar")
        owner_label = "Permit" if lang == "en" else "تصريح"
        field_label = "Grade" if lang == "en" else "درجة"
        choice_label = "Standard" if lang == "en" else "عادي"
        page.activate(
            page.one("button.erms-nav-link", page.t("relationships.ui.catalogue"))
        )
        reference_style = table_style()
        for kind in ("aggregation", "record"):
            with page.check(
                kind
                + " type administration, field choices, role directory and repeat navigation"
            ):
                start = perf_counter()
                before = len(page.events())
                enter(kind)
                row(owner_label)
                assert table_style() == reference_style
                paths = [
                    e
                    for e in page.events()[before:]
                    if e["path"].startswith("/api/v1/" + kind + "-types")
                ]
                assert len(paths) == 1
                page.report.setdefault("type_ui_navigation", []).append(
                    dict(
                        kind=kind,
                        language=lang,
                        seconds=perf_counter() - start,
                        requests=len(paths),
                    )
                )
                row_action("fields", owner_label)
                fields = dialog()
                check_field_editor(lang, fields)
                check_typed_defaults(fields)
                row_action("choices", field_label, fields)
                page.wait.until(
                    lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2
                )
                choices = dialog()
                row(choice_label, choices)
                if kind == "record" and lang == "en":
                    action("add", choices)
                    page.wait.until(
                        lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 3
                    )
                    page.fill(t("name"), "Expedited")
                    order = page.field(t("order"))
                    page.select_field_text(order)
                    order.send_keys(Keys.BACKSPACE, "x.e")
                    assert order.get_property("value") == ""
                    order.send_keys("-2147483648", "0")
                    assert order.get_property("value") == "-2147483648"
                    page.fill(t("order"), "2")
                    order.send_keys(Keys.END, "--")
                    assert order.get_property("value") == "2"

                    action("save", dialog())
                    row("Expedited", choices)
                    row_action("edit", "Expedited", choices)
                    page.wait.until(
                        lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 3
                    )
                    page.fill(t("name"), "Urgent")
                    action("save", dialog())
                    row_action("delete", "Urgent", choices)
                    page.see(t("delete_confirm"))
                    action("delete", dialog())
                    page.wait.until(lambda _: "Urgent" not in choices.text)
                page.capture("types-" + kind + "-choices-" + lang)
                if kind == "record":
                    original_size = page.driver.get_window_size()
                    try:
                        page.driver.set_window_size(470, 850)
                        page.wait.until(
                            lambda _: page.driver.execute_script(
                                "const r=arguments[0].getBoundingClientRect(); return r.left>=0 && r.right<=innerWidth+1;",
                                choices,
                            )
                        )
                        search = next(
                            f
                            for f in page.visible(".q-field", choices)
                            if t("search") in f.text
                        ).find_element("css selector", "input")
                        search.click()
                        search.send_keys("\ue004")
                        assert page.driver.execute_script(
                            "return arguments[0].contains(document.activeElement)",
                            choices,
                        )
                        page.capture("types-record-choices-narrow-" + lang)
                    finally:
                        page.driver.set_window_size(
                            original_size["width"], original_size["height"]
                        )
                action("close", choices)
                page.wait.until(
                    lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1
                )
                action("close", fields)
                page.wait.until(
                    lambda _: not page.visible(".q-dialog__inner > .q-card")
                )
                row_action("access", owner_label)
                page.see(t("policy_help"))
                policy = dialog()
                action("add", policy)
                page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
                picker = dialog()
                everyone = page.t("webui.render_principals.label.everyone_8d69f084")
                # Select another role on a later page, then find both selections by search.
                named = "Picker 32" if lang == "en" else "Picker 31"
                def box(name, permission):
                    return page.one("[role=checkbox]", t(permission), scope=row(name, picker))

                def toggle_box(name, permission):
                    # Page loads can replace a row between locating and clicking it.
                    def click_current(_):
                        page.activate(box(name, permission))
                        return True
                    page.wait.until(click_current)

                def filter_roles(panel, term, name):
                    query = panel.find_element("css selector", "input[type=text]")
                    page.select_field_text(query)
                    query.send_keys(term, Keys.ENTER)
                    def one_matching_row(_):
                        rows = page.visible(".erms-page-table tbody tr", panel)
                        return len(rows) == 1 and name in rows[0].text
                    page.wait.until(one_matching_row)

                assert not page.button(t("add") + " (0)", picker).is_enabled()
                toggle_box(everyone, "select")
                page.click(page.t("relationships.ui.next"), scope=picker)
                toggle_box(named, "select")
                toggle_box(named, "use")
                page.wait.until(lambda _: box(named, "see").get_attribute("aria-checked") == "true")
                filter_roles(picker, everyone, everyone)
                assert box(everyone, "see").get_attribute("aria-checked") == "true"
                assert box(everyone, "use").get_attribute("aria-checked") == "false"
                # Mixed-case interior of the role code (the display name has a space).
                code_fragment = "KeR-" + named.split()[-1]
                filter_roles(picker, code_fragment, named)
                toggle_box(named, "use")
                assert box(named, "see").get_attribute("aria-checked") == "true"
                toggle_box(named, "select")
                page.button(t("add") + " (1)", picker)
                toggle_box(named, "select")
                toggle_box(named, "use")
                page.capture("types-" + kind + "-role-picker-" + lang)
                page.click(t("add") + " (2)", scope=picker)
                page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1)
                assert row(named, policy).text.count(t("yes")) == 2
                assert t("no") in row(everyone, policy).text
                cells = row(everyone, policy).find_elements("css selector", "td")
                assert [c.text for c in cells[:-1]] == [everyone, t("yes"), t("no")]
                edit_button = page.one("button", t("edit"), scope=cells[-1])
                use_x, edit_x = cells[-2].rect["x"], edit_button.rect["x"]
                assert edit_x > use_x if lang == "en" else edit_x < use_x
                page.capture(f"types-{kind}-role-access-{lang}")
                filter_roles(policy, code_fragment, named)
                filter_roles(policy, everyone, everyone)
                row_action("remove_access", everyone, policy)
                page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
                action("remove_access", dialog())
                page.wait.until(lambda _: everyone not in policy.text)
                filter_roles(policy, code_fragment, named)
                assert row(named, policy).text.count(t("yes")) == 2
                action("close", policy)
                page.settings()
                enter(kind)
                row_action("edit", owner_label)
                editor = dialog()
                page.activate(page.one(".q-expansion-item .q-item", scope=editor))
                language = page.t("webui.open_editor.select.language_a1337600")
                page.activate(page.field(language))
                choose("Français · French")
                translated = page.t("entity_translation_editor.input.name")
                target = page.wait.until(
                    lambda _: next(
                        (
                            f.find_element("css selector", "input")
                            for f in page.visible(".q-expansion-item .q-field", editor)
                            if any(
                                x.text == translated
                                for x in f.find_elements(
                                    "css selector", ".q-field__label"
                                )
                            )
                        ),
                        False,
                    )
                )
                page.wait.until(lambda _: target.is_enabled())
                page.select_field_text(target)
                target.send_keys("Permis " + kind)
                if kind == "record" and lang == "en":
                    page.control(
                        path=f"/api/v1/record-types/{fixtures[kind][0]['id']}",
                        method="PUT",
                        status=412,
                    )
                    action("save", editor)
                    page.see(t("conflict"))
                    assert target.get_attribute("value") == "Permis record"
                    page.control()
                action("save", editor)
                page.wait.until(
                    lambda _: not page.visible(".q-dialog__inner > .q-card")
                )
                result = page.api.get(
                    f"/api/v1/{kind}-types/{fixtures[kind][0]['id']}"
                ).json()
                assert result["translations"]["fr"]["name"] == "Permis " + kind
                assert result["translations"]["ar"]["name"] == "تصريح"

        for kind, number in [("aggregation", "TEST-AGG"), ("record", "TYPED-001")]:
            with page.check(
                kind
                + " metadata renders below primary metadata and the existing editor uses a dropdown"
            ):
                check_split_button(page, kind, lang, owner_label)
                page.fill(
                    page.t(
                        "webui.index.input.search_by_number_title_or_description_e21ed520"
                    ),
                    number,
                )
                page.click(
                    page.t("webui.index.button.search_4d02b714"),
                    scope=page.one(".erms-shared-control.items-end"),
                )
                page.activate(
                    page.one(
                        f'button[aria-label="Open {kind}"]',
                        scope=page.one(".compact-result-item"),
                    )
                )
                page.click(
                    page.t("resource_details.details"),
                    scope=page.one(".resource-detail-header"),
                )
                details = dialog()
                section = page.one(".type-metadata-section", scope=details)
                page.wait.until(
                    lambda _: choice_label in section.text and "literal" in section.text
                )
                assert details.text.index(t("primary")) < details.text.index(
                    t("section")
                )
                page.capture("types-" + kind + "-details-" + lang)
                edit_key = (
                    "webui.select_record_details.button.edit_metadata_d7742b94"
                    if kind == "record"
                    else "webui.open_aggregation.button.edit_metadata_3ee4d255"
                )
                page.click(page.t(edit_key), scope=details)
                page.wait.until(
                    lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2
                )
                editor = dialog()
                page.one(".type-metadata-section .q-select", scope=editor)
                page.one(".type-metadata-section textarea", scope=editor)
                page.check_dialog_field_layout(editor)
                page.capture("types-" + kind + "-editor-" + lang)
                note = page.one(".type-metadata-section textarea", scope=editor)
                page.select_field_text(note)
                note.send_keys("already held")
                page.click(page.t("webui.open_editor.button.save_46081ed6"), scope=editor)
                page.see(t("unique_taken").replace("{field}", "Note"))
                assert note.get_property("value") == "already held"
                if lang == "en" and kind == "record":
                    note = page.one(".type-metadata-section textarea", scope=editor)
                    page.select_field_text(note)
                    note.send_keys("literal changed in browser")
                    page.click(
                        page.t("webui.open_editor.button.save_46081ed6"), scope=editor
                    )
                    page.wait.until(
                        lambda _: "literal changed in browser"
                        in page.api.get(f"/api/v1/records/{records.json()['id']}")
                        .json()["field_values"]
                        .values()
                    )
                    page.wait.until(lambda _: any(
                        "literal changed in browser" in section.text
                        for section in page.visible(".q-dialog .type-metadata-section")
                    ))
                else:
                    page.click(
                        page.t("webui.open_editor.button.cancel_c07bff03"), scope=editor
                    )
                page.wait.until(
                    lambda _: len(page.visible(".q-dialog__inner > .q-card")) <= 1
                )
                if page.visible(".q-dialog__inner > .q-card"):
                    page.driver.find_element("tag name", "body").send_keys("\ue00c")
                page.wait.until(
                    lambda _: not page.visible(".q-dialog__inner > .q-card")
                )

        with page.check("Records page drop stages two files in one untyped draft before choosing a destination"):
            page.drawer("records")
            page.wait.until(lambda _: page.driver.find_elements("css selector", ".erms-content .record-component-drop-target"))
            page.driver.execute_script("""
                const transfer = new DataTransfer();
                for (const file of ['supplier-renewal-agreement.txt', 'supplier-renewal-summary.txt'])
                    transfer.items.add(new File([file], file, {type: 'text/plain'}));
                document.querySelector('.erms-content .erms-card').dispatchEvent(
                    new DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer:transfer}));
            """)
            draft = dialog()
            page.wait.until(lambda _: page.field(page.t("entity_metadata.field.title") + " *").get_attribute("value") == "Supplier renewal")
            page.wait.until(lambda _: page.button(page.t("webui.open_record_draft_editor.button.create_record_dd0193d6"), draft).is_enabled())
            page.wait.until(lambda _: all(name in draft.text for name in ("supplier-renewal-agreement.txt", "supplier-renewal-summary.txt")))
            assert t("unset") in page.one(".type-metadata-section", scope=draft).text
            page.click(page.t("webui.open_record_draft_editor.button.cancel_draft_84ea17b5"), scope=draft)
            page.wait.until(lambda _: not page.visible(".q-dialog__inner > .q-card"))

        if lang == "en":
            with page.check(
                "create a physical typed record from its parent with a static default"
            ):
                default_type = page.api.post("/api/v1/record-types", json={"name": "Defaulted permit"}).json()
                default_field = page.api.post(f"/api/v1/record-types/{default_type['id']}/fields",
                    headers={"If-Match":str(default_type["version"])}, json={
                    "name": "Draft note", "data_type": "text", "max_length": 700, "default": "literal",
                }).json()
                page.drawer("aggregations")
                page.fill(
                    page.t(
                        "webui.index.input.search_by_number_title_or_description_e21ed520"
                    ),
                    "TEST-AGG",
                )
                page.click(
                    page.t("webui.index.button.search_4d02b714"),
                    scope=page.one(".erms-shared-control.items-end"),
                )
                page.activate(
                    page.one(
                        'button[aria-label="Open aggregation"]',
                        scope=page.one(".compact-result-item"),
                    )
                )
                page.click(page.t("webui.index.button.add_record_fc8125c4"))
                draft = dialog()
                page.fill(
                    page.t("entity_metadata.field.record_number") + " *", "BROWSER-P5"
                )
                page.fill(
                    page.t("entity_metadata.field.title") + " *",
                    "Browser draft fixture",
                )
                section = page.one(".type-metadata-section", scope=draft)
                page.click(t("type") + " · " + t("unset"), scope=section)
                page.wait.until(
                    lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2
                )
                picker = dialog()
                option = row("Defaulted permit", picker)
                page.activate(page.one("[role=checkbox]", scope=option))
                confirm = page.button(t("select"), scope=picker)
                page.wait.until(lambda _: confirm.is_enabled())
                page.activate(confirm)
                page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 1)
                page.wait.until(
                    lambda _: page.one("textarea", scope=section).get_attribute("value")
                    == "literal"
                )
                page.click(
                    page.t(
                        "webui.open_record_draft_editor.button.create_record_dd0193d6"
                    ),
                    scope=draft,
                )
                page.wait.until(
                    lambda _: not page.visible(".q-dialog__inner > .q-card")
                )
                resource = page.api.post(
                    "/api/v1/records/search",
                    json={
                        "where": {
                            "field": "record_number",
                            "operator": "eq",
                            "value": "BROWSER-P5",
                        }
                    },
                ).json()["items"][0]
                snapshot = page.api.get(f"/api/v1/records/{resource['id']}").json()
                assert (
                    snapshot["type_id"] == default_type["id"]
                    and snapshot["field_values"][str(default_field["id"])] == "literal"
                )

        with page.check(
            "mixed saved query restores typed choices and sort before execution"
        ):
            page.drawer("advanced_search")
            page.click(
                page.t("webui.select_advanced_search.button.open_saved_search_8bef667f")
            )
            page.see("Typed permit lookup")
            page.click(
                page.t("webui.load_saved_page.button.open_2606a7e0"), scope=dialog()
            )
            page.wait.until(lambda _: not page.visible(".q-dialog__inner > .q-card"))
            page.see(owner_label + " · " + field_label)
            page.capture("types-advanced-" + lang)
            before = len(page.events())
            start = perf_counter()
            page.click(
                page.t("webui.select_advanced_search.button.search_97989f23"),
                scope=page.one(".advanced-search-submit-row"),
            )
            page.see("TYPED-001")
            requests = page.events()[before:]
            assert not any(
                re.search(r"/(?:records|aggregations)/[0-9]+/capabilities", r["path"])
                for r in requests
            )
            page.report.setdefault("type_ui_search", []).append(
                dict(
                    language=lang,
                    seconds=perf_counter() - start,
                    requests=[
                        {"method": r["method"], "path": r["path"]} for r in requests
                    ],
                )
            )

    for kind, resource, number in (("record", records.json(), "TYPED-001"), ("aggregation", root, "TEST-AGG")):
        with page.check(kind + " reassignment through the metadata editor confirms before replacing stored values"):
            path = f"/api/v1/{kind}s/{resource['id']}"
            before = page.api.get(path).json()
            replacement = page.api.post(f"/api/v1/{kind}-types", json={"name": "Replacement"}).json()
            page.drawer(kind + "s")
            page.fill(page.t("webui.index.input.search_by_number_title_or_description_e21ed520"), number)
            page.click(page.t("webui.index.button.search_4d02b714"), scope=page.one(".erms-shared-control.items-end"))
            page.activate(page.one(f'button[aria-label="Open {kind}"]', scope=page.one(".compact-result-item")))
            page.click(page.t("resource_details.details"), scope=page.one(".resource-detail-header"))
            page.click(page.t("webui.select_record_details.button.edit_metadata_d7742b94" if kind == "record"
                              else "webui.open_aggregation.button.edit_metadata_3ee4d255"), scope=dialog())
            page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 2)
            for confirm in (False, True):
                section = page.one(".type-metadata-section", scope=dialog())
                page.click(t("type") + " · " + owner_label, scope=section)
                page.wait.until(lambda _: len(page.visible(".q-dialog__inner > .q-card")) == 3)
                picker = dialog()
                page.activate(page.one("[role=checkbox]", scope=row("Replacement", picker)))
                select_button = page.button(t("select"), scope=picker)
                page.wait.until(lambda _: select_button.is_enabled())
                page.activate(select_button)
                page.see(t("discard"))
                page.click(page.t("disposition.ui.continue") if confirm else t("cancel"), scope=dialog())
                page.wait.until(lambda _: (("Replacement" if confirm else owner_label) in section.text
                                           and len(page.visible(".q-dialog__inner > .q-card")) == 2))
                assert page.api.get(path).json()["field_values"] == before["field_values"]
            page.click(page.t("webui.open_editor.button.save_46081ed6"), scope=dialog())
            page.wait.until(lambda _: page.api.get(path).json()["type_id"] == replacement["id"])
            assert page.api.get(path).json()["field_values"] == {}
            # Saving rebuilds the details view. Close the refreshed dialog after
            # its new type is visible, including when the old dialog disappears first.
            page.wait.until(lambda _: any(
                "Replacement" in section.text
                for section in page.visible(".resource-details-dialog .type-metadata-section")
            ))
            page.driver.find_element("tag name", "body").send_keys(Keys.ESCAPE)
            page.wait.until(lambda _: not page.visible(".q-dialog__backdrop"))
