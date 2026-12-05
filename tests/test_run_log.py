from types import SimpleNamespace

from graph.run_log import format_node_update


class RemoveMessage:
    content = "should not appear"


def test_researcher_reply_is_logged():
    message = SimpleNamespace(
        content="### RESEARCH_DATA_DUMP ###\nFILE_PATH: scraper.py",
        tool_calls=[],
    )
    text = format_node_update("researcher", {"messages": [message]})
    assert "NODE researcher" in text
    assert "AGENT" in text
    assert "RESEARCH_DATA_DUMP" in text
    assert "TOOL CALL" not in text


def test_tool_call_still_logged_without_reply_text():
    message = SimpleNamespace(
        content="",
        tool_calls=[{"name": "search_dependencies_bm25", "args": {"query": "save_study"}}],
    )
    text = format_node_update("researcher", {"messages": [message]})
    assert "AGENT" not in text
    assert "TOOL CALL search_dependencies_bm25" in text
    assert "query=save_study" in text


def test_summarizer_fields_are_logged_and_removals_are_skipped():
    text = format_node_update(
        "summarizer",
        {
            "architecture_summary": "raw research",
            "golden_test_summary": "mock the session",
            "messages": [RemoveMessage()],
        },
    )
    assert "ARCHITECTURE SUMMARY" in text
    assert "raw research" in text
    assert "GOLDEN TEST SUMMARY" in text
    assert "mock the session" in text
    assert "should not appear" not in text


def test_designer_plan_and_reviewer_reply():
    plan = format_node_update(
        "designer",
        {"messages": [SimpleNamespace(content="test these branches", tool_calls=[])]},
    )
    review = format_node_update(
        "reviewer",
        {"messages": [SimpleNamespace(content="Review Notes: ok", tool_calls=[])]},
    )
    assert "test these branches" in plan
    assert "Review Notes: ok" in review


def test_cleaner_logs_test_plan():
    text = format_node_update(
        "final_cleaner_designer",
        {"test_plan": "Final Test Plan", "messages": [RemoveMessage()]},
    )
    assert "TEST PLAN" in text
    assert "Final Test Plan" in text
    assert "should not appear" not in text


def test_executor_failures_keep_order_and_traceback_tail():
    first = format_node_update(
        "executor",
        {
            "test_run_status": "failed",
            "attempts": 1,
            "last_run_logs": "collecting ...\nE  AssertionError: first",
        },
    )
    second_logs = "HEAD" + ("x" * 13000) + "\nE  AssertionError: second"
    second = format_node_update(
        "executor",
        {
            "test_run_status": "failed",
            "attempts": 2,
            "last_run_logs": second_logs,
        },
    )
    combined = first + "\n" + second
    assert combined.index("attempt: 1") < combined.index("attempt: 2")
    assert "AssertionError: first" in first
    assert "status: failed" in second
    assert second.endswith("AssertionError: second")
    assert "… [truncated]" in second
    assert "HEAD" not in second
