import { BrowserRouter, Route, Routes } from "react-router-dom";
import App from "./App.jsx";
import PublicLayout from "./public/PublicLayout.jsx";
import Landing from "./public/Landing.jsx";
import ModulePage from "./public/ModulePage.jsx";
import AdminPage from "./AdminPage.jsx";
import NotFound from "./public/NotFound.jsx";

// Public site: /, /modules/:slug
// Signed-in application (existing screens, unchanged): /app and /app/:view
// Admin portal: added later, once the backend admin endpoints exist (Phase 11).
export default function AppRoutes() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<Landing />} />
          <Route path="/modules/:slug" element={<ModulePage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/app" element={<App />} />
        <Route path="/app/:view" element={<App />} />
      </Routes>
    </BrowserRouter>
  );
}
