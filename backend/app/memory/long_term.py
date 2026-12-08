import json
from typing import Any

from app.db.models import Database, UserProfile, get_db, new_id, utc_now_iso


def get_profile(profile_id: str = "default", db: Database | None = None) -> UserProfile:
    database = db or get_db()
    with database.connect() as conn:
        row = conn.execute(
            "SELECT * FROM user_profiles WHERE id = ?", (profile_id,)
        ).fetchone()
    if not row:
        return UserProfile(id=profile_id)
    data = dict(row)
    return UserProfile(
        id=data["id"],
        name=data["name"],
        branch=data["branch"],
        semester=data["semester"],
        subjects=json.loads(data["subjects_json"]),
        weak_topics=json.loads(data["weak_topics_json"]),
        preferred_language=data["preferred_language"],
        timetable=json.loads(data["timetable_json"]),
        updated_at=data["updated_at"],
    )


def update_profile(
    updates: dict[str, Any], profile_id: str = "default", db: Database | None = None
) -> UserProfile:
    database = db or get_db()
    current = get_profile(profile_id=profile_id, db=database)
    merged = current.model_copy(update={**updates, "updated_at": utc_now_iso()})
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO user_profiles (
                id, name, branch, semester, subjects_json,
                weak_topics_json, preferred_language, timetable_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                branch = excluded.branch,
                semester = excluded.semester,
                subjects_json = excluded.subjects_json,
                weak_topics_json = excluded.weak_topics_json,
                preferred_language = excluded.preferred_language,
                timetable_json = excluded.timetable_json,
                updated_at = excluded.updated_at
            """,
            (
                merged.id,
                merged.name,
                merged.branch,
                merged.semester,
                json.dumps(merged.subjects),
                json.dumps(merged.weak_topics),
                merged.preferred_language,
                json.dumps(merged.timetable),
                merged.updated_at,
            ),
        )
    return merged


def record_weak_topic(topic: str, db: Database | None = None) -> UserProfile:
    profile = get_profile(db=db)
    cleaned = topic.strip()
    if cleaned and cleaned not in profile.weak_topics:
        updated = [*profile.weak_topics, cleaned][-15:]
        return update_profile({"weak_topics": updated}, db=db)
    return profile


def log_study_activity(
    topic: str,
    subject: str,
    activity_type: str,
    duration_minutes: int = 15,
    db: Database | None = None,
) -> None:
    database = db or get_db()
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO study_analytics (id, topic, subject, activity_type, duration_minutes, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("ana"),
                topic[:120],
                subject[:80],
                activity_type,
                max(1, duration_minutes),
                utc_now_iso(),
            ),
        )


def log_quiz_attempt(
    subject: str,
    topic: str,
    total_questions: int,
    correct_answers: int,
    db: Database | None = None,
) -> dict[str, Any]:
    database = db or get_db()
    total = max(1, total_questions)
    correct = max(0, min(correct_answers, total))
    score_pct = round((correct / total) * 100.0, 1)
    attempt_id = new_id("quiz")
    now = utc_now_iso()
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO quiz_attempts (id, subject, topic, total_questions, correct_answers, score_pct, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (attempt_id, subject[:80], topic[:120], total, correct, score_pct, now),
        )
    if score_pct < 60.0:
        record_weak_topic(f"{subject}: {topic}", db=database)
    return {
        "id": attempt_id,
        "subject": subject,
        "topic": topic,
        "total_questions": total,
        "correct_answers": correct,
        "score_pct": score_pct,
        "created_at": now,
    }


def get_analytics_summary(db: Database | None = None) -> dict[str, Any]:
    database = db or get_db()
    with database.connect() as conn:
        quizzes = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quiz_attempts ORDER BY created_at DESC LIMIT 20"
            ).fetchall()
        ]
        activities = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM study_analytics ORDER BY created_at DESC LIMIT 30"
            ).fetchall()
        ]
        task_counts_rows = conn.execute(
            "SELECT status, COUNT(*) as cnt FROM tasks GROUP BY status"
        ).fetchall()
    task_counts = {r["status"]: r["cnt"] for r in task_counts_rows}
    avg_score = (
        round(sum(q["score_pct"] for q in quizzes) / len(quizzes), 1)
        if quizzes
        else None
    )
    total_study_minutes = sum(a["duration_minutes"] for a in activities)
    return {
        "quiz_attempts": quizzes,
        "recent_activities": activities,
        "average_quiz_score": avg_score,
        "total_study_minutes": total_study_minutes,
        "task_counts": task_counts,
    }


def build_profile_context(profile: UserProfile) -> str:
    subjects_str = ", ".join(profile.subjects) if profile.subjects else "Not specified"
    weak_str = ", ".join(profile.weak_topics) if profile.weak_topics else "None recorded"
    lang_map = {
        "en": "English",
        "hi": "Hindi",
        "te": "Telugu",
        "hinglish": "Hinglish (code-mixed Hindi + English)",
    }
    lang_label = lang_map.get(profile.preferred_language, profile.preferred_language)
    return (
        f"Student profile: Name={profile.name}, Branch={profile.branch}, "
        f"Semester={profile.semester}, Subjects=[{subjects_str}], "
        f"Weak topics=[{weak_str}], Preferred language={lang_label}."
    )
