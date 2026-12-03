"""
ARTS entry points: thin wrappers for CLI, ingest (via RAG HTTP), and local agent runs.
"""

from dotenv import load_dotenv

load_dotenv()

from shared.logging_config import configure_logging

configure_logging()

from services.vector_db_service import VectorDBService
from shared.constants import resolve_user_task
from shared.rag_http import post_ingest_sync
from cli.local_run import run_agent_with_stream
from graph.runner import run_graph_sync


def create_vector_db() -> VectorDBService:
    """Construct VDB for eval/ingest CLI only; graph paths use RAG HTTP."""
    return VectorDBService()


def run_ingest_only(repo_path: str, ingest: str) -> None:
    """Ingest seed/source/both via RAG HTTP.

    ``repo_path`` is the host checkout used for startup checks. It is not sent:
    the RAG process reads its own ``REPO_PATH`` (in Docker, ``/workspace/repo``).
    """
    del repo_path
    if ingest not in ("both", "seed", "source"):
        raise ValueError(f"Unknown ingest mode: {ingest!r}")
    ok = post_ingest_sync(ingest)
    if not ok:
        raise RuntimeError(f"Ingest via RAG failed for mode={ingest!r}")


def run_agent_only(
    repo_path: str,
    *,
    user_task: str | None = None,
    configurable: dict | None = None,
) -> dict:
    """Run the LangGraph agent in-process with Rich streaming."""
    return run_agent_with_stream(
        repo_path,
        user_task=user_task,
        configurable=configurable,
    )


def run_agent_quiet(
    repo_path: str,
    *,
    user_task: str | None = None,
    configurable: dict | None = None,
) -> dict:
    """Run the graph without Rich UI (library / tests)."""
    return run_graph_sync(
        user_task,
        repo_path=repo_path,
        overrides=configurable,
    )


def run_pipeline(
    repo_path: str,
    *,
    ingest: str | None = None,
    user_task: str | None = None,
    configurable: dict | None = None,
) -> dict:
    """Optional ingest (RAG HTTP) then agent run."""
    if ingest is not None:
        run_ingest_only(repo_path, ingest)
    return run_agent_only(
        repo_path,
        user_task=user_task,
        configurable=configurable,
    )


def print_summary_evolution(app, thread_id):
    config = {"configurable": {"thread_id": thread_id}}
    print("\n" + "=" * 50)
    print(f"📈 ARCHITECTURE SUMMARY EVOLUTION (Thread: {thread_id})")
    print("=" * 50)
    last_seen_summary = ""
    change_count = 0
    for state in app.get_state_history(config):
        current_summary = state.values.get("architecture_summary", "")
        if current_summary and current_summary != last_seen_summary:
            change_count += 1
            print(f"\nגירסה {change_count} | Node: {state.next or 'END'}")
            print("-" * 20)
            print(current_summary)
            print("-" * 50)
            last_seen_summary = current_summary
    if change_count == 0:
        print("לא נמצאו שינויים בסיכום ב-Thread הזה.")


def print_current_db_state(app, thread_id):
    config = {"configurable": {"thread_id": thread_id}}
    state = app.get_state(config)
    print("\n" + "=" * 50)
    print(f"📊 CURRENT DB STATE (Thread: {thread_id})")
    print("=" * 50)
    values = state.values
    for key in (
        "messages",
        "test_chunks",
        "target_file_code",
        "test_plan",
        "review_completed",
        "target_file",
    ):
        print(f"📂 {key}: {values.get(key)}")
    print(f"\n📝 Architecture Summary:\n{values.get('architecture_summary', 'No summary found.')}")
    print("=" * 50 + "\n")


if __name__ == "__main__":
    import argparse
    import sys

    from shared.repo_cli import add_repo_path_argument, resolve_repo_path
    from shared.startup_checks import validate_runtime_startup

    parser = argparse.ArgumentParser(description="Run ARTS (Agentic Repo Test System).")
    add_repo_path_argument(parser)
    parser.add_argument(
        "--task",
        default=None,
        help="Agent task prompt (default: USER_TASK env or demo task).",
    )
    args = parser.parse_args()
    try:
        repo_path = resolve_repo_path(args.repo_path)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    user_task = resolve_user_task(args.task)
    validate_runtime_startup(repo_path, warn_empty_rag=True)
    run_agent_only(repo_path, user_task=user_task)