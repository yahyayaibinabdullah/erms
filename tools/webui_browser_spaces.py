"""Exercise physical space administration in the disposable browser fixture."""


def seed_spaces():
    import psycopg
    from tools.seed_webui_regression import disposable_url
    with psycopg.connect(disposable_url()) as connection:
        connection.execute("SELECT set_config('app.event_source','seeding',true)")
        role = connection.execute("""INSERT INTO roles(code,name,org_unit_id,profile_id,security_level_id)
            SELECT 'ARCHIVE','Archive manager',r.org_unit_id,p.id,r.security_level_id
            FROM roles r CROSS JOIN profiles p WHERE r.code='admin' AND p.code='SPACE_MANAGER' RETURNING id""").fetchone()[0]
        connection.execute("""INSERT INTO user_role_assignments(role_id,user_id)
            SELECT %s,id FROM users WHERE email='admin@test.invalid'""",(role,))
        connection.execute("SELECT set_config('app.user_id',(SELECT id::text FROM users WHERE email='admin@test.invalid'),true)")
        for language in ("en","ar"):
            item=connection.execute("""INSERT INTO aggregations(aggregation_number,title,classification_id,owning_org_unit_id,medium)
                   SELECT %s,%s,c.id,r.org_unit_id,'physical' FROM classifications c CROSS JOIN roles r
                   WHERE c.is_terminal AND r.id=%s ORDER BY c.id LIMIT 1 RETURNING id""",
                   ("PACK-"+language,"Packing "+language,role)).fetchone()[0]
            connection.execute("""INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
                   SELECT %s,'role',%s,id FROM permissions WHERE code IN ('aggregation.view','aggregation.location.change','aggregation.physical_request.create','aggregation.physical_request.fulfil')
                   ON CONFLICT DO NOTHING""",(item,role))



def check_spaces(page):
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
        page.wait.until(lambda _:page.driver.execute_script(script,element,kind,label_selector,page.language=="ar"),
                        f"Expected the {kind} icon before its label in {page.language}")
    def check_level_menu(levels):
        for kind in levels:
            item = page.one(".q-menu [role=option]",wording(kind))
            check_icon(item,kind,".q-item__label")
    def close_level_menu():
        ActionChains(page.driver).send_keys(Keys.ESCAPE).perform()
        page.wait.until(lambda _:not page.visible(".q-menu [role=option]"))
    def check_tree_selection(kind, code, name):
        tree = page.one("[data-space-tree]")
        selected = page.button(code+" · "+name,tree)
        assert plain(selected.accessible_name) == wording(kind)+" · "+code+" · "+name
        check_icon(selected,kind,".nicegui-grid > div")
        check_icon(page.one("[data-space-heading]"),kind,":scope > div")
    def button(key,scope=None):
        if key in ("place_box","req_approve","holdings"):
            control=page.wait.until(lambda _:next((e for e in page.visible("button",scope)
                if plain(e.text).casefold()==wording(key).casefold()),None))
        else:
            control=page.button(wording(key),scope)
        if scope is not None and page.driver.execute_script("return !!arguments[0].closest('.q-dialog')",control):
            # A dialog can still move while its controls become visible. Use native keyboard activation.
            control.send_keys(Keys.ENTER)
        else:
            page.activate(control)
        if key in ("properties","holdings","history","open_details"):
            target="properties" if key=="open_details" else key
            page.one(f'[data-space-tab="{target}"][aria-pressed="true"]')
        if key=="close" and scope is not None:
            page.wait.until(lambda _:staleness_of(scope)(page.driver) or not scope.is_displayed())
    def dialog():
        return page.one(".q-dialog .q-card")
    def field(key):
        def find(_):
            return next((f for f in page.visible(".q-field",dialog()) if
                         any(plain(l.text)==wording(key) for l in f.find_elements(By.CSS_SELECTOR,".q-field__label"))),None)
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
    def wait_for_selection(address):
        page.wait.until(lambda _:not page.visible(".q-dialog") and any(
            plain(node.text)==address for node in page.visible("[data-space-summary] [dir=ltr]")))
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
        with page.check(operation):
            result = page.api.post(base+"/sites",json={
                "levels":["site","room","shelf"],
                "creating_role_id":role,"code":code,"name":name,"security_level_id":level,"storage_order":1,
                "address":"Archive Road","telephone":"+971 123","contact_user_id":contact,"box_usage":"optional","terminal_limit":4})
            result.raise_for_status()
            site = result.json()
            if page.args.scope=="physical-transfer":
                check_site_transfer(page,site,wording,button,option,enter,language)
                continue
            if page.args.scope=="physical-requests":
                check_request_queue(page,site,level,contact,language,wording,button)
                continue
            if page.args.scope=="physical-scanning":
                check_scan_workbench(page,site,level,wording,button)
                continue
            page.activate(page.one("button.erms-nav-link",wording("title")))
            page.click(code+" · "+name)
            page.see(site["full_address"])
            check_tree_selection("site",code,name)
            button("open_details")
            check_icon(page.one("[data-space-heading]"),"site",":scope > div")
            button("edit")
            form = dialog()
            page.check_dialog_field_layout(form)
            loan = next(field for field in page.visible(".q-field",form) if wording("loan_days") in plain(field.text))
            element = loan.find_element(By.CSS_SELECTOR,"input")
            element.send_keys(Keys.COMMAND,"a")
            element.send_keys("8")
            page.click(page.t("common.action.save"),form)
            page.wait.until(lambda _:not page.visible(".q-dialog"))
            saved = page.api.get(f"{base}/nodes/{site['id']}").json()
            assert saved["site_settings"]["loan_days"] == 8
        with page.check(language+" register an empty box before building the Site"):
            button("open_details")
            button("holdings")
            page.see(wording("no_registered_boxes"))
            button("register_box")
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
            page.see(wording("event_delete"))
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
            page.see(site["full_address"]+"/RM01/SH01")
            page.see(wording("total_spaces").format(number=54))
            button("next",form)
            page.see(site["full_address"]+"/RM02/SH25")
            button("previous",page.one("[data-space-wizard-review]"))
            page.see(site["full_address"]+"/RM01/SH02")
            page.capture("space-wizard-"+language)
            page.button(wording("generate"),form).send_keys(Keys.ENTER)
            page.wait.until(lambda _:not page.visible(".q-dialog"))
            page.wait.until(lambda _:room in page.text())
            page.click(room,page.one("[data-space-tree]"))
            page.see(site["full_address"]+"/RM01")
            button("open_details")
            button("history")
            page.see(wording("event_create"))
            button("holdings")
            page.see(wording("no_holdings"))
            button("back_tree")
            page.see(site["full_address"]+"/RM01")
            page.capture("space-tree-"+language)
            page.click(code+" · "+name)
            button("publish")
            button("publish",dialog())
            page.see(wording("published"))
            button("wizard")
            page.see(wording("wizard_has_children"))
            page.wait.until(lambda _:not page.visible(".q-notification"))
        with page.check(language+" place a box and pack a physical aggregation"):
            button("open_details")
            button("holdings")
            button("register_box")
            placed_code=page.wait.until(registered)
            page.click(placed_code)
            button("place_box",page.one("[data-space-box-details]"))
            editor=page.one("[data-box-placement]")
            address=site["full_address"]+"/RM01/SH01"
            for side in ("current","assigned"):
                opener=page.one(f'[data-location-picker="{side}-space"]',scope=editor)
                page.wait.until(lambda _:page.driver.execute_script(
                    "const e=arguments[0], r=e.getBoundingClientRect();"
                    "return !e.closest('.q-dialog__inner').getAnimations().length && "
                    "e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))",opener))
                opener.send_keys(Keys.ENTER)
                selector=page.one("[data-location-search]")
                kind_filter=page.one(".q-select",scope=selector)
                page.one(".q-field__label",wording("types"),kind_filter)
                kind_filter.click()
                check_level_menu(("site","building","floor","room","bay","row","shelf","slot"))
                if side == "current":
                    page.capture("space-type-menu-"+language)
                page.one(".q-menu [role=option]",wording("shelf")).click()
                check_icon(kind_filter,"shelf",".q-field__native .inline-flex > span")
                control=selector.find_element(By.CSS_SELECTOR,"input")
                control.send_keys(address)
                page.click(wording("find_location"),selector)
                result = page.button(address,selector)
                check_icon(result,"shelf","[dir=ltr]")
                page.activate(result)
                page.wait.until(lambda _:not page.visible("[data-location-search]"))
            editor.find_element(By.CSS_SELECTOR,"textarea").send_keys("Place the empty box")
            button("review_move",editor)
            page.see(wording("affected_members"))
            page.click(page.t("common.action.save"),editor)
            page.wait.until(lambda _:not page.visible("[data-box-placement]"))
            page.click(placed_code)
            button("pack_item",page.one("[data-space-box-details]"))
            packing=page.one("[data-box-pack]")
            control=packing.find_element(By.CSS_SELECTOR,"input")
            control.click()
            control.send_keys("PACK-"+language)
            page.wait.until(lambda _:page.visible(".q-menu [role=option]"))
            option_node=page.wait.until(lambda _:next((r for r in page.visible(".q-menu [role=option]")
                     if "PACK-"+language in r.text),None))
            option_node.click()
            packing.find_element(By.CSS_SELECTOR,"textarea").send_keys("Pack for return")
            button("review_move",packing)
            page.see(wording("affected_locations"))
            page.click(page.t("common.action.save"),packing)
            page.wait.until(lambda _:not page.visible("[data-box-pack]"))
            page.see("PACK-"+language)
            page.click(placed_code)
            container=page.one("[data-space-box-details]")
            page.wait.until(lambda _:"PACK-"+language in container.text)
            button("close",container)
            page.wait.until(lambda _:not page.visible("[data-space-box-details]"))
            button("back_tree")
            page.click(room,page.one("[data-space-tree]"))
            wait_for_selection(site["full_address"]+"/RM01")
            pane=page.one("[data-space-summary]")
            page.click("SH01 · Shelf 1",pane)
            wait_for_selection(address)
            page.wait.until(lambda _:all(text in page.one("[data-space-summary]").text for text in (placed_code,"PACK-"+language)))
        with page.check(language+" review a contiguous assignment and confirm the exact destination"):
            button("open_details")
            button("holdings")
            button("bulk_assignment")
            work=page.one("[data-bulk-assignment]")
            page.check_dialog_field_layout(work)
            button("recommend_run",work)
            next_address=site["full_address"]+"/RM01/SH02"
            page.button(next_address,work).send_keys(Keys.ENTER)
            page.wait.until(lambda _:wording("capacity_needed") in work.text)
            work.find_element(By.CSS_SELECTOR,"textarea").send_keys("Move this box and its present contents")
            button("review_move",work)
            page.wait.until(lambda _:page.button(wording("confirm_assignment"),work).is_enabled())
            page.capture("bulk-review-"+language)
            button("confirm_assignment",work)
            page.wait.until(lambda _:not page.visible("[data-bulk-assignment]"))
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
            button("register_box")
            fresh_code=page.wait.until(registered)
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
            field("descendant_levels").click()
            check_level_menu(("building","floor","room","bay","row","shelf","slot"))
            page.one("[role=option]",wording("shelf")).click()
            close_level_menu()
            chip = page.one(".q-chip__content",wording("shelf"),field("descendant_levels")).find_element(By.XPATH,"..")
            check_icon(chip,"shelf",".q-chip__content")
            chip.find_element(By.CSS_SELECTOR,".q-chip__icon--remove").click()
            page.wait.until(lambda _:not page.visible(".q-chip",field("descendant_levels")))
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
            within_pane("permissions")
            page.see("Archive manager")
            option("role","officer")
            field("permission").click()
            page.one("[role=option]",page.t("privilege.spaces.view.name")).click()
            button("grant",dialog())
            granted = page.wait.until(lambda _:next((row for row in page.visible(".nicegui-row",dialog())
                if plain(row.text).startswith("Test officer") and wording("revoke").casefold() in row.text.casefold()),None))
            button("revoke",granted)
            page.wait.until(staleness_of(granted))
            button("close",dialog())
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
            page.see(wording("event_update"))
            page.see(parent_address)

def check_scan_workbench(page,site,level,wording,button):
    """Use real browser keyboard events and recover the staged inventory."""
    from selenium.webdriver.common.keys import Keys
    base="/api/v1/physical-spaces"
    api=page.api
    node=f"{base}/nodes/{site['id']}"
    room=api.post(node+"/children",headers={"If-Match":str(site["version"])},
                  json=dict(code="R01",name="Room",security_level_id=level,storage_order=1))
    room.raise_for_status()
    api.post(f"{base}/nodes/{room.json()['id']}/children",headers={"If-Match":str(room.json()["version"])},
             json=dict(code="S01",name="Shelf",security_level_id=level,storage_order=1)).raise_for_status()
    api.post(f"{base}/sites/{site['id']}/publish",headers={"If-Match":str(api.get(node).json()["version"])}).raise_for_status()
    def code(kind,key=""):
        r=api.post(f"{base}/labels/{kind}"+(f"/{key}" if key else ""))
        r.raise_for_status()
        return r.json()["payload"]
    place=code("space",site["id"])
    badge=code("worker")
    page.activate(page.one("button.erms-nav-link",wording("title")))
    page.click(site["code"]+" · "+site["name"])
    button("open_details")
    button("scan_workbench")
    dialog=lambda:page.one("[data-scan-workbench]")
    frame=lambda:page.one("input[data-scan-frame],[data-scan-frame] input")
    button("scan_begin",dialog())
    page.wait.until(lambda _:page.driver.switch_to.active_element==frame())
    assert page.driver.execute_script("return getComputedStyle(arguments[0]).direction",frame())=="ltr"
    frame().send_keys(place[:7])
    assert wording("scan_step_space") in dialog().text
    frame().send_keys(place[7:],Keys.ENTER)
    page.see(wording("scan_step_items"))
    frame().send_keys("unknown",Keys.ENTER,"another",Keys.ENTER)
    page.wait.until(lambda _:wording("scan_unresolved")+" · 2" in dialog().text)
    button("close",dialog())
    button("scan_workbench")
    candidates=lambda:[b for b in page.visible("button",dialog()) if wording("scan_step_items") in b.text]
    page.activate(page.wait.until(lambda _:next(iter(candidates()),None)))
    page.see(wording("scan_unresolved")+" · 2")
    button("scan_finish",dialog())
    page.see(wording("scan_step_badge"))
    frame().send_keys(place,Keys.ENTER)
    page.see(wording("scan_own_badge"))
    frame().send_keys(badge,Keys.ENTER)
    page.see(wording("scan_step_review"))
    assert not page.visible("[data-scan-confirm]")
    button("review",dialog())
    button("scan_confirm",dialog())
    page.see(wording("scan_step_done"))
    button("close",dialog())
    button("history")
    button("scan_details")
    page.see(wording("scan_unresolved")+" · 2")
    button("close",page.one(".q-dialog .q-card"))
    button("properties")
    button("scan_print")
    artwork=page.one("[data-scan-label]")
    page.see(place)
    assert len(page.visible(".q-img",artwork))==2
    button("close",artwork)


def check_request_queue(page,site,level,contact,language,wording,button):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys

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
    button("req_new")
    form=page.one("[data-request-form]")
    page.check_dialog_field_layout(form)
    def field(key):
        return page.wait.until(lambda _:next((el for el in page.visible(".q-field",form) if
            any(l.text==wording("req_"+key) for l in el.find_elements(By.CSS_SELECTOR,".q-field__label"))),None))
    def choose(key,query):
        control=field(key).find_element(By.CSS_SELECTOR,"input")
        control.click()
        control.send_keys(query)
        option=page.wait.until(lambda _:next((el for el in page.visible(".q-menu [role=option]") if query.casefold() in el.text.casefold()),None))
        page.activate(option)
    choose("item","PACK-"+language)
    button("req_add",form)
    person=page.api.get(requests+"/selectors/recipients",params={"selected":contact}).json()["items"][0]["name"]
    choose("recipient",person)
    for key,v in (("starts_at","2020-06-01T09:00"),("ends_at","2030-06-01T10:00"),("return_at","2030-06-05T14:00")):
        inp=field(key).find_element(By.CSS_SELECTOR,"input")
        page.driver.execute_script("""Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(arguments[0],arguments[1]);
            arguments[0].dispatchEvent(new Event('input',{bubbles:true}));arguments[0].dispatchEvent(new Event('change',{bubbles:true}));""",inp,v)
    field("purpose").find_element(By.CSS_SELECTOR,"textarea").send_keys("Inspect "+language)
    button("req_submit",form)
    detail=page.one("[data-request-detail]")
    page.see("Inspect "+language)
    button("req_review",detail)
    form=page.one('[data-request-form="review"]')
    field("reason").find_element(By.CSS_SELECTOR,"textarea").send_keys("Check dates")
    button("req_confirm",form)
    detail=page.one('[data-request-detail="under_review"]')
    page.see(wording("req_under_review"))
    button("req_approve",detail)
    form=page.one('[data-request-form="approve"]')
    field("reason").find_element(By.CSS_SELECTOR,"textarea").send_keys("Approve handling")
    button("req_confirm",form)
    for action,state in (("pick","approved"),("dispatch","preparing"),("handover","in_transit"),("receive","on_loan"),("reshelve","received")):
        detail=page.one(f'[data-request-detail="{state}"]')
        button("req_"+action,detail)
        form=page.one(f'[data-loan-form="{action}"]')
        page.check_dialog_field_layout(form)
        field("reason").find_element(By.CSS_SELECTOR,"textarea").send_keys("Handle originals")
        if action=="dispatch":
            field("taken_to").find_element(By.CSS_SELECTOR,"textarea").send_keys("Reading room")
        if action=="receive":
            field("condition").find_element(By.CSS_SELECTOR,"textarea").send_keys("Good")
        if language=="ar":
            button("req_use_scanner",form)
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
        elif action in ("handover","reshelve"):
            page.activate(page.one(".q-checkbox",scope=form))
        button("req_confirm",form)
    detail=page.one('[data-request-detail="reshelved"]')
    button("close",detail)
    button("req_staff")
    page.see("Packing "+language)
    check_queue_spacing()
    table=page.one(".erms-page-table")
    assert page.driver.execute_script("return getComputedStyle(arguments[0]).direction",table)==("rtl" if language=="ar" else "ltr")
    page.activate(page.one("button.erms-nav-link",wording("title")))
    page.activate(page.one("button.erms-nav-link",wording("req_heading")))
    page.see("Packing "+language)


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
        button("transfer_download", form)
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
