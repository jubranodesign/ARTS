from dataclasses import dataclass
from typing import Optional

import logging

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.graph.state import RunnableConfig

from graph.state import AgentState
from shared.constants import MOCK_TOOL
from shared.logging_rules import SHARED_LOGGING_RULES
from shared.repo_language import (
    effective_splitter_language_id,
    get_repair_prompt_template,
    get_writer_prompt_template,
    is_python_pipeline,
    resolve_test_framework,
    writer_import_path_section,
)
from utils.failure_analyzer import analyze_test_failure
from utils.log_format import log_tail
from utils.messages import get_clean_text
from utils.utils import count_test_cases_from_list, get_import_path, get_test_path

logger = logging.getLogger(__name__)

_GENERATE_TOOL_NAMES = ("read_local_file", "write_local_file")
_REPAIR_TOOL_NAMES = ("read_local_file", "patch_test_code")


def select_writer_tools(test_run_status: str | None, tools: list) -> list:
    """First write cannot patch. Repair cannot overwrite the test file."""
    names = _REPAIR_TOOL_NAMES if test_run_status == "failed" else _GENERATE_TOOL_NAMES
    by_name = {getattr(tool, "name", None): tool for tool in tools}
    missing = [name for name in names if name not in by_name]
    if missing:
        phase = "repair" if test_run_status == "failed" else "generate"
        raise RuntimeError(f"Writer tools missing for {phase}: {', '.join(missing)}")
    return [by_name[name] for name in names]


@dataclass
class WriterContext:
    repo_path: str
    target_file: str
    import_path: str
    test_file_path: str
    root_package: str


def handle_post_tool_success(state: AgentState) -> Optional[dict]:
    """Early return after successful write_local_file or patch_test_code."""
    messages = state.get("messages", [])
    if not messages or not isinstance(messages[-1], ToolMessage):
        return None

    last_tool_msg = messages[-1]
    logger.debug("last_tool_msg.name %s", last_tool_msg.name)

    if last_tool_msg.name == "patch_test_code":
        logger.debug("last_tool_msg.content %s", last_tool_msg.content)

    tool_text = get_clean_text(last_tool_msg.content).upper()

    if (
        last_tool_msg.name == "write_local_file"
        and "SUCCESS" in tool_text
    ):
        return {
            "messages": [
                AIMessage(content="Test file has been saved successfully. Task complete.")
            ]
        }

    if (
        last_tool_msg.name == "patch_test_code"
        and "SUCCESSFULLY" in tool_text
    ):
        logger.info("Patch applied successfully; resetting state status and routing to executor")
        return {
            "messages": [
                AIMessage(
                    content=(
                        "I have successfully applied the patch to the test"
                        " file. Routing back to execution."
                    )
                )
            ],
            "test_run_status": "pending",
        }

    return None


def build_writer_context(state: AgentState, config: RunnableConfig) -> WriterContext:
    target_file = state.get("target_file")
    import_path = get_import_path(target_file)
    test_file_path = get_test_path(target_file)
    root_package = target_file.split("/")[0] if "/" in target_file else ""
    logger.debug("root_package: %s", root_package)

    return WriterContext(
        repo_path=config["configurable"]["repo_path"],
        target_file=target_file,
        import_path=import_path,
        test_file_path=test_file_path,
        root_package=root_package,
    )


def build_repair_messages(ctx: WriterContext, state: AgentState) -> tuple[SystemMessage, str]:
    last_logs = state.get("last_run_logs", "")
    logger.debug(
        "build_repair_messages test_file_path=%s root_package=%r import_path=%r logs_len=%s",
        ctx.test_file_path,
        ctx.root_package,
        ctx.import_path,
        len(last_logs or ""),
    )
    if is_python_pipeline():
        targeted_fix_instruction = analyze_test_failure(
            last_logs, ctx.root_package, ctx.import_path
        )
    else:
        targeted_fix_instruction = (
            "Fix the test using the runner output above and patterns from golden seeds."
        )
    logger.debug(
        "build_repair_messages targeted_fix_instruction preview: %s",
        log_tail(targeted_fix_instruction, max_chars=500, max_lines=15),
    )

    template = get_repair_prompt_template()
    if is_python_pipeline():
        system_prompt = template.format(
            test_file_path=ctx.test_file_path,
            last_logs=last_logs,
            targeted_fix_instruction=targeted_fix_instruction,
            root_package=ctx.root_package,
            logging_rules=SHARED_LOGGING_RULES,
        )
    else:
        system_prompt = template.format(
            test_file_path=ctx.test_file_path,
            last_logs=last_logs,
            targeted_fix_instruction=targeted_fix_instruction,
            logging_rules=SHARED_LOGGING_RULES,
        )
    system_msg = SystemMessage(content=system_prompt)
    instruction = (
        f"🚨 TEST FAILED.\n"
        f"Do NOT generate explanation text or conversation. You MUST IMMEDIATELY call the "
        f"`patch_test_code` tool to fix the syntax/logic error in file: {ctx.test_file_path}. "
        f"Use only `read_local_file` and `patch_test_code`. Do not call `exec` or run pytest."
    )
    logger.debug(
        "build_repair_messages system_prompt_len=%s instruction_len=%s",
        len(system_prompt),
        len(instruction),
    )
    return system_msg, instruction


def build_generate_messages(ctx: WriterContext, state: AgentState) -> tuple[SystemMessage, str]:
    plan_text = state.get("test_plan", "")
    tc_count = count_test_cases_from_list(plan_text)
    architecture_summary = state.get("architecture_summary", "No summary available")
    golden_test_summary = state.get("golden_test_summary", "No golden test summary available")

    logger.debug(
        "build_generate_messages target_file=%s test_file_path=%s tc_count=%s "
        "plan_len=%s golden_len=%s arch_len=%s",
        ctx.target_file,
        ctx.test_file_path,
        tc_count,
        len(plan_text or ""),
        len(golden_test_summary or ""),
        len(architecture_summary or ""),
    )
    logger.debug("build_generate_messages golden_test_summary preview: %s", log_tail(golden_test_summary, max_chars=400, max_lines=10))

    template = get_writer_prompt_template()
    if is_python_pipeline():
        full_prompt = template.format(
            repo_path=ctx.repo_path,
            target_file=ctx.target_file,
            test_file_path=ctx.test_file_path,
            plan=plan_text,
            framework=resolve_test_framework(),
            mock_tool=MOCK_TOOL,
            import_path=ctx.import_path,
            tc_count=tc_count,
            golden_examples=golden_test_summary,
            architecture_summary=architecture_summary,
            logging_rules=SHARED_LOGGING_RULES,
        )
        case_label = "Pytest functions"
    else:
        full_prompt = template.format(
            repo_language=effective_splitter_language_id(),
            target_file=ctx.target_file,
            test_file_path=ctx.test_file_path,
            plan=plan_text,
            test_framework=resolve_test_framework(),
            tc_count=tc_count,
            golden_examples=golden_test_summary,
            architecture_summary=architecture_summary,
            logging_rules=SHARED_LOGGING_RULES,
            import_path_section=writer_import_path_section(ctx.import_path),
        )
        case_label = "test cases"

    system_msg = SystemMessage(
        content=full_prompt + f"\n\nCRITICAL: Implement ALL {tc_count} cases identified."
    )
    if is_python_pipeline():
        instruction = (
            f"I see the source code. STOP REASONING NOW.\n"
            f"TASK: Implement the Approved Test Plan based on the ACTUAL source code provided.\n\n"
            f"STRICT RULES (CRITICAL):\n"
            f"1. **SOURCE FIDELITY**: Do not assume logic that doesn't exist. ONLY assert calls visible in the source code.\n"
            f"2. **EXCEPTION REALISM**: Observe how the source handles errors. Match try/except logic exactly.\n"
            f"3. **IMPORT & PATCHING SAFETY**: Follow the MANDATORY BOILERPLATE ORDER defined in the system prompt. Never put the target file `{ctx.import_path}` or global pip libraries like `requests` into `sys.modules`.\n"
            f"4. **SMART PATCHING**: For globally imported pip libraries, patch at the root: `mocker.patch('requests.get')`.\n"
            f"5. **EXACT COUNT**: Implement EXACTLY {tc_count} standalone Pytest functions.\n"
            f"6. **EXECUTION**: IMMEDIATELY call `write_local_file` with complete code to: {ctx.test_file_path}.\n"
            f"7. **TOOLS**: Use only `read_local_file` and `write_local_file`. Do not call `exec`, `list_files`, or run pytest.\n"
        )
    else:
        instruction = (
            f"I see the source code. Implement the Approved Test Plan.\n"
            f"Use {resolve_test_framework()} patterns from golden seeds.\n"
            f"Implement EXACTLY {tc_count} {case_label}.\n"
            f"IMMEDIATELY call `write_local_file` with complete code to: {ctx.test_file_path}.\n"
            f"Use only `read_local_file` and `write_local_file`. Do not call `exec` or run the tests.\n"
        )
    logger.debug(
        "build_generate_messages full_prompt_len=%s instruction_len=%s",
        len(full_prompt) + len(f"\n\nCRITICAL: Implement ALL {tc_count} cases identified."),
        len(instruction),
    )
    return system_msg, instruction
