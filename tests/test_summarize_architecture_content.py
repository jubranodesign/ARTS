from types import SimpleNamespace

from langchain_core.messages import AIMessage, ToolMessage

from agents.researcher_agent.summarize_architecture import summarize_architecture

_GOLDEN_CHUNK = (
    "--- RESULT 1 | FILE: seed.py | TYPE: unit_test | IS_TEST: True | STATUS: passed ---\n"
    "import pytest\n"
)


class _Llm:
    def invoke(self, messages):
        return SimpleNamespace(
            content=[
                {"type": "reasoning", "reasoning": "plan"},
                {
                    "type": "text",
                    "text": "Use pytest fixtures.\nCONFIDENCE_SCORE: 0.8",
                },
            ]
        )


def test_architecture_summary_reads_gemini_list_content(monkeypatch):
    monkeypatch.setattr(
        "agents.researcher_agent.summarize_architecture.setup_node_llm",
        lambda config, node_id=None: _Llm(),
    )
    state = {
        "user_input": "Write unit tests for scraper_api.py",
        "messages": [
            ToolMessage(
                content=_GOLDEN_CHUNK,
                tool_call_id="1",
                name="search_golden_tests_semantic",
            ),
            AIMessage(content="### RESEARCH_DATA_DUMP ###\nFILE_PATH: scraper_api.py"),
        ],
    }

    result = summarize_architecture(state, {"configurable": {}})

    assert result["golden_test_summary"] == "Use pytest fixtures."
    assert result["architecture_summary"].startswith("### RESEARCH_DATA_DUMP ###")
