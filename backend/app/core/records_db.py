"""Storage for My Medical Records. Every function is scoped to one user id."""

from app.core import database
from app.core.crypto import decrypt, decrypt_bytes, encrypt, encrypt_bytes

_META = "id, category, title, description, filename, mime_type, size_bytes, extracted_text, created_at"


def _public(row, with_text: bool = False) -> dict:
    record = dict(row)
    for field in ("title", "description", "filename", "extracted_text"):
        record[field] = decrypt(record[field]) or ""
    record["has_text"] = bool(record["extracted_text"])
    if not with_text:
        del record["extracted_text"]
    return record


def count_records(user_id) -> int:
    connection = database.get_connection()
    try:
        return connection.execute(
            "SELECT COUNT(*) FROM medical_records WHERE user_id = ?", (str(user_id),)
        ).fetchone()[0]
    finally:
        connection.close()


def add_record(user_id, category, title, description, filename, mime_type, content, text) -> dict:
    connection = database.get_connection()
    try:
        cursor = connection.execute(
            "INSERT INTO medical_records (user_id, category, title, description, filename, "
            "mime_type, size_bytes, extracted_text, content) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (str(user_id), category, encrypt(title), encrypt(description), encrypt(filename),
             mime_type, len(content), encrypt(text), encrypt_bytes(content)),
        )
        connection.commit()
        record_id = cursor.lastrowid
    finally:
        connection.close()
    return get_record(user_id, record_id)


def get_record(user_id, record_id: int, with_text: bool = False):
    connection = database.get_connection()
    try:
        row = connection.execute(
            f"SELECT {_META} FROM medical_records WHERE id = ? AND user_id = ?",
            (record_id, str(user_id)),
        ).fetchone()
    finally:
        connection.close()
    return _public(row, with_text) if row else None


def list_records(user_id, query: str = "", category: str = "") -> list:
    """Titles and text are encrypted, so the text search runs here, after decrypting."""
    sql = f"SELECT {_META} FROM medical_records WHERE user_id = ?"
    params = [str(user_id)]
    if category:
        sql += " AND category = ?"
        params.append(category)

    connection = database.get_connection()
    try:
        rows = connection.execute(sql + " ORDER BY created_at DESC, id DESC", params).fetchall()
    finally:
        connection.close()

    needle = query.strip().casefold()
    results = []
    for row in rows:
        record = _public(row, with_text=True)
        haystack = " ".join(record[f] for f in ("title", "description", "filename", "extracted_text"))
        if needle in haystack.casefold():
            del record["extracted_text"]
            results.append(record)
    return results


def get_record_content(user_id, record_id: int):
    connection = database.get_connection()
    try:
        row = connection.execute(
            "SELECT content FROM medical_records WHERE id = ? AND user_id = ?",
            (record_id, str(user_id)),
        ).fetchone()
    finally:
        connection.close()
    return decrypt_bytes(row["content"]) if row else None


def update_record(user_id, record_id: int, changes: dict):
    columns = {}
    for field in ("title", "description"):
        if changes.get(field) is not None:
            columns[field] = encrypt(changes[field])
    if changes.get("category") is not None:
        columns["category"] = changes["category"]
    # An empty description must be able to clear the old one.
    if columns:
        assignments = ", ".join(f"{name} = ?" for name in columns)
        connection = database.get_connection()
        try:
            connection.execute(
                f"UPDATE medical_records SET {assignments} WHERE id = ? AND user_id = ?",
                (*columns.values(), record_id, str(user_id)),
            )
            connection.commit()
        finally:
            connection.close()
    return get_record(user_id, record_id)


def set_text(user_id, record_id: int, text: str) -> None:
    connection = database.get_connection()
    try:
        connection.execute(
            "UPDATE medical_records SET extracted_text = ? WHERE id = ? AND user_id = ?",
            (encrypt(text), record_id, str(user_id)),
        )
        connection.commit()
    finally:
        connection.close()


def delete_record(user_id, record_id: int) -> bool:
    connection = database.get_connection()
    try:
        # Overwrite freed pages so deleted files do not linger inside the database file.
        connection.execute("PRAGMA secure_delete = ON")
        cursor = connection.execute(
            "DELETE FROM medical_records WHERE id = ? AND user_id = ?", (record_id, str(user_id))
        )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()
