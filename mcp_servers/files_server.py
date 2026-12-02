"""MCP server for repo file tools (async tools → Files HTTP). SSE transport for Docker."""

from __future__ import annotations

import httpx
from mcp.server.fastmcp import FastMCP

from shared.files_config import files_base_url
from shared.mcp_files_config import mcp_files_listen_host, mcp_files_listen_port

mcp = FastMCP("arts-files", host=mcp_files_listen_host(), port=mcp_files_listen_port())


async def _post(path: str, payload: dict) -> str:
    base = files_base_url()
    url = f"{base}{path}"
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=payload, timeout=120.0)
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text
        return f"Error calling Files {path}: HTTP {exc.response.status_code} {detail}"
    except httpx.RequestError as exc:
        return (
            f"Error calling Files {path}: {exc}. "
            f"Is the Files service running at {base}?"
        )
    text = body.get("text")
    return text if isinstance(text, str) else ""


@mcp.tool()
async def read_local_file(file_path: str) -> str:
    """Reads a file from the project. Path must be relative to project root."""
    return await _post("/read", {"file_path": file_path})


@mcp.tool()
async def write_local_file(file_path: str, content: str) -> str:
    """Writes content to a local file. Path must be relative to project root."""
    return await _post("/write", {"file_path": file_path, "content": content})


@mcp.tool()
async def patch_test_code(file_path: str, patch_content: str) -> str:
    """Applies a Search/Replace patch. Use <<<<<<< SEARCH / ======= / >>>>>>> REPLACE blocks."""
    return await _post(
        "/patch",
        {"file_path": file_path, "patch_content": patch_content},
    )


def main() -> None:
    mcp.run(transport="sse")


if __name__ == "__main__":
    main()