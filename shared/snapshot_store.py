"""Store a repository tarball under ``{owner}/{repo}/{sha}.tar.gz``.

The local implementation writes that key under ``SNAPSHOT_STORE_DIR``.
A later cloud implementation can upload the same key to
``gs://<bucket>/{owner}/{repo}/{sha}.tar.gz`` without changing callers.
This module does not download from GitHub and does not run ingest.
"""

from __future__ import annotations

import os
from pathlib import Path


class SnapshotStoreError(RuntimeError):
    """The archive could not be stored or read."""


def snapshot_object_key(owner: str, repo: str, sha: str) -> str:
    """Relative object key shared by the local directory and a future bucket."""
    return f"{_segment(owner, 'owner')}/{_segment(repo, 'repo')}/{_segment(sha, 'sha')}.tar.gz"


class LocalSnapshotStore:
    """Write and read tarball bytes under a directory on disk."""

    def __init__(self, root: str | Path) -> None:
        text = str(root).strip()
        if not text:
            raise SnapshotStoreError("Snapshot store directory is empty.")
        self._root = Path(text).expanduser().resolve()

    @property
    def root(self) -> Path:
        return self._root

    def put_archive(self, owner: str, repo: str, sha: str, payload: bytes) -> Path:
        if not payload:
            raise SnapshotStoreError("Refusing to store an empty tarball.")
        path = self._path_for(owner, repo, sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return path

    def get_archive(self, owner: str, repo: str, sha: str) -> bytes:
        path = self._path_for(owner, repo, sha)
        if not path.is_file():
            raise SnapshotStoreError(f"Snapshot archive not found: {snapshot_object_key(owner, repo, sha)}")
        return path.read_bytes()

    def _path_for(self, owner: str, repo: str, sha: str) -> Path:
        relative = Path(snapshot_object_key(owner, repo, sha))
        path = (self._root / relative).resolve()
        if path != self._root and self._root not in path.parents:
            raise SnapshotStoreError(f"Snapshot path escapes the store: {relative}")
        return path


def local_snapshot_store_from_env() -> LocalSnapshotStore:
    """Build a store from ``SNAPSHOT_STORE_DIR``."""
    root = (os.getenv("SNAPSHOT_STORE_DIR") or "").strip()
    if not root:
        raise SnapshotStoreError(
            "SNAPSHOT_STORE_DIR is required. Set it to a local directory that "
            "will hold {owner}/{repo}/{sha}.tar.gz."
        )
    return LocalSnapshotStore(root)


def _segment(value: str, label: str) -> str:
    text = (value or "").strip()
    if not text or text in (".", "..") or "/" in text or "\\" in text:
        raise SnapshotStoreError(f"Invalid snapshot {label}: {value!r}")
    return text
