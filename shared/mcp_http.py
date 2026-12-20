"""Auth headers for Graph calls to the MCP SSE servers."""

from __future__ import annotations

from shared.google_identity import cloud_run_auth_headers
from shared.service_token import service_auth_headers


def mcp_request_headers(base_url: str) -> dict[str, str]:
    """Auth headers for one MCP server. Cloud Run uses a Google ID token."""
    root = (base_url or "").rstrip("/")
    if root.endswith("/sse"):
        root = root[: -len("/sse")]
    cloud_headers = cloud_run_auth_headers(root)
    if cloud_headers:
        return cloud_headers
    return service_auth_headers()
