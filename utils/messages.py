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
    תמיד שומרת על הודעת ה-System.
    """
    trimmer = trim_messages(
        max_tokens=max_tokens,
        strategy="last",
        token_counter=llm,
        allow_partial=False
    )
    return trimmer.invoke(messages)


def build_agent_messages(state, system_msg, target_file, execute_instruction, llm):
    """
    בונה הודעות בצורה חכמה:
    שלב 1: [System, Human(Read)]
    שלב 2: [Trimmed History (שכבר מכילה את ה-System מראשיתה), Human(Execute)]
    """
    messages = state.get("messages", [])

    already_done_read = any(
        isinstance(m, ToolMessage) and m.name == "read_local_file"
        for m in messages
    )

    if not already_done_read:
        return [
            system_msg,
            HumanMessage(content=f"Please read the file: {target_file}")
        ]

    trimmed_history = prepare_chat_history(
        messages, llm, max_tokens=TRIM_TOKENS_AGENT
    )
    return [system_msg] + trimmed_history + [HumanMessage(content=execute_instruction)]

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
