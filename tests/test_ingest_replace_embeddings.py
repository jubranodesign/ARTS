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


class _Vdb:
    def __init__(self):
        self.calls: list[tuple[str, object]] = []

    def delete_embeddings(self, *, is_test=None, relative_path=None):
        self.calls.append(("delete_embeddings", (is_test, relative_path)))
        return 0

    def delete_all_embeddings(self):
        self.calls.append(("delete_all_embeddings", None))
        return 0

    def save_documents(self, chunks):
        self.calls.append(("save_documents", len(chunks)))
        return True

    def replace_bm25_documents(self, documents):
        return True


def _write_sample(tmp_path):
    path = tmp_path / "example.py"
    path.write_text("def run():\n    return 1\n", encoding="utf-8")
    return path


def test_seed_ingest_deletes_test_rows_before_save(monkeypatch, tmp_path):
    sample = _write_sample(tmp_path)
    scanner = _Scanner()
    scanner.path = sample
    processor = _Processor()
    vdb = _Vdb()

    monkeypatch.setattr("ingest.CodeScanner", lambda **kwargs: scanner)
    monkeypatch.setattr("ingest.CodeProcessor", lambda **kwargs: processor)
    monkeypatch.setattr("ingest.print_chunks_summary", lambda chunks: None)

    assert run_ingestion(vdb, provider="groq", is_test=True, repo_path=str(tmp_path))
    assert vdb.calls[0] == ("delete_embeddings", (True, None))
    assert vdb.calls[1][0] == "save_documents"


def test_both_ingest_clears_collection_first(monkeypatch, tmp_path):
    sample = _write_sample(tmp_path)
    scanner = _Scanner()
    scanner.path = sample
    processor = _Processor()
    vdb = _Vdb()

    monkeypatch.setattr("ingest.CodeScanner", lambda **kwargs: scanner)
    monkeypatch.setattr("ingest.CodeProcessor", lambda **kwargs: processor)
    monkeypatch.setattr("ingest.print_chunks_summary", lambda chunks: None)
    monkeypatch.setattr("ingest.prepare_bm25_documents", lambda chunks: [])

    assert run_both_ingestion(vdb, repo_root=str(tmp_path), provider="groq")
    assert vdb.calls[0] == ("delete_all_embeddings", None)


def test_passed_test_file_deletes_by_path(monkeypatch, tmp_path):
    test_file = tmp_path / "tests" / "test_x.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_x():\n    assert True\n", encoding="utf-8")

    vdb = _Vdb()
    proc = _Processor()

    monkeypatch.setattr("utils.repo_files.resolve_repo_file", lambda _repo, rel: str(test_file))
    monkeypatch.setattr("ingest.CodeProcessor", lambda **kwargs: proc)

    ok = ingest_passed_test_file(
        vdb, str(tmp_path), "tests/test_x.py", provider="groq", processor=proc
    )
    assert ok
    assert ("delete_embeddings", (None, "tests/test_x.py")) in vdb.calls
    assert any(call[0] == "save_documents" for call in vdb.calls)