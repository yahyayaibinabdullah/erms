"""Check the SPM-05 selectors before movement review."""

from .test_physical_placement import BASE, move_box, register, setup_storage


def test_exclude_full_and_reserved_destinations_before_paging(client):
    site, _, slots = setup_storage(client, count=8)
    box = register(client, site)
    response = move_box(client, box, current_space_id=slots[0], assigned_space_id=slots[1])
    assert response.status_code == 200, response.text

    def read(destination=True, **params):
        response = client.get(
            BASE + "/bulk/spaces", params=dict(site_id=site["id"], destination=destination, **params)
        )
        assert response.status_code == 200, response.text
        return response.json()

    assert not read(q="  ")["items"]
    assert not read(ceiling_id=99999)["items"]
    assert not read(kind="slot", loose=True)["items"]
    first = read(kind="slot", ceiling_id=1)
    assert [r["id"] for r in first["items"]] == slots[2:7] and first["has_more"]
    last = read(kind="slot", ceiling_id=1, offset=5)
    assert [r["id"] for r in last["items"]] == slots[7:] and not last["has_more"]
    source = read(False, kind="slot")
    assert [r["id"] for r in source["items"]] == slots[:5]
    assert [r["available"] for r in source["items"]] == [0, 0, 1, 1, 1]


def test_group_selection_has_no_implicit_listing(client):
    site, _, (slot,) = setup_storage(client, count=1)
    box = register(client, site)
    assert move_box(client, box, current_space_id=slot).status_code == 200
    for kind in ("box", "aggregation"):
        for params in (dict(q="  "), dict(q="BX", space_id=slot, classification_id=1)):
            response = client.get(BASE + "/bulk/units", params=dict(kind=kind, site_id=site["id"], **params))
            assert response.status_code == 200 and response.json() == {"items": [], "has_more": False}
    response = client.get(
        BASE + "/bulk/spaces", params=dict(destination=True, site_id=site["id"], ceiling_id=1)
    )
    assert response.status_code == 200 and not response.json()["items"]
    response = client.get(BASE + "/bulk/units", params=dict(kind="box", space_id=0))
    assert response.status_code == 200 and not response.json()["items"]


def test_security_only_search_respects_inactive_spaces_and_site_access(client):
    site, role, (one, two) = setup_storage(client)
    params = dict(site_id=site["id"], destination=True, ceiling_id=1)
    route = BASE + "/bulk/spaces"

    def ids(**changes):
        result = client.get(route, params={**params, **changes})
        assert result.status_code == 200, result.text
        return [r["id"] for r in result.json()["items"]]

    assert ids() == [site["id"], one, two]
    for key in (one, two):
        path = f"{BASE}/nodes/{key}"
        node = client.get(path).json()
        fields = {k: node[k] for k in ("name", "code", "storage_order", "security_level_id")}
        result = client.put(path, headers={"If-Match": str(node["version"])},
                            json=dict(fields, deactivated=True, deactivation_reason="Maintenance"))
        assert result.status_code == 200, result.text
        assert ids() == ([site["id"], two] if key == one else [])
    assert ids(destination=False) == [site["id"], one, two]
    assert client.delete(f"{BASE}/sites/{site['id']}/grants/{role}/aggregation.location.change").status_code == 204
    assert not ids(destination=False)
    assert not ids()


def test_timeout_then_retry_through_api(client, monkeypatch):
    import psycopg
    from backend.services.api import physical_bulk_options as selectors

    site, _, (one,) = setup_storage(client, count=1)
    params = dict(site_id=site["id"], destination=True, kind="slot")
    real = psycopg.Connection.execute

    def delay(connection, statement, *args, **kwargs):
        if isinstance(statement, str) and statement.startswith(selectors._TREE):
            real(connection, "SELECT pg_sleep(1)")
        return real(connection, statement, *args, **kwargs)

    with monkeypatch.context() as changes:
        changes.setattr(selectors, "SELECTOR_TIMEOUT_MS", 100)
        changes.setattr(psycopg.Connection, "execute", delay)
        result = client.get(BASE + "/bulk/spaces", params=params)
        assert result.status_code == 504 and result.json()["detail"] == "selector_timeout"
    assert [r["id"] for r in client.get(BASE + "/bulk/spaces", params=params).json()["items"]] == [one]


def test_disconnect_cancels_statement_and_restores_timeout(client):
    import asyncio
    import os
    import time
    from types import SimpleNamespace

    import psycopg
    import pytest
    from contextlib import asynccontextmanager
    from fastapi import HTTPException
    from backend.services.api.physical_bulk_options import _selector_connection

    async def check(conn):
        started = asyncio.Event()

        async def receive():
            await started.wait()
            await asyncio.sleep(0.1)
            return {"type": "http.disconnect"}

        get_limit = lambda: conn.execute("SHOW statement_timeout").fetchone()[0]
        original = await asyncio.to_thread(get_limit)
        begin = time.monotonic()
        with pytest.raises(HTTPException) as caught:
            with conn.transaction():
                async with asynccontextmanager(_selector_connection)(SimpleNamespace(receive=receive), conn):
                    started.set()
                    await asyncio.to_thread(conn.execute, "SELECT pg_sleep(9)")
        assert caught.value.status_code == 504
        assert time.monotonic() - begin < 3
        assert await asyncio.to_thread(get_limit) == original

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        asyncio.run(check(conn))


def test_local_reload_ignores_runtime_diagnostics(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from uvicorn import Config
    from uvicorn.supervisors.watchfilesreload import FileFilter
    from backend.services.api import launcher

    runtime = tmp_path / ".runtime"
    runtime.mkdir()
    monkeypatch.setattr(launcher, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(launcher, "launcher_pool", lambda *args: nullcontext())
    monkeypatch.setattr(launcher.picklist_pool, "launcher_pool", lambda *args: nullcontext())
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.setenv("API_RELOAD", "true")
    monkeypatch.setenv("API_WORKERS", "1")
    settings = {}
    monkeypatch.setattr(launcher.uvicorn, "run", lambda app, **options: settings.update(options))
    launcher.main()
    include = FileFilter(Config("app:api", reload=True, reload_dirs=[str(tmp_path)],
                                reload_excludes=settings["reload_excludes"], log_config=None))
    assert not include(runtime / "diagnostics" / "selector.py")
    assert include(tmp_path / "backend" / "selector.py")

