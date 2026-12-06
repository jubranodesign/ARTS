import pytest
from fastapi.testclient import TestClient

from services.graph_api import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        "services.graph_api.service_repo_root",
        lambda _path: "/workspace/repo",
    )

    async def fake_run(_task, *, repo_path=None, overrides=None):
        return {
            "thread_id": overrides["thread_id"],
            "test_run_status": "passed",
            "test_file_path": "tests/test_x.py",
            "last_run_logs": None,
            "target_file": "pkg/x.py",
            "run_log_path": "/tmp/log.txt",
        }

    monkeypatch.setattr("services.graph_api.run_graph_async", fake_run)
    with TestClient(create_app()) as test_client:
        yield test_client


def test_post_runs_generates_unique_thread_id_when_omitted(client):
    body = {"user_task": "generate tests for pkg/x.py"}
    first = client.post("/runs", json=body)
    second = client.post("/runs", json=body)
    assert first.status_code == 200
    assert second.status_code == 200
    t1 = first.json()["thread_id"]
    t2 = second.json()["thread_id"]
    assert t1 != t2
    assert t1.startswith("run-")
    assert t2.startswith("run-")


def test_post_runs_honors_explicit_thread_id(client):
    body = {"user_task": "generate tests", "thread_id": "my-audit-thread"}
    response = client.post("/runs", json=body)
    assert response.status_code == 200
    assert response.json()["thread_id"] == "my-audit-thread"