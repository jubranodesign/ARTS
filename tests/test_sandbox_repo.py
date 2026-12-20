import io
import os
import tarfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.sandbox_api import create_app
from shared.sandbox_repo import (
    SandboxRepoError,
    prepare_sandbox_repo,
    reset_sandbox_repo_cache,
    sync_test_file_from_files,
)
from shared.snapshot_store import LocalSnapshotStore


def _tarball_bytes() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        data = b"def fetch_studies():\n    return []\n"
        info = tarfile.TarInfo(name="acme-demo-abc123/scraper_service/scraper_api.py")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _enable_snapshot(monkeypatch, store_dir: Path, repo_dir: Path) -> None:
    monkeypatch.setenv("GITHUB_OWNER", "acme")
    monkeypatch.setenv("GITHUB_REPO", "demo")
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("SNAPSHOT_STORE_DIR", str(store_dir))
    monkeypatch.setenv("REPO_PATH", str(repo_dir))
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    reset_sandbox_repo_cache()


def test_prepare_without_github_uses_repo_path(monkeypatch, tmp_path):
    for name in ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REPO_PATH", str(tmp_path))
    reset_sandbox_repo_cache()
    assert prepare_sandbox_repo() == os.path.abspath(str(tmp_path))


def test_prepare_extracts_snapshot_into_repo_path(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    repo_dir = tmp_path / "repo"
    _enable_snapshot(monkeypatch, store_dir, repo_dir)
    LocalSnapshotStore(store_dir).put_archive("acme", "demo", "abc123", _tarball_bytes())

    root = prepare_sandbox_repo()

    assert Path(root) == repo_dir.resolve()
    assert (repo_dir / "scraper_service" / "scraper_api.py").is_file()


def test_mount_mode_does_not_call_files(monkeypatch, tmp_path):
    for name in ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REPO_PATH", str(tmp_path))

    def fail_read(*_args, **_kwargs):
        raise AssertionError("Files should not be called in mount mode")

    monkeypatch.setattr("shared.sandbox_repo.post_files_sync", fail_read)
    sync_test_file_from_files(str(tmp_path), "tests/test_sample.py")


def test_snapshot_run_pulls_the_test_file_from_files(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    repo_dir = tmp_path / "repo"
    _enable_snapshot(monkeypatch, store_dir, repo_dir)
    LocalSnapshotStore(store_dir).put_archive("acme", "demo", "abc123", _tarball_bytes())
    reads: list[str] = []

    def fake_read(path, payload):
        reads.append(payload["file_path"])
        return {"text": "", "content": "def test_ok():\n    assert True\n"}

    monkeypatch.setattr("shared.sandbox_repo.post_files_sync", fake_read)
    monkeypatch.setattr(
        "utils.testing.subprocess.run",
        lambda *args, **kwargs: type("R", (), {"returncode": 0, "stdout": "1 passed", "stderr": ""})(),
    )

    with TestClient(create_app()) as client:
        health = client.get("/health")
        first = client.post("/run", json={"test_path": "tests/test_generated.py"})
        second = client.post("/run", json={"test_path": "tests/test_generated.py"})

    assert health.status_code == 200
    assert health.json()["repo_exists"] is True
    assert first.status_code == 200
    assert first.json()["status"] == "passed"
    assert second.json()["status"] == "passed"
    assert reads == ["tests/test_generated.py", "tests/test_generated.py"]
    assert (repo_dir / "tests" / "test_generated.py").read_text(encoding="utf-8") == (
        "def test_ok():\n    assert True\n"
    )


def test_snapshot_run_fails_when_files_read_fails(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    repo_dir = tmp_path / "repo"
    _enable_snapshot(monkeypatch, store_dir, repo_dir)
    LocalSnapshotStore(store_dir).put_archive("acme", "demo", "abc123", _tarball_bytes())
    monkeypatch.setattr(
        "shared.sandbox_repo.post_files_sync",
        lambda *_args, **_kwargs: "Error calling Files /read: HTTP 403",
    )

    with TestClient(create_app()) as client:
        response = client.post("/run", json={"test_path": "tests/test_generated.py"})

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert "HTTP 403" in response.json()["logs"]


def test_missing_archive_without_token_raises(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    store_dir.mkdir()
    _enable_snapshot(monkeypatch, store_dir, tmp_path / "repo")
    with pytest.raises(SandboxRepoError, match="GITHUB_TOKEN"):
        prepare_sandbox_repo()
