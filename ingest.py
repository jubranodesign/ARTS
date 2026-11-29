import argparse
import logging
from enum import Enum

from dotenv import load_dotenv

from services.code_processor import CodeProcessor
from services.document_factory import DocumentFactory
from services.scanner import CodeScanner
from services.vector_db_service import VectorDBService
from shared.paths import get_repo_path, get_repo_seed_path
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
):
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
        documents = [
            doc
            for p in file_paths
            if (doc := factory.create_document(p, root_path, is_test=is_test)) is not None
        ]

        chunks = proc.process(documents)
        print_chunks_summary(chunks)

        success = vdb.save_documents(chunks)

        bm25_saved = True
        if not is_test:
            logger.info("Building BM25 keyword index for source code...")
            bm25_documents = prepare_bm25_documents(chunks)
            bm25_saved = vdb.replace_bm25_documents(bm25_documents)
        else:
            logger.info("Skipping BM25 indexing (not required for Seed/Test data)")

        is_successful = success and (is_test or bm25_saved)

        if is_successful:
            logger.info("Ingestion completed successfully; data persisted in Postgres.")
        else:
            logger.error("Ingestion failed during database saving")

    except Exception as e:
        logger.error("Unexpected error during ingestion: %s", e)


def run_ingestion_for_repo(
    vdb: VectorDBService,
    mode: IngestMode = IngestMode.SEED,
    repo_root: str | None = None,
    provider: str | None = None,
    processor: CodeProcessor | None = None,
) -> None:
    """Run ingestion for seed_data or full source tree under repo_root."""
    if provider is None:
        provider = get_ingest_model_provider()
    root = repo_root or get_repo_path()
    ingest_path, is_test = resolve_ingest_target(root, mode)
    prompt = default_prompt_for_mode(mode)
    proc = processor or CodeProcessor(provider=provider, summary_prompt=prompt)
    run_ingestion(
        vdb=vdb,
        provider=provider,
        prompt=prompt,
        is_test=is_test,
        repo_path=ingest_path,
        processor=proc,
    )


def run_both_ingestion(
    vdb: VectorDBService,
    repo_root: str | None = None,
    provider: str | None = None,
) -> None:
    """Seed/golden tests first, then full source (pgvector + BM25)."""
    if provider is None:
        provider = get_ingest_model_provider()
    run_ingestion_for_repo(vdb, IngestMode.SEED, repo_root=repo_root, provider=provider)
    run_ingestion_for_repo(vdb, IngestMode.SOURCE, repo_root=repo_root, provider=provider)


def run_ingestion_mode(
    vdb: VectorDBService,
    mode: str,
    repo_root: str | None = None,
    provider: str | None = None,
) -> None:
    """Run ingest for mode: both, seed, or source."""
    if mode == "both":
        run_both_ingestion(vdb, repo_root=repo_root, provider=provider)
    elif mode == "seed":
        run_ingestion_for_repo(vdb, IngestMode.SEED, repo_root=repo_root, provider=provider)
    elif mode == "source":
        run_ingestion_for_repo(vdb, IngestMode.SOURCE, repo_root=repo_root, provider=provider)
    else:
        raise ValueError(f"Unknown ingest mode: {mode!r}")


if __name__ == "__main__":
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
    repo_root = resolve_repo_path(args.repo_path)

    vdb = VectorDBService()
    if args.both:
        mode = "both"
    elif args.full:
        mode = "source"
    else:
        mode = "seed"
    run_ingestion_mode(vdb, mode, repo_root=repo_root)
