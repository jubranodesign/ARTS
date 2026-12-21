import logging

from langgraph.graph.state import RunnableConfig

from graph.bound_tools import writer_tools
from agents.writer_agent.writer_logic import (
    build_generate_messages,
    build_repair_messages,
    build_writer_context,
    handle_post_tool_success,
    select_writer_tools,
)
from graph.state import AgentState
from shared.config import setup_node_llm
from shared.tool_call_retry import invoke_with_tool_retry
from utils.utils import build_agent_messages, unsaved_prompt_messages

logger = logging.getLogger(__name__)


def call_writer(state: AgentState, config: RunnableConfig):
    post_tool_update = handle_post_tool_success(state)
    if post_tool_update is not None:
        return post_tool_update

    status = state.get("test_run_status")
    tools = select_writer_tools(status, writer_tools())
    logger.debug(
        "writer tools status=%s names=%s",
        status,
        [tool.name for tool in tools],
    )
    llm = setup_node_llm(config, tools, node_id="writer")
    ctx = build_writer_context(state, config)

    if status == "failed":
        system_msg, instruction = build_repair_messages(ctx, state)
    else:
        system_msg, instruction = build_generate_messages(ctx, state)

    input_messages = build_agent_messages(
        state=state,
        system_msg=system_msg,
        target_file=ctx.target_file,
        execute_instruction=instruction,
        llm=llm,
    )

    logger.debug(
        "Writer node messages count=%s sequence_types=%s",
        len(input_messages),
        [type(m).__name__ for m in input_messages],
    )

    response = invoke_with_tool_retry(llm, input_messages, tools)
    return {
        "messages": unsaved_prompt_messages(state, input_messages) + [response],
        "test_file_path": ctx.test_file_path,
    }
