"""
Database backup and restore.

Uses SQLite's own online-backup API, so a backup is consistent even while the
app is running (a plain file copy of a WAL-mode database can be torn).

    python -m app.core.backup create [--keep N]      # writes backend/backups/healthcare-<time>.db
    python -m app.core.backup verify <file>          # integrity check + expected tables
    python -m app.core.backup restore <file>         # STOP THE APP FIRST

A backup holds the same data as the live database: medical fields stay encrypted
(you need DATA_ENCRYPTION_KEY to read them), but emails, names and password hashes
are not. Treat the backup folder as sensitive; files are created owner-only (0600).
"""

import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from typing import Optional

from app.core import database

REQUIRED_TABLES = {"users", "chat_messages", "health_records", "auth_sessions", "audit_log"}


def backup_dir() -> str:
    return os.getenv("BACKUP_DIR") or os.path.join(database.BASE_DIR, "backups")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")


def create_backup(dest_dir: Optional[str] = None, label: str = "healthcare", keep: Optional[int] = None) -> str:
    """Write a consistent copy of the live database and return its path."""

    dest_dir = dest_dir or backup_dir()
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, f"{label}-{_stamp()}.db")

    source = sqlite3.connect(database.DATABASE_NAME, timeout=30)
    target = sqlite3.connect(path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()

    try:
        os.chmod(path, 0o600)
    except OSError:
        pass

    if keep:
        prune(dest_dir, label, keep)

    return path


def prune(dest_dir: str, label: str, keep: int) -> list:
    """Delete all but the newest `keep` backups with this label. Returns the deleted paths."""

    files = sorted(f for f in os.listdir(dest_dir) if f.startswith(label + "-") and f.endswith(".db"))
    removed = []
    for name in files[: max(0, len(files) - keep)]:
        full = os.path.join(dest_dir, name)
        os.remove(full)
        removed.append(full)
    return removed


def verify_backup(path: str) -> dict:
    """Open a backup read-only and check it is a healthy copy of this application's database."""

    if not os.path.isfile(path):
        return {"ok": False, "problem": "file not found"}

    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return {"ok": False, "problem": str(exc)}

    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = sorted(REQUIRED_TABLES - tables)
        users = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] if "users" in tables else 0
    except sqlite3.Error as exc:
        return {"ok": False, "problem": str(exc)}
    finally:
        connection.close()

    if integrity != "ok":
        return {"ok": False, "problem": f"integrity_check: {integrity}"}
    if missing:
        return {"ok": False, "problem": "missing tables: " + ", ".join(missing)}

    return {"ok": True, "users": users, "tables": len(tables)}


def restore_backup(path: str, target: Optional[str] = None) -> str:
    """
    Replace the live database with a verified backup. The app must be stopped.
    The database being replaced is first copied to <target>.before-restore-<time>
    so a wrong restore can itself be undone. Returns that safety-copy path
    ("" if there was no database to replace).
    """

    check = verify_backup(path)
    if not check["ok"]:
        raise ValueError(f"backup is not usable: {check['problem']}")

    target = target or database.DATABASE_NAME
    safety = ""

    if os.path.exists(target):
        safety = f"{target}.before-restore-{_stamp()}"
        source = sqlite3.connect(target, timeout=30)
        copy = sqlite3.connect(safety)
        try:
            source.backup(copy)
        finally:
            copy.close()
            source.close()

    # Build the restored file next to the target, then swap it in, so a crash
    # half-way never leaves a half-written database in place.
    staging = f"{target}.restoring"
    shutil.copyfile(path, staging)
    for suffix in ("-wal", "-shm"):
        try:
            os.remove(target + suffix)     # stale WAL files would be replayed onto the restored data
        except FileNotFoundError:
            pass
    os.replace(staging, target)

    return safety


def _main(argv: list) -> int:

    if len(argv) < 2 or argv[1] not in ("create", "verify", "restore"):
        print(__doc__)
        return 2

    command = argv[1]

    if command == "create":
        keep = int(argv[argv.index("--keep") + 1]) if "--keep" in argv else None
        path = create_backup(keep=keep)
        print("backup written:", path, verify_backup(path))
        return 0

    if len(argv) < 3:
        print("usage: python -m app.core.backup", command, "<backup file>")
        return 2

    if command == "verify":
        result = verify_backup(argv[2])
        print(result)
        return 0 if result["ok"] else 1

    safety = restore_backup(argv[2])
    print("restored. previous database saved as:", safety or "(none)")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
