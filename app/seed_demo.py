"""Seed opt-in demo records and compute matches with the real AI agents."""
from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import date, timedelta

from PIL import Image, ImageDraw

from .main import UPLOAD_DIR, _match_threshold, _password_hash, connect, init_db, utcnow
from .agents.matching_agent import analyze_pair
from .agents.notification_agent import notify_match
from .agents.verification_agent import digest
from .agents.telemetry import record_agent_run, record_audit


def main() -> None:
    if len(os.getenv("APP_SECRET_KEY", "")) < 32:
        raise SystemExit("Set APP_SECRET_KEY to a random value of at least 32 characters before seeding.")
    threshold = _match_threshold()
    init_db()
    lost_email, found_email = "lost.demo@example.test", "found.demo@example.test"
    with connect() as db:
        if db.execute("SELECT 1 FROM users WHERE email IN (?,?)", (lost_email, found_email)).fetchone():
            print("Demo account already exists. Remove data/lost_found_mvp.db to seed a fresh demo.")
            return
        lost_user = db.execute("INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)", ("Demo Lost Reporter", lost_email, _password_hash("LostDemo!2026"), utcnow())).lastrowid
        found_user = db.execute("INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)", ("Demo Item Holder", found_email, _password_hash("FoundDemo!2026"), utcnow())).lastrowid
        base = UPLOAD_DIR / "demo-wallet-base.png"
        image = Image.new("RGB", (640, 420), "#e8efe9")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((180, 90, 455, 330), radius=36, fill="#286c9a", outline="#174364", width=10)
        draw.rounded_rectangle((315, 160, 455, 250), radius=20, fill="#347fae", outline="#174364", width=6)
        draw.ellipse((367, 192, 402, 227), fill="#d8b96d")
        draw.text((220, 116), "DEMO WALLET", fill="white")
        image.save(base)
        lost_photo, found_photo = UPLOAD_DIR / "demo-lost-wallet.png", UPLOAD_DIR / "demo-found-wallet.png"
        shutil.copyfile(base, lost_photo)
        shutil.copyfile(base, found_photo)
        lost_date, found_date = (date.today()-timedelta(days=1)).isoformat(), date.today().isoformat()
        lost_report = db.execute("""INSERT INTO reports(user_id,report_type,title,category,description,item_date,location,image_path,secret_question,secret_answer_hash,created_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (lost_user,"lost","Blue leather wallet","wallets","Blue bifold leather wallet with a brass button and a campus library card inside.",lost_date,"North campus library",str(lost_photo),"What color is the thread inside the card pocket?",digest("gold thread"),utcnow())).lastrowid
        found_report = db.execute("""INSERT INTO reports(user_id,report_type,title,category,description,item_date,location,image_path,secret_question,secret_answer_hash,created_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (found_user,"found","Blue leather wallet","wallets","Blue leather bifold wallet with a brass button found by the library entrance.",found_date,"North campus library entrance",str(found_photo),"What detail did the owner mention?","unused",utcnow())).lastrowid
        lost = dict(db.execute("SELECT * FROM reports WHERE id=?",(lost_report,)).fetchone())
        found = dict(db.execute("SELECT * FROM reports WHERE id=?",(found_report,)).fetchone())
        trace_id = str(uuid.uuid4())
        callback = lambda agent, task, status, duration, summary, error: record_agent_run(
            db, trace_id=trace_id, agent_name=agent, task=task, status=status,
            duration_ms=duration, result_summary=summary, error_type=error)
        analysis = analyze_pair(lost, found, event_callback=callback)
        db.execute("UPDATE agent_runs SET report_id=? WHERE trace_id=?", (found_report, trace_id))
        record_audit(db, actor_id=lost_user, event="report.created", subject_type="report", subject_id=lost_report)
        record_audit(db, actor_id=found_user, event="report.created", subject_type="report", subject_id=found_report)
        if analysis["score"] >= threshold:
            match_id = db.execute("INSERT INTO matches(lost_report_id,found_report_id,score,signals_json,models_json,details_json,created_at) VALUES(?,?,?,?,?,?,?)",
              (lost_report,found_report,analysis["score"],json.dumps(analysis["signals"]),json.dumps(analysis["models"]),json.dumps(analysis["details"]),utcnow())).lastrowid
            db.execute("UPDATE agent_runs SET match_id=? WHERE trace_id=?", (match_id, trace_id))
            record_audit(db, actor_id=found_user, event="match.created", subject_type="match", subject_id=match_id,
                         details={"score": analysis["score"]})
            notify_match(db,lost_user,match_id)
            notify_match(db,found_user,match_id)
            print(f"Two demo reports produced a real model match: {analysis['score']:.3f}")
        else:
            print(f"Reports seeded; computed model score {analysis['score']:.3f}, below configured threshold {threshold}.")
    print(f"Lost account:  {lost_email} / LostDemo!2026")
    print(f"Found account: {found_email} / FoundDemo!2026")
    print("The lost-account verification answer is: gold thread")
    print("These demo credentials are public examples; change them before any shared deployment.")


if __name__ == "__main__":
    main()
