"""MCP tool lists bound at graph compile time (set_graph_tools from build_app)."""

from __future__ import annotations

_researcher: list | None = None
_read: list | None = None
_writer: list | None = None


def set_graph_tools(researcher: list, read: list, writer: list) -> None:
    global _researcher, _read, _writer
    _researcher = list(researcher)
    _read = list(read)
    _writer = list(writer)


def _require_tools(name: str, tools: list | None) -> list:
    if tools is None:
        raise RuntimeError(
            f"Graph tools ({name}) are not loaded. Call await build_app() first "
            "(MCP RAG + MCP Files must be running)."
        )
    return tools


def researcher_tools() -> list:
    return _require_tools("researcher", _researcher)


def read_tools() -> list:
    return _require_tools("read", _read)


def writer_tools() -> list:
    return _require_tools("writer", _writer)