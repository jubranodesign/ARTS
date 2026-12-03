import logging

from langgraph.graph.state import RunnableConfig

from graph.state import AgentState
from shared.sandbox_config import sandbox_base_url
from shared.sandbox_http import post_sandbox_async

logger = logging.getLogger(__name__)

_RUN_TIMEOUT = 60
_INSTALL_TIMEOUT = 300


async def call_executor(state: AgentState, config: RunnableConfig):
    """Run the generated test via the sandbox HTTP service (SANDBOX_BASE_URL)."""
    del config
    test_file_path = state.get("test_file_path")
    current_attempts = state.get("attempts", 0)
    target_file = state.get("target_file")

    if not test_file_path:
        logger.error("No test file path found in state.")
        return {"test_run_status": "failed", "last_run_logs": "No test file path provided."}

    payload: dict = {
        "test_path": test_file_path,
        "timeout": _RUN_TIMEOUT,
        "install": True,
        "install_timeout": _INSTALL_TIMEOUT,
    }
    if target_file:
        payload["target_file"] = target_file

    url = f"{sandbox_base_url()}/run"
    logger.info("Sandbox run %s test=%s install=true", url, test_file_path)
    body = await post_sandbox_async(
        "/run",
        payload,
        timeout=_INSTALL_TIMEOUT + _RUN_TIMEOUT + 30,
    )
    if isinstance(body, str):
        return {
            "test_run_status": "failed",
            "last_run_logs": body,
            "attempts": current_attempts + 1,
        }

    status = body.get("status")
    logs = body.get("logs") if isinstance(body.get("logs"), str) else ""
    if status not in ("passed", "failed"):
        status = "failed"
        logs = logs or f"Unexpected sandbox response: {body}"
    return {
        "test_run_status": status,
        "last_run_logs": logs,
        "attempts": current_attempts + 1,
    }