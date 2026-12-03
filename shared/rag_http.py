"""Shared HTTP client for the RAG service (MCP proxy)."""

from __future__ import annotations

from shared.http_json import post_json_async
from shared.rag_config import rag_base_url

_TIMEOUT = 60.0
_LABEL = "RAG"


async def post_rag_async(path: str, payload: dict) -> dict | str:
    """POST to RAG API; returns JSON body or an error message string."""
    return await post_json_async(
        rag_base_url(), path, payload, timeout=_TIMEOUT, label=_LABEL
    )


async def post_rag_tool_text(path: str, payload: dict) -> str:
    """MCP tools: return the `text` field from a RAG endpoint response."""
    body = await post_rag_async(path, payload)
    if isinstance(body, str):
        return body
    text = body.get("text")
    return text if isinstance(text, str) else ""