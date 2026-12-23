import sqlite3
import os
import json

from app.core.crypto import decrypt as _dec, encrypt as _enc


def _dec_fields(row, fields):
    """sqlite Row/dict -> dict with the listed columns decrypted."""
    data = dict(row)
    for field in fields:
        if field in data:
            data[field] = _dec(data[field])
    return data


def _enc_json(value):
    return _enc(json.dumps(value))


def _num(value, cast):
    """Decrypted profile numbers come back as text; give the API real numbers again."""
    if value is None or value == "":
        return None
    try:
        return int(float(value)) if cast is int else float(value)
    except (TypeError, ValueError):
        return None


# Profile columns that hold health/personal details and are stored encrypted.
# (name and email stay readable: they are needed to log in and to send mail.)
_PROFILE_ENCRYPTED = (
    "age", "gender", "date_of_birth", "phone", "blood_group", "height_cm", "weight_kg",
    "allergies", "chronic_conditions", "emergency_contact_name", "emergency_contact_phone",
)


def _profile_row(row):
    profile = _dec_fields(row, _PROFILE_ENCRYPTED)
    profile["age"] = _num(profile.get("age"), int)
    profile["height_cm"] = _num(profile.get("height_cm"), float)
    profile["weight_kg"] = _num(profile.get("weight_kg"), float)
    return profile
# ==================================================
# DATABASE PATH
# ==================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )
)

DATABASE_NAME = os.path.join(
    BASE_DIR,
    "healthcare.db"
)


# ==================================================
# DATABASE CONNECTION
# ==================================================

def get_connection():

    # timeout: wait up to 10s for a lock instead of failing instantly
    # with "database is locked" when two requests write at once.
    connection = sqlite3.connect(
        DATABASE_NAME,
        timeout=10
    )

    connection.row_factory = sqlite3.Row

    return connection


# ==================================================
# INITIALIZE DATABASE
# ==================================================

def _create_schema():

    connection = get_connection()

    cursor = connection.cursor()


    # ----------------------------------------------
    # USERS
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            name TEXT,

            email TEXT UNIQUE NOT NULL,

            password TEXT NOT NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # ----------------------------------------------
    # USERS - PROFILE COLUMNS (added for Profile Management module)
    # ----------------------------------------------
    profile_columns = {
        "age": "INTEGER",
        "gender": "TEXT",
        "date_of_birth": "TEXT",
        "phone": "TEXT",
        "blood_group": "TEXT",
        "height_cm": "REAL",
        "weight_kg": "REAL",
        "allergies": "TEXT",
        "chronic_conditions": "TEXT",
        "emergency_contact_name": "TEXT",
        "emergency_contact_phone": "TEXT",
    }
    for column_name, column_type in profile_columns.items():
        try:
            cursor.execute(
                f"ALTER TABLE users ADD COLUMN {column_name} {column_type}"
            )
        except sqlite3.OperationalError:
            # Column already exists - safe to ignore
            pass


    # ----------------------------------------------
    # CHAT MESSAGES
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_messages (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id TEXT NOT NULL,

            role TEXT NOT NULL,

            message TEXT NOT NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


    # ----------------------------------------------
    # HEALTH RECORDS
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS health_records (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id TEXT NOT NULL,

            record_type TEXT NOT NULL,

            record_content TEXT NOT NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # ----------------------------------------------
    # HEALTH RECORDS - SYMPTOM TRACKER COLUMNS
    # (added for Symptom Tracker / Health Journal module)
    # ----------------------------------------------
    health_record_columns = {
        "symptom_name": "TEXT",
        "severity": "TEXT",
        "duration_text": "TEXT",
    }
    for column_name, column_type in health_record_columns.items():
        try:
            cursor.execute(
                f"ALTER TABLE health_records ADD COLUMN {column_name} {column_type}"
            )
        except sqlite3.OperationalError:
            # Column already exists - safe to ignore
            pass


    # ----------------------------------------------
    # REMINDERS
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reminders (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id TEXT NOT NULL,

            reminder_text TEXT NOT NULL,

            reminder_time TEXT,

            frequency TEXT DEFAULT 'once',

            status TEXT DEFAULT 'active',

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


    # ----------------------------------------------
    # REMINDERS - NOTIFICATION COLUMNS (added for due-time notifications)
    # ----------------------------------------------

    reminder_notification_columns = {
        "due_at": "TIMESTAMP",
        "last_notified_at": "TIMESTAMP",
    }

    for column_name, column_type in reminder_notification_columns.items():
        try:
            cursor.execute(
                f"ALTER TABLE reminders ADD COLUMN {column_name} {column_type}"
            )
        except sqlite3.OperationalError:
            pass


    # ----------------------------------------------
    # HOSPITALS
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS hospitals (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            name TEXT NOT NULL,

            city TEXT NOT NULL,

            area TEXT,

            address TEXT,

            phone TEXT,

            emergency_available TEXT DEFAULT 'no'
        )
        """
    )


    # ----------------------------------------------
    # LONG TERM USER MEMORY
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_memories (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id TEXT NOT NULL,

            memory_type TEXT NOT NULL,

            memory_content TEXT NOT NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


    # ----------------------------------------------
    # SESSION STATE (care navigation: location, shown facilities, language)
    # Small JSON blobs, one row per (user, key). Users can view/delete them.
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS session_state (

            user_id TEXT NOT NULL,

            state_key TEXT NOT NULL,

            state_json TEXT NOT NULL,

            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            PRIMARY KEY (user_id, state_key)
        )
        """
    )


    # ----------------------------------------------
    # CONVERSATION SUMMARIES (Auto Summary feature)
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS conversation_summaries (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id TEXT NOT NULL UNIQUE,

            overall_summary TEXT,

            main_concerns TEXT,

            symptoms TEXT,

            medicines TEXT,

            health_observations TEXT,

            urgency_level TEXT,

            recommended_actions TEXT,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )



    # ----------------------------------------------
    # APPOINTMENT REQUESTS (+ audit trail)
    # Patient name, phone and reason are stored ENCRYPTED (app/core/crypto.py).
    # ----------------------------------------------

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS appointments (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            ref TEXT UNIQUE NOT NULL,

            user_id TEXT NOT NULL,

            facility_name TEXT NOT NULL,

            facility_address TEXT,

            facility_phone TEXT,

            facility_source TEXT,

            is_demo INTEGER DEFAULT 0,

            patient_name TEXT NOT NULL,

            patient_phone TEXT NOT NULL,

            patient_age INTEGER,

            preferred_date TEXT,

            preferred_slot TEXT,

            reason TEXT,

            status TEXT NOT NULL DEFAULT 'requested',

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS appointment_events (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            appointment_ref TEXT NOT NULL,

            user_id TEXT NOT NULL,

            event TEXT NOT NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # ----------------------------------------------
    # INDEXES
    # Every query in this app filters by user_id. Without these, SQLite
    # scans the whole table on every chat message, record view and
    # reminder check, which gets slower as users and history grow.
    # CREATE INDEX IF NOT EXISTS is safe to run on an existing database.
    # ----------------------------------------------

    index_statements = [
        "CREATE INDEX IF NOT EXISTS idx_chat_messages_user_id "
        "ON chat_messages (user_id, id)",

        "CREATE INDEX IF NOT EXISTS idx_health_records_user_id "
        "ON health_records (user_id, id)",

        "CREATE INDEX IF NOT EXISTS idx_health_records_user_type_date "
        "ON health_records (user_id, record_type, created_at)",

        "CREATE INDEX IF NOT EXISTS idx_user_memories_user_type "
        "ON user_memories (user_id, memory_type)",

        "CREATE INDEX IF NOT EXISTS idx_reminders_user_status "
        "ON reminders (user_id, status)",

        "CREATE INDEX IF NOT EXISTS idx_hospitals_city "
        "ON hospitals (city)",

        "CREATE INDEX IF NOT EXISTS idx_appointments_user "
        "ON appointments (user_id, id)",

        "CREATE INDEX IF NOT EXISTS idx_appointment_events_ref "
        "ON appointment_events (appointment_ref)",
    ]

    for statement in index_statements:
        cursor.execute(statement)

    # Authentication state: roles, sessions, one-time tokens, audit log.
    from app.core.auth_db import ensure_schema
    ensure_schema(connection)

    # WAL lets readers and a writer work at the same time (persists in the file).
    cursor.execute("PRAGMA journal_mode=WAL")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS medical_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            filename TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            extracted_text TEXT,
            content BLOB NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_medical_records_user ON medical_records (user_id)"
    )

    connection.commit()

    connection.close()




def init_db():

    _create_schema()

    # One-time, idempotent: encrypt any plaintext rows left by earlier versions.
    # Runs in its own function so no schema-creation statement is still open.
    from app.core.data_migration import migrate_on_startup
    migrate_on_startup()


# ==================================================
# USERS
# ==================================================

def create_user(
    name: str,
    email: str,
    password_hash: str
):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        INSERT INTO users (
            name,
            email,
            password
        )

        VALUES (?, ?, ?)
        """,
        (
            name,
            email.lower(),
            password_hash
        )
    )


    user_id = cursor.lastrowid

    connection.commit()


    cursor.execute(
        """
        SELECT
            id,
            name,
            email,
            role,
            email_verified,
            created_at
        FROM users
        WHERE id = ?
        """,
        (user_id,)
    )


    user = cursor.fetchone()

    connection.close()

    return dict(user)


def get_user_by_email(email: str):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        SELECT
            id,
            name,
            email,
            password AS password_hash,
            role,
            email_verified,
            created_at
        FROM users
        WHERE email = ?
        """,
        (email.lower(),)
    )


    user = cursor.fetchone()

    connection.close()


    if user:

        return dict(user)

    return None


def get_user_by_id(user_id: int):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        SELECT
            id,
            name,
            email,
            password AS password_hash,
            role,
            email_verified,
            created_at
        FROM users
        WHERE id = ?
        """,
        (user_id,)
    )


    user = cursor.fetchone()

    connection.close()


    if user:

        return dict(user)

    return None


# ==================================================
# CHAT MESSAGES
# ==================================================

def save_message(
    user_id: str,
    role: str,
    message: str
):

    message = _enc(message)

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        INSERT INTO chat_messages (
            user_id,
            role,
            message
        )

        VALUES (?, ?, ?)
        """,
        (
            user_id,
            role,
            message
        )
    )


    connection.commit()

    connection.close()


def get_recent_messages(
    user_id: str,
    limit: int = 5
):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        SELECT
            role,
            message,
            created_at

        FROM chat_messages

        WHERE user_id = ?

        ORDER BY id DESC

        LIMIT ?
        """,
        (
            user_id,
            limit
        )
    )


    rows = cursor.fetchall()

    connection.close()

    messages = []

    for row in reversed(rows):

        messages.append({
            "role": row["role"],
            "message": _dec(row["message"]),
            "created_at": row["created_at"]
        })

    return messages


def delete_user_messages(user_id: str):

    connection = get_connection()

    cursor = connection.cursor()

    cursor.execute(
        "DELETE FROM chat_messages WHERE user_id = ?",
        (user_id,)
    )

    deleted_count = cursor.rowcount

    connection.commit()

    connection.close()

    return deleted_count


# ==================================================
# HEALTH RECORDS
# ==================================================

def save_health_record(
    user_id: str,
    record_type: str,
    record_content: str,
    symptom_name: str = None,
    severity: str = None,
    duration_text: str = None
):

    record_content = _enc(record_content)
    symptom_name = _enc(symptom_name)
    severity = _enc(severity)
    duration_text = _enc(duration_text)

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        INSERT INTO health_records (
            user_id,
            record_type,
            record_content,
            symptom_name,
            severity,
            duration_text
        )

        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            record_type,
            record_content,
            symptom_name,
            severity,
            duration_text
        )
    )


    connection.commit()

    connection.close()
def update_health_record_fields(record_id, symptom_name, severity, duration_text):

    symptom_name = _enc(symptom_name)
    severity = _enc(severity)
    duration_text = _enc(duration_text)

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        UPDATE health_records
        SET symptom_name = ?,
            severity = ?,
            duration_text = ?
        WHERE id = ?
        """,
        (symptom_name, severity, duration_text, record_id)
    )

    conn.commit()
    conn.close()


def get_null_symptom_records():

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT id, record_content
        FROM health_records
        WHERE symptom_name IS NULL
        """
    )

    rows = cursor.fetchall()
    conn.close()

    return [(row["id"], _dec(row["record_content"])) for row in rows]

def get_health_records(
    user_id: str,
    limit: int = 50
):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        SELECT
            id,
            record_type,
            record_content,
            created_at

        FROM health_records

        WHERE user_id = ?

        ORDER BY id DESC

        LIMIT ?
        """,
        (
            user_id,
            limit
        )
    )


    rows = cursor.fetchall()

    connection.close()


    return [
        _dec_fields(row, ("record_content",))
        for row in rows
    ]


# ==================================================
# SYMPTOM HISTORY (Symptom Tracker / Health Journal)
# ==================================================

def get_symptom_history(
    user_id: str,
    limit: int = 100
):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        SELECT
            id,
            record_type,
            symptom_name,
            severity,
            duration_text,
            record_content,
            created_at

        FROM health_records

        WHERE
            user_id = ?
            AND record_type IN ('SYMPTOM', 'URGENT', 'SELF_CARE')

        ORDER BY created_at ASC, id ASC

        LIMIT ?
        """,
        (
            user_id,
            limit
        )
    )


    rows = cursor.fetchall()

    connection.close()


    return [
        _dec_fields(row, ("symptom_name", "severity", "duration_text", "record_content"))
        for row in rows
    ]


# ==================================================
# LONG TERM MEMORY
# ==================================================

def save_user_memory(
    user_id: str,
    memory_type: str,
    memory_content: str
):

    memory_content = _enc(memory_content)

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        INSERT INTO user_memories (
            user_id,
            memory_type,
            memory_content
        )

        VALUES (?, ?, ?)
        """,
        (
            user_id,
            memory_type,
            memory_content
        )
    )


    memory_id = cursor.lastrowid

    connection.commit()


    cursor.execute(
        """
        SELECT
            id,
            user_id,
            memory_type,
            memory_content,
            created_at

        FROM user_memories

        WHERE id = ?
        """,
        (memory_id,)
    )


    memory = cursor.fetchone()

    connection.close()


    return _dec_fields(memory, ("memory_content",))


def get_user_memories(
    user_id: str,
    limit: int = 50
):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        SELECT
            id,
            memory_type,
            memory_content,
            created_at

        FROM user_memories

        WHERE user_id = ?

        ORDER BY id DESC

        LIMIT ?
        """,
        (
            user_id,
            limit
        )
    )


    rows = cursor.fetchall()

    connection.close()


    return [
        _dec_fields(row, ("memory_content",))
        for row in rows
    ]


def find_duplicate_memory(
    user_id: str,
    memory_type: str,
    memory_content: str
):

    # memory_content is encrypted in the database, so it cannot be compared in SQL.
    # One user's memories are few; compare after decrypting.
    connection = get_connection()

    rows = connection.execute(
        "SELECT id, memory_type, memory_content, created_at FROM user_memories "
        "WHERE user_id = ? AND memory_type = ? ORDER BY id DESC",
        (user_id, memory_type)
    ).fetchall()

    connection.close()

    wanted = (memory_content or "").lower()

    for row in rows:

        candidate = _dec_fields(row, ("memory_content",))

        if (candidate["memory_content"] or "").lower() == wanted:
            return candidate

    return None

# ==================================================
# REMINDERS
# ==================================================

def save_reminder(
    user_id: str,
    reminder_text: str,
    reminder_time: str = None,
    frequency: str = "once"
):

    from app.utils.reminder_time_parser import compute_due_at

    due_at = compute_due_at(reminder_time)

    reminder_text = _enc(reminder_text)

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        INSERT INTO reminders (
            user_id,
            reminder_text,
            reminder_time,
            frequency,
            status,
            due_at
        )

        VALUES (?, ?, ?, ?, 'active', ?)
        """,
        (
            user_id,
            reminder_text,
            reminder_time,
            frequency,
            due_at
        )
    )


    reminder_id = cursor.lastrowid

    connection.commit()


    cursor.execute(
        """
        SELECT *
        FROM reminders
        WHERE id = ?
        """,
        (reminder_id,)
    )


    reminder = cursor.fetchone()

    connection.close()


    return _dec_fields(reminder, ("reminder_text",))


def get_user_reminders(user_id: str):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        SELECT *

        FROM reminders

        WHERE
            user_id = ?
            AND status = 'active'

        ORDER BY id DESC
        """,
        (user_id,)
    )


    rows = cursor.fetchall()

    connection.close()


    return [
        _dec_fields(row, ("reminder_text",))
        for row in rows
    ]


def get_due_reminders(user_id: str):

    from app.utils.reminder_time_parser import reschedule_next_due
    from datetime import datetime

    connection = get_connection()

    cursor = connection.cursor()

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute(
        """
        SELECT *

        FROM reminders

        WHERE
            user_id = ?
            AND status = 'active'
            AND due_at IS NOT NULL
            AND due_at <= ?

        ORDER BY due_at ASC
        """,
        (user_id, now_str)
    )

    rows = cursor.fetchall()

    due_reminders = [_dec_fields(row, ("reminder_text",)) for row in rows]

    for reminder in due_reminders:

        if reminder["frequency"] in ("daily", "weekly"):

            next_due_at = reschedule_next_due(reminder["due_at"], reminder["frequency"])

            cursor.execute(
                "UPDATE reminders SET due_at = ?, last_notified_at = ? WHERE id = ?",
                (next_due_at, now_str, reminder["id"])
            )

        else:

            cursor.execute(
                "UPDATE reminders SET status = 'completed', last_notified_at = ? WHERE id = ?",
                (now_str, reminder["id"])
            )

    connection.commit()

    connection.close()

    return due_reminders


def find_duplicate_reminder(
    user_id: str,
    reminder_text: str,
    reminder_time: str,
    frequency: str
):

    # reminder_text is encrypted, so the text is compared in Python.
    connection = get_connection()

    rows = connection.execute(
        "SELECT * FROM reminders WHERE user_id = ? "
        "AND COALESCE(reminder_time, '') = COALESCE(?, '') "
        "AND frequency = ? AND status = 'active'",
        (user_id, reminder_time, frequency)
    ).fetchall()

    connection.close()

    wanted = (reminder_text or "").lower()

    for row in rows:

        candidate = _dec_fields(row, ("reminder_text",))

        if (candidate["reminder_text"] or "").lower() == wanted:
            return candidate

    return None

def find_matching_reminder(
    user_id: str,
    reminder_text: str
):

    connection = get_connection()

    rows = connection.execute(
        "SELECT * FROM reminders WHERE user_id = ? AND status = 'active' ORDER BY id DESC",
        (user_id,)
    ).fetchall()

    connection.close()

    wanted = (reminder_text or "").strip().lower()

    # An empty description must not match (and cancel) whatever is newest.
    if not wanted:
        return _dec_fields(rows[0], ("reminder_text",)) if len(rows) == 1 else None

    for row in rows:

        candidate = _dec_fields(row, ("reminder_text",))

        if wanted in (candidate["reminder_text"] or "").lower():
            return candidate

    return None

def deactivate_reminder(
    reminder_id: int
):

    connection = get_connection()

    cursor = connection.cursor()


    cursor.execute(
        """
        UPDATE reminders

        SET status = 'cancelled'

        WHERE id = ?
        """,
        (reminder_id,)
    )


    connection.commit()

    connection.close()


# ==================================================
# HOSPITAL SEARCH
# ==================================================

def search_hospitals(
    city: str = None,
    area: str = None,
    emergency_only: bool = False,
    limit: int = 10
):

    connection = get_connection()

    cursor = connection.cursor()


    query = """
        SELECT
            id,
            name,
            city,
            area,
            address,
            phone,
            emergency_available

        FROM hospitals

        WHERE 1 = 1
    """

    parameters = []


    if city:

        query += """
            AND LOWER(city) = LOWER(?)
        """

        parameters.append(city)


    if area:

        query += """
            AND LOWER(area) = LOWER(?)
        """

        parameters.append(area)


    if emergency_only:

        query += """
            AND LOWER(emergency_available) = 'yes'
        """


    query += """
        ORDER BY name
        LIMIT ?
    """

    parameters.append(limit)


    cursor.execute(
        query,
        parameters
    )


    rows = cursor.fetchall()

    connection.close()


    return [
        dict(row)
        for row in rows
    ]


# ==================================================
# USER PROFILE
# ==================================================

def get_user_profile(user_id):

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute(
        """
        SELECT id, name, email, age, gender, date_of_birth, phone,
               blood_group, height_cm, weight_kg, allergies,
               chronic_conditions, emergency_contact_name,
               emergency_contact_phone, created_at
        FROM users
        WHERE id = ?
        """,
        (user_id,)
    )

    row = cursor.fetchone()
    connection.close()

    if row is None:
        return None

    return _profile_row(row)


def update_user_profile(user_id, profile_data):

    allowed_fields = {
        "name", "age", "gender", "date_of_birth", "phone",
        "blood_group", "height_cm", "weight_kg", "allergies",
        "chronic_conditions", "emergency_contact_name",
        "emergency_contact_phone",
    }

    fields_to_update = {
        key: value
        for key, value in profile_data.items()
        if key in allowed_fields
    }

    if not fields_to_update:
        return False

    set_clause = ", ".join(
        f"{field} = ?" for field in fields_to_update
    )
    values = [
        _enc(value) if field in _PROFILE_ENCRYPTED else value
        for field, value in fields_to_update.items()
    ]
    values.append(user_id)

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute(
        f"UPDATE users SET {set_clause} WHERE id = ?",
        values
    )

    connection.commit()
    connection.close()

    return True
# ==================================================
# CONVERSATION SUMMARY (Auto Summary feature)
# ==================================================

def get_conversation_summary(user_id: str):

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute(
        """
        SELECT
            id,
            user_id,
            overall_summary,
            main_concerns,
            symptoms,
            medicines,
            health_observations,
            urgency_level,
            recommended_actions,
            created_at,
            updated_at
        FROM conversation_summaries
        WHERE user_id = ?
        """,
        (user_id,)
    )

    row = cursor.fetchone()
    connection.close()

    if row is None:
        return None

    summary = _dec_fields(row, ("overall_summary", "main_concerns", "symptoms", "medicines", "health_observations", "recommended_actions"))

    # Decode the JSON-encoded list fields back into Python lists
    for field in ("main_concerns", "symptoms", "medicines", "health_observations", "recommended_actions"):
        raw_value = summary.get(field)
        summary[field] = json.loads(raw_value) if raw_value else []

    return summary


def upsert_conversation_summary(
    user_id: str,
    overall_summary: str,
    main_concerns: list,
    symptoms: list,
    medicines: list,
    health_observations: list,
    urgency_level: str,
    recommended_actions: list
):

    overall_summary = _enc(overall_summary)

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute(
        """
        INSERT INTO conversation_summaries (
            user_id,
            overall_summary,
            main_concerns,
            symptoms,
            medicines,
            health_observations,
            urgency_level,
            recommended_actions,
            updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)

        ON CONFLICT(user_id) DO UPDATE SET
            overall_summary = excluded.overall_summary,
            main_concerns = excluded.main_concerns,
            symptoms = excluded.symptoms,
            medicines = excluded.medicines,
            health_observations = excluded.health_observations,
            urgency_level = excluded.urgency_level,
            recommended_actions = excluded.recommended_actions,
            updated_at = CURRENT_TIMESTAMP
        """,
        (
            user_id,
            overall_summary,
            _enc_json(main_concerns),
            _enc_json(symptoms),
            _enc_json(medicines),
            _enc_json(health_observations),
            urgency_level,
            _enc_json(recommended_actions)
        )
    )

    connection.commit()
    connection.close()

    return get_conversation_summary(user_id)


# ==================================================
# SESSION STATE (care navigation)
# ==================================================

def get_session_state(user_id: str, state_key: str):
    """Returns (state_dict, updated_at_text) or (None, None)."""

    import json as _json

    connection = get_connection()

    try:
        row = connection.execute(
            "SELECT state_json, updated_at FROM session_state WHERE user_id = ? AND state_key = ?",
            (user_id, state_key)
        ).fetchone()
    finally:
        connection.close()

    if not row:
        return None, None

    try:
        return _json.loads(_dec(row["state_json"])), row["updated_at"]
    except ValueError:
        return None, None


def set_session_state(user_id: str, state_key: str, state: dict):

    import json as _json

    connection = get_connection()

    try:
        connection.execute(
            """
            INSERT INTO session_state (user_id, state_key, state_json, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id, state_key)
            DO UPDATE SET state_json = excluded.state_json, updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, state_key, _enc(_json.dumps(state, ensure_ascii=False)))
        )
        connection.commit()
    finally:
        connection.close()


def delete_session_state(user_id: str, state_key: str = None):
    """Delete one key, or everything for the user when state_key is None."""

    connection = get_connection()

    try:
        if state_key is None:
            connection.execute("DELETE FROM session_state WHERE user_id = ?", (user_id,))
        else:
            connection.execute(
                "DELETE FROM session_state WHERE user_id = ? AND state_key = ?",
                (user_id, state_key)
            )
        connection.commit()
    finally:
        connection.close()


# ==================================================
# APPOINTMENT REQUESTS
# ==================================================

_REF_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O/1/I/L: easy to read out on a call


def _new_ref() -> str:
    import secrets
    return "HA-" + "".join(secrets.choice(_REF_ALPHABET) for _ in range(6))


def _appointment_row_to_dict(row) -> dict:
    from app.core.crypto import decrypt

    return {
        "ref": row["ref"],
        "facility_name": row["facility_name"],
        "facility_address": row["facility_address"],
        "facility_phone": row["facility_phone"],
        "facility_source": row["facility_source"],
        "is_demo": bool(row["is_demo"]),
        "patient_name": decrypt(row["patient_name"]),
        "patient_phone": decrypt(row["patient_phone"]),
        "patient_age": row["patient_age"],
        "preferred_date": row["preferred_date"],
        "preferred_slot": row["preferred_slot"],
        "reason": decrypt(row["reason"]),
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _log_appointment_event(connection, ref: str, user_id: str, event: str):
    connection.execute(
        "INSERT INTO appointment_events (appointment_ref, user_id, event) VALUES (?, ?, ?)",
        (ref, user_id, event),
    )


def create_appointment(user_id: str, data: dict, status: str = "requested") -> dict:
    """Save one appointment request. Personal fields are encrypted at rest."""

    from app.core.crypto import encrypt

    connection = get_connection()

    try:
        for _ in range(10):
            ref = _new_ref()
            exists = connection.execute("SELECT 1 FROM appointments WHERE ref = ?", (ref,)).fetchone()
            if not exists:
                break

        connection.execute(
            """
            INSERT INTO appointments (
                ref, user_id, facility_name, facility_address, facility_phone, facility_source,
                is_demo, patient_name, patient_phone, patient_age, preferred_date, preferred_slot,
                reason, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ref, str(user_id), data["facility_name"], data.get("facility_address"),
                data.get("facility_phone"), data.get("facility_source"),
                1 if data.get("is_demo") else 0,
                encrypt(data["patient_name"]), encrypt(data["patient_phone"]),
                data.get("patient_age"), data.get("preferred_date"), data.get("preferred_slot"),
                encrypt(data.get("reason")), status,
            ),
        )
        _log_appointment_event(connection, ref, str(user_id), f"created as {status}")
        connection.commit()

        row = connection.execute("SELECT * FROM appointments WHERE ref = ?", (ref,)).fetchone()
        return _appointment_row_to_dict(row)

    finally:
        connection.close()


def list_appointments(user_id: str, limit: int = 20) -> list:

    connection = get_connection()

    try:
        rows = connection.execute(
            "SELECT * FROM appointments WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (str(user_id), limit),
        ).fetchall()
        return [_appointment_row_to_dict(r) for r in rows]
    finally:
        connection.close()


def get_appointment(user_id: str, ref: str):
    """Only returns the appointment if it belongs to this user."""

    connection = get_connection()

    try:
        row = connection.execute(
            "SELECT * FROM appointments WHERE user_id = ? AND ref = ?",
            (str(user_id), (ref or "").upper()),
        ).fetchone()
        return _appointment_row_to_dict(row) if row else None
    finally:
        connection.close()


def cancel_appointment(user_id: str, ref: str):
    """
    Cancel one of the user's own appointment requests.
    Returns the updated appointment, or None if it is not theirs / not found / already cancelled.
    """

    connection = get_connection()

    try:
        ref = (ref or "").upper()
        cursor = connection.execute(
            """
            UPDATE appointments SET status = 'cancelled', updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ? AND ref = ? AND status IN ('requested', 'confirmed', 'saved')
            """,
            (str(user_id), ref),
        )
        if cursor.rowcount == 0:
            connection.commit()
            return None
        _log_appointment_event(connection, ref, str(user_id), "cancelled by user")
        connection.commit()
        row = connection.execute("SELECT * FROM appointments WHERE ref = ?", (ref,)).fetchone()
        return _appointment_row_to_dict(row)
    finally:
        connection.close()


def update_saved_appointment(user_id: str, ref: str, preferred_date: str, preferred_slot: str, reason: str):
    """Edit an appointment the user noted down themselves. Returns None if there is no such one."""
    connection = get_connection()

    try:
        ref = (ref or "").upper()
        cursor = connection.execute(
            """
            UPDATE appointments SET preferred_date = ?, preferred_slot = ?, reason = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ? AND ref = ? AND status = 'saved'
            """,
            (preferred_date, preferred_slot, _enc(reason), str(user_id), ref),
        )
        if cursor.rowcount:
            _log_appointment_event(connection, ref, str(user_id), "edited by user")
        connection.commit()
    finally:
        connection.close()

    return get_appointment(user_id, ref) if cursor.rowcount else None


# ==================================================
# DELETE EVERYTHING FOR ONE USER ("delete my data")
# ==================================================

_USER_DATA_TABLES = (
    "medical_records",
    "chat_messages", "health_records", "reminders", "user_memories",
    "session_state", "conversation_summaries", "appointments", "appointment_events",
)


def delete_all_user_data(user_id: str, delete_account: bool = False) -> dict:
    """Remove the user's stored data. With delete_account=True the login itself is removed too."""

    connection = get_connection()
    counts = {}

    try:
        for table in _USER_DATA_TABLES:
            cursor = connection.execute(f"DELETE FROM {table} WHERE user_id = ?", (str(user_id),))
            counts[table] = cursor.rowcount

        if delete_account:
            connection.execute("DELETE FROM auth_sessions WHERE user_id = ?", (int(user_id),))
            connection.execute("DELETE FROM one_time_tokens WHERE user_id = ?", (int(user_id),))
            cursor = connection.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
            counts["users"] = cursor.rowcount

        connection.commit()
    finally:
        connection.close()

    return counts
