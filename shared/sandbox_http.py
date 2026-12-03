"""Shared HTTP client for the Sandbox service (executor node)."""

from __future__ import annotations

from shared.http_json import post_json_async
from shared.sandbox_config import sandbox_base_url

_LABEL = "Sandbox"


async def post_sandbox_async(
    path: str,
    payload: dict,
    *,
    timeout: float,
) -> dict | str:
    """POST to Sandbox API; returns JSON body or an error message string."""
    return await post_json_async(
        sandbox_base_url(), path, payload, timeout=timeout, label=_LABEL
    )