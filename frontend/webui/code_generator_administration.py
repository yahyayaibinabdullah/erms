"""Custom code generator settings; page/dialog state only, no configuration cache."""
from datetime import date, datetime
from decimal import Decimal
from html import escape
import asyncio
import json
import re

from nicegui import ui

from .api_client import ApiError
from .code_generator_messages import t
from .locale_services import current_locale_context, format_local_date, working_zone
from .i18n_catalogue import render_message_plain
from .relationship_select import relationship_select
from .resource_relationships import PageTable
from .type_controls import pick

BASE = '/api/v1/code-generators'
# Share the editor width. Let the shorter counter form fit its content.
DIALOG_WIDTH = (
    'width: max(min(40rem, calc(100vw - 32px)), calc((100vw - 48px) / 2)); '
    'max-width: calc(100vw - 32px); max-height: calc(100vh - 32px); '
)
DIALOG_SIZE = DIALOG_WIDTH + (
    'height: calc(max(min(26rem, calc(100vh - 32px)), calc((100vh - 48px) * 2 / 3)) + 150px); '
)
PRIMARY_LABELS = {
    'record_number': 'entity_metadata.field.record_number',
    'aggregation_number': 'entity_metadata.field.aggregation_number',
    'title': 'entity_metadata.field.title',
    'description': 'entity_metadata.field.description',
    'assigned_location': 'entity_metadata.field.assigned_location',
    'current_location': 'entity_metadata.field.current_location',
}
KINDS = {'record': 'dashboard.resource.record', 'aggregation': 'dashboard.resource.aggregation'}
APPLIES_TO = {'all': 'all_items', 'untyped': 'untyped_only', 'type': 'selected_type'}
SCOPES = {'generator': 'scope_generator', 'parent_aggregation': 'scope_parent',
          'classification': 'scope_classification', 'org_unit': 'scope_org'}
RESETS = {'never': 'never', 'yearly': 'yearly', 'monthly': 'monthly'}
TOKENS = {
    'YYYY': 'year4', 'YY': 'year2', 'MM': 'month', 'DD': 'day', 'DATE': 'date_token',
    'PARENT_AGGREGATION_NUMBER': 'parent_token', 'CLASSIFICATION_CODE': 'classification_token',
    'CLASSIFICATION_SCHEME_CODE': 'scheme_token', 'ORG_UNIT_CODE': 'org_token',
    'ROLE_CODE': 'role_token', 'SERIAL': 'serial_token',
}
SAMPLES = {
    'parent_aggregation_number': ('parent_token', 'PARENT'),
    'classification_code': ('classification_token', 'CLASS'),
    'classification_scheme_code': ('scheme_token', 'SCHEME'),
    'org_unit_code': ('org_token', 'ORG'), 'role_code': ('role_token', 'ROLE'),
}
FIELD_LABELS = {'name': 'name', 'kind': 'resource', 'pattern': 'pattern', 'start': 'start',
                'increment': 'increment', 'scope': 'scope', 'reset_frequency': 'reset',
                'padding_width': 'padding', 'max_code_length': 'maximum',
                'applies_to': 'applies_to', 'primary_field': 'field', 'type_id': 'type', 'field_id': 'field',
                'reason': 'reason_edit', 'sample_date': 'sample_date',
                'period_bucket': 'period', 'next_number': 'next_number'}


class InvalidForm(ValueError):
    def __init__(self, field):
        self.field = field
        super().__init__(field)


def whole_text(value, field, *, positive=False, maximum=None):
    """Keep arbitrary serials as strings, never browser/Python floating point."""
    value = str(value or '').strip()
    if not re.fullmatch('[0-9]+', value) or positive and not value.strip('0'):
        raise InvalidForm(field)
    if maximum is not None:
        significant = value.lstrip('0') or '0'
        if len(significant) > len(str(maximum)) or int(significant) > maximum:
            raise InvalidForm(field)
        return int(significant)
    return value


def configuration(controls, target, *, allow_unbound=False):
    name = controls['name'].value or ''
    if not name.strip():
        raise InvalidForm('name')
    pattern = controls['pattern'].value or ''
    if not pattern:
        raise InvalidForm('pattern')
    primary = target.get('primary') if target['mode'] == 'primary' else None
    owner = target.get('type') if target['mode'] == 'specific' or target['applies_to']=='type' else None
    field = target.get('field') if target['mode'] == 'specific' else None
    unbound = allow_unbound and not primary and not field and owner is None and not controls['enabled'].value
    if not unbound and (target['mode'] == 'specific' or target['applies_to']=='type') and not owner:
        raise InvalidForm('type_id')
    if not unbound and (not target.get('ready') or not primary and not field):
        raise InvalidForm('field_id')
    numbered = has_serial(pattern)
    padding = str(controls['padding_width'].value or '').strip() if numbered else ''
    return dict(name=name, kind=target['kind'], primary_field=primary,
        applies_to='type' if target['mode']=='specific' else target['applies_to'],
        type_id=owner['id'] if owner else None, field_id=field['id'] if field else None,
        pattern=pattern, start=whole_text(controls['start'].value, 'start') if numbered else '1',
        increment=whole_text(controls['increment'].value, 'increment', positive=True) if numbered else '1',
        scope=controls['scope'].value if numbered else 'generator',
        reset_frequency=controls['reset_frequency'].value if numbered else 'never',
        padding_width=whole_text(padding, 'padding_width', maximum=2_147_483_647) if padding else None,
        max_code_length=whole_text(controls['max_code_length'].value, 'max_code_length',
                                  positive=True, maximum=2_147_483_647),
        enabled=bool(controls['enabled'].value))


def has_serial(pattern):
    return any(match[0] == '{SERIAL}' for match in re.finditer(r"\{\{|\}\}|\{SERIAL\}", pattern or ""))


def source_tokens(pattern):
    # Skip escaped braces just as the server parser does. Validation is server-side.
    return list(dict.fromkeys(match[1] for match in re.finditer(
        r"\{\{|\}\}|\{((?:PRIMARY|TYPE)\.[\w]+)\}", pattern or "") if match[1]))


def insert_at_caret(element_id, token_expression):
    return f"""() => {{
        const input = getHtmlElement({element_id});
        if (!input || input.disabled || input.readOnly) return;
        const start = input.dataset.hadCaret ? input.selectionStart : input.value.length;
        const end = input.dataset.hadCaret ? input.selectionEnd : start;
        input.focus();
        input.setRangeText('{{' + ({token_expression}) + '}}', start, end, 'end');
        input.dispatchEvent(new Event('input', {{bubbles: true}}));
    }}"""


def column(name, title, direction, sortable=False):
    return dict(name=name, field=name, label=t(title),
                align='right' if direction() == 'rtl' else 'left', sortable=sortable)


def target_label(row):
    snapshot = row.get('target_snapshot') or {}
    if row.get('status') == 'retired':
        row = {**row, **snapshot}
    field = (render_message_plain(PRIMARY_LABELS[row['primary_field']]) if row.get('primary_field')
             else snapshot.get('field_name') or t('unbound'))
    applies_to = row.get('applies_to') or ('type' if row.get('type_id') else 'all')
    owner = snapshot.get('type_name') if applies_to=='type' else t(APPLIES_TO[applies_to]) if row.get('primary_field') else ''
    return ' · '.join(part for part in (render_message_plain(KINDS[row['kind']]), field, owner) if part)


def form_error(error, on_error):
    if isinstance(error, InvalidForm):
        return t('invalid_field', field=t(FIELD_LABELS.get(error.field, 'field'))) + ' ' + t('required')
    message = on_error(error)
    detail = getattr(error, 'detail', None)
    if isinstance(detail, dict) and detail.get('field') in FIELD_LABELS:
        message += ' ' + t('invalid_field', field=t(FIELD_LABELS[detail['field']]))
    return message


async def edit_generator(*, api, row, active, on_error, bind_relationship,
                         direction, on_saved, render_history=None, can_audit=lambda: False):
    """Three mockup tabs, using authoritative unsaved server simulations."""
    creating = row is None
    initial = row or {}
    snapshot = initial.get('target_snapshot') or {}
    target = dict(kind=initial.get('kind', 'record'), mode='specific' if initial.get('field_id') else 'primary',
        applies_to=initial.get('applies_to') or ('type' if initial.get('type_id') else 'all'),
        primary=initial.get('primary_field', 'record_number' if creating else None),
        type=({'id': initial['type_id'], 'name': snapshot.get('type_name') or str(initial['type_id'])}
              if initial.get('type_id') else None),
        field=({'id': initial['field_id'], 'name': snapshot.get('field_name') or str(initial['field_id'])}
               if initial.get('field_id') else None), ready=False, revision=0)
    state = dict(busy=False, stale=False, preview_revision=0, preview_requested=False, timer=None)
    controls, sample_controls, source_hosts = {}, {}, {}
    sample_sources = {"A": {}, "B": {}}
    # Immutable primary-key catalogue snapshot: this dialog/kind only, no
    # language or identity data; failed loads are not retained. Reopening or
    # explicitly reloading the form reads it again. Generator settings are fresh.
    primary_catalogue = {}
    dialog = ui.dialog()
    with dialog, ui.card().classes('application-settings-page w-full overflow-hidden gap-3').style(DIALOG_SIZE) as card:
        with ui.row().classes('w-full items-center gap-2'):
            ui.label(t('new' if creating else 'edit')).classes('text-xl font-semibold grow')
            if row:
                ui.label(t('generator_identity', identity=row['id'])).classes('text-sm text-slate-500')
            ui.button(icon='close', on_click=dialog.close).props('flat round dense').tooltip(t('cancel'))
        with ui.row().classes('w-full items-center gap-3'):
            controls['name'] = ui.input(t('name'), value=initial.get('name', '')).props('outlined dense').classes('flex-1 min-w-0')
            controls['enabled'] = ui.checkbox(t('enabled'), value=initial.get('enabled', True)).classes('shrink-0 font-semibold')
        pattern_warning = ui.label('').props('role=status').classes('text-sm text-amber-800')
        with ui.tabs().props('no-caps outside-arrows mobile-arrows').classes('w-full') as tabs:
            ui.tab('settings', label=t('settings'))
            ui.tab('preview', label=t('preview_tab'))
            ui.tab('history', label=t('history'))
        with ui.scroll_area().classes('w-full flex-1 min-h-0'):
            with ui.tab_panels(tabs, value='settings').classes('w-full p-0'):
                with ui.tab_panel('settings').classes('p-0 gap-3'):
                    ui.label(t('future_help')).classes('text-sm text-slate-600')
                    with ui.row().classes('w-full gap-3 items-center'):
                        kind = ui.select({k: render_message_plain(v) for k, v in KINDS.items()},
                                         value=target['kind'], label=t('resource')).props('outlined dense').classes('grow')
                        mode = ui.select({'primary': t('primary'), 'specific': t('specific')},
                                         value=target['mode'], label=t('metadata')).props('outlined dense').classes('grow')
                    target_host = ui.column().classes('w-full gap-2')
                    controls['pattern'] = ui.input(t('pattern'), value=initial.get('pattern', '{SERIAL}')).props(
                        'outlined dense input-style="direction:ltr; unicode-bidi:isolate"').classes('w-full')
                    with ui.row().classes('w-full gap-2 items-center'):
                        token = ui.select({key: t(value) for key, value in TOKENS.items()}, value='SERIAL',
                                          label=t('placeholder')).props('outlined dense').classes('grow')
                        pattern = controls['pattern']
                        # The native input retains its selection while the picker or button has focus.
                        pattern.on('focus', js_handler='e => { e.target.dataset.hadCaret = "1" }')
                        token.on('update:model-value', js_handler=f'''option => {{
                            getHtmlElement({pattern.id}).dataset.placeholder = option.label.startsWith('{{')
                                ? option.label.slice(1, option.label.indexOf('}}')) : {json.dumps(list(TOKENS))}[option.value];
                        }}''')
                        ui.button(t('insert'), icon='add').props('outline no-caps').on(
                            'click', js_handler=insert_at_caret(pattern.id, "input.dataset.placeholder || 'SERIAL'"))
                        source_button = ui.button(t('insert_type_source'), icon='add', on_click=lambda: browse_source()).props('outline no-caps')
                        source_button.set_visibility(False)
                    ui.label(t('pattern_help')).classes('text-xs text-slate-500')
                    with ui.column().classes('w-full gap-2') as serial_settings:
                        heading = ui.label(t('serial_settings', placeholder='{SERIAL}')).classes('text-base font-semibold')
                        serial_settings.props(f'role=group aria-labelledby=c{heading.id}')
                        with ui.grid(columns='repeat(auto-fit,minmax(min(100%,260px),1fr))').classes('w-full gap-3'):
                            controls['scope'] = ui.select({k: t(v) for k, v in SCOPES.items()}, value=initial.get('scope', 'generator'),
                                                          label=t('scope')).props('outlined dense').classes('w-full')
                            controls['reset_frequency'] = ui.select({k: t(v) for k, v in RESETS.items()},
                                value=initial.get('reset_frequency', 'never'), label=t('reset')).props('outlined dense').classes('w-full')
                            controls['start'] = ui.input(t('start'), value=str(initial.get('start', '1'))).props(
                                'outlined dense inputmode=numeric').classes('w-full')
                            controls['increment'] = ui.input(t('increment'), value=str(initial.get('increment', '1'))).props(
                                'outlined dense inputmode=numeric').classes('w-full')
                            controls['padding_width'] = ui.input(t('padding'),
                                value='' if initial.get('padding_width') is None else str(initial['padding_width'])).props(
                                'outlined dense inputmode=numeric').classes('w-full')
                        for key in ('start_help', 'padding_help', 'scope_help', 'reset_help'):
                            ui.label(t(key)).classes('text-xs text-slate-500')
                    controls['max_code_length'] = ui.input(t('maximum'), value=str(initial.get('max_code_length', ''))).props(
                        'outlined dense inputmode=numeric').classes('w-full')
                    ui.label(t('maximum_help')).classes('text-xs text-slate-500')
                    capacity = ui.label('').classes('text-xs text-slate-500')
                    target_retry = ui.button(render_message_plain('settings.action.retry'), icon='refresh',
                        on_click=lambda:build_targets()).props('outline dense no-caps')
                    target_retry.set_visibility(False)
                with ui.tab_panel('preview').classes('p-0 gap-3'):
                    ui.label(t('simulation_help')).classes('text-sm text-slate-600')
                    with ui.row().classes('w-full gap-3 items-center'):
                        scenario = ui.select({}, value=None, label=t('scenario')).props('outlined dense').classes('grow')
                        sample_date = ui.input(t('sample_date'), value=date.today().isoformat()).props('outlined dense type=date')
                        preview_button = ui.button(t('preview'), icon='preview').props('outline no-caps')
                    with ui.grid(columns='repeat(auto-fit,minmax(min(100%,260px),1fr))').classes('w-full gap-4'):
                        for identity, title in (('A', 'context_a'), ('B', 'context_b')):
                            with ui.column().classes('w-full gap-2'):
                                ui.label(t(title)).classes('font-semibold')
                                sample_controls[identity] = {
                                    key: ui.input(t(text), value=f'{prefix}-{identity}').props('outlined dense').classes('w-full')
                                    for key, (text, prefix) in SAMPLES.items()}
                                source_hosts[identity] = ui.column().classes('w-full gap-2')
                    preview_status = ui.label(t('preview_prompt')).props('role=status').classes('text-sm text-slate-500')
                    warning = ui.label('').props('role=status').classes('text-sm text-amber-800')
                    timezone = ui.label('').classes('text-xs text-slate-500')
                    preview_table = ui.table(columns=[
                        column('date', 'sample_date', direction), column('scope_label', 'scope', direction),
                        column('value', 'sample_code', direction), column('characters', 'characters', direction),
                        column('reset_label', 'reset_marker', direction)],
                        rows=[], row_key='position').props('flat bordered separator=horizontal hide-bottom wrap-cells').classes('erms-page-table w-full')
                    with ui.expansion(t('occupied_title'), icon='info').classes('w-full') as occupied:
                        occupied_text = ui.label('').classes('text-sm')
                    occupied.set_visibility(False)
                with ui.tab_panel('history').classes('p-0 gap-3'):
                    history_host = ui.column().classes('w-full gap-3')
        controls['reason'] = ui.textarea(t('reason_create' if creating else 'reason_edit')).props('outlined dense rows=2').classes('w-full')
        feedback = ui.label('').props('role=alert').classes('text-negative text-sm')
        with ui.row().classes('w-full justify-end items-center gap-2'):
            reload_button = ui.button(t('reload')).props('outline no-caps').tooltip(t('reload_help'))
            reload_button.set_visibility(False)
            cancel = ui.button(t('cancel'), on_click=dialog.close).props('flat no-caps')
            save_button = ui.button(t('save'), icon='save').props('unelevated no-caps')
    dialog.open()

    def live():
        return active() and dialog.value and not target_host.is_deleted

    def scenario_options():
        choices = {key: t(key) for key in ('same_scope', 'year_transition', 'month_transition', 'different_scopes')}
        if controls['scope'].value != 'generator' and controls['reset_frequency'].value != 'never':
            choices['combined'] = t('combined')
        return choices

    async def browse_source():
        owner = target.get('type')
        if not owner or not target['ready']:
            return
        revision = target['revision']
        params = {'kind': target['kind'], 'type_id': owner['id']}
        if target.get('field'):
            params['exclude'] = target['field']['id']
        try:
            field = await pick(api, BASE + '/targets/fields', t('specific'), params=params)
            if field and live() and revision == target['revision']:
                await ui.run_javascript('(' + insert_at_caret(pattern.id, json.dumps('TYPE.' + field['code'])) + ')()')
        except ApiError as error:
            target_error(error)

    def update_capacity():
        options = {key: t(value) for key, value in TOKENS.items()}
        for item in primary_catalogue.get(target['kind'], {}).get('items', []):
            key = item['key']
            if target['mode'] == 'primary' and target['primary'] == key:
                continue
            code = 'PRIMARY.' + key.upper()
            options[code] = '{' + code + '} · ' + render_message_plain(PRIMARY_LABELS[key])
        if token.options != options:
            selected = token.value if token.value in options else 'SERIAL'
            if selected != token.value:
                ui.run_javascript(f'getHtmlElement({pattern.id}).dataset.placeholder = {json.dumps(selected)}')
            token.set_options(options, value=selected)
        source_button.set_visibility(bool(target.get('type')) and target['ready'])
        maximum = ((target.get('field') or {}).get('max_length') if target['mode'] == 'specific' else
                   200 if target.get('primary') in {'assigned_location', 'current_location'} else None)
        capacity.text = t('capacity', maximum=maximum) if maximum is not None else ''

    def changed(*_):
        if not live():
            return
        serial_settings.set_visibility(has_serial(pattern.value))
        tokens = source_tokens(pattern.value)
        for identity, inputs in sample_sources.items():
            if list(inputs) == tokens:
                continue
            values = {key: control.value for key, control in inputs.items()}
            source_hosts[identity].clear()
            inputs.clear()
            with source_hosts[identity]:
                for key in tokens:
                    control = ui.input('{' + key + '}', value=values.get(key, identity)).props('outlined dense').classes('w-full')
                    control.on_value_change(changed)
                    inputs[key] = control
        state['preview_revision'] += 1
        if state['timer']:
            state['timer'].active = False
        options = scenario_options()
        selected = scenario.value if scenario.value in options else 'same_scope'
        if scenario.options != options or scenario.value != selected:
            scenario.set_options(options, value=selected)
        preview_table.rows = []
        preview_table.update()
        preview_button.props(remove='loading')
        occupied.set_visibility(False)
        warning.text = timezone.text = ''
        pattern_warning.text = ''
        if not state['stale']:
            feedback.text = ''
        preview_status.text = t('preview_stale' if state['preview_requested'] else 'preview_prompt')
        if state['preview_requested'] and not state['busy']:
            state['timer'] = ui.timer(.35, lambda: preview_now(automatic=True), once=True)

    def target_error(error):
        if live():
            feedback.text = on_error(error)
            target_retry.set_visibility(True)

    async def build_targets():
        target['revision'] += 1
        revision = target['revision']
        target['ready'] = False
        target_host.clear()
        with target_host:
            ui.spinner(size='sm')
        try:
            captured_kind = target['kind']
            pending = []
            if captured_kind not in primary_catalogue:
                pending.append(('primary', api.request('GET', BASE + '/targets/primary', params={'kind': captured_kind})))
            if (target.get('type') or {}).get('_unresolved'):
                pending.append(('type', api.request('GET', BASE + '/targets/types', params={
                    'kind': captured_kind, 'selected': target['type']['id'], 'limit': 1})))
            if target.get('field') and 'max_length' not in target['field']:
                pending.append(('field', api.request('GET', BASE + '/targets/fields', params={
                    'kind': captured_kind, 'type_id': target['type']['id'],
                    'selected': target['field']['id'], 'limit': 1})))
            results = await asyncio.gather(*(call for _, call in pending))
        except ApiError as error:
            if live() and revision==target['revision']:
                target_host.clear()
                target_error(error)
            return
        if not live() or revision != target['revision']:
            return
        for (name,_), result in zip(pending,results):
            if name == 'primary':
                primary_catalogue[captured_kind] = result
            elif name == 'type':
                target['type'] = next((item for item in result['items'] if item['id']==target['type']['id']),None)
            else:
                target['field'] = next((item for item in result['items'] if item['id']==target['field']['id']),None)
        primary = primary_catalogue[captured_kind]
        target_host.clear()
        with target_host:
            if target['mode'] == 'primary':
                selector = ui.select({item['key']: render_message_plain(PRIMARY_LABELS[item['key']])
                    for item in primary['items']}, value=target.get('primary'), label=t('field')).props('outlined dense clearable').classes('w-full')
                def primary_changed(event):
                    target['primary'] = event.value
                    update_capacity(); changed()
                selector.on_value_change(primary_changed)
                with ui.dialog() as guide, ui.card().props(f'dir={direction()}').classes('w-full max-w-md gap-3'):
                    heading = ui.label(t('precedence_title')).classes('text-lg font-semibold')
                    guide.props['aria-labelledby'] = f'c{heading.id}'
                    ui.label(t('precedence_rule'))
                    ui.label(t('precedence_examples'))
                    ui.button(t('close'), on_click=guide.close).props('flat no-caps').classes('self-end')
                with ui.row().classes('w-full items-center no-wrap gap-2'):
                    applicability = ui.select({key: t(label) for key, label in APPLIES_TO.items()},
                        value=target['applies_to'], label=t('applies_to')).props('outlined dense').classes('grow min-w-0')
                    info = ui.button(icon='info_outline', on_click=guide.open).props('flat round dense aria-haspopup=dialog')
                    info.props['aria-label'] = t('precedence_title')
                    info.tooltip(t('precedence_title'))
                async def applicability_changed(event):
                    target['applies_to'] = event.value
                    if target['applies_to']!='type':
                        target['type'] = None
                    await build_targets()
                    changed()
                applicability.on_value_change(applicability_changed)
            if target['mode'] == 'specific' or target['applies_to']=='type':
                def current():
                    return live() and revision == target['revision']
                owner = target.get('type')
                selections = dict(type=0,field=0)
                type_rows = {owner['id']:owner} if owner and not owner.get('_unresolved') else {}
                type_control = relationship_select(t('type'), {owner['id']: owner['name']} if owner else {},
                                                   value=owner['id'] if owner else None, remote=True)
                async def type_page(query):
                    result = await api.request('GET', BASE + '/targets/types', params={
                        'kind': target['kind'], 'q': query, 'limit': 25, 'offset': 0})
                    if current():
                        retained = target.get('type')
                        type_rows.clear()
                        type_rows.update({v['id']:v for v in result['items']})
                        if retained:type_rows[retained['id']]=retained
                    return result
                async def selected_type(identity):
                    if identity in type_rows:
                        return type_rows[identity]
                    page = await api.request('GET', BASE + '/targets/types', params={
                        'kind': target['kind'], 'selected': identity, 'limit': 1})
                    selected = next((v for v in page['items'] if v['id'] == identity), None)
                    if selected is None:
                        raise ApiError(404,t('unbound'))
                    return selected
                bind_relationship(type_control, 'resource-types', ('name',), ('name',),
                    page_loader=type_page, selected_loader=selected_type, active=current)
                async def choose_type(event):
                    if not current() or event.value == (target.get('type') or {}).get('id'):
                        return
                    selections['type'] += 1
                    request = selections['type']
                    target['ready'], target['field'] = False, None
                    target['type'] = ({'id':event.value,'name':type_control.options.get(event.value,str(event.value)),'_unresolved':True}
                                      if event.value else None)
                    changed()
                    try:
                        selected = await selected_type(event.value) if event.value else None
                    except ApiError as error:
                        if current() and request==selections['type']:target_error(error)
                        return
                    if not current() or request!=selections['type']:
                        return
                    target['type'], target['field'] = selected, None
                    await build_targets()
                    changed()
                type_control.on_value_change(choose_type)
                async def browse_type():
                    try:
                        selected = await pick(api, BASE + '/targets/types', t('type'), params={'kind': target['kind']})
                    except ApiError as error:
                        target_error(error)
                        return
                    if selected and current():
                        target['type'], target['field'] = selected, None
                        await build_targets()
                        changed()
                ui.button(render_message_plain('settings.action.browse'), icon='search', on_click=browse_type).props('outline dense no-caps')
                if target['mode'] == 'specific' and owner:
                    selected = target.get('field')
                    field_rows = {selected['id']:selected} if selected else {}
                    field_control = relationship_select(t('field'), {selected['id']: selected['name']} if selected else {},
                        value=selected['id'] if selected else None, remote=True)
                    params = {'kind': target['kind'], 'type_id': owner['id']}
                    async def field_page(query):
                        result = await api.request('GET', BASE + '/targets/fields', params={**params, 'q': query, 'limit': 25})
                        if current():
                            retained = target.get('field')
                            field_rows.clear()
                            field_rows.update({v['id']:v for v in result['items']})
                            if retained:field_rows[retained['id']]=retained
                        return result
                    async def selected_field(identity):
                        if identity in field_rows:
                            return field_rows[identity]
                        page = await api.request('GET', BASE + '/targets/fields', params={**params, 'selected': identity, 'limit': 1})
                        selected = next((v for v in page['items'] if v['id'] == identity), None)
                        if selected is None:
                            raise ApiError(404,t('unbound'))
                        return selected
                    bind_relationship(field_control, 'resource-type-fields', ('name',), ('name',),
                        page_loader=field_page, selected_loader=selected_field, active=current)
                    async def choose_field(event):
                        if not current():
                            return
                        selections['field'] += 1
                        request = selections['field']
                        target['ready'] = False
                        target['field'] = ({'id':event.value,'name':field_control.options.get(event.value,str(event.value))}
                                           if event.value else None)
                        changed()
                        try:
                            selected = await selected_field(event.value) if event.value else None
                        except ApiError as error:
                            if current() and request==selections['field']:target_error(error)
                            return
                        if current() and request==selections['field']:
                            target['field'] = selected
                            target['ready'] = True
                            update_capacity(); changed()
                    field_control.on_value_change(choose_field)
                    async def browse_field():
                        try:
                            selected = await pick(api, BASE + '/targets/fields', t('field'), params=params)
                        except ApiError as error:
                            target_error(error)
                            return
                        if selected and current():
                            target['field'] = selected
                            field_rows.clear()
                            field_rows[selected['id']]=selected
                            field_control.set_options({selected['id']: selected['name']}, value=selected['id'])
                            update_capacity(); changed()
                    ui.button(render_message_plain('settings.action.browse'), icon='search', on_click=browse_field).props('outline dense no-caps')
        target['ready'] = True
        target_retry.set_visibility(False)
        update_capacity()

    async def context_changed(*_):
        target.update(kind=kind.value, mode=mode.value, type=None, field=None,
                      applies_to='type' if mode.value=='specific' else target['applies_to'], primary=
                      ('record_number' if kind.value == 'record' else 'aggregation_number') if mode.value == 'primary' else None)
        changed()
        await build_targets()
    kind.on_value_change(context_changed)
    mode.on_value_change(context_changed)
    for control in [*(control for name,control in controls.items() if name!='reason'), sample_date, scenario,
                    *(c for group in sample_controls.values() for c in group.values())]:
        control.on_value_change(changed)
    changed()

    async def preview_now(*_, automatic=False):
        if not live() or state['busy']:
            return
        state['preview_requested'] = True
        state['preview_revision'] += 1
        revision = state['preview_revision']
        preview_table.rows = []; preview_table.update(); occupied.set_visibility(False)
        preview_button.props('loading')
        try:
            body = dict(configuration=configuration(controls, target), scenario=scenario.value,
                        sample_date=sample_date.value,
                        context_a={k: c.value or None for k, c in sample_controls['A'].items()},
                        context_b={k: c.value or None for k, c in sample_controls['B'].items()})
            for identity, inputs in sample_sources.items():
                if inputs:
                    body['context_' + identity.lower()]['source_values'] = {key: control.value for key, control in inputs.items()}
            if row:
                body['generator_id'] = row['id']
            preview_status.text = t('preview_loading')
            result = await api.request('POST', BASE + '/preview', json=body, _cancellable_read=True)
            if not live() or revision != state['preview_revision']:
                return
            preview_table.rows = [{**item, 'position': index,
                'scope_label': t('scope_generator') if item['scope_kind'] == 'generator' else t('scope_a' if item['scope_id'] == 1 else 'scope_b'),
                'characters': len(item['value']), 'reset_label': t('reset_marker') if item['reset'] else ''}
                for index, item in enumerate(result['items'], 1)]
            preview_table.update()
            preview_status.text = ''
            timezone.text = t('timezone', timezone=result['working_timezone'])
            warning.text = t('yy_warning') if 'two_digit_year_repeats' in result.get('warnings', []) else ''
            pattern_warning.text = t('independent_pattern') if 'independent_number_pattern' in result.get('warnings', []) else ''
            unique = has_serial(pattern.value) and body['configuration']['primary_field'] in {'record_number', 'aggregation_number'}
            occupied.set_visibility(unique)
            if unique:
                occupied_text.text = t('occupied_help', occupied=result['items'][0]['value'], next=result['items'][1]['value'])
        except (InvalidForm, ApiError) as error:
            if live() and revision == state['preview_revision']:
                preview_status.text = form_error(error, on_error)
        finally:
            if live() and revision == state['preview_revision']:
                preview_button.props(remove='loading')
    preview_button.on_click(preview_now)

    def freeze(value):
        state['busy'] = value
        state['preview_revision'] += 1
        preview_button.props(remove='loading')
        if value:
            dialog.props('persistent')
            state['frozen'] = [(element,element.enabled) for element in card.descendants()
                               if hasattr(element,'set_enabled')]
            for element,_ in state['frozen']:element.disable()
            save_button.props('loading')
        else:
            dialog.props(remove='persistent')
            for element,enabled in state.get('frozen',[]):
                if not element.is_deleted:element.set_enabled(enabled)
            save_button.props(remove='loading')

    async def save():
        if not live() or state['busy'] or state['stale']:
            return
        try:
            payload = configuration(controls, target, allow_unbound=not creating)
            reason = controls['reason'].value or ''
            if not creating and not reason.strip():
                raise InvalidForm('reason')
        except InvalidForm as error:
            feedback.text = form_error(error, on_error)
            tabs.value = 'settings'
            return
        freeze(True)
        try:
            headers = {'X-Change-Reason': reason} if reason.strip() else {}
            if row:
                headers['If-Match'] = str(row['version'])
            result = await api.request('POST' if creating else 'PUT', BASE + ('' if creating else f"/{row['id']}"),
                                       json=payload, headers=headers)
            if not live():
                return
            dialog.close()
            if active():
                ui.notify(t('saved'), color='positive')
                if 'independent_number_pattern' in result.get('warnings', []):
                    ui.notify(t('independent_pattern'), color='warning', timeout=10000)
                await on_saved()
        except ApiError as error:
            if live():
                if error.status_code == 412:
                    state['stale'] = True
                    feedback.text = t('conflict')
                    reload_button.set_visibility(True)
                else:
                    feedback.text = form_error(error, on_error)
        finally:
            if live():
                freeze(False)
                save_button.set_enabled(not state['stale'])
    save_button.on_click(save)

    async def reload_saved():
        if not live() or not row or state['busy']:
            return
        try:
            fresh = await api.request('GET', f"{BASE}/{row['id']}")
        except ApiError as error:
            feedback.text = on_error(error)
            return
        if live():
            dialog.close()
            await edit_generator(api=api, row=fresh, active=active, on_error=on_error,
                bind_relationship=bind_relationship, direction=direction, on_saved=on_saved,
                render_history=render_history, can_audit=can_audit)
    reload_button.on_click(reload_saved)
    if row:
        load_history = await generator_history(api=api, row=row, host=history_host, active=live, on_error=on_error,
                                               render_history=render_history, allowed=can_audit)
        async def history_selected(event):
            if event.value=='history' and load_history is not None and live():
                await load_history()
        tabs.on_value_change(history_selected)
    else:
        with history_host:
            ui.label(t('history_new')).classes('text-sm text-slate-500')
    await build_targets()
    if 'independent_number_pattern' in initial.get('warnings', []):
        pattern_warning.text = t('independent_pattern')
    # Test callers and view owners receive only this dialog's ephemeral state.
    return dict(dialog=dialog, controls=controls, target=target, state=state,
                preview=preview_now, table=preview_table, save=save, tabs=tabs,
                save_button=save_button, feedback=feedback, scenario=scenario,
                sample_date=sample_date, sample_controls=sample_controls)


async def generator_history(*, api, row, host, active, on_error, render_history, allowed):
    """Reuse the shared immutable timeline; no audit privilege is inferred."""
    with host:
        if not allowed() or render_history is None:
            ui.label(t('history_denied')).classes('text-sm text-slate-500')
            return None
        state = dict(offset=0, revision=0, loaded=False, more=False)
        with ui.row().classes('w-full gap-2 items-center justify-end'):
            refresh = ui.button(t('refresh'), icon='refresh').props('outline dense no-caps')
            previous = ui.button(render_message_plain('relationships.ui.previous')).props('flat dense no-caps')
            following = ui.button(render_message_plain('relationships.ui.next')).props('flat dense no-caps')
        feedback = ui.label('').props('role=status').classes('text-sm text-slate-500')
        timeline = ui.column().classes('w-full gap-2')
    previous.disable(); following.disable()

    async def load(delta=0):
        if not active() or not allowed():
            return
        state['offset'] = max(0, state['offset'] + delta * 25)
        state['revision'] += 1
        revision = state['revision']
        refresh.disable(); previous.disable(); following.disable()
        try:
            events = await api.history('code-generators', row['id'], limit=26, offset=state['offset'])
            if not active() or revision != state['revision'] or not allowed():
                return
            state['loaded'], state['more'] = True, len(events) > 25
            render_history([{**event, '_current_entity': row} for event in events[:25]], timeline)
            feedback.text = ''
        except ApiError as error:
            if active() and revision == state['revision']:
                feedback.text = on_error(error)
        finally:
            if active() and revision == state['revision']:
                refresh.enable()
                previous.set_enabled(state['offset'] > 0)
                following.set_enabled(state['more'])
    refresh.on_click(lambda: load())
    previous.on_click(lambda: load(-1))
    following.on_click(lambda: load(1))
    return load


async def counter_dialog(*, api, row, active, on_error, direction, bind_relationship,
                         scope_browsers, working_timezone):
    scope, reset = row['scope'], row['reset_frequency']
    today = datetime.now(working_zone(working_timezone)).date()
    state = dict(loaded=None, revision=0, busy=False)
    selector = period = browse = history = None
    resource_fields = {
        'role': ('roles', 'webui.open_editor.select.create_for_ab95b7b7', ('code', 'name'), 'badge'),
        'classification': ('classifications', 'entity_metadata.field.classification', ('code', 'title'), 'schema'),
        'parent_aggregation': ('aggregations', 'entity_metadata.field.parent_aggregation', ('aggregation_number', 'title'), 'folder'),
        'org_unit': ('org-units', 'entity_metadata.field.organization_unit', ('code', 'name'), 'corporate_fare'),
    }
    dialog = ui.dialog()

    def live():
        return active() and dialog.value and not card.is_deleted

    context_controls = {}
    source_controls = {}

    def relationship_field(kind):
        resource, label, fields, icon = resource_fields[kind]
        control = relationship_select(render_message_plain(label), {}, remote=True, icon=icon)
        control.classes(remove='w-full', add='grow min-w-48').props('dense')
        search_fields = ('code','title','description','keywords') if kind == 'classification' else fields
        bind_relationship(control, resource, search_fields, fields,
                          eligible_classifications=kind == 'classification', active=live)
        browse_button = None
        if kind in scope_browsers:
            browse_button = ui.button(render_message_plain('settings.action.browse'), icon='account_tree',
                on_click=lambda:scope_browsers[kind](control)).props('outline dense no-caps')
        return control, browse_button

    def display_preview(preview):
        fields = preview['fields']
        if list(context_controls) != fields:
            context_host.clear()
            context_controls.clear()
            with context_host:
                for field in fields:
                    with ui.row().classes('w-full items-center gap-2'):
                        control, button = relationship_field(field)
                    control.on_value_change(changed)
                    context_controls[field] = (control, button)
        tokens = preview.get('source_tokens', [])
        if list(source_controls) != tokens:
            sources_host.clear()
            source_controls.clear()
            with sources_host:
                for key in tokens:
                    control = ui.input('{' + key + '}').props('outlined dense debounce=300').classes('w-full')
                    control.on_value_change(changed)
                    source_controls[key] = control
        sources_host.set_visibility(bool(tokens))
        context_host.set_visibility(bool(fields))
        code = preview['code']
        code_value.text = code or ''
        code_value.set_visibility(code is not None)
        note = ''
        if preview.get('error'):
            note = on_error(ApiError(422, preview['error']))
        elif preview.get('issue') == 'context_mismatch':
            note = t('context_mismatch')
        elif code is None:
            note = t('choose_code_context')
        elif preview.get('date'):
            note = t('code_date', date=format_local_date(preview['date'], current_locale_context()[0]))
        if preview.get('available_serial'):
            note = ' '.join(filter(None, (note, t('available_serial', serial=preview['available_serial']))))
        code_note.text = note
        code_note.set_visibility(bool(note))
        preview_host.set_visibility(True)

    def selection():
        identity = selector.value if selector is not None else 0
        if identity is None:
            return None
        bucket = date.min
        if period is not None:
            value = period.value or ''
            if reset == 'yearly':
                value += '-01'
            try:
                bucket = date.fromisoformat(value + '-01')
            except ValueError:
                raise InvalidForm('period_bucket') from None
        return dict(scope_kind=scope, scope_id=identity, reset_frequency=reset, period_bucket=bucket.isoformat())

    def show_feedback(message):
        feedback.text = message
        feedback.set_visibility(bool(message))

    async def load():
        if not live() or state['busy']:
            return
        state['revision'] += 1
        revision = state['revision']
        state['loaded'] = None
        save.disable()
        retry.set_visibility(False)
        current_next.set_visibility(False)
        preview_host.set_visibility(False)
        show_feedback('')
        try:
            key = selection()
            if key is None:
                context_host.set_visibility(False)
                sources_host.set_visibility(False)
                current_next.text = t('choose_counter_item')
                current_next.set_visibility(True)
                return
            current_next.text = render_message_plain('webui.render_collection_status.label.loading_9be967d2')
            current_next.set_visibility(True)
            context = {field + '_id':control.value for field,(control,_) in context_controls.items()
                       if control.value is not None}
            path = f"{BASE}/{row['id']}/counter"
            if source_controls:
                result = await api.request('POST', path + '/preview', _cancellable_read=True, json={
                    **key, **context, 'source_values': {k: control.value for k, control in source_controls.items()}})
            else:
                result = await api.request('GET', path, params={**key, 'include_code': True, **context})
            if not live() or revision != state['revision']:
                return
            state['loaded'] = dict(key=key, version=result['version'], number=result['next_number'])
            current_next.text = t('next_number') + ' · ' + result['next_number']
            display_preview(result['preview'])
            adjustments.set_visibility(True)
            save.enable()
        except InvalidForm:
            show_feedback(t('enter_year' if reset == 'yearly' else 'enter_month'))
        except ApiError as error:
            if live() and revision == state['revision']:
                current_next.set_visibility(False)
                retry.set_visibility(True)
                show_feedback(on_error(error))

    async def changed():
        if not live() or state['busy']:
            return
        desired.value = ''
        reason.value = ''
        adjustments.close()
        adjustments.set_visibility(False)
        if history is not None:
            history.close()
            history.set_visibility(selector is None or selector.value is not None)
            page.revision += 1
            page.table.rows = []
        await load()

    async def apply():
        loaded = state['loaded']
        if not live() or state['busy'] or loaded is None or not adjustments.value:
            return
        try:
            if selection() != loaded['key']:
                return
            value = whole_text(desired.value, 'next_number')
        except InvalidForm:
            show_feedback(t('enter_higher_number'))
            return
        if Decimal(value) <= Decimal(loaded['number']):
            show_feedback(t('enter_higher_number'))
            return
        if not (reason.value or '').strip():
            show_feedback(render_message_plain('code_generation.error.reason_required'))
            return
        state['busy'] = True
        editable = [control for control in (selector, browse, period, desired, reason, save, history) if control is not None]
        editable.extend(control for pair in context_controls.values() for control in pair if control is not None)
        editable.extend(source_controls.values())
        for control in editable:
            control.disable()
        show_feedback('')
        try:
            await api.request('POST', f"{BASE}/{row['id']}/counter/advance",
                json={**loaded['key'], 'next_number':value},
                headers={'If-Match':str(loaded['version']), 'X-Change-Reason':reason.value})
            if live():
                state['loaded'] = None
                preview_host.set_visibility(False)
                adjustments.close()
                desired.value = ''
                reason.value = ''
                ui.notify(t('adjusted'), color='positive')
                if history is not None and history.value:
                    await page.load()
        except ApiError as error:
            if live():
                state['loaded'] = None
                current_next.set_visibility(False)
                preview_host.set_visibility(False)
                show_feedback(t('counter_stale') if error.status_code == 412 else on_error(error))
                retry.set_visibility(True)
            return
        finally:
            state['busy'] = False
            if live():
                for control in editable:
                    control.enable()
                save.set_enabled(state['loaded'] is not None)
        if live():
            await load()

    with dialog, ui.card().classes('application-settings-page w-full gap-2 overflow-y-auto').style(DIALOG_WIDTH) as card:
        with ui.row().classes('w-full items-start no-wrap gap-2'):
            with ui.column().classes('grow min-w-0 gap-0'):
                ui.label(t('counters') + ' · ' + row['name']).classes('text-xl font-semibold break-words')
                summary = t(SCOPES[scope])
                if reset != 'never':
                    summary += ' · ' + t(RESETS[reset])
                ui.label(summary).classes('text-sm text-slate-600')
            ui.button(icon='close', on_click=dialog.close).props('flat round dense').tooltip(t('cancel'))
        if scope != 'generator' or reset != 'never':
            with ui.row().classes('w-full items-center gap-2'):
                if scope != 'generator':
                    selector, browse = relationship_field(scope)
                if reset == 'yearly':
                    period = ui.input(t('counter_year'), value=str(today.year)).props(
                        'outlined dense inputmode=numeric maxlength=4').classes('w-24')
                elif reset == 'monthly':
                    period = ui.input(t('counter_month'), value=today.isoformat()[:7]).props(
                        'outlined dense type=month').classes('w-44')
        current_next = ui.label('').props('role=status').classes('text-lg font-semibold break-all')
        current_next.set_visibility(False)
        context_host = ui.column().classes('w-full gap-2')
        context_host.set_visibility(False)
        sources_host = ui.column().classes('w-full gap-2')
        sources_host.set_visibility(False)
        with ui.column().classes('w-full gap-0') as preview_host:
            ui.label(t('next_code')).classes('text-sm text-slate-600')
            code_value = ui.label('').props('role=status dir=auto').classes('text-lg font-semibold whitespace-pre-wrap break-all')
            code_note = ui.label('').props('role=status').classes('text-sm text-slate-600')
        preview_host.set_visibility(False)
        with ui.expansion(t('change_next_number'), value=False).props('dense').classes('w-full') as adjustments:
            with ui.column().classes('w-full gap-2'):
                desired = ui.input(t('new_next_number')).props('outlined dense inputmode=numeric').classes('w-full')
                reason = ui.input(t('reason_edit')).props('outlined dense').classes('w-full')
                save = ui.button(t('set_next_number'), icon='save', on_click=apply).props('outline no-caps').classes('self-end')
        adjustments.set_visibility(False)
        feedback = ui.label('').props('role=alert').classes('text-negative text-sm')
        feedback.set_visibility(False)
        retry = ui.button(t('refresh'), icon='refresh', on_click=load).props('outline dense no-caps')
        retry.set_visibility(False)
        if reset != 'never':
            with ui.expansion(t('used_periods')).classes('w-full').props('dense') as history:
                async def fetch(p):
                    result = await api.request('GET', f"{BASE}/{row['id']}/counters", params={
                        'scope_kind':scope, 'scope_id':selector.value if selector is not None else 0,
                        'reset_frequency':reset, 'limit':p.size, 'offset':(p.page-1)*p.size})
                    for item in result['items']:
                        item['id'] = item['period_bucket']
                        item['display_period'] = item['period_bucket'][:4 if reset == 'yearly' else 7]
                    return result
                page = PageTable(columns=[column('display_period','counter_year' if reset == 'yearly' else 'counter_month',direction),
                    column('next_number','next_number',direction), column('actions','actions',direction)],
                    fetch=fetch, active=lambda:live() and history.value, on_error=on_error,
                    empty='', empty_text=lambda:t('no_used_periods'), wrap_cells=True)
                page.table.add_slot('body-cell-actions','<q-td :props="props"><q-btn flat dense icon="check" aria-label="'+escape(t('use_counter'))+
                    '" @click="$parent.$emit(\'choose-period\', props.row.id)"><q-tooltip>'+escape(t('use_counter'))+'</q-tooltip></q-btn></q-td>')
                def choose_period(event):
                    if live() and not state['busy']:
                        selected = next((item for item in page.table.rows if item['id'] == event.args), None)
                        if selected:
                            history.close()
                            period.value = selected['display_period']
                page.table.on('choose-period', choose_period)
            history.set_visibility(selector is None)
            async def show_periods(event):
                if live() and event.value:
                    await page.load(reset=True)
            history.on_value_change(show_periods)
        with ui.row().classes('w-full justify-end'):
            ui.button(t('close'), on_click=dialog.close).props('unelevated no-caps')
        for control in (selector, period):
            if control is not None:
                control.on_value_change(changed)
    dialog.open()
    await load()
    return dict(dialog=dialog, state=state, selector=selector, period=period, history=history,
                desired=desired, reason=reason, adjustments=adjustments, load=load, apply=apply)


def saved_counter_details(item):
    scope = item['scope_kind']
    classification = item.get('classification')
    scope_labels = {
        'classification': 'entity_metadata.field.classification',
        'org_unit': 'webui.open_editor.input.owning_organizational_unit_75aab41f',
        'parent_aggregation': 'entity_metadata.field.parent_aggregation',
    }
    def field(label, value, description=None):
        with ui.column().classes('min-w-0 gap-0'):
            ui.label(label).classes('text-sm text-slate-600')
            ui.label(value).props('dir=auto').classes('font-medium break-words')
            if description:
                ui.label(description).props('dir=auto').classes('break-words')

    with ui.row().classes('w-full items-start gap-x-6 gap-y-2 py-2'):
        if scope == 'generator':
            field(t('scope'), t('scope_generator'))
        elif classification:
            field(render_message_plain(scope_labels[scope]),
                  f"{classification['scheme_code']} / {classification['code']}", classification['title'])
        elif parent := item.get('parent_aggregation'):
            field(render_message_plain(scope_labels[scope]), parent['aggregation_number'], parent['title'])
        elif unit := item.get('org_unit'):
            field(render_message_plain(scope_labels[scope]), unit['code'], unit['name'])
        else:
            field(render_message_plain(scope_labels[scope]), f"#{item['scope_id']}")
        if item['reset_frequency'] == 'yearly':
            field(t('counter_year'), item['period_bucket'][:4])
        elif item['reset_frequency'] == 'monthly':
            field(t('counter_month'), item['period_bucket'][:7])
        if item['last_serial'] is not None:
            field(t('last_serial'), item['last_serial'])
        if item['forward_next'] is not None:
            field(t('next_number'), item['forward_next'])


async def retired_details(*, api, row, active, on_error, render_history, can_audit):
    dialog = ui.dialog()

    def live():
        return active() and dialog.value

    with dialog, ui.card().classes('application-settings-page bg-white w-full gap-2').style(DIALOG_WIDTH):
        ui.label(row['name'] + ' · ' + t('retired')).classes('text-lg font-semibold')
        ui.label(target_label(row))
        with ui.grid(columns=2).classes('w-full gap-2'):
            for label, value in (
                ('pattern', row['pattern']), ('scope', t(SCOPES[row['scope']])),
                ('reset', t(RESETS[row['reset_frequency']])), ('start', row['start']),
                ('increment', row['increment']), ('padding', row['padding_width']),
                ('maximum', row['max_code_length']),
            ):
                if label in {'scope', 'reset', 'start', 'increment', 'padding'} and not has_serial(row['pattern']):
                    continue
                ui.label(t(label)).classes('text-slate-600')
                ui.label(str(value)).classes('break-all')
        with ui.expansion(t('saved_counters')).props('dense').classes('w-full') as counters:
            counter_rows = ui.column().classes('w-full gap-1')
            offset = 0
            async def load_counters(delta=0):
                nonlocal offset
                requested = max(0, offset + delta * 25)
                previous.disable()
                following.disable()
                try:
                    result = await api.request('GET', f"{BASE}/{row['id']}/counters",
                                               params={'offset': requested, 'limit': 25})
                except ApiError as error:
                    if live():
                        ui.notify(on_error(error), color='negative')
                    return
                if not live():
                    return
                offset = requested
                counter_rows.clear()
                with counter_rows:
                    if not result['items']:
                        ui.label(t('no_used_periods'))
                    for item in result['items']:
                        saved_counter_details(item)
                previous.set_enabled(offset > 0)
                following.set_enabled(offset + 25 < result['total'])
            with ui.row():
                previous = ui.button(render_message_plain('relationships.ui.previous'),
                                     on_click=lambda: load_counters(-1)).props('flat dense no-caps')
                following = ui.button(render_message_plain('relationships.ui.next'),
                                      on_click=lambda: load_counters(1)).props('flat dense no-caps')
            async def toggle_counters(event):
                if event.value:
                    await load_counters()
            counters.on_value_change(toggle_counters)
        with ui.expansion(t('history')).props('dense').classes('w-full') as history:
            load_history = await generator_history(api=api, row=row, host=history, active=live,
                on_error=on_error, render_history=render_history, allowed=can_audit)
            async def toggle_history(event):
                if event.value and load_history:
                    await load_history()
            history.on_value_change(toggle_history)
        ui.button(t('close'), on_click=dialog.close).props('flat no-caps')
    dialog.open()
    return dialog


async def effective_generator_dialog(api, active, on_error, direction):
    dialog = ui.dialog()
    selected = None

    def live():
        return active() and dialog.value

    def display_name(row):
        language = current_locale_context()[0]
        translations = row.get('translations') or {}
        translated = translations.get(language) or translations.get(language.split('-')[0]) or {}
        return translated.get('name') or row['name']

    def reason(row):
        scope = row['applies_to']
        if not scope:
            return t('no_generator')
        if scope == 'all':
            return t('standard_typed' if selected else 'standard_untyped')
        why = t('for_type', name=display_name(selected)) if selected else t('for_untyped')
        if row['general_name']:
            why += ' ' + t('overrides_named', name=row['general_name'])
        return why

    async def fetch(p):
        params = {'kind': kind.value, 'limit': p.size, 'offset': (p.page - 1) * p.size,
                  'sort': 'generator' if p.sort == 'generator_name' else 'position', 'descending': p.descending}
        if selected:
            params['type_id'] = selected['id']
        result = await api.request('GET', BASE + '/effective', params=params)
        for row in result['items']:
            primary = row['primary_field']
            row['field_label'] = render_message_plain(PRIMARY_LABELS[primary]) if primary else display_name(row)
            row['id'] = primary or str(row['field_id'])
            row['reason'] = reason(row)
            if row['generator_id'] is not None:
                row['generator_id'] = str(row['generator_id'])
        return result

    async def select_type(row=None):
        nonlocal selected
        selected = row
        type_button.set_text(t('type') + ' · ' + (display_name(row) if row else t('no_type')))
        clear.set_visibility(row is not None)
        page.table.rows = []
        await page.load(reset=True)

    async def browse():
        requested_kind = kind.value
        row = await pick(api, BASE + '/targets/types', t('type'), params={'kind': requested_kind}, display_label=display_name)
        if live() and row and kind.value == requested_kind:
            await select_type(row)

    async def inspect(event):
        identity = event.args
        if not live() or not any(r['generator_id'] == identity for r in page.table.rows):
            return
        try:
            row = await api.request('GET', f'{BASE}/{identity}')
        except ApiError as error:
            if live():
                ui.notify(on_error(error), color='negative')
            return
        if not live():
            return
        with ui.dialog() as detail, ui.card().style(DIALOG_WIDTH):
            ui.label(row['name']).classes('text-lg font-semibold')
            with ui.grid(columns=2).classes('w-full gap-2'):
                for title, value in [('resource', render_message_plain(KINDS[row['kind']])),
                                     ('target', target_label(row)), ('applies_to', t(APPLIES_TO[row['applies_to']])),
                                     ('pattern', row['pattern']), ('status', t(row['status']))]:
                    ui.label(t(title))
                    ui.label(value).classes('break-all')
            ui.button(t('close'), on_click=detail.close).props('flat no-caps')
        detail.open()

    with dialog, ui.card().classes('application-settings-page w-full max-w-3xl'):
        ui.label(t('check_effective')).classes('text-lg font-semibold')
        with ui.row().classes('w-full items-center gap-2'):
            kind = ui.select({k: render_message_plain(v) for k, v in KINDS.items()},
                             value='record', label=t('resource')).props('outlined dense')
            type_button = ui.button(
                t('type') + ' · ' + t('no_type'), on_click=browse,
            ).props('outline no-caps icon-right=arrow_drop_down').classes('dialog-value-picker')
            clear = ui.button(t('no_type'), icon='clear', on_click=lambda: select_type()).props('flat no-caps')
            clear.set_visibility(False)
        page = PageTable(columns=[column('field_label', 'field', direction),
                                  column('generator_name', 'effective_generator', direction, True),
                                  column('reason', 'why_applies', direction)],
                         fetch=fetch, active=live, on_error=on_error, empty='',
                         empty_text=lambda: t('empty'), wrap_cells=True)
        page.table.add_slot('body-cell-generator_name', """<q-td :props="props">
            <q-btn v-if="props.row.generator_id" flat dense no-caps color="primary"
              :label="props.row.generator_name" @click="$parent.$emit('inspect',props.row.generator_id)" />
            <span v-else aria-hidden="true">—</span></q-td>""")
        page.table.on('inspect', inspect)
        kind.on_value_change(lambda: select_type())
        ui.button(t('close'), on_click=dialog.close).props('flat no-caps')
    dialog.open()
    await page.load()


async def code_generation_page(*, api, container, bind_relationship, active, on_error,
                               direction=lambda:'ltr', render_history=None, can_audit=lambda:False,
                               scope_browsers=None, working_timezone=lambda:'UTC'):
    """Server-paged named generators with submitted filters and local dialogs."""
    submitted = dict(q='',kind=None,enabled=None)
    with container:
        host = ui.column().classes('application-settings-page w-full gap-3')
    def live():
        return active() and not host.is_deleted
    async def search():
        submitted.update(q=(query.value or '').strip(),kind=None if kind.value=='all' else kind.value,
                         enabled=None if enabled.value in {'all','retired'} else enabled.value=='enabled',
                         retired=True if enabled.value=='retired' else None)
        await page.load(reset=True)
    async def edit(row=None):
        if not live():
            return
        try:
            fresh = await api.request('GET',f"{BASE}/{row['id']}") if row else None
            if live() and fresh and fresh.get('status') == 'retired':
                return await retired_details(api=api, row=fresh, active=live, on_error=on_error,
                                             render_history=render_history, can_audit=can_audit)
            if live():
                return await edit_generator(api=api,row=fresh,active=live,on_error=on_error,
                    bind_relationship=bind_relationship,direction=direction,on_saved=page.load,
                    render_history=render_history,can_audit=can_audit)
        except ApiError as error:
            if live():
                ui.notify(on_error(error),color='negative')
    with host:
        with ui.row().classes('w-full items-center justify-between gap-2'):
            ui.label(t('future_help')).classes('text-sm text-slate-600')
            ui.button(t('check_effective'), icon='rule',
                      on_click=lambda: effective_generator_dialog(api, live, on_error, direction)).props('outline no-caps')
        with ui.row().classes('w-full gap-2 items-center'):
            query = ui.input(t('search')).props('outlined dense clearable').classes('grow')
            kind = ui.select({'all':t('all'),**{k:render_message_plain(v) for k,v in KINDS.items()}},
                             value='all',label=t('resource')).props('outlined dense')
            enabled = ui.select({'all':t('all'),'enabled':t('enabled'),'disabled':t('disabled'),'retired':t('retired')},
                                value='all',label=t('status')).props('outlined dense')
            ui.button(t('apply'),icon='search',on_click=search).props('outline no-caps')
            ui.button(t('new'),icon='add',on_click=lambda:edit()).props('unelevated no-caps')
        query.on('keydown.enter',search)
        async def fetch(p):
            result = await api.request('GET',BASE,params={k:v for k,v in {
                **submitted,'limit':p.size,'offset':(p.page-1)*p.size,'descending':p.descending}.items() if v is not None})
            for row in result['items']:
                row['is_retired'] = row.get('status') == 'retired'
                row['has_serial'] = has_serial(row['pattern'])
                row['reference'] = str(row['id'])
                row['target_label'] = target_label(row)
                row['status_label'] = t(row.get('status') or ('enabled' if row['enabled'] else 'disabled'))
            return result
        page = PageTable(columns=[column('name','name_header',direction,True),column('target_label','target',direction),
            column('pattern','pattern_header',direction),column('status_label','status',direction),
            column('actions','actions',direction)],fetch=fetch,active=live,on_error=on_error,empty='',
            empty_text=lambda:t('empty'),loading_text=lambda:t('loading'),wrap_cells=True,initial={'sort':'name'})
        page.table.props('row-key=reference')
        actions = [('edit','edit','edit'),('counters','tag','counters'),('retire','archive','retire'),('inspect','visibility','view_details'),('delete','delete','delete')]
        page.table.add_slot('body-cell-actions','<q-td :props="props"><div class="row no-wrap items-center gap-1">'+''.join(
            '<q-btn flat dense icon="'+icon+'" aria-label="'+escape(t(title))+'" '+
            ('v-if="props.row.is_retired" ' if action=='inspect' else 'v-if="!props.row.is_retired && props.row.has_serial" ' if action=='counters' else 'v-if="!props.row.is_retired" ')+
            '@click="$parent.$emit(\''+action+'\', props.row.reference)"><q-tooltip>'+escape(t(title))+'</q-tooltip></q-btn>'
            for action,icon,title in actions)+'</div></q-td>')
        ui.button(t('refresh'),icon='refresh',on_click=page.load).props('outline no-caps')

    def selected(identity):
        return next((row for row in page.table.rows if str(row['id'])==str(identity)),None)
    page.table.on('inspect',lambda event:edit(selected(event.args)) if selected(event.args) else None)
    page.table.on('edit',lambda event:edit(selected(event.args)) if selected(event.args) else None)
    async def counters(event):
        row = selected(event.args)
        if row and live():
            try:
                fresh = await api.request('GET',f"{BASE}/{row['id']}")
                if live() and fresh.get('status') == 'retired':
                    await page.load()
                    ui.notify(t('retired'))
                    return
                if live() and not has_serial(fresh['pattern']):
                    await page.load()
                    return
                if live():
                    await counter_dialog(api=api,row=fresh,active=live,on_error=on_error,direction=direction,
                        bind_relationship=bind_relationship, scope_browsers=scope_browsers or {}, working_timezone=working_timezone())
            except ApiError as error:
                if live():
                    ui.notify(on_error(error),color='negative')
    page.table.on('counters',counters)

    async def remove(event, *, retire):
        row = selected(event.args)
        if not row or not live():
            return
        # Read current settings before presenting the reasoned operation.
        try:
            fresh = await api.request('GET',f"{BASE}/{row['id']}")
        except ApiError as error:
            if live():ui.notify(on_error(error),color='negative')
            return
        if not live():
            return
        if fresh.get('status') == 'retired':
            await page.load()
            ui.notify(t('retired'))
            return
        with ui.dialog() as dialog, ui.card().classes('messaging-workspace w-full max-w-xl gap-3'):
            ui.label(t('retire' if retire else 'delete')+' · '+fresh['name']).classes('text-lg font-semibold')
            if retire:
                ui.label(t('retire_warning')).classes('text-sm font-semibold')
            ui.label(t('retire_help' if retire else 'delete_help')).classes('text-sm')
            reason = ui.textarea(t('reason_edit')).props('outlined dense rows=2').classes('w-full')
            feedback = ui.label('').props('role=alert').classes('text-negative text-sm')
            busy = False
            async def apply():
                nonlocal busy
                if busy or not dialog.value or not live():return
                if not (reason.value or '').strip():
                    feedback.text=t('required')
                    return
                busy=True;button.disable()
                try:
                    await api.request('POST' if retire else 'DELETE',f"{BASE}/{fresh['id']}"+('/retire' if retire else ''),
                        headers={'If-Match':str(fresh['version']),'X-Change-Reason':reason.value})
                    dialog.close()
                    if live():
                        if retire:ui.notify(t('retired'),color='positive')
                        await page.load()
                except ApiError as error:
                    if dialog.value and live():feedback.text=on_error(error)
                finally:
                    busy=False
                    if dialog.value and live():button.enable()
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button(t('cancel'),on_click=dialog.close).props('flat no-caps')
                button=ui.button(t('retire' if retire else 'delete'),on_click=apply).props('unelevated no-caps')
        dialog.open()
    page.table.on('retire',lambda event:remove(event,retire=True))
    page.table.on('delete',lambda event:remove(event,retire=False))
    await page.load()
    return dict(page=page,host=host,submitted=submitted,query=query,kind=kind,enabled=enabled,
                search=search,edit=edit,refresh=page.load)
