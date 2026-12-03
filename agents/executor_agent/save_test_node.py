import logging

from langgraph.graph.state import RunnableConfig

from graph.state import AgentState
from shared.rag_http import ingest_test_file_sync

logger = logging.getLogger(__name__)


def save_test_node(state: AgentState, config: RunnableConfig):
    # בדיקה שהטסט באמת עבר ב-State
    if state.get("test_run_status") != "passed":
        return state

    rel_path = state.get("test_file_path")
    if not rel_path:
        return state

    del config
    ok = ingest_test_file_sync(rel_path)
    if ok:
        logger.info("Self-Feeding: indexed new test via RAG: %s", rel_path)
    else:
        logger.error("Self-Feeding failed for test file: %s", rel_path)

    return state