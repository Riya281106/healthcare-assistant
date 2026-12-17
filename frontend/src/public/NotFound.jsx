import { Link } from "react-router-dom";

export default function NotFound() {
  return (
    <main className="mp">
      <div className="pub-wrap">
        <h1>Page not found</h1>
        <p style={{ color: "var(--muted)" }}>That address doesn't exist.</p>
        <Link to="/" className="btn btn-primary">Back to home</Link>
      </div>
    </main>
  );
}
