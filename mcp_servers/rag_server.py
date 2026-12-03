"""MCP server for researcher search (async tools → RAG HTTP). SSE transport for Docker."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from shared.mcp_rag_config import mcp_rag_listen_host, mcp_rag_listen_port
from shared.rag_http import post_rag_tool_text

mcp = FastMCP("arts-rag", host=mcp_rag_listen_host(), port=mcp_rag_listen_port())


@mcp.tool()
async def search_dependencies_bm25(query: str, target_file: str = "") -> str:
    """Strict keyword search (BM25) for a class, method, or dependency.

    Use only when the target file imports a symbol and you need its source.
    Do not use this for semantic search or test patterns.
    """
    payload: dict = {"query": query}
    if target_file.strip():
        payload["target_file"] = target_file.strip()
    return await post_rag_tool_text("/search/bm25", payload)


@mcp.tool()
async def search_golden_tests_semantic(query: str) -> str:
    """Semantic search over golden tests and seed examples.

    Use only to see how similar behavior is tested. Do not use this for production code.
    """
    return await post_rag_tool_text("/search/golden-tests", {"query": query})


@mcp.tool()
async def search_source_code_semantic(query: str) -> str:
    """Semantic search over production source code.

    Use when keyword search is not enough to understand behavior.
    Do not use this for tests.
    """
    return await post_rag_tool_text("/search/source", {"query": query})


def main() -> None:
    mcp.run(transport="sse")


if __name__ == "__main__":
    main()