from types import SimpleNamespace

from langchain_core.documents import Document

from services.code_processor import CodeProcessor


class _Llm:
    def __init__(self, content):
        self.content = content

    def invoke(self, prompt):
        return SimpleNamespace(content=self.content)


def _processor(content):
    processor = CodeProcessor.__new__(CodeProcessor)
    processor.summary_prompt = "{code_content}"
    processor.splitter = SimpleNamespace(split_documents=lambda docs: list(docs))
    processor.llm = _Llm(content)
    return processor


def _doc():
    return Document(
        page_content="def add(a, b):\n    return a + b\n",
        metadata={"file_name": "math_utils.py"},
    )


def test_enrichment_reads_gemini_list_content():
    processor = _processor(
        [
            {"type": "reasoning", "reasoning": "plan"},
            {"type": "text", "text": "  Adds two numbers.  "},
        ]
    )
    out = processor.process([_doc()])
    assert out[0].page_content == "Adds two numbers."
    assert "def add" in out[0].metadata["source_code"]


def test_enrichment_keeps_raw_code_when_summary_is_empty():
    processor = _processor([{"type": "reasoning", "reasoning": "plan"}])
    out = processor.process([_doc()])
    assert out[0].page_content.startswith("def add")
    assert "def add" in out[0].metadata["source_code"]
