"""MCP server for repo file tools (async tools → Files HTTP). SSE transport for Docker."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from shared.files_http import post_files_tool_text
from shared.mcp_files_config import mcp_files_listen_host, mcp_files_listen_port
from shared.service_token import run_mcp_sse

mcp = FastMCP("arts-files", host=mcp_files_listen_host(), port=mcp_files_listen_port())


@mcp.tool()
async def read_local_file(file_path: str) -> str:
    """Reads a file from the project. Path must be relative to project root."""
    return await post_files_tool_text("/read", {"file_path": file_path})


@mcp.tool()
async def write_local_file(file_path: str, content: str) -> str:
    """Writes content to a local file. Path must be relative to project root."""
    return await post_files_tool_text(
        "/write", {"file_path": file_path, "content": content}
    )


@mcp.tool()
async def patch_test_code(file_path: str, patch_content: str) -> str:
    """Applies a patch. Use <<<<<<< SEARCH / ======= / >>>>>>> REPLACE, or a *** Begin Patch hunk."""
    return await post_files_tool_text(
        "/patch",
        {"file_path": file_path, "patch_content": patch_content},
    )


def main() -> None:
    run_mcp_sse(mcp)


if __name__ == "__main__":
    main()