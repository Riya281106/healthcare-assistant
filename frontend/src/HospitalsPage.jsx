import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { searchHospitals, findBookingPage } from "./api.js";
import { AppointmentForm } from "./AppointmentsPage.jsx";

const SPECIALTIES = {
  general: "General hospital", eye: "Eye care", dental: "Dentistry", skin: "Skin care",
  ent: "Ear, nose, throat", heart: "Heart care", ortho: "Bone and joint",
  child: "Child care", women: "Women's health",
};

function HospitalMap({ places }) {
  const holder = useRef(null);

  useEffect(() => {
    const map = L.map(holder.current);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "© OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);
    const points = places.map((place) => {
      // textContent, never HTML: names come from public map data.
      const label = document.createElement("span");
      label.textContent = place.name;
      L.circleMarker([place.lat, place.lon], { radius: 8 }).bindPopup(label).addTo(map);
      return [place.lat, place.lon];
    });
    map.fitBounds(points, { padding: [30, 30], maxZoom: 15 });
    return () => map.remove();
  }, [places]);

  return <div ref={holder} className="hospital-map" aria-label="Map of the results" />;
}

function Hospital({ place }) {
  const [booking, setBooking] = useState(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  const lookForBooking = async () => {
    setBooking({ status: "searching" });
    try {
      setBooking(await findBookingPage(place.website));
    } catch (err) {
      setBooking(null);
      setMessage(err.message);
    }
  };

  return (
    <div className="record-item">
      <p className="reminder-text">{place.name}</p>
      <p className="reminder-meta">
        {place.distance_km != null && `${place.distance_km} km away, `}
        {place.place_type}
        {place.specialty_match === false && " (speciality not confirmed in map data)"}
      </p>
      <p className="record-description">{place.address || "Address not listed"}</p>
      <p className="record-description">
        {place.phone ? <>Phone: {place.phone}</> : "Phone not listed"}
      </p>

      <div className="record-actions">
        {place.directions_url && <a href={place.directions_url} target="_blank" rel="noreferrer">Directions</a>}
        {place.phone && <a href={`tel:${place.phone.split(";")[0].replace(/[^\d+]/g, "")}`}>Call</a>}
        {place.website && <a href={place.website} target="_blank" rel="noreferrer">Website</a>}
        {place.website && !booking && <button onClick={lookForBooking}>Find booking page</button>}
        {booking?.url && <a href={booking.url} target="_blank" rel="noreferrer">Booking page</a>}
        <button onClick={() => setSaving(!saving)}>Save appointment</button>
      </div>

      {booking?.status === "searching" && <p className="reminder-meta">Checking the website...</p>}
      {booking && !booking.url && booking.status !== "searching" && (
        <p className="reminder-meta">No booking page found. Please call or visit the website.</p>
      )}
      {booking?.provider_host && <p className="reminder-meta">Booking is handled by {booking.provider_host}.</p>}
      {message && <p className="record-notice" role="status">{message}</p>}

      {saving && (
        <AppointmentForm
          facility={{ facility_name: place.name, facility_address: place.address || "", facility_phone: place.phone || "" }}
          onSaved={() => {
            setSaving(false);
            setMessage("Saved under Appointments. This does not book the visit.");
          }}
        />
      )}
    </div>
  );
}

function HospitalsPage({ onBack }) {
  const [form, setForm] = useState({ place: "", name: "", specialty: "general" });
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const run = async (position) => {
    setLoading(true);
    setError("");
    setData(null);
    try {
      setData(await searchHospitals({ ...form, ...position }));
    } catch (err) {
      setError(err.message || "Search failed.");
    } finally {
      setLoading(false);
    }
  };

  const nearMe = () => {
    setError("");
    if (!navigator.geolocation) return setError("Your browser cannot share a location.");
    setLoading(true);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => run({ place: "", lat: coords.latitude, lon: coords.longitude }),
      () => {
        setLoading(false);
        setError("Location was not shared. Enter a city, area or PIN code instead.");
      },
      { timeout: 10000 }
    );
  };

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  return (
    <div className="reminders-page">
      <div className="reminders-page-header">
        <button className="back-button" onClick={onBack}>← Back</button>
        <h1>Find Hospitals</h1>
      </div>

      <form className="reminder-form" onSubmit={(e) => { e.preventDefault(); run(); }}>
        <input placeholder="City, area or PIN code" maxLength={80} value={form.place} onChange={set("place")} />
        <input placeholder="Hospital name (optional)" maxLength={80} value={form.name} onChange={set("name")} />
        <select aria-label="Speciality" value={form.specialty} onChange={set("specialty")} disabled={!!form.name}>
          {Object.entries(SPECIALTIES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <button type="submit" disabled={loading}>Search</button>
        <button type="button" disabled={loading} onClick={nearMe}>Use my location</button>
      </form>
      <p className="reminder-meta">Maharashtra only. Your location is used for this search and is not saved.</p>

      {loading && <div className="summary-loading">Searching. This can take up to 30 seconds...</div>}
      {error && <p className="summary-error" role="alert">{error}</p>}
      {data && (
        <>
          <p className="reminder-meta">
            Source: {data.source}. Checked {new Date(data.fetched_at).toLocaleString()}. {data.verification}
          </p>
          {data.results.length === 0 && (
            <div className="summary-empty"><p>Nothing found. Try a nearby area or another speciality.</p></div>
          )}
          {data.results.length > 0 && <HospitalMap places={data.results} />}
          <div className="reminder-list">
            {data.results.map((place) => <Hospital key={place.place_id} place={place} />)}
          </div>
        </>
      )}
    </div>
  );
}

export default HospitalsPage;
