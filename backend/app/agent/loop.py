import json
from typing import Any, AsyncIterator

from pydantic import BaseModel, Field, ValidationError

from app.agent.tools.calendar_email import (
    ProposeCalendarEventArgs,
    ProposeDeleteTaskArgs,
    ProposeEmailDraftArgs,
    create_pending_action,
)
from app.agent.tools.code_helper import (
    DailyDSAArgs,
    RunPythonArgs,
    get_daily_dsa,
    run_python_snippet,
)
from app.agent.tools.planner import (
    AddTaskArgs,
    BuildStudyPlanArgs,
    CompleteTaskArgs,
    GetDeadlinesArgs,
    build_study_plan,
    create_task,
    list_tasks,
    update_task_status,
)
from app.agent.tools.quiz import (
    GenerateQuizArgs,
    RecordQuizScoreArgs,
    prepare_study_material,
    save_quiz_score,
)
from app.agent.tools.rag import (
    RagSearchArgs,
    SummarizeUnitArgs,
    run_list_notes,
    run_rag_search,
    run_summarize_unit,
)
from app.agent.tools.search import WebSearchArgs, run_web_search
from app.db.models import Database, get_db
from app.llm.router import LLMRouter, LLMRouterError
from app.memory.long_term import build_profile_context, get_profile, update_profile
from app.memory.short_term import format_history_for_llm


class UpdateProfileArgs(BaseModel):
    preferred_language: str | None = Field(default=None, pattern="^(en|hi|te|hinglish)$")
    weak_topic_add: str | None = Field(default=None, max_length=120)
    semester: int | None = Field(default=None, ge=1, le=8)
    branch: str | None = Field(default=None, max_length=100)


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "add_task",
            "description": "Add a study task, assignment, exam, DSA target, or reminder to the student's planner.",
            "parameters": AddTaskArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_deadlines",
            "description": "Get upcoming exams, assignments, and pending study tasks.",
            "parameters": GetDeadlinesArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Mark a task as done by task_id.",
            "parameters": CompleteTaskArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "build_study_plan",
            "description": "Build a multi-day study schedule from the student's timetable, deadlines, and weak topics.",
            "parameters": BuildStudyPlanArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_uploaded_notes",
            "description": "List all PDF, PPTX, DOCX, and text study notes currently uploaded by the student.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "rag_search",
            "description": "Search uploaded PDF/PPTX/DOCX/text study notes and return relevant chunks with page numbers.",
            "parameters": RagSearchArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "summarize_unit",
            "description": "Fetch sequential pages from an uploaded note/syllabus document to summarize a unit.",
            "parameters": SummarizeUnitArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_quiz",
            "description": "Prepare grounded MCQs, flashcards, or a B.Tech exam-style answer from uploaded notes and topic.",
            "parameters": GenerateQuizArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_quiz_score",
            "description": "Record a student's quiz score for study analytics and weak-topic tracking.",
            "parameters": RecordQuizScoreArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web for research papers, technical documentation, or academic concepts.",
            "parameters": WebSearchArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_calendar_event",
            "description": "Stage a calendar event / exam deadline for explicit user confirmation before adding.",
            "parameters": ProposeCalendarEventArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_email_draft",
            "description": "Draft an email to a professor or coordinator and wait for explicit user confirmation before sending.",
            "parameters": ProposeEmailDraftArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_delete_task",
            "description": "Stage deletion of a task for explicit user confirmation.",
            "parameters": ProposeDeleteTaskArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python_snippet",
            "description": "Run a small pure-Python snippet to verify code or test an algorithm.",
            "parameters": RunPythonArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_daily_dsa",
            "description": "Fetch a placement-prep DSA problem with progressive hints.",
            "parameters": DailyDSAArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_student_profile",
            "description": "Update preferred language (en/hi/te/hinglish), semester, branch, or record a weak topic.",
            "parameters": UpdateProfileArgs.model_json_schema(),
        },
    },
]


MODE_INSTRUCTIONS = {
    "chat": "General academic tutor mode. Answer questions clearly using your knowledge, or call tools (planner, rag_search, web_search, code runner) whenever notes, deadlines, or attached files are referenced.",
    "notes": "Strict Notes & RAG Q&A mode. Always call list_uploaded_notes / rag_search / summarize_unit first. Answer strictly from retrieved chunks with [filename, p.X] citations; if the retrieved chunks do not contain the answer, reply 'not found in your notes'.",
    "planner": "Study planner mode. Use get_deadlines, add_task, and build_study_plan to produce realistic time-blocked schedules.",
    "code": "Code & DSA helper mode. Explain bugs clearly, test small snippets with run_python_snippet when helpful, and give progressive DSA hints instead of dumping full solutions immediately unless asked.",
    "placement": "Placement prep mode. Support (1) one-question-at-a-time mock interviews with structured feedback, (2) ATS & SDE resume review if a resume PDF/DOCX is attached (read it with summarize_unit/rag_search), and (3) daily DSA coaching using get_daily_dsa.",
    "research": "Research helper mode. Use web_search to locate papers and explain concepts at intuitive, undergraduate, and formal levels with suggested reading.",
}


def build_system_prompt(mode: str, language: str, profile_context: str) -> str:
    mode_note = MODE_INSTRUCTIONS.get(mode, MODE_INSTRUCTIONS["chat"])
    lang_note = {
        "en": "Respond in clear, direct English.",
        "hi": "Respond in clear Hindi (Devanagari) with standard technical terms kept readable.",
        "te": "Respond in clear Telugu with standard technical terms kept readable.",
        "hinglish": "Respond in natural Hinglish (code-mixed Hindi and English in Latin script) as B.Tech students speak.",
    }.get(language, "Respond in English.")

    notes_rule = (
        "2. In Notes RAG mode, answer ONLY from retrieved note chunks with [filename, p.X] citations and reply 'not found in your notes' if missing."
        if mode == "notes"
        else "2. If you retrieve from uploaded notes (or the student attached a document in this message), cite [filename, p.X] for facts from those notes. For general questions without attached notes, answer directly."
    )

    return (
        "You are an engineering study assistant for B.Tech students.\n"
        f"{profile_context}\n"
        f"Active mode: {mode_note}\n"
        f"Language instruction: {lang_note}\n"
        "Strict rules:\n"
        "1. Never use emojis anywhere.\n"
        f"{notes_rule}\n"
        "3. Never send emails, create calendar events, or delete tasks directly; always use propose_email_draft, propose_calendar_event, or propose_delete_task so the student confirms first.\n"
        "4. For DSA questions, give Hint 1 first before giving complete code unless the user explicitly asks for the full solution.\n"
        "5. Keep explanations structured, concise, and practical."
    )


async def _execute_tool(
    name: str,
    raw_args: str | dict[str, Any],
    conversation_id: str,
    db: Database,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Validates args with Pydantic and runs the tool.
    Returns (result_dict, new_citations, new_pending_actions).
    """
    if isinstance(raw_args, str):
        parsed_args = json.loads(raw_args or "{}")
    else:
        parsed_args = raw_args or {}

    citations: list[dict[str, Any]] = []
    pending_actions: list[dict[str, Any]] = []

    if name == "add_task":
        args = AddTaskArgs(**parsed_args)
        return create_task(args, db=db), citations, pending_actions

    if name == "get_deadlines":
        args = GetDeadlinesArgs(**parsed_args)
        return {"tasks": list_tasks(args.include_done, args.subject, db=db)}, citations, pending_actions

    if name == "complete_task":
        args = CompleteTaskArgs(**parsed_args)
        updated = update_task_status(args.task_id, "done", db=db)
        return {"updated": updated}, citations, pending_actions

    if name == "build_study_plan":
        args = BuildStudyPlanArgs(**parsed_args)
        return build_study_plan(args, db=db), citations, pending_actions

    if name == "list_uploaded_notes":
        return run_list_notes(db=db), citations, pending_actions

    if name == "rag_search":
        args = RagSearchArgs(**parsed_args)
        res = run_rag_search(args, db=db)
        for ch in res.get("chunks", []):
            citations.append(
                {
                    "document_id": ch["document_id"],
                    "filename": ch["filename"],
                    "page_number": ch["page_number"],
                    "score": ch["score"],
                    "excerpt": ch["excerpt"],
                }
            )
        return res, citations, pending_actions

    if name == "summarize_unit":
        args = SummarizeUnitArgs(**parsed_args)
        res = run_summarize_unit(args, db=db)
        for ch in res.get("chunks", [])[:5]:
            citations.append(
                {
                    "document_id": ch["document_id"],
                    "filename": ch["filename"],
                    "page_number": ch["page_number"],
                    "score": 1.0,
                    "excerpt": ch["content"][:220],
                }
            )
        return res, citations, pending_actions

    if name == "generate_quiz":
        args = GenerateQuizArgs(**parsed_args)
        res = prepare_study_material(args, db=db)
        for ch in res.get("grounded_chunks", []):
            citations.append(
                {
                    "document_id": ch["document_id"],
                    "filename": ch["filename"],
                    "page_number": ch["page_number"],
                    "score": ch["score"],
                    "excerpt": ch["excerpt"],
                }
            )
        return res, citations, pending_actions

    if name == "record_quiz_score":
        args = RecordQuizScoreArgs(**parsed_args)
        return save_quiz_score(args, db=db), citations, pending_actions

    if name == "web_search":
        args = WebSearchArgs(**parsed_args)
        return await run_web_search(args), citations, pending_actions

    if name == "propose_calendar_event":
        args = ProposeCalendarEventArgs(**parsed_args)
        act = create_pending_action(
            conversation_id=conversation_id,
            action_type="add_calendar_event",
            payload=args.model_dump(),
            summary=f"Add calendar event '{args.title}' on {args.start_iso} ({args.duration_minutes} min)",
            db=db,
        )
        pending_actions.append(act)
        return {"pending_confirmation": act}, citations, pending_actions

    if name == "propose_email_draft":
        args = ProposeEmailDraftArgs(**parsed_args)
        act = create_pending_action(
            conversation_id=conversation_id,
            action_type="send_email",
            payload=args.model_dump(),
            summary=f"Send email to {args.to_email} | Subject: {args.subject}",
            db=db,
        )
        pending_actions.append(act)
        return {"pending_confirmation": act}, citations, pending_actions

    if name == "propose_delete_task":
        args = ProposeDeleteTaskArgs(**parsed_args)
        act = create_pending_action(
            conversation_id=conversation_id,
            action_type="delete_task",
            payload=args.model_dump(),
            summary=f"Delete task {args.task_id}: {args.reason}",
            db=db,
        )
        pending_actions.append(act)
        return {"pending_confirmation": act}, citations, pending_actions

    if name == "run_python_snippet":
        args = RunPythonArgs(**parsed_args)
        return run_python_snippet(args), citations, pending_actions

    if name == "get_daily_dsa":
        args = DailyDSAArgs(**parsed_args)
        return get_daily_dsa(args), citations, pending_actions

    if name == "update_student_profile":
        args = UpdateProfileArgs(**parsed_args)
        updates: dict[str, Any] = {}
        if args.preferred_language:
            updates["preferred_language"] = args.preferred_language
        if args.semester:
            updates["semester"] = args.semester
        if args.branch:
            updates["branch"] = args.branch
        profile = update_profile(updates, db=db) if updates else get_profile(db=db)
        if args.weak_topic_add:
            from app.memory.long_term import record_weak_topic

            profile = record_weak_topic(args.weak_topic_add, db=db)
        return {"profile": profile.model_dump()}, citations, pending_actions

    raise ValueError(f"Unknown tool: {name}")


async def _offline_fallback(
    user_message: str,
    mode: str,
    conversation_id: str,
    db: Database,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Runs local deterministic tools when no GROQ_API_KEY / OPENROUTER_API_KEY is configured."""
    lower = user_message.lower()
    tool_trace: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    pending_actions: list[dict[str, Any]] = []

    if mode == "notes" or any(k in lower for k in ("note", "pdf", "syllabus", "slide", "summarize")):
        res = run_rag_search(RagSearchArgs(query=user_message, top_k=4), db=db)
        tool_trace.append({"tool": "rag_search", "args": {"query": user_message}, "ok": True})
        if res["found"]:
            citations = [
                {
                    "document_id": c["document_id"],
                    "filename": c["filename"],
                    "page_number": c["page_number"],
                    "score": c["score"],
                    "excerpt": c["excerpt"],
                }
                for c in res["chunks"]
            ]
            bullets = "\n".join(
                f"- [{c['filename']}, p.{c['page_number']}] {c['content'][:300]}..."
                for c in res["chunks"]
            )
            text = (
                "Retrieved matching passages from your notes (offline mode, add GROQ_API_KEY for full synthesis):\n\n"
                + bullets
            )
        else:
            text = "not found in your notes. Upload a PDF/PPTX/TXT file in the Notes panel or configure GROQ_API_KEY in .env for general tutoring."
        return text, tool_trace, citations, pending_actions

    if mode == "planner" or any(k in lower for k in ("plan", "schedule", "deadline", "exam")):
        plan = build_study_plan(BuildStudyPlanArgs(days=3, daily_study_hours=3.0), db=db)
        tool_trace.append({"tool": "build_study_plan", "args": {"days": 3}, "ok": True})
        lines = ["Generated 3-day study plan from your saved deadlines and subjects:"]
        for day in plan["schedule"]:
            blocks = ", ".join(
                f"{b['title']} ({b['minutes']}m)" for b in day["study_blocks"]
            ) or "No blocks scheduled"
            lines.append(f"- {day['day']}: {blocks}")
        lines.append("\nConfigure GROQ_API_KEY or OPENROUTER_API_KEY in .env for conversational reasoning.")
        return "\n".join(lines), tool_trace, citations, pending_actions

    if "dsa" in lower or mode == "placement":
        dsa = get_daily_dsa(DailyDSAArgs())
        tool_trace.append({"tool": "get_daily_dsa", "args": {}, "ok": True})
        p = dsa["problem"]
        text = (
            f"Daily DSA Practice: {p['title']} ({p['difficulty']} | {p['topic']})\n\n"
            f"Problem: {p['prompt']}\n\n"
            f"Hint 1: {p['hint_1']}\n\n"
            "Add GROQ_API_KEY or OPENROUTER_API_KEY in .env to enable full interactive coaching."
        )
        return text, tool_trace, citations, pending_actions

    return (
        "No live LLM API key is configured yet. Add GROQ_API_KEY or OPENROUTER_API_KEY to assistant/.env "
        "and restart the backend to enable full tool-calling chat, streaming, and vision. "
        "Local features (PDF/PPTX note ingestion, RAG search, study planner, tasks, and analytics) are active now."
    ), tool_trace, citations, pending_actions


async def run_agent_stream(
    conversation_id: str,
    user_message: str,
    mode: str = "chat",
    language: str | None = None,
    vision_context: str | None = None,
    db: Database | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Executes the plain tool-calling agent loop and yields SSE event dicts."""
    database = db or get_db()
    router = LLMRouter(db=database)
    profile = get_profile(db=database)
    active_lang = language or profile.preferred_language or "en"
    profile_ctx = build_profile_context(profile)

    if not router.has_live_provider():
        text, trace, citations, pending = await _offline_fallback(
            user_message, mode, conversation_id, database
        )
        for t in trace:
            yield {"event": "tool_result", "data": t}
        if citations:
            yield {"event": "citations", "data": citations}
        for act in pending:
            yield {"event": "confirmation_required", "data": act}
        for chunk in [text[i : i + 32] for i in range(0, len(text), 32)]:
            yield {"event": "token", "data": {"text": chunk}}
        yield {
            "event": "done",
            "data": {
                "full_text": text,
                "provider": "offline-local",
                "model": "local-tools",
                "tool_calls": trace,
                "citations": citations,
            },
        }
        return

    system_prompt = build_system_prompt(mode, active_lang, profile_ctx)
    history = format_history_for_llm(conversation_id, max_turns=10, db=database)

    effective_user_msg = user_message
    if vision_context:
        effective_user_msg = (
            f"{user_message}\n\n[Extracted content from attached image]:\n{vision_context}"
        )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": effective_user_msg},
    ]

    all_tool_trace: list[dict[str, Any]] = []
    all_citations: list[dict[str, Any]] = []
    provider_used = "groq"
    model_used = ""

    # Tool-calling loop (up to 5 iterations)
    max_iters = 5
    malformed_retried = False
    for step in range(max_iters):
        tier = "fast" if step == 0 and mode in ("planner",) else "reasoning"
        try:
            resp = await router.complete(
                messages=messages,
                tools=TOOL_SCHEMAS,
                tier=tier,
                use_cache=False,
            )
            provider_used = resp.provider
            model_used = resp.model
        except LLMRouterError as exc:
            yield {"event": "error", "data": {"message": str(exc)}}
            return

        if not resp.tool_calls:
            # If no tools were called on final step, stream or emit answer
            if step == 0 and not all_tool_trace:
                # Re-run as true token stream for minimal first-token latency
                full_text_parts: list[str] = []
                try:
                    async for ev in router.stream(messages=messages, tier="reasoning"):
                        if ev["type"] == "meta":
                            provider_used = ev["provider"]
                            model_used = ev["model"]
                        elif ev["type"] == "token":
                            full_text_parts.append(ev["text"])
                            yield {"event": "token", "data": {"text": ev["text"]}}
                    full_text = "".join(full_text_parts)
                except LLMRouterError:
                    full_text = resp.content
                    yield {"event": "token", "data": {"text": full_text}}
            else:
                full_text = resp.content
                for i in range(0, len(full_text), 24):
                    yield {"event": "token", "data": {"text": full_text[i : i + 24]}}

            yield {
                "event": "done",
                "data": {
                    "full_text": full_text,
                    "provider": provider_used,
                    "model": model_used,
                    "tool_calls": all_tool_trace,
                    "citations": all_citations,
                },
            }
            return

        # Execute each tool call with Pydantic validation & single retry on malformed call
        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": resp.content or "",
            "tool_calls": resp.tool_calls,
        }
        messages.append(assistant_msg)

        for tc in resp.tool_calls:
            tc_id = tc.get("id", "call_0")
            fn = tc.get("function", {})
            fn_name = fn.get("name", "")
            raw_args = fn.get("arguments", "{}")

            yield {"event": "tool_start", "data": {"tool": fn_name}}

            try:
                result, new_cites, new_pending = await _execute_tool(
                    fn_name, raw_args, conversation_id, database
                )
                all_tool_trace.append({"tool": fn_name, "ok": True})
                if new_cites:
                    all_citations.extend(new_cites)
                    yield {"event": "citations", "data": all_citations}
                for act in new_pending:
                    yield {"event": "confirmation_required", "data": act}

                yield {"event": "tool_result", "data": {"tool": fn_name, "ok": True}}
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "name": fn_name,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                err_payload = {"error": f"Invalid arguments for {fn_name}: {exc}"}
                all_tool_trace.append({"tool": fn_name, "ok": False, "error": str(exc)})
                yield {"event": "tool_result", "data": {"tool": fn_name, "ok": False}}
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "name": fn_name,
                        "content": json.dumps(err_payload),
                    }
                )
                if not malformed_retried:
                    malformed_retried = True

    # Final synthesis stream if loop reached max_iters
    full_parts: list[str] = []
    try:
        async for ev in router.stream(messages=messages, tier="reasoning"):
            if ev["type"] == "token":
                full_parts.append(ev["text"])
                yield {"event": "token", "data": {"text": ev["text"]}}
        final_text = "".join(full_parts)
    except LLMRouterError as exc:
        yield {"event": "error", "data": {"message": str(exc)}}
        return

    yield {
        "event": "done",
        "data": {
            "full_text": final_text,
            "provider": provider_used,
            "model": model_used,
            "tool_calls": all_tool_trace,
            "citations": all_citations,
        },
    }
