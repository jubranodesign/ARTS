"""Repo root for the Sandbox HTTP service.

Unset GitHub coordinates keep the mounted ``REPO_PATH``. When owner, repo, and
sha are set, extract that snapshot into ``REPO_PATH``, then copy the test file
from Files before pytest. Local Compose leaves the coordinates unset and keeps
the shared mount.
"""

from __future__ import annotations

from shared.files_http import post_files_sync
from shared.snapshot_repo import (
    SnapshotRepoError,
    prepare_snapshot_repo,
    reset_snapshot_repo_cache,
    snapshot_spec,
)
from utils.repo_files import write_repo_text

SandboxRepoError = SnapshotRepoError
prepare_sandbox_repo = prepare_snapshot_repo
reset_sandbox_repo_cache = reset_snapshot_repo_cache


def sync_test_file_from_files(repo_root: str, test_path: str) -> None:
    """Copy the current test file from Files into the Sandbox repo.

    Mount mode skips this: Compose already shares the Files tree. Snapshot mode
    pulls again on every run so a repair is visible to the next pytest.
    """
    if snapshot_spec() is None:
        return
    body = post_files_sync(
        "/read",
        {"file_path": test_path, "response_format": "content"},
    )
    if isinstance(body, str):
        raise SandboxRepoError(body)
    content = body.get("content")
    if not isinstance(content, str):
        detail = body.get("text")
        if isinstance(detail, str) and detail.strip():
            raise SandboxRepoError(detail)
        raise SandboxRepoError(f"Files did not return content for {test_path}")
    write_repo_text(repo_root, test_path, content)
