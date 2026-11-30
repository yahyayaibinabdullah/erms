"""Real creation authorization, per-file previews and non-consuming serials."""
import pytest

from .test_code_generator_applicability import typed
from .test_code_generator_database import c, generator
from .test_code_generator_text_sources import add_field
from .test_global_privilege_enforcement import _account, _bearer

PATH = '/api/v1/code-generation/field-previews'


@pytest.mark.parametrize('kind', ['record', 'aggregation'])
def test_preview_matches_primary_and_typed_fields_without_advancing_counter(client, c, aggregation, kind):
    owner = typed(c, kind)
    emp = add_field(c, kind, owner, 'Employee name', 1, default='Aisha')
    ref = add_field(c, kind, owner, 'Reference', 2)
    title = generator(c, kind=kind, type_id=owner, primary_field='title', pattern='Certificate for {TYPE.EMPLOYEE_NAME}')
    series = generator(c, kind=kind, type_id=owner, primary_field=None, field_id=ref,
                       pattern='{PRIMARY.DESCRIPTION}/{SERIAL}')
    c.commit()
    body = {'type_id': owner, 'parent_aggregation_id': aggregation['id'], 'generator_ids': [title['id'], series['id']],
            'items': [{'primary_values': {'description': 'X'}, 'field_values': {str(emp): None}},
                      {'primary_values': {'title': 'Manual'}},
                      {'primary_values': {'description': 'Y'}}]}
    response = client.post(PATH, params={'kind': kind}, json=body)
    assert response.status_code == 200, response.text
    assert response.json()['items'] == [
        {'title': {'missing_label': 'Employee name'}, str(ref): {'value': 'X/10'}},
        {str(ref): {'missing': 'PRIMARY.DESCRIPTION'}},
        {'title': {'value': 'Certificate for Aisha'}, str(ref): {'value': 'Y/20'}}]
    assert c.execute('SELECT count(*) AS n FROM code_generator_counters').fetchone()['n'] == 0
    response = client.post(PATH, params={'kind': kind}, json={**body, 'type_id': None})
    assert response.json()['items'] == [{}, {}, {}]


def test_creator_cannot_see_previews_for_denied_parent_or_role(client, c, aggregation):
    target = generator(c, primary_field='title', pattern='Title {SERIAL}')
    c.commit()
    data = {'parent_aggregation_id': aggregation['id'], 'generator_ids': [target['id']], 'items': [{}]}
    token, _, _ = _account(client, privileges=('record.create',))
    response = client.post(PATH, params={'kind': 'record'}, json=data, headers=_bearer(token))
    assert response.status_code == 404, response.text
    response = client.post(PATH, params={'kind': 'record'}, json={**data, 'creator_acl_role_id': 999999})
    assert response.status_code == 403, response.text
