"""Repo root for the Files HTTP service.

Unset GitHub coordinates keep the mounted ``REPO_PATH``. When owner, repo, and
sha are set, extract that snapshot into ``REPO_PATH`` and keep it for later
read, write, and patch calls. Local Compose leaves the coordinates unset.
"""

from __future__ import annotations

from shared.snapshot_repo import (
    SnapshotRepoError,
    prepare_snapshot_repo,
    reset_snapshot_repo_cache,
    snapshot_spec,
)

FilesRepoError = SnapshotRepoError
prepare_files_repo = prepare_snapshot_repo
files_snapshot_spec = snapshot_spec
reset_files_repo_cache = reset_snapshot_repo_cache
