"""
Field-level encryption for personal and medical data stored in the database
(chat messages, health records, memories, reminder text, profile health fields,
conversation summaries, saved location/session state, appointment details).

Fernet = AES-128-CBC + HMAC-SHA256 (from the `cryptography` package). A database
file or backup that leaks on its own does not reveal those fields.

Keys
----
DATA_ENCRYPTION_KEY       primary key: used to encrypt, and to decrypt.
DATA_ENCRYPTION_KEY_OLD   optional, comma-separated retired keys: decrypt only.
                          Use them to rotate: put the old key here, set a new
                          DATA_ENCRYPTION_KEY, then run
                          `python -m app.core.data_migration rotate`.

If DATA_ENCRYPTION_KEY is not set the key is derived from SECRET_KEY (kept so
data written by earlier versions stays readable). That ties your data to the
login-signing secret, so set a dedicated key and keep it separate.
IMPORTANT: lose the key and the encrypted fields are gone for good.

Values are stored as  "enc1:<token>".  Anything without that prefix is treated
as legacy plaintext and returned unchanged, which is what lets old rows keep
working until the one-time migration encrypts them.
"""

import base64
import hashlib
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

PREFIX = "enc1:"
UNREADABLE = "[unreadable: encryption key changed]"


def _derive(raw: str) -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())
    return Fernet(key)


@lru_cache(maxsize=8)
def _build(primary_raw: str, old_raw: str) -> MultiFernet:
    keys = [_derive(primary_raw)]
    for extra in old_raw.split(","):
        extra = extra.strip()
        if extra:
            keys.append(_derive(extra))
    return MultiFernet(keys)


def _fernet() -> MultiFernet:
    primary = os.getenv("DATA_ENCRYPTION_KEY") or ("healthcare-data|" + (os.getenv("SECRET_KEY") or ""))
    return _build(primary, os.getenv("DATA_ENCRYPTION_KEY_OLD", ""))


def has_dedicated_key() -> bool:
    return bool(os.getenv("DATA_ENCRYPTION_KEY"))


def is_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(value):
    """Encrypt a value (None and "" are returned as they are). Already-encrypted text is not encrypted twice."""
    if value is None or value == "":
        return value
    if is_encrypted(value):
        return value
    return PREFIX + _fernet().encrypt(str(value).encode("utf-8")).decode("ascii")


def decrypt(value):
    """Return plaintext. Legacy plaintext passes through; an unreadable token gives a visible marker."""
    if not is_encrypted(value):
        return value
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return UNREADABLE


def reencrypt(value):
    """Return the value encrypted under the CURRENT primary key (used by key rotation)."""
    if value is None or value == "":
        return value
    if is_encrypted(value):
        try:
            token = value[len(PREFIX):].encode("ascii")
            return PREFIX + _fernet().rotate(token).decode("ascii")
        except (InvalidToken, ValueError):
            return value          # cannot read it with any known key: leave it untouched
    return encrypt(value)


def encrypt_bytes(data: bytes) -> bytes:
    """Encrypt file content before it is stored."""
    return _fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    """Raises InvalidToken when no configured key can read the file."""
    return _fernet().decrypt(token)


def reencrypt_bytes(token: bytes) -> bytes:
    try:
        return _fernet().rotate(token)
    except InvalidToken:
        return token          # unreadable with any known key: leave it untouched
