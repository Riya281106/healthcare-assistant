import { useEffect, useState } from "react";
import { BellRing, CalendarCheck, FolderOpen, MessageCircle, MapPin, FileHeart, Activity } from "lucide-react";
import { getSummary, getProfile, getReminders, getAppointments, listMedicalRecords } from "./api.js";

function getGreeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function Dashboard({ currentUser, onNavigate, onAsk }) {
  const [data, setData] = useState({});
  const [question, setQuestion] = useState("");

  useEffect(() => {
    let mounted = true;
    Promise.allSettled([getProfile(), getSummary(), getReminders(), getAppointments(), listMedicalRecords()]).then(
      (results) => {
        if (!mounted) return;
        const [profile, summary, reminders, appointments, records] = results.map((r) => r.value);
        setData({ profile, summary, reminders, appointments, records });
      }
    );
    return () => {
      mounted = false;
    };
  }, [currentUser.id]);

  const { profile, summary, reminders, appointments, records } = data;

  const stats = [
    ["Active reminders", reminders?.reminders.length, BellRing, "reminders"],
    ["Appointments", appointments?.appointments.filter((a) => a.status !== "cancelled").length, CalendarCheck, "appointments"],
    ["Medical records", records?.records.length, FolderOpen, "medical-records"],
  ];

  const actions = [
    ["Ask the assistant", "Symptoms, medicines, your reports", MessageCircle, "chat"],
    ["Find a hospital", "Search by PIN or area", MapPin, "hospitals"],
    ["Health summary", "What you have told me so far", FileHeart, "summary"],
    ["Symptom tracker", "Your symptoms over time", Activity, "symptoms"],
  ];

  return (
    <div className="dashboard">
      <h1>{getGreeting()}, {profile?.name || currentUser.name || "there"}</h1>
      <p className="dashboard-subtitle">How are you feeling today?</p>

      <form
        className="ask-hero"
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim()) onAsk(question);
        }}
      >
        <input
          aria-label="Ask the assistant"
          placeholder="Describe a symptom or ask a health question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button type="submit">Ask</button>
      </form>

      <div className="dashboard-stats">
        {stats.map(([label, value, Icon, view]) => (
          <button key={view} className="stat-card" onClick={() => onNavigate(view)}>
            <Icon size={20} />
            <span className="stat-label">{label}</span>
            <span className="stat-value">{value ?? "–"}</span>
          </button>
        ))}
      </div>

      {summary?.overall_summary && (
        <div className="dashboard-section">
          <h2>Recent health notes</h2>
          <div className="insight-card">
            <p>{summary.overall_summary}</p>
            <div className="insight-tags">
              {summary.symptoms?.map((symptom) => <span key={symptom} className="insight-tag">{symptom}</span>)}
            </div>
          </div>
        </div>
      )}

      <div className="dashboard-section">
        <h2>Quick actions</h2>
        <div className="quick-actions">
          {actions.map(([title, text, Icon, view]) => (
            <button key={view} onClick={() => onNavigate(view)}>
              <Icon size={20} />
              {title}
              <small>{text}</small>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

export default Dashboard;
