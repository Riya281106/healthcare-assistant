"""Hospital locator and the user's own appointment notes.

Facility data comes live from OpenStreetMap. Nothing here invents a hospital, a phone
number or a booking confirmation.
"""

from datetime import date, datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.core.database import create_appointment, update_saved_appointment
from app.core.rate_limit import RateLimiter
from app.services.facilities.booking_finder import find_booking_link
from app.services.facilities.links import directions_url
from app.services.facilities.maharashtra import OUTSIDE_MESSAGE, in_maharashtra_box, is_maharashtra_pin
from app.services.integrations import osm_places

router = APIRouter(prefix="/api", tags=["Hospitals and appointments"])

# The free map services ask for light use.
search_limiter = RateLimiter(max_calls=10, window_seconds=60)

VERIFICATION = (
    "Not verified. Community-edited map data that may be incomplete or out of date. "
    "Call the facility before you go. In an emergency call 108 or 112."
)

SpecialtyKey = Literal["general", "eye", "dental", "skin", "ent", "heart", "ortho", "child", "women"]


class SearchRequest(BaseModel):
    place: str = Field("", max_length=80)        # city, area or PIN code
    name: str = Field("", max_length=80)         # hospital name
    specialty: SpecialtyKey = "general"
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)


class BookingRequest(BaseModel):
    website: str = Field(min_length=8, max_length=300)


class AppointmentChanges(BaseModel):
    date: date
    time: str = Field("", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    notes: str = Field("", max_length=500)


class NewAppointment(AppointmentChanges):
    facility_name: str = Field(min_length=2, max_length=150)
    facility_address: str = Field("", max_length=250)
    facility_phone: str = Field("", max_length=60)


def _limit(user):
    if not search_limiter.allow(str(user["id"])):
        raise HTTPException(429, "Too many searches. Please wait a minute.")


@router.post("/hospitals/search")
def search(payload: SearchRequest, user=Depends(get_current_user)):
    place, name = payload.place.strip(), payload.name.strip()
    position = (payload.lat, payload.lon) if payload.lat is not None and payload.lon is not None else None

    if position and not in_maharashtra_box(*position):
        raise HTTPException(400, OUTSIDE_MESSAGE)
    if not (position or place or name):
        raise HTTPException(400, "Enter a city, area, PIN code or hospital name, or share your location.")

    pin = place if place.isdigit() else None
    if pin and not is_maharashtra_pin(pin):
        raise HTTPException(400, OUTSIDE_MESSAGE)

    _limit(user)
    try:
        if name:
            query = f"{name}, {place}" if place else name
            found = osm_places.search_by_name(query, *(position or (None, None)))
        elif position:
            found = osm_places.search_around(payload.specialty, *position)
        else:
            found = osm_places.search_facilities(payload.specialty, pin, None if pin else place)
    except osm_places.OutsideMaharashtra:
        raise HTTPException(400, OUTSIDE_MESSAGE)
    except osm_places.LocationNotFound:
        raise HTTPException(404, "That place was not found. Try a PIN code or add the city name.")
    except osm_places.PlacesUnavailable:
        raise HTTPException(503, "The map service is not responding. Please try again in a minute.")

    return {
        "results": [{**p, "directions_url": directions_url(p)} for p in found],
        "source": osm_places.SOURCE_LABEL,
        "verification": VERIFICATION,
        # Repeat searches are cached, so the data can be a few minutes older than this.
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/hospitals/booking-link")
def booking_link(payload: BookingRequest, user=Depends(get_current_user)):
    """Look for a booking page on the facility's own website (private addresses are refused)."""
    _limit(user)
    info = find_booking_link(payload.website)
    return {"status": info.status, "url": info.url, "provider_host": info.provider_host}


@router.post("/appointments", status_code=201)
def save_appointment(payload: NewAppointment, user=Depends(get_current_user)):
    """A note of a visit the user arranged. It does NOT book anything."""
    if payload.date < date.today():
        raise HTTPException(400, "The date cannot be in the past.")
    name = payload.facility_name.strip()
    if len(name) < 2:
        raise HTTPException(400, "Enter the hospital or clinic name.")

    saved = create_appointment(str(user["id"]), {
        "facility_name": name,
        "facility_address": payload.facility_address.strip(),
        "facility_phone": payload.facility_phone.strip(),
        "facility_source": "Added by you",
        "patient_name": user.get("name") or "",
        "patient_phone": "",
        "preferred_date": payload.date.isoformat(),
        "preferred_slot": payload.time,
        "reason": payload.notes.strip(),
    }, status="saved")
    return {"appointment": saved}


@router.put("/appointments/{ref}")
def edit_appointment(ref: str, payload: AppointmentChanges, user=Depends(get_current_user)):
    updated = update_saved_appointment(
        str(user["id"]), ref, payload.date.isoformat(), payload.time, payload.notes.strip()
    )
    if not updated:
        raise HTTPException(404, "Only appointments you added yourself can be edited.")
    return {"appointment": updated}
