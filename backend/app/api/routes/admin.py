"""Admin-only overview. Deliberately returns no health data or chat text."""
from fastapi import APIRouter, Depends

from app.api.deps import get_admin_user
from app.core import database

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/overview")
def overview(admin=Depends(get_admin_user)):
    db = database.get_connection()
    try:
        users = db.execute("SELECT id, name, email, role, created_at FROM users ORDER BY id DESC").fetchall()
        events = db.execute("SELECT created_at, action, outcome FROM audit_log ORDER BY id DESC LIMIT 25").fetchall()
        return {"users": [dict(u) for u in users], "events": [dict(e) for e in events]}
    finally:
        db.close()
