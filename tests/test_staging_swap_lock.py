import threading
from unittest.mock import MagicMock

from services.vector_db_service import (
    VectorDBService,
    new_staging_collection_name,
    swap_lock_key,
)


def test_staging_names_are_unique_per_publish():
    first = new_staging_collection_name("codebase_index")
    second = new_staging_collection_name("codebase_index")
    assert first != second
    assert first.startswith("codebase_index__staging-")
    assert second.startswith("codebase_index__staging-")


def test_swap_lock_is_scoped_to_the_live_collection():
    assert swap_lock_key("codebase_index") == "arts-swap:codebase_index"


class _Row:
    def __init__(self, uuid):
        self.uuid = uuid

    def one_or_none(self):
        return self


class _Result:
    rowcount = 1

    def one_or_none(self):
        return None


class _Conn:
    def __init__(self, *, missing_live: bool = False, missing_staging: bool = False):
        self.sql: list[str] = []
        self.params: list[dict | None] = []
        self._missing_live = missing_live
        self._missing_staging = missing_staging

    def execute(self, statement, params=None):
        sql = str(statement)
        self.sql.append(sql)
        self.params.append(params)
        if "SELECT uuid" in sql:
            name = params["name"]
            if self._missing_live and name == "codebase_index":
                return _Result()
            if self._missing_staging and name != "codebase_index":
                return _Result()
            return _Row(name)
        return _Result()


class _Begin:
    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self._conn

    def __exit__(self, *args):
        return False


def test_swap_takes_advisory_lock_then_drops_staging_collection():
    vdb = object.__new__(VectorDBService)
    vdb._collection = "codebase_index"
    vdb._bm25_retriever = MagicMock()
    vdb._bm25_cache_key = (1, 1)
    vdb._bm25_lock = threading.Lock()
    conn = _Conn()
    vdb._engine = MagicMock()
    vdb._engine.begin.return_value = _Begin(conn)

    assert vdb._swap_in(
        "codebase_index__staging-abc",
        replace_all=True,
        include_bm25=True,
    )
    assert "pg_advisory_xact_lock" in conn.sql[0]
    delete_sql = next(sql for sql in conn.sql if sql.startswith("DELETE FROM langchain_pg_embedding"))
    assert "tests/%" in delete_sql
    assert "DELETE FROM langchain_pg_collection" in conn.sql[-1]
    assert vdb._bm25_retriever is None


def _swap_service():
    vdb = object.__new__(VectorDBService)
    vdb._collection = "codebase_index"
    vdb._bm25_retriever = MagicMock()
    vdb._bm25_cache_key = (1, 1)
    vdb._bm25_lock = threading.Lock()
    vdb._engine = MagicMock()
    return vdb


def test_first_publish_renames_staging_when_live_collection_is_missing():
    vdb = _swap_service()
    conn = _Conn(missing_live=True)
    vdb._engine.begin.return_value = _Begin(conn)

    assert vdb._swap_in(
        "codebase_index__staging-abc",
        replace_all=True,
        include_bm25=True,
    )
    rename = next(
        params
        for sql, params in zip(conn.sql, conn.params)
        if "UPDATE langchain_pg_collection" in sql
    )
    assert rename == {
        "live_name": "codebase_index",
        "staging_name": "codebase_index__staging-abc",
    }
    assert not any(sql.startswith("DELETE FROM langchain_pg_embedding") for sql in conn.sql)
    assert not any("DELETE FROM langchain_pg_collection" in sql for sql in conn.sql)
    assert any("UPDATE bm25_chunks" in sql for sql in conn.sql)
    assert vdb._bm25_retriever is None


def test_swap_fails_when_staging_collection_is_missing():
    vdb = _swap_service()
    conn = _Conn(missing_staging=True)
    vdb._engine.begin.return_value = _Begin(conn)

    assert not vdb._swap_in("codebase_index__staging-abc", replace_all=True)
    assert not any("UPDATE langchain_pg_collection" in sql for sql in conn.sql)
