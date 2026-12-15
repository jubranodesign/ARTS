"""Download a GitHub repository snapshot (tarball) and extract it to a directory.

The archive is the tree at one ref, without ``.git``. Callers that still use a
mounted ``REPO_PATH`` are unchanged; this module does not run ingest.
"""

from __future__ import annotations

import io
import logging
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

_API = "https://api.github.com"
_TIMEOUT = 120.0


class GitHubTarballError(RuntimeError):
    """The snapshot could not be downloaded or extracted safely."""


def fetch_github_tarball_bytes(
    owner: str,
    repo: str,
    ref: str,
    token: str,
    *,
    client: httpx.Client | None = None,
) -> bytes:
    """Download the gzip tarball bytes for one ref. Does not extract them."""
    owner_q, repo_q, ref_q = _validated(owner, repo, ref)
    secret = (token or "").strip()
    if not secret:
        raise GitHubTarballError(
            "GitHub token is required to download a repository tarball."
        )
    url = f"{_API}/repos/{owner_q}/{repo_q}/tarball/{ref_q}"
    headers = {
        "Authorization": f"Bearer {secret}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "arts-ingest",
    }
    return _get_bytes(url, headers, client)


def extract_github_tarball(payload: bytes, dest_dir: str | Path | None = None) -> Path:
    """Extract gzip tarball bytes and return the snapshot root directory."""
    return _extract(payload, dest_dir)


def download_github_tarball(
    owner: str,
    repo: str,
    ref: str,
    token: str,
    *,
    dest_dir: str | Path | None = None,
    client: httpx.Client | None = None,
) -> Path:
    """Download ``GET /repos/{owner}/{repo}/tarball/{ref}`` and return the extracted root.

    GitHub wraps the files in one top-level directory. That directory is the
    return value. ``token`` is a GitHub token with read access to the repo.
    """
    payload = fetch_github_tarball_bytes(owner, repo, ref, token, client=client)
    root = extract_github_tarball(payload, dest_dir)
    logger.info("Extracted GitHub tarball %s/%s@%s to %s", owner, repo, ref, root)
    return root


def _validated(owner: str, repo: str, ref: str) -> tuple[str, str, str]:
    owner_s = (owner or "").strip()
    repo_s = (repo or "").strip()
    ref_s = (ref or "").strip()
    if not owner_s or not repo_s or not ref_s:
        raise GitHubTarballError("owner, repo, and ref are required.")
    if "/" in owner_s or "/" in repo_s:
        raise GitHubTarballError("owner and repo must not contain '/'.")
    return quote(owner_s, safe=""), quote(repo_s, safe=""), quote(ref_s, safe="")


def _get_bytes(url: str, headers: dict[str, str], client: httpx.Client | None) -> bytes:
    owns_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=_TIMEOUT)
    try:
        response = http.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise GitHubTarballError(f"GitHub tarball download failed: {exc}") from exc
    finally:
        if owns_client:
            http.close()
    if response.status_code >= 400:
        detail = (response.text or "").strip()
        suffix = f": {detail}" if detail else ""
        raise GitHubTarballError(
            f"GitHub tarball download failed: HTTP {response.status_code}{suffix}"
        )
    if not response.content:
        raise GitHubTarballError("GitHub tarball download returned an empty body.")
    return response.content


def _extract(payload: bytes, dest_dir: str | Path | None) -> Path:
    if dest_dir is None:
        dest = Path(tempfile.mkdtemp(prefix="arts-repo-"))
    else:
        dest = Path(dest_dir)
        dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
            members = [_checked_member(member, dest) for member in archive.getmembers()]
            if not members:
                raise GitHubTarballError("GitHub tarball contained no files.")
            extract_kwargs = {"members": members}
            if hasattr(tarfile, "data_filter"):
                extract_kwargs["filter"] = "data"
            archive.extractall(dest, **extract_kwargs)
    except tarfile.TarError as exc:
        raise GitHubTarballError(f"GitHub tarball could not be read: {exc}") from exc
    return _snapshot_root(dest)


def _checked_member(member: tarfile.TarInfo, dest: Path) -> tarfile.TarInfo:
    if member.issym() or member.islnk():
        raise GitHubTarballError(f"Refusing link in GitHub tarball: {member.name}")
    relative = _relative_member_name(member.name)
    candidate = (dest / relative).resolve()
    if candidate != dest.resolve() and dest.resolve() not in candidate.parents:
        raise GitHubTarballError(f"Refusing path outside the snapshot: {member.name}")
    member.name = relative.as_posix()
    return member


def _relative_member_name(name: str) -> Path:
    raw = name.replace("\\", "/").lstrip("/")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise GitHubTarballError(f"Refusing unsafe path in GitHub tarball: {name}")
    return Path(*parts)


def _snapshot_root(dest: Path) -> Path:
    children = [path for path in dest.iterdir()]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return dest
