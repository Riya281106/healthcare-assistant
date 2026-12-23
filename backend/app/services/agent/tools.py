"""
Tools the agent may call. The user id always comes from the login, never from
the model, so no prompt can reach another person's data.
"""

import re

from app.core import database, records_db
from app.services.agent import pending
from app.services.rag import bm25
from app.services.rag.knowledge_loader import split_into_chunks
from app.services.rag.retriever import retrieve


def _tool(name: str, description: str, properties: dict = None, required: list = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties or {},
                "required": required or [],
            },
        },
    }


_TEXT = {"type": "string"}

SCHEMAS = [
    _tool("search_health_knowledge",
          "Search the trusted health knowledge base. Use for any factual health question.",
          {"query": {**_TEXT, "description": "Short English search query"}}, ["query"]),
    _tool("search_my_records",
          "Search this user's own uploaded medical documents, notes and health history.",
          {"query": _TEXT}, ["query"]),
    _tool("get_my_health_profile",
          "This user's saved age, allergies, chronic conditions and remembered facts. "
          "Check before giving diet, exercise or medicine information."),
    _tool("list_my_reminders", "This user's active reminders with their ids."),
    _tool("propose_reminder",
          "Prepare a reminder. It is saved only after the user says yes.",
          {"text": _TEXT,
           "time": {**_TEXT, "description": "24-hour HH:MM, or empty if not given"},
           "frequency": {"type": "string", "enum": ["once", "daily", "weekly"]}},
          ["text", "frequency"]),
    _tool("propose_cancel_reminder",
          "Prepare to cancel a reminder. It is cancelled only after the user says yes.",
          {"reminder_id": {"type": "integer"}}, ["reminder_id"]),
    _tool("list_my_appointments", "This user's appointment requests and their status."),
    _tool("start_hospital_search",
          "Hand over to the hospital and appointment workflow (Maharashtra).",
          {"request": {**_TEXT, "description": "e.g. 'find an eye hospital near 400093'"}}, ["request"]),
]


class Context:
    """Everything one request's tool calls share."""

    def __init__(self, user_id: str, lang: str):
        self.user_id = str(user_id) if user_id else None
        self.lang = lang
        self.sources = []          # numbered [1], [2], ... in this order
        self.evidence = []         # text the answer is allowed to take numbers from
        self.trace = []
        self.quick_replies = []
        self.handover = None       # a complete reply from another workflow

    def cite(self, source: dict) -> int:
        key = (source["title"], source["section"])
        for number, existing in enumerate(self.sources, 1):
            if (existing["title"], existing["section"]) == key:
                return number
        self.sources.append(source)
        return len(self.sources)


def search_health_knowledge(context: Context, query: str) -> str:
    chunks = retrieve(query, top_k=4)
    context.trace.append(f"Searched the health knowledge base ({len(chunks)} passage(s) found)")
    if not chunks:
        return "No matching passage. Say you do not have trusted information on this."
    blocks = []
    for chunk in chunks:
        number = context.cite({
            "title": chunk["title"],
            "section": chunk["section"],
            "category": chunk["category"],
            "source_name": chunk.get("source_name", ""),
            "url": chunk.get("url", ""),
            "relevance_score": chunk.get("relevance_score"),
        })
        context.evidence.append(chunk["text"])
        blocks.append(f"[{number}] {chunk['title']} - {chunk['section']}\n{chunk['text']}")
    return "\n\n".join(blocks)


def _record_chunks(user_id: str) -> list:
    """(title, section, text) for everything this user has stored. Kept in memory only."""
    chunks = []
    for summary in records_db.list_records(user_id)[:50]:
        record = records_db.get_record(user_id, summary["id"], with_text=True)
        text = (record or {}).get("extracted_text") or ""
        for number, part in enumerate(split_into_chunks(text), 1):
            if part.strip():
                chunks.append((record["title"], f"part {number}", part))
    for entry in database.get_health_records(user_id=user_id, limit=50):
        # Keep what the user said; an earlier AI answer is not part of their record.
        said = entry["record_content"].split("AI Response:")[0].strip()
        chunks.append(("Past chat (not a medical report)", str(entry["created_at"])[:10], said))
    return chunks


def search_my_records(context: Context, query: str) -> str:
    chunks = _record_chunks(context.user_id)
    if not chunks:
        context.trace.append("Looked in your records (nothing stored yet)")
        return "The user has no stored records. Suggest uploading one in My Medical Records."
    hits = bm25.search(query, [f"{t} {s} {x}" for t, s, x in chunks], top_k=4, min_match=0.2)
    # "What does my report say?" shares no words with the report: fall back to the newest.
    chosen = [chunks[i] for i, _ in hits] or chunks[:3]
    context.trace.append(f"Searched your own records ({len(chosen)} passage(s) read)")
    blocks = []
    for title, section, text in chosen:
        number = context.cite({"title": title, "section": section, "category": "Your records",
                               "source_name": "Your records", "url": "", "relevance_score": None})
        context.evidence.append(text)
        blocks.append(f"[{number}] {title} ({section})\n{text[:1500]}")
    return "\n\n".join(blocks)


_PROFILE_FIELDS = ("age", "gender", "blood_group", "height_cm", "weight_kg", "allergies", "chronic_conditions")


def get_my_health_profile(context: Context) -> str:
    profile = database.get_user_profile(context.user_id) or {}
    lines = [f"{f}: {profile[f]}" for f in _PROFILE_FIELDS if profile.get(f)]
    lines += [f"remembered {m['memory_type'].lower()}: {m['memory_content']}"
              for m in database.get_user_memories(user_id=context.user_id, limit=30)]
    context.trace.append("Checked your health profile")
    context.evidence.extend(lines)
    return "\n".join(lines) or "Nothing saved yet."


def list_my_reminders(context: Context) -> str:
    context.trace.append("Checked your reminders")
    rows = database.get_user_reminders(context.user_id)
    lines = [f"id {r['id']}: {r['reminder_text']} at {r['reminder_time'] or 'no time'} ({r['frequency']})"
             for r in rows]
    context.evidence.extend(lines)
    return "\n".join(lines) or "No active reminders."


def _ask_to_confirm(context: Context, action: dict) -> str:
    pending.store(context.user_id, action)
    context.quick_replies = ["Yes", "No"]
    context.trace.append("Prepared a change and asked you to confirm it")
    return f"NOT SAVED YET. Ask the user to confirm: {pending.describe(action)}? (yes/no)"


def propose_reminder(context: Context, text: str, frequency: str = "once", time: str = "") -> str:
    text = str(text).strip()[:200]
    time = str(time or "").strip()
    if not text:
        return "Ask what the reminder is for."
    if time and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", time):
        return "The time must be HH:MM in 24-hour form. Ask the user if unsure."
    if frequency not in ("once", "daily", "weekly"):
        frequency = "once"
    if not time:
        return "Ask the user what time they want the reminder."
    return _ask_to_confirm(context, {"type": "create_reminder", "text": text, "time": time, "frequency": frequency})


def propose_cancel_reminder(context: Context, reminder_id: int) -> str:
    for row in database.get_user_reminders(context.user_id):
        if row["id"] == int(reminder_id):
            return _ask_to_confirm(context, {"type": "cancel_reminder", "id": row["id"], "text": row["reminder_text"]})
    return "No active reminder has that id. Call list_my_reminders first."


def list_my_appointments(context: Context) -> str:
    context.trace.append("Checked your appointment requests")
    rows = database.list_appointments(context.user_id)
    lines = [f"{a.get('ref')}: {a.get('facility_name')} on {a.get('preferred_date')} ({a.get('status')})"
             for a in rows]
    context.evidence.extend(lines)
    return "\n".join(lines) or "No appointment requests."


def start_hospital_search(context: Context, request: str) -> str:
    from app.services.agents.care_navigator import handle as care_navigation

    reply = care_navigation(message=str(request)[:300], user_id=context.user_id, lang=context.lang)
    context.trace.append("Started the hospital finder")
    if reply is None:
        return "The hospital finder could not handle that. Ask for a PIN code or area."
    context.handover = reply
    return "Handed over to the hospital finder."


_FUNCTIONS = {
    "search_health_knowledge": search_health_knowledge,
    "search_my_records": search_my_records,
    "get_my_health_profile": get_my_health_profile,
    "list_my_reminders": list_my_reminders,
    "propose_reminder": propose_reminder,
    "propose_cancel_reminder": propose_cancel_reminder,
    "list_my_appointments": list_my_appointments,
    "start_hospital_search": start_hospital_search,
}


def run(context: Context, name: str, arguments: dict) -> str:
    function = _FUNCTIONS.get(name)
    if function is None:
        return "Unknown tool."
    if name != "search_health_knowledge" and not context.user_id:
        return "This needs a signed-in user."
    try:
        return function(context, **arguments)
    except (TypeError, ValueError):
        return "Those arguments were not valid for this tool."
