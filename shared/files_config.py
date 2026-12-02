"""Files HTTP service URL and listen settings (local + Cloud Run). No cloud SDKs."""

from __future__ import annotations

import os


def files_base_url() -> str:
    return (os.getenv("FILES_BASE_URL") or "http://127.0.0.1:8004").rstrip("/")


def files_listen_host() -> str:
    return (os.getenv("FILES_HOST") or "127.0.0.1").strip() or "127.0.0.1"


def files_listen_port() -> int:
    raw = (os.getenv("FILES_PORT") or os.getenv("PORT") or "8004").strip()
    return int(raw)