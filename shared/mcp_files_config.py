"""MCP files server URL and listen settings (proxies FILES HTTP)."""

from __future__ import annotations

import os


def mcp_files_listen_host() -> str:
    return (os.getenv("MCP_FILES_HOST") or "127.0.0.1").strip() or "127.0.0.1"


def mcp_files_listen_port() -> int:
    raw = (os.getenv("MCP_FILES_PORT") or os.getenv("PORT") or "8005").strip()
    return int(raw)


def mcp_files_base_url() -> str:
    """MCP Files service URL without the /sse path. Cloud Run audience."""
    base = (os.getenv("MCP_FILES_BASE_URL") or "http://127.0.0.1:8005").rstrip("/")
    if base.endswith("/sse"):
        return base[: -len("/sse")]
    return base


def mcp_files_sse_url() -> str:
    """SSE endpoint for a future graph MCP client."""
    return f"{mcp_files_base_url()}/sse"


__all__ = [
    "mcp_files_base_url",
    "mcp_files_listen_host",
    "mcp_files_listen_port",
    "mcp_files_sse_url",
]