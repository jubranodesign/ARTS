from pathlib import Path

import httpx
import pytest

from shared.snapshot_store import (
    GcsSnapshotStore,
    LocalSnapshotStore,
    SnapshotStoreError,
    local_snapshot_store_from_env,
    snapshot_object_key,
    snapshot_store_from_env,
)


def test_object_key_matches_bucket_layout():
    assert snapshot_object_key("acme", "demo", "abc123") == "acme/demo/abc123.tar.gz"


def test_put_and_get_round_trip(tmp_path):
    store = LocalSnapshotStore(tmp_path)
    payload = b"gzip-bytes"

    path = store.put_archive("acme", "demo", "abc123", payload)

    assert Path(path) == tmp_path / "acme" / "demo" / "abc123.tar.gz"
    assert Path(path).read_bytes() == payload
    assert store.get_archive("acme", "demo", "abc123") == payload


def test_empty_payload_is_refused(tmp_path):
    store = LocalSnapshotStore(tmp_path)
    with pytest.raises(SnapshotStoreError, match="empty"):
        store.put_archive("acme", "demo", "abc123", b"")
    assert not (tmp_path / "acme").exists()


def test_parent_segment_is_rejected(tmp_path):
    store = LocalSnapshotStore(tmp_path)
    with pytest.raises(SnapshotStoreError, match="Invalid snapshot owner"):
        store.put_archive("..", "demo", "abc123", b"gzip")
    assert list(tmp_path.iterdir()) == []


def test_missing_archive_raises(tmp_path):
    store = LocalSnapshotStore(tmp_path)
    with pytest.raises(SnapshotStoreError, match="not found"):
        store.get_archive("acme", "demo", "missing")


def test_store_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPSHOT_STORE_DIR", str(tmp_path))
    store = local_snapshot_store_from_env()
    store.put_archive("acme", "demo", "abc123", b"gzip")
    assert (tmp_path / "acme" / "demo" / "abc123.tar.gz").is_file()


def test_missing_env_raises(monkeypatch):
    monkeypatch.delenv("SNAPSHOT_STORE_DIR", raising=False)
    with pytest.raises(SnapshotStoreError, match="SNAPSHOT_STORE_DIR"):
        local_snapshot_store_from_env()


def test_gcs_put_and_get_use_the_same_object_key():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(200, content=b"gzip-bytes")
        return httpx.Response(200, json={"name": "acme/demo/abc123.tar.gz"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        store = GcsSnapshotStore("gs://arts-repos/", token="ya29.test", client=client)
        locator = store.put_archive("acme", "demo", "abc123", b"gzip-bytes")
        body = store.get_archive("acme", "demo", "abc123")

    assert locator == "gs://arts-repos/acme/demo/abc123.tar.gz"
    assert body == b"gzip-bytes"
    upload, download = seen
    assert upload.headers["Authorization"] == "Bearer ya29.test"
    assert upload.headers["Content-Type"] == "application/gzip"
    assert upload.content == b"gzip-bytes"
    assert "uploadType=media" in str(upload.url)
    assert "name=acme%2Fdemo%2Fabc123.tar.gz" in str(upload.url)
    assert "/o/acme%2Fdemo%2Fabc123.tar.gz" in str(download.url)
    assert "alt=media" in str(download.url)


def test_gcs_empty_payload_does_not_call_http():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("GCS should not be called")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        store = GcsSnapshotStore("arts-repos", token="ya29.test", client=client)
        with pytest.raises(SnapshotStoreError, match="empty"):
            store.put_archive("acme", "demo", "abc123", b"")


def test_gcs_http_error_raises():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="forbidden")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        store = GcsSnapshotStore("arts-repos", token="ya29.test", client=client)
        with pytest.raises(SnapshotStoreError, match="HTTP 403"):
            store.put_archive("acme", "demo", "abc123", b"gzip")


def test_bucket_wins_over_local_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPSHOT_STORE_DIR", str(tmp_path))
    monkeypatch.setenv("GCS_BUCKET", "arts-repos")
    store = snapshot_store_from_env()
    assert isinstance(store, GcsSnapshotStore)
    assert store.bucket == "arts-repos"


def test_missing_bucket_keeps_local_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.setenv("SNAPSHOT_STORE_DIR", str(tmp_path))
    store = snapshot_store_from_env()
    assert isinstance(store, LocalSnapshotStore)
