"""Hospital Locator search and manually saved appointments (Phase 9)."""

import re
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.api.deps import get_current_user
from app.core.database import create_appointment
from app.core.rate_limit import RateLimiter
from app.services.facilities.maharashtra import in_maharashtra_box, is_maharashtra_pin
from app.services.facilities.specialty import SPECIALTIES
from app.services.integrations import osm_places
from app.services.integrations.google_places import PlacesUnavailable

router = APIRouter(prefix="/api", tags=["Facilities"])

# The free map servers are shared by everyone, so keep each user's searches modest.
search_limiter = RateLimiter(max_calls=10, window_seconds=60)


class SearchRequest(BaseModel):
    # Sent in the body, not the URL, so a person's position does not land in access logs.
    name: str = Field("", max_length=80)
    area: str = Field("", max_length=80)
    pin: str = Field("", pattern=r"^(\d{6})?$")
    specialty: str = "general"
    lat: Optional[float] = None
    lon: Optional[float] = None


def _safe_name(name: str) -> str:
    """Drop quotes, backslashes and regex symbols so a name cannot change the map query."""
    return " ".join(re.sub(r'["\\^$.*+?()\[\]{}|;<>]', " ", name).split())


def _matches(place: dict, name: str) -> bool:
    return name.lower() in place["name"].lower()


def _search(req: SearchRequest) -> list:
    name, area = _safe_name(req.name), req.area.strip()
    here = req.lat is not None and req.lon is not None

    if here:
        if not in_maharashtra_box(req.lat, req.lon):
            raise osm_places.OutsideMaharashtra("current location")
        origin = (req.lat, req.lon)
    elif area or req.pin:
        if req.pin and not is_maharashtra_pin(req.pin):
            raise osm_places.OutsideMaharashtra(req.pin)
        origin = osm_places.geocode(req.pin or None, area or None)
    elif name:
        origin = None
    else:
        raise HTTPException(422, "Enter a hospital name, area or PIN code, or use your location.")

    if name and origin:
        lat, lon = origin
        query = (
            f'[out:json][timeout:20];nwr(around:25000,{lat:.6f},{lon:.6f})'
            f'["amenity"~"^(hospital|clinic|doctors|dentist)$"]["name"~"{name}",i];out center 60;'
        )
        return osm_places.parse_elements(osm_places._run_overpass(query), lat, lon)[:10]

    if name:
        try:
            resp = osm_places.requests.get(
                osm_places.NOMINATIM_URL,
                params={"q": f"{name}, Maharashtra", "format": "jsonv2", "limit": 10,
                        "countrycodes": "in", "addressdetails": 1, "extratags": 1},
                headers={"User-Agent": osm_places.USER_AGENT},
                timeout=osm_places.GEOCODE_TIMEOUT,
            )
            resp.raise_for_status()
            found = osm_places.parse_nominatim_results(resp.json(), 19.076, 72.877)
        except (osm_places.requests.RequestException, ValueError) as exc:
            raise PlacesUnavailable("name search failed") from exc
        found = [p for p in found if _matches(p, name) and in_maharashtra_box(p["lat"], p["lon"])]
        return [{**p, "distance_km": None} for p in found]

    lat, lon = origin
    if not here:
        return osm_places.search_facilities(req.specialty, req.pin or None, area or None)
    places = osm_places._collect(req.specialty, lat, lon, False, 10,
                                 osm_places.time.monotonic() + osm_places.SEARCH_BUDGET_SECONDS)
    return places[:10]


@router.post("/facilities/search")
def facility_search(req: SearchRequest, current_user=Depends(get_current_user)):
    if req.specialty not in SPECIALTIES:
        raise HTTPException(422, "Unknown speciality.")
    if not search_limiter.allow(str(current_user["id"])):
        raise HTTPException(429, "Too many searches. Please wait a minute.")
    try:
        places = _search(req)
    except osm_places.OutsideMaharashtra:
        raise HTTPException(422, "Hospital search currently covers Maharashtra only.")
    except osm_places.LocationNotFound:
        raise HTTPException(404, "That area or PIN code was not found on the map.")
    except PlacesUnavailable:
        raise HTTPException(503, "The map service is not responding. Please try again shortly. "
                                 "In an emergency call 108.")
    return {
        "facilities": places,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": osm_places.SOURCE_LABEL,
    }


class SavedAppointment(BaseModel):
    """An appointment the person arranged themselves. It is a note, not a booking."""
    facility_name: str = Field(..., min_length=2, max_length=150)
    preferred_date: date
    preferred_slot: str = Field("", max_length=40)
    reason: str = Field("", max_length=300)
    facility_phone: str = Field("", max_length=60)
    facility_address: str = Field("", max_length=250)

    @field_validator("preferred_date")
    @classmethod
    def not_past(cls, value):
        if value < date.today():
            raise ValueError("The date cannot be in the past.")
        return value


@router.post("/appointments/saved", status_code=201)
def save_appointment(req: SavedAppointment, current_user=Depends(get_current_user)):
    data = req.model_dump()
    data["preferred_date"] = req.preferred_date.isoformat()
    data.update(patient_name=current_user["name"], patient_phone="", facility_source="Added by you")
    return {"appointment": create_appointment(str(current_user["id"]), data, status="saved")}
