from typing import Any

from pydantic import BaseModel, Field

from app.db.models import Database, get_db
from app.rag.ingest import list_documents
from app.rag.retrieve import get_document_chunks_by_range, retrieve_chunks


class RagSearchArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=300)
    top_k: int = Field(default=5, ge=1, le=10)
    document_id: str | None = None


class SummarizeUnitArgs(BaseModel):
    document_id: str | None = None
    start_page: int = Field(default=1, ge=1)
    end_page: int = Field(default=10, ge=1)


def run_list_notes(db: Database | None = None) -> dict[str, Any]:
    database = db or get_db()
    docs = list_documents(db=database)
    return {"count": len(docs), "documents": docs}


def run_rag_search(args: RagSearchArgs, db: Database | None = None) -> dict[str, Any]:
    database = db or get_db()
    docs = list_documents(db=database)
    if not docs:
        return {
            "found": False,
            "message": "not found in your notes (no documents uploaded yet).",
            "chunks": [],
        }
    chunks = retrieve_chunks(
        query=args.query,
        top_k=args.top_k,
        document_id=args.document_id,
        db=database,
    )
    if not chunks:
        # If query is generic overview/summary, return opening chunks of the newest document
        lower_q = args.query.lower()
        if any(w in lower_q for w in ("summary", "summarize", "overview", "explain", "read", "about", "contents", "notes")):
            opening = get_document_chunks_by_range(
                document_id=args.document_id or docs[0]["id"],
                start_page=1,
                end_page=5,
                limit=args.top_k,
                db=database,
            )
            if opening:
                formatted = [
                    {
                        "chunk_id": ch["id"],
                        "document_id": ch["document_id"],
                        "filename": ch["filename"],
                        "subject": ch["subject"],
                        "page_number": ch["page_number"],
                        "chunk_index": ch["chunk_index"],
                        "score": 0.3,
                        "content": ch["content"],
                        "excerpt": ch["content"][:240].strip(),
                    }
                    for ch in opening
                ]
                return {"found": True, "chunks": formatted}
        return {
            "found": False,
            "message": "not found in your notes",
            "chunks": [],
        }
    return {
        "found": True,
        "chunks": chunks,
    }


def run_summarize_unit(args: SummarizeUnitArgs, db: Database | None = None) -> dict[str, Any]:
    database = db or get_db()
    docs = list_documents(db=database)
    if not docs:
        return {
            "found": False,
            "message": "No notes uploaded yet.",
            "chunks": [],
        }
    target_doc = args.document_id or docs[0]["id"]
    chunks = get_document_chunks_by_range(
        document_id=target_doc,
        start_page=args.start_page,
        end_page=args.end_page,
        db=database,
    )
    if not chunks:
        return {
            "found": False,
            "message": "No content found in the specified page range.",
            "chunks": [],
        }
    return {
        "found": True,
        "document_id": target_doc,
        "filename": chunks[0]["filename"],
        "chunks": chunks,
    }
