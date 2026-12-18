import time
import uuid

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import get_current_user
from app.api.routes.admin import router as admin_router
from app.api.routes.auth import router as auth_router
from app.api.routes.conversation import router as conversation_router
from app.api.routes.profile import router as profile_router
from app.api.routes.rag import router as rag_router
from app.api.routes.records import router as records_router
from app.api.routes.media import router as media_router
from app.api.routes.hospitals import router as hospitals_router
from app.api.routes.reminder import router as reminder_router
from app.api.routes.summary import router as summary_router
from app.core.auth_db import audit
from app.core.client_ip import client_ip
from app.core.config import settings
from app.core.database import (
    cancel_appointment,
    delete_all_user_data,
    find_duplicate_memory,
    list_appointments,
    get_health_records,
    get_recent_messages,
    get_symptom_history,
    init_db,
    save_health_record,
    save_message,
    save_user_memory,
)
from app.core.logging_config import get_logger, setup_logging
from app.core.rate_limit import RateLimiter
from app.core.request_context import reset_request_id, set_request_id
from app.schemas.chat_schema import ChatRequest
from app.services.agents.emergency_agent import run_emergency_agent
from app.services.agents.orchestrator import build_standard_response, orchestrate
from app.services.conversation_summary_service import update_conversation_summary_if_needed
from app.services.health_record_extractor import extract_health_record
from app.services.memory_extractor import extract_memories
from app.utils.emergency_detector import detect_emergency
from app.utils.language import get_language_pinned, get_reply_language, resolve_language
from app.services import session_context

setup_logging()
logger = get_logger("api")

# 30 chat messages per minute per user. Messages that look like an emergency
# are never rate-limited.
chat_limiter = RateLimiter(max_calls=30, window_seconds=60)
# Emergency-looking messages are never blocked by the normal limit, but they do get a
# much higher one so a loop of "chest pain" cannot be used to burn the AI quota.
emergency_limiter = RateLimiter(max_calls=120, window_seconds=60)


# ==================================================
# FASTAPI APPLICATION
# ==================================================

app = FastAPI(
    title="Agentic Healthcare Assistant API",
    description="Backend API for Agentic Healthcare Assistant",
    version="1.0.0",
    docs_url="/docs" if settings.ENABLE_DOCS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.ENABLE_DOCS else None,
)


# ==================================================
# CORS CONFIGURATION
# ==================================================

# Refuse oversized uploads before the body is read. Registered before CORS so that
# the browser still receives CORS headers on the refusal and can show the message.
@app.middleware("http")
async def limit_upload_size(request: Request, call_next):

    path = request.url.path.rstrip("/")
    if request.method == "POST" and path in ("/api/records", "/api/media/image", "/api/media/transcribe"):
        length = request.headers.get("content-length")
        if not length or not length.isdigit():
            return JSONResponse(status_code=411, content={"detail": "Upload size is missing."})
        # 64 KB allowance for the form fields around the file.
        if int(length) > settings.MAX_UPLOAD_MB * 1024 * 1024 + 64 * 1024:
            return JSONResponse(
                status_code=413,
                content={"detail": f"The file is larger than {settings.MAX_UPLOAD_MB} MB."},
            )

    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,          # the app uses a bearer token, not cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID"],
)


# ==================================================
# REQUEST ID + ACCESS LOG
# Every log line for a request carries the same id, and the id is
# returned in the X-Request-ID response header so a user-reported
# error can be matched to the server log.
# ==================================================

@app.middleware("http")
async def request_context_middleware(request: Request, call_next):

    request_id = uuid.uuid4().hex[:12]
    token = set_request_id(request_id)
    started = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        logger.exception("unhandled error %s %s", request.method, request.url.path)
        response = JSONResponse(
            status_code=500,
            content={"detail": "Something went wrong on our side. Please try again. (ref " + request_id + ")"},
        )

    elapsed_ms = (time.perf_counter() - started) * 1000
    user_id = getattr(request.state, "user_id", "-")

    logger.info(
        "%s %s -> %s in %.0fms (user=%s)",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
        user_id,
    )

    response.headers["X-Request-ID"] = request_id
    # Basic browser hardening. Health data must never be cached by the browser or a proxy.
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    reset_request_id(token)
    return response


# ==================================================
# ROUTERS
# ==================================================

app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(profile_router)
app.include_router(conversation_router)
app.include_router(reminder_router)
app.include_router(summary_router)
app.include_router(rag_router)
app.include_router(records_router)
app.include_router(media_router)
app.include_router(hospitals_router)
app.include_router(admin_router)


# ==================================================
# STARTUP EVENT
# ==================================================

@app.on_event("startup")
def startup_event():

    logger.info("starting healthcare assistant API")

    init_db()

    logger.info("database initialized")

    from app.core.crypto import has_dedicated_key
    if not has_dedicated_key():
        logger.warning(
            "DATA_ENCRYPTION_KEY is not set: medical data is encrypted with a key derived from "
            "SECRET_KEY. Set a dedicated DATA_ENCRYPTION_KEY and keep a safe copy of it."
        )

    try:

        from app.services.rag.knowledge_loader import load_knowledge_base

        rag_result = load_knowledge_base(force=False)

        logger.info(
            "RAG knowledge base ready: %s chunks indexed (%s file(s) re-embedded, %s unchanged)",
            rag_result["total_chunks"],
            rag_result["files_processed"],
            rag_result["files_skipped"],
        )

    except Exception as e:

        logger.warning("RAG knowledge base failed to load on startup: %s", e)

    logger.info("backend ready")


# ==================================================
# ROOT ENDPOINT
# ==================================================

@app.get("/")
def root():

    return {
        "message": "Agentic Healthcare Assistant Backend Running",
        "status": "active"
    }


# ==================================================
# CHAT API
#
# Plain `def` (not `async def`): FastAPI runs it in a worker thread, so a
# slow LLM call no longer freezes the whole server for every other user.
# The user comes from the login token, never from the request body.
# ==================================================

def _normalize_result(result) -> dict:

    if not isinstance(result, dict):
        result = {
            "response": (
                result if isinstance(result, str)
                else "I am sorry, but I could not process your request."
            )
        }

    failed_ai = str(result.get("response", "")).startswith("I am currently unable to generate a response")
    if failed_ai:
        # The model call failed: do not show "sources used" next to an answer that never used them.
        result = {**result, "sources": [], "rag_used": False, "urgency_tier": "normal"}

    return {
        "response": result.get("response", "I am sorry, I could not generate a response."),
        "intent": result.get("intent", "GENERAL"),
        "urgency_tier": result.get("urgency_tier", "normal"),
        "agent": result.get("agent", "GENERAL_AGENT"),
        "next_action": result.get("next_action", "GENERAL_AGENT"),
        "rag_used": result.get("rag_used", False),
        "sources": result.get("sources", []),
        "language": result.get("language") or get_reply_language() or "en",
        "language_pinned": get_language_pinned(),
        "facilities": result.get("facilities", []),
        "ui": result.get("ui", "text"),
        "booking_url": result.get("booking_url"),
        "booking_verified": result.get("booking_verified"),
        "quick_replies": result.get("quick_replies", []),
        "appointment": result.get("appointment"),
        "trace": result.get("trace", []),
    }


def _save_extras(user_id: str, message: str, response_text: str, intent: str) -> None:
    """Background: remember facts the user stated and log a health record. Never fatal."""

    try:

        for memory in extract_memories(message):

            duplicate = find_duplicate_memory(
                user_id=user_id,
                memory_type=memory["memory_type"],
                memory_content=memory["memory_content"]
            )

            if not duplicate:
                save_user_memory(
                    user_id=user_id,
                    memory_type=memory["memory_type"],
                    memory_content=memory["memory_content"]
                )

    except Exception:
        logger.exception("could not save memories")

    try:

        health_record = extract_health_record(
            user_message=message,
            ai_response=response_text,
            intent=intent
        )

        if health_record:
            save_health_record(
                user_id=user_id,
                record_type=health_record["record_type"],
                record_content=health_record["record_content"],
                symptom_name=health_record.get("symptom_name"),
                severity=health_record.get("severity"),
                duration_text=health_record.get("duration_text")
            )

    except Exception:
        logger.exception("could not save health record")


@app.post("/api/chat")
def chat(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user)
):

    user_id = str(current_user["id"])
    message = request.message
    started = time.perf_counter()

    try:
        looks_like_emergency = detect_emergency(message) is not None
    except Exception:
        # The safety check itself must never be the thing that fails the request.
        logger.exception("emergency detector crashed; treating the message as a possible emergency")
        looks_like_emergency = True

    limiter = emergency_limiter if looks_like_emergency else chat_limiter

    if not limiter.allow(user_id):
        raise HTTPException(
            status_code=429,
            detail="You are sending messages too quickly. Please wait a moment and try again."
        )

    logger.info("chat request received (message_chars=%d)", len(message))

    # ---- conversation history (never let a DB hiccup block an emergency reply)
    try:
        history = get_recent_messages(user_id=user_id, limit=5)
    except Exception:
        logger.exception("could not load history; continuing without it")
        history = []

    # ---- run the agents
    try:

        result = orchestrate(
            message=message,
            history=history,
            user_id=user_id,
            ui_language=request.language
        )

    except Exception:

        logger.exception("orchestrator failed")

        try:
            assessment = detect_emergency(message)
        except Exception:
            assessment = None
            looks_like_emergency = True

        if assessment is None and not looks_like_emergency:
            raise HTTPException(
                status_code=503,
                detail="The assistant is temporarily unavailable. Please try again in a moment."
            )

        # LLM/RAG is down but the message is an emergency: still give the safety reply.
        try:
            fallback_lang, _ = resolve_language(message, ui_language=request.language)
            result = build_standard_response(
                result=run_emergency_agent(message, assessment, fallback_lang),
                intent="EMERGENCY",
                next_action="EMERGENCY_AGENT",
                language=fallback_lang
            )
        except Exception:
            logger.exception("emergency agent failed; sending the hard-coded safety message")
            result = {
                "response": (
                    "This could be a medical emergency. Please call 112 (India's national emergency "
                    "number) right now, or 108 for an ambulance in most states. If you are thinking "
                    "of harming yourself, call Tele-MANAS on 14416 or 1800-891-4416. "
                    "I'm an AI assistant and can't examine you."
                ),
                "intent": "EMERGENCY",
                "urgency_tier": "emergency",
                "agent": "EMERGENCY_AGENT",
            }

    normalized_result = _normalize_result(result)

    # ---- everything below is bookkeeping: failures are logged, never fatal,
    # because the person already has their answer.
    try:

        save_message(user_id=user_id, role="user", message=message)
        save_message(user_id=user_id, role="assistant", message=normalized_result["response"])

    except Exception:
        logger.exception("could not save chat messages")

    # Memory and health-record extraction can call the AI model. They run AFTER the reply
    # has been sent, so the person never waits for them, and never for emergency messages.
    if normalized_result["urgency_tier"] != "emergency":
        background_tasks.add_task(
            _save_extras, user_id, message, normalized_result["response"], normalized_result["intent"]
        )

    background_tasks.add_task(
        update_conversation_summary_if_needed,
        user_id,
        normalized_result["intent"]
    )

    logger.info(
        "chat completed intent=%s tier=%s agent=%s rag=%s in %.0fms",
        normalized_result["intent"],
        normalized_result["urgency_tier"],
        normalized_result["agent"],
        normalized_result["rag_used"],
        (time.perf_counter() - started) * 1000,
    )

    return normalized_result


# ==================================================
# HEALTH RECORDS LIST API  (own records only)
# ==================================================

@app.get("/api/health-records")
def health_records_list(current_user=Depends(get_current_user)):

    try:

        records = get_health_records(user_id=str(current_user["id"]), limit=100)

        return {"records": records}

    except Exception:

        logger.exception("health records lookup failed")

        raise HTTPException(status_code=500, detail="Could not load health records.")


# ==================================================
# SYMPTOM HISTORY API  (own symptoms only)
# ==================================================

@app.get("/api/symptoms")
def symptom_history(current_user=Depends(get_current_user)):

    try:

        records = get_symptom_history(user_id=str(current_user["id"]), limit=200)

        return {"symptoms": records}

    except Exception:

        logger.exception("symptom history lookup failed")

        raise HTTPException(status_code=500, detail="Could not load symptom history.")


# ==================================================
# CARE-NAVIGATION DATA CONTROLS  (view / delete what the assistant remembers
# for hospital search: your PIN or area, chosen language, last results shown)
# ==================================================

@app.get("/api/care-navigation/state")
def care_navigation_state(current_user=Depends(get_current_user)):

    return {"stored": session_context.export_all(str(current_user["id"]))}


@app.delete("/api/care-navigation/state")
def care_navigation_state_delete(current_user=Depends(get_current_user)):

    session_context.clear_all(str(current_user["id"]))

    return {"deleted": True}


# NOTE: the old unauthenticated GET /api/chat/history?user_id=... was removed.
# Use the authenticated GET /api/conversations/history instead.


# ==================================================
# APPOINTMENT REQUESTS  (own requests only)
# ==================================================

@app.get("/api/appointments")
def appointments_list(current_user=Depends(get_current_user)):

    return {"appointments": list_appointments(str(current_user["id"]))}


@app.post("/api/appointments/{ref}/cancel")
def appointments_cancel(ref: str, current_user=Depends(get_current_user)):

    updated = cancel_appointment(str(current_user["id"]), ref)

    if not updated:
        raise HTTPException(status_code=404, detail="No active appointment request with that reference.")

    return {"appointment": updated}


# ==================================================
# DELETE MY DATA  (privacy control)
# ==================================================

@app.delete("/api/me/data")
def delete_my_data(request: Request, delete_account: bool = False, current_user=Depends(get_current_user)):
    """Erase this user's chats, records, memories, reminders, summaries and appointment requests.
    With ?delete_account=true the login itself is removed as well."""

    counts = delete_all_user_data(str(current_user["id"]), delete_account=delete_account)

    logger.info("user erased their data (account_deleted=%s)", delete_account)
    audit(
        "data_erased",
        actor_user_id=current_user["id"],
        ip=client_ip(request),
        detail={"account_deleted": bool(delete_account)},
    )

    return {"deleted": True, "account_deleted": bool(delete_account), "counts": counts}
