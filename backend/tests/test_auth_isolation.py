import pytest
from tests.conftest import register


@pytest.mark.parametrize("method,path", [
    ("get", "/api/health-records"),
    ("get", "/api/symptoms"),
    ("get", "/api/chat/history"),
    ("post", "/api/chat"),
])
def test_endpoints_require_authentication(client, method, path):
    kwargs = {"json": {"message": "hi"}} if method == "post" else {}
    r = getattr(client, method)(path, **kwargs)
    assert r.status_code == 401


def test_client_cannot_choose_user_id(client):
    token_a, id_a = register(client, "a@example.com")
    token_b, id_b = register(client, "b@example.com")

    from app.core.database import save_message
    save_message(user_id=str(id_a), role="user", message="private message of A")

    # B asks for A's history by passing A's id: must be ignored
    r = client.get(f"/api/chat/history?user_id={id_a}", headers={"Authorization": f"Bearer {token_b}"})
    assert r.status_code == 200
    assert "private message of A" not in str(r.json())

    r = client.get("/api/chat/history", headers={"Authorization": f"Bearer {token_a}"})
    assert "private message of A" in str(r.json())


def test_register_normalises_email_so_login_works(client):
    r = client.post("/api/auth/register", json={"name": "Mixed", "email": "Mixed.Case@Example.com", "password": "StrongPass123"})
    assert r.status_code == 201
    r = client.post("/api/auth/login", json={"email": "Mixed.Case@Example.com", "password": "StrongPass123"})
    assert r.status_code == 200
