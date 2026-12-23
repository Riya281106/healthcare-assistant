import { useEffect, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import {
  Home, MessageCircle, FolderOpen, ClipboardList, Activity, MapPin, CalendarCheck,
  BellRing, History, FileHeart, UserRound, BookOpen, ShieldCheck, LogOut, Menu, HeartPulse,
} from "lucide-react";
import { apiRequest } from "./api.js";
import "./theme.css";

const LINKS = [
  ["/app", "Home", Home],
  ["/app/chat", "AI Assistant", MessageCircle],
  ["/app/medical-records", "My Medical Records", FolderOpen],
  ["/app/records", "Health History", ClipboardList],
  ["/app/symptoms", "Symptom Tracker", Activity],
  ["/app/summary", "Health Summary", FileHeart],
  ["/app/hospitals", "Find Hospitals", MapPin],
  ["/app/appointments", "Appointments", CalendarCheck],
  ["/app/reminders", "Reminders", BellRing],
  ["/app/history", "Conversations", History],
  ["/app/knowledge", "Knowledge Sources", BookOpen],
  ["/app/profile", "Profile & Privacy", UserRound],
];

// Checks every 30 seconds for reminders that have come due, while the app is open.
function ReminderWatcher() {
  const [due, setDue] = useState([]);

  useEffect(() => {
    let alive = true;
    const check = async () => {
      if (!localStorage.getItem("authToken")) return;
      try {
        const data = await apiRequest("/reminders/due");
        if (!alive || !data.reminders.length) return;
        setDue((old) => [...old, ...data.reminders]);
        if (window.Notification?.permission === "granted") {
          data.reminders.forEach((r) => new Notification("Health reminder", { body: r.reminder_text }));
        }
      } catch {
        // Offline or signed out: try again on the next tick.
      }
    };
    const first = setTimeout(check, 1000);
    const timer = setInterval(check, 30000);
    return () => {
      alive = false;
      clearTimeout(first);
      clearInterval(timer);
    };
  }, []);

  return (
    <div className="toasts" aria-live="polite">
      {due.map((reminder, index) => (
        <div className="toast" key={`${reminder.id}-${index}`}>
          <p><strong>Reminder:</strong> {reminder.reminder_text}</p>
          <button onClick={() => setDue((old) => old.filter((_, i) => i !== index))}>Done</button>
        </div>
      ))}
    </div>
  );
}

export default function AppNav({ onLogout }) {
  // The drawer (small screens) is open only for the page it was opened on.
  const [openKey, setOpenKey] = useState(null);
  const { key } = useLocation();
  const open = openKey === key;
  const isAdmin = JSON.parse(localStorage.getItem("currentUser") || "{}").role === "admin";

  return (
    <>
      <button className="side-toggle" aria-label="Open menu" aria-expanded={open} onClick={() => setOpenKey(key)}>
        <Menu size={20} /> Healthcare AI
      </button>
      {open && <div className="side-shade" onClick={() => setOpenKey(null)} />}
      <nav className={`side${open ? " open" : ""}`} aria-label="Main">
        <Link to="/app" className="side-brand"><HeartPulse size={22} /> Healthcare AI</Link>
        {LINKS.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end onClick={() => window.scrollTo(0, 0)}>
            <Icon size={18} /> {label}
          </NavLink>
        ))}
        {isAdmin && <NavLink to="/admin"><ShieldCheck size={18} /> Admin</NavLink>}
        <div className="side-end">
          <button onClick={onLogout}><LogOut size={18} /> Log out</button>
          <p className="side-emergency">Emergency? Call <b>112</b> or <b>108</b>.</p>
        </div>
      </nav>
      <ReminderWatcher />
    </>
  );
}
