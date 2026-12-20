"""Thin POST+JSON helper for internal HTTP services (Files, RAG, Sandbox)."""

from __future__ import annotations

import httpx

from shared.service_token import service_auth_headers


def _http_error_message(label: str, path: str, base: str, exc: httpx.HTTPError) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        detail = exc.response.text
        return f"Error calling {label} {path}: HTTP {exc.response.status_code} {detail}"
    return (
        f"Error calling {label} {path}: {exc}. "
        f"Is the {label} service running at {base}?"
    )


async def post_json_async(
    base: str,
    path: str,
    payload: dict,
    *,
    timeout: float,
    label: str,
    headers: dict[str, str] | None = None,
) -> dict | str:
    """POST JSON; returns parsed body dict or an error message string."""
    root = base.rstrip("/")
    url = f"{root}{path}"
    request_headers = service_auth_headers() if headers is None else headers
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                url, json=payload, timeout=timeout, headers=request_headers
            )
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPError as exc:
        return _http_error_message(label, path, root, exc)
    if isinstance(body, dict):
        return body
    return f"Error: invalid {label} API response"


def post_json_sync(
    base: str,
    path: str,
    payload: dict,
    *,
    timeout: float,
    label: str,
    headers: dict[str, str] | None = None,
) -> dict | str:
    """Sync POST JSON; returns parsed body dict or an error message string."""
    root = base.rstrip("/")
    url = f"{root}{path}"
    request_headers = service_auth_headers() if headers is None else headers
    try:
        with httpx.Client() as client:
            response = client.post(
                url, json=payload, timeout=timeout, headers=request_headers
            )
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPError as exc:
        return _http_error_message(label, path, root, exc)
    if isinstance(body, dict):
        return body
    return f"Error: invalid {label} API response"


def get_json_sync(
    base: str,
    path: str,
    *,
    timeout: float,
    label: str,
    headers: dict[str, str] | None = None,
) -> dict | str:
    """Sync GET JSON; returns parsed body dict or an error message string."""
    root = base.rstrip("/")
    url = f"{root}{path}"
    request_headers = service_auth_headers() if headers is None else headers
    try:
        with httpx.Client() as client:
            response = client.get(
                url, timeout=timeout, headers=request_headers
            )
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPError as exc:
        return _http_error_message(label, path, root, exc)
    if isinstance(body, dict):
        return body
    return f"Error: invalid {label} API response"