import { useEffect, useState } from "react";
import { searchFacilities, saveAppointment, cancelAppointment, getAppointments } from "./api.js";

const SPECIALTIES = {
  general: "General hospital", eye: "Eye", dental: "Dental", skin: "Skin", ent: "ENT",
  physio: "Physiotherapy", neuro: "Brain and nerves", kidney: "Kidney and urinary", stomach: "Stomach and liver", lung: "Chest and lungs", diabetes: "Diabetes and thyroid", cancer: "Cancer", mental: "Mental health", heart: "Heart", ortho: "Bone and joint", child: "Child care", women: "Women's health",
};
const EMPTY = { facility_name: "", preferred_date: "", preferred_slot: "", reason: "", facility_phone: "", facility_address: "" };
const webUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : null);

function mapUrl({ lat, lon }) {
  const d = 0.006;
  return `https://www.openstreetmap.org/export/embed.html?bbox=${lon - d},${lat - d},${lon + d},${lat + d}&marker=${lat},${lon}`;
}

export default function HospitalPage({ onBack }) {
  const [query, setQuery] = useState({ name: "", area: "", pin: "", specialty: "general" });
  const [results, setResults] = useState(null);
  const [selected, setSelected] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [appointments, setAppointments] = useState([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const loadAppointments = () =>
    getAppointments().then((d) => setAppointments(d.appointments)).catch((e) => setMessage(e.message));

  useEffect(() => { loadAppointments(); }, []);

  async function run(body) {
    setBusy(true); setMessage(""); setSelected(null); setResults(null);
    try {
      setResults(await searchFacilities(body));
    } catch (e) {
      setMessage(e.message);
    } finally {
      setBusy(false);
    }
  }

  function useMyLocation() {
    if (!navigator.geolocation) return setMessage("This browser cannot share a location.");
    navigator.geolocation.getCurrentPosition(
      (p) => run({ ...query, area: "", pin: "", lat: p.coords.latitude, lon: p.coords.longitude }),
      () => setMessage("Location was not shared. Enter an area or PIN code instead."),
    );
  }

  async function submitAppointment(e) {
    e.preventDefault();
    try {
      await saveAppointment(form);
      setForm(EMPTY);
      setMessage("Saved to your list. This does not book it, so please confirm with the facility.");
      loadAppointments();
    } catch (err) {
      setMessage(err.message);
    }
  }

  async function cancel(ref) {
    try {
      await cancelAppointment(ref);
      loadAppointments();
    } catch (err) {
      setMessage(err.message);
    }
  }

  const field = (state, set, key, label, extra = {}) => (
    <label>{label}
      <input value={state[key]} onChange={(e) => set({ ...state, [key]: e.target.value })} {...extra} />
    </label>
  );

  return (
    <div className="hospital-page">
      <button onClick={onBack}>← Back</button>
      <h2>Hospital Locator</h2>
      <p>In an emergency, call 108. Search covers Maharashtra.</p>

      <form onSubmit={(e) => { e.preventDefault(); run(query); }}>
        {field(query, setQuery, "name", "Hospital name")}
        {field(query, setQuery, "area", "City or area")}
        {field(query, setQuery, "pin", "PIN code", { inputMode: "numeric", pattern: "\\d{6}" })}
        <label>Speciality
          <select value={query.specialty} onChange={(e) => setQuery({ ...query, specialty: e.target.value })}>
            {Object.entries(SPECIALTIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <button disabled={busy}>{busy ? "Searching…" : "Search"}</button>
        <button type="button" disabled={busy} onClick={useMyLocation}>Use my location</button>
      </form>

      {message && <p role="status">{message}</p>}
      {results && (
        <>
          <p>
            {results.facilities.length ? `${results.facilities.length} found.` : "No matches. Try a wider area."}{" "}
            Source: {results.source}. Fetched {new Date(results.checked_at).toLocaleString()} (may be reused for
            10 minutes). Not verified by us, so call before visiting.
          </p>
          {selected && <iframe title={`Map of ${selected.name}`} src={mapUrl(selected)} />}
          <ul>
            {results.facilities.map((f) => (
              <li key={f.place_id}>
                <strong>{f.name}</strong>
                <div>{f.address || "Address not listed"}{f.distance_km != null && ` · ${f.distance_km} km (straight line)`}</div>
                <div>{f.phone ? <a href={`tel:${f.phone.split(";")[0].replace(/[^+\d]/g, "")}`}>{f.phone}</a> : "Phone not listed"}</div>
                {f.specialty_match === false && <div>General hospital: speciality not confirmed</div>}
                <button onClick={() => setSelected(f)}>Show map</button>{" "}
                <a href={`https://www.google.com/maps/dir/?api=1&destination=${f.lat},${f.lon}`} target="_blank" rel="noopener noreferrer">Directions</a>{" "}
                {webUrl(f.website) && <a href={f.website} target="_blank" rel="noopener noreferrer">Website</a>}{" "}
                <button onClick={() => setForm({ ...EMPTY, facility_name: f.name, facility_phone: f.phone || "", facility_address: f.address || "" })}>
                  Add to appointments
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      <h3>Save an appointment</h3>
      <form onSubmit={submitAppointment}>
        {field(form, setForm, "facility_name", "Facility", { required: true, minLength: 2 })}
        {field(form, setForm, "preferred_date", "Date", { type: "date", required: true })}
        {field(form, setForm, "preferred_slot", "Time", { type: "time" })}
        {field(form, setForm, "reason", "Note")}
        <button>Save</button>
      </form>

      <h3>My appointments</h3>
      {appointments.length === 0 && <p>No appointments yet.</p>}
      <ul>
        {appointments.map((a) => (
          <li key={a.ref}>
            <strong>{a.facility_name}</strong> · {a.preferred_date || "No date"} {a.preferred_slot} · {a.status}
            {a.status !== "cancelled" && <button onClick={() => cancel(a.ref)}>Cancel</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
