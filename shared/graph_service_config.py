"""Graph HTTP service URL and listen settings (local + Cloud Run)."""

from __future__ import annotations

import os


def graph_base_url() -> str:
    return (os.getenv("GRAPH_BASE_URL") or "http://127.0.0.1:8007").rstrip("/")


def graph_listen_host() -> str:
    return (os.getenv("GRAPH_HOST") or "127.0.0.1").strip() or "127.0.0.1"


def graph_listen_port() -> int:
    raw = (os.getenv("GRAPH_PORT") or os.getenv("PORT") or "8007").strip()
    return int(raw)