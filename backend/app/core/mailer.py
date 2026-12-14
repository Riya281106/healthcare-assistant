"""
Outgoing email for verification and password-reset links.

* SMTP_HOST set  -> the message is sent through that SMTP server (STARTTLS).
* SMTP_HOST empty -> DEVELOPMENT MODE: the message is written to the server log
  and kept in `OUTBOX` (used by tests). The log then contains the one-time link,
  so never run production without SMTP_HOST.

Sending never raises into the request: a mail failure is logged and reported
as False so "forgot password" cannot be used to learn whether an address exists.
"""

import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger("mailer")

# In development mode every message is also kept here (most recent last).
OUTBOX: list = []


def send_email(to: str, subject: str, body: str) -> bool:

    if not settings.SMTP_HOST:
        OUTBOX.append({"to": to, "subject": subject, "body": body})
        del OUTBOX[:-50]
        logger.warning("DEV MAIL (no SMTP_HOST set) to=%s subject=%s\n%s", to, subject, body)
        return True

    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(message)
        return True
    except Exception:
        logger.exception("could not send email")
        return False
