"""Shared HTTP client for the Sandbox service (executor node)."""

from __future__ import annotations

from shared.google_identity import GoogleIdentityError, cloud_run_auth_headers
from shared.http_json import post_json_async
from shared.sandbox_config import sandbox_base_url
from shared.service_token import service_auth_headers

_LABEL = "Sandbox"


def sandbox_request_headers(base_url: str | None = None) -> dict[str, str]:
    """Auth headers for Sandbox. Cloud Run uses a Google ID token."""
    root = (base_url if base_url is not None else sandbox_base_url()).rstrip("/")
    cloud_headers = cloud_run_auth_headers(root)
    if cloud_headers:
        return cloud_headers
    return service_auth_headers()


async def post_sandbox_async(
    path: str,
    payload: dict,
    *,
    timeout: float,
) -> dict | str:
    """POST to Sandbox API; returns JSON body or an error message string."""
    root = sandbox_base_url()
    try:
        headers = sandbox_request_headers(root)
    except GoogleIdentityError as exc:
        return f"Error calling {_LABEL} {path}: {exc}"
    return await post_json_async(
        root, path, payload, timeout=timeout, label=_LABEL, headers=headers
    )
