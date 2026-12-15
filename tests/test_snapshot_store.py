import pytest

from shared.snapshot_store import (
    LocalSnapshotStore,
    SnapshotStoreError,
    local_snapshot_store_from_env,
    snapshot_object_key,
)


def test_object_key_matches_bucket_layout():
    assert snapshot_object_key("acme", "demo", "abc123") == "acme/demo/abc123.tar.gz"


def test_put_and_get_round_trip(tmp_path):
    store = LocalSnapshotStore(tmp_path)
    payload = b"gzip-bytes"

    path = store.put_archive("acme", "demo", "abc123", payload)

    assert path == tmp_path / "acme" / "demo" / "abc123.tar.gz"
    assert path.read_bytes() == payload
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
