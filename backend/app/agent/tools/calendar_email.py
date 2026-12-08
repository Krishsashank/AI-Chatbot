import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, Field

from app.agent.tools.planner import AddTaskArgs, create_task
from app.config import get_settings
from app.db.models import Database, get_db, new_id, utc_now_iso


class ProposeCalendarEventArgs(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    start_iso: str = Field(..., description="YYYY-MM-DD or YYYY-MM-DDTHH:MM")
    duration_minutes: int = Field(default=60, ge=15, le=480)
    subject: str = Field(default="General", max_length=80)
    description: str = Field(default="", max_length=500)


class ProposeEmailDraftArgs(BaseModel):
    to_email: str = Field(..., min_length=3, max_length=160)
    subject: str = Field(..., min_length=2, max_length=200)
    body: str = Field(..., min_length=5, max_length=3000)


class ProposeDeleteTaskArgs(BaseModel):
    task_id: str = Field(..., min_length=3)
    reason: str = Field(default="Requested by user", max_length=200)


def create_pending_action(
    conversation_id: str,
    action_type: str,
    payload: dict[str, Any],
    summary: str,
    db: Database | None = None,
) -> dict[str, Any]:
    database = db or get_db()
    action_id = new_id("act")
    now = utc_now_iso()
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO pending_actions (id, conversation_id, action_type, payload_json, summary, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (action_id, conversation_id, action_type, json.dumps(payload), summary, now),
        )
    return {
        "id": action_id,
        "conversation_id": conversation_id,
        "action_type": action_type,
        "payload": payload,
        "summary": summary,
        "status": "pending",
        "created_at": now,
    }


def list_pending_actions(
    conversation_id: str | None = None,
    status: str | None = "pending",
    db: Database | None = None,
) -> list[dict[str, Any]]:
    database = db or get_db()
    clauses: list[str] = []
    params: list[Any] = []
    if conversation_id:
        clauses.append("conversation_id = ?")
        params.append(conversation_id)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with database.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM pending_actions {where_sql} ORDER BY created_at DESC",
            params,
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        out.append(
            {
                "id": item["id"],
                "conversation_id": item["conversation_id"],
                "action_type": item["action_type"],
                "payload": json.loads(item["payload_json"]),
                "summary": item["summary"],
                "status": item["status"],
                "result": json.loads(item["result_json"]) if item.get("result_json") else None,
                "created_at": item["created_at"],
            }
        )
    return out


def _build_ics(title: str, start_iso: str, duration_minutes: int, description: str) -> str:
    clean_date = start_iso.replace("-", "").replace(":", "")
    if "T" not in clean_date:
        dt_start = f"{clean_date[:8]}T090000"
    else:
        dt_start = clean_date[:15]
    uid = new_id("evt")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Academic Workbench Assistant//EN\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}@workbench.local\r\n"
        f"DTSTAMP:{stamp}\r\n"
        f"DTSTART:{dt_start}\r\n"
        f"DURATION:PT{duration_minutes}M\r\n"
        f"SUMMARY:{title}\r\n"
        f"DESCRIPTION:{description}\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


def resolve_pending_action(
    action_id: str,
    decision: str,
    payload_override: dict[str, Any] | None = None,
    db: Database | None = None,
) -> dict[str, Any] | None:
    database = db or get_db()
    with database.connect() as conn:
        row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?", (action_id,)
        ).fetchone()
    if not row:
        return None
    action = dict(row)
    payload = json.loads(action["payload_json"])
    if payload_override:
        payload = {**payload, **payload_override}
        with database.connect() as conn:
            conn.execute(
                "UPDATE pending_actions SET payload_json = ? WHERE id = ?",
                (json.dumps(payload), action_id),
            )

    if decision == "cancel":
        with database.connect() as conn:
            conn.execute(
                "UPDATE pending_actions SET status = 'cancelled' WHERE id = ?",
                (action_id,),
            )
        return {"id": action_id, "status": "cancelled", "action_type": action["action_type"]}

    result: dict[str, Any] = {}
    atype = action["action_type"]

    if atype == "add_calendar_event":
        settings = get_settings()
        ics_dir = Path(settings.upload_dir) / "calendar"
        ics_dir.mkdir(parents=True, exist_ok=True)
        ics_path = ics_dir / f"{action_id}.ics"
        ics_content = _build_ics(
            payload["title"],
            payload["start_iso"],
            int(payload.get("duration_minutes", 60)),
            payload.get("description", ""),
        )
        ics_path.write_text(ics_content, encoding="utf-8")
        task = create_task(
            AddTaskArgs(
                title=payload["title"],
                subject=payload.get("subject", "General"),
                task_type="exam",
                due_date=payload["start_iso"],
                priority="high",
                estimated_minutes=int(payload.get("duration_minutes", 60)),
                notes=payload.get("description", ""),
            ),
            db=database,
        )
        gcal_url = (
            "https://calendar.google.com/calendar/render?action=TEMPLATE"
            f"&text={quote(payload['title'])}"
            f"&details={quote(payload.get('description', ''))}"
        )
        result = {
            "task_created": task,
            "ics_download_url": f"/api/actions/{action_id}/ics",
            "google_calendar_url": gcal_url,
        }
    elif atype == "send_email":
        mailto_url = (
            f"mailto:{quote(payload['to_email'])}"
            f"?subject={quote(payload['subject'])}"
            f"&body={quote(payload['body'])}"
        )
        result = {
            "status": "approved_for_send",
            "to_email": payload["to_email"],
            "subject": payload["subject"],
            "mailto_url": mailto_url,
        }
    elif atype == "delete_task":
        with database.connect() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (payload["task_id"],))
        result = {"deleted_task_id": payload["task_id"]}

    with database.connect() as conn:
        conn.execute(
            "UPDATE pending_actions SET status = 'executed', result_json = ? WHERE id = ?",
            (json.dumps(result), action_id),
        )

    return {
        "id": action_id,
        "status": "executed",
        "action_type": atype,
        "result": result,
    }
