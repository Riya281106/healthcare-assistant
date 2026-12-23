"""The agent loop, with a scripted fake model (no network)."""

import json
from types import SimpleNamespace

import pytest

from app.core import database, records_db
from app.services.agent import grounding, loop, pending, tools
from app.services.agents import orchestrator
from app.services.rag import bm25, retriever
from app.utils.reminder_time_parser import reschedule_next_due


def call(name, **arguments):
    return SimpleNamespace(id=f"c-{name}", function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))


def say(text="", *calls):
    return SimpleNamespace(content=text, tool_calls=list(calls) or None)


@pytest.fixture(autouse=True)
def no_vector_store(monkeypatch):
    monkeypatch.setattr(retriever, "search_documents", lambda *a, **k: [])


@pytest.fixture()
def model(monkeypatch):
    """Queue the model's turns; every request it receives is kept for inspection."""
    script, seen = [], []

    def fake(messages, schemas, choice="auto"):
        seen.append([dict(m) for m in messages])
        return script.pop(0)

    monkeypatch.setattr(loop, "generate_with_tools", fake)
    monkeypatch.setenv("AGENT_MODE", "1")
    return SimpleNamespace(script=script, seen=seen)


def test_answer_cites_only_real_sources(client, alice, model):
    model.script.append(say("Rest and drink fluids for a fever [1]. Also this [9]."))
    result = orchestrator.orchestrate("what helps with a fever", user_id=str(alice["id"]))
    assert result["agent"] == "HEALTH_AGENT"
    assert result["rag_used"] and len(result["sources"]) == 1
    assert "[9]" not in result["response"]


def test_emergency_never_reaches_the_model(client, alice, model):
    result = orchestrator.orchestrate("I have severe chest pain and can't breathe", user_id=str(alice["id"]))
    assert result["agent"] != "HEALTH_AGENT"
    assert model.seen == []


def test_reminder_is_saved_only_after_yes(client, alice, model):
    uid = str(alice["id"])
    model.script += [
        say("", call("propose_reminder", text="Take vitamin D", time="08:00", frequency="daily")),
        say("Shall I save it?"),
    ]
    first = orchestrator.orchestrate("remind me to take vitamin D at 8am daily", user_id=uid)
    assert first["quick_replies"] == ["Yes", "No"]
    assert database.get_user_reminders(uid) == []
    orchestrator.orchestrate("yes", user_id=uid)
    assert [r["reminder_text"] for r in database.get_user_reminders(uid)] == ["Take vitamin D"]


def test_no_or_another_message_drops_the_proposal(client, alice):
    uid = str(alice["id"])
    action = {"type": "create_reminder", "text": "x", "time": "09:00", "frequency": "once"}
    pending.store(uid, action)
    assert "nothing was changed" in pending.handle(uid, "no")["response"]
    pending.store(uid, action)
    assert pending.handle(uid, "what is a fever?") is None
    assert pending.handle(uid, "yes") is None
    assert database.get_user_reminders(uid) == []


def test_records_search_is_limited_to_the_owner(client, alice, bob):
    for account, text in ((alice, "Haemoglobin 11.2 low"), (bob, "Haemoglobin 15.0 normal")):
        records_db.add_record(account["id"], "lab_report", "CBC", "", "a.txt", "text/plain",
                              text.encode(), text)
    context = tools.Context(alice["id"], "en")
    found = tools.run(context, "search_my_records", {"query": "haemoglobin"})
    assert "11.2" in found and "15.0" not in found


def test_model_cannot_pick_another_user(client, alice):
    context = tools.Context(alice["id"], "en")
    assert "not valid" in tools.run(context, "list_my_reminders", {"user_id": "999"})


def test_falls_back_to_rules_when_the_model_fails(client, alice, monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "1")

    def broken(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(loop, "generate_with_tools", broken)
    assert loop.run_agent("hello", [], str(alice["id"]), "en") is None


def test_step_limit(client, alice, model):
    model.script += [say("", call("list_my_reminders"))] * loop.MAX_STEPS
    assert loop.run_agent("loop", [], str(alice["id"]), "en") is None
    assert len(model.seen) == loop.MAX_STEPS


def test_invented_dose_is_removed():
    answer, _, notes = grounding.check("Rest well. Take 650 mg every time.", [], ["rest and fluids"])
    assert "650" not in answer and "Rest well." in answer and notes


def test_dose_present_in_a_source_is_kept():
    answer, _, notes = grounding.check("The label says 5 ml.", [], ["Dose: 5 ml"])
    assert "5 ml" in answer and not notes


def test_keyword_search_needs_more_than_a_stray_word():
    documents = ["fever and chills in adults", "how to sleep better"]
    assert bm25.search("fever chills", documents)[0][0] == 0
    assert bm25.search("cricket match score fever", documents) == []


def test_keyword_retrieval_works_without_vectors():
    chunks = retriever.retrieve("what are signs of dehydration")
    assert chunks and any("dehydration" in c["title"].lower() for c in chunks)


def test_missed_daily_reminder_moves_to_the_future():
    from datetime import datetime
    assert reschedule_next_due("2020-01-01 08:00:00", "daily") > datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    assert reschedule_next_due("2020-01-01 08:00:00", "weekly") > datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def test_model_down_shows_the_source_passage(client, alice, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(loop, "generate_with_tools", broken)
    result = loop.run_agent("what are the warning signs of dengue", [], str(alice["id"]), "en")
    assert result["sources"][0]["url"].startswith("https://www.who.int/")
    assert "word for word" in result["response"]


@pytest.mark.parametrize("question, title", [
    ("loose motions since morning", "Diarrhoea"),
    ("my haemoglobin is low", "Anaemia"),
])
def test_everyday_wording_finds_the_topic(question, title):
    assert retriever.retrieve(question)[0]["title"] == title


def test_symptom_messages_keep_a_recordable_intent(client, alice, model):
    model.script.append(say("Rest and drink fluids."))
    result = orchestrator.orchestrate("I have a mild headache", user_id=str(alice["id"]))
    assert result["intent"] in ("SYMPTOM", "SELF_CARE", "URGENT")


def test_old_ai_answers_are_not_read_back_as_the_users_record(client, alice):
    uid = str(alice["id"])
    database.save_health_record(user_id=uid, record_type="SYMPTOM",
                                record_content="Original User Message:\nfever\n\nAI Response:\ndrink water")
    found = tools.run(tools.Context(uid, "en"), "search_my_records", {"query": "latest report"})
    assert "fever" in found and "drink water" not in found
    assert "not a medical report" in found


def test_reminder_ids_are_not_shown(client, alice, model):
    model.script.append(say("You have one reminder: id 20 – Take vitamin D."))
    result = loop.run_agent("show my reminders", [], str(alice["id"]), "en")
    assert "id 20" not in result["response"] and "Take vitamin D" in result["response"]
