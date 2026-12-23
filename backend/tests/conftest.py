"""
Shared test setup.

* Fake secrets are set BEFORE the app is imported (the app refuses to start
  without SECRET_KEY / GROQ_API_KEY).
* Every test gets a fresh temporary SQLite database; your real healthcare.db
  is never touched.
* The LLM is replaced with a stub, so tests need no API key and no network.
"""

import os
import sys

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("GROQ_API_KEY", "test-key")
os.environ["ADMIN_EMAILS"] = "admin@example.com"
# The sandbox demo hospital is off in tests unless a test turns it on.
os.environ["DEMO_PARTNER_ENABLED"] = "0"
# The agent loop calls the model; tests that need it switch it on with a fake model.
os.environ["AGENT_MODE"] = "0"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _clear_mail_outbox():
    from app.core.mailer import OUTBOX
    OUTBOX.clear()
    yield


@pytest.fixture(autouse=True)
def _clear_osm_cache():
    # The free-map search caches answers for 10 minutes; tests must not see each other's.
    import app.services.integrations.osm_places as osm_places
    osm_places._CACHE.clear()
    osm_places._geocode_cached.cache_clear()
    yield


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import app.core.database as database
    monkeypatch.setattr(database, "DATABASE_NAME", str(tmp_path / "test.db"))
    database.init_db()

    import app.main as main
    main.chat_limiter.reset()
    main.emergency_limiter.reset()
    from app.api.routes import auth as auth_routes
    auth_routes.reset_limiters()

    # Stub the AI so non-emergency chats never hit the network.
    def fake_orchestrate(message, history=None, user_id=None, ui_language=None):
        return {
            "response": "stub answer",
            "intent": "GENERAL",
            "urgency_tier": "general",
            "agent": "GENERAL_AGENT",
            "next_action": "GENERAL_AGENT",
            "rag_used": False,
            "sources": [],
        }
    monkeypatch.setattr(main, "orchestrate", fake_orchestrate)

    # No `with` block on purpose: skips the startup event (which loads the
    # vector store and would try to download an embedding model).
    return TestClient(main.app)


def register(client, name, email, password="Sturdy-Pass-42"):
    response = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    return {
        "id": data["user"]["id"],
        "headers": {"Authorization": f"Bearer {data['access_token']}"},
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "email": email,
        "password": password,
    }


def last_mail_token(to, key):
    """Pull the one-time token out of the most recent development email sent to `to`."""
    from app.core.mailer import OUTBOX
    for mail in reversed(OUTBOX):
        if mail["to"] == to and key in mail["body"]:
            return mail["body"].split(key + "=")[1].split()[0]
    raise AssertionError(f"no mail with {key} sent to {to}")


@pytest.fixture()
def alice(client):
    return register(client, "Alice", "alice@example.com")


@pytest.fixture()
def bob(client):
    return register(client, "Bob", "bob@example.com")


@pytest.fixture()
def admin(client):
    # ADMIN_EMAILS only grants the admin role once the address is verified.
    account = register(client, "Admin", "admin@example.com")
    token = last_mail_token("admin@example.com", "verify_token")
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    return account
