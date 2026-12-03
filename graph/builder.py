from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection

from graph.bound_tools import set_graph_tools
from graph.mcp_tools import load_mcp_tools
from shared.rag_config import get_database_url

from agents.designer_agent.call_reviewer import call_reviewer
from agents.designer_agent.final_cleaner_designer import final_cleaner_designer
from agents.designer_agent.call_designer import call_designer
from agents.executor_agent.save_test_node import save_test_node
from agents.executor_agent.call_executor import call_executor
from agents.wait_for_task import wait_for_task
from agents.writer_agent.final_cleaner_writer import final_cleaner_writer
from agents.writer_agent.call_writer import call_writer
from graph.state import AgentState
from agents.researcher_agent.call_researcher import call_researcher
from agents.researcher_agent.summarize_architecture import summarize_architecture
from graph.routes import (
    route_after_input,
    route_after_cleaner,
    should_continue,
    should_continue_after_test,
)
def _compile_workflow(researcher: list, read: list, writer: list) -> StateGraph:
    workflow = StateGraph(AgentState)
    workflow.add_node("wait_for_task", wait_for_task)
    workflow.add_node("researcher", call_researcher)
    workflow.add_node("researcher_tools", ToolNode(researcher))
    workflow.add_node("summarizer", summarize_architecture)
    workflow.add_node("designer", call_designer)
    workflow.add_node("designer_tools", ToolNode(read))
    workflow.add_node("reviewer", call_reviewer)
    workflow.add_node("reviewer_tools", ToolNode(read))
    workflow.add_node("final_cleaner_designer", final_cleaner_designer)
    workflow.add_node("writer", call_writer)
    workflow.add_node("writer_tools", ToolNode(writer))
    workflow.add_node("final_cleaner_writer", final_cleaner_writer)
    workflow.add_node("executor", call_executor)
    workflow.add_node("save_successful_test", save_test_node)

    workflow.set_entry_point("wait_for_task")

    workflow.add_conditional_edges(
        "wait_for_task",
        route_after_input,
        {
            "researcher": "researcher",
            END: END,
        },
    )

    workflow.add_conditional_edges(
        "researcher",
        should_continue,
        {
            "continue": "researcher_tools",
            "finish": "summarizer",
        },
    )

    workflow.add_edge("researcher_tools", "researcher")

    workflow.add_edge("summarizer", "designer")
    workflow.add_edge("designer_tools", "designer")

    workflow.add_conditional_edges(
        "designer",
        should_continue,
        {
            "continue": "designer_tools",
            "finish": "final_cleaner_designer",
        },
    )

    workflow.add_conditional_edges(
        "reviewer",
        should_continue,
        {
            "continue": "reviewer_tools",
            "finish": "final_cleaner_designer",
        },
    )

    workflow.add_conditional_edges(
        "final_cleaner_designer",
        route_after_cleaner,
        {
            "to_reviewer": "reviewer",
            "to_writer": "writer",
        },
    )

    workflow.add_edge("reviewer_tools", "reviewer")

    workflow.add_conditional_edges(
        "writer",
        should_continue,
        {
            "continue": "writer_tools",
            "finish": "final_cleaner_writer",
        },
    )

    workflow.add_edge("writer_tools", "writer")
    workflow.add_edge("final_cleaner_writer", "executor")

    workflow.add_conditional_edges(
        "executor",
        should_continue_after_test,
        {
            "fix_code": "writer",
            "finish": "save_successful_test",
        },
    )

    workflow.add_edge("save_successful_test", END)
    return workflow


_app_instance = None
_app_conn = None
_mcp_client = None


async def build_app():
    """
    Load MCP tools, then compile the graph with AsyncPostgresSaver.
    Returns (app, conn). Caller should await close_app(conn) when done.
    MCP RAG and MCP Files must already be running.
    """
    global _app_instance, _app_conn, _mcp_client

    if _app_instance is not None and _app_conn is not None and not _app_conn.closed:
        return _app_instance, _app_conn

    researcher, read, writer, client = await load_mcp_tools()
    set_graph_tools(researcher, read, writer)
    workflow = _compile_workflow(researcher, read, writer)

    conn = await AsyncConnection.connect(
        _psycopg_url(get_database_url()),
        autocommit=True,
        prepare_threshold=0,
    )
    memory = AsyncPostgresSaver(conn)
    await memory.setup()
    compiled = workflow.compile(checkpointer=memory, interrupt_before=["wait_for_task"])
    _app_instance = compiled
    _app_conn = conn
    _mcp_client = client
    return compiled, conn


async def close_app(conn) -> None:
    global _app_instance, _app_conn, _mcp_client
    if conn is not None and not conn.closed:
        await conn.close()
    _app_instance = None
    _app_conn = None
    _mcp_client = None


def _psycopg_url(url: str) -> str:
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url[len("postgresql+psycopg://") :]
    return url


def __getattr__(name: str):
    """LangGraph CLI expects a sync `app`. This graph is built with await build_app()."""
    if name == "app":
        raise RuntimeError(
            "graph.builder:app is async. Call await build_app() from main.py. "
            "MCP RAG, MCP Files, and the sandbox must be running."
        )
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
