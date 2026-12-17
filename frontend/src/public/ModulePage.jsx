import { Link, Navigate, useParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, Check, Lock } from "lucide-react";
import { MODULES, STATUS_LABEL, bySlug, appPath } from "./modules.js";

export default function ModulePage() {
  const { slug } = useParams();
  const m = bySlug(slug);
  if (!m) return <Navigate to="/#modules" replace />;

  const signedIn = !!localStorage.getItem("authToken");
  const others = MODULES.filter((x) => x.slug !== m.slug).slice(0, 5);

  return (
    <main className="mp">
      <div className="pub-wrap">
        <Link to="/#modules" className="crumb"><ArrowLeft size={16} /> All modules</Link>
        <div className="mp-head">
          <div className="stage-icon"><m.icon /></div>
          <div>
            <h1>{m.title}</h1>
            <span className={`badge ${m.status}`}>{STATUS_LABEL[m.status]}</span>
          </div>
        </div>
        <p className="lead" style={{ maxWidth: "46em", color: "var(--muted)", fontSize: "1.1rem" }}>{m.long}</p>

        <div className="mp-grid">
          <section className="card">
            <h2>What it does today</h2>
            <ul>{m.points.map((p) => <li key={p}><Check size={16} />{p}</li>)}</ul>
          </section>
          <aside>
            <div className={`card note ${m.status === "planned" ? "planned" : ""}`}>
              {m.status === "planned" ? (
                <>
                  <h2>Not available yet</h2>
                  <p style={{ margin: 0, color: "var(--muted)" }}>This module is planned. There is nothing to open yet, and no sample data is shown.</p>
                </>
              ) : (
                <>
                  <h2>{m.status === "assistant" ? "Use it in the assistant" : "Open this module"}</h2>
                  <p style={{ margin: "0 0 14px", color: "var(--muted)" }}>
                    {signedIn ? "You are signed in." : <><Lock size={14} style={{ verticalAlign: "-2px" }} /> You'll be asked to log in first. Your data is private to your account.</>}
                  </p>
                  <Link to={appPath(m)} className="btn btn-primary">
                    {m.status === "assistant" ? "Ask the assistant" : "Open module"} <ArrowRight size={16} />
                  </Link>
                </>
              )}
            </div>
            <div className="card" style={{ marginTop: 16 }}>
              <h2>Other modules</h2>
              <div className="rel">
                {others.map((o) => (
                  <Link key={o.slug} to={`/modules/${o.slug}`}>{o.title}<ArrowRight size={15} /></Link>
                ))}
              </div>
            </div>
          </aside>
        </div>
      </div>
    </main>
  );
}
