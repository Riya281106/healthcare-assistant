"""
Database layer for authentication state: sessions, one-time tokens, audit log,
account lockout and roles.

Kept separate from database.py (already very large). Every statement uses
bound parameters. Secrets (refresh tokens, emailed tokens) are stored only as
SHA-256 hashes, so a leaked database file cannot be used to log in.

Times are stored as ISO-8601 UTC text and compared in Python.
"""

import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.core import database


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# ==================================================
# SCHEMA (additive and safe to run on an existing database)
# ==================================================

_USER_COLUMNS = {
    "role": "TEXT DEFAULT 'user'",
    "email_verified": "INTEGER DEFAULT 0",
    "failed_login_count": "INTEGER DEFAULT 0",
    "locked_until": "TEXT",
    "password_changed_at": "TEXT",
}


def ensure_schema(connection) -> None:
    """Called from init_db(). Adds columns/tables if missing; never drops anything."""

    import sqlite3

    for name, ddl in _USER_COLUMNS.items():
        try:
            connection.execute(f"ALTER TABLE users ADD COLUMN {name} {ddl}")
        except sqlite3.OperationalError:
            pass  # already there

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_sessions (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            refresh_hash TEXT NOT NULL,
            previous_refresh_hash TEXT,
            created_at TEXT NOT NULL,
            last_used_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            revoked_reason TEXT,
            ip TEXT,
            user_agent TEXT
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions (user_id)"
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS one_time_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            purpose TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_one_time_tokens_user ON one_time_tokens (user_id, purpose)"
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            actor_user_id INTEGER,
            action TEXT NOT NULL,
            outcome TEXT NOT NULL,
            target TEXT,
            ip TEXT,
            detail TEXT
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_log_action ON audit_log (action, id)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_log_actor ON audit_log (actor_user_id, id)"
    )


# ==================================================
# AUDIT LOG
# ==================================================

def audit(
    action: str,
    outcome: str = "success",
    actor_user_id: Optional[int] = None,
    target: Optional[str] = None,
    ip: Optional[str] = None,
    detail: Optional[dict] = None,
) -> None:
    """Append one audit record. Never raises: auditing must not break the request.

    `detail` must never contain passwords, tokens or medical content."""

    try:
        connection = database.get_connection()
        try:
            connection.execute(
                "INSERT INTO audit_log (created_at, actor_user_id, action, outcome, target, ip, detail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    _iso(_now()),
                    actor_user_id,
                    action,
                    outcome,
                    target,
                    ip,
                    json.dumps(detail) if detail else None,
                ),
            )
            connection.commit()
        finally:
            connection.close()
    except Exception:
        from app.core.logging_config import get_logger
        get_logger("audit").exception("could not write audit record for %s", action)


def list_audit(limit: int = 100, action: Optional[str] = None) -> list:

    connection = database.get_connection()
    try:
        if action:
            rows = connection.execute(
                "SELECT * FROM audit_log WHERE action = ? ORDER BY id DESC LIMIT ?", (action, limit)
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        connection.close()


# ==================================================
# SESSIONS (refresh tokens)
# ==================================================

def create_session(session_id: str, user_id: int, refresh_hash: str, ttl_days: int,
                   ip: Optional[str], user_agent: Optional[str]) -> None:

    now = _now()
    connection = database.get_connection()
    try:
        connection.execute(
            "INSERT INTO auth_sessions (id, user_id, refresh_hash, created_at, last_used_at, expires_at, ip, user_agent) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id, user_id, refresh_hash, _iso(now), _iso(now),
                _iso(now + timedelta(days=ttl_days)), ip, (user_agent or "")[:200],
            ),
        )
        connection.commit()
    finally:
        connection.close()


def get_session(session_id: str) -> Optional[dict]:

    connection = database.get_connection()
    try:
        row = connection.execute("SELECT * FROM auth_sessions WHERE id = ?", (session_id,)).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def session_is_active(session: Optional[dict]) -> bool:

    if not session or session.get("revoked_at"):
        return False
    expires = _parse(session.get("expires_at"))
    return bool(expires and expires > _now())


def rotate_refresh(session_id: str, new_hash: str, old_hash: str, ttl_days: int) -> bool:
    """Swap the refresh hash only if the stored one still equals old_hash (atomic compare-and-set)."""

    now = _now()
    connection = database.get_connection()
    try:
        cursor = connection.execute(
            "UPDATE auth_sessions SET refresh_hash = ?, previous_refresh_hash = ?, last_used_at = ?, expires_at = ? "
            "WHERE id = ? AND refresh_hash = ? AND revoked_at IS NULL",
            (new_hash, old_hash, _iso(now), _iso(now + timedelta(days=ttl_days)), session_id, old_hash),
        )
        connection.commit()
        return cursor.rowcount == 1
    finally:
        connection.close()


def revoke_session(session_id: str, reason: str) -> bool:

    connection = database.get_connection()
    try:
        cursor = connection.execute(
            "UPDATE auth_sessions SET revoked_at = ?, revoked_reason = ? WHERE id = ? AND revoked_at IS NULL",
            (_iso(_now()), reason, session_id),
        )
        connection.commit()
        return cursor.rowcount == 1
    finally:
        connection.close()


def revoke_user_sessions(user_id: int, reason: str, except_session_id: Optional[str] = None) -> int:

    connection = database.get_connection()
    try:
        if except_session_id:
            cursor = connection.execute(
                "UPDATE auth_sessions SET revoked_at = ?, revoked_reason = ? "
                "WHERE user_id = ? AND revoked_at IS NULL AND id != ?",
                (_iso(_now()), reason, user_id, except_session_id),
            )
        else:
            cursor = connection.execute(
                "UPDATE auth_sessions SET revoked_at = ?, revoked_reason = ? WHERE user_id = ? AND revoked_at IS NULL",
                (_iso(_now()), reason, user_id),
            )
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()


# ==================================================
# ONE-TIME TOKENS (email verification, password reset)
# ==================================================

def create_one_time_token(user_id: int, purpose: str, token_hash: str, ttl: timedelta) -> None:

    now = _now()
    connection = database.get_connection()
    try:
        # A new request invalidates older unused links for the same purpose.
        connection.execute(
            "UPDATE one_time_tokens SET used_at = ? WHERE user_id = ? AND purpose = ? AND used_at IS NULL",
            (_iso(now), user_id, purpose),
        )
        connection.execute(
            "INSERT INTO one_time_tokens (user_id, purpose, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, purpose, token_hash, _iso(now + ttl), _iso(now)),
        )
        connection.commit()
    finally:
        connection.close()


def consume_one_time_token(purpose: str, token_hash: str) -> Optional[int]:
    """Return the user id and mark the token used, or None if unknown/expired/already used."""

    now = _now()
    connection = database.get_connection()
    try:
        row = connection.execute(
            "SELECT id, user_id, expires_at FROM one_time_tokens "
            "WHERE purpose = ? AND token_hash = ? AND used_at IS NULL",
            (purpose, token_hash),
        ).fetchone()
        if not row:
            return None
        expires = _parse(row["expires_at"])
        if not expires or expires <= now:
            return None
        cursor = connection.execute(
            "UPDATE one_time_tokens SET used_at = ? WHERE id = ? AND used_at IS NULL", (_iso(now), row["id"])
        )
        connection.commit()
        return row["user_id"] if cursor.rowcount == 1 else None
    finally:
        connection.close()


# ==================================================
# USERS: role, verification, lockout, password
# ==================================================

def get_auth_user(user_id: int) -> Optional[dict]:

    connection = database.get_connection()
    try:
        row = connection.execute(
            "SELECT id, name, email, role, email_verified, failed_login_count, locked_until FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def is_locked(user: dict) -> bool:
    until = _parse(user.get("locked_until"))
    return bool(until and until > _now())


def record_failed_login(user_id: int, max_failures: int, lockout_minutes: int) -> bool:
    """Count a wrong password. Returns True if this attempt locked the account."""

    connection = database.get_connection()
    try:
        row = connection.execute("SELECT failed_login_count FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            return False
        count = (row["failed_login_count"] or 0) + 1
        locked = count >= max_failures
        connection.execute(
            "UPDATE users SET failed_login_count = ?, locked_until = ? WHERE id = ?",
            (0 if locked else count, _iso(_now() + timedelta(minutes=lockout_minutes)) if locked else None, user_id),
        )
        connection.commit()
        return locked
    finally:
        connection.close()


def clear_failed_logins(user_id: int) -> None:

    connection = database.get_connection()
    try:
        connection.execute("UPDATE users SET failed_login_count = 0, locked_until = NULL WHERE id = ?", (user_id,))
        connection.commit()
    finally:
        connection.close()


def set_password_hash(user_id: int, password_hash: str) -> None:

    connection = database.get_connection()
    try:
        connection.execute(
            "UPDATE users SET password = ?, password_changed_at = ?, failed_login_count = 0, locked_until = NULL WHERE id = ?",
            (password_hash, _iso(_now()), user_id),
        )
        connection.commit()
    finally:
        connection.close()


def mark_email_verified(user_id: int) -> None:

    connection = database.get_connection()
    try:
        connection.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (user_id,))
        connection.commit()
    finally:
        connection.close()


def set_role(user_id: int, role: str) -> None:

    if role not in ("user", "admin"):
        raise ValueError("unknown role")

    connection = database.get_connection()
    try:
        connection.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        connection.commit()
    finally:
        connection.close()
