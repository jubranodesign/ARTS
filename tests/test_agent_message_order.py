from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from utils.messages import build_agent_messages, unsaved_prompt_messages


def _count_messages(messages):
    return len(messages)


def _read_history():
    return [
        HumanMessage(content="Please read the file: app.py"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "read_local_file",
                    "args": {"path": "app.py"},
                    "id": "call-1",
                    "type": "tool_call",
                }
            ],
        ),
        ToolMessage(
            content="def add(a, b):\n    return a + b\n",
            tool_call_id="call-1",
            name="read_local_file",
        ),
    ]


def test_first_turn_asks_only_to_read_the_file():
    system = SystemMessage(content="Design tests.")
    messages = build_agent_messages(
        {"messages": []},
        system,
        "app.py",
        "Now design the tests.",
        _count_messages,
    )

    assert [type(message).__name__ for message in messages] == [
        "SystemMessage",
        "HumanMessage",
    ]
    assert messages[1].content == "Please read the file: app.py"
    assert "Now design the tests." not in messages[0].content


def test_after_read_history_ends_on_the_tool_result():
    system = SystemMessage(content="Design tests.")
    messages = build_agent_messages(
        {"messages": _read_history()},
        system,
        "app.py",
        "Now design the tests.",
        _count_messages,
    )

    assert [type(message).__name__ for message in messages] == [
        "SystemMessage",
        "HumanMessage",
        "AIMessage",
        "ToolMessage",
    ]
    assert "Now design the tests." in messages[0].content
    assert messages[1].content == "Please read the file: app.py"


def test_missing_read_request_is_restored_before_the_tool_call():
    system = SystemMessage(content="Design tests.")
    history = _read_history()[1:]
    messages = build_agent_messages(
        {"messages": history},
        system,
        "app.py",
        "Now design the tests.",
        _count_messages,
    )

    assert [type(message).__name__ for message in messages] == [
        "SystemMessage",
        "HumanMessage",
        "AIMessage",
        "ToolMessage",
    ]
    assert messages[1].content == "Please read the file: app.py"


def test_read_request_is_saved_only_when_history_is_empty():
    prompt = [
        SystemMessage(content="Design tests."),
        HumanMessage(content="Please read the file: app.py"),
    ]

    saved = unsaved_prompt_messages({"messages": []}, prompt)
    assert len(saved) == 1
    assert saved[0].content == "Please read the file: app.py"

    assert unsaved_prompt_messages({"messages": _read_history()}, prompt) == []
