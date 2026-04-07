# CLAUDE.md

## Project Overview

Scalable AI agent chat app targeting 10,000+ concurrent users. Uses Anthropic API (Claude) for LLM, FastAPI + WebSockets for real-time streaming, and open-source infra for everything else. Auth and monitoring are out of scope.

See `Instruction.md` for the full architecture plan and phased implementation roadmap.

## Current State

**Phase 1 complete** — single-server chat with WebSocket streaming.

Phases 2–5 (Redis/Postgres state externalization, message queue + workers, Docker/Nginx horizontal scaling, React frontend + load testing) are not yet started.

## Project Structure

```
simple_chat_app/
├── api/
│   ├── main.py            # FastAPI app — HTTP routes + WebSocket chat endpoint
│   ├── sessions.py         # In-memory session store (Phase 1 only, replaced in Phase 2)
│   └── requirements.txt
├── frontend/
│   └── index.html          # Vanilla HTML/JS chat UI
├── Instruction.md          # Full architecture plan and implementation phases
└── CLAUDE.md
```

## Tech Stack (Phase 1)

- **Backend:** Python 3.11+, FastAPI, Uvicorn
- **LLM:** Anthropic AsyncAnthropic client, streaming via `messages.stream()`
- **Frontend:** Vanilla HTML/CSS/JS (no build step)
- **Session storage:** In-memory (deliberately non-scalable for Phase 1)

## How to Run

```bash
cd api
pip install -r requirements.txt
ANTHROPIC_API_KEY=<your-key> uvicorn main:app --reload --port 8000
```

Open `http://localhost:8000`.

## Key Conventions

- All I/O must be async — no blocking calls in the event loop.
- WebSocket protocol: JSON messages with a `type` field (`stream_start`, `token`, `stream_end`, `error`).
- HTTP for session management, WebSocket for chat streaming.
- Model defaults to `claude-sonnet-4-20250514`, configurable via `MODEL` env var.
