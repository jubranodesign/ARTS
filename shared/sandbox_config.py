"""Sandbox HTTP service URL and listen settings (local + Cloud Run). No cloud SDKs."""

from __future__ import annotations

import os


def sandbox_base_url() -> str:
    return (os.getenv("SANDBOX_BASE_URL") or "http://127.0.0.1:8006").rstrip("/")


def sandbox_listen_host() -> str:
    return (os.getenv("SANDBOX_HOST") or "127.0.0.1").strip() or "127.0.0.1"


def sandbox_listen_port() -> int:
    raw = (os.getenv("SANDBOX_PORT") or os.getenv("PORT") or "8006").strip()
    return int(raw)
