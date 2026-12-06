from services.vector_db_service import _scope_predicate
from ingest import ingest_passed_test_file, run_both_ingestion, run_ingestion


class _Scanner:
    def __init__(self, allowed_extensions=None):
        self.path = None

    def scan(self, repo_path):
        return [self.path], self.path.parent


class _Processor:
    def __init__(self, provider=None, summary_prompt=None):
        self.documents = None

    def process(self, documents):
        self.documents = documents
        return documents


class _Staging:
    def __init__(self, *, save_ok: bool = True):
        self.calls: list[tuple[str, object]] = []
        self._save_ok = save_ok

    def save_documents(self, chunks):
        self.calls.append(("save_documents", len(chunks)))
        return self._save_ok

    def replace_bm25_documents(self, documents):
        self.calls.append(("replace_bm25_documents", len(documents)))
        return True


class _Vdb:
    def __init__(self):
        self.calls: list[tuple[str, object]] = []
        self.staging = _Staging()

    def publish_scope(self, chunks, *, is_test=None, relative_path=None, bm25_documents=None):
        self.calls.append(
            (
                "publish_scope",
                is_test,
                relative_path,
                bm25_documents is not None,
                len(chunks),
            )
        )
        return True

    def open_staging(self):
        self.calls.append(("open_staging", None))
        return self.staging

    def publish_staging(self, staging):
        self.calls.append(("publish_staging", staging is self.staging))
        return True

    def discard_staging(self, staging):
        self.calls.append(("discard_staging", staging is self.staging))


def _write_sample(tmp_path):
    path = tmp_path / "example.py"
    path.write_text("def run():\n    return 1\n", encoding="utf-8")
    return path


def _patch_scan(monkeypatch, tmp_path):
    sample = _write_sample(tmp_path)
    scanner = _Scanner()
    scanner.path = sample
    monkeypatch.setattr("ingest.CodeScanner", lambda **kwargs: scanner)
    monkeypatch.setattr("ingest.CodeProcessor", lambda **kwargs: _Processor())
    monkeypatch.setattr("ingest.print_chunks_summary", lambda chunks: None)
    monkeypatch.setattr("ingest.prepare_bm25_documents", lambda chunks: [{"text": "chunk"}])


def test_seed_ingest_publishes_test_scope(monkeypatch, tmp_path):
    _patch_scan(monkeypatch, tmp_path)
    vdb = _Vdb()

    assert run_ingestion(vdb, provider="groq", is_test=True, repo_path=str(tmp_path))
    assert vdb.calls == [("publish_scope", True, None, False, 1)]


def test_source_ingest_publishes_bm25_with_scope(monkeypatch, tmp_path):
    _patch_scan(monkeypatch, tmp_path)
    vdb = _Vdb()

    assert run_ingestion(vdb, provider="groq", is_test=False, repo_path=str(tmp_path))
    assert vdb.calls == [("publish_scope", False, None, True, 1)]


def test_both_ingest_publishes_staging_once(monkeypatch, tmp_path):
    _patch_scan(monkeypatch, tmp_path)
    vdb = _Vdb()

    assert run_both_ingestion(vdb, repo_root=str(tmp_path), provider="groq")
    assert ("open_staging", None) in vdb.calls
    assert ("publish_staging", True) in vdb.calls
    assert not any(call[0] == "discard_staging" for call in vdb.calls)
    assert [name for name, _payload in vdb.staging.calls].count("save_documents") == 2
    assert ("replace_bm25_documents", 1) in vdb.staging.calls


def test_both_ingest_discards_staging_when_seed_fails(monkeypatch, tmp_path):
    _patch_scan(monkeypatch, tmp_path)
    vdb = _Vdb()
    vdb.staging = _Staging(save_ok=False)

    assert not run_both_ingestion(vdb, repo_root=str(tmp_path), provider="groq")
    assert not any(call[0] == "publish_staging" for call in vdb.calls)
    assert ("discard_staging", True) in vdb.calls
    assert vdb.staging.calls == [("save_documents", 1)]


def test_passed_test_file_publishes_by_path(monkeypatch, tmp_path):
    test_file = tmp_path / "tests" / "test_x.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_x():\n    assert True\n", encoding="utf-8")

    vdb = _Vdb()
    proc = _Processor()
    monkeypatch.setattr("utils.repo_files.resolve_repo_file", lambda _repo, rel: str(test_file))
    monkeypatch.setattr("ingest.CodeProcessor", lambda **kwargs: proc)

    assert ingest_passed_test_file(
        vdb, str(tmp_path), "tests/test_x.py", provider="groq", processor=proc
    )
    assert ("publish_scope", None, "tests/test_x.py", False, 1) in vdb.calls


def test_scope_predicate_normalizes_slashes():
    sql, params = _scope_predicate(relative_path="pkg/target.py")
    assert ":relative_path" in sql
    assert params["relative_path"] == "pkg/target.py"
    assert params["backslash"] == "\\"
