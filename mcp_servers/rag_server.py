"""MCP server for researcher search (async tools → RAG HTTP). SSE transport for Docker."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from shared.mcp_rag_config import mcp_rag_listen_host, mcp_rag_listen_port
from shared.rag_http import post_rag_tool_text
from shared.service_token import run_mcp_sse

mcp = FastMCP("arts-rag", host=mcp_rag_listen_host(), port=mcp_rag_listen_port())


@mcp.tool()
async def search_dependencies_bm25(query: str, target_file: str = "") -> str:
    """Strict keyword-based search (BM25) to find the exact implementation and source code of a specific class, method, or dependency (e.g., 'UserRepository', 'EmailService').

    Use this ONLY when you discover a dependency/import in the target file and need its source code.
    Do NOT use this for semantic searching or test pattern discovery.

    The query is a symbol name, not a file path. Pass target_file only so the search can skip that file; it is not part of the query text.

    Args:
        query: Class, method, or dependency name (e.g., 'UserRepository', 'EmailService').
        target_file: Path of the file under test, so its own chunks are skipped. Optional.
    """
    payload: dict = {"query": query}
    if target_file.strip():
        payload["target_file"] = target_file.strip()
    return await post_rag_tool_text("/search/bm25", payload)


@mcp.tool()
async def search_golden_tests_semantic(query: str) -> str:
    """Semantic search over the test suite to discover existing test patterns and "Golden Examples" (Seed Data).

    Use this tool ONLY to find how similar features, infrastructure workflows, or code logic are tested elsewhere in the project (e.g., how to mock context managers, database sessions, or third-party APIs).

    Do NOT use this tool to discover production/source code implementations.

    Args:
        query: Semantic description of the testing pattern or mock architecture you need (e.g., 'mocking database context manager with block').

    RETURNS: A formatted string of reference test code chunks (Golden Seeds).
    """
    return await post_rag_tool_text("/search/golden-tests", {"query": query})


@mcp.tool()
async def search_source_code_semantic(query: str) -> str:
    """Semantic search over the production/source code repository to discover logical features and business logic.

    Use this tool ONLY when you need to understand *what* the application logic achieves from a conceptual perspective and a simple keyword search (BM25) is insufficient.

    Do NOT use this tool to find test examples or mock structures (use search_golden_tests_semantic instead).

    Args:
        query: Semantic description of the functional business logic you are searching for (e.g., 'user authentication token generation').

    RETURNS: A formatted string of production code chunks.
    """
    return await post_rag_tool_text("/search/source", {"query": query})


def main() -> None:
    run_mcp_sse(mcp)


if __name__ == "__main__":
    main()