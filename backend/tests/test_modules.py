"""Reminder, memory and health-record agents."""

from app.core import database
from app.services.agents import health_record_agent
from app.services.agents.memory_agent import run_memory_agent
from app.services.agents.reminder_agent import run_reminder_agent


def test_reminder_create_list_duplicate_cancel(client, alice):
    uid = str(alice["id"])
    assert "saved" in run_reminder_agent(uid, "remind me to drink water daily at 9 am")["message"]
    assert "already" in run_reminder_agent(uid, "remind me to drink water daily at 9 am")["message"]
    assert "drink water" in run_reminder_agent(uid, "show my reminders")["message"]
    assert "cancelled" in run_reminder_agent(uid, "cancel my reminder to drink water")["message"]
    assert database.get_user_reminders(uid) == []


def test_bare_cancel_does_not_guess_between_reminders(client, alice):
    uid = str(alice["id"])
    database.save_reminder(uid, "one", None, "once")
    database.save_reminder(uid, "two", None, "once")
    assert "could not find" in run_reminder_agent(uid, "cancel my reminder")["message"]
    assert len(database.get_user_reminders(uid)) == 2


def test_weekly_reminder_stays_active_after_firing(client, alice):
    uid = str(alice["id"])
    saved = database.save_reminder(uid, "weekly check", "09:00", "weekly")
    connection = database.get_connection()
    connection.execute("UPDATE reminders SET due_at = '2020-01-01 09:00:00' WHERE id = ?", (saved["id"],))
    connection.commit()
    connection.close()
    assert len(database.get_due_reminders(uid)) == 1
    assert database.get_due_reminders(uid) == []
    assert len(database.get_user_reminders(uid)) == 1


def test_memory_agent_groups_saved_facts(client, alice):
    uid = str(alice["id"])
    assert "do not have" in run_memory_agent(uid)["response"]
    database.save_user_memory(user_id=uid, memory_type="ALLERGY", memory_content="penicillin")
    assert "Allergies:\n- penicillin" in run_memory_agent(uid)["response"]


def test_health_record_agent(client, alice, monkeypatch):
    uid = str(alice["id"])
    monkeypatch.setattr(health_record_agent, "get_ai_response", lambda **k: "summary")
    assert "don't have any" in health_record_agent.run_health_record_agent(uid, "history")["message"]
    database.save_health_record(user_id=uid, record_type="SYMPTOM", record_content="fever")
    assert health_record_agent.run_health_record_agent(uid, "history")["message"] == "summary"
