import { useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import "./nav.css";

const MAIN = [["/app", "Home"], ["/app/chat", "AI Assistant"], ["/app/records", "Health Records"], ["/app/hospitals", "Find Hospitals"]];
const MENU = [["profile", "My profile"], ["symptoms", "Symptom Tracker"], ["appointments", "Appointments"], ["medical-records", "My Medical Records"], ["reminders", "Reminders"], ["summary", "Health Summary"], ["history", "Conversation History"]];

export default function AppNav({ name, onLogout, onMore }) {
  // The menu is open only for the route it was opened on, so it closes by itself on navigation.
  const [openKey, setOpenKey] = useState(null);
  const { key } = useLocation();
  const open = openKey === key;
  const setOpen = (value) => setOpenKey(value ? key : null);
  return (
    <header className="nav">
      <Link to="/app" className="nav-brand">Healthcare AI</Link>
      <nav className="nav-main" aria-label="Main">
        {MAIN.map(([to, label]) => <NavLink key={to} to={to} end onClick={() => window.scrollTo(0, 0)}>{label}</NavLink>)}
      </nav>
      <div className="nav-me">
        <button className="nav-avatar" aria-label="Profile menu" aria-expanded={open} onClick={() => setOpen(!open)}>
          {name?.[0]?.toUpperCase() || "U"}
        </button>
        {open && (
          <div className="nav-menu">
            {MENU.map(([v, label]) => <Link key={v} to={`/app/${v}`}>{label}</Link>)}
            {JSON.parse(localStorage.getItem("currentUser") || "{}").role === "admin" && <Link to="/admin">Admin</Link>}
            {onMore && <button onClick={() => { setOpen(false); onMore(); }}>Privacy and more</button>}
            <button className="nav-out" onClick={onLogout}>Log out</button>
          </div>
        )}
      </div>
    </header>
  );
}
