import io

import pytest
from PIL import Image

from app.services import media

WEBM = b"\x1a\x45\xdf\xa3" + b"0" * 32


@pytest.fixture(autouse=True)
def _reset_limits():
    from app.api.routes import media as routes, records
    for limiter in (routes.media_limiter, records.ask_limiter, records.upload_limiter):
        limiter.reset()


def picture(size=(3000, 1500), fmt="JPEG", **options):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, fmt, **options)
    return out.getvalue()


def post(client, who, path, data, **form):
    return client.post(path, headers=who["headers"], data=form,
                       files={"file": ("f.jpg", io.BytesIO(data))})


def test_image_is_shrunk_and_metadata_removed():
    exif = Image.Exif()
    exif[0x010E] = "SENTINEL-location"
    result = media.prepare_image(picture(exif=exif))
    assert max(Image.open(io.BytesIO(result)).size) == 1600
    assert b"SENTINEL" not in result


@pytest.mark.parametrize("data", [b"not an image", b"\xff\xd8\xff broken", picture(fmt="GIF", size=(5, 5))])
def test_bad_images_are_refused(data):
    with pytest.raises(media.InvalidMedia):
        media.prepare_image(data)


def test_thinking_is_never_returned(monkeypatch):
    from types import SimpleNamespace as NS
    reply = NS(choices=[NS(message=NS(content="<think>secret</think>\nVisible text"))])
    monkeypatch.setattr(media, "_client",
                        lambda: NS(chat=NS(completions=NS(create=lambda **k: reply))))
    assert media.read_image(b"x", "q", "s") == "Visible text"


def test_voice_to_text(client, alice, monkeypatch):
    monkeypatch.setattr(media, "transcribe", lambda data, language: "I have a headache")
    response = post(client, alice, "/api/media/transcribe", WEBM, language="en")
    assert response.json() == {"text": "I have a headache"}


def test_voice_rejects_non_audio_and_needs_login(client, alice):
    assert post(client, alice, "/api/media/transcribe", b"not audio").status_code == 400
    assert client.post("/api/media/transcribe", files={"file": ("a", io.BytesIO(WEBM))}).status_code == 401


def test_photo_question(client, alice, monkeypatch):
    monkeypatch.setattr(media, "read_image", lambda *a: "A small red mark.")
    body = post(client, alice, "/api/media/image", picture(), question="What is this?").json()
    assert body["answer"] == "A small red mark." and "diagnosis" in body["disclaimer"]


def test_photo_emergency_skips_ai(client, alice, monkeypatch):
    monkeypatch.setattr(media, "read_image", lambda *a: pytest.fail("AI must not be called"))
    body = post(client, alice, "/api/media/image", picture(),
                question="I have severe chest pain and cannot breathe").json()
    assert body["emergency"] is True


def test_photo_service_failure(client, alice, monkeypatch):
    def boom(*args):
        raise RuntimeError("down")
    monkeypatch.setattr(media, "read_image", boom)
    assert post(client, alice, "/api/media/image", picture()).status_code == 503


@pytest.mark.parametrize("data,name", [
    (picture(), "report.jpg"),
    (picture(fmt="PDF", size=(600, 800)), "scan.pdf"),
])
def test_read_text_from_photo_and_scanned_pdf(client, alice, bob, monkeypatch, data, name):
    monkeypatch.setattr(media, "read_image", lambda *a: "Platelets 250000")
    record = client.post("/api/records", headers=alice["headers"],
                         files={"file": (name, io.BytesIO(data))}).json()
    assert not record["has_text"]
    url = f"/api/records/{record['id']}/read-text"
    assert client.post(url, headers=bob["headers"]).status_code == 404
    assert client.post(url, headers=alice["headers"]).json()["has_text"]
    found = client.get("/api/records?q=platelets", headers=alice["headers"]).json()["records"]
    assert len(found) == 1
