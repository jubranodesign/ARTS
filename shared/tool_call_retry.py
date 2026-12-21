"""Retry one LLM call when the model requests a tool that was not bound."""

from __future__ import annotations

import logging
import re

from langchain_core.messages import HumanMessage

logger = logging.getLogger(__name__)

_TOOL_IN_ERROR = re.compile(
    r"attempted to call tool ['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
_INVALID_MARKERS = (
    "tool_use_failed",
    "not in request.tools",
    "tool call validation failed",
)


def allowed_tool_names(tools) -> list[str]:
    names = []
    for tool in tools or []:
        name = getattr(tool, "name", None)
        if name:
            names.append(name)
    return names


def invoke_with_tool_retry(llm, messages, tools=None):
    """Call the model. If it asks for an unbound tool, retry once with a correction."""
    allowed = allowed_tool_names(tools)
    try:
        response = llm.invoke(messages)
    except Exception as exc:
        bad = invalid_tool_from_error(exc)
        if not bad:
            raise
        logger.warning("Model called unbound tool %s; retrying once", bad)
        return _retry(llm, messages, allowed, bad)

    bad = invalid_tool_from_response(response, allowed)
    if not bad:
        return response
    logger.warning("Model called unbound tool %s; retrying once", bad)
    return _retry(llm, messages, allowed, bad)


def invalid_tool_from_error(exc: BaseException) -> str | None:
    text = _error_text(exc)
    match = _TOOL_IN_ERROR.search(text)
    if match:
        return match.group(1)
    lowered = text.lower()
    if any(marker in lowered for marker in _INVALID_MARKERS):
        return "unknown"
    return None


def invalid_tool_from_response(response, allowed: list[str]) -> str | None:
    allowed_set = set(allowed)
    for call in getattr(response, "tool_calls", None) or []:
        name = call.get("name") if isinstance(call, dict) else getattr(call, "name", None)
        if name and name not in allowed_set:
            return name
    return None


def _retry(llm, messages, allowed: list[str], bad: str):
    retry_messages = list(messages) + [_correction_message(bad, allowed)]
    response = llm.invoke(retry_messages)
    still_bad = invalid_tool_from_response(response, allowed)
    if still_bad:
        raise RuntimeError(
            f"Model called unbound tool {still_bad} after retry. "
            f"Allowed tools: {', '.join(allowed) or '(none)'}."
        )
    return response


def _correction_message(bad: str, allowed: list[str]) -> HumanMessage:
    allowed_text = ", ".join(allowed) if allowed else "(none)"
    return HumanMessage(
        content=(
            f"The tool `{bad}` is not available. "
            f"Call only one of these tools: {allowed_text}. "
            "Do not invent tools. Do not run tests or shell commands."
        )
    )


def _error_text(exc: BaseException) -> str:
    parts = [str(exc)]
    cause = getattr(exc, "__cause__", None)
    if cause is not None:
        parts.append(str(cause))
    return "\n".join(parts)
