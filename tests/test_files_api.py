import os

import pytest
from fastapi.testclient import TestClient

from services.files_api import create_app


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REPO_PATH", str(tmp_path))
    sample = tmp_path / "src" / "foo.py"
    sample.parent.mkdir(parents=True)
    sample.write_text("hello\n", encoding="utf-8")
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


def test_read_success(client):
    response = client.post("/read", json={"file_path": "src/foo.py"})
    assert response.status_code == 200
    text = response.json()["text"]
    assert "SUCCESS: File read from absolute path:" in text
    assert "hello" in text


def test_read_content_format(client):
    response = client.post(
        "/read",
        json={"file_path": "src/foo.py", "response_format": "content"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "hello\n"
    assert body["text"] == ""


def test_read_missing(client):
    response = client.post("/read", json={"file_path": "nope.py"})
    assert response.status_code == 200
    text = response.json()["text"]
    assert "Error: File not found" in text


def test_read_rejects_client_repo_path(client, repo):
    response = client.post(
        "/read",
        json={"file_path": "src/foo.py", "repo_path": str(repo) + "_other"},
    )
    assert response.status_code == 400
    assert "Do not send repo_path" in response.json()["detail"]


def test_write(client, repo):
    response = client.post(
        "/write",
        json={"file_path": "tests/test_new.py", "content": "x = 1\n"},
    )
    assert response.status_code == 200
    text = response.json()["text"]
    assert "SUCCESS: File written" in text
    written = repo / "tests" / "test_new.py"
    assert written.read_text(encoding="utf-8") == "x = 1\n"


def test_patch_success(client, repo):
    patch = """<<<<<<< SEARCH
hello
=======
world
>>>>>>> REPLACE"""
    response = client.post(
        "/patch",
        json={"file_path": "src/foo.py", "patch_content": patch},
    )
    assert response.status_code == 200
    text = response.json()["text"]
    assert "Successfully patched" in text
    assert (repo / "src" / "foo.py").read_text(encoding="utf-8") == "world\n"


def test_patch_begin_patch(client, repo):
    patch = """*** Begin Patch
*** Update File: src/foo.py
@@
-hello
+world
*** End Patch"""
    response = client.post(
        "/patch",
        json={"file_path": "src/foo.py", "patch_content": patch},
    )
    assert response.status_code == 200
    text = response.json()["text"]
    assert "Successfully patched" in text
    assert (repo / "src" / "foo.py").read_text(encoding="utf-8") == "world\n"