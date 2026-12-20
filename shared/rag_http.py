"""Shared HTTP client for the RAG service (MCP proxy, graph runner, CLI)."""

from __future__ import annotations

from shared.google_identity import GoogleIdentityError, cloud_run_auth_headers
from shared.http_json import get_json_sync, post_json_async, post_json_sync
from shared.rag_config import rag_base_url
from shared.service_token import service_auth_headers

_SEARCH_TIMEOUT = 60.0
_INGEST_TIMEOUT = 600.0
_LABEL = "RAG"

IngestModeName = str


def rag_request_headers(base_url: str | None = None) -> dict[str, str]:
    """Auth headers for RAG. Cloud Run uses a Google ID token."""
    root = (base_url if base_url is not None else rag_base_url()).rstrip("/")
    cloud_headers = cloud_run_auth_headers(root)
    if cloud_headers:
        return cloud_headers
    return service_auth_headers()


def _rag_headers(path: str) -> dict[str, str] | str:
    try:
        return rag_request_headers()
    except GoogleIdentityError as exc:
        return f"Error calling {_LABEL} {path}: {exc}"


async def post_rag_async(
    path: str,
    payload: dict,
    *,
    timeout: float = _SEARCH_TIMEOUT,
) -> dict | str:
    """POST to RAG API; returns JSON body or an error message string."""
    headers = _rag_headers(path)
    if isinstance(headers, str):
        return headers
    return await post_json_async(
        rag_base_url(),
        path,
        payload,
        timeout=timeout,
        label=_LABEL,
        headers=headers,
    )


async def post_rag_tool_text(path: str, payload: dict) -> str:
    """MCP tools: return the `text` field from a RAG endpoint response."""
    body = await post_rag_async(path, payload)
    if isinstance(body, str):
        return body
    text = body.get("text")
    return text if isinstance(text, str) else ""


def post_ingest_sync(mode: str) -> bool:
    """POST /ingest (seed | source | both). Returns False on HTTP/JSON errors."""
    payload: dict = {"mode": mode}
    headers = _rag_headers("/ingest")
    if isinstance(headers, str):
        return False
    body = post_json_sync(
        rag_base_url(),
        "/ingest",
        payload,
        timeout=_INGEST_TIMEOUT,
        label=_LABEL,
        headers=headers,
    )
    if isinstance(body, str):
        return False
    return bool(body.get("ok"))


def ingest_test_file_sync(file_path: str) -> bool:
    """POST /ingest/test-file after a passing test run."""
    payload: dict = {"file_path": file_path}
    headers = _rag_headers("/ingest/test-file")
    if isinstance(headers, str):
        return False
    body = post_json_sync(
        rag_base_url(),
        "/ingest/test-file",
        payload,
        timeout=_INGEST_TIMEOUT,
        label=_LABEL,
        headers=headers,
    )
    if isinstance(body, str):
        return False
    return bool(body.get("ok"))


def get_rag_health_sync() -> dict | str:
    """GET /health — embedding count and bm25 readiness."""
    headers = _rag_headers("/health")
    if isinstance(headers, str):
        return headers
    return get_json_sync(
        rag_base_url(),
        "/health",
        timeout=30.0,
        label=_LABEL,
        headers=headers,
    )
