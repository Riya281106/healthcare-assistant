# Phase 1 Audit

Repo: `healthcare-assistant`, branch `production-ready`. Findings are from reading the code and importing the backend. Nothing here was assumed.

## What works
- 15 API routes; app imports and starts once dependencies are installed.
- JWT auth with bcrypt password hashing (register, login).
- Auth-protected routes: profile, reminders, conversation history, summary.
- 14-file agent layer with an orchestrator and intent classifier.
- ChromaDB RAG over 10 knowledge files, loaded on startup.
- LLM wrapper, emergency detector, risk classifier, reminder time parser.
- 10 frontend pages and a Phase 9/10 test dataset and runner.

## Critical
| # | Issue | Where |
|---|---|---|
| C1 | `/api/chat`, `/api/chat/history`, `/api/health-records`, `/api/symptoms` trust a `user_id` sent by the client with no authentication. Anyone can read another user's health data or chat as them. | `app/main.py` |
| C2 | `groq` is imported but missing from `requirements.txt`, so a fresh install crashes on startup. | `llm/service.py` |
| C3 | Two separate LLM code paths (`client.py` via OpenAI SDK, `service.py` via Groq SDK) and both hard-wired to Groq. App refuses to start without `GROQ_API_KEY`. | `app/services/llm/` |
| C4 | Frontend sends `user_id` in the URL/body, so it must be changed alongside C1. | `frontend/src/*` |

## High
- SQLite with raw SQL in one 1,380-line file; no ORM, no migrations, no PostgreSQL (project spec says PostgreSQL).
- Register does not lowercase email but login does, so mixed-case signups can never log in.
- No rate limiting, no audit log, no consent records, no roles.
- CORS limited to localhost origins hard-coded in code, not configurable.
- 72 `print()` calls instead of logging; user messages are printed to stdout.
- `SECRET_KEY` and `GROQ_API_KEY` crash at import time rather than with a clear startup error.
- `@app.on_event("startup")` is deprecated in current FastAPI (use lifespan).
- Passwords and tokens: token stored in `localStorage` (XSS exposure); no logout invalidation; no password reset.
- API base URL hard-coded to `http://127.0.0.1:8000` in the frontend.

## Missing features (against the master prompt)
Appointments, doctors, medical report upload and analysis, prescriptions, notifications, consent management, audit log, RBAC/admin, forgot password, settings, privacy and help pages, landing page, Docker, README, pytest suite, health check endpoint, backup strategy.

## Cleanup
- `app/_deprecated/` (3 files, none imported).
- `backend/test_rag.py` and `test_retrieval.py` are loose scripts at the backend root.
- `tests/*.json` and `*.xlsx` result caches committed to git.
- `healthcare.db` is created next to the code; make sure it is ignored.
- Hospital search is a hard-coded city list (`tools/hospital_search.py` and again in `database.py`): duplicated and limited, not live data.

## Plan (order of work)
1. Fix C1-C4 and dependency list, add `.env.example`.
2. SQLAlchemy models and Alembic migrations; PostgreSQL via Docker Compose; migrate existing tables and add the missing ones.
3. Provider interface for the LLM (Groq, OpenAI-compatible, Ollama, offline fallback).
4. Appointments, reports, notifications, consent, audit log, roles.
5. Frontend: missing pages, central API client, route guards.
6. Rate limiting, logging, health checks, Docker, pytest suite, docs.
