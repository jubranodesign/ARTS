"""LangGraph agent HTTP service — POST /runs for jobs (Cloud Tasks later).

Dependencies: postgres checkpoints, mcp-rag, mcp-files, files, sandbox, rag (ingest on pass).
"""

from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from graph.runner import run_graph_async
from graph.thread_lock import ThreadBusyError
from shared.constants import resolve_user_task
from shared.graph_config import GRAPH_CONFIG_OVERRIDE_KEYS, new_run_thread_id
from shared.graph_service_config import graph_listen_host, graph_listen_port
from shared.logging_config import configure_logging
from shared.repo_cli import service_repo_root
from shared.service_token import ServiceTokenMiddleware

logger = logging.getLogger(__name__)


class RunRequest(BaseModel):
    user_task: str = Field(min_length=1)
    thread_id: str | None = None
    repo_path: str | None = None
    model_provider: str | None = None
    model_providers: dict[str, str] | None = None


class RunResponse(BaseModel):
    thread_id: str
    test_run_status: str
    test_file_path: str | None = None
    last_run_logs: str | None = None
    target_file: str | None = None
    run_log_path: str | None = None


class HealthResponse(BaseModel):
    status: str


def _overrides_from_request(body: RunRequest) -> dict:
    overrides: dict = {}
    raw_thread = (body.thread_id or "").strip()
    overrides["thread_id"] = raw_thread if raw_thread else new_run_thread_id()
    if body.model_provider:
        overrides["model_provider"] = body.model_provider
    if body.model_providers:
        overrides["model_providers"] = body.model_providers
    return overrides


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_dotenv()
        configure_logging()
        yield

    app = FastAPI(title="ARTS Graph", lifespan=lifespan)
    app.add_middleware(ServiceTokenMiddleware)

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.post("/runs", response_model=RunResponse)
    async def run_agent(body: RunRequest) -> RunResponse:
        try:
            service_repo_root(body.repo_path)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        task = resolve_user_task(body.user_task)
        overrides = _overrides_from_request(body)
        bad = set(overrides) - GRAPH_CONFIG_OVERRIDE_KEYS
        if bad:
            raise HTTPException(status_code=400, detail=f"Invalid overrides: {bad}")
        logger.info(
            "Graph run starting task_len=%s thread_id=%s",
            len(task),
            overrides["thread_id"],
        )
        try:
            result = await run_graph_async(
                task,
                repo_path=None,
                overrides=overrides,
            )
        except ThreadBusyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("Graph run failed")
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return RunResponse(**result)

    return app


app = create_app()


def main() -> None:
    import uvicorn

    load_dotenv()
    configure_logging()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    uvicorn.run(
        "services.graph_api:app",
        host=graph_listen_host(),
        port=graph_listen_port(),
        reload=False,
    )


if __name__ == "__main__":
    main()