// Single source of truth for the 14 modules.
// The homepage showcase, the /modules/:slug pages and the navigation all read this file.
//
// status (kept honest on purpose):
//   "live"      - has its own screen in the app today        (appView = the /app/<view> route)
//   "assistant" - works through the AI assistant chat today, no separate screen yet
//   "planned"   - not built yet; the page says so and offers no button
import {
  MessageCircle, Stethoscope, Pill, FileSearch, FolderOpen, BookOpen, BellRing,
  Siren, MapPin, Salad, UserRound, History, ClipboardList, LifeBuoy,
} from "lucide-react";

export const STATUS_LABEL = {
  live: "Available",
  assistant: "Works in the assistant",
  planned: "Planned",
};

export const MODULES = [
  {
    slug: "ai-assistant", title: "AI Healthcare Assistant", icon: MessageCircle, status: "live", appView: "chat",
    short: "Describe how you feel. It decides how urgent it is before it answers.",
    long: "Each message is checked for risk first, then sent to the right specialised agent. The reply tells you what to do next, in your language, and always says clearly that it is guidance and not a diagnosis.",
    points: ["Urgency check before every reply: emergency, see a doctor soon, self-care or information", "Replies in the language you write in", "A short “How I handled this” trace under each reply", "Remembers useful context between conversations"],
  },
  {
    slug: "symptom-assessment", title: "Symptom Assessment", icon: Stethoscope, status: "live", appView: "symptoms",
    short: "Symptoms you mention are kept as a timeline you can look back on.",
    long: "Today this is a symptom timeline built from your conversations. A structured step-by-step assessment form is still to come.",
    points: ["Symptoms picked up from your chats", "Shown in date order", "Urgency is decided in the assistant, not on this page"],
  },
  {
    slug: "medicine-information", title: "Medicine Information", icon: Pill, status: "assistant", appView: "chat",
    short: "Ask what a medicine is for and what to be careful about.",
    long: "A dedicated medicine agent answers medicine questions inside the assistant, using the healthcare knowledge base. It does not prescribe or change doses.",
    points: ["Answers grounded in the knowledge base with sources shown", "No dose changes or prescriptions", "Has no separate page in the app yet"],
  },
  {
    slug: "report-analysis", title: "Medical Reports Analysis", icon: FileSearch, status: "live", appView: "medical-records",
    short: "Upload a report and ask questions about it in plain language.",
    long: "Upload a report or prescription, have the text read from it, and ask questions about that document. Your files are stored encrypted.",
    points: ["Upload PDFs and images", "Text is read from the document", "Ask questions about one specific record", "Stored encrypted"],
  },
  {
    slug: "health-records", title: "Health Records", icon: FolderOpen, status: "live", appView: "records",
    short: "Conditions, medicines and allergies the assistant has noted for you.",
    long: "Health details you mention in conversation are picked out and kept as a record you can review. Only you can see yours.",
    points: ["Built from your own conversations", "Each account sees only its own data", "You can erase everything from the menu"],
  },
  {
    slug: "health-journal", title: "Health Journal", icon: BookOpen, status: "planned", appView: null,
    short: "Daily notes, mood and wellness entries in one timeline.",
    long: "Not built yet. It needs its own storage and endpoints first, so there is no screen to open and nothing is simulated.",
    points: ["Daily entries", "Mood and wellness tracking", "Needs backend work first"],
  },
  {
    slug: "reminders", title: "Medication Reminders", icon: BellRing, status: "live", appView: "reminders",
    short: "Set medicine reminders and see what is due.",
    long: "Create reminders, see which are due, and cancel them. You can also ask the assistant to set one for you.",
    points: ["Create and cancel reminders", "Due reminders listed first", "Can be created from chat"],
  },
  {
    slug: "emergency", title: "Emergency Assistance", icon: Siren, status: "assistant", appView: "chat",
    short: "Danger signs trigger first-aid steps and a clear instruction to call for help.",
    long: "Emergency detection runs before anything else, with fixed rules rather than a model guess, so it keeps working even if the AI service is down. In India, call 112 for any emergency.",
    points: ["Rule-based detection runs first", "First-aid guidance and a call-now instruction", "Works even if the AI service fails", "Has no separate page in the app yet"],
  },
  {
    slug: "hospital-discovery", title: "Hospital & Doctor Discovery", icon: MapPin, status: "live", appView: "hospitals",
    short: "Find hospitals near you in Maharashtra, with call and directions links.",
    long: "Search by PIN code or area. Results show contact details where available, say when a listing has not been checked with the hospital, and link to directions. You can also send an appointment request.",
    points: ["Maharashtra coverage", "Call and directions links", "Listings not confirmed by the hospital are labelled", "Appointment requests under Appointments"],
  },
  {
    slug: "diet-recommendations", title: "Diet & Health Recommendations", icon: Salad, status: "assistant", appView: "chat",
    short: "General diet and fitness guidance through the assistant.",
    long: "A diet and fitness agent gives general guidance in chat. It is not a personalised diet plan.",
    points: ["General guidance only", "Has no separate page in the app yet"],
  },
  {
    slug: "profile", title: "Patient Profile", icon: UserRound, status: "live", appView: "profile",
    short: "Your details and preferences, under your control.",
    long: "View and update your profile. The assistant uses it so you don't repeat yourself.",
    points: ["Edit your profile", "Erase your data from the menu"],
  },
  {
    slug: "history", title: "Conversation History", icon: History, status: "live", appView: "history",
    short: "Look back at earlier conversations.",
    long: "Review past conversations and clear them whenever you choose.",
    points: ["Browse past chats", "Clear history on request"],
  },
  {
    slug: "summaries", title: "Automated Health Summaries", icon: ClipboardList, status: "live", appView: "summary",
    short: "A readable summary of what you've discussed and recorded.",
    long: "Generated from your own conversations and records, so it can be shared with a doctor.",
    points: ["Generated from your data only", "Refreshes as you add information"],
  },
  {
    slug: "feedback", title: "Feedback & Support", icon: LifeBuoy, status: "planned", appView: null,
    short: "Report a problem or send feedback.",
    long: "Not built yet. It needs a feedback endpoint and storage first.",
    points: ["Needs backend work first"],
  },
];

export const bySlug = (slug) => MODULES.find((m) => m.slug === slug);
export const appPath = (m) => (m.appView === "dashboard" ? "/app" : `/app/${m.appView}`);
