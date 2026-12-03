"""Shared bearer token for ARTS HTTP services.

When ``ARTS_SERVICE_TOKEN`` is empty, checks are skipped (local compose).
When it is set, every service requires ``Authorization: Bearer <token>``
except ``GET /health``.
"""

from __future__ import annotations

import os
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


def service_token() -> str:
    return (os.getenv("ARTS_SERVICE_TOKEN") or "").strip()


def service_auth_headers() -> dict[str, str]:
    token = service_token()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def token_accepted(authorization: str | None) -> bool:
    expected = service_token()
    if not expected:
        return True
    if not authorization:
        return False
    scheme, _, presented = authorization.partition(" ")
    if scheme.lower() != "bearer" or not presented.strip():
        return False
    return secrets.compare_digest(presented.strip(), expected)


class ServiceTokenMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/health":
            return await call_next(request)
        if token_accepted(request.headers.get("authorization")):
            return await call_next(request)
        return JSONResponse(
            {"detail": "Invalid or missing service token"},
            status_code=401,
        )


def run_mcp_sse(mcp) -> None:
    """Run a FastMCP SSE server with the same service-token check."""
    import anyio
    import uvicorn

    async def _serve() -> None:
        app = mcp.sse_app()
        app.add_middleware(ServiceTokenMiddleware)
        config = uvicorn.Config(
            app,
            host=mcp.settings.host,
            port=mcp.settings.port,
            log_level=mcp.settings.log_level.lower(),
        )
        await uvicorn.Server(config).serve()

    anyio.run(_serve)
