"""End-to-end test; it intentionally runs the actual pretrained image/text models."""
import io
import os
import uuid
from datetime import datetime, timezone

os.environ.setdefault("APP_SECRET_KEY", "test-only-secret-key-long-enough-for-digest-123456")

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app import main
from app.agents.notification_agent import notify_match


def _photo() -> bytes:
    image = Image.new("RGB", (320, 240), "#e8efe9")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((70, 40, 250, 200), radius=24, fill="#286c9a", outline="#174364", width=7)
    draw.ellipse((180, 105, 215, 140), fill="#d8b96d")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def test_full_real_ai_lost_to_found_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "workflow.db")
    photos = tmp_path / "uploads"
    photos.mkdir()
    monkeypatch.setattr(main, "UPLOAD_DIR", photos)
    main.init_db()
    lost_client, found_client = TestClient(main.app), TestClient(main.app)
    assert lost_client.post("/api/register", json={"name":"Lost Person","email":"lost@sample.test","password":"lost-passphrase-123"}).status_code == 200
    assert found_client.post("/api/register", json={"name":"Found Person","email":"found@sample.test","password":"found-passphrase-123"}).status_code == 200
    staff_client = TestClient(main.app)
    assert staff_client.post("/api/register", json={"name":"Campus Staff","email":"staff@sample.test","password":"staff-passphrase-123"}).status_code == 200
    with main.connect() as db:
        db.execute("UPDATE users SET role='admin' WHERE email='staff@sample.test'")
    print("stage: accounts created", flush=True)
    photo = _photo()
    lost_form = {"report_type":"lost","title":"Blue wallet","description":"Small blue leather wallet with a brass snap and a library card in the inner pocket.","item_date":datetime.now(timezone.utc).date().isoformat(),"location":"North campus library","secret_question":"What color thread is sewn into the card pocket?","secret_answer":"gold thread"}
    found_form = {"report_type":"found","title":"Blue wallet","description":"Blue leather billfold with a brass button found close to the north library.","item_date":datetime.now(timezone.utc).date().isoformat(),"location":"North campus library entrance","secret_question":"What is inside the wallet?","secret_answer":"library card"}
    assert lost_client.post("/api/reports",data=lost_form,files={"image":("lost.png",photo,"image/png")}).status_code == 200
    print("stage: lost report created", flush=True)
    result = found_client.post("/api/reports",data=found_form,files={"image":("found.png",photo,"image/png")})
    print("stage: found report analyzed", flush=True)
    assert result.status_code == 200, result.text
    assert len(result.json()["matches_created"]) == 1
    assert result.json()["candidates_checked"] == 1
    print("stage: model match created", flush=True)
    match_id = result.json()["matches_created"][0]
    with main.connect() as db:
        lost_user_id = db.execute("SELECT user_id FROM reports WHERE report_type='lost'").fetchone()[0]
        notices_before = db.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND match_id=?", (lost_user_id,match_id)).fetchone()[0]
        notify_match(db, lost_user_id, match_id)
        notices_after = db.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND match_id=?", (lost_user_id,match_id)).fetchone()[0]
        assert notices_after == notices_before == 1
    lost_view = lost_client.get("/api/matches").json()[0]
    found_view = found_client.get("/api/matches").json()[0]
    assert found_view["verification_question"] is None
    assert set(lost_view["signals"]) == {"image", "description", "time", "location"}
    assert all(0 <= score <= 1 for score in lost_view["signals"].values())
    assert lost_view["signals"]["time"] == 1
    assert lost_view["signals"]["location"] > 0
    assert lost_view["models"]["image"].startswith("openai/clip")
    assert lost_view["models"]["description"].startswith("sentence-transformers/")
    assert lost_view["details"]["days_apart"] == 0
    assert "north" in lost_view["details"]["shared_location_terms"]
    expected_score = .40*lost_view["signals"]["image"] + .35*lost_view["signals"]["description"] + .15*lost_view["signals"]["time"] + .10*lost_view["signals"]["location"]
    assert abs(lost_view["score"] - expected_score) < .0002
    assert lost_view["verification_question"] == lost_form["secret_question"]
    assert "description" not in lost_view["lost"]
    assert "gold thread" not in str(lost_view)
    outsider = TestClient(main.app)
    assert outsider.post("/api/register",json={"name":"Outside User","email":"outside@sample.test","password":"outside-passphrase-123"}).status_code == 200
    assert outsider.get("/api/matches").json() == []
    assert outsider.get(lost_view["lost"]["image_url"]).status_code == 404
    assert outsider.post(f"/api/matches/{match_id}/verify",json={"answer":"gold thread"}).status_code == 404
    notice = found_client.get("/api/notifications").json()[0]
    assert "possible item match" in notice["message"]
    assert outsider.post(f"/api/notifications/{notice['id']}/read").status_code == 404
    assert found_client.post(f"/api/notifications/{notice['id']}/read").status_code == 200
    wrong_answer = lost_client.post(f"/api/matches/{match_id}/verify",json={"answer":"wrong clue"}).json()
    assert wrong_answer["verified"] is False and wrong_answer["attempts_remaining"] == 4
    assert lost_client.post(f"/api/matches/{match_id}/verify",json={"answer":"gold thread"}).json()["verified"] is True
    assert lost_client.post(f"/api/matches/{match_id}/verify",json={"answer":"gold thread"}).status_code == 409
    print("stage: verification complete", flush=True)
    assert found_client.post(f"/api/matches/{match_id}/review",json={"decision":"accept"}).status_code == 200
    assert found_client.post(f"/api/matches/{match_id}/review",json={"decision":"decline"}).status_code == 409
    print("stage: claim reviewed", flush=True)
    plan = {"public_meeting_place":"Campus security desk","proposed_time":"2030-01-01T10:00:00+00:00"}
    assert lost_client.post(f"/api/matches/{match_id}/recovery",json={"public_meeting_place":"100 Main Street","proposed_time":"2030-01-01T10:00:00+00:00"}).status_code == 400
    past = (datetime.now(timezone.utc).replace(year=2020)).isoformat()
    assert lost_client.post(f"/api/matches/{match_id}/recovery",json={"public_meeting_place":"Campus security desk","proposed_time":past}).status_code == 400
    assert lost_client.post(f"/api/matches/{match_id}/recovery",json=plan).status_code == 200
    assert lost_client.get("/api/matches").json()[0]["recovery"]["public_meeting_place"] == plan["public_meeting_place"]
    assert lost_client.post(f"/api/matches/{match_id}/recovery/decision",json={"decision":"accept"}).status_code == 403
    assert found_client.post(f"/api/matches/{match_id}/recovery/decision",json={"decision":"accept"}).status_code == 200
    print("stage: recovery accepted", flush=True)
    recovery_state = lost_client.get("/api/matches").json()[0]["recovery"]
    assert recovery_state["status"] == "pending_staff"
    assert lost_client.post(f"/api/matches/{match_id}/recovery/complete").status_code == 409
    assert staff_client.post(f"/api/admin/recoveries/{match_id}/decision",json={"decision":"accept"}).json()["status"] == "agreed"
    assert staff_client.post(f"/api/admin/recoveries/{match_id}/decision",json={"decision":"accept"}).status_code == 409
    assert lost_client.post(f"/api/matches/{match_id}/recovery/complete").json()["status"] == "agreed"
    assert found_client.post(f"/api/matches/{match_id}/recovery/complete").json()["status"] == "completed"
    assert lost_client.post(f"/api/matches/{match_id}/recovery/complete").status_code == 409
    assert lost_client.get("/api/matches").json()[0]["status"] == "recovered"
    for client in (lost_client, found_client):
        stats = client.get("/api/analytics").json()["counts"]
        assert stats["recovered_items"] == 1
        assert stats["recovery_success_rate"] == 100
    with main.connect() as db:
        agent_names = {row[0] for row in db.execute("SELECT DISTINCT agent_name FROM agent_runs")}
        assert {"Image Analysis Agent","Description Analysis Agent","Time Analysis Agent","Location Analysis Agent","Matching Agent","Verification Agent","Notification Agent"} <= agent_names
        assert db.execute("SELECT COUNT(*) FROM audit_logs WHERE event='recovery.staff_reviewed'").fetchone()[0] == 1
    assert staff_client.get("/api/admin/agent-runs").json()["runs"]
    assert staff_client.get("/api/admin/audit-logs").status_code == 200
    assert found_client.get("/api/admin/agent-runs").status_code == 403
    print("stage: recovery completed", flush=True)


def test_frontend_assets_and_admin_access(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "frontend.db")
    main.init_db()
    client = TestClient(main.app)
    home = client.get("/")
    assert home.status_code == 200 and "The Lost" in home.text
    css = client.get("/static/style.css")
    premium_css = client.get("/static/premium.css")
    js = client.get("/static/app.js")
    favicon = client.get("/static/favicon.svg")
    assert css.status_code == premium_css.status_code == js.status_code == favicon.status_code == 200
    assert "Content-Security-Policy" in home.headers
    assert home.headers["X-Content-Type-Options"] == "nosniff"
    assert home.headers["X-Frame-Options"] == "DENY"
    assert "image/svg+xml" in home.text and "<svg" in favicon.text
    for page in ("home", "login", "register", "dashboard", "report-lost", "report-found", "matches", "verification", "notifications", "admin"):
        assert page in js.text
    assert 'loading="lazy"' in js.text
    assert "X-Submission-Key" in js.text and "form.dataset.submitting === 'true'" in js.text
    assert "WHY THIS LEAD APPEARED" in js.text and "Agent intelligence center" in js.text
    health = client.get("/api/health").json()
    assert set(health["agents"]) == {"image","description","time","location","matching","verification","notification"}
    assert "@import url('https://fonts.googleapis.com" not in css.text
    assert client.get("/api/matches").status_code == 401
    assert client.get("/api/admin/overview").status_code == 401
    email = f"user-{uuid.uuid4().hex[:10]}@sample.test"
    signup = client.post("/api/register", json={"name":"Regular User","email":email,"password":"long-passphrase-123"})
    assert signup.status_code == 200
    assert client.get("/api/admin/overview").status_code == 403

