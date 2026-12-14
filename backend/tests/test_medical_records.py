import io

import pytest

from app.core import database

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture(autouse=True)
def _reset_record_limits():
    from app.api.routes import records
    records.upload_limiter.reset()
    records.ask_limiter.reset()


def upload(client, who, name="scan.png", data=PNG, **form):
    return client.post("/api/records", headers=who["headers"],
                       files={"file": (name, io.BytesIO(data))}, data=form)


def note(client, who, text="Haemoglobin 11.2 SENTINELTEXT", title="SENTINELTITLE"):
    response = client.post("/api/records/note", headers=who["headers"],
                           json={"title": title, "text": text})
    assert response.status_code == 201, response.text
    return response.json()


def test_upload_and_download_round_trip(client, alice):
    record = upload(client, alice, title="X-ray", category="scan_image").json()
    response = client.get(f"/api/records/{record['id']}/file", headers=alice["headers"])
    assert response.content == PNG
    assert response.headers["content-disposition"].startswith("attachment")
    assert response.headers["cache-control"] == "no-store"


def test_nothing_readable_in_database_file(client, alice):
    note(client, alice)
    upload(client, alice, "SENTINELNAME.png", PNG + b"SENTINELBYTES")
    path = database.DATABASE_NAME
    raw = b""
    for suffix in ("", "-wal"):
        try:
            with open(path + suffix, "rb") as handle:
                raw += handle.read()
        except FileNotFoundError:
            pass
    for secret in (b"SENTINELTEXT", b"SENTINELTITLE", b"SENTINELNAME", b"SENTINELBYTES"):
        assert secret not in raw


def test_another_user_cannot_touch_a_record(client, alice, bob, admin):
    record_id = note(client, alice)["id"]
    for who in (bob, admin):
        h = who["headers"]
        assert client.get(f"/api/records/{record_id}", headers=h).status_code == 404
        assert client.get(f"/api/records/{record_id}/file", headers=h).status_code == 404
        assert client.put(f"/api/records/{record_id}", headers=h, json={"title": "x"}).status_code == 404
        assert client.delete(f"/api/records/{record_id}", headers=h).status_code == 404
        assert client.post(f"/api/records/{record_id}/ask", headers=h,
                           json={"question": "what is it"}).status_code == 404
        assert client.get("/api/records", headers=h).json()["records"] == []


def test_login_required(client):
    assert client.get("/api/records").status_code == 401


@pytest.mark.parametrize("name,data", [
    ("run.exe", b"MZ123"),
    ("fake.png", b"not a png"),
    ("fake.pdf", PNG),
    ("empty.txt", b""),
    ("binary.txt", b"a\x00b"),
    ("script.pdf", b"%PDF-1.4 /JavaScript"),
])
def test_bad_files_are_refused(client, alice, name, data):
    assert upload(client, alice, name, data).status_code == 400


def test_oversized_upload_is_refused(client, alice, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    assert upload(client, alice, data=PNG + b"0" * (2 * 1024 * 1024)).status_code == 413


def test_path_in_filename_is_removed(client, alice):
    assert upload(client, alice, "../../etc/scan.png").json()["filename"] == "scan.png"


def test_search_filter_edit_delete(client, alice):
    first = note(client, alice)
    upload(client, alice, title="Knee photo", category="scan_image")
    get = lambda query: client.get(f"/api/records?{query}", headers=alice["headers"]).json()["records"]

    assert len(get("")) == 2
    assert [r["id"] for r in get("q=haemoglobin")] == [first["id"]]
    assert [r["title"] for r in get("category=scan_image")] == ["Knee photo"]

    edited = client.put(f"/api/records/{first['id']}", headers=alice["headers"],
                        json={"title": "Blood test", "category": "lab_report"}).json()
    assert (edited["title"], edited["category"]) == ("Blood test", "lab_report")

    assert client.delete(f"/api/records/{first['id']}", headers=alice["headers"]).status_code == 200
    assert len(get("")) == 1


def test_erase_my_data_removes_records(client, alice):
    note(client, alice)
    assert client.delete("/api/me/data", headers=alice["headers"]).status_code == 200
    assert client.get("/api/records", headers=alice["headers"]).json()["records"] == []


def test_text_is_read_from_pdf(client, alice):
    stream = b"BT /F1 12 Tf 20 100 Td (Cholesterol 180) Tj ET"
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    pdf, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)

    record = upload(client, alice, "report.pdf", pdf).json()
    assert record["has_text"]
    found = client.get("/api/records?q=cholesterol", headers=alice["headers"]).json()["records"]
    assert [r["id"] for r in found] == [record["id"]]


def test_ask_sends_only_that_record(client, alice, monkeypatch):
    from app.services.llm import client as llm_client
    seen = []
    monkeypatch.setattr(llm_client, "generate", lambda messages, system: seen.append(messages) or "It is 11.2.")

    record_id = note(client, alice)["id"]
    note(client, alice, text="OTHERDOCUMENT", title="other")
    body = client.post(f"/api/records/{record_id}/ask", headers=alice["headers"],
                       json={"question": "What is my haemoglobin?"}).json()

    assert body["answer"] == "It is 11.2." and body["disclaimer"]
    assert "Haemoglobin 11.2" in seen[0][0]["content"]
    assert "OTHERDOCUMENT" not in seen[0][0]["content"]


def test_ask_handles_emergency_failure_and_images(client, alice, monkeypatch):
    from app.services.llm import client as llm_client

    def boom(*args):
        raise RuntimeError("down")

    monkeypatch.setattr(llm_client, "generate", boom)
    record_id = note(client, alice)["id"]
    ask = lambda rid, q: client.post(f"/api/records/{rid}/ask", headers=alice["headers"], json={"question": q})

    assert ask(record_id, "I have severe chest pain and cannot breathe").json()["emergency"] is True
    assert ask(record_id, "What does this say?").status_code == 503
    assert ask(upload(client, alice).json()["id"], "What is this?").status_code == 422


def test_key_rotation_keeps_files_readable(client, alice, monkeypatch):
    from app.core.data_migration import rotate_keys

    old, new = "old-key-for-rotation-test-1234567890", "new-key-for-rotation-test-1234567890"
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", old)
    record_id = upload(client, alice).json()["id"]

    monkeypatch.setenv("DATA_ENCRYPTION_KEY", new)
    monkeypatch.setenv("DATA_ENCRYPTION_KEY_OLD", old)
    connection = database.get_connection()
    rotate_keys(connection)
    connection.close()
    monkeypatch.delenv("DATA_ENCRYPTION_KEY_OLD")

    response = client.get(f"/api/records/{record_id}/file", headers=alice["headers"])
    assert response.content == PNG
