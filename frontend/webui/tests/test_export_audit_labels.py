"""An export keeps the readable identity of the generated scheme snapshot."""
from frontend.webui.audit_workspace import event_entity_identity
from frontend.webui.i18n_catalogue import strip_diagnostic_metadata
from frontend.webui.physical_space_browser import SpaceBrowser
from frontend.webui.physical_space_history import present


def test_export_identity_prefers_export_snapshot_to_renamed_current_entity():
    event = dict(entity_type='classification_scheme',entity_id=42,operation='EXPORT',metadata={'scheme':{'id':42,'code':'ORIGINAL','title':'Exported title'}},_current_entity={'code':'RENAMED','title':'Current title'})
    assert event_entity_identity(event)[1] == 'ORIGINAL — Exported title'
    event.pop('_current_entity')
    assert event_entity_identity(event)[1] == 'ORIGINAL — Exported title'


def test_space_history_keeps_the_recorded_action_in_the_heading():
    node = {"space_type": "site", "full_address": "AW"}
    for action, expected in (
        ("SITE_DEFINITION_EXPORTED", "Site definition exported"),
        ("SITE_DEFINITION_IMPORTED", "Site definition imported"),
        ("UNRECOGNIZED_ACTION", "UNRECOGNIZED_ACTION"),
    ):
        event = present({"entity_type": "space", "operation": action}, node, str)
        assert strip_diagnostic_metadata(event["_space"]["title"]) == expected


def test_site_history_explains_each_return_reminder_and_an_empty_schedule():
    event = {
        "entity_type": "space_site", "operation": "UPDATE",
        "changed_fields": ["reminder_days_before"],
        "before_state": {"reminder_days_before": [14, 2, 1, 0]},
        "after_state": {"reminder_days_before": []},
    }
    node = {"space_type": "site", "full_address": "AW"}
    row, = present(event, node, SpaceBrowser.display_change)["_space"]["rows"]
    assert row["field"] == "Return deadline reminders"
    assert row["before"] == "\u206814\u2069 days before · 2 days before · 1 day before · At the deadline"
    assert row["after"] == "None scheduled"
