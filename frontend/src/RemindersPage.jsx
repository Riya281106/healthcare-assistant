import { useEffect, useState } from "react";
import { apiRequest, getReminders } from "./api.js";

async function createReminder(reminderText, reminderTime, frequency) {
  return apiRequest("/reminders", {
    method: "POST",
    body: JSON.stringify({
      reminder_text: reminderText,
      reminder_time: reminderTime || null,
      frequency: frequency || "once",
    }),
  });
}

async function cancelReminder(reminderId) {
  return apiRequest(`/reminders/${reminderId}`, { method: "DELETE" });
}

function RemindersPage({ onBack }) {
  const [reminders, setReminders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [reminderText, setReminderText] = useState("");
  const [reminderTime, setReminderTime] = useState("");
  const [frequency, setFrequency] = useState("once");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");

  const loadReminders = async () => {
    try {
      const data = await getReminders();
      setReminders(data.reminders || []);
    } catch (err) {
      setError(err.message || "Failed to load reminders.");
    } finally {
      setLoading(false);
    }
  };

  // Used by the Retry/Refresh buttons; the first load starts with loading=true already.
  const reload = () => {
    setLoading(true);
    setError("");
    loadReminders();
  };

  // Deferred one tick so the effect itself does not set state synchronously.
  useEffect(() => {
    const timer = setTimeout(loadReminders, 0);
    return () => clearTimeout(timer);
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();

    if (!reminderText.trim()) return;

    setSubmitting(true);
    setFormError("");

    try {
      await createReminder(reminderText.trim(), reminderTime.trim(), frequency);
      setReminderText("");
      setReminderTime("");
      setFrequency("once");
      await loadReminders();
    } catch (err) {
      setFormError(err.message || "Failed to create reminder.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async (reminderId) => {
    try {
      await cancelReminder(reminderId);
      await loadReminders();
    } catch (err) {
      setError(err.message || "Failed to cancel reminder.");
    }
  };

  return (
    <div className="reminders-page">
      <div className="reminders-page-header">
        <button className="back-button" onClick={onBack}>← Back</button>
        <h1>Reminders</h1>
      </div>

      <form className="reminder-form" onSubmit={handleCreate}>
        <input
          type="text"
          placeholder="e.g. Take medicine"
          value={reminderText}
          onChange={(e) => setReminderText(e.target.value)}
        />
        <input
          type="time"
          aria-label="Time"
          value={reminderTime}
          onChange={(e) => setReminderTime(e.target.value)}
        />
        <select value={frequency} onChange={(e) => setFrequency(e.target.value)}>
          <option value="once">Once</option>
          <option value="daily">Daily</option>
          <option value="weekly">Weekly</option>
        </select>
        <button type="submit" disabled={submitting}>
          {submitting ? "Adding..." : "Add Reminder"}
        </button>
      </form>

      <p className="reminder-meta">Reminders pop up while this app is open in your browser.</p>
      {window.Notification?.permission === "default" && (
        <button onClick={() => Notification.requestPermission()}>Also show desktop notifications</button>
      )}

      {formError && <p className="summary-error">{formError}</p>}

      {loading && <div className="summary-loading">Loading reminders...</div>}

      {!loading && error && (
        <div className="summary-error">
          <p>{error}</p>
          <button onClick={reload}>Retry</button>
        </div>
      )}

      {!loading && !error && reminders.length === 0 && (
        <div className="summary-empty">
          <p>No active reminders. Add one above.</p>
        </div>
      )}

      {!loading && !error && reminders.length > 0 && (
        <div className="reminder-list">
          {reminders.map((reminder) => (
            <div key={reminder.id} className="reminder-item">
              <div>
                <p className="reminder-text">{reminder.reminder_text}</p>
                <p className="reminder-meta">
                  {reminder.reminder_time || "No time set"} · {reminder.frequency}
                </p>
              </div>
              <button className="cancel-button" onClick={() => handleCancel(reminder.id)}>
                Cancel
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default RemindersPage;