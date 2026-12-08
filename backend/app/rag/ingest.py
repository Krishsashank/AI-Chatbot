import hashlib
import json
import math
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import numpy as np
from pypdf import PdfReader
from pptx import Presentation

from app.db.models import Database, get_db, new_id, utc_now_iso


WORD_RE = re.compile(r"[a-zA-Z0-9_\u0900-\u097F\u0C00-\u0C7F]+")


def hash_embed(text: str, dim: int = 384) -> list[float]:
    """Deterministic lightweight local embedding using hashed word + char-3gram projections.
    Works completely offline with zero model download latency while supporting semantic similarity.
    """
    vec = np.zeros(dim, dtype=np.float32)
    tokens = WORD_RE.findall(text.lower())
    if not tokens:
        return vec.tolist()

    for tok in tokens:
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign

        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                th = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=8).hexdigest(), 16)
                tidx = th % dim
                tsign = 1.0 if ((th >> 8) & 1) == 0 else -1.0
                vec[tidx] += 0.35 * tsign

    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return vec.tolist()


def chunk_text(text: str, target_words: int = 420, overlap_words: int = 60) -> list[str]:
    """Splits text into ~500-750 token chunks (roughly 420 words with overlap)."""
    words = text.split()
    if not words:
        return []
    if len(words) <= target_words:
        return [" ".join(words)]
    chunks: list[str] = []
    step = max(50, target_words - overlap_words)
    for start in range(0, len(words), step):
        slice_words = words[start : start + target_words]
        if slice_words:
            chunks.append(" ".join(slice_words))
        if start + target_words >= len(words):
            break
    return chunks


def extract_pages(file_path: Path) -> tuple[str, list[tuple[int, str]]]:
    ext = file_path.suffix.lower()
    pages: list[tuple[int, str]] = []
    if ext == ".pdf":
        reader = PdfReader(str(file_path))
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                pages.append((idx, txt))
        return "pdf", pages

    if ext in (".pptx", ".ppt"):
        try:
            prs = Presentation(str(file_path))
            for idx, slide in enumerate(prs.slides, start=1):
                parts: list[str] = []
                for shape in slide.shapes:
                    if hasattr(shape, "text") and shape.text.strip():
                        parts.append(shape.text.strip())
                if parts:
                    pages.append((idx, "\n".join(parts)))
            return "pptx", pages
        except Exception:
            pass

    if ext == ".docx":
        try:
            with zipfile.ZipFile(str(file_path)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            paragraphs: list[str] = []
            for p_elem in root.iter():
                if p_elem.tag.endswith("}p"):
                    runs = [
                        t.text
                        for t in p_elem.iter()
                        if t.tag.endswith("}t") and t.text
                    ]
                    line = "".join(runs).strip()
                    if line:
                        paragraphs.append(line)
            raw_docx = "\n".join(paragraphs).strip()
            if raw_docx:
                words = raw_docx.split()
                page_size = 600
                for p_idx, start in enumerate(range(0, len(words), page_size), start=1):
                    pages.append((p_idx, " ".join(words[start : start + page_size])))
                return "docx", pages
        except Exception:
            pass

    raw = file_path.read_text(encoding="utf-8", errors="ignore")
    if ext in (".doc", ".ppt"):
        # Extract readable ASCII/Unicode text runs if legacy binary Office file
        raw = " ".join(re.findall(r"[A-Za-z0-9\u0900-\u097F\u0C00-\u0C7F.,;:!?()\-/'\" ]{4,}", raw))
    raw = raw.strip()
    if raw:
        # Split long text/markdown files into logical ~600-word sections as pseudo-pages
        words = raw.split()
        page_size = 600
        for p_idx, start in enumerate(range(0, len(words), page_size), start=1):
            pages.append((p_idx, " ".join(words[start : start + page_size])))
    return ext.lstrip(".") or "txt", pages


def ingest_file(
    file_path: Path,
    original_filename: str,
    subject: str = "General",
    db: Database | None = None,
) -> dict[str, Any]:
    database = db or get_db()
    file_type, pages = extract_pages(file_path)
    doc_id = new_id("doc")
    now = utc_now_iso()

    chunk_rows: list[tuple[str, str, int, int, str, int, str]] = []
    chunk_counter = 0
    for page_num, page_text in pages:
        for chunk in chunk_text(page_text):
            token_est = math.ceil(len(chunk.split()) * 1.33)
            vec = hash_embed(chunk)
            chunk_rows.append(
                (
                    new_id("chk"),
                    doc_id,
                    page_num,
                    chunk_counter,
                    chunk,
                    token_est,
                    json.dumps(vec),
                )
            )
            chunk_counter += 1

    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO documents (id, filename, file_type, page_count, chunk_count, subject, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (doc_id, original_filename, file_type, len(pages), len(chunk_rows), subject, now),
        )
        if chunk_rows:
            conn.executemany(
                """
                INSERT INTO document_chunks (id, document_id, page_number, chunk_index, content, token_count, vector_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                chunk_rows,
            )

    warning = None
    if len(chunk_rows) == 0:
        warning = (
            "No extractable text found in this file (it may be a scanned/image-only PDF). "
            "Attach page screenshots as images for Vision extraction or upload a searchable PDF/DOCX/TXT."
        )

    return {
        "id": doc_id,
        "filename": original_filename,
        "file_type": file_type,
        "page_count": len(pages),
        "chunk_count": len(chunk_rows),
        "subject": subject,
        "warning": warning,
        "created_at": now,
    }


def list_documents(db: Database | None = None) -> list[dict[str, Any]]:
    database = db or get_db()
    with database.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM documents ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_document(document_id: str, db: Database | None = None) -> bool:
    database = db or get_db()
    with database.connect() as conn:
        cur = conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        return cur.rowcount > 0
