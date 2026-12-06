import asyncio

import pytest
from fastapi.testclient import TestClient

from graph.thread_lock import ThreadBusyError, hold_thread_lock, thread_lock_key
from services.graph_api import create_app


def test_thread_lock_key_is_stable():
    assert thread_lock_key("run-1") == "arts-graph-thread:run-1"


class _Cursor:
    def __init__(self, locked: bool):
        self._locked = locked

    async def fetchone(self):
        return (self._locked,)


class _Conn:
    def __init__(self, locked: bool):
        self.locked = locked
        self.closed = False
        self.sql: list[str] = []

    async def execute(self, sql, params=None):
        self.sql.append(sql)
        return _Cursor(self.locked)

    async def close(self):
        self.closed = True


def test_hold_thread_lock_rejects_when_already_held(monkeypatch):
    conn = _Conn(locked=False)

    async def connect(*_args, **_kwargs):
        return conn

    monkeypatch.setattr("graph.thread_lock.AsyncConnection.connect", connect)
    monkeypatch.setattr("graph.thread_lock.get_database_url", lambda: "postgresql://localhost/arts")

    async def attempt():
        async with hold_thread_lock("same-thread"):
            pass

    with pytest.raises(ThreadBusyError):
        asyncio.run(attempt())
    assert conn.closed
    assert not any("pg_advisory_unlock" in sql for sql in conn.sql)


def test_hold_thread_lock_unlocks_after_the_run(monkeypatch):
    conn = _Conn(locked=True)

    async def connect(*_args, **_kwargs):
        return conn

    monkeypatch.setattr("graph.thread_lock.AsyncConnection.connect", connect)
    monkeypatch.setattr("graph.thread_lock.get_database_url", lambda: "postgresql://localhost/arts")

    async def attempt():
        async with hold_thread_lock("same-thread"):
            assert "pg_try_advisory_lock" in conn.sql[0]

    asyncio.run(attempt())
    assert conn.closed
    assert any("pg_advisory_unlock" in sql for sql in conn.sql)


def test_post_runs_returns_409_when_thread_is_busy(monkeypatch):
    monkeypatch.setattr(
        "services.graph_api.service_repo_root",
        lambda _path: "/workspace/repo",
    )

    async def busy(*_args, **_kwargs):
        raise ThreadBusyError("run-already-going")

    monkeypatch.setattr("services.graph_api.run_graph_async", busy)
    with TestClient(create_app()) as client:
        response = client.post(
            "/runs",
            json={"user_task": "generate tests", "thread_id": "run-already-going"},
        )
    assert response.status_code == 409
    assert "already running" in response.json()["detail"]
