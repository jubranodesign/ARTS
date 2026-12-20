import os

import pytest
from fastapi.testclient import TestClient

from services.rag_api import create_app


class _Doc:
    def __init__(self, page_content, metadata):
        self.page_content = page_content
        self.metadata = metadata


class FakeVDB:
    def __init__(self):
        self.embedding_count = 2
        self.bm25_ready = True
        self.bm25_results = []
        self.semantic_results = []
        self.last_bm25 = None
        self.last_semantic = None

    def count(self):
        return self.embedding_count

    def has_bm25_index(self):
        return self.bm25_ready

    def search_bm25(self, query, k=3):
        self.last_bm25 = (query, k)
        return list(self.bm25_results)

    def similarity_search(self, query, k=5, filter_dict=None):
        self.last_semantic = (query, k, filter_dict)
        return list(self.semantic_results)

    def search_code(self, query, k=5, filter_dict=None):
        if self.embedding_count == 0:
            return "🔍 Database is currently empty."
        docs = self.similarity_search(query, k=k, filter_dict=filter_dict)
        formatted_results = []
        for i, doc in enumerate(docs):
            metadata = doc.metadata or {}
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
        return "\n\n".join(formatted_results)

    async def acount(self):
        return self.count()

    async def ahas_bm25_index(self):
        return self.has_bm25_index()

    async def asearch_bm25(self, query, k=3):
        return self.search_bm25(query, k=k)

    async def asearch_code(self, query, k=5, filter_dict=None):
        return self.search_code(query, k=k, filter_dict=filter_dict)

    async def asimilarity_search(self, query, k=5, filter_dict=None):
        return self.similarity_search(query, k=k, filter_dict=filter_dict)


@pytest.fixture
def vdb():
    return FakeVDB()


@pytest.fixture
def client(vdb):
    with TestClient(create_app(vdb)) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "embeddings": 2, "bm25": True}


def test_service_token_required_when_set(client, monkeypatch):
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.setenv("REPO_PATH", os.getcwd())
    open_response = client.post("/search/bm25", json={"query": "create_db"})
    assert open_response.status_code == 401
    authed = client.post(
        "/search/bm25",
        json={"query": "create_db"},
        headers={"Authorization": "Bearer local-secret"},
    )
    assert authed.status_code == 200
    health = client.get("/health")
    assert health.status_code == 200


def test_search_bm25_skips_target_file(client, vdb):
    vdb.bm25_results = [
        _Doc("def target():\n    pass", {"relative_path": "pkg\\target.py"}),
        _Doc("def helper():\n    return 1", {"relative_path": "pkg/helper.py", "file_type": "code"}),
    ]
    response = client.post(
        "/search/bm25",
        json={"query": "def helper", "target_file": "pkg/target.py"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "def_helper"
    assert vdb.last_bm25 == ("def_helper", 3)
    assert body["hits"][0]["relative_path"] == "pkg/helper.py"
    assert "def helper()" in body["text"]


def test_search_bm25_prefixes_bare_symbol(client, vdb):
    vdb.bm25_results = [
        _Doc("def create_db_and_tables():\n    pass", {"relative_path": "common/db.py"}),
    ]
    response = client.post(
        "/search/bm25",
        json={"query": "create_db_and_tables", "target_file": "scraper_service/scraper.py"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "def_create_db_and_tables"
    assert vdb.last_bm25 == ("def_create_db_and_tables", 3)
    assert body["hits"][0]["relative_path"] == "common/db.py"


def test_search_bm25_keeps_class_prefix(client, vdb):
    vdb.bm25_results = [
        _Doc("class UserRepository:\n    pass", {"relative_path": "common/repo.py"}),
    ]
    response = client.post("/search/bm25", json={"query": "class UserRepository"})
    assert response.status_code == 200
    assert response.json()["query"] == "class_userrepository"
    assert vdb.last_bm25 == ("class_userrepository", 3)


def test_search_bm25_empty_index(client, vdb):
    vdb.bm25_ready = False
    response = client.post("/search/bm25", json={"query": "create_db"})
    assert response.status_code == 200
    assert "BM25 index is empty" in response.json()["text"]
    assert response.json()["hits"] == []


def test_search_semantic_tests(client, vdb):
    vdb.semantic_results = [
        _Doc(
            "mocks a db session",
            {
                "relative_path": "seed_db_context_manager.py",
                "source_code": "def test_session():\n    pass",
                "is_test": True,
                "file_type": "test",
                "test_status": "passed",
            },
        )
    ]
    response = client.post(
        "/search/golden-tests",
        json={
            "query": "mock get_session context manager",
            "is_test": False,
            "k": 4,
            "kind": "source",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "golden_tests"
    assert vdb.last_semantic == (
        "mock get_session context manager",
        5,
        {"is_test": True},
    )
    assert body["hits"][0]["source_code"].startswith("def test_session")
    assert "DESCRIPTION: mocks a db session" in body["text"]
    assert "IS_TEST: True" in body["text"]


def test_search_semantic_source_empty_store(client, vdb):
    vdb.embedding_count = 0
    response = client.post(
        "/search/source",
        json={"query": "save a study"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "source"
    assert body["hits"] == []
    assert "empty" in body["text"]
    assert vdb.last_semantic is None


def _clear_github_snapshot(monkeypatch) -> None:
    for name in ("GITHUB_OWNER", "GITHUB_REPO", "GITHUB_SHA", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def test_ingest_ok(client, monkeypatch):
    _clear_github_snapshot(monkeypatch)
    calls = {}

    def fake_run(vdb, mode, repo_root=None, provider=None):
        calls["mode"] = mode
        calls["repo_root"] = repo_root
        return True

    monkeypatch.setattr("services.rag_api.run_ingestion_mode", fake_run)
    monkeypatch.setenv("REPO_PATH", os.getcwd())
    response = client.post("/ingest", json={"mode": "both"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["mode"] == "both"
    assert calls["mode"] == "both"
    assert calls["repo_root"] == os.path.abspath(os.getcwd())


def test_ingest_failure_is_http_500(client, monkeypatch):
    _clear_github_snapshot(monkeypatch)
    monkeypatch.setattr("services.rag_api.run_ingestion_mode", lambda *args, **kwargs: False)
    monkeypatch.setenv("REPO_PATH", os.getcwd())
    response = client.post("/ingest", json={"mode": "seed"})
    assert response.status_code == 500


def test_ingest_missing_repo_is_http_400(client, monkeypatch):
    _clear_github_snapshot(monkeypatch)
    monkeypatch.delenv("REPO_PATH", raising=False)
    response = client.post("/ingest", json={"mode": "seed"})
    assert response.status_code == 400


def test_ingest_rejects_client_repo_path(client, monkeypatch):
    _clear_github_snapshot(monkeypatch)
    monkeypatch.setenv("REPO_PATH", os.getcwd())
    response = client.post(
        "/ingest",
        json={"mode": "both", "repo_path": r"C:\tmp\other_repo"},
    )
    assert response.status_code == 400
    assert "Do not send repo_path" in response.json()["detail"]
    assert os.environ["REPO_PATH"] == os.getcwd()


def test_ingest_test_file_mount_mode_does_not_call_files(client, monkeypatch, tmp_path):
    _clear_github_snapshot(monkeypatch)
    monkeypatch.setenv("REPO_PATH", str(tmp_path))
    test_file = tmp_path / "tests" / "test_generated.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    def fail_read(*_args, **_kwargs):
        raise AssertionError("Files should not be called in mount mode")

    ingested = {}

    def fake_ingest(vdb, repo_root, file_path):
        ingested["repo_root"] = repo_root
        ingested["file_path"] = file_path
        return True

    monkeypatch.setattr("shared.rag_repo.post_files_sync", fail_read)
    monkeypatch.setattr("services.rag_api.ingest_passed_test_file", fake_ingest)
    response = client.post("/ingest/test-file", json={"file_path": "tests/test_generated.py"})
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert ingested["file_path"] == "tests/test_generated.py"
    assert ingested["repo_root"] == os.path.abspath(str(tmp_path))


def test_ingest_test_file_snapshot_pulls_from_files(client, monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_OWNER", "acme")
    monkeypatch.setenv("GITHUB_REPO", "demo")
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("REPO_PATH", str(tmp_path))
    reads: list[str] = []

    def fake_read(path, payload):
        reads.append(payload["file_path"])
        return {"text": "", "content": "def test_ok():\n    assert True\n"}

    ingested = {}

    def fake_ingest(vdb, repo_root, file_path):
        ingested["content"] = (tmp_path / "tests" / "test_generated.py").read_text(
            encoding="utf-8"
        )
        ingested["repo_root"] = repo_root
        ingested["file_path"] = file_path
        return True

    monkeypatch.setattr("shared.rag_repo.post_files_sync", fake_read)
    monkeypatch.setattr("services.rag_api.ingest_passed_test_file", fake_ingest)
    response = client.post("/ingest/test-file", json={"file_path": "tests/test_generated.py"})
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert reads == ["tests/test_generated.py"]
    assert ingested["content"] == "def test_ok():\n    assert True\n"
    assert ingested["file_path"] == "tests/test_generated.py"


def test_ingest_test_file_snapshot_fails_when_files_read_fails(client, monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_OWNER", "acme")
    monkeypatch.setenv("GITHUB_REPO", "demo")
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("REPO_PATH", str(tmp_path))
    monkeypatch.setattr(
        "shared.rag_repo.post_files_sync",
        lambda *_args, **_kwargs: "Error calling Files /read: HTTP 403",
    )
    response = client.post("/ingest/test-file", json={"file_path": "tests/test_generated.py"})
    assert response.status_code == 500
    assert "HTTP 403" in response.json()["detail"]
