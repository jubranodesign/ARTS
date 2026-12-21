from langchain_core.messages import ToolMessage

from utils.messages import (
    filter_only_successful_tests,
    get_all_processed_tool_data,
    get_clean_text,
)

_GOLDEN_CHUNK = (
    "--- RESULT 1 | FILE: seed.py | TYPE: unit_test | IS_TEST: True | STATUS: passed ---\n"
    "import pytest\n"
)


def test_tool_data_from_string_content():
    msgs = [
        ToolMessage(
            content=_GOLDEN_CHUNK,
            tool_call_id="1",
            name="search_golden_tests_semantic",
        )
    ]
    out = get_all_processed_tool_data(msgs, filter_func=filter_only_successful_tests)
    assert "IS_TEST: True" in out
    assert "import pytest" in out


def test_tool_data_from_list_content_like_mcp():
    msgs = [
        ToolMessage(
            content=[{"type": "text", "text": _GOLDEN_CHUNK}],
            tool_call_id="2",
            name="search_golden_tests_semantic",
        )
    ]
    out = get_all_processed_tool_data(msgs, filter_func=filter_only_successful_tests)
    assert "IS_TEST: True" in out
    assert "import pytest" in out


def test_clean_text_from_gemini_blocks():
    content = [
        {"type": "reasoning", "reasoning": "thinking"},
        {"type": "text", "text": "first"},
        "second",
    ]
    assert get_clean_text(content) == "first second"
    assert get_clean_text("plain") == "plain"


def test_tool_data_from_serialized_tool_dict():
    msgs = [
        {
            "type": "tool",
            "content": _GOLDEN_CHUNK,
            "name": "search_golden_tests_semantic",
            "tool_call_id": "3",
        }
    ]
    out = get_all_processed_tool_data(msgs, filter_func=filter_only_successful_tests)
    assert "import pytest" in out