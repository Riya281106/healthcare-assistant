import { useRef, useState, useEffect } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { HeartPulse } from "lucide-react";
import "./theme.css";
import AppNav from "./AppNav.jsx";
import Auth from "./Auth.jsx";
import HealthRecordsPage from "./HealthRecordsPage.jsx";
import SymptomTimelinePage from "./SymptomTimelinePage.jsx";
import Dashboard from "./Dashboard.jsx";
import HealthSummaryPage from "./HealthSummaryPage.jsx";
import ConversationHistoryPage from "./ConversationHistoryPage.jsx";
import RemindersPage from "./RemindersPage.jsx";
import ProfilePage from "./ProfilePage.jsx";
import KnowledgePage from "./KnowledgePage.jsx";
import MedicalRecordsPage from "./MedicalRecordsPage.jsx";
import HospitalsPage from "./HospitalsPage.jsx";
import AppointmentsPage from "./AppointmentsPage.jsx";
import { MicButton, PhotoButton, SpeakControls } from "./VoiceAndPhoto.jsx";
import {
  sendChatMessage,
  deleteCareNavState,
  deleteMyData,
  AUTH_EXPIRED_EVENT,
  saveSession,
  clearSession,
  logoutEverywhereLocally,
} from "./api.js";
import {
  LanguageSelect,
  LocationPrompt,
  FacilityCards,
  BookingButton,
  QuickReplies,
  AppointmentCard,
  TracePanel,
} from "./ChatExtras.jsx";

const SUGGESTIONS = [
  "What are the warning signs of dengue?",
  "Remind me to drink water every day at 11am",
  "What does my latest report say?",
  "Find a hospital near 400053",
];

const TIER_LABELS = {
  emergency: "Emergency",
  urgent: "Needs a Doctor Soon",
  self_care: "Self-Care",
  general: "Info",
};

function App() {
  const [authToken, setAuthToken] = useState(
    localStorage.getItem("authToken")
  );

  const [currentUser, setCurrentUser] = useState(
    JSON.parse(localStorage.getItem("currentUser") || "null")
  );

  const [messages, setMessages] = useState([]);
  const bottom = useRef(null);

  const handleLoginSuccess = (data) => {
    saveSession(data);
    setAuthToken(data.access_token);
    setCurrentUser(data.user);
  };

  // Manual logout: also ends the session on the server so the tokens stop working.
  const handleLogout = () => {
    logoutEverywhereLocally();
    setMessages([]);
    setAuthToken(null);
    setCurrentUser(null);
  };

  // A request got a 401 that could not be renewed: the session is already invalid
  // on the server, so just forget it locally and show the login screen.
  const handleSessionExpired = () => {
    clearSession();
    setMessages([]);
    setAuthToken(null);
    setCurrentUser(null);
  };

  useEffect(() => {
    window.addEventListener(AUTH_EXPIRED_EVENT, handleSessionExpired);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handleSessionExpired);
  }, []);

  const [message, setMessage] = useState("");
  // The current screen now lives in the address bar: /app -> dashboard, /app/records -> records, ...
  const { view } = useParams();
  const navigate = useNavigate();
  const currentView = view || "dashboard";
  const setCurrentView = (next) => navigate(next === "dashboard" ? "/app" : `/app/${next}`);
  const [loading, setLoading] = useState(false);

  // Reply language chosen in the selector ("auto" = detect from the message).
  const [language, setLanguage] = useState(
    localStorage.getItem("replyLanguage") || "auto"
  );

  // When the user picks "Auto" by hand, tell the server once to forget a saved
  // language choice (otherwise "reply in Marathi" would stay on invisibly).
  const resetLanguageNext = useRef(false);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [messages, loading]);

  const changeLanguage = (code) => {
    setLanguage(code);
    localStorage.setItem("replyLanguage", code);
    resetLanguageNext.current = code === "auto";
  };

  const clearSavedNavigation = async () => {
    if (!window.confirm("Delete the PIN/area, language choice and last hospital results the assistant has saved?")) return;
    try {
      await deleteCareNavState();
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Saved location and hospital search data deleted.", tier: "general", sources: [] },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Could not delete the saved data. Please try again.", tier: "general", sources: [] },
      ]);
    }
  };

  const eraseEverything = async () => {
    if (!window.confirm("Erase ALL your chats, health records, memories, reminders and appointment requests? This cannot be undone.")) return;
    const alsoAccount = window.confirm("Also delete your login account? Press OK to delete the account too, or Cancel to keep your login.");
    try {
      await deleteMyData(alsoAccount);
      if (alsoAccount) {
        handleLogout();
        return;
      }
      setMessages([
        { role: "assistant", content: "All your saved data has been erased.", tier: "general", sources: [] },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Could not erase the data. Please try again.", tier: "general", sources: [] },
      ]);
    }
  };

  const sendMessage = async () => {
    const trimmedMessage = message.trim();
    if (!trimmedMessage || loading) return;

    setMessage("");

    await sendMessageDirect(trimmedMessage);
  };

  const sendMessageDirect = async (text) => {
    const trimmedMessage = text.trim();
    if (!trimmedMessage || loading) return;

    setMessages((prev) => [
      ...prev,
      { role: "user", content: trimmedMessage, tier: null, sources: [] },
    ]);
    setLoading(true);

    try {
      const languageToSend = resetLanguageNext.current ? "reset" : language;
      resetLanguageNext.current = false;

      const data = await sendChatMessage(trimmedMessage, languageToSend);

      // Show a lasting language choice (e.g. "reply in Marathi") in the selector.
      if (data.language_pinned && language === "auto" && data.language) {
        setLanguage(data.language);
        localStorage.setItem("replyLanguage", data.language);
      }

      const tier = data.urgency_tier || "general";

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content:
            data.response || "I am sorry, I could not generate a response.",
          tier,
          sources: data.sources || [],
          language: data.language,
          ui: data.ui || "text",
          facilities: data.facilities || [],
          bookingUrl: data.booking_url || null,
          quickReplies: data.quick_replies || [],
          appointment: data.appointment || null,
          trace: data.trace || [],
        },
      ]);
    } catch (error) {
      console.error("CHAT ERROR:", error);

      // A 401 is handled globally (back to login). For everything else, show
      // the server's message when there is one (too long, too fast, unavailable).
      const serverMessage =
        error.status && error.status !== 401
          ? error.message
          : "Sorry, I could not connect to the healthcare assistant backend. Please make sure the backend server is running on port 8000.";

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: serverMessage,
          tier: "general",
          sources: [],
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const addChatMessage = (role, content, tier = "general") => {
    setMessages((prev) => [...prev, { role, content, tier: role === "user" ? null : tier, sources: [] }]);
  };

  const handleKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      sendMessage();
    }
  };

  if (!authToken || !currentUser) {
    return <Auth onLoginSuccess={handleLoginSuccess} />;
  }

  const page = (el) => (<><AppNav onLogout={handleLogout} />{el}</>);

  if (currentView === "records") {
    return page(<HealthRecordsPage
        onBack={() => setCurrentView("chat")}
      />);
  }

  if (currentView === "symptoms") {
    return page(<SymptomTimelinePage
        onBack={() => setCurrentView("dashboard")}
      />);
  }

  if (currentView === "profile") {
    return page(<>
      <ProfilePage onBack={() => setCurrentView("dashboard")} />
      <section className="privacy-card">
        <h2>Your privacy</h2>
        <div className="record-actions">
          <button onClick={() => { setCurrentView("chat"); sendMessageDirect("what do you remember about me"); }}>What you remember about me</button>
          <button onClick={() => { setCurrentView("chat"); clearSavedNavigation(); }}>Delete saved location and searches</button>
          <button className="record-delete" onClick={eraseEverything}>Erase all my data</button>
        </div>
      </section>
    </>);
  }

  if (currentView === "reminders") {
    return page(<RemindersPage onBack={() => setCurrentView("dashboard")} />);
  }

  if (currentView === "history") {
    return page(<ConversationHistoryPage onBack={() => setCurrentView("dashboard")} />);
  }

  if (currentView === "summary") {
    return page(<HealthSummaryPage onBack={() => setCurrentView("dashboard")} />);
  }

  if (currentView === "knowledge") {
    return page(<KnowledgePage onBack={() => setCurrentView("dashboard")} />);
  }

  if (currentView === "hospitals") {
    return page(<HospitalsPage onBack={() => setCurrentView("dashboard")} />);
  }

  if (currentView === "appointments") {
    return page(<AppointmentsPage onBack={() => setCurrentView("dashboard")} />);
  }

  if (currentView === "medical-records") {
    return page(<MedicalRecordsPage onBack={() => setCurrentView("dashboard")} />);
  }

  if (currentView === "dashboard") {
    return page(<Dashboard
      currentUser={currentUser}
      onNavigate={setCurrentView}
      onAsk={(text) => { setCurrentView("chat"); sendMessageDirect(text); }}
    />);
  }

  return page(
    <div className="chat">
      <header className="top-bar">
        <div>
          <h1>AI Assistant</h1>
          <small>Guidance, not a diagnosis</small>
        </div>
        <LanguageSelect value={language} onChange={changeLanguage} disabled={loading} />
      </header>

      {/* ================= CONVERSATION ================= */}

      <main className="conversation-area">
        {messages.length === 0 && (
          <div className="chat-welcome">
            <HeartPulse size={40} />
            <h2>Hello {currentUser.name}, how can I help?</h2>
            <p>I can search trusted health information, read your uploaded reports, set reminders and find hospitals.</p>
            <div className="suggestions">
              {SUGGESTIONS.map((text) => (
                <button key={text} onClick={() => sendMessageDirect(text)} disabled={loading}>{text}</button>
              ))}
            </div>
          </div>
        )}

        {messages.map((item, index) => (
          <div key={index} className={`moment-row ${item.role}`}>
            {item.role === "assistant" && (
              <span className={`tier-badge tier-badge-${item.tier}`}>
                {TIER_LABELS[item.tier] || "Info"}
              </span>
            )}

            <div
              className={`moment-card ${item.role} ${item.tier === "emergency" || item.tier === "urgent" ? "moment-card-alert" : ""}`}
              lang={item.language && item.language !== "hinglish" ? item.language : undefined}
              role={item.tier === "emergency" ? "alert" : undefined}
            >
              {item.role === "assistant" && item.ui === "facility_results" && item.facilities?.length > 0 ? (
                <>
                  <p>{item.content.split("\n\n")[0]}</p>
                  <FacilityCards
                    facilities={item.facilities}
                    onChoose={sendMessageDirect}
                    disabled={loading}
                  />
                  <p>{item.content.split("\n\n").slice(-1)[0]}</p>
                </>
              ) : (
                <p>{item.content}</p>
              )}

              {item.role === "assistant" && item.ui === "booking_link" && item.bookingUrl && (
                <BookingButton url={item.bookingUrl} />
              )}

              {item.role === "assistant" && item.ui === "appointment_confirmed" && (
                <AppointmentCard appointment={item.appointment} />
              )}

              {item.role === "assistant" && index === messages.length - 1 && (
                <QuickReplies
                  options={item.quickReplies}
                  onPick={sendMessageDirect}
                  disabled={loading}
                />
              )}

              {item.role === "assistant" && <TracePanel trace={item.trace} />}

              {item.role === "assistant" && (
                <SpeakControls text={item.content} language={item.language} />
              )}

              {item.role === "assistant" &&
                item.ui === "ask_location" &&
                index === messages.length - 1 && (
                  <LocationPrompt onSubmit={sendMessageDirect} disabled={loading} />
                )}

              {item.role === "assistant" &&
                item.sources &&
                item.sources.length > 0 && (
                  <div className="sources-block">
                    <p className="sources-label">
                      Sources used ({item.sources.length})
                    </p>
                    <div className="sources-list">
                      {item.sources.map((source, sourceIndex) => (
                        <div key={sourceIndex} className="source-chip">
                          <span className="source-chip-title">
                            [{sourceIndex + 1}]{" "}
                            {/^https?:\/\//.test(source.url || "") ? (
                              <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a>
                            ) : source.title}
                          </span>
                          <span className="source-chip-section">
                            {source.section}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
            </div>
          </div>
        ))}

        {loading && (
          <div className="moment-row assistant">
            <div className="moment-card assistant thinking" role="status" aria-live="polite">
              <p>
                {messages[messages.length - 1]?.ui === "ask_location"
                  ? "Searching nearby facilities and checking their websites. This can take a few seconds..."
                  : "Thinking..."}
              </p>
            </div>
          </div>
        )}
        <div ref={bottom} />
      </main>

      {/* ================= INPUT ================= */}

      <div className="input-bar">
        <input
          type="text"
          aria-label="Message"
          placeholder="Describe a symptom or ask a question"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={loading}
        />
        <PhotoButton
          question={message}
          disabled={loading}
          onStart={(text) => {
            setMessage("");
            addChatMessage("user", text);
            setLoading(true);
          }}
          onDone={(answer, tier) => {
            addChatMessage("assistant", answer, tier);
            setLoading(false);
          }}
        />
        <MicButton
          language={language}
          disabled={loading}
          onText={(text) => setMessage((old) => `${old} ${text}`.trim())}
          onError={(text) => addChatMessage("assistant", text)}
        />
        <button className="send" onClick={sendMessage} disabled={loading || !message.trim()}>
          {loading ? "..." : "Send"}
        </button>
      </div>

      <p className="chat-note">In an emergency call 112. This assistant can make mistakes.</p>
    </div>
  );
}

export default App;