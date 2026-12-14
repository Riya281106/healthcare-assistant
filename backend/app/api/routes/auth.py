from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import get_session_user
from app.core import auth_db
from app.core.client_ip import client_ip
from app.core.config import settings
from app.core.database import create_user, get_user_by_email, get_user_by_id
from app.core.mailer import send_email
from app.core.rate_limit import RateLimiter
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_one_time_token,
    new_refresh_token,
    new_session_id,
    split_refresh_token,
    tokens_match,
    verify_password,
)
from app.schemas.auth_schema import (
    ChangePasswordRequest,
    EmailRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenOnlyRequest,
    TokenResponse,
    UserPublic,
)

router = APIRouter()

# Brute-force protection (per server process). On top of these, an account is
# locked for LOCKOUT_MINUTES after MAX_FAILED_LOGINS wrong passwords (stored in the database).
#   login: 8 tries per 5 minutes for one email from one address, 40 per 5 minutes per address
#   register: 10 new accounts per hour per address
login_limiter = RateLimiter(max_calls=8, window_seconds=300)
login_ip_limiter = RateLimiter(max_calls=40, window_seconds=300)
register_limiter = RateLimiter(max_calls=10, window_seconds=3600)
refresh_limiter = RateLimiter(max_calls=60, window_seconds=300)
forgot_ip_limiter = RateLimiter(max_calls=10, window_seconds=3600)
forgot_email_limiter = RateLimiter(max_calls=3, window_seconds=3600)
resend_limiter = RateLimiter(max_calls=3, window_seconds=3600)
reset_limiter = RateLimiter(max_calls=10, window_seconds=3600)

# A real bcrypt hash of a random string. Checked when the email is unknown so that
# "no such account" and "wrong password" take the same time (no account probing).
_DUMMY_HASH = hash_password("not-a-real-password-just-for-timing")

_LOCKED_MESSAGE = "Too many failed login attempts. Please wait a few minutes or reset your password."
_INVALID_LINK = "This link is invalid or has expired."
_REFRESH_INVALID = "Your session has expired. Please log in again."


def reset_limiters() -> None:
    for limiter in (
        login_limiter, login_ip_limiter, register_limiter, refresh_limiter,
        forgot_ip_limiter, forgot_email_limiter, resend_limiter, reset_limiter,
    ):
        limiter.reset()


def _client_ip(http: Request) -> str:
    return client_ip(http)


def _public(user: dict) -> UserPublic:
    return UserPublic(
        id=user["id"],
        name=user["name"],
        email=user["email"],
        role=user.get("role") or "user",
        email_verified=bool(user.get("email_verified")),
    )


def _maybe_bootstrap_admin(user: dict) -> dict:
    """Listed ADMIN_EMAILS become admins, but only after proving they own the address."""

    fresh = get_user_by_id(user["id"]) or user

    if (
        (fresh.get("email") or "").lower() in settings.ADMIN_EMAILS
        and fresh.get("email_verified")
        and fresh.get("role") != "admin"
    ):
        auth_db.set_role(fresh["id"], "admin")
        auth_db.audit("role_granted", actor_user_id=fresh["id"], target=f"user:{fresh['id']}", detail={"role": "admin", "via": "ADMIN_EMAILS"})
        fresh = get_user_by_id(fresh["id"]) or fresh

    return fresh


def _issue_tokens(user: dict, http: Request) -> TokenResponse:

    session_id = new_session_id()
    refresh_token, refresh_hash = new_refresh_token(session_id)

    auth_db.create_session(
        session_id, user["id"], refresh_hash, settings.REFRESH_TOKEN_EXPIRE_DAYS,
        ip=_client_ip(http), user_agent=http.headers.get("user-agent"),
    )

    return TokenResponse(
        access_token=create_access_token({"sub": str(user["id"])}, session_id=session_id),
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=_public(user),
    )


def _send_verification_email(user: dict) -> None:

    token, token_hash = new_one_time_token()
    auth_db.create_one_time_token(
        user["id"], "verify_email", token_hash, timedelta(hours=settings.EMAIL_VERIFY_TOKEN_HOURS)
    )
    link = f"{settings.FRONTEND_URL}/?verify_token={token}"
    send_email(
        user["email"],
        "Verify your email address",
        f"Hello {user['name']},\n\nPlease confirm your email address by opening this link "
        f"(valid for {settings.EMAIL_VERIFY_TOKEN_HOURS} hours):\n\n{link}\n\n"
        "If you did not create this account, you can ignore this message.",
    )


# ==================================================
# REGISTER / LOGIN
# ==================================================

@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, http: Request):
    ip = _client_ip(http)

    if not register_limiter.allow(ip):
        raise HTTPException(status_code=429, detail="Too many sign-ups from this device. Please try again later.")

    existing = get_user_by_email(payload.email)
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    password_hash = hash_password(payload.password)
    user = create_user(payload.name, payload.email, password_hash)

    auth_db.audit("register", actor_user_id=user["id"], ip=ip)
    _send_verification_email(user)

    return _issue_tokens(user, http)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, http: Request):
    email = payload.email.lower()
    ip = _client_ip(http)

    if not login_ip_limiter.allow(ip) or not login_limiter.allow(f"{ip}|{email}"):
        auth_db.audit("login", outcome="rate_limited", ip=ip)
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts. Please wait a few minutes and try again.",
        )

    user = get_user_by_email(email)

    if not user:
        verify_password(payload.password, _DUMMY_HASH)
        auth_db.audit("login", outcome="failed", ip=ip, detail={"reason": "unknown_email"})
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    state = auth_db.get_auth_user(user["id"]) or {}

    if auth_db.is_locked(state):
        auth_db.audit("login", outcome="locked", actor_user_id=user["id"], ip=ip)
        raise HTTPException(status_code=429, detail=_LOCKED_MESSAGE)

    if not verify_password(payload.password, user["password_hash"]):
        just_locked = auth_db.record_failed_login(user["id"], settings.MAX_FAILED_LOGINS, settings.LOCKOUT_MINUTES)
        auth_db.audit("login", outcome="failed", actor_user_id=user["id"], ip=ip, detail={"reason": "wrong_password"})
        if just_locked:
            auth_db.audit("account_locked", outcome="locked", actor_user_id=user["id"], ip=ip,
                          detail={"minutes": settings.LOCKOUT_MINUTES})
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    auth_db.clear_failed_logins(user["id"])

    user = _maybe_bootstrap_admin(user)

    if settings.REQUIRE_EMAIL_VERIFICATION and not user.get("email_verified"):
        auth_db.audit("login", outcome="unverified", actor_user_id=user["id"], ip=ip)
        raise HTTPException(status_code=403, detail="Please verify your email address first. Check your inbox for the link.")

    auth_db.audit("login", actor_user_id=user["id"], ip=ip)

    return _issue_tokens(user, http)


# ==================================================
# REFRESH / LOGOUT / ME
# ==================================================

@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, http: Request):
    """Exchange a refresh token for a new access token AND a new refresh token (rotation)."""

    ip = _client_ip(http)

    if not refresh_limiter.allow(ip):
        raise HTTPException(status_code=429, detail="Too many requests. Please wait a moment.")

    parts = split_refresh_token(payload.refresh_token)
    if not parts:
        raise HTTPException(status_code=401, detail=_REFRESH_INVALID)

    session_id, secret = parts
    session = auth_db.get_session(session_id)

    if not auth_db.session_is_active(session):
        raise HTTPException(status_code=401, detail=_REFRESH_INVALID)

    presented = hash_token(secret)

    if not tokens_match(presented, session["refresh_hash"]):
        if session.get("previous_refresh_hash") and tokens_match(presented, session["previous_refresh_hash"]):
            # An already-used refresh token came back: it may have been stolen. End the session.
            auth_db.revoke_session(session_id, "refresh_token_reuse")
            auth_db.audit("refresh_reuse_detected", outcome="revoked", actor_user_id=session["user_id"], ip=ip)
        raise HTTPException(status_code=401, detail=_REFRESH_INVALID)

    user = get_user_by_id(session["user_id"])
    if not user:
        raise HTTPException(status_code=401, detail=_REFRESH_INVALID)

    new_token, new_hash = new_refresh_token(session_id)

    if not auth_db.rotate_refresh(session_id, new_hash, presented, settings.REFRESH_TOKEN_EXPIRE_DAYS):
        raise HTTPException(status_code=401, detail=_REFRESH_INVALID)

    return TokenResponse(
        access_token=create_access_token({"sub": str(user["id"])}, session_id=session_id),
        refresh_token=new_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=_public(user),
    )


@router.post("/logout")
def logout(http: Request, payload: LogoutRequest = None, user=Depends(get_session_user)):
    """End THIS session: its access token and refresh token stop working immediately."""

    auth_db.revoke_session(user["session_id"], "logout")
    auth_db.audit("logout", actor_user_id=user["id"], ip=_client_ip(http))

    return {"logged_out": True}


@router.post("/logout-all")
def logout_all(http: Request, user=Depends(get_session_user)):
    """End every session of this account (all devices)."""

    count = auth_db.revoke_user_sessions(user["id"], "logout_all")
    auth_db.audit("logout_all", actor_user_id=user["id"], ip=_client_ip(http), detail={"sessions": count})

    return {"logged_out": True, "sessions_ended": count}


@router.get("/me", response_model=UserPublic)
def me(user=Depends(get_session_user)):
    return _public(user)


# ==================================================
# EMAIL VERIFICATION
# ==================================================

@router.post("/verify-email")
def verify_email(payload: TokenOnlyRequest, http: Request):

    ip = _client_ip(http)

    if not reset_limiter.allow(ip):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a while.")

    user_id = auth_db.consume_one_time_token("verify_email", hash_token(payload.token))

    if user_id is None:
        auth_db.audit("verify_email", outcome="failed", ip=ip)
        raise HTTPException(status_code=400, detail=_INVALID_LINK)

    auth_db.mark_email_verified(user_id)
    user = get_user_by_id(user_id)
    if user:
        _maybe_bootstrap_admin(user)
    auth_db.audit("verify_email", actor_user_id=user_id, ip=ip)

    return {"verified": True}


@router.post("/resend-verification")
def resend_verification(http: Request, user=Depends(get_session_user)):

    if user["email_verified"]:
        return {"sent": False, "detail": "Your email is already verified."}

    if not resend_limiter.allow(str(user["id"])):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")

    _send_verification_email(user)
    auth_db.audit("verification_resent", actor_user_id=user["id"], ip=_client_ip(http))

    return {"sent": True}


# ==================================================
# PASSWORD RESET / CHANGE
# ==================================================

@router.post("/forgot-password")
def forgot_password(payload: EmailRequest, http: Request):
    """Always answers the same way, whether or not the address has an account."""

    ip = _client_ip(http)

    if not forgot_ip_limiter.allow(ip) or not forgot_email_limiter.allow(payload.email):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")

    user = get_user_by_email(payload.email)

    if user:
        token, token_hash = new_one_time_token()
        auth_db.create_one_time_token(
            user["id"], "reset_password", token_hash, timedelta(minutes=settings.PASSWORD_RESET_TOKEN_MINUTES)
        )
        link = f"{settings.FRONTEND_URL}/?reset_token={token}"
        send_email(
            user["email"],
            "Reset your password",
            f"Hello {user['name']},\n\nUse this link to choose a new password "
            f"(valid for {settings.PASSWORD_RESET_TOKEN_MINUTES} minutes, one use only):\n\n{link}\n\n"
            "If you did not ask for this, ignore this message; your password has not changed.",
        )
        auth_db.audit("password_reset_requested", actor_user_id=user["id"], ip=ip)
    else:
        auth_db.audit("password_reset_requested", outcome="unknown_email", ip=ip)

    return {"detail": "If an account exists for that email, a reset link has been sent."}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, http: Request):

    ip = _client_ip(http)

    if not reset_limiter.allow(ip):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a while.")

    user_id = auth_db.consume_one_time_token("reset_password", hash_token(payload.token))

    if user_id is None:
        auth_db.audit("password_reset", outcome="failed", ip=ip)
        raise HTTPException(status_code=400, detail=_INVALID_LINK)

    user = get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=400, detail=_INVALID_LINK)

    auth_db.set_password_hash(user_id, hash_password(payload.new_password))
    # Opening the emailed link proves the person controls the address.
    auth_db.mark_email_verified(user_id)
    ended = auth_db.revoke_user_sessions(user_id, "password_reset")
    _maybe_bootstrap_admin(user)
    auth_db.audit("password_reset", actor_user_id=user_id, ip=ip, detail={"sessions_ended": ended})

    return {"reset": True}


@router.post("/change-password")
def change_password(payload: ChangePasswordRequest, http: Request, user=Depends(get_session_user)):

    ip = _client_ip(http)

    full = get_user_by_id(user["id"])
    if not full or not verify_password(payload.current_password, full["password_hash"]):
        auth_db.audit("password_change", outcome="failed", actor_user_id=user["id"], ip=ip)
        raise HTTPException(status_code=400, detail="Your current password is not correct.")

    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="Choose a password different from the current one.")

    auth_db.set_password_hash(user["id"], hash_password(payload.new_password))
    ended = auth_db.revoke_user_sessions(user["id"], "password_change", except_session_id=user["session_id"])
    auth_db.audit("password_change", actor_user_id=user["id"], ip=ip, detail={"other_sessions_ended": ended})

    return {"changed": True, "other_sessions_ended": ended}
