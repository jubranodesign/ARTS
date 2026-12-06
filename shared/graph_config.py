"""LangGraph ``config[\"configurable\"]`` contract (keys, merge, validation)."""

from __future__ import annotations

import uuid
from typing import TypedDict

from shared.run_policy import get_default_model_provider

# Override via run_local GRAPH_CONFIG or HTTP/graph API — not env.
GRAPH_CONFIG_OVERRIDE_KEYS: frozenset[str] = frozenset(
    {
        "thread_id",
        "model_provider",
        "model_providers",
    }
)

# Set by build_langgraph_run_config (repo root on disk or in the graph container).
GRAPH_CONFIG_INJECTED_KEYS: frozenset[str] = frozenset({"repo_path"})

GRAPH_CONFIG_ALL_KEYS: frozenset[str] = (
    GRAPH_CONFIG_OVERRIDE_KEYS | GRAPH_CONFIG_INJECTED_KEYS
)

DEFAULT_THREAD_ID = "test_session_001"


def new_run_thread_id() -> str:
    """Fresh checkpoint key for one HTTP graph run (parallel-safe)."""
    return f"run-{uuid.uuid4()}"


class GraphConfigurable(TypedDict, total=False):
    """Runtime dict passed to LangGraph nodes."""

    thread_id: str
    model_provider: str
    model_providers: dict[str, str]
    repo_path: str


def _validate_graph_configurable(merged: dict) -> None:
    missing = [k for k in GRAPH_CONFIG_ALL_KEYS if k not in merged or merged[k] is None]
    if missing:
        raise ValueError(
            f"Graph configurable missing required keys: {missing}. "
            f"Expected keys: {sorted(GRAPH_CONFIG_ALL_KEYS)}"
        )
    if not isinstance(merged["repo_path"], str) or not str(merged["repo_path"]).strip():
        raise ValueError("configurable['repo_path'] must be a non-empty string")
    if not isinstance(merged["thread_id"], str) or not str(merged["thread_id"]).strip():
        raise ValueError("configurable['thread_id'] must be a non-empty string")
    mp = merged.get("model_providers")
    if mp is not None and not isinstance(mp, dict):
        raise ValueError("configurable['model_providers'] must be a dict of node_id -> provider")


def merge_graph_configurable(
    repo_path: str,
    *,
    overrides: dict | None = None,
) -> GraphConfigurable:
    """
    Build the configurable payload for a graph run.

    ``overrides`` may only contain keys in GRAPH_CONFIG_OVERRIDE_KEYS.
    Policy (RISK_THRESHOLD, MAX_TEST_ATTEMPTS) is read from env via shared.run_policy.
    """
    merged: dict = {
        "thread_id": DEFAULT_THREAD_ID,
        "model_provider": get_default_model_provider(),
        "model_providers": {},
    }

    if overrides:
        unknown = set(overrides) - GRAPH_CONFIG_OVERRIDE_KEYS
        if unknown:
            raise ValueError(
                f"Unknown GRAPH_CONFIG keys: {sorted(unknown)}. "
                f"Allowed overrides: {sorted(GRAPH_CONFIG_OVERRIDE_KEYS)}. "
                "Policy settings use env (RISK_THRESHOLD, MAX_TEST_ATTEMPTS, MODEL_PROVIDER). "
                "repo_path is set by the graph runner / API, not GRAPH_CONFIG."
            )
        for key in GRAPH_CONFIG_OVERRIDE_KEYS:
            if key in overrides:
                merged[key] = overrides[key]

    merged["repo_path"] = repo_path

    _validate_graph_configurable(merged)
    return merged  # type: ignore[return-value]


def build_langgraph_run_config(
    repo_path: str,
    *,
    overrides: dict | None = None,
) -> dict:
    """Return ``{\"configurable\": ...}`` for LangGraph invoke/stream."""
    return {"configurable": merge_graph_configurable(repo_path, overrides=overrides)}