"""Record results, metadata and draft staging in real Chrome/Edge sessions."""
from uuid import uuid4
from tools.webui_browser_components import fixture_pdf
import base64
from pathlib import Path
from selenium.webdriver.common.keys import Keys


def check_records(page):
    parent=page.api.post('/api/v1/aggregations/search',json={'where':{'field':'aggregation_number','operator':'eq','value':'TEST-AGG'},'limit':1,'offset':0}).json()['items'][0]
    response=page.api.post('/api/v1/aggregations', headers={'Idempotency-Key': str(uuid4()), 'X-Event-Source': 'seeding'},json={'aggregation_number':'DRAFT-DEST','title':'Draft destination','classification_id':parent['classification_id'],'medium':'digital','date_opened':'2026-01-01T00:00:00Z'});response.raise_for_status()
    fixture=Path(page.args.output)/'staged.png';fixture.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jP1cAAAAASUVORK5CYII='))
    def click(key,scope=None):page.click(page.t(key),scope)
    def dialog():return page.one('.q-dialog__inner > .q-card')
    def closed():page.wait.until(lambda _:not page.visible('.q-dialog__inner > .q-card'))
    def capture(name):page.capture('records-'+name+'-'+page.language)
    def search(resource,number):
        page.drawer(resource);page.wait.until(lambda _:len(page.visible('.dashboard-personal-panel'))==2 and not page.visible('.dashboard-personal-panel .q-spinner'))
        page.fill(page.t('webui.index.input.search_by_number_title_or_description_e21ed520'),number)
        click('webui.index.button.search_4d02b714',page.one('.erms-shared-control.items-end'))
        page.one('.compact-result-item')
    for language in ('en','ar'):
        if language=='ar':page.settings();page.language_change('ar')
        with page.check('record results, detail metadata keyboard focus and parent return'):
            search('records','TEST-REC');capture('results')
            page.one('button[aria-label="Open record"]',scope=page.one('.compact-result-item')).click()
            edit='webui.select_record_details.button.edit_metadata_d7742b94'
            page.one('.resource-detail-header');capture('detail')
            details=page.button(page.t('resource_details.details'),page.one('.resource-detail-header'))
            page.activate(details)
            drawer=page.one('.q-dialog__inner > .q-card')
            page.button(page.t(edit),drawer)
            assert len(page.visible('[role="tab"]',drawer))==3
            page.activate(page.button(page.t(edit),drawer))
            page.wait.until(lambda _:len(page.visible('.q-dialog__inner > .q-card'))==2)
            d=page.visible('.q-dialog__inner > .q-card')[-1]
            title=page.field(page.t('entity_metadata.field.title')+' *');page.activate(title);title.send_keys(Keys.TAB)
            assert page.driver.switch_to.active_element==page.field(page.t('entity_metadata.field.description'))
            page.report.setdefault('focus',[]).append({'language':language,'from':'record title','to':'description'})
            capture('editor')
            click('webui.open_editor.button.cancel_c07bff03',d)
            page.wait.until(lambda _:len(page.visible('.q-dialog__inner > .q-card'))==1)
            page.activate(drawer.find_element('css selector','button'))
            closed()
            page.one('button.resource-detail-parent').click();page.see(page.t('webui.open_aggregation.label.child_aggregations_cd3bce3a'));capture('parent')
        with page.check('digital record draft validation, staged upload, preview and cancellation'):
            search('aggregations','DRAFT-DEST');page.one('button[aria-label="Open aggregation"]',scope=page.one('.compact-result-item')).click()
            click('webui.index.button.add_record_fc8125c4');d=dialog();page.one('.record-uploader',scope=d)
            page.activate(d.find_element('css selector','.text-xl'));capture('draft')
            started=len(page.events());click('webui.open_record_draft_editor.button.create_record_dd0193d6',d)
            page.wait.until(lambda _:page.visible('.q-notification'));assert not any(e['path'].endswith('/commit') for e in page.events()[started:])
            page.fill(page.t('entity_metadata.field.record_number')+' *','NATIVE-'+language)
            page.fill(page.t('entity_metadata.field.title')+' *','Staged record fixture')
            page.driver.find_element('css selector','.record-uploader input[type=file]').send_keys(str(fixture.resolve()))
            page.wait.until(lambda _:len(page.visible('.component-card',d))==1)
            page.activate(d.find_element('css selector','.text-xl'));capture('staged')
            card=page.one('.component-card',scope=d)
            preview=next(b for b in page.visible('button',card) if any(i.text=='visibility' for i in b.find_elements('css selector','.q-icon')))
            page.activate(preview);page.wait.until(lambda _:len(page.visible('.q-dialog__inner > .q-card'))==2)
            viewer=page.visible('.q-dialog__inner > .q-card')[-1];page.one('.q-img',scope=viewer);capture('staged-preview')
            close=next(b for b in page.visible('button',viewer) if any(i.text=='close' for i in b.find_elements('css selector','.q-icon')))
            page.activate(close);page.wait.until(lambda _:len(page.visible('.q-dialog__inner > .q-card'))==1)
            # Exercise a native PDF and a converted, text-backed rendition.
            document = fixture.with_suffix('.txt' if language == 'ar' else '.pdf')
            if language == 'ar':
                document.write_text('معاينة المستند', encoding='utf-8')
            else:
                document.write_bytes(fixture_pdf(second_page=True))
            d.find_element('css selector', '.record-uploader input[type=file]').send_keys(str(document.resolve()))
            page.wait.until(lambda _:len(page.visible('.component-card', d)) == 2)
            card = next(card for card in page.visible('.component-card', d) if document.name in card.text)
            button = page.button(page.t('webui.render_compact_resource_result.tooltip.preview_digital_component_71925875'), card)
            page.activate(button)
            page.wait.until(lambda _:len(page.visible('.q-dialog__inner > .q-card')) == 2)
            viewer = page.visible('.q-dialog__inner > .q-card')[-1]
            frame = page.one('iframe', scope=viewer)
            page.driver.switch_to.frame(frame)
            try:
                page.wait.until(lambda _:page.visible('.page[data-page-number="1"] .textLayer span[role="presentation"]'))
                assert page.driver.execute_script('return document.documentElement.dir') == ('rtl' if language == 'ar' else 'ltr')
                assert not page.visible('#editorModeButtons, #printButton, #downloadButton')
                assert page.driver.execute_script('return PDFViewerApplication.pdfViewer.annotationEditorMode') == -1
                first_url = page.driver.execute_script('return PDFViewerApplication.url')
            finally:
                page.driver.switch_to.default_content()
            if language == 'ar':
                page.activate(page.visible('.component-switcher-button', viewer)[0])
                page.one('.q-img', scope=viewer)
                page.activate(page.visible('.component-switcher-button', viewer)[1])
                page.wait.until(lambda _: page.driver.execute_script("""
                    const app = document.querySelector('.q-dialog iframe')?.contentWindow?.PDFViewerApplication;
                    return app?.url === arguments[0] && app?.pdfViewer?.getPageView(0)?.renderingState === 3;
                """, first_url))
            toolbar = page.one('.component-viewer-toolbar', scope=viewer)
            assert len(page.visible('button', toolbar)) == 1
            page.activate(page.one('button', scope=toolbar))
            page.wait.until(lambda _:len(page.visible('.q-dialog__inner > .q-card')) == 1)
            started=len(page.events());click('webui.open_record_draft_editor.button.cancel_draft_84ea17b5',d);closed()
            assert any(e['method']=='DELETE' and '/record-drafts/' in e['path'] and e['status']==204 for e in page.events()[started:])
            page.errors()


def check_salary_certificates(page):
    """Exercise the real draft editor, then independently reload both committed records."""
    api = page.api

    def post(path, body, **kwargs):
        response = api.post('/api/v1/' + path, json=body, **kwargs)
        response.raise_for_status()
        return response.json()

    def matches(resource, field, value):
        return post(resource + '/search', {
            'where': {'field': field, 'operator': 'eq', 'value': value}, 'limit': 5, 'offset': 0,
        })['items']

    with page.check('Configure the Salary Certificate type, Text sources and generators'):
        owner = post('record-types', {'name': 'Salary Certificate'})
        type_path = f"record-types/{owner['id']}"
        for label, code in [('Employee name', 'EMP_NAME'), ('Addressee', 'ADDRESSEE')]:
            version = api.get('/api/v1/' + type_path).raise_for_status().json()['version']
            post(type_path + '/fields', {'name': label, 'code': code, 'data_type': 'text', 'max_length': 100},
                 headers={'If-Match': str(version)})
        version = api.get('/api/v1/' + type_path).raise_for_status().json()['version']
        reference = post(type_path + '/fields', {'name': 'Delivery reference', 'code': 'DELIVERY_REF',
                         'data_type': 'text', 'required': True, 'max_length': 100}, headers={'If-Match': str(version)})
        common = {'kind': 'record', 'type_id': owner['id'], 'applies_to': 'type', 'max_code_length': 100}
        post('code-generators', {**common, 'name': 'Salary Certificate title', 'primary_field': 'title',
                                 'pattern': 'Salary Certificate for {TYPE.EMP_NAME} to {TYPE.ADDRESSEE}'})
        post('code-generators', {**common, 'name': 'Salary Certificate number', 'primary_field': 'record_number',
                                 'pattern': 'R/{SERIAL}', 'start': '10', 'increment': '10'})
        post('code-generators', {**common, 'name': 'Delivery reference', 'field_id': reference['id'],
                                 'pattern': 'Deliver to {TYPE.ADDRESSEE}'})
        parent, = matches('aggregations', 'aggregation_number', 'TEST-AGG')
        post('aggregations', {'aggregation_number': 'SALARY-FILES', 'title': 'Salary files',
                              'classification_id': parent['classification_id'], 'medium': 'mixed'},
             headers={'Idempotency-Key': str(uuid4())})

    def open_salary_files(*, usable_type=True):
        page.drawer('aggregations')
        page.fill(page.t('webui.index.input.search_by_number_title_or_description_e21ed520'), 'SALARY-FILES')
        page.click(page.t('webui.index.button.search_4d02b714'), page.one('.erms-shared-control.items-end'))
        page.activate(page.one('button[aria-label="Open aggregation"]', scope=page.one('.compact-result-item')))
        page.one('.resource-detail-header')
        page.button(page.t('webui.index.button.add_record_fc8125c4'))
        if usable_type:
            page.one('button[aria-haspopup=menu][aria-label="' + page.t('resource_types.ui.record_catalogue') + '"]')

    open_salary_files()
    expected_title = 'Salary Certificate for Aisha to Finance'
    saved = []
    for number in ('R/10', 'R/20'):
        with page.check('Submit a Salary Certificate with blank Title and reload ' + number):
            arrow = page.one('button[aria-haspopup=menu][aria-label="' + page.t('resource_types.ui.record_catalogue') + '"]')
            page.activate(arrow)
            page.activate(page.one('.q-menu .q-item', 'Salary Certificate'))
            dialog = page.one('.q-dialog__inner > .q-card')
            title_label = page.t('entity_metadata.field.title')
            hint = page.t('code_generation.creation.record_hint')
            page.field(title_label)
            page.see(hint)
            page.see('Enter Employee name to see the preview.')
            page.fill('Employee name', 'Aisha')
            page.see('Enter Addressee to see the preview.')
            page.fill('Addressee', 'Payroll')
            page.see('Salary Certificate for Aisha to Payroll')
            page.fill('Addressee', 'Finance')
            page.see(expected_title)
            page.see('Deliver to Finance')
            assert page.field('Delivery reference').get_property('value') == ''
            page.fill(title_label, 'My own title')
            page.wait.until(lambda _: expected_title not in dialog.text)
            page.fill(title_label, '')
            page.see(expected_title)
            assert page.field(title_label).get_property('value') == ''
            before = len(page.events())
            page.click(page.t('webui.open_record_draft_editor.button.create_record_dd0193d6'), dialog)
            page.wait.until(lambda _: not page.visible('.q-dialog__inner > .q-card'))
            assert any(event['method'] == 'POST' and event['path'].endswith('/commit') and 200 <= event['status'] < 300
                       for event in page.events()[before:])
            hit, = matches('records', 'record_number', number)
            record = api.get(f"/api/v1/records/{hit['id']}").raise_for_status().json()
            assert (record['type_id'], record['title'], record['record_number']) == (owner['id'], expected_title, number)
            assert record['field_values'][str(reference['id'])] == 'Deliver to Finance'
            saved.append({key: record[key] for key in ('id', 'record_number', 'title')})
    assert saved[0]['id'] != saved[1]['id']
    page.report['salary_certificates'] = saved

    usable_names = ['Salary Certificate']

    def drop_one(filename, mode):
        page.wait.until(lambda _: not page.visible('.q-notification'))
        before = len(page.events())
        page.driver.execute_script("""
            window.salaryTransfer = new DataTransfer();
            window.salaryTransfer.items.add(new File(['%PDF-1.4 certificate'], arguments[0], {type:'application/pdf'}));
            const over = () => document.querySelector('.resource-contents-section').dispatchEvent(
                new DragEvent('dragover', {bubbles:true, cancelable:true, dataTransfer:window.salaryTransfer}));
            over();
            window.salaryDragTimer = setInterval(over, 200);
        """, filename)
        main = page.one('[data-drop-mode="single"]', page.t(
            'aggregation_file_drop.create_untyped' if usable_names else 'aggregation_file_drop.create_record'))
        target = main
        if usable_names:
            caption = (page.t('aggregation_file_drop.create_typed').format(type_name=usable_names[0])
                       if len(usable_names) == 1 else page.t('aggregation_file_drop.choose_type'))
            typed = page.one('[data-drop-mode="typed"]', caption)
            assert main.size['width'] > typed.size['width']
            if mode == 'typed':
                target = typed
        else:
            assert page.visible('[data-drop-mode]') == [main]
        page.driver.execute_script("""
            const card = arguments[0];
            clearInterval(window.salaryDragTimer);
            const rect = card.getBoundingClientRect();
            let target = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
            if (arguments[1] === 'background') {
                const surface = document.querySelector(arguments[2] === 'ar' ? '.erms-content > nav' : '.resource-detail-header');
                surface.scrollIntoView({block: 'center'});
                const bounds = surface.getBoundingClientRect();
                target = document.elementFromPoint(bounds.left + 12, bounds.top + bounds.height / 2);
                if (!surface.contains(target) || target.closest('[data-drop-mode]')) throw Error('Expected page background');
            } else if (!card.contains(target)) throw Error('Drop target is covered');
            const options = {bubbles:true, cancelable:true, dataTransfer:window.salaryTransfer};
            target.dispatchEvent(new DragEvent('dragover', options));
            target.dispatchEvent(new DragEvent('drop', options));
        """, target, mode, page.language)
        return before

    def select_salary_type():
        picker = page.one('.q-dialog__inner > .q-card')
        row = page.one('tbody tr', 'Salary Certificate', picker)
        page.one('[role=checkbox]', scope=row).send_keys(Keys.SPACE)
        select = page.button(page.t('resource_types.ui.select'), picker)
        page.wait.until(lambda _: select.is_enabled())
        page.activate(select)
        page.field('Employee name')
        return page.one('.q-dialog__inner > .q-card')

    def file_requests(before):
        return [e for e in page.events()[before:] if e['method'] == 'POST' and e['path'].endswith('/records/file-drop')]

    def saved_drop(before):
        page.wait.until(lambda _: any(e['status'] == 201 for e in file_requests(before)))

    def stored_record(field, value):
        hit, = matches('records', field, value)
        record = api.get(f"/api/v1/records/{hit['id']}").raise_for_status().json()
        component, = matches('digital-components', 'record_id', hit['id'])
        return record, component['file_name']

    def quick_drop(stem, mode, *, expected_title=None):
        filename = stem + '.pdf'
        with page.check('Dialog-free untyped drop on ' + mode + ' for ' + filename):
            before = drop_one(filename, mode)
            saved_drop(before)
            assert not page.visible('.q-dialog__inner > .q-card')
            record, original = stored_record('title', expected_title or filename)
            assert record['type_id'] is None and original == filename

    def cancel(before):
        page.click(page.t('common.action.cancel'), page.one('.q-dialog__inner > .q-card'))
        page.wait.until(lambda _: not page.visible('.q-dialog__inner > .q-card'))
        assert not file_requests(before)

    for language, number in [('en', 'R/30'), ('ar', 'R/40')]:
        if language == 'ar':
            page.settings()
            page.language_change('ar')
            open_salary_files()
        quick_drop('quick-' + language, 'single')
        quick_drop('background-' + language, 'background')
        if language == 'en':
            with page.check('Cancel the directly opened Salary Certificate form'):
                before = drop_one('cancel-direct.pdf', 'typed')
                page.field('Employee name')
                cancel(before)
        with page.check('Named target opens Salary Certificate directly and saves its previewed title'):
            before = drop_one('scan.pdf', 'typed')
            page.field('Employee name')
            dialog = page.one('.q-dialog__inner > .q-card')
            page.fill('Employee name', 'Aisha')
            page.fill('Addressee', 'Finance')
            page.wait.until(lambda _: expected_title in dialog.text)
            assert page.field(page.t('entity_metadata.field.title')).get_property('value') == ''
            assert not file_requests(before)
            page.click(page.t('aggregation_file_drop.create_record'), dialog)
            saved_drop(before)
            record, original = stored_record('record_number', number)
            assert (record['type_id'], record['title'], original) == (owner['id'], expected_title, 'scan.pdf')
            assert record['field_values'][str(reference['id'])] == 'Deliver to Finance'

    with page.check('Offer the existing picker when a second type becomes usable'):
        note = post('record-types', {'name': 'Office Note for Annual Facilities and Building Maintenance'})
        usable_names.append(note['name'])
        open_salary_files()
        before = drop_one('cancel-picker.pdf', 'typed')
        page.one('tbody tr', note['name'])
        page.one('tbody tr', owner['name'])
        cancel(before)
    with page.check('Cancel after choosing a type in the picker'):
        before = drop_one('cancel-review.pdf', 'typed')
        select_salary_type()
        cancel(before)
    with page.check('Choose Salary Certificate from multiple types and save its generated title'):
        before = drop_one('selected.pdf', 'typed')
        dialog = select_salary_type()
        page.fill('Employee name', 'Aisha')
        page.fill('Addressee', 'Finance')
        page.wait.until(lambda _: expected_title in dialog.text)
        assert not file_requests(before)
        page.click(page.t('aggregation_file_drop.create_record'), dialog)
        saved_drop(before)
        record, original = stored_record('record_number', 'R/50')
        assert (record['type_id'], record['title'], original) == (owner['id'], expected_title, 'selected.pdf')
    quick_drop('many-types-main', 'single')
    quick_drop('many-types-background', 'background')

    with page.check('Complete a missing input on a quick untyped drop'):
        config = {'kind': 'record', 'applies_to': 'untyped', 'primary_field': 'title',
                  'name': 'Incoming title', 'pattern': 'Letter to {PRIMARY.DESCRIPTION}', 'max_code_length': 100}
        generator = post('code-generators', config)
        before = drop_one('letter.pdf', 'single')
        dialog = page.one('.q-dialog__inner > .q-card')
        page.fill(page.t('entity_metadata.field.description'), 'Finance')
        page.click(page.t('aggregation_file_drop.create_record'), dialog)
        saved_drop(before)
        record, original = stored_record('title', 'Letter to Finance')
        assert (record['type_id'], record['description'], original) == (None, 'Finance', 'letter.pdf')

    with page.check('Quick drop with an untyped Title generator needs no dialog'):
        api.put(f"/api/v1/code-generators/{generator['id']}", json={**config, 'pattern': 'Incoming {SERIAL}'},
                headers={'If-Match': str(generator['version']), 'X-Change-Reason': 'Use serial titles'}).raise_for_status()
        before = drop_one('untitled.pdf', 'single')
        saved_drop(before)
        assert not page.visible('.q-dialog__inner > .q-card')
        record, original = stored_record('title', 'Incoming 1')
        assert record['type_id'] is None and original == 'untitled.pdf'

    with page.check('A creator with See-only type access gets only the untyped drop target'):
        # Give the second fixture user ordinary record creation rights and explicit
        # access to this aggregation, with See as their only grant on its record type.
        officer, = matches('roles', 'code', 'officer')
        admin, = matches('roles', 'code', 'admin')
        role_url = f"/api/v1/roles/{officer['id']}"
        role = api.get(role_url).raise_for_status().json()
        api.patch(role_url, json={'is_information_governance': False, 'profile_id': admin['profile_id']},
                  headers={'If-Match': str(role['version']), 'X-Change-Reason': 'Exercise ordinary type access'}).raise_for_status()
        type_url = '/api/v1/' + type_path
        version = api.get(type_url).raise_for_status().json()['version']
        api.put(type_url + f"/role-grants/{officer['id']}", json={'can_see': True, 'can_use': False},
                headers={'If-Match': str(version)}).raise_for_status()
        parent, = matches('aggregations', 'aggregation_number', 'SALARY-FILES')
        acl_url = f"/api/v1/aggregations/{parent['id']}/permissions"
        acl = api.get(acl_url).raise_for_status().json()
        grants = [{k: grant[k] for k in ('principal_type', 'role_id', 'permission_codes')}
                  for grant in acl['effective_acl']]
        grants.append({'principal_type': 'role', 'role_id': officer['id'],
                       'permission_codes': ['aggregation.view', 'aggregation.add_record']})
        api.put(acl_url, json={'version': acl['resource_acl_version'], 'inherit_acl_from_parent': False,
                              'grants': grants, 'reason': 'Allow untyped record creation'}).raise_for_status()
        page.sign_out()
        page.login('officer@test.invalid')
        usable_names.clear()
        open_salary_files(usable_type=False)
    quick_drop('see-only', 'single', expected_title='Incoming 2')
    quick_drop('see-only-background', 'background', expected_title='Incoming 3')

    with page.check('Only the usable type is offered even when another type can be seen'):
        note_url = f"/api/v1/record-types/{note['id']}"
        version = api.get(note_url).raise_for_status().json()['version']
        api.put(note_url + f"/role-grants/{officer['id']}", json={'can_see': True, 'can_use': True},
                headers={'If-Match': str(version)}).raise_for_status()
        usable_names.append(note['name'])
        open_salary_files()
        before = drop_one('cancel-note.pdf', 'typed')
        page.see('cancel-note.pdf')
        cancel(before)
    with page.check('A type without fields still requires confirmation and preserves the filename'):
        before = drop_one('note.pdf', 'typed')
        dialog = page.one('.q-dialog__inner > .q-card')
        page.see('note.pdf')
        assert not file_requests(before)
        page.click(page.t('aggregation_file_drop.create_record'), dialog)
        saved_drop(before)
        record, original = stored_record('title', 'note.pdf')
        assert (record['type_id'], original) == (note['id'], 'note.pdf')
