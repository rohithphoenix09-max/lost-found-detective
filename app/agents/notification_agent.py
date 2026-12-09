"""Notification Agent: write in-app notifications without exposing contact details."""
from datetime import datetime, timezone
from time import perf_counter
import uuid
from .telemetry import record_agent_run


def notify_match(db, user_id: int, match_id: int) -> None:
    started = perf_counter()
    message = "A possible item match is ready for private review."
    cursor = db.execute("""INSERT INTO notifications(user_id,match_id,message,created_at)
       SELECT ?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM notifications WHERE user_id=? AND match_id=? AND message=?)""",
       (user_id, match_id, message, datetime.now(timezone.utc).isoformat(), user_id, match_id, message))
    record_agent_run(db, trace_id=str(uuid.uuid4()), match_id=match_id, agent_name="Notification Agent",
                     task="Create a private in-app potential-match notification", status="completed",
                     duration_ms=(perf_counter()-started)*1000,
                     result_summary="Notification created" if cursor.rowcount else "Duplicate notification suppressed")


def notify_recovery(db, user_id: int, match_id: int, message: str) -> None:
    started = perf_counter()
    cursor = db.execute("""INSERT INTO notifications(user_id,match_id,message,created_at)
       SELECT ?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM notifications WHERE user_id=? AND match_id=? AND message=?)""",
       (user_id, match_id, message, datetime.now(timezone.utc).isoformat(), user_id, match_id, message))
    record_agent_run(db, trace_id=str(uuid.uuid4()), match_id=match_id, agent_name="Notification Agent",
                     task="Deliver a private recovery workflow notification", status="completed",
                     duration_ms=(perf_counter()-started)*1000,
                     result_summary="Notification created" if cursor.rowcount else "Duplicate notification suppressed")


def status() -> str:
    return "ready"
