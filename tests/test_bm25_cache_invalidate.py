import threading
from unittest.mock import MagicMock

from langchain_core.documents import Document
from services.vector_db_service import VectorDBService


def _bare_vdb() -> VectorDBService:
    vdb = object.__new__(VectorDBService)
    vdb._collection = "codebase_index"
    vdb._engine = MagicMock()
    vdb._bm25_lock = threading.Lock()
    return vdb


def test_get_bm25_retriever_reuses_cache_when_fingerprint_unchanged(monkeypatch):
    vdb = _bare_vdb()
    existing = MagicMock(name="retriever")
    vdb._bm25_retriever = existing
    vdb._bm25_cache_key = (2, 50)
    vdb._bm25_corpus_fingerprint = MagicMock(return_value=(2, 50))
    vdb._load_bm25_documents = MagicMock()

    assert vdb._get_bm25_retriever() is existing
    vdb._load_bm25_documents.assert_not_called()


def test_get_bm25_retriever_rebuilds_after_external_change(monkeypatch):
    vdb = _bare_vdb()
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


def test_search_bm25_sets_k_on_a_copy():
    vdb = _bare_vdb()
    shared = MagicMock()
    shared.k = 3
    view = MagicMock()
    shared.model_copy.return_value = view
    vdb._get_bm25_retriever = MagicMock(return_value=shared)

    vdb.search_bm25("def helper", k=10)

    assert shared.k == 3
    assert view.k == 10
    view.invoke.assert_called_once_with("def helper")


def test_get_bm25_retriever_builds_once_when_cache_is_empty(monkeypatch):
    vdb = _bare_vdb()
    vdb._bm25_retriever = None
    vdb._bm25_cache_key = None
    vdb._bm25_corpus_fingerprint = MagicMock(return_value=(1, 1))
    vdb._load_bm25_documents = MagicMock(
        return_value=[Document(page_content="def foo(): pass", metadata={})]
    )
    calls = {"n": 0}

    def build(*_args, **_kwargs):
        calls["n"] += 1
        return MagicMock(name=f"built-{calls['n']}")

    monkeypatch.setattr("services.vector_db_service.BM25Retriever.from_documents", build)

    first = vdb._get_bm25_retriever()
    second = vdb._get_bm25_retriever()

    assert first is second
    assert calls["n"] == 1
    vdb._load_bm25_documents.assert_called_once()
