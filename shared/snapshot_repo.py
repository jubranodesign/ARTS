"""Repo root for services that can open a GitHub snapshot.

Unset GitHub coordinates keep the mounted ``REPO_PATH``. When owner, repo, and
sha are set, extract that snapshot into ``REPO_PATH`` and keep it. Local Compose
leaves the coordinates unset.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import threading
from pathlib import Path

from shared.github_tarball import (
    GitHubTarballError,
    extract_github_tarball,
    fetch_github_tarball_bytes,
)
from shared.paths import get_repo_path
from shared.repo_cli import service_repo_root
from shared.snapshot_store import SnapshotStoreError, snapshot_store_from_env

logger = logging.getLogger(__name__)

_COORDINATES = ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA")
_MARKER = ".arts-snapshot"
_lock = threading.Lock()
_ready_key: str | None = None


class SnapshotRepoError(RuntimeError):
    """The service repo could not be prepared."""


def prepare_snapshot_repo(request_repo_path: str | None = None) -> str:
    """Return the repo root, extracting the cloud snapshot when configured."""
    try:
        service_repo_root(request_repo_path)
    except RuntimeError as exc:
        raise SnapshotRepoError(str(exc)) from exc
    spec = snapshot_spec()
    root = get_repo_path()
    if spec is None:
        return root
    with _lock:
        _ensure_extracted(root, spec)
    return root


def snapshot_spec() -> dict[str, str] | None:
    """GitHub coordinates for the snapshot, or None for the mount."""
    values = {name: (os.getenv(name) or "").strip() for name in _COORDINATES}
    if not any(values.values()):
        return None
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise SnapshotRepoError(
            "GitHub snapshot config is incomplete: "
            + ", ".join(missing)
            + ". Set GITHUB_OWNER, GITHUB_REPO, and GITHUB_SHA, "
            "or leave them unset to use REPO_PATH."
        )
    return {
        "owner": values["GITHUB_OWNER"],
        "repo": values["GITHUB_REPO"],
        "sha": values["GITHUB_SHA"],
        "token": (os.getenv("GITHUB_TOKEN") or "").strip(),
    }


def reset_snapshot_repo_cache() -> None:
    """Clear the in-process extract marker. Tests use this between cases."""
    global _ready_key
    _ready_key = None


def _ensure_extracted(root: str, spec: dict[str, str]) -> None:
    global _ready_key
    dest = Path(root)
    key = f"{spec['owner']}/{spec['repo']}@{spec['sha']}"
    marker = dest / _MARKER
    if (
        _ready_key == key
        and dest.is_dir()
        and marker.is_file()
        and marker.read_text(encoding="utf-8").strip() == key
    ):
        return
    payload = _snapshot_bytes(spec)
    parent = Path(tempfile.mkdtemp(prefix="arts-repo-"))
    try:
        extracted = extract_github_tarball(payload, parent)
        dest.mkdir(parents=True, exist_ok=True)
        _replace_tree(extracted, dest)
        marker.write_text(key, encoding="utf-8")
    except (GitHubTarballError, OSError) as exc:
        raise SnapshotRepoError(str(exc)) from exc
    finally:
        shutil.rmtree(parent, ignore_errors=True)
    _ready_key = key
    logger.info("Repo %s extracted to %s", key, dest)


def _snapshot_bytes(spec: dict[str, str]) -> bytes:
    try:
        store = snapshot_store_from_env()
    except SnapshotStoreError as exc:
        raise SnapshotRepoError(str(exc)) from exc
    try:
        payload = store.get_archive(spec["owner"], spec["repo"], spec["sha"])
        logger.info(
            "Loaded snapshot %s/%s@%s from the snapshot store",
            spec["owner"],
            spec["repo"],
            spec["sha"],
        )
        return payload
    except SnapshotStoreError:
        token = spec["token"]
        if not token:
            raise SnapshotRepoError(
                "Snapshot archive is missing and GITHUB_TOKEN is unset. "
                "Run ingest first, or set GITHUB_TOKEN so the service can download it."
            )
        try:
            payload = fetch_github_tarball_bytes(
                spec["owner"], spec["repo"], spec["sha"], token
            )
            locator = store.put_archive(
                spec["owner"], spec["repo"], spec["sha"], payload
            )
        except (GitHubTarballError, SnapshotStoreError) as exc:
            raise SnapshotRepoError(str(exc)) from exc
        logger.info("Stored snapshot at %s", locator)
        return payload


def _replace_tree(src: Path, dest: Path) -> None:
    for child in dest.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    for child in src.iterdir():
        target = dest / child.name
        if child.is_dir():
            shutil.copytree(child, target)
        else:
            shutil.copy2(child, target)
