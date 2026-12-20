"""Google ID token for calling a private Cloud Run service.

Local ``http://`` URLs skip this. An ``https://`` URL is treated as Cloud Run:
the caller sends ``Authorization: Bearer <id token>`` for that audience.
Cloud Run reads the token from the metadata server. A laptop can set
``GOOGLE_ID_TOKEN`` instead. This module does not check ``ARTS_SERVICE_TOKEN``.
"""

from __future__ import annotations

import os
from urllib.parse import quote

import httpx

_METADATA = (
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/identity"
)


class GoogleIdentityError(RuntimeError):
    """A Cloud Run ID token could not be obtained."""


def cloud_run_audience(base_url: str) -> str | None:
    """Return the Cloud Run audience, or None for a local HTTP URL."""
    text = (base_url or "").strip().rstrip("/")
    if text.startswith("https://"):
        return text
    return None


def google_id_token(audience: str, *, client: httpx.Client | None = None) -> str:
    """Return an ID token for ``audience``."""
    target = (audience or "").strip().rstrip("/")
    if not target:
        raise GoogleIdentityError("Cloud Run audience is empty.")
    env_token = (os.getenv("GOOGLE_ID_TOKEN") or "").strip()
    if env_token:
        return env_token
    return _metadata_id_token(target, client)


def cloud_run_auth_headers(
    base_url: str,
    *,
    client: httpx.Client | None = None,
) -> dict[str, str]:
    """Bearer headers for a private Cloud Run URL. Empty for local HTTP."""
    audience = cloud_run_audience(base_url)
    if audience is None:
        return {}
    return {"Authorization": f"Bearer {google_id_token(audience, client=client)}"}


def _metadata_id_token(audience: str, client: httpx.Client | None) -> str:
    owns_client = client is None
    http = client or httpx.Client(timeout=5.0)
    url = f"{_METADATA}?audience={quote(audience, safe='')}"
    try:
        response = http.get(url, headers={"Metadata-Flavor": "Google"})
    except httpx.HTTPError as exc:
        raise GoogleIdentityError(
            "Could not obtain a Cloud Run ID token. Set GOOGLE_ID_TOKEN, or run "
            f"where the metadata server is available. {exc}"
        ) from exc
    finally:
        if owns_client:
            http.close()
    if response.status_code >= 400:
        raise GoogleIdentityError(
            "Could not obtain a Cloud Run ID token from the metadata server: "
            f"HTTP {response.status_code}"
        )
    token = (response.text or "").strip()
    if not token:
        raise GoogleIdentityError(
            "The metadata server did not return an ID token. "
            "Set GOOGLE_ID_TOKEN or grant the service account run.invoker."
        )
    return token
