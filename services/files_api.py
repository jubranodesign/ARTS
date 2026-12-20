"""Thin HTTP wrapper around repo read/write/patch (same contract as agent tools).

From the repo root:

    python -m services.files_api

Docker / compose: see docs/FILES.md and docker/files.env.example
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Callable, Literal, TypeVar

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from shared.files_config import files_listen_host, files_listen_port
from shared.files_repo import FilesRepoError, prepare_files_repo
from shared.logging_config import configure_logging
from shared.service_token import ServiceTokenMiddleware
from utils.patch import apply_search_replace_patch
from utils.repo_files import read_repo_text, resolve_repo_file, write_repo_text

logger = logging.getLogger(__name__)

T = TypeVar("T")


ReadFormat = Literal["tool", "content"]


class ReadRequest(BaseModel):
    file_path: str = Field(min_length=1, description="Relative to REPO_PATH / repo root")
    repo_path: str | None = None
    response_format: ReadFormat = Field(
        default="tool",
        description="tool: MCP/agent tool text; content: raw file body for prompts",
    )


class WriteRequest(BaseModel):
    file_path: str = Field(min_length=1)
    content: str
    repo_path: str | None = None


class PatchRequest(BaseModel):
    file_path: str = Field(min_length=1)
    patch_content: str = Field(min_length=1)
    repo_path: str | None = None


class TextResponse(BaseModel):
    text: str
    content: str | None = None


class HealthResponse(BaseModel):
    status: str
    repo_path: str
    repo_exists: bool


def _resolve_repo(repo_path: str | None) -> str:
    try:
        return prepare_files_repo(repo_path)
    except (RuntimeError, FilesRepoError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _run_sync(fn: Callable[..., T], *args, **kwargs) -> T:
    return await asyncio.to_thread(fn, *args, **kwargs)


def _read_file(repo_root: str, file_path: str) -> tuple[str, str | None]:
    """Return (tool_text_or_error, raw_content_or_none)."""
    logger.info("Reading file: %s", file_path)
    full_path = resolve_repo_file(repo_root, file_path)
    if not os.path.exists(full_path):
        err = (
            f"Error: File not found. Tried to access: {full_path}. "
            "Ensure your path is relative to the project root."
        )
        return err, None
    content = read_repo_text(repo_root, file_path)
    tool_text = f"SUCCESS: File read from absolute path: {full_path}\n{content}"
    logger.debug("Reading file response length=%s", len(tool_text))
    return tool_text, content


def _write_sync(repo_root: str, file_path: str, content: str) -> str:
    full_path = write_repo_text(repo_root, file_path, content)
    logger.info("Writing file: %s", full_path)
    return f"SUCCESS: File written to absolute path: {full_path}"


def _patch_sync(repo_root: str, file_path: str, patch_content: str) -> str:
    logger.debug("patch file_path=%s", file_path)
    full_path = resolve_repo_file(repo_root, file_path)
    if not os.path.exists(full_path):
        return f"Error: File {file_path} (Full path: {full_path}) not found."
    content = read_repo_text(repo_root, file_path)
    new_content, error = apply_search_replace_patch(content, patch_content)
    if error is not None:
        return error
    write_repo_text(repo_root, file_path, new_content)
    logger.info("patch successfully applied %s", file_path)
    return f"Successfully patched {file_path}."


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_dotenv()
        configure_logging()
        yield

    app = FastAPI(title="ARTS Files", lifespan=lifespan)
    app.add_middleware(ServiceTokenMiddleware)

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        try:
            repo_root = await _run_sync(prepare_files_repo, None)
        except (RuntimeError, FilesRepoError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        exists = os.path.isdir(repo_root)
        return HealthResponse(status="ok", repo_path=repo_root, repo_exists=exists)

    @app.post("/read", response_model=TextResponse)
    async def read(body: ReadRequest) -> TextResponse:
        repo_root = _resolve_repo(body.repo_path)
        tool_text, raw = await _run_sync(_read_file, repo_root, body.file_path)
        if body.response_format == "content":
            if raw is None:
                return TextResponse(text=tool_text, content=None)
            return TextResponse(text="", content=raw)
        return TextResponse(text=tool_text, content=None)

    @app.post("/write", response_model=TextResponse)
    async def write(body: WriteRequest) -> TextResponse:
        repo_root = _resolve_repo(body.repo_path)
        try:
            text = await _run_sync(_write_sync, repo_root, body.file_path, body.content)
        except Exception as exc:
            return TextResponse(text=f"Error writing file: {exc}")
        return TextResponse(text=text)

    @app.post("/patch", response_model=TextResponse)
    async def patch(body: PatchRequest) -> TextResponse:
        repo_root = _resolve_repo(body.repo_path)
        try:
            text = await _run_sync(_patch_sync, repo_root, body.file_path, body.patch_content)
        except Exception as exc:
            return TextResponse(text=f"An error occurred during patching: {exc}")
        return TextResponse(text=text)

    return app


app = create_app()


def main() -> None:
    import sys

    import uvicorn

    load_dotenv()
    configure_logging()
    if sys.platform == "win32":
        import asyncio

        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    uvicorn.run(
        "services.files_api:app",
        host=files_listen_host(),
        port=files_listen_port(),
        reload=False,
    )


if __name__ == "__main__":
    main()