import { useCallback, useEffect, useState } from "react";
import { getAppointments, saveAppointment, updateAppointment, cancelAppointment } from "./api.js";

const STATUS = {
  saved: "Added by you",
  requested: "Requested, not confirmed",
  confirmed: "Confirmed",
  cancelled: "Cancelled",
};

const today = () => new Date().toLocaleDateString("en-CA");

// With `appointment` it edits that one; otherwise it saves a new one.
export function AppointmentForm({ facility, appointment, onSaved }) {
  const [form, setForm] = useState({
    facility_name: "", facility_address: "", facility_phone: "", ...facility,
    date: appointment?.preferred_date || "",
    time: appointment?.preferred_slot || "",
    notes: appointment?.reason || "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (appointment) {
        await updateAppointment(appointment.ref, { date: form.date, time: form.time, notes: form.notes });
      } else {
        await saveAppointment(form);
      }
      await onSaved();
    } catch (err) {
      setError(err.message || "Could not save.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="reminder-form" onSubmit={submit}>
      {!facility && !appointment && (
        <>
          <input placeholder="Hospital or clinic" required minLength={2} maxLength={150}
            value={form.facility_name} onChange={set("facility_name")} />
          <input placeholder="Phone (optional)" maxLength={60}
            value={form.facility_phone} onChange={set("facility_phone")} />
        </>
      )}
      <input type="date" aria-label="Date" required min={today()} value={form.date} onChange={set("date")} />
      <input type="time" aria-label="Time" value={form.time} onChange={set("time")} />
      <input placeholder="Notes (optional)" maxLength={500} value={form.notes} onChange={set("notes")} />
      <button type="submit" disabled={busy}>{busy ? "Saving..." : "Save"}</button>
      {error && <p className="summary-error" role="alert">{error}</p>}
    </form>
  );
}

function AppointmentsPage({ onBack }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState("");
  const [formKey, setFormKey] = useState(0);

  const load = useCallback(async () => {
    try {
      const data = await getAppointments();
      setItems(data.appointments);
      setError("");
    } catch (err) {
      setError(err.message || "Could not load appointments.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, [load]);

  const cancel = async (ref) => {
    if (!window.confirm("Mark this appointment as cancelled? The hospital is not informed.")) return;
    try {
      await cancelAppointment(ref);
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  const upcoming = (a) => a.status !== "cancelled" && (!a.preferred_date || a.preferred_date >= today());
  const sorted = [...items].sort((a, b) => upcoming(b) - upcoming(a));

  return (
    <div className="reminders-page">
      <div className="reminders-page-header">
        <button className="back-button" onClick={onBack}>← Back</button>
        <h1>Appointments</h1>
      </div>
      <p className="reminder-meta">
        Keep track of visits you have arranged. Saving here does not book anything with the hospital.
      </p>
      <AppointmentForm key={formKey} onSaved={async () => { setFormKey((k) => k + 1); await load(); }} />

      {loading && <div className="summary-loading">Loading...</div>}
      {error && <p className="summary-error" role="alert">{error}</p>}
      {!loading && !error && items.length === 0 && (
        <div className="summary-empty"><p>No appointments yet.</p></div>
      )}

      <div className="reminder-list">
        {sorted.map((a) => (
          <div key={a.ref} className="record-item">
            <p className="reminder-text">{a.facility_name}{a.is_demo ? " (DEMO)" : ""}</p>
            <p className="reminder-meta">
              {a.preferred_date || "No date"} {a.preferred_slot}, {STATUS[a.status] || a.status}
              {!upcoming(a) && a.status !== "cancelled" ? ", past" : ""}
            </p>
            {a.facility_address && <p className="record-description">{a.facility_address}</p>}
            {a.facility_phone && <p className="record-description">Phone: {a.facility_phone}</p>}
            {a.reason && <p className="record-description">{a.reason}</p>}
            {a.status !== "cancelled" && (
              <div className="record-actions">
                {a.status === "saved" && (
                  <button onClick={() => setEditing(editing === a.ref ? "" : a.ref)}>Edit</button>
                )}
                <button className="record-delete" onClick={() => cancel(a.ref)}>Cancel</button>
              </div>
            )}
            {editing === a.ref && (
              <AppointmentForm appointment={a} onSaved={async () => { setEditing(""); await load(); }} />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export default AppointmentsPage;
