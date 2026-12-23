"""Fresh installation and incremental migration contract, using owned databases only."""
from contextlib import ExitStack
import json
import os
import subprocess
import sys

from dotenv import dotenv_values
import psycopg
from psycopg.conninfo import conninfo_to_dict
import pytest

from backend.services.api.messaging.notification_catalogue import ACTIVATABLE, CATEGORIES, REGISTRATION_FILES, SEEDS
from backend.services.api.messaging.notification_registry import initialize_registry
from tools import initialize_database as installer
from tools.check_resource_type_upgrade import disposable, PRE_TYPE_REVISION
from tools.verify_canonical_schema import dump_schema

ROOT = installer.ROOT
BASELINE = ROOT / 'database/baseline.sql'
CHECKS = ROOT / 'database/tests/migration_checks'
TEMPLATE_SETS = {
    key: json.loads((SEEDS / f'{key}-notification-templates.json').read_text(encoding='utf-8'))
    for key in ACTIVATABLE
}
TEMPLATES = TEMPLATE_SETS['physical-request']


def test_installation_catalogue_matches_application_and_seed_files():
    registry = initialize_registry()
    assert len(registry.definitions) == 35
    assert set(REGISTRATION_FILES.values()) == set(SEEDS.glob('*-notification-producers.sql'))
    assert set(ACTIVATABLE) == {'hold', 'disposition', 'physical-request', 'space-wizard'}
    assert {f'{key}-notification-templates.json' for key in ACTIVATABLE} == {
        p.name for p in SEEDS.glob('*-notification-templates.json')
    }
    for key, pairs in TEMPLATE_SETS.items():
        assert set(pairs) == {d.producer_code for d in CATEGORIES[key].definitions()}
        for code, pair in pairs.items():
            assert set(pair) == {'en', 'ar'}
            assert all(len(text) == 2 and all(t.strip() for t in text) for text in pair.values())
            if code.startswith('disposition.'):
                expected = set() if code.endswith('eligibility_reminder') else {'job_number'}
                from string import Formatter
                for text in (*pair['en'], *pair['ar']):
                    assert {name for _, name, _, _ in Formatter().parse(text) if name} == expected



@pytest.fixture
def new_database():
    configuration = {**dotenv_values(ROOT / '.env'), **os.environ}
    with ExitStack() as owned:
        def create(label):
            return owned.enter_context(disposable(configuration['DATABASE_URL'], label, {}))
        yield create


def psql(url, source):
    settings = conninfo_to_dict(url)
    env = dict(os.environ)
    for key in ('host', 'port', 'user', 'password', 'sslmode'):
        if key in settings:
            env['PG' + key.upper()] = settings[key]
    return subprocess.run(['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-d', settings['dbname']],
                          input=source, text=True, capture_output=True, env=env)


def receipts(connection):
    return [row[0] for row in connection.execute(
        'SELECT version FROM public.schema_migrations ORDER BY version')]


def assert_registered(c):
    definitions = initialize_registry().definitions
    rows = c.execute("""
        SELECT producer_code, feature_code, event_type, contract_version, contract_definition,
               required_for_business_commit, active_configuration_version_id
        FROM system_notification_producers
    """).fetchall()
    assert len(rows) == len(definitions) == 35
    for code, *contract in rows:
        d = definitions[code]
        assert contract == [d.feature_code, d.event_type, d.contract_version, d.contract(),
                            d.required_for_business_commit, None], code
    assert c.execute("SELECT count(*) FROM system_notification_configuration_versions").fetchone() == (0,)
    assert c.execute("SELECT count(*) FROM message_envelopes").fetchone() == (0,)
    assert c.execute("""
        SELECT p.code FROM profiles p JOIN profile_privileges g ON g.profile_id=p.id
        JOIN privileges v ON g.privilege_id=v.id
        WHERE v.code='messaging.notifications.administer' ORDER BY p.code
    """).fetchall() == [('ALL_PRIVS',), ('SYS_ADMIN',)]


def run_install_command(url, *args, succeeds=True):
    assert conninfo_to_dict(url)['dbname'].startswith('erms_type_upgrade_')
    run = subprocess.run(
        [sys.executable, '-m', *args], cwd=ROOT, env={**os.environ, 'DATABASE_URL': url},
        text=True, capture_output=True,
    )
    if succeeds:
        assert run.returncode == 0, run.stderr
    else:
        assert run.returncode != 0
        assert not run.stdout
    return run.stderr


BOOTSTRAP = ('backend.services.api.manage_auth', 'bootstrap')
ACTIVATE = ('--activate-physical-request-notifications', '--operational-owner', 'Archive operations')
DEPLOY = ('tools.configure_hold_notifications', '--feature', 'physical-request', '--administrator-id')


def test_physical_request_install_activation_and_rollback(new_database):
    url = new_database('activate')
    with psycopg.connect(url, autocommit=True) as c:
        installer.initialize(c)
        assert_registered(c)
        assert c.execute("""
            SELECT revision = (SELECT count(*) FROM supported_languages) + 35 + 2
            FROM messaging_notification_configuration_guard
        """).fetchall() == [(True,)]
        assert c.execute('SELECT count(*) FROM users').fetchone() == (0,)
        assert '--operational-owner' in run_install_command(url, *BOOTSTRAP, *ACTIVATE[:-1], ' ', succeeds=False)
        # A failure on the last type must undo both categories.
        c.execute("UPDATE system_notification_producers SET contract_version=2 WHERE event_type='review_required'")
        assert 'notification_contract_mismatch' in run_install_command(
            url, *BOOTSTRAP, '--activate-disposition-notifications', *ACTIVATE, succeeds=False)
        assert c.execute("SELECT count(*) FROM system_notification_configuration_versions").fetchone() == (0,)
        assert c.execute('SELECT count(*) FROM users').fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM event_history WHERE entity_type='system_notification'").fetchone() == (0,)
        c.execute("UPDATE system_notification_producers SET contract_version=1 WHERE event_type='review_required'")
        assert_registered(c)
        run_install_command(url, *BOOTSTRAP, *ACTIVATE)
        (admin,) = c.execute("SELECT id FROM users WHERE external_id='SYSTEM-BOOTSTRAP'").fetchone()
        assert admin != 1
        assert c.execute("SELECT must_change_password FROM user_credentials WHERE user_id=%s", (admin,)).fetchone() == (True,)
        rows = c.execute("""
            SELECT p.producer_code, t.language_tag, t.subject_template, t.body_template_rich_text
            FROM system_notification_producers p JOIN system_notification_configuration_versions v
              ON v.id=p.active_configuration_version_id AND v.producer_code=p.producer_code
            JOIN system_notification_configuration_translations t ON t.configuration_version_id=v.id
            WHERE v.version=1 AND v.enabled AND v.operational_owner='Archive operations'
              AND v.audience_mode='participant' AND v.created_by_user_id=%s
              AND t.review_status='published' AND t.reviewed_by_user_id=%s AND t.reviewed_at IS NOT NULL
        """, (admin, admin)).fetchall()
        assert len(rows) == 44
        assert c.execute("SELECT count(*) FROM message_envelopes").fetchone() == (0,)
        assert sorted(rows) == sorted((code, tag, *texts) for code, pair in TEMPLATES.items()
                                     for tag, texts in pair.items())
        assert c.execute("""
            SELECT operation,count(*) FROM event_history WHERE source='seeding'
              AND entity_type='system_notification' AND actor_type='automated_process'
              AND actor_user_id IS NULL AND metadata->>'administrator_id'=%s
              AND correlation_id IN (SELECT correlation_id FROM event_history
                                     WHERE reason='Initial system bootstrap')
            GROUP BY operation ORDER BY operation
        """, (str(admin),)).fetchall() == [('NOTIFICATION_CONFIGURATION_ACTIVATED', 22), ('NOTIFICATION_CONFIGURATION_SAVED', 22)]
        assert 'already exists' in run_install_command(url, *BOOTSTRAP, *ACTIVATE, succeeds=False)


def test_physical_request_install_default_and_upgrade(new_database):
    url = new_database('optional')
    run_install_command(url, 'tools.initialize_database')
    run_install_command(url, *BOOTSTRAP)
    with psycopg.connect(url, autocommit=True) as c:
        assert_registered(c)
        (admin,) = c.execute('SELECT id FROM users').fetchone()
        # Simulate a deployment with an incomplete catalogue.
        c.execute("DELETE FROM system_notification_producers WHERE event_type='submitted'")
        assert 'insufficient_privilege' in run_install_command(url, *DEPLOY, '9999', '--register-only', succeeds=False)
        assert c.execute('SELECT count(*) FROM system_notification_producers').fetchone() == (34,)
        run_install_command(url, *DEPLOY, str(admin), '--register-only')
        assert_registered(c)
        c.execute("DELETE FROM system_notification_producers WHERE event_type='submitted'")
        run_install_command(url, *DEPLOY, str(admin), '--operational-owner', 'Archive')
        versions = c.execute("SELECT producer_code,active_configuration_version_id FROM system_notification_producers WHERE active_configuration_version_id IS NOT NULL ORDER BY 1").fetchall()
        assert len(versions) == 22 and all(key for _, key in versions)
        run_install_command(url, *DEPLOY, str(admin), '--register-only')
        run_install_command(url, *DEPLOY, str(admin), '--operational-owner', 'Another team')
        assert c.execute("SELECT producer_code,active_configuration_version_id FROM system_notification_producers WHERE active_configuration_version_id IS NOT NULL ORDER BY 1").fetchall() == versions
        assert c.execute("SELECT operational_owner,count(*) FROM system_notification_configuration_versions GROUP BY 1").fetchall() == [('Archive', 22)]


@pytest.mark.parametrize('selected', [('hold',), ('space-wizard',), ('disposition',), ACTIVATABLE])
def test_install_selected_categories(new_database, selected):
    url = new_database('categories')
    with psycopg.connect(url, autocommit=True) as c:
        installer.initialize(c)
        flags = [f'--activate-{key}-notifications' for key in selected]
        run_install_command(url, *BOOTSTRAP, *flags, flags[0], '--operational-owner', 'Operations')
        expected = [(code, tag, *text) for key in selected for code, pair in TEMPLATE_SETS[key].items()
                    for tag, text in pair.items()]
        rows = c.execute("""
            SELECT p.producer_code,t.language_tag,t.subject_template,t.body_template_rich_text
            FROM system_notification_producers p JOIN system_notification_configuration_versions v
              ON v.id=p.active_configuration_version_id AND v.producer_code=p.producer_code
            JOIN system_notification_configuration_translations t ON t.configuration_version_id=v.id
            WHERE v.version=1 AND v.enabled AND v.operational_owner='Operations'
              AND t.review_status='published' AND v.created_by_user_id=t.reviewed_by_user_id
        """).fetchall()
        assert sorted(rows) == sorted(expected)
        assert c.execute("SELECT count(*) FROM system_notification_configuration_versions").fetchone() == (len(expected)//2,)
        assert c.execute("SELECT count(*) FROM message_envelopes").fetchone() == (0,)


def test_all_category_upgrade(new_database):
    url = new_database('alltypes')
    with psycopg.connect(url, autocommit=True) as c:
        installer.initialize(c)
        run_install_command(url, *BOOTSTRAP)
        admin = str(c.execute('SELECT id FROM users').fetchone()[0])
        deploy = ('tools.configure_notifications', '--administrator-id', admin)
        c.execute("DELETE FROM system_notification_producers")
        run_install_command(url, *deploy, '--register-only')
        assert_registered(c)
        c.execute("DELETE FROM system_notification_producers WHERE feature_code='spaces'")
        c.execute("UPDATE system_notification_producers SET name='Local wording' WHERE event_type='task_assigned'")
        run_install_command(url, *deploy, '--feature', 'hold', '--feature', 'disposition', '--operational-owner', 'Office')
        assert c.execute("SELECT count(*) FROM system_notification_producers").fetchone() == (35,)
        assert c.execute("SELECT name FROM system_notification_producers WHERE event_type='task_assigned'").fetchone() == ('Local wording',)
        run_install_command(url, *deploy, '--register-only')
        flags = [flag for key in ACTIVATABLE for flag in ('--feature', key)]
        run_install_command(url, *deploy, *flags, '--operational-owner', 'Other')
        assert c.execute("SELECT operational_owner,count(*) FROM system_notification_configuration_versions GROUP BY 1 ORDER BY 1").fetchall() == [('Office',7), ('Other',28)]
        assert c.execute("SELECT count(*) FROM system_notification_configuration_translations WHERE review_status='published'").fetchone() == (70,)


def test_rollback_and_retry_from_both_entry_points(new_database, monkeypatch, tmp_path):
    url = new_database('rollback')
    empty = dump_schema(url, 'pg_dump')
    failed_baseline = tmp_path / 'baseline.sql'
    insertion = 'INSERT INTO schema_migrations(version)'
    assert BASELINE.read_text().count(insertion) == 1
    fault = """DO $$ BEGIN
        IF NOT EXISTS (SELECT FROM public.privileges) THEN RAISE EXCEPTION 'seed missing'; END IF;
        IF (SELECT count(*) FROM system_notification_producers) <> 35 THEN RAISE EXCEPTION 'registration missing'; END IF;
        RAISE EXCEPTION 'injected receipt failure';
    END $$;
    """
    failed_baseline.write_text(BASELINE.read_text().replace(insertion, fault + insertion))
    with monkeypatch.context() as m:
        m.setattr(installer, 'INSTALL_FILES', (*installer.INSTALL_FILES[:-1], failed_baseline))
        with psycopg.connect(url) as c, pytest.raises(psycopg.errors.RaiseException, match='injected receipt failure'):
            installer.initialize(c)
    assert dump_schema(url, 'pg_dump') == empty

    emitted = subprocess.check_output([sys.executable, str(ROOT / 'tools/initialize_database.py'),
                                       '--print-sql'], text=True)
    failed = psql(url, emitted.replace(insertion, fault + insertion))
    assert failed.returncode and 'injected receipt failure' in failed.stderr
    assert dump_schema(url, 'pg_dump') == empty
    succeeded = psql(url, emitted)
    assert succeeded.returncode == 0, succeeded.stderr
    with psycopg.connect(url, autocommit=True) as c:
        assert_registered(c)
        original = receipts(c)
        assert original and c.execute("SELECT to_regclass('pg_temp.erms_fresh_install')").fetchone() == (None,)
        with pytest.raises(ValueError, match='already contains a schema'):
            installer.initialize(c)
        assert receipts(c) == original


@pytest.mark.parametrize('bad_body', [
    'BEGIN; SELECT 1; COMMIT; SELECT 2;',
    'BEGIN; SELECT 1; COMMIT; BEGIN; SELECT 2; COMMIT;',
])
def test_installer_rejects_extra_transaction_boundaries(tmp_path, monkeypatch, bad_body):
    path = tmp_path / 'invalid.sql'
    path.write_text(bad_body)
    monkeypatch.setattr(installer, 'INSTALL_FILES', (path,))
    with pytest.raises(ValueError, match='transaction'):
        installer.installation_body()


def test_current_schema_with_empty_history_cannot_be_baselined(new_database):
    url = new_database('schema_only')
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(installer.INSTALL_FILES[0].read_text(), prepare=False)
        c.execute(installer.INSTALL_FILES[1].read_text(), prepare=False)
        assert receipts(c) == []
        for source in (BASELINE.read_text(), 'BEGIN;\n' + installer.installation_body() + '\nCOMMIT;'):
            refused = psql(url, source)
            assert refused.returncode and ('Baseline requires' in refused.stderr or
                                           'already contains a schema' in refused.stderr)
            assert receipts(c) == []
        assert c.execute('SELECT EXISTS (SELECT FROM public.privileges)').fetchone() == (True,)


def test_partial_schema_without_ledger_is_preserved(new_database):
    url = new_database('partial')
    with psycopg.connect(url, autocommit=True) as c:
        c.execute('CREATE TABLE public.records(id int); INSERT INTO public.records VALUES(42)')
        with pytest.raises(ValueError, match='already contains a schema'):
            installer.initialize(c)
        assert c.execute('SELECT * FROM public.records').fetchall() == [(42,)]
        assert c.execute("SELECT to_regclass('public.schema_migrations')").fetchone() == (None,)


def test_upgrade_matches_fresh_and_standalone_baseline_cannot_stamp_existing_schema(new_database):
    fresh, old = new_database('fresh'), new_database('existing')
    with psycopg.connect(fresh, autocommit=True) as f, psycopg.connect(old, autocommit=True) as u:
        installer.initialize(f)
        # These seeded reference grants also have to exist on a fresh install.
        categories = CHECKS / '125_type_administration_privilege_codes.after.sql'
        assert f.execute(categories.read_text()).fetchall() == [(True,)]
        # The anchor freezes the intentional historical gaps. Derive all newer
        # expected receipts from migration filenames, independently of baseline.sql.
        # Use the three files from the released installer at this revision.
        for path in (ROOT / 'database/schema.sql', ROOT / 'database/seeds/000_required_reference_data.sql', BASELINE):
            historical = subprocess.check_output(
                ['git', 'show', PRE_TYPE_REVISION + ':' + path.relative_to(ROOT).as_posix()],
                cwd=ROOT, text=True)
            if path == BASELINE:
                assert receipts(u) == []
                result = psql(old, BASELINE.read_text())
                assert result.returncode and 'Baseline requires the fresh-install transaction' in result.stderr
                with pytest.raises(ValueError, match='already contains a schema'):
                    installer.initialize(u)
                assert receipts(u) == []
            u.execute(historical, prepare=False)
        expected = receipts(u)
        historical_files = subprocess.check_output(
            ['git', 'ls-tree', '--name-only', PRE_TYPE_REVISION + ':database/migrations'],
            cwd=ROOT, text=True).splitlines()
        paths = sorted((ROOT / 'database/migrations').glob('*.sql'))
        assert set(historical_files) <= {p.name for p in paths}, 'Released migrations changed names or were removed'
        before = dump_schema(old, 'pg_dump')
        for migration in paths:
            if migration.name in historical_files:
                continue
            given = CHECKS / (migration.stem + '.before.sql')
            if given.exists():
                u.execute(given.read_text(), prepare=False)
            u.execute(migration.read_text(), prepare=False)
            expected.append(migration.stem)
            assert receipts(u) == sorted(expected)
            after = dump_schema(old, 'pg_dump')
            check = CHECKS / (migration.stem + '.after.sql')
            if before == after:
                assert check.is_file(), f'{migration.name} needs a data assertion in {check.name}'
            if check.is_file():
                assert u.execute(check.read_text()).fetchall() == [(True,)], migration.name
            before = after
        assert receipts(f) == sorted(expected)
        assert dump_schema(fresh, 'pg_dump') == before
        original = receipts(u)
        rejected = psql(old, BASELINE.read_text())
        assert rejected.returncode and 'Baseline requires the fresh-install transaction' in rejected.stderr
        assert receipts(u) == original
