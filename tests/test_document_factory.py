from services.document_factory import DocumentFactory


def test_create_document_stores_forward_slash_relative_path(tmp_path):
    root = tmp_path
    package = root / "pkg"
    package.mkdir()
    source = package / "target.py"
    source.write_text("# enough content here\n" * 2, encoding="utf-8")

    doc = DocumentFactory.create_document(source, root)

    assert doc is not None
    assert doc.metadata["relative_path"] == "pkg/target.py"