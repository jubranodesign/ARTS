"""HTTP client for the graph service (optional local runs via API)."""

from __future__ import annotations

from shared.graph_service_config import graph_base_url
from shared.http_json import post_json_sync

_RUN_TIMEOUT = 3600.0
_LABEL = "Graph"


def post_graph_run_sync(
    user_task: str,
    *,
    thread_id: str | None = None,
    repo_path: str | None = None,
    model_provider: str | None = None,
    model_providers: dict | None = None,
) -> dict | str:
    """POST /runs — returns RunResponse dict or error string."""
    payload: dict = {"user_task": user_task}
    if thread_id:
        payload["thread_id"] = thread_id
    if repo_path:
        payload["repo_path"] = repo_path
    if model_provider:
        payload["model_provider"] = model_provider
    if model_providers:
        payload["model_providers"] = model_providers
    return post_json_sync(
        graph_base_url(),
        "/runs",
        payload,
        timeout=_RUN_TIMEOUT,
        label=_LABEL,
    )