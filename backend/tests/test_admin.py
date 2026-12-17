from fastapi.testclient import TestClient
from app.main import app


def test_admin_overview_needs_login():
    assert TestClient(app).get("/api/admin/overview").status_code in (401, 403)
