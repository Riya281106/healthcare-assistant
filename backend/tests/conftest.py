import os
import pytest

os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("GROQ_API_KEY", "test-key")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app.core import database
    monkeypatch.setattr(database, "DATABASE_NAME", str(tmp_path / "test.db"))
    database.init_db()

    from fastapi.testclient import TestClient
    from app.main import app
    # skip heavy startup (RAG embedding) in unit tests
    return TestClient(app)


def register(client, email, name="Test User", password="StrongPass123"):
    r = client.post("/api/auth/register", json={"name": name, "email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()["access_token"], r.json()["user"]["id"]
