"""Check physical assignments and loans before a change to Digital."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from queue import Queue

import psycopg
import pytest

from backend.services.api.main import database_error_handler
from .test_compatible_medium_changes import change, db, root
from .test_disposition_eligibility import wait_for_waiter
from .test_disposition_membership import actor
from .test_physical_loans import command, ready, send
from .test_physical_placement import _set_aggregation_acl, move_box, register, setup_storage
from .test_physical_requests import ACL, BASE, detail, ok


def allow_metadata_edit(item, role):
    with db() as c:
        c.execute("""INSERT INTO profile_privileges(profile_id,privilege_id)
            SELECT r.profile_id,p.id FROM roles r JOIN privileges p ON p.code='aggregation.modify'
            WHERE r.id=%s ON CONFLICT DO NOTHING""", (role,))
    _set_aggregation_acl(item, role, ACL | {'aggregation.modify_metadata', 'aggregation.physical_request.fulfil'})


def place(client, item, **fields):
    path = f"/api/v1/aggregations/{item}"
    version = ok(client.get(path))['version']
    return ok(client.post(path + '/location', headers={'If-Match': str(version)},
                          json={'reason': 'Verify physical storage', **fields}))


def blocked(client, row, code):
    result = change(client, row, 'digital')
    assert result.status_code == 422, result.text
    assert result.json()['detail']['code'] == code
    current = ok(client.get(f"/api/v1/aggregations/{row['id']}"))
    for key in ('medium', 'version', 'current_space_id', 'assigned_space_id', 'current_box_id', 'assigned_box_id'):
        assert current[key] == row[key]


@pytest.mark.parametrize('side, initial', [('current', 'physical'), ('assigned', 'mixed')])
def test_explicit_location_and_box_block_digital(client, side, initial):
    item = root(client, initial)['id']
    site, role, (slot,) = setup_storage(client, count=1)
    allow_metadata_edit(item, role)
    space_key, box_key = side + '_space_id', side + '_box_id'
    box = ok(move_box(client, register(client, site), **{space_key: slot}))
    row = place(client, item, **{box_key: box['id']})
    assert row[space_key] == slot and row[box_key] == box['id']
    blocked(client, row, 'aggregation_medium_storage_assigned')
    other = 'mixed' if initial == 'physical' else 'physical'
    changed = ok(change(client, row, other))
    assert changed[space_key] == slot and changed[box_key] == box['id']
    row = place(client, item, **{space_key: -2})
    assert row[box_key] is None
    blocked(client, row, 'aggregation_medium_storage_assigned')
    with db() as c:
        assert c.execute("""SELECT count(*) AS n FROM event_history WHERE entity_type='aggregation'
            AND entity_id=%s AND operation='MEDIUM_CHANGED'""", (item,)).fetchone()['n'] == 1
    assert ok(change(client, place(client, item, **{space_key: None}), 'digital'))['medium'] == 'digital'


def test_loan_blocks_digital_until_reshelved(client, aggregation):
    item = aggregation['id']
    (line,), recipient, _, role, _ = ready(client, [item])
    allow_metadata_edit(item, role)
    path = f"/api/v1/aggregations/{item}"
    blocked(client, ok(client.get(path)), 'aggregation_medium_storage_assigned')
    for action, values in [('dispatch', {}), ('handover', {'recipient_id': recipient}), ('return_transit', {})]:
        ok(send(client, line, action, **values))
        blocked(client, ok(client.get(path)), 'aggregation_medium_active_loan')
    receive = command(client, line, 'receive', condition='Good')
    receive['lines'][0]['space_id'] = detail(client, line)['home_id']
    ok(client.post(BASE + '/handling', json=receive))
    with db() as c:
        assert c.execute('SELECT received_at FROM physical_custody WHERE line_id=%s', (line,)).fetchone()['received_at']
    blocked(client, ok(client.get(path)), 'aggregation_medium_active_loan')
    ok(send(client, line, 'reshelve'))
    assert detail(client, line)['state'] == 'reshelved'
    blocked(client, ok(client.get(path)), 'aggregation_medium_storage_assigned')
    cleared = place(client, item, current_space_id=None, assigned_space_id=None)
    assert ok(change(client, cleared, 'digital'))['medium'] == 'digital'


def test_approval_alone_does_not_block_digital(client, aggregation):
    item = aggregation['id']
    (line,), _, _, role, _ = ready(client, [item])
    allow_metadata_edit(item, role)
    cleared = place(client, item, current_space_id=None, assigned_space_id=None)
    assert ok(change(client, cleared, 'digital'))['medium'] == 'digital'
    assert send(client, line, 'dispatch').status_code == 409
    assert detail(client, line)['state'] == 'approved'


@pytest.mark.parametrize('first', ['custody', 'medium'])
def test_concurrent_custody_and_medium_recheck_the_aggregation(client, first):
    item = root(client)['id']
    waiting = Queue()

    def write(c, operation):
        actor(c)
        if operation == 'medium':
            c.execute("UPDATE aggregations SET medium='digital' WHERE id=%s", (item,))
        else:
            c.execute("INSERT INTO physical_custody(aggregation_id,custodian_id) VALUES (%s,1)", (item,))

    def second_write():
        with pytest.raises(psycopg.errors.CheckViolation) as failure, db() as c:
            waiting.put(c.info.backend_pid)
            write(c, 'medium' if first == 'custody' else 'custody')
        return failure.value

    with ThreadPoolExecutor(max_workers=1) as pool, db() as c:
        write(c, first)
        result = pool.submit(second_write)
        try:
            wait_for_waiter(c, waiting.get(timeout=5))
        finally:
            c.commit()
        error = result.result(timeout=10)
    if first == 'custody':
        assert error.diag.constraint_name == 'aggregation_medium_active_loan'
    else:
        assert error.diag.constraint_name == 'physical_loan_digital_aggregation'
        response = asyncio.run(database_error_handler(None, error))
        assert response.status_code == 409
        assert json.loads(response.body)['detail']['code'] == 'request_item_unavailable'
