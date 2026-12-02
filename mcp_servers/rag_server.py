"""MCP server for researcher search (async tools → RAG HTTP). SSE transport for Docker."""

from __future__ import annotations

import httpx
from mcp.server.fastmcp import FastMCP

from shared.mcp_rag_config import mcp_rag_listen_host, mcp_rag_listen_port
from shared.rag_config import rag_base_url

mcp = FastMCP("arts-rag", host=mcp_rag_listen_host(), port=mcp_rag_listen_port())


async def _post(path: str, payload: dict) -> str:
    base = rag_base_url()
    url = f"{base}{path}"
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=payload, timeout=60.0)
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text
        return f"Error calling RAG {path}: HTTP {exc.response.status_code} {detail}"
    except httpx.RequestError as exc:
        return (
            f"Error calling RAG {path}: {exc}. "
            f"Is the RAG service running at {base}?"
        )
    text = body.get("text")
    return text if isinstance(text, str) else ""


@mcp.tool()
async def search_dependencies_bm25(query: str, target_file: str = "") -> str:
    """Strict keyword search (BM25) for a class, method, or dependency.

    Use only when the target file imports a symbol and you need its source.
    Do not use this for semantic search or test patterns.
    """
    payload: dict = {"query": query}
    if target_file.strip():
        payload["target_file"] = target_file.strip()
    return await _post("/search/bm25", payload)


@mcp.tool()
async def search_golden_tests_semantic(query: str) -> str:
    """Semantic search over golden tests and seed examples.

    Use only to see how similar behavior is tested. Do not use this for production code.
    """
    return await _post("/search/golden-tests", {"query": query})


@mcp.tool()
async def search_source_code_semantic(query: str) -> str:
    """Semantic search over production source code.

    Use when keyword search is not enough to understand behavior.
    Do not use this for tests.
    """
    return await _post("/search/source", {"query": query})


def main() -> None:
    mcp.run(transport="sse")


if __name__ == "__main__":
    main()