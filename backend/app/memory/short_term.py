import json
from typing import Any

from app.db.models import Database, get_db, new_id, utc_now_iso


def ensure_conversation(
    conversation_id: str | None = None,
    title: str = "New Session",
    mode: str = "chat",
    db: Database | None = None,
) -> dict[str, Any]:
    database = db or get_db()
    cid = conversation_id or new_id("conv")
    now = utc_now_iso()
    with database.connect() as conn:
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?", (cid,)
        ).fetchone()
        if row:
            return dict(row)
        conn.execute(
            """
            INSERT INTO conversations (id, title, mode, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cid, title[:120], mode, now, now),
        )
        return {
            "id": cid,
            "title": title[:120],
            "mode": mode,
            "created_at": now,
            "updated_at": now,
        }


def list_conversations(limit: int = 40, db: Database | None = None) -> list[dict[str, Any]]:
    database = db or get_db()
    with database.connect() as conn:
        rows = conn.execute(
            """
            SELECT c.*, COUNT(m.id) AS message_count
            FROM conversations c
            LEFT JOIN messages m ON m.conversation_id = c.id
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def update_conversation_title(
    conversation_id: str, title: str, db: Database | None = None
) -> None:
    database = db or get_db()
    with database.connect() as conn:
        conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (title[:120], utc_now_iso(), conversation_id),
        )


def delete_conversation(conversation_id: str, db: Database | None = None) -> bool:
    database = db or get_db()
    with database.connect() as conn:
        cur = conn.execute(
            "DELETE FROM conversations WHERE id = ?", (conversation_id,)
        )
        return cur.rowcount > 0


def add_message(
    conversation_id: str,
    role: str,
    content: str,
    tool_calls: list[dict[str, Any]] | None = None,
    citations: list[dict[str, Any]] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    provider_used: str | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    database = db or get_db()
    ensure_conversation(conversation_id=conversation_id, db=database)
    msg_id = new_id("msg")
    now = utc_now_iso()
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, role, content,
                tool_calls_json, citations_json, attachments_json,
                provider_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                conversation_id,
                role,
                content,
                json.dumps(tool_calls) if tool_calls else None,
                json.dumps(citations) if citations else None,
                json.dumps(attachments) if attachments else None,
                provider_used,
                now,
            ),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
    return {
        "id": msg_id,
        "conversation_id": conversation_id,
        "role": role,
        "content": content,
        "tool_calls": tool_calls or [],
        "citations": citations or [],
        "attachments": attachments or [],
        "provider_used": provider_used,
        "created_at": now,
    }


def get_messages(
    conversation_id: str, limit: int = 30, db: Database | None = None
) -> list[dict[str, Any]]:
    database = db or get_db()
    with database.connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            ) sub
            ORDER BY created_at ASC
            """,
            (conversation_id, limit),
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        result.append(
            {
                "id": item["id"],
                "conversation_id": item["conversation_id"],
                "role": item["role"],
                "content": item["content"],
                "tool_calls": json.loads(item["tool_calls_json"])
                if item.get("tool_calls_json")
                else [],
                "citations": json.loads(item["citations_json"])
                if item.get("citations_json")
                else [],
                "attachments": json.loads(item["attachments_json"])
                if item.get("attachments_json")
                else [],
                "provider_used": item.get("provider_used"),
                "created_at": item["created_at"],
            }
        )
    return result


def format_history_for_llm(
    conversation_id: str, max_turns: int = 12, db: Database | None = None
) -> list[dict[str, str]]:
    msgs = get_messages(conversation_id, limit=max_turns * 2, db=db)
    formatted: list[dict[str, str]] = []
    for m in msgs:
        if m["role"] in ("user", "assistant") and m["content"].strip():
            formatted.append({"role": m["role"], "content": m["content"]})
    return formatted
