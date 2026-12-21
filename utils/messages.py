"""
Message helpers for agent nodes.

- ``build_agent_messages``: designer / reviewer / writer — read_local_file then execute.
- ``prepare_chat_history``: researcher — rich system prompt + trimmed Human/AI/Tool history.
"""

from langchain_core.messages import SystemMessage, trim_messages
from langchain_core.messages import HumanMessage, ToolMessage

TRIM_TOKENS_AGENT = 10_000
TRIM_TOKENS_RESEARCHER = 50_000


def strip_system_messages(messages: list) -> list:
    """Remove SystemMessage entries so a fresh system prompt can be prepended."""
    return [m for m in messages if not isinstance(m, SystemMessage)]


def prepare_chat_history(messages: list, llm, *, max_tokens: int) -> list:
    """Strip old system messages, then trim remaining chat history."""
    clean = strip_system_messages(messages)
    return get_trimmed_messages(clean, llm, max_tokens=max_tokens)


def get_clean_text(content):
    """
    Extracts plain text from LangChain message content.
    Handles both simple strings and Gemini's complex block format.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                if block:
                    parts.append(block)
                continue
            if isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
        return " ".join(parts)
    return str(content)


def get_trimmed_messages(messages, llm, max_tokens=3000):
    """
    מקבלת רשימת הודעות ומחזירה אותן גזורות לפי המכסה המבוקשת.
    החלון מתחיל בהודעת משתמש, כדי שקריאת כלי לא תישאר בלי התור שלפניה.
    """
    trimmer = trim_messages(
        max_tokens=max_tokens,
        strategy="last",
        token_counter=llm,
        allow_partial=False,
        start_on="human",
    )
    return trimmer.invoke(messages)


def _read_request(target_file) -> str:
    return f"Please read the file: {target_file}"


def _is_human_message(message) -> bool:
    if isinstance(message, HumanMessage):
        return True
    if isinstance(message, dict):
        return message.get("type") == "human"
    return getattr(message, "type", None) == "human"


def _history_with_read_request(messages: list, target_file) -> list:
    """Tool-call history must be preceded by the user turn that asked to read."""
    history = strip_system_messages(list(messages))
    if any(_is_human_message(message) for message in history):
        return history
    return [HumanMessage(content=_read_request(target_file))] + history


def unsaved_prompt_messages(state, messages_to_send) -> list:
    """
    The graph stores node outputs, not the prompt built for the model.
    Save the read request on the first call so the next turn still starts with it.
    Do not append it later: that would place the user turn after the tool result.
    """
    if state.get("messages"):
        return []
    return [message for message in messages_to_send if isinstance(message, HumanMessage)]


def build_agent_messages(state, system_msg, target_file, execute_instruction, llm):
    """
    Order accepted by Groq, Gemini, and the other chat providers:
    1. [System, Human(Read)]
    2. [System + execute instruction, Human(Read), AI(tool call), Tool(result)]

    The execute instruction stays in the system message. A new Human message
    after the tool result is rejected by providers that require a function call
    to follow a user turn or a function response.
    """
    messages = state.get("messages", [])

    already_done_read = any(
        isinstance(m, ToolMessage) and m.name == "read_local_file"
        for m in messages
    )

    if not already_done_read:
        return [
            system_msg,
            HumanMessage(content=_read_request(target_file)),
        ]

    history = _history_with_read_request(messages, target_file)
    trimmed_history = get_trimmed_messages(
        history, llm, max_tokens=TRIM_TOKENS_AGENT
    )
    if not trimmed_history or not _is_human_message(trimmed_history[0]):
        trimmed_history = history

    system_content = system_msg.content
    if not isinstance(system_content, str):
        system_content = get_clean_text(system_content)
    system_with_task = SystemMessage(
        content=f"{system_content}\n\n{execute_instruction}"
    )
    return [system_with_task] + trimmed_history

def extract_message_by_content(messages: list, content_trigger: str, message_type: str = "ai") -> str:
    """
    סורקת את היסטוריית ההודעות מהסוף להתחלה ומחזירה את התוכן של ההודעה הראשונה
    שמתאימה לסוג, מכילה את מחרוזת החיפוש, ואינה ריקה או הודעת כלי בלבד.
    """
    for m in reversed(messages):
        # תמיכה באובייקטים של LangChain ובדיקשנריז
        m_type = getattr(m, 'type', m.get('type') if isinstance(m, dict) else None)
        m_content = getattr(m, 'content', m.get('content') if isinstance(m, dict) else "")
        
        # תמיכה במצב שבו התוכן מגיע כרשימה (קורה לפעמים ב-LangChain החדש)
        if isinstance(m_content, list):
            # מחברים את חלקי הטקסט אם יש כאלו
            m_content = " ".join([block.get("text", "") for block in m_content if isinstance(block, dict) and block.get("type") == "text"])

        # 🎯 בדיקה חסינה: לוודא שזה ה-type הנכון, שהטריגר קיים, ושזו לא הודעת אתחול ריקה של כלי
        if m_type == message_type and content_trigger in m_content:
            return m_content.strip()
            
    return ""


def _tool_message_content(message) -> str:
    if isinstance(message, dict):
        raw = message.get("content", "")
    else:
        raw = getattr(message, "content", "")
    return get_clean_text(raw)


def _is_tool_message(message) -> bool:
    if isinstance(message, ToolMessage):
        return True
    if isinstance(message, dict):
        return message.get("type") == "tool"
    return getattr(message, "type", None) == "tool"


def get_all_processed_tool_data(messages: list, filter_func=None) -> str:
    seen_content = set()
    combined_content = []
    
    for m in messages:
        if not _is_tool_message(m):
            continue
        content = _tool_message_content(m)
        if filter_func:
            content = filter_func(content)
            if content and "No reference" not in content:
                # אנחנו מחלקים לפי הכותרת אבל שומרים אותה
                chunks = content.split("--- RESULT")
                for chunk in chunks:
                    if not chunk.strip():
                        continue
                        
                    full_chunk = "--- RESULT" + chunk
                    # יצירת מזהה ייחודי ל-Chunk (בלי להתחשב ברווחים לבנים)
                    content_hash = hash(full_chunk.strip())
                    
                    if content_hash not in seen_content:
                        seen_content.add(content_hash)
                        combined_content.append(full_chunk.strip())

    return "\n\n".join(combined_content)

def filter_only_successful_tests(search_results_string: str) -> str:
    """
    מקבלת את המחרוזת המפורמטת מ-search_code ומחזירה רק chunks 
    שהם טסטים שעברו בהצלחה.
    """
    if not search_results_string or "RESULT" not in search_results_string:
        return "No reference tests found."

    # פירוק המחרוזת חזרה לתוצאות בודדות
    results = search_results_string.split("--- RESULT")
    filtered_tests = []

    for res in results:
        if not res.strip():
            continue
            
        # שיחזור ה-Header המלא לצורך בדיקה
        full_res = "--- RESULT" + res
        
        if "IS_TEST: True" in full_res:
            filtered_tests.append(full_res.strip())

    if not filtered_tests:
        return ""

    return "\n\n" + "\n\n".join(filtered_tests)
