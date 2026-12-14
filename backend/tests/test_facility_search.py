from datetime import date, timedelta

import pytest

from app.api.routes import facilities
from app.services.integrations import osm_places


@pytest.fixture()
def auth(client):
    client.post("/api/auth/register", json={"name": "Test User", "email": "t@example.com", "password": "Str0ng!Passw0rd#1"})
    res = client.post("/api/auth/login", json={"email": "t@example.com", "password": "Str0ng!Passw0rd#1"})
    facilities.search_limiter.reset()
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_search_needs_login(client):
    assert client.post("/api/facilities/search", json={"area": "Pune"}).status_code == 401


def test_name_search_strips_query_symbols(client, auth, monkeypatch):
    seen = []
    monkeypatch.setattr(osm_places, "geocode", lambda pin, area: (19.0, 72.8))
    monkeypatch.setattr(osm_places, "_run_overpass", lambda q: seen.append(q) or [
        {"type": "node", "id": 1, "lat": 19.01, "lon": 72.81, "tags": {"name": "City Care", "amenity": "hospital"}}])
    res = client.post("/api/facilities/search", json={"area": "Dadar", "name": 'City"];out;'}, headers=auth)
    assert res.status_code == 200 and res.json()["facilities"][0]["phone"] is None
    assert '"City out"' in seen[0]


def test_outside_state_and_empty_search_rejected(client, auth):
    for body in ({"lat": 28.6, "lon": 77.2}, {}):
        assert client.post("/api/facilities/search", json=body, headers=auth).status_code == 422


def test_save_and_cancel_appointment(client, auth):
    day = (date.today() + timedelta(days=3)).isoformat()
    res = client.post("/api/appointments/saved", json={"facility_name": "City Care", "preferred_date": day}, headers=auth)
    assert res.status_code == 201 and res.json()["appointment"]["status"] == "saved"
    ref = res.json()["appointment"]["ref"]
    cancelled = client.post(f"/api/appointments/{ref}/cancel", headers=auth)
    assert cancelled.json()["appointment"]["status"] == "cancelled"


def test_past_date_rejected(client, auth):
    res = client.post("/api/appointments/saved", json={"facility_name": "City Care", "preferred_date": "2000-01-01"}, headers=auth)
    assert res.status_code == 422
