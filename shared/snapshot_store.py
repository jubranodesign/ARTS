"""Store a repository tarball under ``{owner}/{repo}/{sha}.tar.gz``.

``SNAPSHOT_STORE_DIR`` writes that key on disk. ``GCS_BUCKET`` uploads the same
key to ``gs://<bucket>/{owner}/{repo}/{sha}.tar.gz``. When the bucket is unset,
callers keep the directory store. This module does not download from GitHub
and does not run ingest.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx


class SnapshotStoreError(RuntimeError):
    """The archive could not be stored or read."""


class SnapshotStore(Protocol):
    """Save and load a tarball. Disk and bucket each implement this on their own."""

    def put_archive(self, owner: str, repo: str, sha: str, payload: bytes) -> str:
        """Store the gzip bytes and return where they were written."""

    def get_archive(self, owner: str, repo: str, sha: str) -> bytes:
        """Return the gzip bytes for this owner, repo, and sha."""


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

    def put_archive(self, owner: str, repo: str, sha: str, payload: bytes) -> str:
        if not payload:
            raise SnapshotStoreError("Refusing to store an empty tarball.")
        path = self._path_for(owner, repo, sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return str(path)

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


class GcsSnapshotStore:
    """Upload and download tarball bytes in a GCS bucket. Same key as the directory store."""

    _UPLOAD = "https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o"
    _OBJECT = "https://storage.googleapis.com/storage/v1/b/{bucket}/o/{name}"
    _METADATA = (
        "http://metadata.google.internal/computeMetadata/v1/"
        "instance/service-accounts/default/token"
    )

    def __init__(
        self,
        bucket: str,
        *,
        token: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._bucket = _bucket_name(bucket)
        self._token = (token or "").strip() or None
        self._client = client

    @property
    def bucket(self) -> str:
        return self._bucket

    def put_archive(self, owner: str, repo: str, sha: str, payload: bytes) -> str:
        if not payload:
            raise SnapshotStoreError("Refusing to store an empty tarball.")
        key = snapshot_object_key(owner, repo, sha)
        url = self._UPLOAD.format(bucket=quote(self._bucket, safe=""))
        response = self._request(
            "POST",
            url,
            params={"uploadType": "media", "name": key},
            content=payload,
            content_type="application/gzip",
        )
        _raise_for_status(response, f"upload {key}")
        return f"gs://{self._bucket}/{key}"

    def get_archive(self, owner: str, repo: str, sha: str) -> bytes:
        key = snapshot_object_key(owner, repo, sha)
        url = self._OBJECT.format(
            bucket=quote(self._bucket, safe=""),
            name=quote(key, safe=""),
        )
        response = self._request("GET", url, params={"alt": "media"})
        if response.status_code == 404:
            raise SnapshotStoreError(f"Snapshot archive not found: {key}")
        _raise_for_status(response, f"download {key}")
        return response.content

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._bearer()}"}
        content_type = kwargs.pop("content_type", None)
        if content_type:
            headers["Content-Type"] = content_type
        owns_client = self._client is None
        http = self._client or httpx.Client(timeout=120.0)
        try:
            return http.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise SnapshotStoreError(f"GCS request failed: {exc}") from exc
        finally:
            if owns_client:
                http.close()

    def _bearer(self) -> str:
        if self._token:
            return self._token
        env_token = (os.getenv("GCS_ACCESS_TOKEN") or "").strip()
        if env_token:
            return env_token
        return _metadata_access_token(self._client)


def gcs_snapshot_store_from_env() -> GcsSnapshotStore:
    """Build a store from ``GCS_BUCKET``."""
    bucket = (os.getenv("GCS_BUCKET") or "").strip()
    if not bucket:
        raise SnapshotStoreError(
            "GCS_BUCKET is required for the bucket snapshot store."
        )
    return GcsSnapshotStore(bucket)


def snapshot_store_from_env() -> SnapshotStore:
    """Use the bucket when ``GCS_BUCKET`` is set, otherwise the local directory."""
    if (os.getenv("GCS_BUCKET") or "").strip():
        return gcs_snapshot_store_from_env()
    return local_snapshot_store_from_env()


def _bucket_name(value: str) -> str:
    text = (value or "").strip()
    if text.startswith("gs://"):
        text = text[len("gs://") :]
    text = text.strip("/")
    if not text or "/" in text or "\\" in text or " " in text:
        raise SnapshotStoreError(f"Invalid GCS bucket: {value!r}")
    return text


def _raise_for_status(response: httpx.Response, action: str) -> None:
    if response.status_code < 400:
        return
    detail = (response.text or "").strip()
    suffix = f": {detail}" if detail else ""
    raise SnapshotStoreError(
        f"GCS {action} failed: HTTP {response.status_code}{suffix}"
    )


def _metadata_access_token(client: httpx.Client | None) -> str:
    """Token from the GCP metadata server (Cloud Run service account)."""
    owns_client = client is None
    http = client or httpx.Client(timeout=5.0)
    try:
        response = http.get(
            GcsSnapshotStore._METADATA,
            headers={"Metadata-Flavor": "Google"},
        )
    except httpx.HTTPError as exc:
        raise SnapshotStoreError(
            "Could not obtain a GCS access token. Set GCS_ACCESS_TOKEN, or run "
            f"where the metadata server is available. {exc}"
        ) from exc
    finally:
        if owns_client:
            http.close()
    if response.status_code >= 400:
        raise SnapshotStoreError(
            "Could not obtain a GCS access token from the metadata server: "
            f"HTTP {response.status_code}"
        )
    token = ""
    try:
        token = str(response.json().get("access_token") or "").strip()
    except ValueError:
        token = ""
    if not token:
        raise SnapshotStoreError(
            "The metadata server did not return an access_token. "
            "Set GCS_ACCESS_TOKEN or grant the service account storage access."
        )
    return token


def _segment(value: str, label: str) -> str:
    text = (value or "").strip()
    if not text or text in (".", "..") or "/" in text or "\\" in text:
        raise SnapshotStoreError(f"Invalid snapshot {label}: {value!r}")
    return text
