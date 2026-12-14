import pytest

from app.services.facilities.specialty import detect_specialty
from app.services.integrations import osm_places


@pytest.mark.parametrize("text,key", [
    ("eye hospital", "eye"), ("nearby dermalogisit", "skin"), ("physcotherpaist near me", "physio"),
    ("physiotherapist in Andheri", "physio"), ("psychotherapist", "mental"),
    ("kidney doctor", "kidney"), ("diabetes clinic", "diabetes"),
])
def test_detects_requested_specialty(text, key):
    assert detect_specialty(text).key == key


def test_general_hospitals_never_fill_a_specialty_list(monkeypatch):
    asked = []
    monkeypatch.setattr(osm_places, "geocode", lambda pin, area: (19.11, 72.86))
    monkeypatch.setattr(osm_places, "_collect", lambda key, *a: asked.append(key) or [])
    osm_places._CACHE.clear()
    assert osm_places.search_facilities("physio", "400093", None) == []
    assert asked == ["physio"]
