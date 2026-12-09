"""Regression tests for authentication, uploads, idempotency, and safe AI failure handling."""
import io
import os
import uuid
from datetime import date

os.environ.setdefault("APP_SECRET_KEY", "test-only-secret-key-long-enough-for-digest-123456")

from fastapi.testclient import TestClient
from PIL import Image

from app import main


def image_bytes(size=(24, 24)) -> bytes:
    image = Image.new("RGB", size, "#3673aa")
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def register(client: TestClient, email: str = "owner@example.test") -> None:
    response = client.post("/api/register", json={"name": "Test Owner", "email": email, "password": "long-test-password-123"})
    assert response.status_code == 200, response.text


def fields(**overrides):
    data = {
        "report_type": "lost",
        "title": "Blue wallet",
        "description": "Blue leather wallet with brass snap.",
        "item_date": date.today().isoformat(),
        "location": "North campus library",
        "secret_question": "What color is the inside thread?",
        "secret_answer": "gold thread",
    }
    data.update(overrides)
    return data


def upload(client: TestClient, *, key: str | None = None, payload: bytes | None = None, data=None):
    headers = {"X-Submission-Key": key} if key else {}
    return client.post(
        "/api/reports",
        data=data or fields(),
        files={"image": ("item.png", payload if payload is not None else image_bytes(), "image/png")},
        headers=headers,
    )


def setup_paths(tmp_path, monkeypatch):
    photos = tmp_path / "uploads"
    photos.mkdir()
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "audit.db")
    monkeypatch.setattr(main, "UPLOAD_DIR", photos)
    main.init_db()
    return photos


def test_authentication_upload_safety_and_idempotency(tmp_path, monkeypatch):
    photos = setup_paths(tmp_path, monkeypatch)
    owner, outsider = TestClient(main.app), TestClient(main.app)

    assert owner.post("/api/register", json={"name": "  ", "email": "blank@example.test", "password": "long-test-password-123"}).status_code == 400
    register(owner)
    assert owner.post("/api/register", json={"name": "Other Name", "email": "OWNER@example.test", "password": "long-test-password-123"}).status_code == 409
    login_client = TestClient(main.app)
    assert login_client.post("/api/login", json={"email":"owner@example.test","password":"incorrect-password-123"}).status_code == 401
    assert login_client.post("/api/login", json={"email":"OWNER@example.test","password":"long-test-password-123"}).status_code == 200
    login_cookie = login_client.cookies.get("lf_session")
    assert login_cookie
    with main.connect() as db:
        db.execute("UPDATE sessions SET expires_at='2000-01-01T00:00:00+00:00' WHERE token_hash=?", (main._session_hash(login_cookie),))
    assert login_client.get("/api/me").status_code == 401
    assert login_client.post("/api/logout").status_code == 200
    assert login_client.get("/api/me").status_code == 401
    cookie = owner.cookies.get("lf_session")
    assert cookie
    session_cookie = next(cookie for cookie in owner.cookies.jar if cookie.name == "lf_session")
    assert session_cookie.has_nonstandard_attr("HttpOnly")
    assert session_cookie.get_nonstandard_attr("SameSite") == "strict"
    user_row = None
    with main.connect() as db:
        user_row = db.execute("SELECT password_hash FROM users WHERE email=?", ("owner@example.test",)).fetchone()
    assert user_row and user_row["password_hash"] != "long-test-password-123"
    # Authentication and malformed upload requests fail cleanly without writes.
    assert outsider.get("/api/matches").status_code == 401
    missing = owner.post("/api/reports", data=fields())
    assert missing.status_code == 422
    assert upload(owner, payload=b"<html>not an image</html>").status_code == 400
    assert upload(owner, payload=b"x" * (main.MAX_IMAGE_BYTES + 1)).status_code == 400
    monkeypatch.setattr(main, "MAX_IMAGE_PIXELS", 100)
    assert upload(owner, payload=image_bytes((24, 24))).status_code == 400
    monkeypatch.setattr(main, "MAX_IMAGE_PIXELS", 20_000_000)
    assert upload(owner, data=fields(title=" ")).status_code == 400
    assert len(list(photos.iterdir())) == 0

    # The same client-generated key is safe to retry; one report and one image remain.
    key = str(uuid.uuid4())
    first = upload(owner, key=key)
    assert first.status_code == 200, first.text
    second = upload(owner, key=key, data=fields(title="Different retry payload"))
    assert second.status_code == 200, second.text
    assert second.json()["reused"] is True
    duplicate = upload(owner, key=str(uuid.uuid4()))
    assert duplicate.status_code == 409 and "identical open report" in duplicate.json()["detail"]
    with main.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 1
    assert len(list(photos.iterdir())) == 1
    saved = Image.open(next(photos.iterdir()))
    assert saved.format == "JPEG" and max(saved.size) <= 2048
    reports = owner.get("/api/reports/mine?q=wallet").json()
    assert len(reports) == 1 and reports[0]["category"] == "other"
    assert "description" not in reports[0]
    stats = owner.get("/api/analytics").json()["counts"]
    assert stats["lost_reports"] == 1 and stats["found_reports"] == 0
    assert outsider.post("/api/register", json={"name": "Other User", "email": "other@example.test", "password": "long-test-password-123"}).status_code == 200
    assert outsider.get("/api/reports/mine").json() == []
    assert outsider.get("/api/matches").json() == []


def test_invalid_threshold_and_ai_failure_do_not_save_partial_reports(tmp_path, monkeypatch):
    photos = setup_paths(tmp_path, monkeypatch)
    owner, holder = TestClient(main.app), TestClient(main.app)
    register(owner, "lost@example.test")
    register(holder, "found@example.test")
    monkeypatch.setenv("MATCH_THRESHOLD", "not-a-number")
    invalid_config = upload(owner, key=str(uuid.uuid4()))
    assert invalid_config.status_code == 503
    assert len(list(photos.iterdir())) == 0
    monkeypatch.setenv("MATCH_THRESHOLD", "0.38")

    first = upload(owner, key=str(uuid.uuid4()))
    assert first.status_code == 200, first.text
    def fail_analysis(*_args, **_kwargs):
        raise RuntimeError("model unavailable")
    monkeypatch.setattr(main, "analyze_pair", fail_analysis)
    failed = upload(holder, key=str(uuid.uuid4()), data=fields(report_type="found"))
    assert failed.status_code == 503
    with main.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 1
    assert len(list(photos.iterdir())) == 1


def test_login_attempts_are_throttled_by_hashed_identity(tmp_path, monkeypatch):
    setup_paths(tmp_path, monkeypatch)
    client = TestClient(main.app)
    register(client, "throttle@example.test")
    for _ in range(10):
        response = client.post("/api/login", json={"email":"THROTTLE@example.test","password":"wrong-passphrase-123"})
        assert response.status_code == 401
    blocked = client.post("/api/login", json={"email":"throttle@example.test","password":"long-test-password-123"})
    assert blocked.status_code == 429
    with main.connect() as db:
        row = db.execute("SELECT identity_hash,COUNT(*) attempts FROM login_attempts GROUP BY identity_hash").fetchone()
        assert row["identity_hash"] != "throttle@example.test"
        assert len(row["identity_hash"]) == 64 and row["attempts"] == 10


def test_admin_can_moderate_without_private_description_access(tmp_path, monkeypatch):
    setup_paths(tmp_path, monkeypatch)
    admin = TestClient(main.app)
    register(admin, "admin@example.test")
    created = upload(admin, key=str(uuid.uuid4()), data=fields(description="private detail that admin must not receive"))
    assert created.status_code == 200, created.text
    with main.connect() as db:
        db.execute("UPDATE users SET role='admin' WHERE email=?", ("admin@example.test",))
    overview = admin.get("/api/admin/overview")
    assert overview.status_code == 200
    assert len(overview.json()["reports"]) == 1
    assert "private detail that admin must not receive" not in overview.text
    changed = admin.post(f"/api/admin/reports/{created.json()['report_id']}/status", json={"status":"closed"})
    assert changed.status_code == 200 and changed.json()["status"] == "closed"
    assert admin.post(f"/api/admin/reports/{created.json()['report_id']}/status", json={"status":"open"}).status_code == 200

