"""Run two export methods on the same disposable LibreOffice workers."""

from functools import partial
from unittest.mock import patch

from backend.services.api import office_pool


def seed_readers():
    """Add two distinct accounts with the same access as the first test reader."""
    import psycopg
    from tools.seed_webui_regression import disposable_url

    with psycopg.connect(disposable_url()) as db:
        db.execute("SELECT set_config('app.event_source', 'seeding', true)")
        for n in (2, 3):
            reader = db.execute(
                "INSERT INTO users(name,email) VALUES(%s,%s) RETURNING id",
                (f"Preview reader {n}", f"reader{n}@test.invalid"),
            ).fetchone()[0]
            db.execute(
                """INSERT INTO user_credentials(user_id,password_hash,must_change_password)
                   SELECT %s,c.password_hash,false FROM user_credentials c
                   JOIN users u ON u.id=c.user_id WHERE u.email='admin@test.invalid'""",
                (reader,),
            )
            db.execute(
                """INSERT INTO user_role_assignments(user_id,role_id)
                   SELECT %s,a.role_id FROM user_role_assignments a
                   JOIN users u ON u.id=a.user_id WHERE u.email='admin@test.invalid'""",
                (reader,),
            )


class PreviewResident(office_pool.Resident):
    def __init__(self, root, binary, *, selector):
        super().__init__(root, binary)
        self.selector = selector

    def embedded_preview(self, source):
        if source.parent != self.root and self.selector.read_text() == "command":
            return False
        return super().embedded_preview(source)

    def start_fallback(self, deadline):
        raise RuntimeError("The comparison requires embedded PyUNO in each slot")


def comparison_supervisor(control, count, binary, *, selector):
    resident = partial(PreviewResident, selector=selector)
    with patch.object(office_pool, "Resident", resident):
        office_pool.supervise(control, count, binary)
