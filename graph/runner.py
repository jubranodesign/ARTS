"""Run the LangGraph agent (no Rich). Used by CLI and graph HTTP service."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from typing import Any

from langchain_core.messages import HumanMessage

from graph.builder import build_app, close_app
from graph.run_log import RunLog
from graph.thread_lock import hold_thread_lock
from shared.constants import resolve_user_task
from shared.graph_config import build_langgraph_run_config
from shared.paths import get_repo_path
from shared.repo_cli import resolve_repo_path

logger = logging.getLogger(__name__)

NodeUpdateHandler = Callable[[str, dict], None]


async def run_graph_async(
    user_task: str | None = None,
    *,
    repo_path: str | None = None,
    overrides: dict | None = None,
    on_update: NodeUpdateHandler | None = None,
) -> dict[str, Any]:
    """
    Execute one graph run. Returns summary fields from final state.

    ``on_update`` is called as ``(node_name, output)`` for each stream step (CLI UI).
    """
    if repo_path is None:
        resolved_repo = get_repo_path()
    else:
        resolved_repo = resolve_repo_path(repo_path)
    task = resolve_user_task(user_task)
    config = build_langgraph_run_config(resolved_repo, overrides=overrides)
    thread_id = config["configurable"]["thread_id"]
    run_log = RunLog(thread_id, task)
    logger.info("Run log: %s", run_log.path)

    async with hold_thread_lock(thread_id):
        app, conn = await build_app()
        try:
            await app.aupdate_state(
                config,
                {
                    "user_input": task,
                    "messages": [HumanMessage(content=task)],
                    "test_run_status": "pending",
                },
            )
            async for event in app.astream(None, config, stream_mode="updates"):
                for node_name, output in event.items():
                    run_log.node(node_name, output)
                    if on_update is not None:
                        on_update(node_name, output)
            final_state = (await app.aget_state(config)).values
            result = {
                "thread_id": thread_id,
                "test_run_status": final_state.get("test_run_status", "unknown"),
                "test_file_path": final_state.get("test_file_path"),
                "last_run_logs": final_state.get("last_run_logs"),
                "target_file": final_state.get("target_file"),
                "run_log_path": str(run_log.path),
            }
            run_log.finish(result)
            return result
        except Exception as exc:
            run_log.error(exc)
            raise
        finally:
            await close_app(conn)
            logger.debug("Graph checkpoint connection closed for thread %s", thread_id)


def run_graph_sync(
    user_task: str | None = None,
    *,
    repo_path: str | None = None,
    overrides: dict | None = None,
    on_update: NodeUpdateHandler | None = None,
) -> dict[str, Any]:
    """Sync wrapper (applies Windows event loop policy when needed)."""
    if sys.platform == "win32":
        import asyncio

        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    import asyncio

    return asyncio.run(
        run_graph_async(
            user_task,
            repo_path=repo_path,
            overrides=overrides,
            on_update=on_update,
        )
    )