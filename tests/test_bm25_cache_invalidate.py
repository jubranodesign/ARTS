from unittest.mock import MagicMock

from langchain_core.documents import Document
from services.vector_db_service import VectorDBService


def test_ensure_bm25_cache_fresh_clears_retriever_when_fingerprint_changes():
    vdb = object.__new__(VectorDBService)
    vdb._collection = "codebase_index"
    vdb._bm25_retriever = MagicMock(name="retriever")
    vdb._bm25_cache_key = (10, 100)
    vdb._bm25_corpus_fingerprint = MagicMock(return_value=(12, 120))

    vdb._ensure_bm25_cache_fresh()

    assert vdb._bm25_retriever is None
    assert vdb._bm25_cache_key is None


def test_get_bm25_retriever_reuses_cache_when_fingerprint_unchanged(monkeypatch):
    vdb = object.__new__(VectorDBService)
    vdb._collection = "codebase_index"
    vdb._engine = MagicMock()
    existing = MagicMock(name="retriever")
    vdb._bm25_retriever = existing
    vdb._bm25_cache_key = (2, 50)
    vdb._bm25_corpus_fingerprint = MagicMock(return_value=(2, 50))
    vdb._load_bm25_documents = MagicMock()

    assert vdb._get_bm25_retriever() is existing
    vdb._load_bm25_documents.assert_not_called()


def test_get_bm25_retriever_rebuilds_after_external_change(monkeypatch):
    vdb = object.__new__(VectorDBService)
    vdb._collection = "codebase_index"
    vdb._engine = MagicMock()
    vdb._bm25_retriever = MagicMock(name="stale")
    vdb._bm25_cache_key = (2, 50)
    vdb._bm25_corpus_fingerprint = MagicMock(return_value=(3, 60))
    docs = [Document(page_content="def foo(): pass", metadata={"relative_path": "a.py"})]
    vdb._load_bm25_documents = MagicMock(return_value=docs)

    built = MagicMock(name="fresh")
    monkeypatch.setattr(
        "services.vector_db_service.BM25Retriever.from_documents",
        lambda *args, **kwargs: built,
    )

    assert vdb._get_bm25_retriever() is built
    assert vdb._bm25_cache_key == (3, 60)
    vdb._load_bm25_documents.assert_called_once()