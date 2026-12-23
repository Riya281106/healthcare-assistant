import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { MODULES, STATUS_LABEL } from "./public/modules.js";
import "./theme.css";

// One module per row; each pops in as it is scrolled into view.
export default function ModuleGrid() {
  const list = useRef(null);
  useEffect(() => {
    const seen = new IntersectionObserver(
      (entries) => entries.forEach((e) => e.isIntersecting && e.target.classList.add("in")),
      { threshold: 0.25 }
    );
    list.current.querySelectorAll(".show-row").forEach((el) => seen.observe(el));
    return () => seen.disconnect();
  }, []);
  return (
    <section className="showcase" id="modules" ref={list}>
      <h2>Everything you can do here</h2>
      {MODULES.map((m) => (
        <article className="show-row" key={m.slug}>
          <div className="show-text">
            <h3>{m.title}</h3>
            <p>{m.short}</p>
            <ul>{m.points.slice(0, 3).map((p) => <li key={p}>{p}</li>)}</ul>
            <Link to={`/modules/${m.slug}`}>Explore {m.title}</Link>
          </div>
          <div className="show-art">
            <m.icon size={72} strokeWidth={1.4} />
            <span>{STATUS_LABEL[m.status]}</span>
          </div>
        </article>
      ))}
    </section>
  );
}
