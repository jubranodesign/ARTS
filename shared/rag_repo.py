"""Repo root for RAG ``POST /ingest/test-file``.

Unset GitHub coordinates keep the mounted ``REPO_PATH``. When owner, repo, and
sha are set, copy the passing test file from Files into ``REPO_PATH`` before
indexing. Local Compose leaves the coordinates unset and keeps the shared mount.
"""

from __future__ import annotations

from shared.files_http import post_files_sync
from shared.snapshot_repo import SnapshotRepoError, snapshot_spec
from utils.repo_files import write_repo_text

RagRepoError = SnapshotRepoError


def sync_test_file_from_files(repo_root: str, test_path: str) -> None:
    """Copy the passing test file from Files into the RAG repo.

    Mount mode skips this: Compose already shares the Files tree. Snapshot mode
    pulls the file Files wrote, because RAG does not share that disk.
    """
    if snapshot_spec() is None:
        return
    body = post_files_sync(
        "/read",
        {"file_path": test_path, "response_format": "content"},
    )
    if isinstance(body, str):
        raise RagRepoError(body)
    content = body.get("content")
    if not isinstance(content, str):
        detail = body.get("text")
        if isinstance(detail, str) and detail.strip():
            raise RagRepoError(detail)
        raise RagRepoError(f"Files did not return content for {test_path}")
    write_repo_text(repo_root, test_path, content)
