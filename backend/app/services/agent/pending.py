"""
Actions that change data wait here until the person says YES.

The model can only PROPOSE a write. The yes/no answer is read by plain rules and
the write is done by plain code, so no model output can save or cancel anything.
"""

import re

from app.core import database

STATE_KEY = "agent_pending"

_YES = re.compile(r"^(yes|yes please|yes,? (confirm|save it|do it)|confirm|ok|okay|sure|haan|han|ha|हाँ|हां|हो|होय)[.!]*$", re.I)
_NO = re.compile(r"^(no|no thanks|nope|cancel|don'?t|nahi|nahin|नहीं|नको|नाही)[.!]*$", re.I)


def store(user_id: str, action: dict) -> None:
    database.set_session_state(user_id, STATE_KEY, action)


def clear(user_id: str) -> None:
    database.delete_session_state(user_id, STATE_KEY)


def load(user_id: str):
    state, _ = database.get_session_state(user_id, STATE_KEY)
    return state


def describe(action: dict) -> str:
    if action["type"] == "create_reminder":
        when = action.get("time") or "no set time"
        return f"Save a reminder: {action['text']} ({when}, {action['frequency']})"
    return f"Cancel the reminder: {action['text']}"


def _reply(text: str, trace: str) -> dict:
    return {
        "response": text,
        "urgency_tier": "normal",
        "agent": "REMINDER_AGENT",
        "rag_used": False,
        "sources": [],
        "trace": [trace],
    }


def handle(user_id: str, message: str):
    """Returns a reply if this message answers a pending proposal, else None."""
    action = load(user_id)
    if not action:
        return None

    text = (message or "").strip()
    # Whatever is said next, the proposal is only good for one answer.
    clear(user_id)

    if _NO.match(text):
        return _reply("Okay, nothing was changed.", "You declined, so nothing was saved")

    if not _YES.match(text):
        return None

    if action["type"] == "create_reminder":
        if database.find_duplicate_reminder(user_id, action["text"], action.get("time"), action["frequency"]):
            return _reply("You already have that reminder.", "Checked for a duplicate reminder")
        database.save_reminder(user_id, action["text"], action.get("time"), action["frequency"])
        return _reply(f"Saved. I'll remind you: {action['text']}.", "Saved the reminder after you confirmed")

    owned = {r["id"] for r in database.get_user_reminders(user_id)}
    if action["id"] not in owned:
        return _reply("That reminder is no longer active.", "Checked your reminders")
    database.deactivate_reminder(action["id"])
    return _reply(f"Cancelled: {action['text']}.", "Cancelled the reminder after you confirmed")
