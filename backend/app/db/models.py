import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from pydantic import BaseModel, Field

from app.config import get_settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}_{raw}" if prefix else raw


class UserProfile(BaseModel):
    id: str = "default"
    name: str = "Student"
    branch: str = "Computer Science and Engineering"
    semester: int = 5
    subjects: list[str] = Field(
        default_factory=lambda: [
            "Data Structures and Algorithms",
            "Operating Systems",
            "Database Management Systems",
            "Computer Networks",
        ]
    )
    weak_topics: list[str] = Field(default_factory=list)
    preferred_language: str = "en"  # en, hi, te, hinglish
    timetable: dict[str, list[str]] = Field(default_factory=dict)
    updated_at: str = Field(default_factory=utc_now_iso)


class TaskItem(BaseModel):
    id: str = Field(default_factory=lambda: new_id("tsk"))
    title: str
    subject: str = "General"
    task_type: str = "study"  # exam | assignment | study | reminder | dsa
    due_date: str | None = None
    priority: str = "medium"  # low | medium | high
    estimated_minutes: int = 60
    status: str = "pending"  # pending | in_progress | done
    notes: str = ""
    created_at: str = Field(default_factory=utc_now_iso)


class Citation(BaseModel):
    document_id: str
    filename: str
    page_number: int
    score: float
    excerpt: str


class PendingAction(BaseModel):
    id: str = Field(default_factory=lambda: new_id("act"))
    conversation_id: str
    action_type: str  # send_email | add_calendar_event | delete_task
    payload: dict[str, Any]
    summary: str
    status: str = "pending"  # pending | confirmed | cancelled | executed
    result: dict[str, Any] | None = None
    created_at: str = Field(default_factory=utc_now_iso)


class Database:
    def __init__(self, db_path: str | None = None) -> None:
        settings = get_settings()
        self.db_path = db_path or settings.database_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS user_profiles (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    branch TEXT NOT NULL,
                    semester INTEGER NOT NULL,
                    subjects_json TEXT NOT NULL,
                    weak_topics_json TEXT NOT NULL,
                    preferred_language TEXT NOT NULL,
                    timetable_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'chat',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tool_calls_json TEXT,
                    citations_json TEXT,
                    attachments_json TEXT,
                    provider_used TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    due_date TEXT,
                    priority TEXT NOT NULL,
                    estimated_minutes INTEGER NOT NULL DEFAULT 60,
                    status TEXT NOT NULL DEFAULT 'pending',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    page_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    subject TEXT NOT NULL DEFAULT 'General',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_chunks (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    token_count INTEGER NOT NULL,
                    vector_json TEXT NOT NULL,
                    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS pending_actions (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    result_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quiz_attempts (
                    id TEXT PRIMARY KEY,
                    subject TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    total_questions INTEGER NOT NULL,
                    correct_answers INTEGER NOT NULL,
                    score_pct REAL NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS study_analytics (
                    id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    activity_type TEXT NOT NULL,
                    duration_minutes INTEGER NOT NULL DEFAULT 15,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS response_cache (
                    cache_key TEXT PRIMARY KEY,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Ensure default user profile exists
            existing = conn.execute(
                "SELECT id FROM user_profiles WHERE id = 'default'"
            ).fetchone()
            if not existing:
                default_profile = UserProfile()
                conn.execute(
                    """
                    INSERT INTO user_profiles (
                        id, name, branch, semester, subjects_json,
                        weak_topics_json, preferred_language, timetable_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        default_profile.id,
                        default_profile.name,
                        default_profile.branch,
                        default_profile.semester,
                        json.dumps(default_profile.subjects),
                        json.dumps(default_profile.weak_topics),
                        default_profile.preferred_language,
                        json.dumps(default_profile.timetable),
                        default_profile.updated_at,
                    ),
                )


_db_instance: Database | None = None


def get_db() -> Database:
    global _db_instance
    if _db_instance is None:
        _db_instance = Database()
    return _db_instance
