import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { Menu, X } from "lucide-react";
import "./public.css";
import AppNav from "../AppNav.jsx";
import { logoutEverywhereLocally } from "../api.js";

export default function PublicLayout() {
  const [open, setOpen] = useState(false);
  const { pathname, hash, key } = useLocation();
  const signedIn = !!localStorage.getItem("authToken");

  useEffect(() => {
    if (hash) {
      // let the page render first, then jump to the section
      requestAnimationFrame(() => document.getElementById(hash.slice(1))?.scrollIntoView());
    } else {
      window.scrollTo(0, 0);
    }
  }, [pathname, hash, key]);

  return (
    <div className="pub">
      {signedIn ? <AppNav onLogout={() => { logoutEverywhereLocally(); window.location.assign("/"); }} /> : <header className="pub-nav">
        <div className="pub-wrap pub-nav-in">
          <Link to="/" className="pub-brand"><i aria-hidden="true" />Healthcare AI</Link>
          <nav className={`pub-links${open ? " open" : ""}`} aria-label="Main" onClick={() => setOpen(false)}>
            <NavLink to="/">Home</NavLink>
            <Link to="/#modules">Modules</Link>
            <Link to="/#principles">Safety &amp; privacy</Link>
          </nav>
          <div className="pub-cta">
            {signedIn ? (
              <Link to="/app" className="btn btn-primary btn-sm">Open my dashboard</Link>
            ) : (
              <>
                <Link to="/app" className="btn btn-ghost btn-sm">Log in</Link>
                <Link to="/app?mode=register" className="btn btn-primary btn-sm">Create account</Link>
              </>
            )}
            <button className="pub-menu" aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
              {open ? <X size={20} /> : <Menu size={20} />}
            </button>
          </div>
        </div>
      </header>}
      <Outlet />
      <footer className="pub-foot">
        <div className="pub-wrap pub-foot-in">
          <p className="disclaimer">
            This assistant gives general health guidance. It does not diagnose, prescribe or replace a doctor.
            In an emergency, call <b>112</b> (India) or go to the nearest hospital.
          </p>
          <span>Healthcare AI</span>
        </div>
      </footer>
    </div>
  );
}
