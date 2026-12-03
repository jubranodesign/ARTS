"""Lightweight pre-flight checks before agent/ingest runs (OSS-friendly)."""

from __future__ import annotations

import logging
import os

from shared.run_policy import get_default_model_provider

logger = logging.getLogger(__name__)

_PROVIDER_ENV_KEYS: dict[str, tuple[str, ...]] = {
    "mistral": ("MISTRAL_API_KEY",),
    "groq": ("GROQ_API_KEY",),
    "gemini": ("GOOGLE_API_KEY",),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "open_router": ("OPENROUTER_API_KEY",),
    "github": ("OPENAI_API_KEY", "GITHUB_TOKEN"),
    # ollama: local daemon — no cloud key
}


def _env_set(name: str) -> bool:
    val = os.getenv(name)
    return bool(val and str(val).strip())


def check_repo_path_exists(repo_path: str) -> None:
    if not repo_path or not str(repo_path).strip():
        raise RuntimeError("REPO_PATH is empty.")
    path = os.path.abspath(os.path.expanduser(repo_path.strip()))
    if not os.path.isdir(path):
        raise RuntimeError(
            f"REPO_PATH is not a directory: {path!r}. "
            "Set REPO_PATH in .env to the repository you want to test."
        )


def check_llm_provider_configured(provider: str | None = None) -> None:
    name = (provider or get_default_model_provider()).lower()
    if name == "ollama":
        return
    keys = _PROVIDER_ENV_KEYS.get(name)
    if not keys:
        raise RuntimeError(
            f"Unknown MODEL_PROVIDER {name!r}. "
            f"Supported: {sorted(_PROVIDER_ENV_KEYS)} and ollama."
        )
    if any(_env_set(k) for k in keys):
        return
    hint = " or ".join(keys)
    raise RuntimeError(
        f"MODEL_PROVIDER is {name!r} but no API key found in env ({hint}). "
        "Set the key in .env or change MODEL_PROVIDER."
    )


def warn_if_rag_empty() -> None:
    """Log a warning when RAG reports no embeddings (ingest not run yet)."""
    try:
        from shared.rag_http import get_rag_health_sync

        body = get_rag_health_sync()
    except Exception as exc:
        logger.warning("Could not query RAG health (is RAG running?): %s", exc)
        return
    if isinstance(body, str):
        logger.warning("RAG health check failed: %s", body)
        return
    embeddings = int(body.get("embeddings", 0) or 0)
    if embeddings == 0:
        logger.warning(
            "RAG vector store is empty (0 embeddings). Run ingest before the agent, e.g. "
            "RUN=both in run_local.py or POST RAG /ingest. Researcher retrieval will be weak."
        )


def validate_runtime_startup(
    repo_path: str,
    *,
    warn_empty_rag: bool = True,
    warn_empty_vdb: bool | None = None,
    graph_overrides: dict | None = None,
) -> None:
    if warn_empty_vdb is not None:
        warn_empty_rag = warn_empty_vdb
    """Fail fast on missing repo or LLM keys; optional warning for an empty vector store."""
    from shared.agent_llm_policy import resolved_graph_model_providers
    from shared.run_policy import get_ingest_model_provider

    check_repo_path_exists(repo_path)
    # Approximate configurable overrides for provider resolution (no vdb/processor needed).
    cfg: dict = {
        "model_provider": get_default_model_provider(),
        "model_providers": {},
    }
    if graph_overrides:
        if "model_provider" in graph_overrides:
            cfg["model_provider"] = graph_overrides["model_provider"]
        if "model_providers" in graph_overrides:
            cfg["model_providers"] = graph_overrides["model_providers"]
    providers = resolved_graph_model_providers(cfg)
    providers.add(get_ingest_model_provider())
    for provider in providers:
        check_llm_provider_configured(provider)
    if warn_empty_rag:
        warn_if_rag_empty()
