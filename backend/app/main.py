import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from app.agent.loop import run_agent_stream
from app.agent.tools.calendar_email import (
    list_pending_actions,
    resolve_pending_action,
)
from app.agent.tools.planner import (
    AddTaskArgs,
    BuildStudyPlanArgs,
    build_study_plan,
    create_task,
    list_tasks,
    update_task_status,
)
from app.agent.tools.quiz import RecordQuizScoreArgs, save_quiz_score
from app.config import get_settings
from app.db.models import get_db, new_id
from app.memory.long_term import get_analytics_summary, get_profile, update_profile
from app.memory.short_term import (
    add_message,
    delete_conversation,
    ensure_conversation,
    get_messages,
    list_conversations,
    update_conversation_title,
)
from app.rag.ingest import delete_document, ingest_file, list_documents
from app.rag.retrieve import retrieve_chunks
from app.vision.describe import describe_image
from app.voice.stt import transcribe_audio, translate_text
from app.voice.tts import synthesize_speech


settings = get_settings()
db = get_db()

app = FastAPI(title=settings.app_name, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simple in-memory per-IP sliding-window rate limiter
_request_windows: dict[str, list[float]] = defaultdict(list)


def _check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "local"
    now = time.time()
    window = [t for t in _request_windows[client_ip] if now - t < 60.0]
    if len(window) >= settings.rate_limit_per_minute:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Wait a moment before sending another request.",
        )
    window.append(now)
    _request_windows[client_ip] = window


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(..., min_length=1, max_length=6000)
    mode: str = Field(default="chat")
    language: str | None = None
    vision_context: str | None = None
    attachment_names: list[str] = Field(default_factory=list)


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    branch: str | None = None
    semester: int | None = Field(default=None, ge=1, le=8)
    subjects: list[str] | None = None
    weak_topics: list[str] | None = None
    preferred_language: str | None = Field(default=None, pattern="^(en|hi|te|hinglish)$")
    timetable: dict[str, list[str]] | None = None


class TaskStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(pending|in_progress|done)$")


class ActionDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(confirm|cancel)$")
    payload_override: dict[str, Any] | None = None


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    language: str = Field(default="en")


class TranslateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    source_language_code: str = "en-IN"
    target_language_code: str = "te-IN"


@app.get("/", response_class=HTMLResponse)
def root_status() -> str:
    return (
        "<!doctype html><html><body style='background:#070709;color:#e7e7ec;"
        "font-family:system-ui,sans-serif;padding:32px;line-height:1.6'>"
        "<h2 style='margin:0 0 8px 0'>Study Workbench API</h2>"
        "<p style='color:#9494a3;margin:0 0 16px 0'>FastAPI backend is running on port 8000.</p>"
        "<p><a href='http://localhost:3000' style='color:#e7e7ec'>Open Frontend UI (http://localhost:3000)</a>"
        " | <a href='/docs' style='color:#9494a3'>API Docs (/docs)</a>"
        " | <a href='/api/health' style='color:#9494a3'>Health (/api/health)</a></p>"
        "</body></html>"
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/health")
def health() -> dict[str, Any]:
    live_settings = get_settings()
    return {
        "status": "ok",
        "providers": {
            "groq": bool(live_settings.groq_api_key),
            "openrouter": bool(live_settings.openrouter_api_key),
            "sarvam": bool(live_settings.sarvam_api_key),
            "tavily": bool(live_settings.tavily_api_key),
        },
    }


@app.get("/api/conversations")
def api_list_conversations() -> dict[str, Any]:
    return {"conversations": list_conversations(db=db)}


@app.post("/api/conversations")
def api_create_conversation(title: str = "New Session", mode: str = "chat") -> dict[str, Any]:
    conv = ensure_conversation(title=title, mode=mode, db=db)
    return {"conversation": conv}


@app.get("/api/conversations/{conversation_id}/messages")
def api_get_messages(conversation_id: str) -> dict[str, Any]:
    ensure_conversation(conversation_id=conversation_id, db=db)
    return {
        "messages": get_messages(conversation_id, db=db),
        "pending_actions": list_pending_actions(conversation_id=conversation_id, status="pending", db=db),
    }


@app.delete("/api/conversations/{conversation_id}")
def api_delete_conversation(conversation_id: str) -> dict[str, Any]:
    deleted = delete_conversation(conversation_id, db=db)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"deleted": True}


@app.post("/api/chat/stream")
async def api_chat_stream(req: ChatRequest, request: Request) -> StreamingResponse:
    _check_rate_limit(request)
    conv = ensure_conversation(
        conversation_id=req.conversation_id,
        title=req.message[:48],
        mode=req.mode,
        db=db,
    )
    conv_id = conv["id"]
    existing_msgs = get_messages(conv_id, limit=2, db=db)
    if not existing_msgs:
        update_conversation_title(conv_id, req.message[:48], db=db)

    attachments = [{"name": n} for n in req.attachment_names]
    add_message(
        conversation_id=conv_id,
        role="user",
        content=req.message,
        attachments=attachments,
        db=db,
    )

    async def event_generator():
        yield f"event: meta\ndata: {json.dumps({'conversation_id': conv_id})}\n\n"
        async for ev in run_agent_stream(
            conversation_id=conv_id,
            user_message=req.message,
            mode=req.mode,
            language=req.language,
            vision_context=req.vision_context,
            db=db,
        ):
            ev_name = ev["event"]
            ev_data = ev["data"]
            if ev_name == "done":
                add_message(
                    conversation_id=conv_id,
                    role="assistant",
                    content=ev_data.get("full_text", ""),
                    tool_calls=ev_data.get("tool_calls", []),
                    citations=ev_data.get("citations", []),
                    provider_used=f"{ev_data.get('provider', '')}/{ev_data.get('model', '')}",
                    db=db,
                )
            elif ev_name == "error":
                add_message(
                    conversation_id=conv_id,
                    role="assistant",
                    content=f"Error: {ev_data.get('message', 'Request failed.')}",
                    provider_used="error",
                    db=db,
                )
            yield f"event: {ev_name}\ndata: {json.dumps(ev_data, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/notes/upload")
async def api_upload_note(
    file: UploadFile = File(...),
    subject: str = Form("General"),
) -> dict[str, Any]:
    filename = file.filename or "notes.txt"
    ext = Path(filename).suffix.lower()
    allowed_exts = {
        ".pdf", ".pptx", ".ppt", ".docx", ".doc",
        ".txt", ".md", ".csv", ".json", ".py", ".c", ".cpp", ".java",
    }
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Upload PDF, PPTX/PPT, DOCX/DOC, TXT, MD, CSV, or code files.",
        )

    save_dir = Path(settings.upload_dir) / "notes"
    save_dir.mkdir(parents=True, exist_ok=True)
    target = save_dir / f"{new_id('up')}_{Path(filename).name}"
    content = await file.read()
    target.write_bytes(content)

    doc = ingest_file(target, original_filename=filename, subject=subject, db=db)
    return {"document": doc}


@app.get("/api/notes")
def api_list_notes() -> dict[str, Any]:
    return {"documents": list_documents(db=db)}


@app.delete("/api/notes/{document_id}")
def api_delete_note(document_id: str) -> dict[str, Any]:
    if not delete_document(document_id, db=db):
        raise HTTPException(status_code=404, detail="Document not found")
    return {"deleted": True}


@app.get("/api/notes/search")
def api_search_notes(q: str, top_k: int = 5, document_id: str | None = None) -> dict[str, Any]:
    chunks = retrieve_chunks(query=q, top_k=top_k, document_id=document_id, db=db)
    return {"chunks": chunks}


@app.post("/api/vision/describe")
async def api_vision_describe(
    image: UploadFile = File(...),
    prompt: str = Form(""),
) -> dict[str, Any]:
    content_type = image.content_type or "image/png"
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image.")
    raw = await image.read()
    result = await describe_image(raw, mime_type=content_type, user_prompt=prompt)
    return result


@app.post("/api/voice/stt")
async def api_voice_stt(
    audio: UploadFile = File(...),
    language: str = Form("auto"),
) -> dict[str, Any]:
    raw = await audio.read()
    return await transcribe_audio(
        audio_bytes=raw,
        filename=audio.filename or "recording.webm",
        content_type=audio.content_type or "audio/webm",
        language=language,
    )


@app.post("/api/voice/tts")
async def api_voice_tts(req: TTSRequest) -> dict[str, Any]:
    return await synthesize_speech(text=req.text, language=req.language)


@app.post("/api/voice/translate")
async def api_voice_translate(req: TranslateRequest) -> dict[str, Any]:
    return await translate_text(
        text=req.text,
        source_language_code=req.source_language_code,
        target_language_code=req.target_language_code,
    )


@app.get("/api/tasks")
def api_list_tasks(include_done: bool = True, subject: str | None = None) -> dict[str, Any]:
    return {"tasks": list_tasks(include_done=include_done, subject=subject, db=db)}


@app.post("/api/tasks")
def api_create_task(args: AddTaskArgs) -> dict[str, Any]:
    return {"task": create_task(args, db=db)}


@app.patch("/api/tasks/{task_id}")
def api_update_task(task_id: str, req: TaskStatusUpdate) -> dict[str, Any]:
    updated = update_task_status(task_id, req.status, db=db)
    if not updated:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task": updated}


@app.post("/api/planner/schedule")
def api_build_schedule(args: BuildStudyPlanArgs) -> dict[str, Any]:
    return build_study_plan(args, db=db)


@app.get("/api/actions")
def api_list_actions(conversation_id: str | None = None, status: str | None = "pending") -> dict[str, Any]:
    return {"actions": list_pending_actions(conversation_id=conversation_id, status=status, db=db)}


@app.post("/api/actions/{action_id}/resolve")
def api_resolve_action(action_id: str, req: ActionDecisionRequest) -> dict[str, Any]:
    result = resolve_pending_action(
        action_id=action_id,
        decision=req.decision,
        payload_override=req.payload_override,
        db=db,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Pending action not found")
    return result


@app.get("/api/actions/{action_id}/ics")
def api_download_ics(action_id: str) -> FileResponse:
    ics_path = Path(settings.upload_dir) / "calendar" / f"{action_id}.ics"
    if not ics_path.exists():
        raise HTTPException(status_code=404, detail="Calendar file not found")
    return FileResponse(
        path=str(ics_path),
        media_type="text/calendar",
        filename=f"{action_id}.ics",
    )


@app.get("/api/profile")
def api_get_profile() -> dict[str, Any]:
    return {"profile": get_profile(db=db).model_dump()}


@app.put("/api/profile")
def api_update_profile(req: ProfileUpdateRequest) -> dict[str, Any]:
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    profile = update_profile(updates, db=db)
    return {"profile": profile.model_dump()}


@app.get("/api/analytics")
def api_get_analytics() -> dict[str, Any]:
    return get_analytics_summary(db=db)


@app.post("/api/analytics/quiz")
def api_record_quiz(args: RecordQuizScoreArgs) -> dict[str, Any]:
    return {"attempt": save_quiz_score(args, db=db)}
