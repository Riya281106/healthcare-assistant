from fastapi import Depends, Header, HTTPException, Request, status
from starlette.concurrency import run_in_threadpool

from app.core import auth_db
from app.core.client_ip import client_ip
from app.core.config import settings
from app.core.database import get_user_by_id
from app.core.request_context import set_user_id
from app.core.security import decode_access_token


async def get_session_user(request: Request, authorization: str = Header(None)):
    """
    Resolves the logged-in user from the Bearer access token AND checks that the
    server-side session behind the token is still active (so logout, password
    change and refresh-token theft detection take effect immediately).

    This does not require a verified email, so verification and logout still work.

    Async on purpose: it records the user id in the request context (for log
    lines) in the request's own task, so the sync endpoint that runs afterwards
    in a worker thread inherits it.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header.",
        )

    token = authorization.removeprefix("Bearer ").strip()
    payload = decode_access_token(token)

    if not payload or "sub" not in payload or not payload.get("sid"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")

    try:
        user_pk = int(payload["sub"])
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")

    session = await run_in_threadpool(auth_db.get_session, payload["sid"])
    if not auth_db.session_is_active(session) or session["user_id"] != user_pk:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")

    user = await run_in_threadpool(get_user_by_id, user_pk)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User no longer exists.")

    set_user_id(user["id"])
    request.state.user_id = str(user["id"])

    user["session_id"] = payload["sid"]
    user["email_verified"] = bool(user.get("email_verified"))

    return user


async def get_current_user(user=Depends(get_session_user)):
    """Like get_session_user, and also enforces email verification when REQUIRE_EMAIL_VERIFICATION=1."""

    if settings.REQUIRE_EMAIL_VERIFICATION and not user["email_verified"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address first.",
        )

    return user


def get_admin_user(request: Request, current_user=Depends(get_current_user)):
    """Only users whose role is 'admin' (stored in the database) may pass."""

    if current_user.get("role") != "admin":
        auth_db.audit(
            "admin_access_denied",
            outcome="denied",
            actor_user_id=current_user["id"],
            target=request.url.path,
            ip=client_ip(request),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )

    return current_user
