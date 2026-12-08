import json
import re
from typing import Any

import numpy as np

from app.db.models import Database, get_db
from app.rag.ingest import WORD_RE, hash_embed


STOPWORDS = {
    "the", "is", "at", "which", "on", "a", "an", "and", "or", "in", "to", "of",
    "for", "with", "as", "by", "from", "that", "this", "it", "be", "are", "was",
    "what", "how", "why", "when", "where", "who", "explain", "tell", "me", "notes",
}


def _lexical_overlap(query_tokens: set[str], chunk_text: str) -> float:
    if not query_tokens:
        return 0.0
    chunk_tokens = set(WORD_RE.findall(chunk_text.lower()))
    if not chunk_tokens:
        return 0.0
    overlap = len(query_tokens & chunk_tokens)
    return overlap / max(1, len(query_tokens))


def retrieve_chunks(
    query: str,
    top_k: int = 5,
    document_id: str | None = None,
    min_score: float = 0.14,
    db: Database | None = None,
) -> list[dict[str, Any]]:
    """Hybrid dense-hash + lexical retrieval with page-level citation metadata."""
    database = db or get_db()
    q_vec = np.array(hash_embed(query), dtype=np.float32)
    q_tokens = {t for t in WORD_RE.findall(query.lower()) if t not in STOPWORDS and len(t) > 1}
    if not q_tokens:
        q_tokens = set(WORD_RE.findall(query.lower()))

    sql = """
        SELECT c.id, c.document_id, c.page_number, c.chunk_index, c.content, c.vector_json, d.filename, d.subject
        FROM document_chunks c
        JOIN documents d ON d.id = c.document_id
    """
    params: list[Any] = []
    if document_id:
        sql += " WHERE c.document_id = ?"
        params.append(document_id)

    with database.connect() as conn:
        rows = conn.execute(sql, params).fetchall()

    if not rows:
        return []

    scored: list[dict[str, Any]] = []
    for row in rows:
        c_vec = np.array(json.loads(row["vector_json"]), dtype=np.float32)
        cosine = float(np.dot(q_vec, c_vec))
        lexical = _lexical_overlap(q_tokens, row["content"])
        score = 0.55 * cosine + 0.45 * lexical
        if score >= min_score or lexical >= 0.25:
            scored.append(
                {
                    "chunk_id": row["id"],
                    "document_id": row["document_id"],
                    "filename": row["filename"],
                    "subject": row["subject"],
                    "page_number": row["page_number"],
                    "chunk_index": row["chunk_index"],
                    "score": round(score, 4),
                    "content": row["content"],
                    "excerpt": row["content"][:240].strip(),
                }
            )

    scored.sort(key=lambda item: item["score"], reverse=True)
    results = scored[:top_k]

    # When querying a specific document with broad intent (e.g. "what is this", "summarize"),
    # fall back to the opening chunks so the model can still read the document.
    if not results and document_id:
        for row in rows[:top_k]:
            results.append(
                {
                    "chunk_id": row["id"],
                    "document_id": row["document_id"],
                    "filename": row["filename"],
                    "subject": row["subject"],
                    "page_number": row["page_number"],
                    "chunk_index": row["chunk_index"],
                    "score": 0.25,
                    "content": row["content"],
                    "excerpt": row["content"][:240].strip(),
                }
            )
    return results


def get_document_chunks_by_range(
    document_id: str,
    start_page: int = 1,
    end_page: int = 9999,
    limit: int = 12,
    db: Database | None = None,
) -> list[dict[str, Any]]:
    database = db or get_db()
    with database.connect() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.document_id, c.page_number, c.chunk_index, c.content, d.filename, d.subject
            FROM document_chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE c.document_id = ? AND c.page_number BETWEEN ? AND ?
            ORDER BY c.page_number ASC, c.chunk_index ASC
            LIMIT ?
            """,
            (document_id, start_page, end_page, limit),
        ).fetchall()
    return [dict(r) for r in rows]
