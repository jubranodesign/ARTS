"""Rich console output for graph stream updates (local dev)."""

from __future__ import annotations

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from utils.utils import get_clean_text

_TOOL_TEXT_LIMIT = 3000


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


def print_tool_activity(console: Console, node_name: str, output) -> None:
    """Print tool arguments on agent nodes and tool results on *_tools nodes."""
    if not isinstance(output, dict):
        return
    messages = output.get("messages") or []
    if node_name.endswith("_tools"):
        for msg in messages:
            name = getattr(msg, "name", None) or "tool"
            content = _clip(get_clean_text(getattr(msg, "content", "")))
            console.print(
                Panel(
                    content or "(empty)",
                    title=f"Tool result: {name}",
                    border_style="cyan",
                )
            )
        return
    for msg in messages:
        for tool in getattr(msg, "tool_calls", None) or []:
            name = tool.get("name", "tool")
            console.print(
                Panel(
                    _format_tool_args(tool.get("args")),
                    title=f"Tool call: {name}",
                    border_style="yellow",
                )
            )


def handle_node_update(console: Console, node_name: str, output: dict) -> None:
    """Default per-node Rich output for local runs."""
    console.print(f"\n[bold reverse] NODE: {node_name.upper()} [/bold reverse]")

    if node_name == "researcher":
        console.print("📡 Researcher is searching Vector DB for context...")
    elif node_name == "summarizer":
        console.print("📝 Summary updated. Metadata extracted.")
    elif node_name in ("designer", "reviewer"):
        if "messages" in output:
            last_msg = output["messages"][-1]
            safe_content = get_clean_text(last_msg.content)
            title = "🎨 Draft Test Plan" if node_name == "designer" else "🛡️ Reviewed Final Plan"
            style = "magenta" if node_name == "designer" else "green"
            if safe_content:
                console.print(Panel(safe_content, title=title, border_style=style))
    elif node_name == "final_cleaner_designer" or node_name == "final_cleaner_writer":
        target = output.get("target_file", "Unknown")
        console.print("🧹 [bold cyan]State Cleaned.[/bold cyan]")
        console.print(f"📂 Target identified: [bold white]{target}[/bold white]")
    elif node_name == "writer":
        if "messages" in output:
            last_msg = output["messages"][-1]
            safe_content = get_clean_text(last_msg.content)
            if safe_content:
                console.print(
                    Panel(
                        Markdown(safe_content),
                        title="💻 Generated Python Code",
                        border_style="blue",
                    )
                )
    elif node_name == "executor":
        status = output.get("test_run_status", "unknown")
        logs = output.get("last_run_logs", "")
        if status == "passed":
            console.print("✅ [bold green]Pytest Passed![/bold green]")
            console.print(Panel(logs, title="📊 Execution Logs", border_style="green"))
        else:
            console.print("❌ [bold red]Pytest Failed![/bold red]")
            short_logs = "\n".join(str(logs).splitlines()[-15:])
            console.print(
                Panel(
                    short_logs,
                    title="⚠️ Failure Logs (Last 15 lines)",
                    border_style="red",
                )
            )

    print_tool_activity(console, node_name, output)


def print_run_outcome(console: Console, result: dict) -> None:
    final_status = result.get("test_run_status", "unknown")
    console.print("\n")
    if final_status == "passed":
        console.print(
            Panel(
                f"🎊 [bold green]SUCCESS: ALL TESTS PASSED![/bold green]\n"
                f"Location: [italic]{result.get('test_file_path')}[/italic]",
                expand=False,
                border_style="bold green",
            )
        )
    else:
        console.print(
            Panel(
                f"⚠️ [bold yellow]WORKFLOW STOPPED WITH ISSUES[/bold yellow]\n"
                f"The system finished, but the final test status is: "
                f"[bold red]{final_status}[/bold red].\n"
                f"Check the logs above for debugging.",
                expand=False,
                border_style="bold red",
            )
        )