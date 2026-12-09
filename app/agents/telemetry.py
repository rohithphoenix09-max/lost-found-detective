"""Small, privacy-safe execution log helper shared by the agent workflow."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any


def record_agent_run(
    db: sqlite3.Connection,
    *,
    trace_id: str,
    agent_name: str,
    task: str,
    status: str,
    duration_ms: float,
    result_summary: str = "",
    error_type: str | None = None,
    report_id: int | None = None,
    match_id: int | None = None,
) -> None:
    """Persist an execution fact; never store descriptions, answers, or images."""
    db.execute(
        """INSERT INTO agent_runs(trace_id,report_id,match_id,agent_name,task,status,duration_ms,result_summary,error_type,created_at)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (trace_id, report_id, match_id, agent_name, task, status, max(0.0, float(duration_ms)),
         str(result_summary)[:240], error_type[:80] if error_type else None, datetime.now(timezone.utc).isoformat()),
    )


def record_audit(
    db: sqlite3.Connection,
    *,
    actor_id: int | None,
    event: str,
    subject_type: str,
    subject_id: int | None,
    details: dict[str, Any] | None = None,
) -> None:
    """Append a security/audit event containing only explicitly supplied safe metadata."""
    db.execute(
        "INSERT INTO audit_logs(actor_id,event,subject_type,subject_id,details_json,created_at) VALUES(?,?,?,?,?,?)",
        (actor_id, event, subject_type, subject_id, json.dumps(details or {}, separators=(",", ":")), datetime.now(timezone.utc).isoformat()),
    )
