"""Thin HTTP wrapper around the existing ingest pipeline and VectorDBService.

Postgres must already be running. From the repo root:

    python -m services.rag_api

Or with Docker (postgres + RAG); env from .env.rag (see docs/RAG.md):

    docker compose up -d --build
"""

from __future__ import annotations

import logging
import os
import re
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from ingest import ingest_passed_test_file, run_ingestion_mode
from services.vector_db_service import VectorDBService
from shared.ingest_snapshot import prepare_ingest_repo
from shared.logging_config import configure_logging
from shared.paths import normalize_relative_path
from shared.rag_config import rag_listen_host, rag_listen_port
from shared.rag_repo import RagRepoError, sync_test_file_from_files
from shared.repo_cli import service_repo_root
from shared.service_token import ServiceTokenMiddleware

logger = logging.getLogger(__name__)

SearchKind = Literal["bm25", "golden_tests", "source"]
IngestModeName = Literal["seed", "source", "both"]
_BM25_K = 3
_SEMANTIC_K = 5

_EMPTY_DB_TEXT = "🔍 Database is currently empty."
_EMPTY_BM25_TEXT = "Error: BM25 index is empty. Please run ingestion first."


class IngestRequest(BaseModel):
    mode: IngestModeName = "seed"
    repo_path: str | None = None


class IngestResponse(BaseModel):
    mode: IngestModeName
    repo_path: str
    ok: bool


class IngestTestFileRequest(BaseModel):
    file_path: str = Field(min_length=1, description="Test file relative to repo root")
    repo_path: str | None = None


class IngestTestFileResponse(BaseModel):
    file_path: str
    repo_path: str
    ok: bool


class Bm25SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    target_file: str | None = None


class SemanticSearchRequest(BaseModel):
    query: str = Field(min_length=1)


class SearchHit(BaseModel):
    relative_path: str
    content: str
    source_code: str = ""
    is_test: bool | None = None
    file_type: str | None = None
    test_status: str | None = None


class SearchResponse(BaseModel):
    kind: SearchKind
    query: str
    text: str
    hits: list[SearchHit]


class HealthResponse(BaseModel):
    status: str
    embeddings: int
    bm25: bool


def create_app(vdb: VectorDBService | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_dotenv()
        configure_logging()
        app.state.vdb = vdb if vdb is not None else VectorDBService()
        yield

    app = FastAPI(title="ARTS RAG", lifespan=lifespan)
    app.add_middleware(ServiceTokenMiddleware)

    @app.get("/health", response_model=HealthResponse)
    async def health(request: Request) -> HealthResponse:
        store = request.app.state.vdb
        embeddings = await store.acount()
        bm25 = await store.ahas_bm25_index()
        return HealthResponse(status="ok", embeddings=embeddings, bm25=bm25)

    @app.post("/ingest/test-file", response_model=IngestTestFileResponse)
    def ingest_test_file(body: IngestTestFileRequest, request: Request) -> IngestTestFileResponse:
        try:
            repo_root = service_repo_root(body.repo_path)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            sync_test_file_from_files(repo_root, body.file_path)
        except RagRepoError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        logger.info("HTTP ingest test file=%s repo=%s", body.file_path, repo_root)
        ok = ingest_passed_test_file(
            request.app.state.vdb, repo_root, body.file_path
        )
        if not ok:
            raise HTTPException(status_code=500, detail="Failed to index test file")
        return IngestTestFileResponse(
            file_path=body.file_path, repo_path=repo_root, ok=True
        )

    @app.post("/ingest", response_model=IngestResponse)
    def ingest(body: IngestRequest, request: Request) -> IngestResponse:
        try:
            repo_root, cleanup = prepare_ingest_repo(body.repo_path)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            logger.info("HTTP ingest mode=%s repo=%s", body.mode, repo_root)
            ok = run_ingestion_mode(request.app.state.vdb, body.mode, repo_root=repo_root)
            if not ok:
                raise HTTPException(
                    status_code=500, detail="Ingestion failed during database saving"
                )
            return IngestResponse(mode=body.mode, repo_path=repo_root, ok=True)
        finally:
            cleanup()

    @app.post("/search/bm25", response_model=SearchResponse)
    async def search_bm25(body: Bm25SearchRequest, request: Request) -> SearchResponse:
        return await _search_bm25(request.app.state.vdb, body)

    @app.post("/search/golden-tests", response_model=SearchResponse)
    async def search_golden_tests(body: SemanticSearchRequest, request: Request) -> SearchResponse:
        return await _search_semantic(request.app.state.vdb, body.query, is_test=True)

    @app.post("/search/source", response_model=SearchResponse)
    async def search_source(body: SemanticSearchRequest, request: Request) -> SearchResponse:
        return await _search_semantic(request.app.state.vdb, body.query, is_test=False)

    return app


def _bm25_query(query: str) -> str:
    """Normalize a BM25 symbol query.

    A bare name is treated as a function definition (``def name``). An explicit
    ``def`` or ``class`` prefix is kept. Both forms become ``def_name`` / ``class_name``.
    """
    processed = query.strip()
    if not re.match(r"^(def|class)(\s+|_)", processed, flags=re.IGNORECASE):
        processed = f"def {processed}"
    processed = processed.lower()
    return re.sub(r"^(def|class)\s+(\w+)", r"\1_\2", processed)


async def _search_bm25(vdb: VectorDBService, body: Bm25SearchRequest) -> SearchResponse:
    processed = _bm25_query(body.query)
    if not await vdb.ahas_bm25_index():
        return SearchResponse(kind="bm25", query=processed, text=_EMPTY_BM25_TEXT, hits=[])

    results = await vdb.asearch_bm25(processed, k=_BM25_K)
    if not results:
        return SearchResponse(
            kind="bm25",
            query=processed,
            text=f"No exact dependency found for query: '{processed}'",
            hits=[],
        )

    match = _select_bm25_hit(results, body.target_file)
    if match is None:
        return SearchResponse(
            kind="bm25",
            query=processed,
            text=(
                "INFO: No external dependencies discovered in the codebase "
                f"for symbol: '{processed}'."
            ),
            hits=[],
        )

    relative_path = match.metadata.get("relative_path", "Unknown path")
    source_code = match.page_content or ""
    hit = SearchHit(
        relative_path=relative_path,
        content=source_code,
        source_code=source_code,
        is_test=match.metadata.get("is_test"),
        file_type=match.metadata.get("file_type"),
        test_status=match.metadata.get("test_status"),
    )
    return SearchResponse(
        kind="bm25",
        query=processed,
        text=f"--- FOUND DEPENDENCY IN {relative_path} ---\n\n{source_code}\n",
        hits=[hit],
    )


def _select_bm25_hit(results, target_file: str | None):
    normalized_target = normalize_relative_path(target_file or "", lowercase=True)
    for doc in results:
        doc_path = normalize_relative_path(
            doc.metadata.get("relative_path", ""), lowercase=True
        )
        if normalized_target and (normalized_target in doc_path or doc_path in normalized_target):
            continue
        return doc
    return None


async def _search_semantic(vdb: VectorDBService, query: str, *, is_test: bool) -> SearchResponse:
    kind: SearchKind = "golden_tests" if is_test else "source"
    if await vdb.acount() == 0:
        return SearchResponse(kind=kind, query=query, text=_EMPTY_DB_TEXT, hits=[])

    filter_dict = {"is_test": is_test}
    text = await vdb.asearch_code(query, k=_SEMANTIC_K, filter_dict=filter_dict)
    docs = await vdb.asimilarity_search(query, k=_SEMANTIC_K, filter_dict=filter_dict)
    hits = [_hit_from_semantic(doc) for doc in docs]
    return SearchResponse(kind=kind, query=query, text=text, hits=hits)


def _hit_from_semantic(doc) -> SearchHit:
    metadata = doc.metadata or {}
    return SearchHit(
        relative_path=metadata.get("relative_path", "Unknown"),
        content=doc.page_content or "",
        source_code=metadata.get("source_code", ""),
        is_test=metadata.get("is_test"),
        file_type=metadata.get("file_type"),
        test_status=metadata.get("test_status"),
    )


app = create_app()


def main() -> None:
    import asyncio
    import sys

    import uvicorn

    load_dotenv()
    configure_logging()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    uvicorn.run(
        "services.rag_api:app",
        host=rag_listen_host(),
        port=rag_listen_port(),
        reload=False,
    )


if __name__ == "__main__":
    main()
