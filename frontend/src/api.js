// Set VITE_API_BASE in frontend/.env when the backend is not on this computer.
const API_BASE = import.meta.env.VITE_API_BASE || "http://127.0.0.1:8000/api";

// Fired when the server says the login is missing/expired and it cannot be renewed.
// App.jsx listens for it and sends the person back to the login screen.
export const AUTH_EXPIRED_EVENT = "auth-expired";

export { API_BASE };

// ---- session storage --------------------------------------------------------
// The access token lives ~15 minutes; the refresh token (rotated on every use)
// keeps the person signed in. Both are kept in localStorage, which any script
// running on the page can read, so the app must stay free of XSS (React escapes
// output and the app never injects raw HTML).

function getToken() {
  return localStorage.getItem("authToken");
}

function getRefreshToken() {
  return localStorage.getItem("refreshToken");
}

export function saveSession(data) {
  localStorage.setItem("authToken", data.access_token);
  localStorage.setItem("refreshToken", data.refresh_token);
  localStorage.setItem("currentUser", JSON.stringify(data.user));
}

export function clearSession() {
  localStorage.removeItem("authToken");
  localStorage.removeItem("refreshToken");
  localStorage.removeItem("currentUser");
}

function readError(data, fallback) {
  let detail = data?.detail;
  if (Array.isArray(detail)) {
    detail = detail.map((d) => String(d.msg || "").replace(/^Value error, /, "")).join(" ");
  }
  return detail || fallback;
}

// ---- public auth endpoints (no bearer token, never trigger auto-logout) -----

export async function authRequest(path, body) {
  const response = await fetch(`${API_BASE}/auth${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(readError(data, "Something went wrong."));
    error.status = response.status;
    throw error;
  }
  return data;
}

// ---- silent token renewal ---------------------------------------------------
// One refresh at a time: a refresh token works once, so two parallel refreshes
// would look like token theft to the server and end the session.

let refreshInFlight = null;

async function refreshSession() {
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    const used = getRefreshToken();
    if (!used) return false;

    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: used }),
      });
      if (response.ok) {
        saveSession(await response.json());
        return true;
      }
      // Another tab may have refreshed first and stored a newer token: that is fine.
      return getRefreshToken() !== used;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

// Ends the session on the server (so the tokens stop working), then forgets it locally.
export async function logoutEverywhereLocally() {
  const token = getToken();
  clearSession();
  if (!token) return;
  try {
    await fetch(`${API_BASE}/auth/logout`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: "{}",
    });
  } catch {
    // Offline: the tokens still expire on their own.
  }
}

export async function apiRequest(path, options = {}, _retried = false) {
  const token = getToken();

  // For file uploads the browser sets the multipart Content-Type itself.
  const isUpload = options.body instanceof FormData;
  const headers = {
    ...(isUpload ? {} : { "Content-Type": "application/json" }),
    ...(options.headers || {}),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401 && !_retried && token) {
    if (await refreshSession()) {
      return apiRequest(path, options, true);
    }
  }

  const data = options.asBlob && response.ok
    ? await response.blob()
    : await response.json().catch(() => null);

  if (response.status === 401) {
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
  }

  if (!response.ok) {
    // FastAPI validation errors come back as a list; show a readable message.
    const error = new Error(readError(data, "Request failed"));
    error.status = response.status;
    throw error;
  }

  return data;
}

export function sendChatMessage(message, language = "auto") {
  // No user_id: the server identifies you from your login token.
  return apiRequest("/chat", {
    method: "POST",
    body: JSON.stringify({ message, language }),
  });
}

// What the assistant remembers for hospital search (PIN/area, language, last results).
export function getCareNavState() {
  return apiRequest("/care-navigation/state");
}

export function deleteCareNavState() {
  return apiRequest("/care-navigation/state", { method: "DELETE" });
}

export function getAppointments() {
  return apiRequest("/appointments");
}

// Erase this person's chats, records, memories, reminders and appointment requests.
// With deleteAccount = true the login is removed as well.
export function deleteMyData(deleteAccount = false) {
  return apiRequest(`/me/data?delete_account=${deleteAccount ? "true" : "false"}`, { method: "DELETE" });
}

export function getSummary() {
  return apiRequest("/summary");
}

export function getProfile() {
  return apiRequest("/profile/me");
}

export function getConversationHistory(limit = 50) {
  return apiRequest(`/conversations/history?limit=${limit}`);
}

export function getReminders() {
  return apiRequest("/reminders");
}

export function getHealthRecords() {
  return apiRequest("/health-records");
}

export function getSymptoms() {
  return apiRequest("/symptoms");
}

export function getRagStats() {
  return apiRequest("/rag/stats");
}

export function changePassword(currentPassword, newPassword) {
  return apiRequest("/auth/change-password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
}

export function resendVerification() {
  return apiRequest("/auth/resend-verification", { method: "POST", body: "{}" });
}

// ---- My Medical Records -----------------------------------------------------

export function listMedicalRecords({ q = "", category = "" } = {}) {
  return apiRequest(`/records?${new URLSearchParams({ q, category })}`);
}

export function uploadMedicalRecord({ file, title, category, description }) {
  const form = new FormData();
  form.append("file", file);
  form.append("title", title);
  form.append("category", category);
  form.append("description", description);
  return apiRequest("/records", { method: "POST", body: form });
}

export function createMedicalNote({ title, text, category }) {
  return apiRequest("/records/note", {
    method: "POST",
    body: JSON.stringify({ title, text, category }),
  });
}

export function updateMedicalRecord(id, changes) {
  return apiRequest(`/records/${id}`, { method: "PUT", body: JSON.stringify(changes) });
}

export function deleteMedicalRecord(id) {
  return apiRequest(`/records/${id}`, { method: "DELETE" });
}

export function fetchMedicalRecordFile(id) {
  return apiRequest(`/records/${id}/file`, { asBlob: true });
}

export function askAboutRecord(id, question) {
  return apiRequest(`/records/${id}/ask`, { method: "POST", body: JSON.stringify({ question }) });
}

// ---- voice and photos -------------------------------------------------------

export function transcribeAudio(blob, language) {
  const form = new FormData();
  form.append("file", blob, "recording");
  form.append("language", language);
  return apiRequest("/media/transcribe", { method: "POST", body: form });
}

export function askAboutPhoto(file, question) {
  const form = new FormData();
  form.append("file", file);
  form.append("question", question);
  return apiRequest("/media/image", { method: "POST", body: form });
}

export function readRecordText(id) {
  return apiRequest(`/records/${id}/read-text`, { method: "POST", body: "{}" });
}

// ---- hospitals and appointments --------------------------------------------

const post = (path, body) => apiRequest(path, { method: "POST", body: JSON.stringify(body) });

export const searchHospitals = (criteria) => post("/hospitals/search", criteria);
export const findBookingPage = (website) => post("/hospitals/booking-link", { website });
export const saveAppointment = (details) => post("/appointments", details);
export const cancelAppointment = (ref) => post(`/appointments/${ref}/cancel`, {});
export const updateAppointment = (ref, changes) =>
  apiRequest(`/appointments/${ref}`, { method: "PUT", body: JSON.stringify(changes) });
