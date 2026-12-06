from ingest import run_ingestion


def _write_sample(tmp_path):
    path = tmp_path / "seed_example.py"
    path.write_text("def test_example():\n    assert True\n", encoding="utf-8")
    return path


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
    def delete_embeddings(self, *, is_test=None, relative_path=None):
        return 0

    def save_documents(self, chunks):
        return True

    def replace_bm25_documents(self, documents):
        return True


def _run(monkeypatch, tmp_path, *, is_test: bool):
    sample = _write_sample(tmp_path)
    scanner = _Scanner()
    scanner.path = sample
    processor = _Processor()

    monkeypatch.setattr("ingest.CodeScanner", lambda **kwargs: scanner)
    monkeypatch.setattr("ingest.CodeProcessor", lambda **kwargs: processor)
    monkeypatch.setattr("ingest.print_chunks_summary", lambda chunks: None)
    monkeypatch.setattr("ingest.prepare_bm25_documents", lambda chunks: [])

    assert run_ingestion(_Vdb(), provider="groq", is_test=is_test, repo_path=str(tmp_path))
    return processor.documents[0].metadata


def test_seed_ingest_marks_examples_passed(monkeypatch, tmp_path):
    metadata = _run(monkeypatch, tmp_path, is_test=True)
    assert metadata["is_test"] is True
    assert metadata["test_status"] == "passed"


def test_source_ingest_does_not_mark_passed(monkeypatch, tmp_path):
    metadata = _run(monkeypatch, tmp_path, is_test=False)
    assert metadata["is_test"] is False
    assert "test_status" not in metadata
