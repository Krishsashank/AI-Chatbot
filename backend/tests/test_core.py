import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.agent.tools.calendar_email import create_pending_action, resolve_pending_action
from app.agent.tools.code_helper import RunPythonArgs, run_python_snippet
from app.agent.tools.planner import AddTaskArgs, BuildStudyPlanArgs, build_study_plan, create_task
from app.db.models import Database
from app.main import app
from app.rag.ingest import ingest_file
from app.rag.retrieve import retrieve_chunks


def test_rag_ingest_and_page_citations() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(str(Path(tmp) / "test.db"))
        note = Path(tmp) / "os_unit1.txt"
        note.write_text(
            "Virtual memory separates logical memory perceived by users from physical memory. "
            "Demand paging loads pages only when a page fault occurs during execution.",
            encoding="utf-8",
        )
        doc = ingest_file(note, original_filename="os_unit1.txt", subject="Operating Systems", db=db)
        assert doc["chunk_count"] >= 1

        hits = retrieve_chunks("How does demand paging handle page fault?", top_k=3, db=db)
        assert len(hits) >= 1
        assert hits[0]["filename"] == "os_unit1.txt"
        assert hits[0]["page_number"] == 1


def test_planner_and_confirmation_gate() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(str(Path(tmp) / "test.db"))
        task = create_task(
            AddTaskArgs(
                title="DBMS Mid-Sem Revision",
                subject="DBMS",
                task_type="exam",
                due_date="2026-12-10",
                priority="high",
                estimated_minutes=90,
            ),
            db=db,
        )
        assert task["title"] == "DBMS Mid-Sem Revision"

        plan = build_study_plan(BuildStudyPlanArgs(days=3, daily_study_hours=2.5), db=db)
        assert len(plan["schedule"]) == 3
        assert plan["schedule"][0]["study_blocks"]

        pending = create_pending_action(
            conversation_id="conv_1",
            action_type="send_email",
            payload={
                "to_email": "prof@university.edu",
                "subject": "Lab Deadline Query",
                "body": "Respected Sir, could you clarify the submission format?",
            },
            summary="Send email to prof@university.edu",
            db=db,
        )
        assert pending["status"] == "pending"

        resolved = resolve_pending_action(pending["id"], "confirm", db=db)
        assert resolved is not None
        assert resolved["status"] == "executed"
        assert "mailto:" in resolved["result"]["mailto_url"]


def test_python_sandbox_runner() -> None:
    ok_res = run_python_snippet(RunPythonArgs(code="print(sum([1, 2, 3, 4]))"))
    assert ok_res["ok"] is True
    assert ok_res["stdout"].strip() == "10"

    blocked_res = run_python_snippet(RunPythonArgs(code="import os\nprint(os.getcwd())"))
    assert blocked_res["ok"] is False


def test_api_health_and_tasks() -> None:
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    profile_resp = client.get("/api/profile")
    assert profile_resp.status_code == 200
    assert "branch" in profile_resp.json()["profile"]


def test_api_notes_upload_search_and_stream_chat(tmp_path: Path, monkeypatch) -> None:
    from app import main as app_main
    from app.llm.router import LLMRouter

    test_db = Database(str(tmp_path / "api_test.db"))
    test_upload = tmp_path / "uploads"
    test_upload.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(app_main, "db", test_db)
    monkeypatch.setattr(app_main.settings, "upload_dir", str(test_upload))
    monkeypatch.setattr(LLMRouter, "has_live_provider", lambda self: False)

    client = TestClient(app)
    upload_resp = client.post(
        "/api/notes/upload",
        data={"subject": "Computer Networks"},
        files={"file": ("cn_notes.txt", b"TCP uses three-way handshake SYN, SYN-ACK, ACK.", "text/plain")},
    )
    assert upload_resp.status_code == 200
    doc_id = upload_resp.json()["document"]["id"]

    search_resp = client.get("/api/notes/search", params={"q": "three-way handshake"})
    assert search_resp.status_code == 200
    assert len(search_resp.json()["chunks"]) >= 1

    stream_resp = client.post(
        "/api/chat/stream",
        json={
            "message": "Search my notes for three-way handshake",
            "mode": "notes",
            "language": "en",
        },
    )
    assert stream_resp.status_code == 200
    assert "event: done" in stream_resp.text

    del_resp = client.delete(f"/api/notes/{doc_id}")
    assert del_resp.status_code == 200


def test_docx_ingestion(tmp_path: Path) -> None:
    import zipfile

    docx_path = tmp_path / "unit2.docx"
    xml_doc = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>Dijkstra shortest path uses a min-priority queue.</w:t></w:r></w:p></w:body>'
        '</w:document>'
    )
    with zipfile.ZipFile(docx_path, "w") as zf:
        zf.writestr("word/document.xml", xml_doc)

    db = Database(str(tmp_path / "docx.db"))
    doc = ingest_file(docx_path, original_filename="unit2.docx", subject="Algorithms", db=db)
    assert doc["file_type"] == "docx"
    assert doc["chunk_count"] >= 1
    hits = retrieve_chunks("Dijkstra priority queue", top_k=2, db=db)
    assert len(hits) >= 1
    assert hits[0]["filename"] == "unit2.docx"

