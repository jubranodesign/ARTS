import os
from pathlib import Path

import pytest

from services.rag_api import create_app
from shared.github_tarball import GitHubTarballError
from shared.ingest_snapshot import prepare_ingest_repo


def _enable_snapshot(monkeypatch, store_dir: Path) -> None:
    monkeypatch.setenv("GITHUB_OWNER", "acme")
    monkeypatch.setenv("GITHUB_REPO", "demo")
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("SNAPSHOT_STORE_DIR", str(store_dir))
    monkeypatch.delenv("GCS_BUCKET", raising=False)


def test_prepare_without_github_uses_repo_path(monkeypatch, tmp_path):
    for name in ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REPO_PATH", str(tmp_path))

    root, cleanup = prepare_ingest_repo(None)

    assert root == os.path.abspath(str(tmp_path))
    cleanup()
    assert tmp_path.is_dir()


def test_prepare_stores_archive_and_cleanup_removes_extract(monkeypatch, tmp_path):
    store_dir = tmp_path / "store"
    _enable_snapshot(monkeypatch, store_dir)

    def fake_fetch(owner, repo, ref, token, client=None):
        assert (owner, repo, ref, token) == ("acme", "demo", "abc123", "secret")
        return b"gzip-bytes"

    def fake_extract(payload, dest_dir=None):
        assert payload == b"gzip-bytes"
        inner = Path(dest_dir) / "acme-demo-abc123"
        inner.mkdir()
        (inner / "mod.py").write_text("x", encoding="utf-8")
        return inner

    monkeypatch.setattr("shared.ingest_snapshot.fetch_github_tarball_bytes", fake_fetch)
    monkeypatch.setattr("shared.ingest_snapshot.extract_github_tarball", fake_extract)

    root, cleanup = prepare_ingest_repo(None)

    assert Path(root, "mod.py").is_file()
    assert (store_dir / "acme" / "demo" / "abc123.tar.gz").read_bytes() == b"gzip-bytes"
    parent = Path(root).parent
    cleanup()
    assert not parent.exists()


def test_prepare_incomplete_github_config_raises(monkeypatch):
    monkeypatch.setenv("GITHUB_OWNER", "acme")
    monkeypatch.delenv("GITHUB_REPO", raising=False)
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    with pytest.raises(GitHubTarballError, match="incomplete"):
        prepare_ingest_repo(None)


def test_ingest_http_uses_snapshot_then_deletes_it(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    store_dir = tmp_path / "store"
    _enable_snapshot(monkeypatch, store_dir)
    extracted: dict[str, str] = {}

    def fake_fetch(*_args, **_kwargs):
        return b"gzip-bytes"

    def fake_extract(_payload, dest_dir=None):
        inner = Path(dest_dir) / "tree"
        inner.mkdir()
        return inner

    def fake_run(_vdb, _mode, repo_root=None, provider=None):
        extracted["root"] = repo_root
        assert Path(repo_root).is_dir()
        return True

    monkeypatch.setattr("shared.ingest_snapshot.fetch_github_tarball_bytes", fake_fetch)
    monkeypatch.setattr("shared.ingest_snapshot.extract_github_tarball", fake_extract)
    monkeypatch.setattr("services.rag_api.run_ingestion_mode", fake_run)

    with TestClient(create_app(vdb=object())) as client:
        response = client.post("/ingest", json={"mode": "source"})

    assert response.status_code == 200
    assert response.json()["repo_path"] == extracted["root"]
    assert not Path(extracted["root"]).exists()
    assert (store_dir / "acme" / "demo" / "abc123.tar.gz").read_bytes() == b"gzip-bytes"
