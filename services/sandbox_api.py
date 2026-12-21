"""HTTP pytest runner for the target repository (not the ARTS install).

From the repo root:

    python -m services.sandbox_api

Docker: see docs/SANDBOX.md. The graph executor posts to this service (`SANDBOX_BASE_URL`).
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from shared.logging_config import configure_logging
from shared.paths import get_safe_full_path, get_source_service_dir
from shared.repo_language import is_python_pipeline
from shared.sandbox_config import sandbox_listen_host, sandbox_listen_port
from shared.sandbox_repo import (
    SandboxRepoError,
    prepare_sandbox_repo,
    sync_test_file_from_files,
)
from shared.service_token import ServiceTokenMiddleware
from utils.testing import run_tests

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = 60
_DEFAULT_INSTALL_TIMEOUT = 300

# Target modules may build a database URL at import time. These values only
# make that URL parseable. create_engine does not connect during import, and
# the generated tests still mock the database calls.
_IMPORT_DB_DEFAULTS = {
    "DB_USER": "arts",
    "DB_PASSWORD": "arts",
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "5432",
    "DB_NAME": "arts",
}


class RunRequest(BaseModel):
    test_path: str = Field(min_length=1, description="Test file relative to the target repo")
    repo_path: str | None = None
    target_file: str | None = None
    timeout: int = Field(default=_DEFAULT_TIMEOUT, ge=1, le=600)
    install: bool = False
    install_timeout: int = Field(default=_DEFAULT_INSTALL_TIMEOUT, ge=1, le=1800)


class RunResponse(BaseModel):
    status: str
    logs: str


class HealthResponse(BaseModel):
    status: str
    repo_path: str
    repo_exists: bool


def _resolve_repo(repo_path: str | None) -> str:
    try:
        return prepare_sandbox_repo(repo_path)
    except (RuntimeError, SandboxRepoError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _fill_missing_db_env(env: dict[str, str]) -> None:
    """Supply import-time database settings without replacing values already set."""
    for key, value in _IMPORT_DB_DEFAULTS.items():
        current = env.get(key)
        if current is None or not str(current).strip():
            env[key] = value


def _pytest_env(repo_root: str, target_file: str | None) -> dict[str, str]:
    env = os.environ.copy()
    _fill_missing_db_env(env)
    parts = [repo_root]
    if is_python_pipeline() and target_file and target_file.strip():
        service_dir = get_source_service_dir(repo_root, target_file.strip())
        if service_dir:
            parts.append(service_dir)
    existing = env.get("PYTHONPATH", "")
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def _install_target_repo(repo_root: str, timeout: int) -> tuple[str, str] | None:
    """Install the repository under test into this interpreter. Returns an error pair, or None."""
    requirements = os.path.join(repo_root, "requirements.txt")
    pyproject = os.path.join(repo_root, "pyproject.toml")
    if os.path.isfile(requirements):
        command = [sys.executable, "-m", "pip", "install", "-r", requirements]
    elif os.path.isfile(pyproject):
        command = [sys.executable, "-m", "pip", "install", "."]
    else:
        return (
            "failed",
            "No requirements.txt or pyproject.toml in the target repository. "
            "Nothing to install.",
        )
    logger.info("Installing target repo: %s", " ".join(command))
    try:
        result = subprocess.run(
            command,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return "failed", "Timeout: installing the target repository took too long."
    except Exception as exc:
        return "failed", f"Install error: {exc}"
    if result.returncode != 0:
        return "failed", (result.stdout or "") + "\n" + (result.stderr or "")
    return None


def execute_run(body: RunRequest, repo_root: str) -> RunResponse:
    try:
        sync_test_file_from_files(repo_root, body.test_path)
    except SandboxRepoError as exc:
        return RunResponse(status="failed", logs=str(exc))
    full_path = get_safe_full_path(repo_root, body.test_path)
    if not full_path:
        return RunResponse(status="failed", logs="Error: test path is outside the target repository.")
    if not os.path.isfile(full_path):
        return RunResponse(status="failed", logs=f"Error: test file not found: {full_path}")
    if body.install:
        error = _install_target_repo(repo_root, body.install_timeout)
        if error is not None:
            status, logs = error
            return RunResponse(status=status, logs=logs)
    status, logs = run_tests(
        full_path,
        repo_root,
        env=_pytest_env(repo_root, body.target_file),
        timeout=body.timeout,
    )
    return RunResponse(status=status, logs=logs)


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_dotenv()
        configure_logging()
        yield

    app = FastAPI(title="ARTS Sandbox", lifespan=lifespan)
    app.add_middleware(ServiceTokenMiddleware)

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        try:
            repo_root = await asyncio.to_thread(prepare_sandbox_repo, None)
        except (RuntimeError, SandboxRepoError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return HealthResponse(
            status="ok",
            repo_path=repo_root,
            repo_exists=os.path.isdir(repo_root),
        )

    @app.post("/run", response_model=RunResponse)
    async def run(body: RunRequest) -> RunResponse:
        repo_root = _resolve_repo(body.repo_path)
        return await asyncio.to_thread(execute_run, body, repo_root)

    return app


app = create_app()


def main() -> None:
    import uvicorn

    load_dotenv()
    configure_logging()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    uvicorn.run(
        "services.sandbox_api:app",
        host=sandbox_listen_host(),
        port=sandbox_listen_port(),
        reload=False,
    )


if __name__ == "__main__":
    main()
