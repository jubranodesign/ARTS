"""MCP RAG search server listen settings (proxies RAG HTTP)."""

from __future__ import annotations

import os


def mcp_rag_listen_host() -> str:
    return (os.getenv("MCP_RAG_HOST") or "127.0.0.1").strip() or "127.0.0.1"


def mcp_rag_listen_port() -> int:
    raw = (os.getenv("MCP_RAG_PORT") or os.getenv("PORT") or "8003").strip()
    return int(raw)


def mcp_rag_sse_url() -> str:
    """SSE endpoint for a future graph MCP client."""
    base = (os.getenv("MCP_RAG_BASE_URL") or "http://127.0.0.1:8003").rstrip("/")
    if base.endswith("/sse"):
        return base
    return f"{base}/sse"


__all__ = ["mcp_rag_listen_host", "mcp_rag_listen_port", "mcp_rag_sse_url"]