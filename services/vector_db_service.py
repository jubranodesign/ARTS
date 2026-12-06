import asyncio
import json
import logging
import os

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

    def delete_all_embeddings(self) -> int:
        """Drop every embedding row for this collection (keeps the collection record)."""
        statement = text(
            """
            DELETE FROM langchain_pg_embedding AS e
            USING langchain_pg_collection AS c
            WHERE e.collection_id = c.uuid AND c.name = :name
            """
        )
        with self._engine.begin() as conn:
            result = conn.execute(statement, {"name": self._collection})
            return int(result.rowcount or 0)

    def delete_embeddings(
        self,
        *,
        is_test: bool | None = None,
        relative_path: str | None = None,
    ) -> int:
        """Remove rows before replace ingest. Scope by test flag and/or file path."""
        conditions = ["e.collection_id = c.uuid", "c.name = :name"]
        params: dict = {"name": self._collection}

        if relative_path is not None:
            conditions.append("e.cmetadata->>'relative_path' = :relative_path")
            params["relative_path"] = relative_path
        elif is_test is True:
            conditions.append("e.cmetadata @> '{\"is_test\": true}'::jsonb")
        elif is_test is False:
            conditions.append("NOT (e.cmetadata @> '{\"is_test\": true}'::jsonb)")

        statement = text(
            "DELETE FROM langchain_pg_embedding AS e "
            "USING langchain_pg_collection AS c "
            f"WHERE {' AND '.join(conditions)}"
        )
        with self._engine.begin() as conn:
            result = conn.execute(statement, params)
            return int(result.rowcount or 0)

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
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    text("DELETE FROM bm25_chunks WHERE collection_name = :name"),
                    {"name": self._collection},
                )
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
                    relative_path = metadata.get("relative_path", "") or ""
                    conn.execute(
                        insert,
                        {
                            "name": self._collection,
                            "page_content": doc.page_content or "",
                            "relative_path": relative_path,
                            "metadata": json.dumps(metadata),
                        },
                    )
            self._bm25_retriever = None
            logger.info("BM25 corpus replaced with %s chunks.", len(documents))
            return True
        except Exception as exc:
            logger.error("Error saving BM25 corpus: %s", exc)
            return False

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
        retriever.k = k
        return list(retriever.invoke(query))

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
        self._bm25_retriever = None
        logger.info("Database cleared.")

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

    def _get_bm25_retriever(self) -> BM25Retriever | None:
        if self._bm25_retriever is not None:
            return self._bm25_retriever
        documents = self._load_bm25_documents()
        if not documents:
            return None
        logger.info("Building BM25 retriever from %s chunks (cached for this process).", len(documents))
        self._bm25_retriever = BM25Retriever.from_documents(
            documents,
            preprocess_func=get_bm25_preprocess_func(),
        )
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
