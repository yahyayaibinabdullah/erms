"""Resolve catalogue references from authorized snapshots at the time of an event."""
from psycopg.types.json import Jsonb


def add_type_names(connection, rows):
    references = []
    for event in rows:
        kind = event['entity_type']
        if (event.get('metadata') or {}).get('redacted'):
            continue
        snapshot = event.get('after_state') or event.get('before_state') or {}
        if kind in ('aggregation_type', 'record_type') and not snapshot.get('name'):
            ref = {'type_kind': kind, 'type_id': event['entity_id']}
        elif (kind == 'resource_type_field' and snapshot.get('type_id')
              and snapshot.get('kind') in ('aggregation', 'record')):
            ref = {'type_kind': snapshot['kind'] + '_type', 'type_id': snapshot['type_id']}
        elif kind == 'resource_field_choice' and snapshot.get('field_id'):
            ref = {'field_id': snapshot['field_id']}
        else:
            continue
        references.append(dict(ref, event_id=event['id'], occurred_at=str(event['occurred_at'])))
    if not references:
        return

    # A grant has only its type ID. A choice has only its owning field ID.
    # Resolve both against history, including after a rename or catalogue deletion.
    names = connection.execute("""
        SELECT ref.event_id, subject.name
        FROM jsonb_to_recordset(%s) AS ref(event_id bigint, occurred_at timestamptz,
                                            type_kind text, type_id bigint, field_id bigint)
        LEFT JOIN LATERAL (
            SELECT coalesce(h.after_state,h.before_state) AS state
            FROM authorized_event_history h
            WHERE h.entity_type='resource_type_field' AND h.entity_id=ref.field_id
              AND (h.occurred_at,h.id) <= (ref.occurred_at,ref.event_id)
              AND coalesce(h.after_state,h.before_state) ? 'type_id'
            ORDER BY h.occurred_at DESC,h.id DESC LIMIT 1
        ) field ON true
        CROSS JOIN LATERAL (
            SELECT coalesce(h.after_state,h.before_state)->>'name' AS name
            FROM authorized_event_history h
            WHERE h.entity_type=coalesce(ref.type_kind,(field.state->>'kind') || '_type')
              AND h.entity_id=coalesce(ref.type_id,(field.state->>'type_id')::bigint)
              AND (h.occurred_at,h.id) <= (ref.occurred_at,ref.event_id)
              AND coalesce(h.after_state,h.before_state) ? 'name'
            ORDER BY h.occurred_at DESC,h.id DESC LIMIT 1
        ) subject
        """, (Jsonb(references),)).fetchall()
    by_id = {row['event_id']: row['name'] for row in names}
    for event in rows:
        if event['id'] in by_id:
            event.setdefault('display_references', {})['type_name'] = by_id[event['id']]
