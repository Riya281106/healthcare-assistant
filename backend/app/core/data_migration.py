"""
One-time migration that encrypts medical/personal fields written by earlier
versions in plaintext, plus key rotation.

* Runs automatically at startup (init_db) until it has completed once
  (recorded in table schema_meta). It is idempotent: values that are already
  encrypted are skipped, so a crash half-way and a re-run is safe.
* Before changing anything it writes a backup of the database (backend/backups).
* Rotation:  set DATA_ENCRYPTION_KEY to the NEW key and put the old one in
  DATA_ENCRYPTION_KEY_OLD, then run   python -m app.core.data_migration rotate
"""

import sys
from typing import Callable, Optional

from app.core import database
from app.core.crypto import encrypt, is_encrypted, reencrypt, reencrypt_bytes
from app.core.logging_config import get_logger

logger = get_logger("data_migration")

FLAG = "field_encryption_v1"

# table -> columns stored encrypted. Every table has a rowid.
ENCRYPTED_COLUMNS = {
    "chat_messages": ("message",),
    "health_records": ("record_content", "symptom_name", "severity", "duration_text"),
    "user_memories": ("memory_content",),
    "reminders": ("reminder_text",),
    "conversation_summaries": (
        "overall_summary", "main_concerns", "symptoms", "medicines",
        "health_observations", "recommended_actions",
    ),
    "session_state": ("state_json",),
    "users": (
        "age", "gender", "date_of_birth", "phone", "blood_group", "height_cm", "weight_kg",
        "allergies", "chronic_conditions", "emergency_contact_name", "emergency_contact_phone",
    ),
    "appointments": ("patient_name", "patient_phone", "reason"),
    "medical_records": ("title", "description", "filename", "extracted_text"),
}


def _existing_columns(connection, table: str) -> set:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def _tables(connection) -> set:
    return {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _transform_all(connection, transform: Callable) -> dict:
    """Apply transform(value) to every listed column; write back only rows that changed."""

    counts = {}
    tables = _tables(connection)

    for table, wanted in ENCRYPTED_COLUMNS.items():
        if table not in tables:
            continue
        columns = [c for c in wanted if c in _existing_columns(connection, table)]
        if not columns:
            continue

        changed = 0
        rows = connection.execute(f"SELECT rowid AS _rid, {', '.join(columns)} FROM {table}").fetchall()

        for row in rows:
            updates = {}
            for column in columns:
                old = row[column]
                if old is None or old == "":
                    continue
                new = transform(old if isinstance(old, str) else str(old))
                if new != old:
                    updates[column] = new
            if updates:
                assignments = ", ".join(f"{c} = ?" for c in updates)
                connection.execute(
                    f"UPDATE {table} SET {assignments} WHERE rowid = ?",
                    (*updates.values(), row["_rid"]),
                )
                changed += 1

        counts[table] = changed

    return counts


def count_plaintext(connection) -> int:

    total = 0
    tables = _tables(connection)

    for table, wanted in ENCRYPTED_COLUMNS.items():
        if table not in tables:
            continue
        for column in (c for c in wanted if c in _existing_columns(connection, table)):
            for (value,) in connection.execute(
                f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL AND {column} != ''"
            ):
                if not is_encrypted(value):
                    total += 1

    return total


def encrypt_existing_data(connection) -> dict:
    """Encrypt every plaintext value in the listed columns. Returns rows changed per table."""

    counts = _transform_all(connection, encrypt)
    connection.commit()
    return counts


def rotate_keys(connection) -> dict:
    """Re-encrypt everything under the current primary key."""

    counts = _transform_all(connection, reencrypt)

    # Uploaded files are stored as encrypted bytes. One row at a time keeps memory low.
    if "medical_records" in _tables(connection):
        ids = [r[0] for r in connection.execute("SELECT id FROM medical_records")]
        for record_id in ids:
            content = connection.execute(
                "SELECT content FROM medical_records WHERE id = ?", (record_id,)
            ).fetchone()[0]
            connection.execute(
                "UPDATE medical_records SET content = ? WHERE id = ?",
                (reencrypt_bytes(content), record_id),
            )
        counts["medical_record_files"] = len(ids)

    connection.commit()
    return counts


def _ensure_meta(connection) -> None:
    connection.execute("CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT)")


def migrate_on_startup() -> Optional[dict]:
    """Encrypt legacy plaintext once. Returns the per-table counts, or None if nothing to do."""

    connection = database.get_connection()

    try:
        _ensure_meta(connection)

        done = connection.execute("SELECT value FROM schema_meta WHERE key = ?", (FLAG,)).fetchone()
        if done:
            return None

        pending = count_plaintext(connection)
        counts = None

        if pending:
            logger.warning("encrypting %d plaintext value(s) from an earlier version", pending)
            try:
                from app.core.backup import create_backup
                path = create_backup(label="pre-encryption")
                logger.warning("backup written before encryption: %s", path)
            except Exception:
                # Never encrypt without a way back.
                logger.exception("could not write the pre-encryption backup; leaving data unchanged")
                raise

            counts = encrypt_existing_data(connection)
            logger.warning("field encryption complete: %s", counts)

        connection.execute("INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, '1')", (FLAG,))
        connection.commit()
        return counts

    finally:
        connection.close()


def _main(argv: list) -> int:

    if len(argv) < 2 or argv[1] not in ("status", "encrypt", "rotate"):
        print("usage: python -m app.core.data_migration status|encrypt|rotate")
        return 2

    connection = database.get_connection()
    try:
        if argv[1] == "status":
            print({"plaintext_values_remaining": count_plaintext(connection)})
            return 0

        from app.core.backup import create_backup
        print("backup written:", create_backup(label=f"pre-{argv[1]}"))

        counts = encrypt_existing_data(connection) if argv[1] == "encrypt" else rotate_keys(connection)
        print("rows changed:", counts)
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
