"""Checks uploaded files and reads text out of them.

The type is decided by the file's first bytes, never by the name or the
Content-Type the browser sends. This is not a virus scanner.
"""

import io
import os
import re

from app.core.logging_config import get_logger

logger = get_logger("record_files")

MAX_TEXT_CHARS = 50_000
MAX_PDF_PAGES = 50

_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".txt": "text/plain",
}


class InvalidFile(ValueError):
    pass


def safe_filename(name: str) -> str:
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r'[\x00-\x1f"<>:|?*;]', "_", name).strip(". ")
    if len(name) > 120:
        stem, ext = os.path.splitext(name)
        name = stem[: 120 - len(ext)] + ext
    return name or "record"


def _matches(mime: str, data: bytes) -> bool:
    if mime == "application/pdf":
        return data.startswith(b"%PDF-")
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def check_file(filename: str, data: bytes) -> str:
    """Return the MIME type, or raise InvalidFile with a message for the user."""
    mime = _TYPES.get(os.path.splitext(filename)[1].lower())
    if not mime:
        raise InvalidFile("Only PDF, JPG, PNG, WEBP and TXT files are allowed.")
    if not data:
        raise InvalidFile("The file is empty.")
    if not _matches(mime, data):
        raise InvalidFile("The file's content does not match its extension.")
    if mime == "application/pdf" and (b"/JavaScript" in data or b"/Launch" in data):
        raise InvalidFile("This PDF contains scripts or launch actions and was refused.")
    return mime


def extract_text(mime: str, data: bytes) -> str:
    """Text from notes and text-based PDFs. Images and scanned PDFs need OCR (not built yet)."""
    if mime == "text/plain":
        return data.decode("utf-8-sig")[:MAX_TEXT_CHARS]
    if mime != "application/pdf":
        return ""
    try:
        from pypdf import PdfReader

        parts, total = [], 0
        for page in PdfReader(io.BytesIO(data)).pages[:MAX_PDF_PAGES]:
            text = page.extract_text() or ""
            parts.append(text)
            total += len(text)
            if total >= MAX_TEXT_CHARS:
                break
        return "\n".join(parts).strip()[:MAX_TEXT_CHARS]
    except Exception as error:
        # The file is still stored; it just cannot be searched or asked about.
        logger.warning("could not read PDF text: %s", type(error).__name__)
        return ""
