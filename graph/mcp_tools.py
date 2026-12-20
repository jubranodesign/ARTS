"""Load graph tools from the RAG and Files MCP servers (SSE)."""

from __future__ import annotations

from langchain_mcp_adapters.client import MultiServerMCPClient

from shared.google_identity import GoogleIdentityError
from shared.mcp_files_config import mcp_files_base_url, mcp_files_sse_url
from shared.mcp_http import mcp_request_headers
from shared.mcp_rag_config import mcp_rag_base_url, mcp_rag_sse_url

_RESEARCHER = (
    "search_dependencies_bm25",
    "search_golden_tests_semantic",
    "search_source_code_semantic",
)
_READ = ("read_local_file",)
_WRITER = ("read_local_file", "write_local_file", "patch_test_code")


async def load_mcp_tools() -> tuple[list, list, list, MultiServerMCPClient]:
    try:
        rag_headers = mcp_request_headers(mcp_rag_base_url())
        files_headers = mcp_request_headers(mcp_files_base_url())
    except GoogleIdentityError as exc:
        raise RuntimeError(f"Could not authenticate to MCP Cloud Run: {exc}") from exc
    client = MultiServerMCPClient(
        {
            "rag": {
                "transport": "sse",
                "url": mcp_rag_sse_url(),
                "headers": rag_headers,
            },
            "files": {
                "transport": "sse",
                "url": mcp_files_sse_url(),
                "headers": files_headers,
            },
        }
    )
    tools = await client.get_tools()
    by_name = {tool.name: tool for tool in tools}
    missing = [name for name in (*_RESEARCHER, *_WRITER) if name not in by_name]
    if missing:
        raise RuntimeError(
            "MCP servers did not expose expected tools: "
            + ", ".join(missing)
            + f". RAG SSE {mcp_rag_sse_url()}, Files SSE {mcp_files_sse_url()}."
        )
    researcher = [by_name[name] for name in _RESEARCHER]
    read = [by_name[name] for name in _READ]
    writer = [by_name[name] for name in _WRITER]
    return researcher, read, writer, client
