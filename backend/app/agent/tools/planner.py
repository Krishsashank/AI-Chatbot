from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.db.models import Database, TaskItem, get_db, new_id, utc_now_iso
from app.memory.long_term import get_profile, log_study_activity


class AddTaskArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    subject: str = Field(default="General", max_length=80)
    task_type: str = Field(default="study", pattern="^(exam|assignment|study|reminder|dsa)$")
    due_date: str | None = Field(default=None, description="ISO date YYYY-MM-DD or YYYY-MM-DDTHH:MM")
    priority: str = Field(default="medium", pattern="^(low|medium|high)$")
    estimated_minutes: int = Field(default=60, ge=5, le=600)
    notes: str = Field(default="", max_length=500)


class GetDeadlinesArgs(BaseModel):
    include_done: bool = False
    subject: str | None = None


class CompleteTaskArgs(BaseModel):
    task_id: str = Field(..., min_length=3)


class BuildStudyPlanArgs(BaseModel):
    days: int = Field(default=5, ge=1, le=14)
    daily_study_hours: float = Field(default=3.0, ge=0.5, le=12.0)


def create_task(args: AddTaskArgs, db: Database | None = None) -> dict[str, Any]:
    database = db or get_db()
    task = TaskItem(
        id=new_id("tsk"),
        title=args.title.strip(),
        subject=args.subject.strip() or "General",
        task_type=args.task_type,
        due_date=args.due_date,
        priority=args.priority,
        estimated_minutes=args.estimated_minutes,
        status="pending",
        notes=args.notes.strip(),
        created_at=utc_now_iso(),
    )
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, subject, task_type, due_date, priority, estimated_minutes, status, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.id,
                task.title,
                task.subject,
                task.task_type,
                task.due_date,
                task.priority,
                task.estimated_minutes,
                task.status,
                task.notes,
                task.created_at,
            ),
        )
    return task.model_dump()


def list_tasks(
    include_done: bool = False,
    subject: str | None = None,
    db: Database | None = None,
) -> list[dict[str, Any]]:
    database = db or get_db()
    clauses: list[str] = []
    params: list[Any] = []
    if not include_done:
        clauses.append("status != 'done'")
    if subject:
        clauses.append("LOWER(subject) = LOWER(?)")
        params.append(subject)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with database.connect() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM tasks
            {where_sql}
            ORDER BY
                CASE WHEN due_date IS NULL OR due_date = '' THEN 1 ELSE 0 END ASC,
                due_date ASC,
                CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END ASC,
                created_at DESC
            """,
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def update_task_status(task_id: str, status: str, db: Database | None = None) -> dict[str, Any] | None:
    database = db or get_db()
    with database.connect() as conn:
        conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row and status == "done":
        item = dict(row)
        log_study_activity(
            topic=item["title"],
            subject=item["subject"],
            activity_type="task_completed",
            duration_minutes=item["estimated_minutes"],
            db=database,
        )
        return item
    return dict(row) if row else None


def build_study_plan(args: BuildStudyPlanArgs, db: Database | None = None) -> dict[str, Any]:
    database = db or get_db()
    profile = get_profile(db=database)
    pending = list_tasks(include_done=False, db=database)

    total_daily_mins = int(args.daily_study_hours * 60)
    queue: list[dict[str, Any]] = [dict(t) for t in pending]

    # Inject weak topics if queue is sparse
    for topic in profile.weak_topics:
        if len(queue) < args.days * 2:
            queue.append(
                {
                    "id": "weak",
                    "title": f"Revise weak topic: {topic}",
                    "subject": "Revision",
                    "task_type": "study",
                    "priority": "high",
                    "estimated_minutes": 45,
                    "due_date": None,
                }
            )

    if not queue:
        for subj in profile.subjects[:4]:
            queue.append(
                {
                    "id": "baseline",
                    "title": f"Core concept review & practice ({subj})",
                    "subject": subj,
                    "task_type": "study",
                    "priority": "medium",
                    "estimated_minutes": 60,
                    "due_date": None,
                }
            )

    days_plan: list[dict[str, Any]] = []
    idx = 0
    now = datetime.now(timezone.utc)
    for d in range(args.days):
        day_date = (now.replace(hour=0, minute=0, second=0, microsecond=0)).isoformat()[:10]
        # Simple day offset string
        from datetime import timedelta

        day_date = (now + timedelta(days=d)).strftime("%Y-%m-%d (%a)")
        weekday = (now + timedelta(days=d)).strftime("%a")
        timetable_slots = profile.timetable.get(weekday, [])
        remaining_mins = total_daily_mins
        blocks: list[dict[str, Any]] = []

        while remaining_mins >= 25 and queue:
            item = queue[idx % len(queue)]
            alloc = min(remaining_mins, max(30, int(item.get("estimated_minutes") or 60)))
            blocks.append(
                {
                    "title": item["title"],
                    "subject": item["subject"],
                    "priority": item["priority"],
                    "minutes": alloc,
                    "due_date": item.get("due_date"),
                }
            )
            remaining_mins -= alloc
            idx += 1
            if idx >= len(queue) * 2:
                break

        days_plan.append(
            {
                "day": day_date,
                "classes": timetable_slots,
                "study_blocks": blocks,
                "planned_minutes": total_daily_mins - remaining_mins,
            }
        )

    return {
        "student": profile.name,
        "branch": profile.branch,
        "semester": profile.semester,
        "daily_budget_minutes": total_daily_mins,
        "weak_topics": profile.weak_topics,
        "schedule": days_plan,
    }
