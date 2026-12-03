"""Run the agent in-process with Rich streaming (local dev, no graph HTTP)."""

from __future__ import annotations

from rich.console import Console

from cli.stream_ui import handle_node_update, print_run_outcome
from graph.runner import run_graph_sync


def run_agent_with_stream(
    repo_path: str,
    *,
    user_task: str | None = None,
    configurable: dict | None = None,
) -> dict:
    console = Console()
    thread = (configurable or {}).get("thread_id", "test_session_001")
    console.print(f"\n🚀 [bold]Starting Test Agent System[/bold] (Thread: {thread})", style="blue")
    console.print("-" * 60)
    if user_task:
        console.print(
            f"🔍 [bold yellow]Analyzing project for task:[/bold yellow] '{user_task}'...\n"
        )

    def on_update(node_name: str, output: dict) -> None:
        handle_node_update(console, node_name, output)

    result = run_graph_sync(
        user_task,
        repo_path=repo_path,
        overrides=configurable,
        on_update=on_update,
    )
    print_run_outcome(console, result)
    return result