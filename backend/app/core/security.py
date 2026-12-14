import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ==================================================
# PASSWORDS
# ==================================================

# bcrypt only reads the first 72 bytes, so longer passwords are refused instead of silently truncated.
MAX_PASSWORD_BYTES = 72
MIN_PASSWORD_LENGTH = 8

_COMMON_PASSWORDS = {
    "password", "password1", "password12", "password123", "password1234", "passw0rd",
    "12345678", "123456789", "1234567890", "qwerty123", "qwertyuiop", "iloveyou1",
    "admin123", "welcome1", "welcome123", "letmein123", "abc12345", "changeme123",
    "healthcare", "healthcare1", "healthcare123",
}


def validate_password_strength(password: str, email: str = "", name: str = "") -> None:
    """Raise ValueError with a plain-language message if the password is too weak."""

    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise ValueError("Password must contain at least one letter and one number")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS:
        raise ValueError("That password is too common. Please choose a different one")
    local_part = (email or "").split("@")[0].lower()
    if len(local_part) >= 4 and local_part in lowered:
        raise ValueError("Password must not contain your email name")
    if len(set(password)) < 4:
        raise ValueError("Password is too repetitive")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return pwd_context.verify(plain_password, password_hash)
    except ValueError:
        return False


# ==================================================
# ACCESS TOKENS (short-lived JWT, tied to a server-side session)
# ==================================================

def create_access_token(data: dict, expires_minutes: Optional[int] = None, session_id: Optional[str] = None) -> str:
    now = datetime.now(timezone.utc)
    to_encode = data.copy()
    to_encode.update({
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        "jti": uuid.uuid4().hex,
        "type": "access",
    })
    if session_id:
        to_encode["sid"] = session_id
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None
    if payload.get("type") != "access":
        return None
    return payload


# ==================================================
# OPAQUE TOKENS (refresh token, emailed one-time links)
# Only the SHA-256 hash is ever stored.
# ==================================================

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(a: str, b: str) -> bool:
    return hmac.compare_digest(a or "", b or "")


def new_session_id() -> str:
    return uuid.uuid4().hex


def new_refresh_token(session_id: str) -> Tuple[str, str]:
    """Return (token_for_the_client, hash_to_store). Format: <session_id>.<random secret>."""
    secret = secrets.token_urlsafe(48)
    return f"{session_id}.{secret}", hash_token(secret)


def split_refresh_token(token: str) -> Optional[Tuple[str, str]]:
    if not token or token.count(".") != 1:
        return None
    session_id, secret = token.split(".", 1)
    if len(session_id) != 32 or not secret:
        return None
    return session_id, secret


def new_one_time_token() -> Tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)
