import logging
import os
from dotenv import load_dotenv

load_dotenv()


def _parse_admin_emails(raw: str):
    return {e.strip().lower() for e in (raw or "").split(",") if e.strip()}


class Settings:
    APP_NAME: str = "Agentic AI Healthcare Assistant"
    APP_VERSION: str = "0.1.0"

    SECRET_KEY: str = os.getenv("SECRET_KEY")
    JWT_ALGORITHM: str = "HS256"
    # Short-lived access token; the browser renews it with a rotating refresh token.
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
    REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "14"))

    # Account lockout after repeated wrong passwords.
    MAX_FAILED_LOGINS: int = int(os.getenv("MAX_FAILED_LOGINS", "5"))
    LOCKOUT_MINUTES: int = int(os.getenv("LOCKOUT_MINUTES", "15"))

    # One-time emailed links (verify email, reset password).
    EMAIL_VERIFY_TOKEN_HOURS: int = int(os.getenv("EMAIL_VERIFY_TOKEN_HOURS", "48"))
    PASSWORD_RESET_TOKEN_MINUTES: int = int(os.getenv("PASSWORD_RESET_TOKEN_MINUTES", "30"))
    # When 1, login is refused until the email address is verified.
    REQUIRE_EMAIL_VERIFICATION: bool = os.getenv("REQUIRE_EMAIL_VERIFICATION", "0").strip().lower() in ("1", "true", "yes")
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")

    # Outgoing mail. With no SMTP_HOST the message is written to the server log
    # (development only: the log then contains the link).
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "no-reply@healthcare-assistant.local")

    # Number of reverse proxies in front of the app that you control. 0 = use the
    # socket address. Needed so rate limits/lockouts see the real client address.
    TRUSTED_PROXY_COUNT: int = int(os.getenv("TRUSTED_PROXY_COUNT", "0"))

    # Comma-separated emails that become administrators, but ONLY once that email
    # address has been verified (so nobody can claim it by registering first).
    # Empty = nobody is bootstrapped as admin.
    ADMIN_EMAILS = _parse_admin_emails(os.getenv("ADMIN_EMAILS", ""))

    # My Medical Records limits.
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "10"))
    MAX_RECORDS_PER_USER: int = int(os.getenv("MAX_RECORDS_PER_USER", "100"))

    # Maximum length of one chat message (characters).
    MAX_MESSAGE_CHARS: int = int(os.getenv("MAX_MESSAGE_CHARS", "2000"))

    # Browser origins allowed to call the API (comma-separated).
    CORS_ORIGINS = [
        o.strip()
        for o in os.getenv(
            "BACKEND_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if o.strip()
    ]

    # Appointment requests: the sandbox "demo partner hospital" that confirms
    # instantly. Clearly labelled DEMO everywhere it appears. Off by default; set to 1 for a demo.
    DEMO_PARTNER_ENABLED: bool = os.getenv("DEMO_PARTNER_ENABLED", "0").strip() not in ("0", "false", "no")

    # The API docs page (/docs) is handy while developing; it is OFF unless you set ENABLE_DOCS=1.
    ENABLE_DOCS: bool = os.getenv("ENABLE_DOCS", "0").strip() not in ("0", "false", "no")


settings = Settings()

if not settings.SECRET_KEY:
    raise ValueError(
        "SECRET_KEY is missing. Please add it to your .env file."
    )

if len(settings.SECRET_KEY) < 32:
    logging.getLogger("config").warning(
        "SECRET_KEY is shorter than 32 characters. Use a long random value, e.g. "
        "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
    )


# The sample values in .env.example are public. Using one as a real key would
# make every token and every encrypted field effectively unprotected.
for _name in ("SECRET_KEY", "DATA_ENCRYPTION_KEY"):
    _value = os.getenv(_name) or ""
    if _value.lower().startswith("change-me"):
        raise ValueError(
            f"{_name} is still the placeholder from .env.example. Generate a real one with: "
            "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )
