import argparse
import logging
from enum import Enum

from dotenv import load_dotenv

from services.code_processor import CodeProcessor
from services.document_factory import DocumentFactory
from services.scanner import CodeScanner
from services.vector_db_service import VectorDBService
from shared.paths import get_repo_path, get_repo_seed_path, normalize_relative_path
from shared.repo_language import (
    get_chunk_summary_prompt,
    get_ingest_allowed_extensions,
    get_seed_summary_prompt,
)
from shared.run_policy import get_ingest_model_provider
from utils.retrieval import prepare_bm25_documents, print_chunks_summary

logger = logging.getLogger(__name__)


class IngestMode(str, Enum):
    SEED = "seed"
    SOURCE = "source"


def resolve_ingest_target(repo_root: str, mode: IngestMode) -> tuple[str, bool]:
    if mode == IngestMode.SEED:
        return get_repo_seed_path(repo_root), True
    return repo_root, False


def default_prompt_for_mode(mode: IngestMode) -> str:
    return get_seed_summary_prompt() if mode == IngestMode.SEED else get_chunk_summary_prompt()


def run_ingestion(
    vdb: VectorDBService,
    provider=None,
    prompt=get_chunk_summary_prompt(),
    is_test=False,
    repo_path: str | None = None,
    processor=None,
    *,
    destination: VectorDBService | None = None,
    publish: bool = True,
) -> bool:
    if provider is None:
        provider = get_ingest_model_provider()
    logger.info("Ingestion script started")
    resolved_repo = repo_path or get_repo_path()
    logger.info(
        "Starting ingestion for: %s (Mode: %s)",
        resolved_repo,
        "Test/Seed" if is_test else "Source Code",
    )

    allowed = get_ingest_allowed_extensions(is_test=is_test)
    logger.info("Ingest scanner extensions: %s", sorted(allowed))
    scanner = CodeScanner(allowed_extensions=allowed)
    factory = DocumentFactory()
    proc = processor or CodeProcessor(provider=provider, summary_prompt=prompt)

    try:
        file_paths, root_path = scanner.scan(resolved_repo)
        # Seed files are approved examples. The same status marks a test the executor ran.
        extra = {"test_status": "passed"} if is_test else None
        documents = [
            doc
            for p in file_paths
            if (doc := factory.create_document(
                p, root_path, is_test=is_test, extra_metadata=extra
            )) is not None
        ]

        chunks = proc.process(documents)
        print_chunks_summary(chunks)

        bm25_documents = None
        if not is_test:
            logger.info("Building BM25 keyword index for source code...")
            bm25_documents = prepare_bm25_documents(chunks)
        else:
            logger.info("Skipping BM25 indexing (not required for Seed/Test data)")

        if publish:
            is_successful = vdb.publish_scope(
                chunks,
                is_test=is_test,
                bm25_documents=bm25_documents,
            )
        else:
            target = destination or vdb
            saved = target.save_documents(chunks)
            bm25_saved = True
            if bm25_documents is not None:
                bm25_saved = target.replace_bm25_documents(bm25_documents)
            is_successful = bool(saved and bm25_saved)

        if is_successful:
            logger.info("Ingestion completed successfully; data persisted in Postgres.")
            return True
        logger.error("Ingestion failed during database saving")
        return False

    except Exception as e:
        logger.error("Unexpected error during ingestion: %s", e)
        return False


def run_ingestion_for_repo(
    vdb: VectorDBService,
    mode: IngestMode = IngestMode.SEED,
    repo_root: str | None = None,
    provider: str | None = None,
    processor: CodeProcessor | None = None,
    *,
    destination: VectorDBService | None = None,
    publish: bool = True,
) -> bool:
    """Run ingestion for seed_data or full source tree under repo_root."""
    if provider is None:
        provider = get_ingest_model_provider()
    root = repo_root or get_repo_path()
    ingest_path, is_test = resolve_ingest_target(root, mode)
    prompt = default_prompt_for_mode(mode)
    proc = processor or CodeProcessor(provider=provider, summary_prompt=prompt)
    return run_ingestion(
        vdb=vdb,
        provider=provider,
        prompt=prompt,
        is_test=is_test,
        repo_path=ingest_path,
        processor=proc,
        destination=destination,
        publish=publish,
    )


def run_both_ingestion(
    vdb: VectorDBService,
    repo_root: str | None = None,
    provider: str | None = None,
) -> bool:
    """Write seed and source to a side collection, then publish both in one swap."""
    if provider is None:
        provider = get_ingest_model_provider()
    staging = vdb.open_staging()
    published = False
    try:
        seed_ok = run_ingestion_for_repo(
            vdb,
            IngestMode.SEED,
            repo_root=repo_root,
            provider=provider,
            destination=staging,
            publish=False,
        )
        if not seed_ok:
            return False
        source_ok = run_ingestion_for_repo(
            vdb,
            IngestMode.SOURCE,
            repo_root=repo_root,
            provider=provider,
            destination=staging,
            publish=False,
        )
        if not source_ok:
            return False
        published = vdb.publish_staging(staging)
        return published
    finally:
        if not published:
            vdb.discard_staging(staging)


def ingest_passed_test_file(
    vdb: VectorDBService,
    repo_path: str,
    relative_path: str,
    *,
    provider: str | None = None,
    processor: CodeProcessor | None = None,
) -> bool:
    """Index a single passing test file into the vector store (self-feeding after executor)."""
    from pathlib import Path

    from utils.repo_files import resolve_repo_file

    full_path = Path(resolve_repo_file(repo_path, relative_path))
    root_path = Path(repo_path)
    doc = DocumentFactory.create_document(
        full_path=full_path,
        root_path=root_path,
        is_test=True,
        extra_metadata={"test_status": "passed"},
    )
    if doc is None:
        logger.error("Could not create document for test file %s", relative_path)
        return False
    if provider is None:
        provider = get_ingest_model_provider()
    proc = processor or CodeProcessor(
        provider=provider, summary_prompt=get_seed_summary_prompt()
    )
    chunks = proc.process([doc])
    if not chunks:
        logger.error("No chunks produced for %s", relative_path)
        return False
    rel = normalize_relative_path(relative_path)
    return bool(vdb.publish_scope(chunks, relative_path=rel))


def run_ingestion_mode(
    vdb: VectorDBService,
    mode: str,
    repo_root: str | None = None,
    provider: str | None = None,
) -> bool:
    """Run ingest for mode: both, seed, or source."""
    if mode == "both":
        return run_both_ingestion(vdb, repo_root=repo_root, provider=provider)
    if mode == "seed":
        return run_ingestion_for_repo(vdb, IngestMode.SEED, repo_root=repo_root, provider=provider)
    if mode == "source":
        return run_ingestion_for_repo(vdb, IngestMode.SOURCE, repo_root=repo_root, provider=provider)
    raise ValueError(f"Unknown ingest mode: {mode!r}")


if __name__ == "__main__":
    import sys

    from shared.logging_config import configure_logging
    from shared.repo_cli import add_repo_path_argument, resolve_repo_path

    load_dotenv()
    configure_logging()

    parser = argparse.ArgumentParser(description="Ingest repository code into the vector store.")
    add_repo_path_argument(parser)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--full",
        action="store_true",
        help="Ingest the full source repository only.",
    )
    mode_group.add_argument(
        "--both",
        action="store_true",
        help="Ingest seed data, then full source (recommended setup).",
    )
    args = parser.parse_args()
    try:
        repo_root = resolve_repo_path(args.repo_path)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    vdb = VectorDBService()
    if args.both:
        mode = "both"
    elif args.full:
        mode = "source"
    else:
        mode = "seed"
    run_ingestion_mode(vdb, mode, repo_root=repo_root)
