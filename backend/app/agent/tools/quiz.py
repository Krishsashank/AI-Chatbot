from typing import Any

from pydantic import BaseModel, Field

from app.db.models import Database, get_db
from app.memory.long_term import log_quiz_attempt, log_study_activity
from app.rag.retrieve import retrieve_chunks


class GenerateQuizArgs(BaseModel):
    topic: str = Field(..., min_length=2, max_length=200)
    subject: str = Field(default="General", max_length=80)
    mode: str = Field(default="mcq", pattern="^(mcq|flashcards|exam_answer)$")
    count: int = Field(default=5, ge=1, le=10)
    document_id: str | None = None


class RecordQuizScoreArgs(BaseModel):
    subject: str = Field(..., min_length=1, max_length=80)
    topic: str = Field(..., min_length=1, max_length=120)
    total_questions: int = Field(..., ge=1, le=100)
    correct_answers: int = Field(..., ge=0, le=100)


def prepare_study_material(args: GenerateQuizArgs, db: Database | None = None) -> dict[str, Any]:
    """Retrieves relevant uploaded note chunks so generated MCQs, flashcards,
    or exam-style answers stay grounded in syllabus materials when available.
    """
    database = db or get_db()
    chunks = retrieve_chunks(
        query=args.topic,
        top_k=5,
        document_id=args.document_id,
        min_score=0.10,
        db=database,
    )
    log_study_activity(
        topic=args.topic,
        subject=args.subject,
        activity_type=f"generated_{args.mode}",
        duration_minutes=15,
        db=database,
    )
    return {
        "topic": args.topic,
        "subject": args.subject,
        "mode": args.mode,
        "count": args.count,
        "grounded_chunks": chunks,
        "instruction": (
            "Generate the requested material strictly grounded in grounded_chunks if present. "
            "For 'mcq', return crisp numbered questions with 4 options (A-D) and an Answer Key with 1-line explanations. "
            "For 'flashcards', return Q -> A pairs. "
            "For 'exam_answer', return a structured B.Tech 10-mark exam answer with Definition, Architecture/Steps, Example, and Complexity/Trade-offs."
        ),
    }


def save_quiz_score(args: RecordQuizScoreArgs, db: Database | None = None) -> dict[str, Any]:
    return log_quiz_attempt(
        subject=args.subject,
        topic=args.topic,
        total_questions=args.total_questions,
        correct_answers=args.correct_answers,
        db=db,
    )
