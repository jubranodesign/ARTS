"""Plain-text log of graph node updates and tool calls (local and HTTP runs)."""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

from utils.utils import get_clean_text

_TOOL_TEXT_LIMIT = 3000
_SAFE_THREAD = re.compile(r"[^A-Za-z0-9._-]+")


def run_log_dir() -> Path:
    raw = (os.getenv("RUN_LOG_DIR") or "runs").strip() or "runs"
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_log_path(thread_id: str) -> Path:
    safe = _SAFE_THREAD.sub("_", thread_id).strip("._") or "run"
    return run_log_dir() / f"{safe}.log"


def _clip(text: str, limit: int = _TOOL_TEXT_LIMIT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n… [truncated]"


def _format_tool_args(args) -> str:
    if not isinstance(args, dict):
        return _clip(str(args), 500)
    if not args:
        return "(no args)"
    lines = []
    for key, value in args.items():
        rendered = value if isinstance(value, str) else str(value)
        lines.append(f"{key}={_clip(rendered, 500)}")
    return "\n".join(lines)


def format_node_update(node_name: str, output) -> str:
    """Text for one stream step: node name plus tool calls or tool results."""
    lines = [f"NODE {node_name}"]
    if not isinstance(output, dict):
        return "\n".join(lines)
    messages = output.get("messages") or []
    if node_name.endswith("_tools"):
        for msg in messages:
            name = getattr(msg, "name", None) or "tool"
            content = _clip(get_clean_text(getattr(msg, "content", ""))) or "(empty)"
            lines.append(f"TOOL RESULT {name}")
            lines.append(content)
        return "\n".join(lines)
    for msg in messages:
        for tool in getattr(msg, "tool_calls", None) or []:
            name = tool.get("name", "tool")
            lines.append(f"TOOL CALL {name}")
            lines.append(_format_tool_args(tool.get("args")))
    return "\n".join(lines)


class RunLog:
    def __init__(self, thread_id: str, task: str) -> None:
        self.path = run_log_path(thread_id)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self._write(
            f"=== run {thread_id} {stamp} ===\n"
            f"task: {task}\n"
        )

    def _write(self, text: str) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(text)
            if not text.endswith("\n"):
                handle.write("\n")

    def node(self, node_name: str, output) -> None:
        self._write("\n" + format_node_update(node_name, output) + "\n")

    def finish(self, result: dict) -> None:
        self._write(
            "\n=== finished ===\n"
            f"test_run_status: {result.get('test_run_status')}\n"
            f"test_file_path: {result.get('test_file_path')}\n"
            f"target_file: {result.get('target_file')}\n"
        )

    def error(self, exc: BaseException) -> None:
        self._write(f"\n=== error ===\n{type(exc).__name__}: {exc}\n")