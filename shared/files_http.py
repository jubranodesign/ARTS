"""Shared HTTP client for the Files service (MCP proxy and graph nodes)."""

from __future__ import annotations

from shared.files_config import files_base_url
from shared.google_identity import GoogleIdentityError, cloud_run_auth_headers
from shared.http_json import post_json_async, post_json_sync
from shared.service_token import service_auth_headers

_TIMEOUT = 120.0
_LABEL = "Files"


def files_request_headers(base_url: str | None = None) -> dict[str, str]:
    """Auth headers for Files. Cloud Run uses a Google ID token."""
    root = (base_url if base_url is not None else files_base_url()).rstrip("/")
    cloud_headers = cloud_run_auth_headers(root)
    if cloud_headers:
        return cloud_headers
    return service_auth_headers()


async def post_files_async(path: str, payload: dict) -> dict | str:
    """POST to Files API; returns JSON body or an error message string."""
    root = files_base_url()
    try:
        headers = files_request_headers(root)
    except GoogleIdentityError as exc:
        return f"Error calling {_LABEL} {path}: {exc}"
    return await post_json_async(
        root, path, payload, timeout=_TIMEOUT, label=_LABEL, headers=headers
    )


def post_files_sync(path: str, payload: dict) -> dict | str:
    """Sync POST to Files API; returns JSON body or an error message string."""
    root = files_base_url()
    try:
        headers = files_request_headers(root)
    except GoogleIdentityError as exc:
        return f"Error calling {_LABEL} {path}: {exc}"
    return post_json_sync(
        root, path, payload, timeout=_TIMEOUT, label=_LABEL, headers=headers
    )


async def post_files_tool_text(path: str, payload: dict) -> str:
    """MCP tools: return the `text` field from a Files endpoint response."""
    body = await post_files_async(path, payload)
    if isinstance(body, str):
        return body
    text = body.get("text")
    return text if isinstance(text, str) else ""


def read_file_content_sync(file_path: str) -> str:
    """Raw repo file text for prompts (`POST /read` with response_format=content)."""
    payload: dict = {"file_path": file_path, "response_format": "content"}
    body = post_files_sync("/read", payload)
    if isinstance(body, str):
        return body
    content = body.get("content")
    if isinstance(content, str):
        return content
    text = body.get("text")
    if isinstance(text, str) and text.startswith("Error:"):
        return text
    return "Error: Files API did not return file content"
