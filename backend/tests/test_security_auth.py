"""
Phase 2 security tests: password policy, sessions and refresh-token rotation,
logout, lockout, password reset, email verification, admin role, audit log.
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

import app.core.database as database
from app.core import auth_db
from app.core.config import settings
from app.core.security import create_access_token, validate_password_strength

from tests.conftest import last_mail_token, register

GOOD = "Sturdy-Pass-42"
NEW_GOOD = "Another-Pass-77"


def rows(sql, params=()):
    connection = database.get_connection()
    try:
        return [dict(r) for r in connection.execute(sql, params).fetchall()]
    finally:
        connection.close()


def execute(sql, params=()):
    connection = database.get_connection()
    try:
        connection.execute(sql, params)
        connection.commit()
    finally:
        connection.close()


def login(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- password policy

@pytest.mark.parametrize("password,reason", [
    ("short1", "at least 8"),
    ("onlyletters", "letter and one number"),
    ("12345678901", "letter and one number"),
    ("password123", "too common"),
    ("zzzz1111", "repetitive"),
    ("alice-pass-1", "email name"),
    ("a1" + "x" * 80, "at most 72"),
])
def test_weak_passwords_are_rejected(client, password, reason):
    r = client.post("/api/auth/register", json={"name": "Alice", "email": "alice@example.com", "password": password})
    assert r.status_code == 422
    assert reason in json.dumps(r.json())


def test_strong_password_is_accepted():
    validate_password_strength(GOOD, email="someone@example.com")


def test_password_is_stored_as_bcrypt_hash_not_plaintext(client, alice):
    stored = rows("SELECT password FROM users WHERE id = ?", (alice["id"],))[0]["password"]
    assert stored.startswith("$2") and GOOD not in stored


# ---------------------------------------------------------------- tokens and sessions

def test_register_and_login_return_access_and_refresh_tokens(client, alice):
    r = login(client, "alice@example.com", GOOD)
    assert r.status_code == 200
    body = r.json()
    assert body["refresh_token"] and body["access_token"]
    assert body["expires_in"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    assert body["user"]["role"] == "user"


def test_access_token_is_short_lived():
    assert settings.ACCESS_TOKEN_EXPIRE_MINUTES <= 30


def test_expired_access_token_is_rejected(client, alice):
    session_id = rows("SELECT id FROM auth_sessions WHERE user_id = ?", (alice["id"],))[0]["id"]
    expired = create_access_token({"sub": str(alice["id"])}, expires_minutes=-5, session_id=session_id)
    assert client.get("/api/health-records", headers=bearer(expired)).status_code == 401


def test_token_without_session_is_rejected(client, alice):
    legacy = create_access_token({"sub": str(alice["id"])})          # no sid claim
    assert client.get("/api/health-records", headers=bearer(legacy)).status_code == 401


def test_refresh_token_cannot_be_used_as_access_token(client, alice):
    assert client.get("/api/health-records", headers=bearer(alice["refresh_token"])).status_code == 401


def test_refresh_rotates_the_refresh_token(client, alice):
    r = client.post("/api/auth/refresh", json={"refresh_token": alice["refresh_token"]})
    assert r.status_code == 200
    new = r.json()
    assert new["refresh_token"] != alice["refresh_token"]
    assert client.get("/api/health-records", headers=bearer(new["access_token"])).status_code == 200


def test_reusing_an_old_refresh_token_revokes_the_session(client, alice):
    first = client.post("/api/auth/refresh", json={"refresh_token": alice["refresh_token"]}).json()

    # The OLD token is presented again (as a thief would): the whole session is ended...
    replay = client.post("/api/auth/refresh", json={"refresh_token": alice["refresh_token"]})
    assert replay.status_code == 401

    # ...so even the legitimate newer tokens stop working.
    assert client.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 401
    assert client.get("/api/health-records", headers=bearer(first["access_token"])).status_code == 401
    assert [a["action"] for a in auth_db.list_audit(10) if a["action"] == "refresh_reuse_detected"]


@pytest.mark.parametrize("bad", ["", "garbage", "a.b", "0" * 32 + ".nope", "0" * 32 + "." + "x" * 60])
def test_malformed_or_unknown_refresh_tokens_are_rejected(client, bad):
    assert client.post("/api/auth/refresh", json={"refresh_token": bad}).status_code == 401


def test_refresh_token_is_stored_only_as_a_hash(client, alice):
    secret = alice["refresh_token"].split(".", 1)[1]
    stored = rows("SELECT refresh_hash, previous_refresh_hash FROM auth_sessions")[0]
    assert secret not in json.dumps(stored)
    assert len(stored["refresh_hash"]) == 64


def test_logout_kills_access_and_refresh_tokens_immediately(client, alice):
    assert client.post("/api/auth/logout", headers=alice["headers"]).status_code == 200
    assert client.get("/api/health-records", headers=alice["headers"]).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": alice["refresh_token"]}).status_code == 401


def test_logout_requires_login(client):
    assert client.post("/api/auth/logout").status_code == 401


def test_logout_all_ends_every_device(client, alice):
    other = login(client, "alice@example.com", GOOD).json()
    assert client.post("/api/auth/logout-all", headers=alice["headers"]).json()["sessions_ended"] == 2
    assert client.get("/api/health-records", headers=bearer(other["access_token"])).status_code == 401


def test_logging_out_one_device_keeps_the_other(client, alice):
    other = login(client, "alice@example.com", GOOD).json()
    client.post("/api/auth/logout", headers=alice["headers"])
    assert client.get("/api/health-records", headers=bearer(other["access_token"])).status_code == 200


def test_me_endpoint(client, alice):
    body = client.get("/api/auth/me", headers=alice["headers"]).json()
    assert body["email"] == "alice@example.com" and body["role"] == "user" and body["email_verified"] is False


def test_deleting_the_account_removes_its_sessions(client, alice):
    client.delete("/api/me/data?delete_account=true", headers=alice["headers"])
    assert rows("SELECT * FROM auth_sessions WHERE user_id = ?", (alice["id"],)) == []
    assert client.post("/api/auth/refresh", json={"refresh_token": alice["refresh_token"]}).status_code == 401


# ---------------------------------------------------------------- lockout

def test_account_locks_after_repeated_wrong_passwords(client, alice):
    for _ in range(settings.MAX_FAILED_LOGINS):
        assert login(client, "alice@example.com", "wrong-Pass-1").status_code == 401

    locked = login(client, "alice@example.com", GOOD)       # even the right password is refused
    assert locked.status_code == 429 and "Too many" in locked.json()["detail"]

    actions = [a["action"] for a in auth_db.list_audit(50)]
    assert "account_locked" in actions


def test_lock_expires_and_success_resets_the_counter(client, alice):
    for _ in range(settings.MAX_FAILED_LOGINS):
        login(client, "alice@example.com", "wrong-Pass-1")

    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    execute("UPDATE users SET locked_until = ? WHERE id = ?", (past, alice["id"]))

    assert login(client, "alice@example.com", GOOD).status_code == 200
    state = rows("SELECT failed_login_count, locked_until FROM users WHERE id = ?", (alice["id"],))[0]
    assert state["failed_login_count"] == 0 and state["locked_until"] is None


def test_failures_below_the_limit_do_not_lock(client, alice):
    for _ in range(settings.MAX_FAILED_LOGINS - 1):
        login(client, "alice@example.com", "wrong-Pass-1")
    assert login(client, "alice@example.com", GOOD).status_code == 200


def test_locking_one_account_does_not_affect_another(client, alice, bob):
    for _ in range(settings.MAX_FAILED_LOGINS):
        login(client, "alice@example.com", "wrong-Pass-1")
    assert login(client, "bob@example.com", GOOD).status_code == 200


# ---------------------------------------------------------------- email verification

def test_verification_email_is_sent_on_register_and_link_verifies(client, alice):
    token = last_mail_token("alice@example.com", "verify_token")
    assert client.post("/api/auth/verify-email", json={"token": token}).json() == {"verified": True}
    assert client.get("/api/auth/me", headers=alice["headers"]).json()["email_verified"] is True


def test_verification_link_is_single_use(client, alice):
    token = last_mail_token("alice@example.com", "verify_token")
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_invalid_verification_token(client):
    assert client.post("/api/auth/verify-email", json={"token": "nope"}).status_code == 400


def test_expired_verification_token(client, alice):
    token = last_mail_token("alice@example.com", "verify_token")
    execute("UPDATE one_time_tokens SET expires_at = ?", ((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),))
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_one_time_tokens_are_stored_hashed(client, alice):
    token = last_mail_token("alice@example.com", "verify_token")
    assert token not in json.dumps(rows("SELECT * FROM one_time_tokens"))


def test_resend_verification(client, alice):
    assert client.post("/api/auth/resend-verification", headers=alice["headers"]).json() == {"sent": True}
    newest = last_mail_token("alice@example.com", "verify_token")
    assert client.post("/api/auth/verify-email", json={"token": newest}).status_code == 200
    assert client.post("/api/auth/resend-verification", headers=alice["headers"]).json()["sent"] is False


def test_resending_invalidates_the_older_link(client, alice):
    old = last_mail_token("alice@example.com", "verify_token")
    client.post("/api/auth/resend-verification", headers=alice["headers"])
    assert client.post("/api/auth/verify-email", json={"token": old}).status_code == 400


def test_unverified_user_can_use_app_by_default(client, alice):
    assert client.get("/api/health-records", headers=alice["headers"]).status_code == 200


def test_verification_can_be_made_mandatory(client, monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    account = register(client, "Carol", "carol@example.com")

    assert client.get("/api/health-records", headers=account["headers"]).status_code == 403
    assert client.get("/api/auth/me", headers=account["headers"]).status_code == 200      # still allowed
    assert login(client, "carol@example.com", GOOD).status_code == 403

    token = last_mail_token("carol@example.com", "verify_token")
    client.post("/api/auth/verify-email", json={"token": token})
    assert client.get("/api/health-records", headers=account["headers"]).status_code == 200
    assert login(client, "carol@example.com", GOOD).status_code == 200


# ---------------------------------------------------------------- password reset / change

def test_forgot_password_answer_is_identical_for_unknown_email(client, alice):
    a = client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    b = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert a.status_code == b.status_code == 200 and a.json() == b.json()


def test_reset_flow_end_to_end(client, alice):
    client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    token = last_mail_token("alice@example.com", "reset_token")

    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": NEW_GOOD}).status_code == 200

    assert login(client, "alice@example.com", GOOD).status_code == 401           # old password dead
    assert login(client, "alice@example.com", NEW_GOOD).status_code == 200
    # every existing session was ended
    assert client.get("/api/health-records", headers=alice["headers"]).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": alice["refresh_token"]}).status_code == 401


def test_reset_link_is_single_use(client, alice):
    client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    token = last_mail_token("alice@example.com", "reset_token")
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": NEW_GOOD}).status_code == 200
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "Third-Pass-99"}).status_code == 400


def test_reset_link_expires(client, alice):
    client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    token = last_mail_token("alice@example.com", "reset_token")
    execute("UPDATE one_time_tokens SET expires_at = ?", ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),))
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": NEW_GOOD}).status_code == 400


def test_reset_rejects_weak_new_password(client, alice):
    client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    token = last_mail_token("alice@example.com", "reset_token")
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "password123"}).status_code == 422
    # the token was not burned by the rejected attempt
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": NEW_GOOD}).status_code == 200


def test_reset_unlocks_a_locked_account(client, alice):
    for _ in range(settings.MAX_FAILED_LOGINS):
        login(client, "alice@example.com", "wrong-Pass-1")
    client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    token = last_mail_token("alice@example.com", "reset_token")
    client.post("/api/auth/reset-password", json={"token": token, "new_password": NEW_GOOD})
    assert login(client, "alice@example.com", NEW_GOOD).status_code == 200


def test_a_verification_token_cannot_reset_a_password(client, alice):
    token = last_mail_token("alice@example.com", "verify_token")
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": NEW_GOOD}).status_code == 400


def test_forgot_password_is_rate_limited_per_email(client, alice):
    codes = [client.post("/api/auth/forgot-password", json={"email": "alice@example.com"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_change_password(client, alice):
    other = login(client, "alice@example.com", GOOD).json()

    wrong = client.post("/api/auth/change-password", headers=alice["headers"],
                        json={"current_password": "nope-Pass-1", "new_password": NEW_GOOD})
    assert wrong.status_code == 400

    ok = client.post("/api/auth/change-password", headers=alice["headers"],
                     json={"current_password": GOOD, "new_password": NEW_GOOD})
    assert ok.status_code == 200 and ok.json()["other_sessions_ended"] == 1

    assert client.get("/api/health-records", headers=alice["headers"]).status_code == 200            # this device stays
    assert client.get("/api/health-records", headers=bearer(other["access_token"])).status_code == 401
    assert login(client, "alice@example.com", NEW_GOOD).status_code == 200


def test_change_password_rejects_weak_and_same(client, alice):
    weak = client.post("/api/auth/change-password", headers=alice["headers"],
                       json={"current_password": GOOD, "new_password": "password123"})
    same = client.post("/api/auth/change-password", headers=alice["headers"],
                       json={"current_password": GOOD, "new_password": GOOD})
    assert weak.status_code == 422 and same.status_code == 400


# ---------------------------------------------------------------- roles

def test_new_users_are_not_admins_even_with_admin_email_until_verified(client):
    account = register(client, "Admin", "admin@example.com")        # listed in ADMIN_EMAILS
    r = client.post("/api/rag/reindex", headers=account["headers"])
    assert r.status_code == 403                                      # registering first does not grant admin
    assert client.get("/api/auth/me", headers=account["headers"]).json()["role"] == "user"


def test_admin_email_becomes_admin_after_verification(client, admin):
    assert client.get("/api/auth/me", headers=admin["headers"]).json()["role"] == "admin"
    assert [a for a in auth_db.list_audit(50) if a["action"] == "role_granted"]


def test_role_comes_from_database_not_from_email_list(client, alice, monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_EMAILS", {"alice@example.com"})
    assert client.post("/api/rag/reindex", headers=alice["headers"]).status_code == 403   # listed but unverified, role still 'user'
    auth_db.set_role(alice["id"], "admin")
    monkeypatch.setattr(
        "app.api.routes.rag.load_knowledge_base",
        lambda force=False: {"total_chunks": 0, "files_processed": 0, "files_skipped": 0},
    )
    assert client.post("/api/rag/reindex", headers=alice["headers"]).status_code == 200


def test_unknown_role_cannot_be_set():
    with pytest.raises(ValueError):
        auth_db.set_role(1, "superuser")


def test_denied_admin_access_is_audited(client, alice):
    client.post("/api/rag/reindex", headers=alice["headers"])
    denied = [a for a in auth_db.list_audit(20) if a["action"] == "admin_access_denied"]
    assert denied and denied[0]["actor_user_id"] == alice["id"]


# ---------------------------------------------------------------- audit log

def test_audit_log_records_security_events(client, alice):
    login(client, "alice@example.com", "wrong-Pass-1")
    login(client, "alice@example.com", GOOD)
    client.post("/api/auth/logout", headers=alice["headers"])

    entries = auth_db.list_audit(50)
    seen = {(e["action"], e["outcome"]) for e in entries}
    assert ("register", "success") in seen
    assert ("login", "failed") in seen
    assert ("login", "success") in seen
    assert ("logout", "success") in seen


def test_audit_log_never_contains_secrets(client, alice):
    login(client, "alice@example.com", "wrong-Pass-1")
    client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    token = last_mail_token("alice@example.com", "reset_token")
    client.post("/api/auth/reset-password", json={"token": token, "new_password": NEW_GOOD})

    dump = json.dumps(auth_db.list_audit(100))
    for secret in (GOOD, NEW_GOOD, "wrong-Pass-1", token, alice["refresh_token"], alice["access_token"]):
        assert secret not in dump


def test_failed_login_for_unknown_email_is_audited_without_revealing_it(client):
    login(client, "nobody@example.com", GOOD)
    entry = [e for e in auth_db.list_audit(5) if e["action"] == "login"][0]
    assert entry["outcome"] == "failed" and "nobody@example.com" not in json.dumps(entry)


def test_data_erasure_is_audited(client, alice):
    client.delete("/api/me/data", headers=alice["headers"])
    assert [e for e in auth_db.list_audit(20) if e["action"] == "data_erased"]


def test_audit_write_failure_never_breaks_the_request(client, alice, monkeypatch):
    def boom():
        raise sqlite3.OperationalError("disk full")
    monkeypatch.setattr(database, "get_connection", boom)
    auth_db.audit("anything")          # must not raise


# ---------------------------------------------------------------- client address

class _Req:
    def __init__(self, headers, host="10.0.0.9"):
        self.headers = headers
        self.client = type("C", (), {"host": host})()


def test_client_ip_ignores_forwarded_header_by_default(monkeypatch):
    from app.core.client_ip import client_ip
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 0)
    assert client_ip(_Req({"x-forwarded-for": "1.2.3.4"})) == "10.0.0.9"


def test_client_ip_uses_proxy_entry_and_ignores_spoofed_prefix(monkeypatch):
    from app.core.client_ip import client_ip
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 1)
    # the client sent "6.6.6.6"; our proxy appended the real address
    assert client_ip(_Req({"x-forwarded-for": "6.6.6.6, 203.0.113.5"})) == "203.0.113.5"


def test_client_ip_falls_back_when_header_missing(monkeypatch):
    from app.core.client_ip import client_ip
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 2)
    assert client_ip(_Req({"x-forwarded-for": "203.0.113.5"})) == "10.0.0.9"


# ---------------------------------------------------------------- safer defaults and migration

def test_docs_and_demo_partner_are_off_by_default():
    # Checks the defaults written in the code. A developer's own backend/.env (which may
    # switch these on) is deliberately ignored by disabling load_dotenv in the subprocess.
    import os, subprocess, sys
    env = {k: v for k, v in os.environ.items() if k not in ("ENABLE_DOCS", "DEMO_PARTNER_ENABLED")}
    code = (
        "import dotenv; dotenv.load_dotenv = lambda *a, **k: False; "
        "from app.core.config import settings as s; print(s.ENABLE_DOCS, s.DEMO_PARTNER_ENABLED)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, env=env, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    assert out.stdout.split()[-2:] == ["False", "False"], out.stderr


def test_schema_migration_upgrades_an_old_database_and_is_repeatable(tmp_path, monkeypatch):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT UNIQUE NOT NULL, "
                "password TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    old.execute("INSERT INTO users (name, email, password) VALUES ('Old', 'old@example.com', 'hash')")
    old.commit(); old.close()

    monkeypatch.setattr(database, "DATABASE_NAME", path)
    database.init_db()
    database.init_db()                                   # running twice must be harmless

    user = database.get_user_by_email("old@example.com")
    assert user["role"] == "user" and user["email_verified"] == 0
    tables = {r["name"] for r in rows("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"auth_sessions", "one_time_tokens", "audit_log"} <= tables


# ---------------------------------------------------------------- mailer

def test_dev_mailer_records_message_when_no_smtp(monkeypatch):
    from app.core import mailer
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    assert mailer.send_email("x@example.com", "Hi", "body") is True
    assert mailer.OUTBOX[-1]["to"] == "x@example.com"


def test_smtp_mailer_sends_with_starttls_and_login(monkeypatch):
    from app.core import mailer
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["host"], sent["port"] = host, port
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context): sent["tls"] = True
        def login(self, user, password): sent["login"] = (user, password)
        def send_message(self, message): sent["to"] = message["To"]

    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_USER", "u")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "p")
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)

    assert mailer.send_email("x@example.com", "Hi", "body") is True
    assert sent == {"host": "smtp.example.com", "port": 587, "tls": True, "login": ("u", "p"), "to": "x@example.com"}


def test_smtp_failure_is_reported_not_raised(monkeypatch):
    from app.core import mailer

    def boom(*a, **k):
        raise OSError("connection refused")

    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(mailer.smtplib, "SMTP", boom)
    assert mailer.send_email("x@example.com", "Hi", "body") is False


def test_forgot_password_still_answers_200_when_mail_fails(client, alice, monkeypatch):
    monkeypatch.setattr("app.api.routes.auth.send_email", lambda *a, **k: False)
    assert client.post("/api/auth/forgot-password", json={"email": "alice@example.com"}).status_code == 200
