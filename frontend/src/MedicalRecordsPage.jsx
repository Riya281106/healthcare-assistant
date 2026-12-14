import { useCallback, useEffect, useState } from "react";
import {
  listMedicalRecords,
  uploadMedicalRecord,
  createMedicalNote,
  updateMedicalRecord,
  deleteMedicalRecord,
  fetchMedicalRecordFile,
  askAboutRecord,
  readRecordText,
} from "./api.js";

const CATEGORIES = {
  lab_report: "Lab report",
  prescription: "Prescription",
  medical_history: "Medical history",
  note: "Medical note",
  scan_image: "Scan or photo",
  other: "Other",
};

const EMPTY = { title: "", description: "", category: "lab_report", text: "" };

function CategorySelect({ value, onChange, all }) {
  return (
    <select aria-label="Category" value={value} onChange={(e) => onChange(e.target.value)}>
      {all && <option value="">All categories</option>}
      {Object.entries(CATEGORIES).map(([key, label]) => (
        <option key={key} value={key}>{label}</option>
      ))}
    </select>
  );
}

function RecordItem({ record, onChanged, onError }) {
  const [mode, setMode] = useState("");
  const [draft, setDraft] = useState({});
  const [question, setQuestion] = useState("");
  const [reply, setReply] = useState(null);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);

  // Free the in-memory image when it is closed or the page is left.
  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview]);

  const run = async (action) => {
    setBusy(true);
    onError("");
    try {
      await action();
    } catch (err) {
      onError(err.message || "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  const view = () => run(async () => {
    if (preview) return setPreview("");
    const blob = await fetchMedicalRecordFile(record.id);
    setPreview(URL.createObjectURL(blob));
  });

  const download = () => run(async () => {
    const url = URL.createObjectURL(await fetchMedicalRecordFile(record.id));
    const link = document.createElement("a");
    link.href = url;
    link.download = record.filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  const remove = () => {
    if (!window.confirm(`Delete "${record.title}"? This cannot be undone.`)) return;
    run(async () => {
      await deleteMedicalRecord(record.id);
      await onChanged();
    });
  };

  const save = (e) => {
    e.preventDefault();
    run(async () => {
      await updateMedicalRecord(record.id, draft);
      setMode("");
      await onChanged();
    });
  };

  const ask = (e) => {
    e.preventDefault();
    setReply(null);
    run(async () => setReply(await askAboutRecord(record.id, question)));
  };

  const isImage = record.mime_type.startsWith("image/");

  return (
    <div className="record-item">
      <p className="reminder-text">{record.title}</p>
      <p className="reminder-meta">
        {CATEGORIES[record.category]}, uploaded {new Date(record.created_at + "Z").toLocaleString()},{" "}
        {Math.max(1, Math.round(record.size_bytes / 1024))} KB
      </p>
      {record.description && <p className="record-description">{record.description}</p>}

      <div className="record-actions">
        {isImage && <button disabled={busy} onClick={view}>{preview ? "Hide" : "View"}</button>}
        <button disabled={busy} onClick={download}>Download</button>
        {!record.has_text && record.mime_type !== "text/plain" && (
          <button disabled={busy} onClick={() => run(async () => {
            await readRecordText(record.id);
            await onChanged();
          })}>
            {busy ? "Working..." : "Read text"}
          </button>
        )}
        {record.has_text && (
          <button onClick={() => setMode(mode === "ask" ? "" : "ask")}>Ask about it</button>
        )}
        <button
          onClick={() => {
            setDraft({ title: record.title, description: record.description, category: record.category });
            setMode(mode === "edit" ? "" : "edit");
          }}
        >
          Edit
        </button>
        <button className="record-delete" disabled={busy} onClick={remove}>Delete</button>
      </div>

      {preview && <img className="record-preview" src={preview} alt={record.title} />}

      {mode === "edit" && (
        <form className="reminder-form" onSubmit={save}>
          <input aria-label="Title" required maxLength={120} value={draft.title}
            onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
          <input aria-label="Description" maxLength={500} placeholder="Description" value={draft.description}
            onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
          <CategorySelect value={draft.category}
            onChange={(category) => setDraft({ ...draft, category })} />
          <button type="submit" disabled={busy}>Save changes</button>
        </form>
      )}

      {mode === "ask" && (
        <>
          <form className="reminder-form" onSubmit={ask}>
            <input aria-label="Your question" required minLength={2} maxLength={500}
              placeholder="What does this report say about haemoglobin?"
              value={question} onChange={(e) => setQuestion(e.target.value)} />
            <button type="submit" disabled={busy}>{busy ? "Reading..." : "Ask"}</button>
          </form>
          <p className="reminder-meta">The text of this document is sent to the AI provider (Groq) to answer.</p>
          {reply && (
            <div className={reply.emergency ? "record-answer record-emergency" : "record-answer"}>
              <p>{reply.answer}</p>
              {reply.truncated && <p className="reminder-meta">Only the first part of this long document was read.</p>}
              {reply.disclaimer && <p className="reminder-meta">{reply.disclaimer}</p>}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function MedicalRecordsPage({ onBack }) {
  const [records, setRecords] = useState([]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");
  const [kind, setKind] = useState("file");
  const [form, setForm] = useState(EMPTY);
  const [file, setFile] = useState(null);
  const [fileKey, setFileKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await listMedicalRecords({ q: query, category: filter });
      setRecords(data.records);
      setError("");
    } catch (err) {
      setError(err.message || "Could not load your records.");
    } finally {
      setLoading(false);
    }
  }, [query, filter]);

  useEffect(() => {
    const timer = setTimeout(load, 300);
    return () => clearTimeout(timer);
  }, [load]);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    setSaving(true);
    try {
      if (kind === "file") {
        await uploadMedicalRecord({ ...form, file });
      } else {
        await createMedicalNote({ title: form.title, text: form.text, category: form.category });
      }
      setForm(EMPTY);
      setFile(null);
      setFileKey((k) => k + 1);
      setNotice("Record saved.");
      await load();
    } catch (err) {
      setError(err.message || "Could not save the record.");
    } finally {
      setSaving(false);
    }
  };

  const set = (name) => (e) => setForm({ ...form, [name]: e.target.value });

  return (
    <div className="reminders-page">
      <div className="reminders-page-header">
        <button className="back-button" onClick={onBack}>← Back</button>
        <h1>My Medical Records</h1>
      </div>

      <div className="record-actions">
        <button aria-pressed={kind === "file"} onClick={() => setKind("file")}>Upload a file</button>
        <button aria-pressed={kind === "note"} onClick={() => setKind("note")}>Write a note</button>
      </div>

      <form className="reminder-form" onSubmit={submit}>
        {kind === "file" ? (
          <>
            <input key={fileKey} type="file" required aria-label="File"
              accept=".pdf,.jpg,.jpeg,.png,.webp,.txt"
              onChange={(e) => setFile(e.target.files[0] || null)} />
            <input placeholder="Title (optional)" maxLength={120} value={form.title} onChange={set("title")} />
            <input placeholder="Description (optional)" maxLength={500}
              value={form.description} onChange={set("description")} />
          </>
        ) : (
          <>
            <input placeholder="Title" required maxLength={120} value={form.title} onChange={set("title")} />
            <textarea placeholder="Your note" required rows={4} maxLength={20000}
              value={form.text} onChange={set("text")} />
          </>
        )}
        <CategorySelect value={form.category} onChange={(category) => setForm({ ...form, category })} />
        <button type="submit" disabled={saving}>{saving ? "Saving..." : "Save record"}</button>
      </form>
      <p className="reminder-meta">PDF, JPG, PNG, WEBP or TXT, up to 10 MB. Files are stored encrypted. "Read text" sends the file to the AI provider (Groq); check its numbers against the original.</p>

      {notice && <p className="record-notice" role="status">{notice}</p>}
      {error && <p className="summary-error" role="alert">{error}</p>}

      <div className="reminder-form record-search">
        <input type="search" aria-label="Search records" placeholder="Search your records"
          value={query} onChange={(e) => setQuery(e.target.value)} />
        <CategorySelect all value={filter} onChange={setFilter} />
      </div>

      {loading && <div className="summary-loading">Loading records...</div>}
      {!loading && !error && records.length === 0 && (
        <div className="summary-empty">
          <p>{query || filter ? "No records match your search." : "No records yet. Add one above."}</p>
        </div>
      )}
      <div className="reminder-list">
        {records.map((record) => (
          <RecordItem key={record.id} record={record} onChanged={load} onError={setError} />
        ))}
      </div>
    </div>
  );
}

export default MedicalRecordsPage;
