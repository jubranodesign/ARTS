from types import SimpleNamespace

import pytest

from agents.writer_agent.writer_logic import select_writer_tools


def _tools():
    return [
        SimpleNamespace(name="read_local_file"),
        SimpleNamespace(name="write_local_file"),
        SimpleNamespace(name="patch_test_code"),
    ]


def test_generate_binds_read_and_write_only():
    selected = select_writer_tools("pending", _tools())
    assert [tool.name for tool in selected] == ["read_local_file", "write_local_file"]


def test_missing_status_is_generate():
    selected = select_writer_tools(None, _tools())
    assert [tool.name for tool in selected] == ["read_local_file", "write_local_file"]


def test_repair_binds_read_and_patch_only():
    selected = select_writer_tools("failed", _tools())
    assert [tool.name for tool in selected] == ["read_local_file", "patch_test_code"]


def test_missing_required_tool_raises():
    tools = [SimpleNamespace(name="read_local_file")]
    with pytest.raises(RuntimeError, match="generate"):
        select_writer_tools("pending", tools)
