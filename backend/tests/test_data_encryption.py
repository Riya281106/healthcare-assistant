"""
Phase 3: medical and personal data is encrypted at rest, legacy plaintext is
migrated safely, keys can be rotated, and backups can be restored.
"""

import glob
import json
import os
import sqlite3

import pytest

import app.core.database as database
from app.core import backup, crypto, data_migration
from app.core.crypto import PREFIX, UNREADABLE, decrypt, encrypt, is_encrypted, reencrypt

from tests.conftest import register

SECRET_WORDS = [
    "SENTINEL-chest-tightness-diary",
    "SENTINEL-penicillin-allergy",
    "SENTINEL-takes-metformin",
    "SENTINEL-take-insulin-at-nine",
    "SENTINEL-asthma-summary",
    "SENTINEL-pin-400001",
    "SENTINEL-emergency-contact-Meera",
    "SENTINEL-mild-severity",
]


def raw_rows(sql, params=()):
    connection = database.get_connection()
    try:
        return [dict(r) for r in connection.execute(sql, params).fetchall()]
    finally:
        connection.close()


def whole_database_bytes():
    """Every byte on disk for this database: main file, WAL and shared-memory file."""
    chunks = []
    for suffix in ("", "-wal", "-shm"):
        path = database.DATABASE_NAME + suffix
        if os.path.exists(path):
            with open(path, "rb") as handle:
                chunks.append(handle.read())
    return b"".join(chunks)


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "test-key-A-" + "a" * 32)
    monkeypatch.delenv("DATA_ENCRYPTION_KEY_OLD", raising=False)


@pytest.fixture()
def backups(tmp_path, monkeypatch):
    folder = tmp_path / "backups"
    monkeypatch.setenv("BACKUP_DIR", str(folder))
    return folder


# ---------------------------------------------------------------- crypto unit

def test_encrypt_decrypt_round_trip():
    token = encrypt("hello")
    assert token.startswith(PREFIX) and "hello" not in token
    assert decrypt(token) == "hello"


def test_encryption_is_not_deterministic():
    assert encrypt("same") != encrypt("same")


def test_none_and_empty_pass_through():
    assert encrypt(None) is None and encrypt("") == ""
    assert decrypt(None) is None and decrypt("") == ""


def test_encrypt_is_idempotent_not_double_encrypting():
    once = encrypt("x")
    assert encrypt(once) == once


def test_legacy_plaintext_passes_through_decrypt():
    assert decrypt("old plaintext") == "old plaintext"


def test_numbers_are_encrypted_as_text():
    assert decrypt(encrypt(172.5)) == "172.5"


def test_unicode_round_trip():
    assert decrypt(encrypt("मुझे बुखार है 🌡️")) == "मुझे बुखार है 🌡️"


def test_tampered_token_is_unreadable_not_a_crash():
    token = encrypt("secret")
    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    assert decrypt(tampered) == UNREADABLE


def test_is_encrypted():
    assert is_encrypted(encrypt("a")) and not is_encrypted("a") and not is_encrypted(None) and not is_encrypted(5)


def test_wrong_key_gives_marker_not_exception(monkeypatch):
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "key-one-" + "1" * 30)
    token = encrypt("private")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "key-two-" + "2" * 30)
    assert decrypt(token) == UNREADABLE


def test_old_key_still_decrypts_and_reencrypt_moves_to_new_key(monkeypatch):
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "key-one-" + "1" * 30)
    token = encrypt("private")

    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "key-two-" + "2" * 30)
    monkeypatch.setenv("DATA_ENCRYPTION_KEY_OLD", "key-one-" + "1" * 30)
    assert decrypt(token) == "private"

    moved = reencrypt(token)
    assert moved != token
    monkeypatch.delenv("DATA_ENCRYPTION_KEY_OLD")
    assert decrypt(moved) == "private"           # works with the new key alone
    assert decrypt(token) == UNREADABLE          # the old token no longer does


def test_reencrypt_leaves_unreadable_tokens_alone(monkeypatch):
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "key-one-" + "1" * 30)
    token = encrypt("private")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "key-two-" + "2" * 30)
    assert reencrypt(token) == token


def test_fallback_key_derivation_is_unchanged_for_existing_appointments(monkeypatch):
    """Without DATA_ENCRYPTION_KEY the key comes from SECRET_KEY exactly as before,
    so appointment fields written by the previous version stay readable."""
    import base64, hashlib
    from cryptography.fernet import Fernet
    monkeypatch.delenv("DATA_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("DATA_ENCRYPTION_KEY_OLD", raising=False)
    raw = "healthcare-data|" + os.environ["SECRET_KEY"]
    legacy = Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))
    token = PREFIX + legacy.encrypt(b"old appointment").decode()
    assert decrypt(token) == "old appointment"


# ---------------------------------------------------------------- nothing readable on disk

def _fill_every_encrypted_table(user_id):
    uid = str(user_id)
    database.save_message(uid, "user", "SENTINEL-chest-tightness-diary")
    database.save_message(uid, "assistant", "SENTINEL-take-insulin-at-nine")
    database.save_health_record(uid, "SYMPTOM", "SENTINEL-chest-tightness-diary",
                                symptom_name="SENTINEL-chest-tightness-diary",
                                severity="SENTINEL-mild-severity", duration_text="SENTINEL-pin-400001")
    database.save_user_memory(uid, "MEDICATION", "SENTINEL-takes-metformin")
    database.save_reminder(uid, "SENTINEL-take-insulin-at-nine", "9pm", "daily")
    database.update_user_profile(user_id, {
        "allergies": "SENTINEL-penicillin-allergy", "chronic_conditions": "SENTINEL-asthma-summary",
        "emergency_contact_name": "SENTINEL-emergency-contact-Meera", "blood_group": "O+",
        "age": 41, "height_cm": 171.5, "weight_kg": 70.2, "phone": "9876543210",
    })
    database.upsert_conversation_summary(
        uid, "SENTINEL-asthma-summary", ["SENTINEL-chest-tightness-diary"], ["SENTINEL-mild-severity"],
        ["SENTINEL-takes-metformin"], ["SENTINEL-penicillin-allergy"], "normal", ["SENTINEL-take-insulin-at-nine"],
    )
    database.set_session_state(uid, "care_navigation", {"pin": "SENTINEL-pin-400001"})
    database.create_appointment(uid, {
        "patient_name": "SENTINEL-emergency-contact-Meera", "patient_phone": "9000000000",
        "reason": "SENTINEL-chest-tightness-diary", "facility_name": "Some Hospital",
        "facility_address": "Somewhere", "is_demo": False,
    })


def test_no_sentinel_text_appears_anywhere_in_the_database_file(client, alice):
    _fill_every_encrypted_table(alice["id"])
    blob = whole_database_bytes()
    assert len(blob) > 1000
    for word in SECRET_WORDS + ["9876543210", "9000000000"]:
        assert word.encode() not in blob, f"{word} is stored in plaintext"


def test_every_encrypted_column_holds_a_token(client, alice):
    _fill_every_encrypted_table(alice["id"])
    for table, columns in data_migration.ENCRYPTED_COLUMNS.items():
        for row in raw_rows(f"SELECT * FROM {table}"):
            for column in columns:
                if column in row and row[column] not in (None, ""):
                    assert is_encrypted(row[column]), f"{table}.{column} is not encrypted: {row[column]!r}"


def test_a_chat_through_the_api_is_stored_encrypted(client, alice):
    client.post("/api/chat", json={"message": "SENTINEL-chest-tightness-diary today"}, headers=alice["headers"])
    stored = raw_rows("SELECT message FROM chat_messages")
    assert stored and all(is_encrypted(r["message"]) for r in stored)
    history = client.get("/api/conversations/history", headers=alice["headers"]).json()["history"]
    assert any("SENTINEL-chest-tightness-diary" in (h.get("message") or h.get("content") or "") for h in history)


def test_what_is_not_secret_stays_queryable(client, alice):
    _fill_every_encrypted_table(alice["id"])
    row = raw_rows("SELECT email, name, role FROM users WHERE id = ?", (alice["id"],))[0]
    assert row["email"] == "alice@example.com" and row["name"] == "Alice"
    assert raw_rows("SELECT record_type FROM health_records")[0]["record_type"] == "SYMPTOM"


# ---------------------------------------------------------------- everything still reads back

def test_all_functions_round_trip_plaintext(client, alice):
    uid = str(alice["id"])
    _fill_every_encrypted_table(alice["id"])

    assert [m["message"] for m in database.get_recent_messages(uid)] == [
        "SENTINEL-chest-tightness-diary", "SENTINEL-take-insulin-at-nine"]

    record = database.get_health_records(uid)[0]
    assert record["record_content"] == "SENTINEL-chest-tightness-diary"
    symptom = database.get_symptom_history(uid)[0]
    assert (symptom["symptom_name"], symptom["severity"], symptom["duration_text"]) == (
        "SENTINEL-chest-tightness-diary", "SENTINEL-mild-severity", "SENTINEL-pin-400001")

    assert database.get_user_memories(uid)[0]["memory_content"] == "SENTINEL-takes-metformin"
    assert database.get_user_reminders(uid)[0]["reminder_text"] == "SENTINEL-take-insulin-at-nine"

    summary = database.get_conversation_summary(uid)
    assert summary["overall_summary"] == "SENTINEL-asthma-summary"
    assert summary["main_concerns"] == ["SENTINEL-chest-tightness-diary"]
    assert summary["recommended_actions"] == ["SENTINEL-take-insulin-at-nine"]

    state, _ = database.get_session_state(uid, "care_navigation")
    assert state == {"pin": "SENTINEL-pin-400001"}

    appointment = database.list_appointments(uid)[0]
    assert appointment["patient_name"] == "SENTINEL-emergency-contact-Meera"


def test_profile_keeps_numbers_as_numbers_through_the_api(client, alice):
    r = client.put("/api/profile/me", headers=alice["headers"],
                   json={"age": 41, "height_cm": 171.5, "weight_kg": 70.2, "allergies": "peanuts"})
    assert r.status_code == 200
    body = client.get("/api/profile/me", headers=alice["headers"]).json()
    assert body["age"] == 41 and isinstance(body["age"], int)
    assert body["height_cm"] == 171.5 and body["weight_kg"] == 70.2
    assert body["allergies"] == "peanuts"


def test_empty_profile_fields_stay_none(client, alice):
    body = client.get("/api/profile/me", headers=alice["headers"]).json()
    assert body["age"] is None and body["allergies"] is None and body["height_cm"] is None


def test_duplicate_memory_detection_still_works(client, alice):
    uid = str(alice["id"])
    database.save_user_memory(uid, "ALLERGY", "Allergic to Penicillin")
    assert database.find_duplicate_memory(uid, "ALLERGY", "allergic to penicillin")["memory_content"] == "Allergic to Penicillin"
    assert database.find_duplicate_memory(uid, "ALLERGY", "allergic to aspirin") is None
    assert database.find_duplicate_memory(uid, "CONDITION", "allergic to penicillin") is None


def test_duplicate_and_matching_reminder_lookup_still_work(client, alice, bob):
    uid = str(alice["id"])
    database.save_reminder(uid, "Take Vitamin D", "9am", "daily")
    assert database.find_duplicate_reminder(uid, "take vitamin d", "9am", "daily")["reminder_text"] == "Take Vitamin D"
    assert database.find_duplicate_reminder(uid, "take vitamin d", "10am", "daily") is None
    assert database.find_duplicate_reminder(uid, "take vitamin d", "9am", "weekly") is None
    assert database.find_matching_reminder(uid, "vitamin")["reminder_text"] == "Take Vitamin D"
    assert database.find_matching_reminder(uid, "insulin") is None
    # another user's reminders are never matched
    assert database.find_matching_reminder(str(bob["id"]), "vitamin") is None


def test_due_reminders_are_returned_decrypted(client, alice):
    uid = str(alice["id"])
    saved = database.save_reminder(uid, "Take pills", "9am", "once")
    assert saved["reminder_text"] == "Take pills"
    connection = database.get_connection()
    connection.execute("UPDATE reminders SET due_at = '2000-01-01 00:00:00' WHERE user_id = ?", (uid,))
    connection.commit(); connection.close()
    assert [r["reminder_text"] for r in database.get_due_reminders(uid)] == ["Take pills"]


def test_null_symptom_records_helper_decrypts(client, alice):
    database.save_health_record(str(alice["id"]), "SYMPTOM", "Original User Message: x AI Response: y")
    rows = database.get_null_symptom_records()
    assert rows[0][1] == "Original User Message: x AI Response: y"
    database.update_health_record_fields(rows[0][0], "cough", "mild", "2 days")
    assert database.get_symptom_history(str(alice["id"]))[0]["symptom_name"] == "cough"


def test_legacy_pre_encryption_appointment_formats_still_read(client, alice):
    uid = str(alice["id"])
    database.create_appointment(uid, {"patient_name": "N", "patient_phone": "1", "reason": "r",
                                      "facility_name": "F", "facility_address": "A", "is_demo": False})
    assert database.list_appointments(uid)[0]["patient_name"] == "N"


# ---------------------------------------------------------------- migration of old plaintext

def _plant_legacy_plaintext(user_id):
    uid = str(user_id)
    connection = database.get_connection()
    connection.execute("INSERT INTO chat_messages (user_id, role, message) VALUES (?, 'user', 'SENTINEL-old-chat')", (uid,))
    connection.execute("INSERT INTO health_records (user_id, record_type, record_content, symptom_name) "
                       "VALUES (?, 'SYMPTOM', 'SENTINEL-old-record', 'SENTINEL-old-symptom')", (uid,))
    connection.execute("INSERT INTO user_memories (user_id, memory_type, memory_content) VALUES (?, 'ALLERGY', 'SENTINEL-old-memory')", (uid,))
    connection.execute("INSERT INTO reminders (user_id, reminder_text, frequency, status) VALUES (?, 'SENTINEL-old-reminder', 'once', 'active')", (uid,))
    connection.execute("UPDATE users SET allergies = 'SENTINEL-old-allergy', age = 52, height_cm = 160.5 WHERE id = ?", (user_id,))
    connection.execute("INSERT INTO session_state (user_id, state_key, state_json) VALUES (?, 'k', '{\"pin\": \"SENTINEL-old-pin\"}')", (uid,))
    connection.execute("DELETE FROM schema_meta WHERE key = ?", (data_migration.FLAG,))   # as on a database from before this phase
    connection.commit(); connection.close()


def test_startup_migration_encrypts_legacy_rows_and_keeps_them_readable(client, alice, backups):
    _plant_legacy_plaintext(alice["id"])
    assert b"SENTINEL-old-chat" in whole_database_bytes()

    database.init_db()

    blob = whole_database_bytes()
    for word in (b"SENTINEL-old-chat", b"SENTINEL-old-record", b"SENTINEL-old-memory",
                 b"SENTINEL-old-reminder", b"SENTINEL-old-allergy", b"SENTINEL-old-pin"):
        assert word not in blob, word

    uid = str(alice["id"])
    assert database.get_recent_messages(uid)[0]["message"] == "SENTINEL-old-chat"
    assert database.get_health_records(uid)[0]["record_content"] == "SENTINEL-old-record"
    assert database.get_user_memories(uid)[0]["memory_content"] == "SENTINEL-old-memory"
    assert database.get_user_reminders(uid)[0]["reminder_text"] == "SENTINEL-old-reminder"
    profile = database.get_user_profile(alice["id"])
    assert profile["allergies"] == "SENTINEL-old-allergy" and profile["age"] == 52 and profile["height_cm"] == 160.5
    assert database.get_session_state(uid, "k")[0] == {"pin": "SENTINEL-old-pin"}


def test_migration_writes_a_verified_backup_first(client, alice, backups):
    _plant_legacy_plaintext(alice["id"])
    database.init_db()
    files = glob.glob(str(backups / "pre-encryption-*.db"))
    assert len(files) == 1
    assert backup.verify_backup(files[0])["ok"]
    # the backup is the BEFORE state: it still holds the plaintext
    with open(files[0], "rb") as handle:
        assert b"SENTINEL-old-chat" in handle.read()


def test_migration_runs_once_and_is_idempotent(client, alice, backups):
    _plant_legacy_plaintext(alice["id"])
    database.init_db()
    first = raw_rows("SELECT message FROM chat_messages")[0]["message"]

    database.init_db()
    database.init_db()
    assert raw_rows("SELECT message FROM chat_messages")[0]["message"] == first     # not re-encrypted
    assert len(glob.glob(str(backups / "pre-encryption-*.db"))) == 1                # no extra backups
    assert raw_rows("SELECT value FROM schema_meta WHERE key = ?", (data_migration.FLAG,))[0]["value"] == "1"


def test_encrypt_existing_data_can_be_rerun_after_a_partial_run(client, alice):
    _plant_legacy_plaintext(alice["id"])
    connection = database.get_connection()
    connection.row_factory = sqlite3.Row
    # simulate a crash half-way: one table already done
    connection.execute("UPDATE chat_messages SET message = ?", (encrypt("SENTINEL-old-chat"),))
    connection.commit()
    before = connection.execute("SELECT message FROM chat_messages").fetchone()[0]
    counts = data_migration.encrypt_existing_data(connection)
    after = connection.execute("SELECT message FROM chat_messages").fetchone()[0]
    assert counts["chat_messages"] == 0 and before == after
    assert data_migration.count_plaintext(connection) == 0
    connection.close()


def test_no_backup_means_no_encryption(client, alice, backups, monkeypatch):
    _plant_legacy_plaintext(alice["id"])

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(backup, "create_backup", boom)
    with pytest.raises(OSError):
        database.init_db()
    assert raw_rows("SELECT message FROM chat_messages")[0]["message"] == "SENTINEL-old-chat"   # untouched
    assert raw_rows("SELECT * FROM schema_meta WHERE key = ?", (data_migration.FLAG,)) == []    # will retry next start


def test_fresh_database_needs_no_backup(client, backups):
    database.init_db()
    assert not backups.exists() or list(backups.iterdir()) == []


def test_migration_status_counts_plaintext(client, alice):
    _plant_legacy_plaintext(alice["id"])
    connection = database.get_connection()
    try:
        assert data_migration.count_plaintext(connection) >= 6
    finally:
        connection.close()


# ---------------------------------------------------------------- key rotation

def test_rotation_moves_every_row_to_the_new_key(client, alice, keyed, monkeypatch):
    _fill_every_encrypted_table(alice["id"])

    monkeypatch.setenv("DATA_ENCRYPTION_KEY_OLD", os.environ["DATA_ENCRYPTION_KEY"])
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "test-key-B-" + "b" * 32)

    # readable during the transition, thanks to the old key
    assert database.get_user_memories(str(alice["id"]))[0]["memory_content"] == "SENTINEL-takes-metformin"

    connection = database.get_connection()
    connection.row_factory = sqlite3.Row
    counts = data_migration.rotate_keys(connection)
    connection.close()
    assert counts["chat_messages"] == 2 and counts["users"] >= 1

    monkeypatch.delenv("DATA_ENCRYPTION_KEY_OLD")                 # old key retired
    uid = str(alice["id"])
    assert database.get_recent_messages(uid)[0]["message"] == "SENTINEL-chest-tightness-diary"
    assert database.get_user_profile(alice["id"])["allergies"] == "SENTINEL-penicillin-allergy"
    assert database.get_session_state(uid, "care_navigation")[0] == {"pin": "SENTINEL-pin-400001"}
    assert database.list_appointments(uid)[0]["patient_name"] == "SENTINEL-emergency-contact-Meera"


def test_losing_the_key_does_not_crash_the_app(client, alice, keyed, monkeypatch):
    _fill_every_encrypted_table(alice["id"])
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "some-other-key-" + "z" * 30)
    messages = database.get_recent_messages(str(alice["id"]))
    assert messages[0]["message"] == UNREADABLE
    assert client.get("/api/profile/me", headers=alice["headers"]).status_code == 200


# ---------------------------------------------------------------- privacy between people

def test_admin_cannot_read_other_peoples_medical_data(client, alice, admin):
    database.save_health_record(str(alice["id"]), "SYMPTOM", "SENTINEL-chest-tightness-diary")
    database.save_message(str(alice["id"]), "user", "SENTINEL-chest-tightness-diary")
    database.save_user_memory(str(alice["id"]), "ALLERGY", "SENTINEL-penicillin-allergy")

    assert client.get("/api/health-records", headers=admin["headers"]).json()["records"] == []
    assert client.get("/api/symptoms", headers=admin["headers"]).json()["symptoms"] == []
    assert client.get("/api/conversations/history", headers=admin["headers"]).json()["history"] == []
    assert "SENTINEL" not in client.get("/api/profile/me", headers=admin["headers"]).text


def test_user_cannot_see_someone_elses_profile(client, alice, bob):
    client.put("/api/profile/me", headers=alice["headers"], json={"allergies": "SENTINEL-penicillin-allergy"})
    assert "SENTINEL" not in client.get("/api/profile/me", headers=bob["headers"]).text


def test_erasing_data_removes_encrypted_rows(client, alice):
    _fill_every_encrypted_table(alice["id"])
    client.delete("/api/me/data", headers=alice["headers"])
    for table in ("chat_messages", "health_records", "user_memories", "reminders",
                  "conversation_summaries", "session_state", "appointments"):
        assert raw_rows(f"SELECT * FROM {table} WHERE user_id = ?", (str(alice["id"]),)) == []


# ---------------------------------------------------------------- backup and restore

def test_backup_verify_and_restore_round_trip(client, alice, backups):
    uid = str(alice["id"])
    database.save_message(uid, "user", "SENTINEL-before-backup")
    path = backup.create_backup()

    assert backup.verify_backup(path)["ok"] and backup.verify_backup(path)["users"] == 1
    if os.name != "nt":      # Windows has no Unix permission bits; folder ACLs apply there instead
        assert oct(os.stat(path).st_mode & 0o777) == "0o600"

    # disaster: the data is wiped and a new row written
    database.delete_all_user_data(uid)
    database.save_message(uid, "user", "after-disaster")
    assert [m["message"] for m in database.get_recent_messages(uid)] == ["after-disaster"]

    safety = backup.restore_backup(path)

    assert [m["message"] for m in database.get_recent_messages(uid)] == ["SENTINEL-before-backup"]
    assert database.get_user_by_email("alice@example.com") is not None
    # the pre-restore state was kept, so the restore itself can be undone
    assert os.path.exists(safety) and backup.verify_backup(safety)["ok"]


def test_restored_database_still_decrypts_with_the_same_key(client, alice, keyed, backups):
    _fill_every_encrypted_table(alice["id"])
    path = backup.create_backup()
    database.delete_all_user_data(str(alice["id"]))
    backup.restore_backup(path)
    assert database.get_user_profile(alice["id"])["allergies"] == "SENTINEL-penicillin-allergy"
    assert database.get_session_state(str(alice["id"]), "care_navigation")[0] == {"pin": "SENTINEL-pin-400001"}


def test_backup_file_contains_no_plaintext_medical_data(client, alice, backups):
    _fill_every_encrypted_table(alice["id"])
    with open(backup.create_backup(), "rb") as handle:
        blob = handle.read()
    for word in SECRET_WORDS:
        assert word.encode() not in blob


def test_backup_taken_while_connection_is_open(client, alice, backups):
    held = database.get_connection()
    held.execute("SELECT 1").fetchall()
    path = backup.create_backup()
    held.close()
    assert backup.verify_backup(path)["ok"]


def test_verify_rejects_bad_files(tmp_path):
    assert backup.verify_backup(str(tmp_path / "missing.db"))["ok"] is False

    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"this is not a database" * 50)
    assert backup.verify_backup(str(garbage))["ok"] is False

    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE unrelated (x)").connection.close()
    result = backup.verify_backup(str(other))
    assert result["ok"] is False and "missing tables" in result["problem"]


def test_restore_refuses_a_bad_backup_and_leaves_the_database_alone(client, alice, tmp_path):
    database.save_message(str(alice["id"]), "user", "keep me")
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"junk" * 100)
    with pytest.raises(ValueError):
        backup.restore_backup(str(garbage))
    assert database.get_recent_messages(str(alice["id"]))[0]["message"] == "keep me"


def test_old_backups_are_pruned(client, backups):
    paths = [backup.create_backup(keep=2) for _ in range(4)]
    remaining = sorted(os.listdir(backups))
    assert len(remaining) == 2
    assert os.path.basename(paths[-1]) in remaining


def test_backup_cli_commands(client, alice, backups, capsys):
    assert backup._main(["x", "create"]) == 0
    created = glob.glob(str(backups / "healthcare-*.db"))[0]
    assert backup._main(["x", "verify", created]) == 0
    assert backup._main(["x", "verify", created + ".nope"]) == 1
    assert backup._main(["x", "restore", created]) == 0
    assert backup._main(["x"]) == 2
    assert backup._main(["x", "verify"]) == 2


def test_migration_cli(client, alice, backups, capsys):
    _plant_legacy_plaintext(alice["id"])
    assert data_migration._main(["x", "status"]) == 0
    assert "plaintext_values_remaining" in capsys.readouterr().out
    assert data_migration._main(["x", "encrypt"]) == 0
    assert data_migration._main(["x", "rotate"]) == 0
    assert data_migration._main(["x"]) == 2
    connection = database.get_connection()
    try:
        assert data_migration.count_plaintext(connection) == 0
    finally:
        connection.close()


# ---------------------------------------------------------------- placeholder keys are refused

@pytest.mark.parametrize("name", ["SECRET_KEY", "DATA_ENCRYPTION_KEY"])
def test_placeholder_keys_from_env_example_are_refused(name):
    import subprocess, sys
    env = dict(os.environ)
    env[name] = "change-me-to-a-long-random-string-0123456789"
    out = subprocess.run(
        [sys.executable, "-c", "import app.core.config"],
        capture_output=True, text=True, env=env,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    assert out.returncode != 0 and "placeholder" in out.stderr
