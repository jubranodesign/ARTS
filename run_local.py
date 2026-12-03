"""
Local dev entry without CLI. Set RUN and related flags, then:

    python run_local.py

Agent runs in-process (no graph HTTP). Ingest goes to RAG HTTP.
Set USE_GRAPH_HTTP=1 to call POST /runs instead (graph container must be up).
"""

import os

from dotenv import load_dotenv

load_dotenv()

from shared.logging_config import configure_logging

configure_logging()

# --- edit for each run ---
RUN = "ingest"  # "ingest" | "agent" | "both"
INGEST_MODE = "both"  # "both" | "seed" | "source" — used when RUN is "ingest" or "both"
REPO_PATH = None  # None → REPO_PATH from .env via get_repo_path()
USER_TASK = None  # None → USER_TASK env or DEFAULT_USER_TASK in shared/constants.py
GRAPH_CONFIG: dict | None = None  # thread_id, model_provider, model_providers

from shared.constants import resolve_user_task
from shared.graph_http import post_graph_run_sync
from shared.paths import get_repo_path
from shared.startup_checks import validate_runtime_startup

from main import run_agent_only, run_ingest_only


def _run_agent_via_http(repo_path: str, user_task: str | None, graph_config: dict | None):
    del repo_path  # graph container uses its own REPO_PATH
    task = resolve_user_task(user_task)
    body = post_graph_run_sync(
        task,
        thread_id=(graph_config or {}).get("thread_id"),
        model_provider=(graph_config or {}).get("model_provider"),
        model_providers=(graph_config or {}).get("model_providers"),
    )
    if isinstance(body, str):
        raise RuntimeError(body)
    print("Graph HTTP result:", body)


def main() -> None:
    repo_path = REPO_PATH or get_repo_path()
    warn_rag = RUN in ("agent", "both")
    validate_runtime_startup(repo_path, warn_empty_rag=warn_rag, graph_overrides=GRAPH_CONFIG)
    use_graph_http = os.getenv("USE_GRAPH_HTTP", "").strip().lower() in ("1", "true", "yes")

    if RUN == "ingest":
        run_ingest_only(repo_path, INGEST_MODE)
    elif RUN == "agent":
        if use_graph_http:
            _run_agent_via_http(repo_path, USER_TASK, GRAPH_CONFIG)
        else:
            run_agent_only(
                repo_path,
                user_task=USER_TASK,
                configurable=GRAPH_CONFIG,
            )
    elif RUN == "both":
        run_ingest_only(repo_path, INGEST_MODE)
        if use_graph_http:
            _run_agent_via_http(repo_path, USER_TASK, GRAPH_CONFIG)
        else:
            run_agent_only(
                repo_path,
                user_task=USER_TASK,
                configurable=GRAPH_CONFIG,
            )
    else:
        raise ValueError(f"Unknown RUN mode: {RUN!r} (use ingest, agent, or both)")


if __name__ == "__main__":
    main()