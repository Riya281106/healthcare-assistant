import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "./api.js";
import "./theme.css";

export default function AdminPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    apiRequest("/admin/overview")
      .then(setData)
      .catch((err) => {
        if (err.status === 403) setError("This account is not an admin.");
        else if (err.status === 401) setError("Sign in again, then reopen this page.");
        else if (err.status) setError(err.message || "Could not load the admin overview.");
        else setError("The server is not reachable. Start the backend and reload.");
      });
  }, []);
  const table = (title, heads, rows) => (
    <>
      <h2>{title}</h2>
      <div className="admin-scroll">
        <table>
          <thead><tr>{heads.map((h) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </>
  );
  return (
    <main className="admin">
      <Link to="/app">Back to app</Link>
      <h1>Admin</h1>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p>Loading…</p>}
      {data && (
        <>
          <p>{data.users.length} registered accounts, {data.users.filter((u) => u.role === "admin").length} admin</p>
          {table("Accounts", ["Name", "Email", "Role", "Joined"], data.users.map((u) => [u.name, u.email, u.role, u.created_at]))}
          {table("Recent security events", ["Time", "Action", "Outcome"], data.events.map((e) => [e.created_at, e.action, e.outcome]))}
        </>
      )}
    </main>
  );
}
