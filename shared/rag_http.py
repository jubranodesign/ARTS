"""Shared HTTP client for the RAG service (MCP proxy, graph runner, CLI)."""

from __future__ import annotations

from shared.http_json import get_json_sync, post_json_async, post_json_sync
from shared.rag_config import rag_base_url

_SEARCH_TIMEOUT = 60.0
_INGEST_TIMEOUT = 600.0
_LABEL = "RAG"

IngestModeName = str


async def post_rag_async(
    path: str,
    payload: dict,
    *,
    timeout: float = _SEARCH_TIMEOUT,
) -> dict | str:
    """POST to RAG API; returns JSON body or an error message string."""
    return await post_json_async(
        rag_base_url(), path, payload, timeout=timeout, label=_LABEL
    )


async def post_rag_tool_text(path: str, payload: dict) -> str:
    """MCP tools: return the `text` field from a RAG endpoint response."""
    body = await post_rag_async(path, payload)
    if isinstance(body, str):
        return body
    text = body.get("text")
    return text if isinstance(text, str) else ""


def post_ingest_sync(mode: str, repo_path: str | None = None) -> bool:
    """POST /ingest (seed | source | both). Returns False on HTTP/JSON errors."""
    payload: dict = {"mode": mode}
    if repo_path:
        payload["repo_path"] = repo_path
    body = post_json_sync(
        rag_base_url(),
        "/ingest",
        payload,
        timeout=_INGEST_TIMEOUT,
        label=_LABEL,
    )
    if isinstance(body, str):
        return False
    return bool(body.get("ok"))


def ingest_test_file_sync(file_path: str, repo_path: str | None = None) -> bool:
    """POST /ingest/test-file after a passing test run."""
    payload: dict = {"file_path": file_path}
    if repo_path:
        payload["repo_path"] = repo_path
    body = post_json_sync(
        rag_base_url(),
        "/ingest/test-file",
        payload,
        timeout=_INGEST_TIMEOUT,
        label=_LABEL,
    )
    if isinstance(body, str):
        return False
    return bool(body.get("ok"))


def get_rag_health_sync() -> dict | str:
    """GET /health — embedding count and bm25 readiness."""
    return get_json_sync(
        rag_base_url(), "/health", timeout=30.0, label=_LABEL
    )