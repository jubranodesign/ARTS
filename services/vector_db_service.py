import asyncio
import json
import logging
import os
import threading
import uuid

from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document
from langchain_postgres import PGVector
from sqlalchemy import create_engine, text

from shared.embeddings import get_embeddings_model
from shared.rag_config import get_database_url
from shared.repo_language import get_bm25_preprocess_func

logger = logging.getLogger(__name__)


class VectorDBService:
    """Semantic search through LangChain PGVector. BM25 uses BM25Retriever."""

    def __init__(
        self,
        database_url: str | None = None,
        collection_name: str = "codebase_index",
        embeddings=None,
    ):
        raw_url = database_url or get_database_url()
        self._database_url = _sqlalchemy_url(raw_url)
        self._collection = collection_name
        self._embeddings = embeddings or get_embeddings_model()
        self._engine = create_engine(self._database_url)
        self._bm25_retriever: BM25Retriever | None = None
        self._bm25_cache_key: tuple[int, int] | None = None
        self._bm25_lock = threading.Lock()
        logger.info("Initializing Postgres vector store collection=%s", collection_name)
        try:
            self._store = PGVector(
                embeddings=self._embeddings,
                collection_name=collection_name,
                connection=self._database_url,
                use_jsonb=True,
                create_extension=True,
            )
            self._ensure_bm25_table()
        except Exception as exc:
            raise RuntimeError(
                "Could not connect to Postgres. Start it with `docker compose up -d` "
                "and check DATABASE_URL."
            ) from exc

    def count(self) -> int:
        statement = text(
            """
            SELECT COUNT(*) AS n
            FROM langchain_pg_embedding AS embedding
            JOIN langchain_pg_collection AS collection
              ON embedding.collection_id = collection.uuid
            WHERE collection.name = :name
            """
        )
        with self._engine.connect() as conn:
            row = conn.execute(statement, {"name": self._collection}).one()
        return int(row.n)

    def new_staging_collection_name(self) -> str:
        """Private side collection for one publish. Concurrent ingests do not share it."""
        return new_staging_collection_name(self._collection)

    def delete_all_embeddings(self) -> int:
        """Drop every embedding row for this collection (keeps the collection record)."""
        with self._engine.begin() as conn:
            result = conn.execute(
                _delete_embeddings_sql(),
                {"name": self._collection},
            )
            return int(result.rowcount or 0)

    def delete_embeddings(
        self,
        *,
        is_test: bool | None = None,
        relative_path: str | None = None,
    ) -> int:
        """Remove rows in this collection. Scope by test flag and/or file path."""
        predicate, params = _scope_predicate(is_test=is_test, relative_path=relative_path)
        params["name"] = self._collection
        with self._engine.begin() as conn:
            result = conn.execute(_delete_embeddings_sql(predicate), params)
            return int(result.rowcount or 0)

    def open_staging(self) -> "VectorDBService":
        """Empty side collection. Search keeps reading this store until publish."""
        staging = VectorDBService(
            database_url=self._database_url,
            collection_name=self.new_staging_collection_name(),
            embeddings=self._embeddings,
        )
        staging.delete_all_embeddings()
        staging._clear_bm25_rows()
        return staging

    def publish_scope(
        self,
        chunks: list,
        *,
        is_test: bool | None = None,
        relative_path: str | None = None,
        bm25_documents: list | None = None,
    ) -> bool:
        """Write one scope to staging, then replace only that scope on the live index."""
        if not chunks:
            logger.warning("No chunks provided to publish.")
            return False
        staging_name = self.new_staging_collection_name()
        published = False
        try:
            store = PGVector(
                embeddings=self._embeddings,
                collection_name=staging_name,
                connection=self._database_url,
                use_jsonb=True,
                create_extension=False,
            )
            logger.info("Adding %s chunks to staging collection %s", len(chunks), staging_name)
            store.add_documents(chunks)
            if bm25_documents is not None and not self._replace_bm25_named(staging_name, bm25_documents):
                return False
            published = self._swap_in(
                staging_name,
                is_test=is_test,
                relative_path=relative_path,
                include_bm25=bm25_documents is not None,
            )
            return published
        except Exception as exc:
            logger.error("Error adding documents to staging %s: %s", staging_name, exc)
            return False
        finally:
            if not published:
                self._discard_named_staging(staging_name)

    def publish_staging(self, staging: "VectorDBService") -> bool:
        """Replace the live pgvector collection and BM25 corpus with staging. One commit."""
        if staging._collection == self._collection:
            logger.error("Refusing to publish a collection onto itself")
            return False
        return self._swap_in(staging._collection, replace_all=True, include_bm25=True)

    def discard_staging(self, staging: "VectorDBService") -> None:
        """Drop an unpublished side collection after a failed ingest."""
        self._discard_named_staging(staging._collection)

    def save_documents(self, chunks: list) -> bool:
        if not chunks:
            logger.warning("No chunks provided to save.")
            return False
        try:
            logger.info("Adding %s chunks to the vector store...", len(chunks))
            self._store.add_documents(chunks)
            logger.info("Data persisted successfully.")
            return True
        except Exception as exc:
            logger.error("Error adding documents: %s", exc)
            return False

    def replace_bm25_documents(self, documents: list) -> bool:
        """Replace the stored keyword corpus. Ranking stays in BM25Retriever."""
        if not self._replace_bm25_named(self._collection, documents):
            return False
        self._invalidate_bm25_cache()
        return True

    def has_bm25_index(self) -> bool:
        statement = text(
            "SELECT COUNT(*) AS n FROM bm25_chunks WHERE collection_name = :name"
        )
        with self._engine.connect() as conn:
            row = conn.execute(statement, {"name": self._collection}).one()
        return int(row.n) > 0

    def search_bm25(self, query: str, k: int = 3) -> list[Document]:
        retriever = self._get_bm25_retriever()
        if retriever is None:
            return []
        view = _bm25_retriever_view(retriever, k)
        return list(view.invoke(query))

    def search_code(self, query: str, k: int = 5, filter_dict: dict | None = None) -> str:
        if self.count() == 0:
            return "🔍 Database is currently empty."

        docs = self.similarity_search(query, k=k, filter_dict=filter_dict)
        formatted_results = []
        for i, doc in enumerate(docs):
            metadata = doc.metadata
            source = metadata.get("relative_path", "Unknown")
            source_code = metadata.get("source_code", "")
            is_test = metadata.get("is_test", False)
            test_status = metadata.get("test_status", "N/A")
            file_type = metadata.get("file_type", "code")
            header = (
                f"--- RESULT {i + 1} | FILE: {source} | TYPE: {file_type} "
                f"| IS_TEST: {is_test} | STATUS: {test_status} ---"
            )
            formatted_results.append(f"{header}\nDESCRIPTION: {doc.page_content}\n{source_code}")
        logger.debug("search_code formatted_results:\n%s", "\n\n".join(formatted_results))
        return "\n\n".join(formatted_results)

    def similarity_search(
        self,
        query: str,
        k: int = 5,
        filter_dict: dict | None = None,
    ) -> list[Document]:
        return [
            doc
            for doc, _score in self.similarity_search_with_score(
                query, k=k, filter_dict=filter_dict
            )
        ]

    def similarity_search_with_score(
        self,
        query: str,
        k: int = 10,
        filter_dict: dict | None = None,
    ) -> list[tuple[Document, float]]:
        return self._store.similarity_search_with_score(
            query,
            k=k,
            filter=filter_dict,
        )

    async def acount(self) -> int:
        return await asyncio.to_thread(self.count)

    async def ahas_bm25_index(self) -> bool:
        return await asyncio.to_thread(self.has_bm25_index)

    async def asearch_bm25(self, query: str, k: int = 3) -> list[Document]:
        return await asyncio.to_thread(self.search_bm25, query, k)

    async def asearch_code(
        self, query: str, k: int = 5, filter_dict: dict | None = None
    ) -> str:
        return await asyncio.to_thread(self.search_code, query, k, filter_dict)

    async def asimilarity_search(
        self,
        query: str,
        k: int = 5,
        filter_dict: dict | None = None,
    ) -> list[Document]:
        return await asyncio.to_thread(self.similarity_search, query, k, filter_dict)

    def clear_db(self) -> None:
        self._store.delete_collection()
        with self._engine.begin() as conn:
            conn.execute(
                text("DELETE FROM bm25_chunks WHERE collection_name = :name"),
                {"name": self._collection},
            )
        self._invalidate_bm25_cache()
        logger.info("Database cleared.")

    def _discard_named_staging(self, collection_name: str) -> None:
        try:
            self._clear_named_rows(collection_name)
            with self._engine.begin() as conn:
                conn.execute(_delete_collection_sql(), {"name": collection_name})
        except Exception as exc:
            logger.error("Failed to discard staging collection %s: %s", collection_name, exc)

    def _clear_bm25_rows(self) -> None:
        self._clear_named_rows(self._collection, embeddings=False, bm25=True)
        self._invalidate_bm25_cache()

    def _clear_named_rows(self, collection_name: str, *, embeddings: bool = True, bm25: bool = True) -> None:
        with self._engine.begin() as conn:
            if embeddings:
                conn.execute(_delete_embeddings_sql(), {"name": collection_name})
            if bm25:
                conn.execute(_delete_bm25_sql(), {"name": collection_name})

    def _replace_bm25_named(self, collection_name: str, documents: list) -> bool:
        try:
            with self._engine.begin() as conn:
                _write_bm25(conn, collection_name, documents)
            logger.info("BM25 corpus replaced with %s chunks for %s.", len(documents), collection_name)
            return True
        except Exception as exc:
            logger.error("Error saving BM25 corpus for %s: %s", collection_name, exc)
            return False

    def _swap_in(
        self,
        staging_name: str,
        *,
        is_test: bool | None = None,
        relative_path: str | None = None,
        replace_all: bool = False,
        include_bm25: bool = False,
    ) -> bool:
        """Move staging rows onto the live collection in one transaction.

        The first publish has no live collection row. That row is renamed
        from the staging name, so embeddings keep the same collection id.
        Later publishes move rows onto the existing live id.
        """
        adopted = False
        moved_count = 0
        deleted_count = 0
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
                    {"lock_key": swap_lock_key(self._collection)},
                )
                live_id = _collection_uuid(conn, self._collection)
                staging_id = _collection_uuid(conn, staging_name)
                if staging_id is None:
                    raise RuntimeError(
                        f"Missing staging collection for swap staging={staging_name!r}"
                    )
                if live_id is None:
                    conn.execute(
                        _rename_collection_sql(),
                        {"live_name": self._collection, "staging_name": staging_name},
                    )
                    if include_bm25:
                        _write_bm25_from_staging(conn, self._collection, staging_name)
                    adopted = True
                else:
                    if replace_all:
                        predicate, params = _keep_saved_tests_predicate()
                        params["name"] = self._collection
                        deleted = conn.execute(_delete_embeddings_sql(predicate), params)
                    else:
                        predicate, params = _scope_predicate(
                            is_test=is_test, relative_path=relative_path
                        )
                        params["name"] = self._collection
                        deleted = conn.execute(_delete_embeddings_sql(predicate), params)
                    moved = conn.execute(
                        text(
                            """
                            UPDATE langchain_pg_embedding
                            SET collection_id = :live_id
                            WHERE collection_id = :staging_id
                            """
                        ),
                        {"live_id": live_id, "staging_id": staging_id},
                    )
                    if include_bm25:
                        _write_bm25_from_staging(conn, self._collection, staging_name)
                    conn.execute(_delete_collection_sql(), {"name": staging_name})
                    moved_count = int(moved.rowcount or 0)
                    deleted_count = int(deleted.rowcount or 0)
            if include_bm25:
                self._invalidate_bm25_cache()
            if adopted:
                logger.info(
                    "Adopted staging collection %s as live %s",
                    staging_name,
                    self._collection,
                )
            else:
                logger.info(
                    "Swapped %s embeddings onto %s (removed %s live rows)",
                    moved_count,
                    self._collection,
                    deleted_count,
                )
            return True
        except Exception as exc:
            logger.error("Error publishing staging collection %s: %s", staging_name, exc)
            return False

    def _ensure_bm25_table(self) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS bm25_chunks (
                        id bigserial PRIMARY KEY,
                        collection_name text NOT NULL,
                        page_content text NOT NULL,
                        relative_path text NOT NULL DEFAULT '',
                        metadata jsonb NOT NULL DEFAULT '{}'
                    )
                    """
                )
            )

    def _bm25_corpus_fingerprint(self) -> tuple[int, int]:
        """(row count, max id) for the live BM25 table — changes on external ingest."""
        statement = text(
            """
            SELECT COUNT(*) AS n, COALESCE(MAX(id), 0) AS max_id
            FROM bm25_chunks
            WHERE collection_name = :name
            """
        )
        with self._engine.connect() as conn:
            row = conn.execute(statement, {"name": self._collection}).one()
        return int(row.n), int(row.max_id)

    def _invalidate_bm25_cache(self) -> None:
        with self._bm25_lock:
            self._bm25_retriever = None
            self._bm25_cache_key = None

    def _get_bm25_retriever(self) -> BM25Retriever | None:
        fingerprint = self._bm25_corpus_fingerprint()
        if self._bm25_retriever is not None and fingerprint == self._bm25_cache_key:
            return self._bm25_retriever
        with self._bm25_lock:
            fingerprint = self._bm25_corpus_fingerprint()
            if self._bm25_retriever is not None and fingerprint == self._bm25_cache_key:
                return self._bm25_retriever
            self._bm25_retriever = None
            documents = self._load_bm25_documents()
            if not documents:
                self._bm25_cache_key = fingerprint
                return None
            logger.info(
                "Building BM25 retriever from %s chunks (cached for this process).",
                len(documents),
            )
            self._bm25_retriever = BM25Retriever.from_documents(
                documents,
                preprocess_func=get_bm25_preprocess_func(),
            )
            self._bm25_cache_key = fingerprint
            return self._bm25_retriever

    def _load_bm25_documents(self) -> list[Document]:
        statement = text(
            """
            SELECT page_content, relative_path, metadata
            FROM bm25_chunks
            WHERE collection_name = :name
            ORDER BY id
            """
        )
        with self._engine.connect() as conn:
            rows = conn.execute(statement, {"name": self._collection}).mappings()
            return [_bm25_document(row) for row in rows]


def _bm25_retriever_view(retriever: BM25Retriever, k: int) -> BM25Retriever:
    """Shallow copy so concurrent searches can use different k values."""
    view = retriever.model_copy()
    view.k = k
    return view


def new_staging_collection_name(live_collection: str) -> str:
    return f"{live_collection}__staging-{uuid.uuid4()}"


def swap_lock_key(live_collection: str) -> str:
    return f"arts-swap:{live_collection}"


def _delete_collection_sql():
    return text("DELETE FROM langchain_pg_collection WHERE name = :name")


def _rename_collection_sql():
    return text(
        """
        UPDATE langchain_pg_collection
        SET name = :live_name
        WHERE name = :staging_name
        """
    )


def _keep_saved_tests_predicate() -> tuple[str, dict]:
    """--both replaces seed and source. Rows under tests/ stay in the live index."""
    normalized = "replace(e.cmetadata->>'relative_path', :backslash, '/')"
    return (
        f"NOT ({normalized} = 'tests' OR {normalized} LIKE 'tests/%')",
        {"backslash": "\\"},
    )


def _scope_predicate(
    *,
    is_test: bool | None = None,
    relative_path: str | None = None,
) -> tuple[str, dict]:
    """SQL predicate for embedding rows. Path compare ignores slash direction."""
    if relative_path is not None:
        return (
            "replace(e.cmetadata->>'relative_path', :backslash, '/') = :relative_path",
            {"relative_path": relative_path, "backslash": "\\"},
        )
    if is_test is True:
        return "e.cmetadata @> '{\"is_test\": true}'::jsonb", {}
    if is_test is False:
        return "NOT (e.cmetadata @> '{\"is_test\": true}'::jsonb)", {}
    return "TRUE", {}


def _delete_embeddings_sql(predicate: str = "TRUE"):
    return text(
        "DELETE FROM langchain_pg_embedding AS e "
        "USING langchain_pg_collection AS c "
        "WHERE e.collection_id = c.uuid AND c.name = :name AND "
        f"({predicate})"
    )


def _delete_bm25_sql():
    return text("DELETE FROM bm25_chunks WHERE collection_name = :name")


def _collection_uuid(conn, name: str):
    row = conn.execute(
        text("SELECT uuid FROM langchain_pg_collection WHERE name = :name"),
        {"name": name},
    ).one_or_none()
    return None if row is None else row.uuid


def _write_bm25(conn, collection_name: str, documents: list) -> None:
    conn.execute(_delete_bm25_sql(), {"name": collection_name})
    insert = text(
        """
        INSERT INTO bm25_chunks (
            collection_name, page_content, relative_path, metadata
        )
        VALUES (:name, :page_content, :relative_path, CAST(:metadata AS jsonb))
        """
    )
    for doc in documents:
        metadata = dict(doc.metadata or {})
        conn.execute(
            insert,
            {
                "name": collection_name,
                "page_content": doc.page_content or "",
                "relative_path": metadata.get("relative_path", "") or "",
                "metadata": json.dumps(metadata),
            },
        )


def _write_bm25_from_staging(conn, live_name: str, staging_name: str) -> None:
    conn.execute(_delete_bm25_sql(), {"name": live_name})
    conn.execute(
        text(
            """
            UPDATE bm25_chunks
            SET collection_name = :live_name
            WHERE collection_name = :staging_name
            """
        ),
        {"live_name": live_name, "staging_name": staging_name},
    )


def _sqlalchemy_url(url: str) -> str:
    if url.startswith("postgresql+psycopg://"):
        return url
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    return url


def _bm25_document(row) -> Document:
    metadata = dict(row["metadata"] or {})
    metadata["relative_path"] = row["relative_path"]
    return Document(page_content=row["page_content"], metadata=metadata)
