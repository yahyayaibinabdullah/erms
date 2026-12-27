"""Existing navigation journeys shared by the disposable browser acceptance run."""
from tools.check_webui_browser import plain


def assert_page_title_icon(page, expected):
    icon = page.one('.erms-page-title-icon', expected)
    assert icon.get_attribute('aria-hidden') == 'true'
    assert page.driver.execute_script("""
        const icon = arguments[0];
        const title = icon.nextElementSibling;
        const glyph = icon.getBoundingClientRect();
        const label = title.getBoundingClientRect();
        return title.innerText.trim() &&
            (document.documentElement.dir === 'rtl' ? glyph.left >= label.right : glyph.right <= label.left);
    """, icon), (page.language, expected)
    assert 'Material Symbols Outlined' in icon.value_of_css_property('font-family')


def assert_resource_title_icon(page, expected):
    page.one('.resource-detail-header .q-avatar .q-icon', expected)
    assert not page.visible('.erms-page-title-icon')


def check_navigation(page):
    from tools.webui_browser_spaces import check_physical_request_settings

    with page.check('Physical requests calendar, reminder units and saved time zone'):
        check_physical_request_settings(page, page.language)
    with page.check('Settings breadcrumb preserves selected category'):
        page.settings()
        page.tab('disposition')
        page.drawer('dashboard')
        page.wait.until(lambda _:page.t('navigation.item.dashboard') in page.one('.erms-breadcrumb-row [aria-current=page]').text)
        page.one('.dashboard-overview-primary')
        label=page.t('navigation.item.application_settings')
        def crumbs():
            return [button for button in page.visible('button.max-w-52') if label in button.text]
        page.wait.until(lambda _:crumbs())
        # The latest Settings breadcrumb is the visit immediately before this
        # Dashboard; earlier Settings visits may also remain in the trail.
        page.wait.until(lambda _:page.activate(crumbs()[-1]) or True)
        page.wait.until(lambda _: page.t('settings.category.disposition') in
                        page.one('[role=tab][aria-selected=true]').text)
        page.tab('general')

    with page.check('existing search URL restores query and empty results'):
        page.errors()
        page.driver.get(page.args.url + '/?q=zz_phase2_absent')
        page.see(page.t('webui.render_global_search_results.label.no_results_found_ab1c85dc'))
        assert_page_title_icon(page, 'search')
        assert page.driver.current_url.endswith('/?q=zz_phase2_absent')
        page.capture('search-empty-' + page.language)
        page.reload()
        page.see(page.t('webui.render_global_search_results.label.no_results_found_ab1c85dc'))
        assert page.driver.current_url.endswith('/?q=zz_phase2_absent')
        # Entering the existing root is an ordinary browser navigation.
        page.driver.get(page.args.url + '/')
        # Root restores its trail asynchronously (including its existing
        # Dashboard fallback when the saved entry has no query). Its breadcrumb
        # is rendered after restoration finishes. Do not race that restoration
        # with a click which would be treated as part of the restoring visit.
        page.one('.erms-breadcrumb-row [aria-current=page]')
        page.drawer('dashboard')
        page.wait.until(lambda _:page.visible('.dashboard-overview-primary'))
        page.wait.until(lambda _:page.t('navigation.item.dashboard') in
                        page.one('.erms-breadcrumb-row [aria-current=page]').text)

    with page.check('saved search keeps existing unsaved-change confirmation'):
        page.drawer('advanced_search')
        value_label = page.t('webui.render_condition.input.value_8dc59edc')
        page.click(page.t('webui.select_advanced_search.button.new_search_635c50cb'))
        page.wait.until(lambda _:page.visible('[role=dialog]') or page.field(value_label).get_attribute('value')=='')
        if page.visible('[role=dialog]'):
            page.click(page.t('webui.confirm_discard_changes.button.discard_changes_81df7dc9'),
                       page.one('[role=dialog]'))
        page.wait.until(lambda _:page.field(value_label).get_attribute('value')=='')
        page.fill(value_label, 'Test')
        page.click(page.t('webui.refresh_saved_actions.text.save_search_76b8ff5b'))
        dialog = page.one('[role=dialog]')
        page.fill(page.t('webui.save_search.input.name_76ae569a'),
                  'Disposable navigation ' + page.language)
        page.click(page.t('webui.save_search.button.save_53b01f94'), dialog)
        page.wait.until(lambda _: not page.visible('[role=dialog]'))
        page.fill(value_label, 'Changed draft')
        page.drawer('dashboard')
        dialog = page.one('[role=dialog]')
        page.see(page.t('webui.confirm_discard_changes.label.discard_unsaved_changes_8aacea70'))
        page.capture('unsaved-confirmation-' + page.language)
        page.click(page.t('webui.confirm_discard_changes.button.keep_editing_965cc0ca'), dialog)
        assert page.field(value_label).get_attribute('value') == 'Changed draft'
        page.drawer('dashboard')
        page.click(page.t('webui.confirm_discard_changes.button.discard_changes_81df7dc9'),
                   page.one('[role=dialog]'))
        page.wait.until(lambda _: not page.visible('.advanced-search-page'))

    with page.check('record parent aggregation stays visible after reload'):
        page.drawer('records')
        page.fill(page.t('webui.index.input.search_by_number_title_or_description_e21ed520'), 'TEST-REC')
        page.click(page.t('webui.index.button.search_4d02b714'),page.one('.erms-card'))
        page.see('TEST-REC')
        page.capture('records-table-' + page.language)
        row = page.one('.compact-result-item')
        page.one('button[aria-label="Open record"]', scope=row).click()
        parent = page.one('button.resource-detail-parent')
        assert_resource_title_icon(page, 'description')
        assert 'Test aggregation' in parent.text
        parent.click()
        heading = page.t('webui.open_aggregation.label.child_aggregations_cd3bce3a')
        page.see(heading)
        page.reload()
        page.see(heading)
        assert_resource_title_icon(page, 'folder')
        assert page.one('.erms-card').is_displayed()
        page.capture('aggregation-restored-' + page.language)
    with page.check('existing relationship types table renders with bounded results'):
        page.activate(page.one('button.erms-nav-link',page.t('relationships.ui.catalogue')))
        page.wait.until(lambda _: page.t('relationships.ui.catalogue') in
                        page.one('.erms-breadcrumb-row [aria-current=page]').text)
        # The previous aggregation view also has an erms-page-table. Reacquire
        # the current table while waiting instead of polling a detached element.
        def loaded_table(_):
            tables = page.visible('.erms-page-table')
            return tables[0] if len(tables) == 1 and tables[0].find_elements('css selector', 'tbody tr') else False
        table = page.wait.until(loaded_table)
        assert len(table.find_elements('css selector','tbody tr'))<=25
        page.capture('relationship-types-table-'+page.language)

    with page.check('page title icons match sidebar icons and lead the title'):
        for label_key in (
            'relationships.ui.catalogue', 'messaging.navigation.inbox', 'messaging.navigation.outbox',
            'messaging.navigation.drafts', 'messaging.monitor.title', 'messaging.admin.title',
            'privilege.search.saved_search.administrator.name', 'navigation.item.security_levels',
            'navigation.item.profiles', 'navigation.item.translations', 'navigation.item.holds',
            'navigation.item.classification_schemes',
        ):
            button = page.one('button.erms-nav-link', page.t(label_key))
            expected = button.find_element('css selector', '.q-icon').text
            if button.get_attribute('aria-current') != 'page':
                page.activate(button)
                page.wait.until(lambda _: button.get_attribute('aria-current') == 'page')
            assert_page_title_icon(page, expected)
        page.capture('page-title-icon-' + page.language, target=page.one('.erms-page-title-row'))
    page.settings()
    page.tab('general')
    page.driver.get(page.args.url + '/')
    expected = [page.t(key) for key in (
        'settings.category.general', 'settings.category.physical_requests', 'settings.category.content', 'settings.category.authentication',
        'settings.category.interface_limits', 'settings.category.search', 'code_generation.ui.page',
        'settings.category.disposition', 'settings.category.email',
    )]
    page.wait.until(lambda _: len(page.driver.find_elements('css selector', '[role=tab]')) == len(expected))
    tabs = page.driver.find_elements('css selector', '.application-settings-page [role=tab]')
    assert [plain(tab.get_attribute('textContent')) for tab in tabs] == expected
