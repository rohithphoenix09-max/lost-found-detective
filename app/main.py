from __future__ import annotations

import json
import hashlib
import logging
import math
import os
import re
import secrets
import sqlite3
import uuid
from time import perf_counter
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from fastapi import Cookie, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

ROOT = Path(__file__).resolve().parent.parent
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from .agents.matching_agent import analyze_pair, agents_status
from .agents.notification_agent import notify_match, notify_recovery
from .agents.telemetry import record_agent_run, record_audit
from .agents.verification_agent import digest, verify

APP_STORAGE_DIR = Path(
    os.getenv("APP_STORAGE_DIR") or "/tmp/lost-found-detective"
).expanduser()
DB_DIR, UPLOAD_DIR, FRONTEND_DIR = APP_STORAGE_DIR / "data", APP_STORAGE_DIR / "storage" / "uploads", ROOT / "frontend"
DB_PATH = DB_DIR / "lost_found_mvp.db"
DB_DIR.mkdir(parents=True,exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
MAX_REPORT_TEXT = 2_000
SESSION_DAYS = 7
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(_: FastAPI):
    secret = os.getenv("APP_SECRET_KEY", "")
    if len(secret) < 32 or secret.casefold().startswith("replace-with"):
        raise RuntimeError("Set APP_SECRET_KEY to a unique random value of at least 32 characters in .env")
    init_db()
    yield


app = FastAPI(title="The Lost & Found Detective", version="2.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; font-src 'self' data:; form-action 'self'; "
        "base-uri 'self'; frame-ancestors 'none'"
    )
    return response


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(DB_PATH, timeout=20)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=20000")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          email TEXT NOT NULL UNIQUE COLLATE NOCASE,
          password_hash TEXT NOT NULL,
          role TEXT NOT NULL DEFAULT 'user',
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          expires_at TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reports (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          report_type TEXT NOT NULL CHECK(report_type IN ('lost','found')),
          title TEXT NOT NULL,
          category TEXT NOT NULL DEFAULT 'other',
          description TEXT NOT NULL,
          item_date TEXT NOT NULL,
          location TEXT NOT NULL,
          image_path TEXT NOT NULL,
          secret_question TEXT NOT NULL,
          secret_answer_hash TEXT NOT NULL,
          idempotency_key TEXT,
          content_hash TEXT,
          status TEXT NOT NULL DEFAULT 'open',
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS matches (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          lost_report_id INTEGER NOT NULL REFERENCES reports(id),
          found_report_id INTEGER NOT NULL REFERENCES reports(id),
          score REAL NOT NULL,
          signals_json TEXT NOT NULL,
          models_json TEXT NOT NULL,
          details_json TEXT NOT NULL DEFAULT '{}',
          status TEXT NOT NULL DEFAULT 'suggested',
          verification_attempts INTEGER NOT NULL DEFAULT 0,
          verification_passed INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          UNIQUE(lost_report_id, found_report_id)
        );
        CREATE TABLE IF NOT EXISTS notifications (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
          message TEXT NOT NULL,
          is_read INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS recoveries (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          match_id INTEGER NOT NULL UNIQUE REFERENCES matches(id) ON DELETE CASCADE,
          proposed_by INTEGER NOT NULL REFERENCES users(id),
          public_meeting_place TEXT NOT NULL,
          proposed_time TEXT NOT NULL,
          lost_accepted INTEGER NOT NULL DEFAULT 0,
          found_accepted INTEGER NOT NULL DEFAULT 0,
          lost_completed INTEGER NOT NULL DEFAULT 0,
          found_completed INTEGER NOT NULL DEFAULT 0,
          staff_decision TEXT,
          staff_reviewed_by INTEGER REFERENCES users(id),
          staff_reviewed_at TEXT,
          completed_at TEXT,
          status TEXT NOT NULL DEFAULT 'proposed',
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS agent_runs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          trace_id TEXT NOT NULL,
          report_id INTEGER REFERENCES reports(id) ON DELETE SET NULL,
          match_id INTEGER REFERENCES matches(id) ON DELETE SET NULL,
          agent_name TEXT NOT NULL,
          task TEXT NOT NULL,
          status TEXT NOT NULL CHECK(status IN ('completed','error','skipped')),
          duration_ms REAL NOT NULL DEFAULT 0,
          result_summary TEXT NOT NULL DEFAULT '',
          error_type TEXT,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
          event TEXT NOT NULL,
          subject_type TEXT NOT NULL,
          subject_id INTEGER,
          details_json TEXT NOT NULL DEFAULT '{}',
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS login_attempts (
          identity_hash TEXT NOT NULL,
          attempted_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reports_type_status ON reports(report_type,status);
        CREATE INDEX IF NOT EXISTS idx_matches_lost ON matches(lost_report_id);
        CREATE INDEX IF NOT EXISTS idx_matches_found ON matches(found_report_id);
        CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id,is_read);
        CREATE INDEX IF NOT EXISTS idx_reports_matching ON reports(report_type,status,item_date);
        CREATE INDEX IF NOT EXISTS idx_reports_user_created ON reports(user_id,created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_agent_runs_recent ON agent_runs(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_agent_runs_trace ON agent_runs(trace_id);
        CREATE INDEX IF NOT EXISTS idx_audit_recent ON audit_logs(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_login_attempts_identity ON login_attempts(identity_hash,attempted_at);
        """)
        # Keep databases created by an earlier MVP revision usable.
        columns = {row[1] for row in db.execute("PRAGMA table_info(users)")}
        if "role" not in columns:
            db.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
        report_columns = {row[1] for row in db.execute("PRAGMA table_info(reports)")}
        if "idempotency_key" not in report_columns:
            db.execute("ALTER TABLE reports ADD COLUMN idempotency_key TEXT")
        if "category" not in report_columns:
            db.execute("ALTER TABLE reports ADD COLUMN category TEXT NOT NULL DEFAULT 'other'")
        if "content_hash" not in report_columns:
            db.execute("ALTER TABLE reports ADD COLUMN content_hash TEXT")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_reports_user_submission ON reports(user_id,idempotency_key) WHERE idempotency_key IS NOT NULL")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_reports_user_duplicate ON reports(user_id,report_type,content_hash) WHERE content_hash IS NOT NULL AND status='open'")
        recovery_columns = {row[1] for row in db.execute("PRAGMA table_info(recoveries)")}
        if "staff_decision" not in recovery_columns:
            db.execute("ALTER TABLE recoveries ADD COLUMN staff_decision TEXT")
        if "staff_reviewed_by" not in recovery_columns:
            db.execute("ALTER TABLE recoveries ADD COLUMN staff_reviewed_by INTEGER REFERENCES users(id)")
        if "staff_reviewed_at" not in recovery_columns:
            db.execute("ALTER TABLE recoveries ADD COLUMN staff_reviewed_at TEXT")
        if "completed_at" not in recovery_columns:
            db.execute("ALTER TABLE recoveries ADD COLUMN completed_at TEXT")
        match_columns = {row[1] for row in db.execute("PRAGMA table_info(matches)")}
        if "details_json" not in match_columns:
            db.execute("ALTER TABLE matches ADD COLUMN details_json TEXT NOT NULL DEFAULT '{}'")


def _password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    result = __import__("hashlib").scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{result.hex()}"


def _password_ok(password: str, saved: str) -> bool:
    import hashlib
    try:
        salt_hex, expected = saved.split(":", 1)
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1).hex()
        return secrets.compare_digest(got, expected)
    except (ValueError, TypeError):
        return False


def _session_hash(token: str) -> str:
    import hashlib
    return hashlib.sha256(token.encode()).hexdigest()


def _match_threshold() -> float:
    try:
        threshold = float(os.getenv("MATCH_THRESHOLD", "0.38"))
    except (TypeError, ValueError) as exc:
        raise RuntimeError("MATCH_THRESHOLD must be a number between 0 and 1") from exc
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise RuntimeError("MATCH_THRESHOLD must be a number between 0 and 1")
    return threshold


def _log_agent_event(trace_id: str, agent_name: str, task: str, status: str, duration_ms: float,
                     result_summary: str = "", error_type: str | None = None,
                     report_id: int | None = None, match_id: int | None = None) -> None:
    """Persist telemetry without allowing a logging outage to change AI scores."""
    try:
        with connect() as db:
            record_agent_run(db, trace_id=trace_id, agent_name=agent_name, task=task, status=status,
                             duration_ms=duration_ms, result_summary=result_summary, error_type=error_type,
                             report_id=report_id, match_id=match_id)
    except Exception:
        logger.exception("Could not persist agent execution telemetry")


def _audit(db: sqlite3.Connection, actor_id: int | None, event: str, subject_type: str,
           subject_id: int | None, **details) -> None:
    record_audit(db, actor_id=actor_id, event=event, subject_type=subject_type,
                 subject_id=subject_id, details=details)


def _safe_image(contents: bytes) -> bytes:
    """Validate, orient, resize, and re-encode an uploaded image without metadata."""
    import io
    import warnings
    from PIL import Image, ImageOps

    allowed_formats = {"JPEG", "PNG", "WEBP"}
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(contents)) as check:
            if check.format not in allowed_formats:
                raise ValueError("Choose a valid JPG, PNG, or WEBP image")
            if check.width < 1 or check.height < 1 or check.width * check.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image dimensions are too large")
            check.verify()
        with Image.open(io.BytesIO(contents)) as source:
            image = ImageOps.exif_transpose(source)
            if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")
            image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True, progressive=True)
    return output.getvalue()


def _analyze_candidates(draft: dict, candidates: list[dict], report_type: str) -> list[tuple[dict, dict, str]]:
    analyses = []
    for other in candidates:
        lost, found = (draft, other) if report_type == "lost" else (other, draft)
        trace_id = str(uuid.uuid4())
        callback = lambda agent, task, status, duration, result, error: _log_agent_event(
            trace_id, agent, task, status, duration, result, error
        )
        analysis = analyze_pair(lost, found, event_callback=callback)
        analyses.append((other, analysis, trace_id))
    return analyses


def current_user(session: str | None = Cookie(default=None, alias="lf_session")) -> dict:
    if not session:
        raise HTTPException(401, "Sign in to continue")
    with connect() as db:
        row = db.execute("SELECT u.id,u.name,u.email,u.role,s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?", (_session_hash(session),)).fetchone()
        if not row or row["expires_at"] <= utcnow():
            raise HTTPException(401, "Session expired; please sign in again")
        return dict(row)


def _set_session(response: Response, user_id: int) -> None:
    token = secrets.token_urlsafe(40)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    with connect() as db:
        db.execute("INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)", (_session_hash(token), user_id, expires.isoformat(), utcnow()))
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (utcnow(),))
    response.set_cookie("lf_session", token, httponly=True, secure=os.getenv("COOKIE_SECURE", "0") == "1", samesite="strict", max_age=SESSION_DAYS * 86400, path="/")


class Credentials(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=10, max_length=128)


class AnswerBody(BaseModel):
    answer: str = Field(min_length=2, max_length=500)


class RecoveryBody(BaseModel):
    public_meeting_place: str = Field(min_length=4, max_length=160)
    proposed_time: str = Field(min_length=8, max_length=80)


class DecisionBody(BaseModel):
    decision: str = Field(pattern="^(accept|decline)$")


class ReportStatusBody(BaseModel):
    status: str = Field(pattern="^(open|closed)$")


def _match_for_user(db: sqlite3.Connection, match_id: int, user_id: int):
    row = db.execute("""SELECT m.*, l.user_id lost_user_id,l.title lost_title,l.item_date lost_date,l.location lost_location,
        l.image_path lost_image,l.secret_question, f.user_id found_user_id,f.title found_title,
        f.item_date found_date,f.location found_location,f.image_path found_image
        FROM matches m JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id
        WHERE m.id=? AND (l.user_id=? OR f.user_id=?)""", (match_id, user_id, user_id)).fetchone()
    if not row:
        raise HTTPException(404, "Match not found")
    return dict(row)


def _participant_image(db: sqlite3.Connection, filename: str, user_id: int) -> Path:
    # Images remain private until a real AI match connects the two reports.
    safe_name = Path(filename).name
    row = db.execute("""SELECT 1 FROM reports r WHERE r.image_path=? AND EXISTS(
      SELECT 1 FROM matches m JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id
      WHERE (l.user_id=? OR f.user_id=?) AND (m.lost_report_id=r.id OR m.found_report_id=r.id))""", (str(UPLOAD_DIR / safe_name), user_id, user_id)).fetchone()
    path = UPLOAD_DIR / safe_name
    if not row or not path.is_file():
        raise HTTPException(404, "Image not found")
    return path


@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "agents": agents_status()}


@app.post("/api/register")
def register(payload: Credentials, response: Response):
    email = payload.email.strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(400, "Enter a valid email address")
    name = (payload.name or "").strip()
    if len(name) < 2:
        raise HTTPException(400, "Your name is required")
    try:
        with connect() as db:
            cur = db.execute("INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)", (name, email, _password_hash(payload.password), utcnow()))
            user_id = cur.lastrowid
            _audit(db, user_id, "user.registered", "user", user_id)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "An account with this email already exists")
    _set_session(response, user_id)
    return {"id": user_id, "name": name, "email": email, "role": "user"}


@app.post("/api/login")
def login(payload: Credentials, response: Response):
    email = payload.email.strip().casefold()
    identity_hash = hashlib.sha256(email.encode()).hexdigest()
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
    with connect() as db:
        db.execute("DELETE FROM login_attempts WHERE attempted_at<?", (cutoff,))
        failures = db.execute("SELECT COUNT(*) FROM login_attempts WHERE identity_hash=? AND attempted_at>=?", (identity_hash, cutoff)).fetchone()[0]
        row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if failures >= 10:
        raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")
    if not row or not _password_ok(payload.password, row["password_hash"]):
        with connect() as db:
            db.execute("INSERT INTO login_attempts(identity_hash,attempted_at) VALUES(?,?)", (identity_hash, utcnow()))
        raise HTTPException(401, "Email or password is incorrect")
    with connect() as db:
        db.execute("DELETE FROM login_attempts WHERE identity_hash=?", (identity_hash,))
        _audit(db, row["id"], "user.login", "user", row["id"])
    _set_session(response, row["id"])
    return {"id": row["id"], "name": row["name"], "email": row["email"], "role": row["role"]}


@app.post("/api/logout")
def logout(response: Response, session: str | None = Cookie(default=None, alias="lf_session")):
    if session:
        with connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (_session_hash(session),))
    response.delete_cookie("lf_session", path="/")
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return {key: user[key] for key in ("id", "name", "email", "role")}


@app.get("/api/images/{filename}")
def private_image(filename: str, user: dict = Depends(current_user)):
    with connect() as db:
        path = _participant_image(db, filename, user["id"])
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


@app.post("/api/reports")
async def create_report(
    request: Request, report_type: str = Form(...), title: str = Form(...), category: str = Form("other"), description: str = Form(...),
    item_date: str = Form(...), location: str = Form(...), secret_question: str = Form(...),
    secret_answer: str = Form(...), image: UploadFile = File(...), user: dict = Depends(current_user),
):
    if report_type not in ("lost", "found"):
        raise HTTPException(400, "Report type must be lost or found")
    category = category.strip().casefold()
    if category not in {"electronics", "clothing", "bags", "wallets", "keys", "documents", "jewelry", "accessories", "other"}:
        raise HTTPException(400, "Choose a valid item category")
    title, description, location = title.strip(), description.strip(), location.strip()
    secret_question, secret_answer = secret_question.strip(), secret_answer.strip()
    if not all((title, description, location, secret_question, secret_answer)):
        raise HTTPException(400, "Please complete all required fields")
    if len(title) > 100 or len(description) > MAX_REPORT_TEXT or len(location) > 120 or len(secret_question) > 180 or len(secret_answer) > 200:
        raise HTTPException(400, "One or more fields exceed their allowed length")
    try:
        parsed_date = date.fromisoformat(item_date)
        if parsed_date > date.today():
            raise ValueError
    except ValueError:
        raise HTTPException(400, "Enter a valid date that is not in the future")
    try:
        threshold = _match_threshold()
    except RuntimeError as exc:
        raise HTTPException(503, "AI matching configuration is invalid. Contact the administrator.") from exc
    submission_key = request.headers.get("X-Submission-Key")
    if submission_key:
        try:
            submission_key = str(uuid.UUID(submission_key))
        except ValueError as exc:
            raise HTTPException(400, "Invalid submission key") from exc
        with connect() as db:
            existing = db.execute("SELECT id FROM reports WHERE user_id=? AND idempotency_key=?", (user["id"], submission_key)).fetchone()
            if existing:
                return {"report_id": existing["id"], "candidates_checked": 0, "matches_created": [], "reused": True,
                        "message": "This report was already saved; no duplicate was created."}
    contents = await image.read(MAX_IMAGE_BYTES + 1)
    if len(contents) > MAX_IMAGE_BYTES:
        raise HTTPException(400, "Image must be smaller than 5 MB")
    try:
        normalized_image = await run_in_threadpool(_safe_image, contents)
    except Exception as exc:
        raise HTTPException(400, "The uploaded file must be a valid JPG, PNG, or WEBP image under the size limit") from exc
    canonical = "\n".join((report_type, category, title.casefold(), re.sub(r"\s+", " ", description.casefold()),
                           item_date, re.sub(r"\s+", " ", location.casefold())))
    content_hash = hashlib.sha256(canonical.encode("utf-8") + b"\0" + hashlib.sha256(normalized_image).digest()).hexdigest()
    with connect() as db:
        duplicate = db.execute("SELECT id FROM reports WHERE user_id=? AND report_type=? AND content_hash=? AND status='open'",
                               (user["id"], report_type, content_hash)).fetchone()
    if duplicate:
        raise HTTPException(409, "This looks like an identical open report you already submitted.")
    try:
        secret_hash = digest(secret_answer)
    except RuntimeError as exc:
        raise HTTPException(500, "Verification security is not configured correctly") from exc
    image_name = f"{uuid.uuid4().hex}.jpg"
    image_path = UPLOAD_DIR / image_name
    try:
        image_path.write_bytes(normalized_image)
    except OSError as exc:
        raise HTTPException(500, "The report image could not be stored. Please try again.") from exc
    other_type = "found" if report_type == "lost" else "lost"
    try:
        with connect() as db:
            candidates = [dict(row) for row in db.execute("SELECT id,user_id,report_type,title,description,item_date,location,image_path FROM reports WHERE report_type=? AND status='open' AND user_id<>?", (other_type, user["id"])).fetchall()]
        draft = {"user_id": user["id"], "report_type": report_type, "title": title, "description": description,
                 "item_date": item_date, "location": location.strip(), "image_path": str(image_path)}
        analyses = await run_in_threadpool(_analyze_candidates, draft, candidates, report_type) if candidates else []
    except Exception:
        image_path.unlink(missing_ok=True)
        logger.exception("AI analysis failed while a report was being submitted")
        raise HTTPException(503, "AI matching is temporarily unavailable. Your report was not saved; please try again later.")

    try:
        with connect() as db:
            cursor = db.execute("""INSERT INTO reports(user_id,report_type,title,category,description,item_date,location,image_path,secret_question,secret_answer_hash,idempotency_key,content_hash,created_at)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (user["id"], report_type, title, category, description, item_date, location, str(image_path), secret_question, secret_hash, submission_key, content_hash, utcnow()))
            report_id = cursor.lastrowid
            _audit(db, user["id"], "report.created", "report", report_id, report_type=report_type, category=category)
            current = dict(db.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone())
            matched_ids = []
            for other, analysis, trace_id in analyses:
                db.execute("UPDATE agent_runs SET report_id=? WHERE trace_id=?", (report_id, trace_id))
                lost, found = (current, other) if report_type == "lost" else (other, current)
                if analysis["score"] < threshold:
                    continue
                cursor = db.execute("""INSERT OR IGNORE INTO matches(lost_report_id,found_report_id,score,signals_json,models_json,details_json,created_at)
                  VALUES(?,?,?,?,?,?,?)""", (lost["id"], found["id"], analysis["score"], json.dumps(analysis["signals"]), json.dumps(analysis["models"]), json.dumps(analysis.get("details", {})), utcnow()))
                if cursor.rowcount:
                    match_id = cursor.lastrowid
                    db.execute("UPDATE agent_runs SET match_id=? WHERE trace_id=?", (match_id, trace_id))
                    matched_ids.append(match_id)
                    _audit(db, user["id"], "match.created", "match", match_id, score=analysis["score"])
                    notify_match(db, lost["user_id"], match_id)
                    notify_match(db, found["user_id"], match_id)
    except sqlite3.IntegrityError:
        image_path.unlink(missing_ok=True)
        if submission_key:
            with connect() as db:
                existing = db.execute("SELECT id FROM reports WHERE user_id=? AND idempotency_key=?", (user["id"], submission_key)).fetchone()
            if existing:
                return {"report_id": existing["id"], "candidates_checked": 0, "matches_created": [], "reused": True,
                        "message": "This report was already saved; no duplicate was created."}
        logger.exception("Report database constraint failed")
        raise HTTPException(409, "This report could not be saved because it conflicts with an existing report.")
    except Exception:
        image_path.unlink(missing_ok=True)
        logger.exception("Report could not be saved")
        raise HTTPException(500, "The report could not be saved. Please try again.")
    return {"report_id": report_id, "candidates_checked": len(candidates), "matches_created": matched_ids,
            "message": "Report saved. AI matching was run against existing reports." if candidates else "Report saved. It will be compared when a complementary report is submitted."}


@app.get("/api/reports/mine")
def my_reports(q: str = "", category: str | None = None, user: dict = Depends(current_user)):
    query = q.strip()[:120]
    with connect() as db:
        rows = db.execute("""SELECT id,report_type,title,category,item_date,location,status,created_at FROM reports
          WHERE user_id=? AND (?='' OR title LIKE ? OR description LIKE ? OR category LIKE ?)
            AND (? IS NULL OR category=?) ORDER BY created_at DESC LIMIT 200""",
          (user["id"], query, f"%{query}%", f"%{query}%", f"%{query}%", category, category)).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/matches")
def list_matches(user: dict = Depends(current_user)):
    with connect() as db:
        rows = db.execute("""SELECT m.*,l.user_id lost_user_id,l.title lost_title,l.item_date lost_date,l.location lost_location,
          l.image_path lost_image,l.secret_question,f.user_id found_user_id,f.title found_title,
          f.item_date found_date,f.location found_location,f.image_path found_image,
          r.id recovery_id,r.proposed_by recovery_proposed_by,r.public_meeting_place recovery_place,r.proposed_time recovery_time,
          r.lost_accepted recovery_lost_accepted,r.found_accepted recovery_found_accepted,
          r.lost_completed recovery_lost_completed,r.found_completed recovery_found_completed,r.status recovery_status,r.created_at recovery_created_at,
          r.staff_decision recovery_staff_decision,r.staff_reviewed_at recovery_staff_reviewed_at
          FROM matches m JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id
          LEFT JOIN recoveries r ON r.match_id=m.id
          WHERE l.user_id=? OR f.user_id=? ORDER BY m.score DESC,m.created_at DESC""", (user["id"], user["id"])).fetchall()
        result = []
        for raw in rows:
            row = dict(raw)
            recovery = ({"id": row["recovery_id"], "match_id": row["id"], "proposed_by": row["recovery_proposed_by"],
                         "public_meeting_place": row["recovery_place"], "proposed_time": row["recovery_time"],
                         "lost_accepted": row["recovery_lost_accepted"], "found_accepted": row["recovery_found_accepted"],
                         "lost_completed": row["recovery_lost_completed"], "found_completed": row["recovery_found_completed"],
                         "status": row["recovery_status"], "created_at": row["recovery_created_at"],
                         "staff_decision": row["recovery_staff_decision"], "staff_reviewed_at": row["recovery_staff_reviewed_at"]}
                        if row["recovery_id"] is not None else None)
            result.append({
                "id": row["id"], "score": row["score"], "signals": json.loads(row["signals_json"]),
                "models": json.loads(row["models_json"]), "details": json.loads(row["details_json"] or "{}"), "status": row["status"],
                "lost": {"title": row["lost_title"], "date": row["lost_date"], "area": row["lost_location"], "image_url": f"/api/images/{Path(row['lost_image']).name}"},
                "found": {"title": row["found_title"], "date": row["found_date"], "area": row["found_location"], "image_url": f"/api/images/{Path(row['found_image']).name}"},
                "is_lost_owner": row["lost_user_id"] == user["id"],
                "verification_question": row["secret_question"] if row["lost_user_id"] == user["id"] else None,
                "verification_passed": bool(row["verification_passed"]), "verification_attempts": row["verification_attempts"],
                "recovery": recovery,
            })
    return result


@app.post("/api/matches/{match_id}/verify")
def verify_ownership(match_id: int, payload: AnswerBody, user: dict = Depends(current_user)):
    started = perf_counter()
    with connect() as db:
        match = _match_for_user(db, match_id, user["id"])
        if user["id"] != match["lost_user_id"]:
            raise HTTPException(403, "Only the lost-item reporter may answer this ownership question")
        if match["status"] != "suggested" or match["verification_passed"]:
            raise HTTPException(409, "This match is no longer accepting verification answers")
        if match["verification_attempts"] >= 5:
            raise HTTPException(429, "Verification attempts are locked; contact the other participant")
        lost = db.execute("SELECT secret_answer_hash FROM reports WHERE id=?", (match["lost_report_id"],)).fetchone()
        passed = verify(payload.answer, lost["secret_answer_hash"])
        record_agent_run(db, trace_id=str(uuid.uuid4()), match_id=match_id,
                         agent_name="Verification Agent", task="Check the claimant response against the hashed private clue",
                         status="completed", duration_ms=(perf_counter() - started) * 1000,
                         result_summary="Answer matched; holder review required" if passed else "Answer did not match")
        _audit(db, user["id"], "ownership.answer_checked", "match", match_id, answer_matched=passed)
        attempts = match["verification_attempts"] + 1
        db.execute("UPDATE matches SET verification_attempts=?,verification_passed=?,status=? WHERE id=?",
                   (attempts, int(passed), "verification_pending_review" if passed else match["status"], match_id))
        if passed:
            notify_recovery(db, match["found_user_id"], match_id, "The claimant answered the private item question. Review the match and decide whether to proceed.")
    # The answer is checked against a keyed digest; it is never stored or returned.
    return {"verified": passed, "attempts_remaining": 5 - attempts,
            "message": "Answer received. The item holder must review this claim." if passed else "That answer did not match. Try again if you know another private detail."}


@app.post("/api/matches/{match_id}/review")
def review_claim(match_id: int, payload: DecisionBody, user: dict = Depends(current_user)):
    with connect() as db:
        match = _match_for_user(db, match_id, user["id"])
        if user["id"] != match["found_user_id"]:
            raise HTTPException(403, "Only the found-item reporter can review the claimant's answer")
        if match["status"] != "verification_pending_review":
            raise HTTPException(409, "There is no ownership answer awaiting review")
        if payload.decision == "accept" and not match["verification_passed"]:
            raise HTTPException(409, "The private question must be answered correctly before review")
        status = "claim_accepted" if payload.decision == "accept" else "dismissed"
        db.execute("UPDATE matches SET status=? WHERE id=?", (status, match_id))
        _audit(db, user["id"], "ownership.claim_reviewed", "match", match_id, decision=payload.decision)
        notify_recovery(db, match["lost_user_id"], match_id,
                        "The item holder accepted the claim. You can suggest a public recovery plan." if payload.decision == "accept" else "The item holder dismissed this potential match.")
    return {"ok": True, "status": status}


@app.post("/api/matches/{match_id}/recovery")
def propose_recovery(match_id: int, payload: RecoveryBody, user: dict = Depends(current_user)):
    place = payload.public_meeting_place.strip()
    if not place or re.search(r"\b(apartment|apt|unit|room|house number|street address|my home|my house)\b", place, re.I) or re.search(
        r"\b\d{1,6}\s+[A-Za-z0-9'.-]+(?:\s+[A-Za-z0-9'.-]+){0,4}\s+(?:street|st|road|rd|avenue|ave|lane|ln|drive|dr|boulevard|blvd|court|ct|highway|hwy)\b", place, re.I
    ):
        raise HTTPException(400, "Choose a public venue area, not a private address")
    try:
        proposed_at = datetime.fromisoformat(payload.proposed_time.replace("Z", "+00:00"))
        if proposed_at.tzinfo is None or proposed_at <= datetime.now(timezone.utc):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "Choose a future time with a timezone")
    with connect() as db:
        match = _match_for_user(db, match_id, user["id"])
        if match["status"] != "claim_accepted":
            raise HTTPException(409, "The item holder must accept the claim before arranging recovery")
        lost_yes, found_yes = int(user["id"] == match["lost_user_id"]), int(user["id"] == match["found_user_id"])
        existing = db.execute("SELECT status FROM recoveries WHERE match_id=?", (match_id,)).fetchone()
        if existing and existing["status"] == "declined":
            db.execute("""UPDATE recoveries SET proposed_by=?,public_meeting_place=?,proposed_time=?,lost_accepted=?,found_accepted=?,
              lost_completed=0,found_completed=0,staff_decision=NULL,staff_reviewed_by=NULL,staff_reviewed_at=NULL,completed_at=NULL,status='proposed',created_at=? WHERE match_id=?""",
              (user["id"],place,payload.proposed_time,lost_yes,found_yes,utcnow(),match_id))
        elif existing:
            raise HTTPException(409, "A recovery plan already exists")
        else:
            db.execute("""INSERT INTO recoveries(match_id,proposed_by,public_meeting_place,proposed_time,lost_accepted,found_accepted,status,created_at)
              VALUES(?,?,?,?,?,?,?,?)""", (match_id, user["id"], place, payload.proposed_time, lost_yes, found_yes, "proposed", utcnow()))
        other_id = match["found_user_id"] if user["id"] == match["lost_user_id"] else match["lost_user_id"]
        notify_recovery(db, other_id, match_id, "A participant proposed a public recovery plan. Review and accept or decline it.")
        _audit(db, user["id"], "recovery.proposed", "match", match_id)
    return {"ok": True, "status": "proposed"}


@app.post("/api/matches/{match_id}/recovery/decision")
def decide_recovery(match_id: int, payload: DecisionBody, user: dict = Depends(current_user)):
    with connect() as db:
        match = _match_for_user(db, match_id, user["id"])
        recovery = db.execute("SELECT * FROM recoveries WHERE match_id=?", (match_id,)).fetchone()
        if not recovery:
            raise HTTPException(404, "No recovery plan exists")
        if recovery["proposed_by"] == user["id"]:
            raise HTTPException(403, "The other participant must accept or decline this plan")
        if recovery["status"] != "proposed":
            raise HTTPException(409, "This recovery plan is no longer awaiting a decision")
        if payload.decision == "decline":
            db.execute("UPDATE recoveries SET status='declined' WHERE match_id=?", (match_id,))
            db.execute("UPDATE matches SET status='claim_accepted' WHERE id=?", (match_id,))
            proposer = match["lost_user_id"] if recovery["proposed_by"] == match["found_user_id"] else match["found_user_id"]
            notify_recovery(db, proposer, match_id, "The other participant declined the proposed recovery plan. You may suggest another public venue and time.")
            _audit(db, user["id"], "recovery.plan_declined", "match", match_id)
            return {"ok": True, "status": "declined"}
        column = "lost_accepted" if user["id"] == match["lost_user_id"] else "found_accepted"
        db.execute(f"UPDATE recoveries SET {column}=1 WHERE match_id=?", (match_id,))
        latest = db.execute("SELECT * FROM recoveries WHERE match_id=?", (match_id,)).fetchone()
        status = "pending_staff" if latest["lost_accepted"] and latest["found_accepted"] else "proposed"
        db.execute("UPDATE recoveries SET status=? WHERE match_id=?", (status, match_id))
        db.execute("UPDATE matches SET status='recovery_pending_staff' WHERE id=?", (match_id,)) if status == "pending_staff" else None
        _audit(db, user["id"], "recovery.participant_accepted", "match", match_id, awaiting_staff=status == "pending_staff")
        if status == "pending_staff":
            for participant_id in (match["lost_user_id"], match["found_user_id"]):
                notify_recovery(db, participant_id, match_id, "Both participants accepted. An authorized staff member must approve the handoff.")
            with connect() as admins:
                admin_ids = [row[0] for row in admins.execute("SELECT id FROM users WHERE role='admin'")]
            for admin_id in admin_ids:
                notify_recovery(db, admin_id, match_id, "A recovery plan is waiting for staff approval.")
        else:
            notify_recovery(db, match["lost_user_id"] if user["id"] == match["found_user_id"] else match["found_user_id"], match_id,
                            "A participant accepted the recovery plan.")
    return {"ok": True, "status": status}


@app.post("/api/matches/{match_id}/recovery/complete")
def complete_recovery(match_id: int, user: dict = Depends(current_user)):
    with connect() as db:
        match = _match_for_user(db, match_id, user["id"])
        recovery = db.execute("SELECT * FROM recoveries WHERE match_id=?", (match_id,)).fetchone()
        if not recovery or recovery["status"] != "agreed":
            raise HTTPException(409, "Both people must agree to the recovery plan first")
        column = "lost_completed" if user["id"] == match["lost_user_id"] else "found_completed"
        db.execute(f"UPDATE recoveries SET {column}=1 WHERE match_id=?", (match_id,))
        latest = db.execute("SELECT * FROM recoveries WHERE match_id=?", (match_id,)).fetchone()
        status = "completed" if latest["lost_completed"] and latest["found_completed"] else "agreed"
        db.execute("UPDATE recoveries SET status=? WHERE match_id=?", (status, match_id))
        if status == "completed":
            db.execute("UPDATE matches SET status='recovered' WHERE id=?", (match_id,))
            db.execute("UPDATE reports SET status='recovered' WHERE id IN (?,?)", (match["lost_report_id"], match["found_report_id"]))
            db.execute("UPDATE recoveries SET completed_at=? WHERE match_id=?", (utcnow(), match_id))
        _audit(db, user["id"], "recovery.participant_completed", "match", match_id, recovery_completed=status == "completed")
    return {"ok": True, "status": status, "message": "Recovery completed by both participants." if status == "completed" else "Your confirmation is saved; waiting for the other participant."}


@app.get("/api/notifications")
def notifications(user: dict = Depends(current_user)):
    with connect() as db:
        rows = db.execute("SELECT id,match_id,message,is_read,created_at FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100", (user["id"],)).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, user: dict = Depends(current_user)):
    with connect() as db:
        cur = db.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (notification_id, user["id"]))
        if not cur.rowcount:
            raise HTTPException(404, "Notification not found")
        _audit(db, user["id"], "notification.read", "notification", notification_id)
    return {"ok": True}


def admin_user(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(403, "Admin access required")
    return user


def _analytics(user_id: int | None = None) -> dict:
    params: tuple = () if user_id is None else (user_id, user_id)
    report_filter = "" if user_id is None else "WHERE user_id=?"
    match_filter = "" if user_id is None else "WHERE l.user_id=? OR f.user_id=?"
    with connect() as db:
        report_counts = {row["report_type"]: row["count"] for row in db.execute(
            f"SELECT report_type,COUNT(*) count FROM reports {report_filter} GROUP BY report_type", (() if user_id is None else (user_id,)))}
        match_counts = db.execute(f"""SELECT COUNT(*) total,
            SUM(CASE WHEN m.status IN ('suggested','verification_pending_review','claim_accepted','recovery_pending_staff','recovery_agreed') THEN 1 ELSE 0 END) potential,
            SUM(CASE WHEN m.status IN ('suggested','verification_pending_review') THEN 1 ELSE 0 END) pending_verification,
            SUM(CASE WHEN m.status='recovered' THEN 1 ELSE 0 END) recovered
            FROM matches m JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id {match_filter}""", params).fetchone()
        category_filter = "" if user_id is None else "WHERE user_id=?"
        categories = db.execute(f"SELECT category,COUNT(*) count FROM reports {category_filter} GROUP BY category ORDER BY count DESC,category LIMIT 8",
                                (() if user_id is None else (user_id,))).fetchall()
        monthly_report_rows = db.execute(f"SELECT substr(created_at,1,7) month,report_type,COUNT(*) count FROM reports {report_filter} GROUP BY month,report_type",
                                         (() if user_id is None else (user_id,))).fetchall()
        recovery_filter = "" if user_id is None else "AND (l.user_id=? OR f.user_id=?)"
        recovered_rows = db.execute(f"""SELECT substr(r.completed_at,1,7) month,COUNT(*) count FROM recoveries r
          JOIN matches m ON m.id=r.match_id JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id
          WHERE r.status='completed' AND r.completed_at IS NOT NULL {recovery_filter} GROUP BY month""", (() if user_id is None else params)).fetchall()
    monthly = {}
    today = date.today().replace(day=1)
    months = []
    for back in reversed(range(6)):
        year, month = today.year, today.month - back
        while month <= 0:
            year -= 1
            month += 12
        key = f"{year:04d}-{month:02d}"
        monthly[key] = {"month": key, "lost": 0, "found": 0, "recovered": 0}
        months.append(key)
    for row in monthly_report_rows:
        if row["month"] in monthly:
            monthly[row["month"]][row["report_type"]] = row["count"]
    for row in recovered_rows:
        if row["month"] in monthly:
            monthly[row["month"]]["recovered"] = row["count"]
    total = match_counts["total"] or 0
    recovered = match_counts["recovered"] or 0
    return {"counts": {"lost_reports": report_counts.get("lost", 0), "found_reports": report_counts.get("found", 0),
                       "potential_matches": match_counts["potential"] or 0, "recovered_items": recovered,
                       "pending_verifications": match_counts["pending_verification"] or 0,
                       "recovery_success_rate": round((recovered / total) * 100, 1) if total else 0},
            "monthly_activity": [monthly[key] for key in months],
            "categories": [dict(row) for row in categories]}


@app.get("/api/analytics")
def user_analytics(user: dict = Depends(current_user)):
    return _analytics(user["id"])


@app.get("/api/admin/overview")
def admin_overview(_: dict = Depends(admin_user)):
    with connect() as db:
        counts = {
            "users": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "open_reports": db.execute("SELECT COUNT(*) FROM reports WHERE status='open'").fetchone()[0],
            "matches": db.execute("SELECT COUNT(*) FROM matches").fetchone()[0],
            "recoveries": db.execute("SELECT COUNT(*) FROM recoveries WHERE status='completed'").fetchone()[0],
            "pending_staff_approvals": db.execute("SELECT COUNT(*) FROM recoveries WHERE status='pending_staff'").fetchone()[0],
        }
        reports = db.execute("""SELECT r.id,r.report_type,r.title,r.item_date,r.location,r.status,r.created_at,u.name reporter
          FROM reports r JOIN users u ON u.id=r.user_id ORDER BY r.created_at DESC LIMIT 50""").fetchall()
        matches = db.execute("""SELECT m.id,m.score,m.status,m.created_at,l.title lost_title,f.title found_title
          FROM matches m JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id
          ORDER BY m.created_at DESC LIMIT 50""").fetchall()
        pending_recoveries = db.execute("""SELECT r.match_id,r.public_meeting_place,r.proposed_time,r.created_at,l.title lost_title,f.title found_title
          FROM recoveries r JOIN matches m ON m.id=r.match_id JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id
          WHERE r.status='pending_staff' ORDER BY r.created_at LIMIT 100""").fetchall()
    return {"counts": counts, "reports": [dict(row) for row in reports], "matches": [dict(row) for row in matches],
            "pending_recoveries": [dict(row) for row in pending_recoveries], "analytics": _analytics(), "agents": agents_status()}


@app.get("/api/admin/agent-runs")
def admin_agent_runs(_: dict = Depends(admin_user)):
    with connect() as db:
        rows = db.execute("""SELECT id,trace_id,report_id,match_id,agent_name,task,status,duration_ms,result_summary,error_type,created_at
          FROM agent_runs ORDER BY id DESC LIMIT 250""").fetchall()
    return {"agents": agents_status(), "runs": [dict(row) for row in rows]}


@app.get("/api/admin/audit-logs")
def admin_audit_logs(_: dict = Depends(admin_user)):
    with connect() as db:
        rows = db.execute("""SELECT a.id,a.actor_id,u.name actor_name,a.event,a.subject_type,a.subject_id,a.details_json,a.created_at
          FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 250""").fetchall()
    return [{**dict(row), "details": json.loads(row["details_json"])} for row in rows]


@app.post("/api/admin/recoveries/{match_id}/decision")
def staff_recovery_decision(match_id: int, payload: DecisionBody, user: dict = Depends(admin_user)):
    with connect() as db:
        recovery = db.execute("""SELECT r.*,m.lost_report_id,m.found_report_id,l.user_id lost_user_id,f.user_id found_user_id
          FROM recoveries r JOIN matches m ON m.id=r.match_id JOIN reports l ON l.id=m.lost_report_id JOIN reports f ON f.id=m.found_report_id
          WHERE r.match_id=?""", (match_id,)).fetchone()
        if not recovery:
            raise HTTPException(404, "Recovery plan not found")
        if recovery["status"] != "pending_staff":
            raise HTTPException(409, "This recovery plan is not awaiting staff approval")
        reviewed_at = utcnow()
        if payload.decision == "accept":
            db.execute("UPDATE recoveries SET status='agreed',staff_decision='accept',staff_reviewed_by=?,staff_reviewed_at=? WHERE match_id=?",
                       (user["id"], reviewed_at, match_id))
            db.execute("UPDATE matches SET status='recovery_agreed' WHERE id=?", (match_id,))
            message = "An authorized staff member approved the recovery plan. Confirm the handoff after meeting."
        else:
            db.execute("UPDATE recoveries SET status='declined',staff_decision='decline',staff_reviewed_by=?,staff_reviewed_at=? WHERE match_id=?",
                       (user["id"], reviewed_at, match_id))
            db.execute("UPDATE matches SET status='claim_accepted' WHERE id=?", (match_id,))
            message = "An authorized staff member declined the recovery plan. You may propose another public plan."
        for participant_id in (recovery["lost_user_id"], recovery["found_user_id"]):
            notify_recovery(db, participant_id, match_id, message)
        _audit(db, user["id"], "recovery.staff_reviewed", "match", match_id, decision=payload.decision)
    return {"ok": True, "status": "agreed" if payload.decision == "accept" else "declined"}


@app.post("/api/admin/reports/{report_id}/status")
def admin_set_report_status(report_id: int, payload: ReportStatusBody, user: dict = Depends(admin_user)):
    # Admin panel can close an unsafe/spam report. It cannot alter recovery decisions.
    status = payload.status
    with connect() as db:
        try:
            cur = db.execute("UPDATE reports SET status=? WHERE id=? AND status<>'recovered'", (status, report_id))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "An identical open report already exists for this account.") from exc
        if not cur.rowcount:
            raise HTTPException(404, "Report not found or already recovered")
        _audit(db, user["id"], "admin.report_moderated", "report", report_id, status=status)
    return {"ok": True, "status": status}
