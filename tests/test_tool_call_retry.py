from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from shared.tool_call_retry import invoke_with_tool_retry


class _FakeLlm:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _tools(*names):
    return [SimpleNamespace(name=name) for name in names]


def test_valid_tool_call_is_returned_without_retry():
    llm = _FakeLlm(
        [AIMessage(content="", tool_calls=[{"name": "write_local_file", "args": {}, "id": "1"}])]
    )
    response = invoke_with_tool_retry(
        llm,
        [HumanMessage(content="write")],
        _tools("read_local_file", "write_local_file"),
    )
    assert response.tool_calls[0]["name"] == "write_local_file"
    assert len(llm.calls) == 1


def test_provider_error_for_unbound_tool_retries_once():
    err = Exception(
        "Tool call validation failed: attempted to call tool 'exec' "
        "which was not in request.tools"
    )
    ok = AIMessage(
        content="",
        tool_calls=[{"name": "patch_test_code", "args": {}, "id": "2"}],
    )
    llm = _FakeLlm([err, ok])
    response = invoke_with_tool_retry(
        llm,
        [HumanMessage(content="fix")],
        _tools("read_local_file", "patch_test_code"),
    )
    assert response.tool_calls[0]["name"] == "patch_test_code"
    assert len(llm.calls) == 2
    assert "exec" in llm.calls[1][-1].content
    assert "patch_test_code" in llm.calls[1][-1].content


def test_unbound_tool_in_response_retries_once():
    bad = AIMessage(
        content="",
        tool_calls=[{"name": "list_files", "args": {}, "id": "3"}],
    )
    ok = AIMessage(
        content="",
        tool_calls=[{"name": "read_local_file", "args": {}, "id": "4"}],
    )
    llm = _FakeLlm([bad, ok])
    response = invoke_with_tool_retry(
        llm,
        [HumanMessage(content="read")],
        _tools("read_local_file"),
    )
    assert response.tool_calls[0]["name"] == "read_local_file"
    assert len(llm.calls) == 2


def test_second_unbound_tool_raises():
    bad = AIMessage(
        content="",
        tool_calls=[{"name": "exec", "args": {}, "id": "5"}],
    )
    llm = _FakeLlm([bad, bad])
    with pytest.raises(RuntimeError, match="exec"):
        invoke_with_tool_retry(
            llm,
            [HumanMessage(content="run")],
            _tools("write_local_file"),
        )


def test_unrelated_error_is_not_retried():
    llm = _FakeLlm([RuntimeError("database down")])
    with pytest.raises(RuntimeError, match="database down"):
        invoke_with_tool_retry(llm, [HumanMessage(content="x")], _tools("read_local_file"))
    assert len(llm.calls) == 1
