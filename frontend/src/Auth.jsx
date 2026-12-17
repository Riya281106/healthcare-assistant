import { useEffect, useState } from "react";
import { authRequest } from "./api.js";

// Links in emails look like  /?verify_token=...  or  /?reset_token=...
// They are read once, then removed from the address bar so the token is not
// left in the browser history or copied by accident.
function readLinkToken(name) {
  const params = new URLSearchParams(window.location.search);
  return params.get(name) || "";
}

function stripTokensFromUrl() {
  window.history.replaceState({}, "", window.location.pathname);
}

const PASSWORD_HINT =
  "At least 8 characters, with a letter and a number. Avoid common passwords.";

function Auth({ onLoginSuccess }) {
  const [verifyToken] = useState(() => readLinkToken("verify_token"));
  const [resetToken] = useState(() => readLinkToken("reset_token"));

  const [mode, setMode] = useState(resetToken ? "reset" : readLinkToken("mode") === "register" ? "register" : "login");

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");

  const [error, setError] = useState("");
  const [notice, setNotice] = useState(verifyToken ? "Verifying your email address..." : "");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!verifyToken) return;
    authRequest("/verify-email", { token: verifyToken })
      .then(() => setNotice("Your email address is verified. You can log in."))
      .catch((err) => {
        setNotice("");
        setError(err.message);
      })
      .finally(stripTokensFromUrl);
  }, [verifyToken]);

  const switchMode = (next) => {
    setMode(next);
    setError("");
    setNotice("");
    setPassword("");
    setConfirm("");
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setNotice("");

    if (mode === "forgot") {
      if (!email.trim()) {
        setError("Please enter your email address.");
        return;
      }
    } else if (mode === "reset") {
      if (!password) {
        setError("Please enter a new password.");
        return;
      }
      if (password !== confirm) {
        setError("The two passwords do not match.");
        return;
      }
    } else {
      if (!email.trim() || !password.trim()) {
        setError("Please enter both email and password.");
        return;
      }
      if (mode === "register" && !name.trim()) {
        setError("Please enter your name.");
        return;
      }
    }

    setLoading(true);

    try {
      if (mode === "forgot") {
        const data = await authRequest("/forgot-password", { email: email.trim() });
        setNotice(data.detail);
      } else if (mode === "reset") {
        await authRequest("/reset-password", { token: resetToken, new_password: password });
        stripTokensFromUrl();
        setMode("login");
        setPassword("");
        setConfirm("");
        setNotice("Password changed. Please log in with your new password.");
      } else {
        const body =
          mode === "register"
            ? { name: name.trim(), email: email.trim(), password }
            : { email: email.trim(), password };

        const data = await authRequest(mode === "register" ? "/register" : "/login", body);
        onLoginSuccess(data);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const titles = {
    login: "Log in",
    register: "Create account",
    forgot: "Reset your password",
    reset: "Choose a new password",
  };

  const buttonText = {
    login: "Log in",
    register: "Sign up",
    forgot: "Send reset link",
    reset: "Change password",
  };

  return (
    <div className="auth-page">
      <form className="auth-card" onSubmit={handleSubmit} noValidate>
        <h2>{titles[mode]}</h2>

        {mode === "register" && (
          <input
            type="text"
            placeholder="Name"
            autoComplete="name"
            aria-label="Name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        )}

        {mode !== "reset" && (
          <input
            type="email"
            placeholder="Email"
            autoComplete="email"
            aria-label="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        )}

        {mode !== "forgot" && (
          <input
            type="password"
            placeholder={mode === "reset" ? "New password" : "Password"}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            aria-label={mode === "reset" ? "New password" : "Password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        )}

        {mode === "reset" && (
          <input
            type="password"
            placeholder="Repeat new password"
            autoComplete="new-password"
            aria-label="Repeat new password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
          />
        )}

        {(mode === "register" || mode === "reset") && (
          <p className="auth-hint">{PASSWORD_HINT}</p>
        )}

        {error && (
          <p className="auth-error" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="auth-notice" role="status">
            {notice}
          </p>
        )}

        <button type="submit" disabled={loading}>
          {loading ? "Please wait..." : buttonText[mode]}
        </button>

        <p className="auth-switch">
          {mode === "login" && (
            <>
              <span onClick={() => switchMode("forgot")}>Forgot password?</span>
              <br />
              No account? <span onClick={() => switchMode("register")}>Sign up</span>
            </>
          )}
          {mode === "register" && (
            <>
              Already have an account?{" "}
              <span onClick={() => switchMode("login")}>Log in</span>
            </>
          )}
          {(mode === "forgot" || mode === "reset") && (
            <span onClick={() => switchMode("login")}>Back to log in</span>
          )}
        </p>
      </form>
    </div>
  );
}

export default Auth;
