import ModuleGrid from "../ModuleGrid.jsx";
import { Link, Navigate, useLocation } from "react-router-dom";
import { ArrowRight, ShieldCheck, Lock, Activity, Siren, Route, Brain, BookOpen } from "lucide-react";

// These steps describe how a message is really handled by the backend
// (emergency rules -> risk -> intent -> agent -> self-check). It is an
// explanation of the design, not a live status display.
const FLOW = [
  { icon: Siren, title: "Safety check first", text: "Fixed emergency rules run before anything else.", danger: true },
  { icon: Activity, title: "Urgency decided", text: "Emergency, see a doctor soon, self-care or information." },
  { icon: Route, title: "The agent picks its tools", text: "Search, your records, reminders, hospitals and more." },
  { icon: BookOpen, title: "Grounded in sources", text: "Answers draw on the knowledge base and show where from." },
  { icon: ShieldCheck, title: "Checked, then sent", text: "Citations and medicine amounts are checked against the sources." },
];

function Hero() {
  return (
    <section className="hero">
      <div className="pub-wrap hero-grid">
        <div>
          <span className="eyebrow"><ShieldCheck size={15} /> Guidance, not diagnosis</span>
          <h1>Know what to do next, before you search for what is wrong.</h1>
          <p className="lead">
            An agentic healthcare assistant that judges how urgent a situation is first, then
            brings in the right tools: your records, reminders, nearby hospitals and trusted medical sources.
          </p>
          <div className="hero-actions">
            <Link to="/app" className="btn btn-primary">Start a conversation <ArrowRight size={18} /></Link>
            <a href="#modules" className="btn btn-ghost">Explore the modules</a>
          </div>
          <p className="hero-note">Emergency? Call <b>112</b> now. Do not wait for a reply here.</p>
        </div>
        <aside className="flow" aria-label="How a message is handled">
          <div className="flow-title">How every message is handled</div>
          {FLOW.map((s, i) => (
            <div key={s.title} className={`flow-step${s.danger ? " danger" : ""}`} style={{ animationDelay: `${i * 140}ms` }}>
              <span className="flow-dot"><s.icon size={18} /></span>
              <div><h4>{s.title}</h4><p>{s.text}</p></div>
            </div>
          ))}
        </aside>
      </div>
    </section>
  );
}


function Principles() {
  const items = [
    { icon: Lock, title: "Private by design", text: "Your records are encrypted at rest and each account only ever sees its own data. You can erase everything from the menu." },
    { icon: Brain, title: "Works when the AI doesn't", text: "Emergency detection uses fixed rules, so danger signs are still caught if the AI service is unavailable." },
    { icon: ShieldCheck, title: "Honest about its limits", text: "It guides you on what to do next. It does not diagnose, prescribe, or replace a doctor." },
  ];
  return (
    <section className="sec" id="principles">
      <div className="pub-wrap">
        <div className="sec-head"><h2>Built to be trusted</h2></div>
        <div className="pillars">
          {items.map((p) => (
            <div className="pillar" key={p.title}><p.icon size={26} /><h3>{p.title}</h3><p>{p.text}</p></div>
          ))}
        </div>
      </div>
    </section>
  );
}

export default function Landing() {
  const { search } = useLocation();
  // Emails link to /?verify_token=... and /?reset_token=...; those must reach the login screen.
  if (/[?&](verify_token|reset_token)=/.test(search)) {
    return <Navigate to={`/app${search}`} replace />;
  }
  if (localStorage.getItem("authToken")) return <Navigate to="/app" replace />;
  return (<><Hero /><ModuleGrid signedIn={false} /><Principles /></>);
}
