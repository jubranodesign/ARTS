"""RAG runtime env (local + Cloud Run). No cloud SDKs."""

from __future__ import annotations

import os


def get_database_url() -> str:
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is required. Local: postgresql://arts:arts@localhost:5433/arts "
            "(after docker compose up postgres). In compose: use postgres:5432. "
            "See docker/rag.env.example."
        )
    return url


def rag_listen_host() -> str:
    return (os.getenv("RAG_HOST") or "127.0.0.1").strip() or "127.0.0.1"


def rag_listen_port() -> int:
    raw = (os.getenv("RAG_PORT") or os.getenv("PORT") or "8002").strip()
    return int(raw)


def rag_base_url() -> str:
    return (os.getenv("RAG_BASE_URL") or "http://127.0.0.1:8002").rstrip("/")