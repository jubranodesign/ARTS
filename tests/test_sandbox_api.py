import os

import pytest
from fastapi.testclient import TestClient

from services.sandbox_api import create_app


class _Result:
    def __init__(self, returncode, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REPO_PATH", str(tmp_path))
    test_file = tmp_path / "tests" / "test_sample.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(repo):
    with TestClient(create_app()) as test_client:
        yield test_client


def test_health(client, repo):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert os.path.normpath(body["repo_path"]) == os.path.normpath(str(repo))
    assert body["repo_exists"] is True


def test_run_passed(client, monkeypatch):
    monkeypatch.setattr(
        "utils.testing.subprocess.run",
        lambda *args, **kwargs: _Result(0, stdout="1 passed"),
    )
    response = client.post("/run", json={"test_path": "tests/test_sample.py"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "passed"
    assert "1 passed" in body["logs"]


def test_run_missing_file(client):
    response = client.post("/run", json={"test_path": "tests/missing.py"})
    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert "not found" in response.json()["logs"]


def test_install_then_pytest(client, repo, monkeypatch):
    (repo / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return _Result(0, stdout="ok")

    monkeypatch.setattr("services.sandbox_api.subprocess.run", fake_run)
    monkeypatch.setattr("utils.testing.subprocess.run", fake_run)
    response = client.post(
        "/run",
        json={"test_path": "tests/test_sample.py", "install": True},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "passed"
    assert calls[0][1:4] == ["-m", "pip", "install"]
    assert calls[1][1:3] == ["-m", "pytest"]


def test_byor_runner(client, repo):
    arts = repo / ".arts"
    arts.mkdir()
    (arts / "runner.py").write_text(
        "def run_tests(full_path, repo_path, env=None, timeout=60):\n"
        "    return 'passed', 'custom runner'\n",
        encoding="utf-8",
    )
    response = client.post("/run", json={"test_path": "tests/test_sample.py"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "passed"
    assert body["logs"] == "custom runner"
