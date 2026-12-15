"""Choose the directory POST /ingest reads.

Unset GitHub coordinates keep the mounted ``REPO_PATH``. When owner, repo, sha,
and token are all set, download that commit, store the gzip bytes, and ingest
the extracted tree. The extracted tree is removed when the caller finishes.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from shared.github_tarball import (
    GitHubTarballError,
    extract_github_tarball,
    fetch_github_tarball_bytes,
)
from shared.repo_cli import service_repo_root
from shared.snapshot_store import snapshot_store_from_env

logger = logging.getLogger(__name__)

_COORDINATES = ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA")


def prepare_ingest_repo(
    request_repo_path: str | None = None,
) -> tuple[str, Callable[[], None]]:
    """Return ``(repo_root, cleanup)`` for one ingest.

    ``cleanup`` removes a snapshot directory. For a mounted repo it does nothing.
    """
    spec = _github_snapshot_spec()
    if spec is None:
        return service_repo_root(request_repo_path), _noop

    if request_repo_path and str(request_repo_path).strip():
        service_repo_root(request_repo_path)

    parent = Path(tempfile.mkdtemp(prefix="arts-repo-"))
    try:
        payload = fetch_github_tarball_bytes(
            spec["owner"], spec["repo"], spec["sha"], spec["token"]
        )
        locator = snapshot_store_from_env().put_archive(
            spec["owner"], spec["repo"], spec["sha"], payload
        )
        logger.info("Stored ingest snapshot at %s", locator)
        root = extract_github_tarball(payload, parent)
    except Exception:
        shutil.rmtree(parent, ignore_errors=True)
        raise
    logger.info(
        "Ingest snapshot %s/%s@%s extracted to %s",
        spec["owner"],
        spec["repo"],
        spec["sha"],
        root,
    )
    return str(root), lambda: shutil.rmtree(parent, ignore_errors=True)


def _github_snapshot_spec() -> dict[str, str] | None:
    values = {name: (os.getenv(name) or "").strip() for name in _COORDINATES}
    if not any(values.values()):
        return None
    token = (os.getenv("GITHUB_TOKEN") or "").strip()
    missing = [name for name, value in values.items() if not value]
    if not token:
        missing.append("GITHUB_TOKEN")
    if missing:
        raise GitHubTarballError(
            "GitHub snapshot config is incomplete: "
            + ", ".join(missing)
            + ". Set GITHUB_OWNER, GITHUB_REPO, GITHUB_SHA, and GITHUB_TOKEN, "
            "or leave the owner, repo, and sha unset to ingest REPO_PATH."
        )
    return {
        "owner": values["GITHUB_OWNER"],
        "repo": values["GITHUB_REPO"],
        "sha": values["GITHUB_SHA"],
        "token": token,
    }


def _noop() -> None:
    return None
