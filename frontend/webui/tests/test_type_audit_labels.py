"""An audit identity comes from the authorized event at that point in time."""
import pytest

from frontend.webui.audit_workspace import event_entity_identity


@pytest.mark.parametrize('kind', ['aggregation', 'record'])
def test_type_assignments_show_the_historical_sides_without_disclosing_resource_values(kind):
    old = {'type_id': 1, 'type_name': 'Investigation', 'values_withheld': True}
    new = {'type_id': 2, 'type_name': 'Correspondence'}
    event = {'entity_type': kind, 'entity_id': 7, 'operation': 'TYPE_METADATA_CHANGED',
             '_historical_entity': {'title': 'Title from another event'}}
    def identity(before, after):
        return event_entity_identity(dict(event, metadata={'before': before, 'after': after}))[1]
    assert identity(old, new) == 'Investigation → Correspondence'
    assert identity(new, new) == 'Title from another event — Correspondence'
    assert identity({'type_id': None}, new) == 'Title from another event — No type → Correspondence'
    assert identity(old, {'type_id': None}) == 'Investigation → No type'
    assert event_entity_identity(dict(event, operation='UPDATE', after_state=old))[1] == 'Investigation'
    ordinary = dict(event, operation='UPDATE', before_state=old, after_state={**new, 'title': 'New title'})
    assert event_entity_identity(ordinary)[1] == 'New title — Investigation → Correspondence'


@pytest.mark.parametrize('kind', ['aggregation_type', 'record_type', 'code_generator'])
def test_redacted_events_do_not_borrow_names_from_other_events(kind):
    assert event_entity_identity({'entity_type': kind, 'entity_id': 1, 'metadata': {'redacted': True},
                                 '_historical_entity': {'name': 'Private name'}})[1] == ''


@pytest.mark.parametrize('kind', ['aggregation_type', 'record_type'])
def test_catalogue_deletion_uses_the_last_name_and_legacy_grants_use_the_resolved_name(kind):
    event = {'entity_type': kind, 'entity_id': 1, 'operation': 'DELETE',
             '_historical_entity': {'name': 'Name from another event'}}
    assert event_entity_identity(dict(event, before_state={'name': 'Last name'}))[1] == 'Last name'
    assert event_entity_identity(dict(event, operation='TYPE_ROLE_GRANT_CHANGED',
                                     display_references={'type_name': 'Older name'}))[1] == 'Older name'
    assert event_entity_identity(event)[1] == ''


@pytest.mark.parametrize('kind', ['resource_type_field', 'resource_field_choice'])
def test_definition_child_shows_its_own_name_and_owning_type(kind):
    assert event_entity_identity({'entity_type': kind, 'entity_id': 4, 'before_state': {'name': 'Review'},
                                 'display_references': {'type_name': 'Case file'}})[1] == 'Case file — Review'
