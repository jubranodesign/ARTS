"""MCP RAG search server URL and listen settings (no cloud SDKs)."""

from __future__ import annotations

import os


def rag_base_url() -> str:
    return (os.getenv("RAG_BASE_URL") or "http://127.0.0.1:8002").rstrip("/")


def mcp_listen_host() -> str:
    return (os.getenv("MCP_HOST") or "127.0.0.1").strip() or "127.0.0.1"


def mcp_listen_port() -> int:
    raw = (os.getenv("MCP_PORT") or os.getenv("PORT") or "8003").strip()
    return int(raw)


def mcp_sse_url() -> str:
    """SSE endpoint for the MCP client (graph tools on the host)."""
    base = (os.getenv("MCP_BASE_URL") or "http://127.0.0.1:8003").rstrip("/")
    if base.endswith("/sse"):
        return base
    return f"{base}/sse"