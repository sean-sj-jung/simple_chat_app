"""Phase 1 — Single-server chat with WebSocket streaming."""

from __future__ import annotations

import json
import os

import anthropic
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sessions import store

app = FastAPI(title="AI Chat Agent — Phase 1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "placeholder")
MODEL = os.getenv("MODEL", "claude-sonnet-4-20250514")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "1024"))

client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

# ── HTTP endpoints ──────────────────────────────────────────────

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")


@app.get("/")
async def index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/sessions")
async def create_session():
    session = store.create()
    return {"session_id": session.id}


@app.get("/sessions/{session_id}/history")
async def get_history(session_id: str):
    session = store.get(session_id)
    if session is None:
        return JSONResponse({"error": "session not found"}, status_code=404)
    return {
        "session_id": session_id,
        "messages": [
            {"role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
            for m in session.messages
        ],
    }


# ── WebSocket chat endpoint ────────────────────────────────────


@app.websocket("/ws/chat/{session_id}")
async def websocket_chat(ws: WebSocket, session_id: str):
    session = store.get(session_id)
    if session is None:
        await ws.close(code=4004, reason="session not found")
        return

    await ws.accept()

    try:
        while True:
            raw = await ws.receive_text()
            data = json.loads(raw)
            user_text = data.get("message", "").strip()
            if not user_text:
                await ws.send_text(json.dumps({"type": "error", "error": "empty message"}))
                continue

            # Save user message
            store.add_message(session_id, "user", user_text)

            # Build conversation for Anthropic
            history = store.get_history(session_id)

            # Stream the response
            full_response = ""
            try:
                async with client.messages.stream(
                    model=MODEL,
                    max_tokens=MAX_TOKENS,
                    messages=history,
                ) as stream:
                    await ws.send_text(json.dumps({"type": "stream_start"}))
                    async for text in stream.text_stream:
                        full_response += text
                        await ws.send_text(json.dumps({"type": "token", "token": text}))
                    await ws.send_text(json.dumps({"type": "stream_end"}))
            except anthropic.APIError as e:
                await ws.send_text(
                    json.dumps({"type": "error", "error": f"Anthropic API error: {e.message}"})
                )
                continue

            # Save assistant response
            store.add_message(session_id, "assistant", full_response)

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_text(json.dumps({"type": "error", "error": str(e)}))
            await ws.close()
        except Exception:
            pass


# ── Static files (must be last) ────────────────────────────────

app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
