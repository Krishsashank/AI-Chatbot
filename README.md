# Academic Workbench Assistant

B.Tech multimodal study assistant built with FastAPI, SQLite, local RAG, Groq + OpenRouter LLM routing, Sarvam multilingual voice (English, Hindi, Telugu, Hinglish), and a black-themed Next.js workbench UI.

## Architecture

- `backend/app/main.py`: FastAPI server with SSE chat streaming, rate limiting, notes upload/search, voice STT/TTS, vision extraction, planner, confirmation actions, and profile analytics.
- `backend/app/llm/router.py`: Routes chat completions to Groq (`llama-3.1-8b-instant` for routing, `llama-3.3-70b-versatile` for reasoning) with automatic fallback to OpenRouter `:free` models on 429/5xx/timeouts, plus response caching.
- `backend/app/agent/loop.py`: Plain tool-calling loop with Pydantic argument validation, single-retry error feedback, and an explicit confirmation gate for external side-effect actions (`send_email`, `add_calendar_event`, `delete_task`).
- `backend/app/rag/`: PDF, PPTX, TXT, and MD ingestion, 500-750 token chunking, local hashed semantic + lexical hybrid retrieval, and page-level citations.
- `backend/app/voice/`: Sarvam Saarika STT + Groq Whisper fallback, Sarvam Bulbul TTS + browser Web Speech fallback, and Sarvam Translate.
- `backend/app/vision/describe.py`: Image analysis via OpenRouter free vision or Groq vision for handwritten problems, whiteboards, and error screenshots.
- `frontend/`: Next.js App Router black-themed workbench UI.

## Setup

1. Copy `.env.example` to `.env` inside `assistant/` and add your keys (`GROQ_API_KEY`, `OPENROUTER_API_KEY`, `SARVAM_API_KEY`, optional `TAVILY_API_KEY`).

2. Start the backend:

```powershell
cd assistant\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

3. Start the frontend:

```powershell
cd assistant\frontend
npm run dev
```

Open `http://localhost:3000`.
