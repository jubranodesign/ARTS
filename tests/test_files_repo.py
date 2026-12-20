import io
import os
import tarfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.files_api import create_app
from shared.files_repo import FilesRepoError, prepare_files_repo, reset_files_repo_cache
from shared.snapshot_store import LocalSnapshotStore


def _tarball_bytes() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        data = b"hello\n"
        info = tarfile.TarInfo(name="acme-demo-abc123/src/foo.py")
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
    reset_files_repo_cache()


def test_prepare_without_github_uses_repo_path(monkeypatch, tmp_path):
    for name in ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REPO_PATH", str(tmp_path))
    reset_files_repo_cache()
    assert prepare_files_repo() == os.path.abspath(str(tmp_path))


def test_prepare_extracts_snapshot_into_repo_path(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    repo_dir = tmp_path / "repo"
    _enable_snapshot(monkeypatch, store_dir, repo_dir)
    LocalSnapshotStore(store_dir).put_archive("acme", "demo", "abc123", _tarball_bytes())

    root = prepare_files_repo()

    assert Path(root) == repo_dir.resolve()
    assert (repo_dir / "src" / "foo.py").read_text(encoding="utf-8") == "hello\n"


def test_write_survives_the_next_prepare(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    repo_dir = tmp_path / "repo"
    _enable_snapshot(monkeypatch, store_dir, repo_dir)
    LocalSnapshotStore(store_dir).put_archive("acme", "demo", "abc123", _tarball_bytes())

    root = Path(prepare_files_repo())
    written = root / "tests" / "test_new.py"
    written.parent.mkdir(parents=True)
    written.write_text("x = 1\n", encoding="utf-8")

    prepare_files_repo()
    assert written.read_text(encoding="utf-8") == "x = 1\n"


def test_missing_archive_without_token_raises(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    store_dir.mkdir()
    _enable_snapshot(monkeypatch, store_dir, tmp_path / "repo")
    with pytest.raises(FilesRepoError, match="GITHUB_TOKEN"):
        prepare_files_repo()


def test_files_http_reads_extracted_snapshot(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    repo_dir = tmp_path / "repo"
    _enable_snapshot(monkeypatch, store_dir, repo_dir)
    LocalSnapshotStore(store_dir).put_archive("acme", "demo", "abc123", _tarball_bytes())

    with TestClient(create_app()) as client:
        health = client.get("/health")
        read = client.post(
            "/read",
            json={"file_path": "src/foo.py", "response_format": "content"},
        )
        write = client.post(
            "/write",
            json={"file_path": "tests/test_new.py", "content": "x = 1\n"},
        )

    assert health.status_code == 200
    assert health.json()["repo_exists"] is True
    assert read.status_code == 200
    assert read.json()["content"] == "hello\n"
    assert write.status_code == 200
    assert (repo_dir / "tests" / "test_new.py").is_file()
