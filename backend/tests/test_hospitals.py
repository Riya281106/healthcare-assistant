from datetime import date, timedelta

import pytest

from app.services.integrations import osm_places

PLACE = {"name": "City Hospital", "lat": 19.11, "lon": 72.86, "distance_km": 1.0,
         "address": None, "phone": None, "website": None, "place_id": "node/1"}
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


@pytest.fixture(autouse=True)
def _reset_limit():
    from app.api.routes import hospitals
    hospitals.search_limiter.reset()


def search(client, who, **body):
    return client.post("/api/hospitals/search", headers=who["headers"], json=body)


def save(client, who, **changes):
    body = {"facility_name": "City Hospital", "date": TOMORROW, "time": "10:30", "notes": "SENTINELNOTE"}
    return client.post("/api/appointments", headers=who["headers"], json={**body, **changes})


def test_search_by_position_area_and_name(client, alice, monkeypatch):
    calls = []
    monkeypatch.setattr(osm_places, "search_around", lambda *a, **k: calls.append("near") or [dict(PLACE)])
    monkeypatch.setattr(osm_places, "search_facilities", lambda *a, **k: calls.append("area") or [dict(PLACE)])
    monkeypatch.setattr(osm_places, "search_by_name", lambda *a, **k: calls.append("name") or [])

    body = search(client, alice, lat=19.1, lon=72.8).json()
    assert body["results"][0]["directions_url"].endswith("19.110000,72.860000")
    assert body["verification"].startswith("Not verified") and body["fetched_at"]
    search(client, alice, place="Andheri, Mumbai")
    search(client, alice, name="Lilavati")
    assert calls == ["near", "area", "name"]


@pytest.mark.parametrize("body", [{}, {"lat": 12.9, "lon": 77.5}, {"place": "560001"}])
def test_search_input_is_checked(client, alice, body):
    assert search(client, alice, **body).status_code == 400


def test_map_outage_is_reported_not_faked(client, alice, monkeypatch):
    def down(*a, **k):
        raise osm_places.PlacesUnavailable("x")
    monkeypatch.setattr(osm_places, "search_facilities", down)
    response = search(client, alice, place="Pune")
    assert response.status_code == 503 and "results" not in response.json()


def test_name_search_keeps_only_real_health_places(monkeypatch):
    rows = [
        {"category": "amenity", "type": "hospital", "name": "A", "lat": "19", "lon": "73", "osm_id": 1,
         "address": {"state": "Maharashtra"}},
        {"category": "shop", "type": "bakery", "name": "B", "lat": "19", "lon": "73", "osm_id": 2},
        {"category": "amenity", "type": "hospital", "name": "C", "lat": "15", "lon": "74", "osm_id": 3,
         "address": {"state": "Goa"}},
    ]

    class Reply:
        def raise_for_status(self): pass
        def json(self): return rows

    monkeypatch.setattr(osm_places.requests, "get", lambda *a, **k: Reply())
    found = osm_places.search_by_name("A")
    assert [p["name"] for p in found] == ["A"] and found[0]["distance_km"] is None


def test_booking_link_refuses_private_addresses(client, alice):
    response = client.post("/api/hospitals/booking-link", headers=alice["headers"],
                           json={"website": "http://127.0.0.1/admin"})
    assert response.json()["url"] is None


def test_save_edit_cancel_appointment(client, alice, bob):
    saved = save(client, alice).json()["appointment"]
    assert saved["status"] == "saved"
    url = f"/api/appointments/{saved['ref']}"
    change = {"date": TOMORROW, "time": "11:00", "notes": "new"}

    assert client.put(url, headers=bob["headers"], json=change).status_code == 404
    assert client.post(url + "/cancel", headers=bob["headers"]).status_code == 404
    assert client.put(url, headers=alice["headers"], json=change).json()["appointment"]["preferred_slot"] == "11:00"
    assert client.post(url + "/cancel", headers=alice["headers"]).json()["appointment"]["status"] == "cancelled"
    assert client.put(url, headers=alice["headers"], json=change).status_code == 404


def test_appointment_validation_and_encryption(client, alice):
    from app.core import database
    assert save(client, alice, date="2000-01-01").status_code == 400
    assert save(client, alice, time="25:00").status_code == 422
    assert save(client, alice).status_code == 201
    connection = database.get_connection()
    stored = connection.execute("SELECT reason FROM appointments").fetchone()[0]
    connection.close()
    assert stored.startswith("enc1:")
