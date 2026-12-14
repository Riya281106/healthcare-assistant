"""Image reading (vision model) and speech-to-text, both through Groq.

Models change often on the provider side, so both can be set in .env.
Nothing here is written to disk or logged.
"""

import io
import os
import re
import base64

from openai import OpenAI
from PIL import Image, ImageOps

from app.services.llm.config import llm_settings

MAX_PIXELS = 40_000_000
MAX_SIDE = 1600
MAX_PDF_OCR_PAGES = 3


class InvalidMedia(ValueError):
    pass


def vision_model() -> str:
    return os.getenv("VISION_MODEL", "qwen/qwen3.8-27b")


def stt_model() -> str:
    return os.getenv("STT_MODEL", "whisper-large-v3")


def _client() -> OpenAI:
    return OpenAI(api_key=llm_settings.API_KEY, base_url="https://api.groq.com/openai/v1",
                  timeout=60, max_retries=1)


def prepare_image(data: bytes) -> bytes:
    """Validate, rotate, shrink and re-encode as JPEG. Re-encoding drops EXIF (including GPS)."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in ("JPEG", "PNG", "WEBP"):
                raise InvalidMedia("Only JPG, PNG and WEBP images are allowed.")
            if image.width * image.height > MAX_PIXELS:
                raise InvalidMedia("The image dimensions are too large.")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=85)
            return out.getvalue()
    except InvalidMedia:
        raise
    except Exception:
        raise InvalidMedia("The image is damaged or not really an image.")


def pdf_page_images(data: bytes) -> list:
    """First pages of a scanned PDF as JPEGs."""
    import pypdfium2

    try:
        document = pypdfium2.PdfDocument(data)
        pages = []
        for index in range(min(len(document), MAX_PDF_OCR_PAGES)):
            page = document[index]
            width, height = page.get_size()
            scale = min(2.0, MAX_SIDE / max(width, height, 1))
            out = io.BytesIO()
            page.render(scale=scale).to_pil().save(out, "PNG")
            pages.append(prepare_image(out.getvalue()))
        document.close()
        return pages
    except Exception:
        raise InvalidMedia("This PDF could not be opened.")


def read_image(jpeg: bytes, instruction: str, system: str) -> str:
    url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    response = _client().chat.completions.create(
        model=vision_model(),
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": [
                {"type": "text", "text": instruction},
                {"type": "image_url", "image_url": {"url": url}},
            ]},
        ],
        temperature=0.1,
        max_tokens=3000,
    )
    text = response.choices[0].message.content or ""
    # Reasoning models may include their thinking; never show or store it.
    return re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.DOTALL).strip()


_AUDIO = (
    (lambda d: d[:4] == b"\x1a\x45\xdf\xa3", "webm"),
    (lambda d: d[:4] == b"OggS", "ogg"),
    (lambda d: d[4:8] == b"ftyp", "mp4"),
    (lambda d: d[:4] == b"RIFF" and d[8:12] == b"WAVE", "wav"),
    (lambda d: d[:3] == b"ID3" or d[:2] in (b"\xff\xfb", b"\xff\xf3"), "mp3"),
)


def audio_extension(data: bytes) -> str:
    for matches, extension in _AUDIO:
        if matches(data):
            return extension
    raise InvalidMedia("This is not a supported audio recording.")


def transcribe(data: bytes, language: str = "") -> str:
    options = {"language": language} if language in ("en", "hi", "mr") else {}
    result = _client().audio.transcriptions.create(
        model=stt_model(),
        file=(f"recording.{audio_extension(data)}", data),
        **options,
    )
    return (result.text or "").strip()
