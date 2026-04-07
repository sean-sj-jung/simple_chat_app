# Phase 1 — What Was Built & How to Test

## What Was Created

### `api/main.py` — FastAPI Application

- **`GET /`** — Serves the frontend (`frontend/index.html`)
- **`GET /health`** — Health check, returns `{"status": "ok"}`
- **`POST /sessions`** — Creates a new chat session, returns `{"session_id": "<uuid>"}`
- **`GET /sessions/{session_id}/history`** — Returns conversation history for a session
- **`WebSocket /ws/chat/{session_id}`** — Real-time chat endpoint with token streaming

### `api/sessions.py` — In-Memory Session Store

- `SessionStore` class holding sessions in a dict (deliberately non-scalable)
- Each session tracks a list of `Message` objects with role, content, and timestamp
- Provides `create()`, `get()`, `add_message()`, `get_history()` methods

### `frontend/index.html` — Chat UI

- Single-page vanilla HTML/JS app (no build tools)
- Auto-creates a session on page load, connects via WebSocket
- Sends user messages as `{"message": "..."}` JSON
- Renders streamed tokens in real time
- Shift+Enter for newline, Enter to send

### `api/requirements.txt` — Dependencies

- fastapi, uvicorn, anthropic, pydantic

## How to Test

### Prerequisites

- Python 3.11+
- An Anthropic API key

### 1. Install & Start the Server

```bash
cd api
pip install -r requirements.txt
ANTHROPIC_API_KEY=<your-key> uvicorn main:app --reload --port 8000
```

### 2. Test via Browser

1. Open `http://localhost:8000`
2. You should see the chat UI with a "Connected" status in the header
3. Type a message and press Enter
4. Tokens should stream in real-time in an assistant message bubble

### 3. Test HTTP Endpoints (curl)

```bash
# Health check
curl http://localhost:8000/health
# Expected: {"status":"ok"}

# Create a session
curl -X POST http://localhost:8000/sessions
# Expected: {"session_id":"<uuid>"}

# Get history (use session_id from above)
curl http://localhost:8000/sessions/<session_id>/history
# Expected: {"session_id":"...","messages":[]}
```

### 4. Test WebSocket (wscat)

```bash
# Install wscat if needed: npm install -g wscat

# Create a session first
SESSION_ID=$(curl -s -X POST http://localhost:8000/sessions | python3 -c "import sys,json; print(json.load(sys.stdin)['session_id'])")

# Connect
wscat -c ws://localhost:8000/ws/chat/$SESSION_ID

# Send a message (type this in wscat):
{"message": "Hello, who are you?"}

# Expected output: JSON messages with types stream_start, token (multiple), stream_end
```

### 5. Things to Verify

- **Streaming works:** Tokens appear one-by-one, not all at once
- **Conversation context is maintained:** Send a follow-up message — the assistant should remember the previous exchange
- **Invalid session is rejected:** Connect to `/ws/chat/fake-id` — should get a 4004 close code
- **Empty messages are rejected:** Send `{"message": ""}` — should get an error response
- **Health endpoint works:** `GET /health` returns 200

### What's NOT in Phase 1 (by design)

- No persistent storage — restarting the server loses all sessions
- No message queue — LLM calls happen directly in the WebSocket handler
- No rate limiting
- No multi-server support (sessions are in-memory on one process)
- No authentication

These are addressed in Phases 2–5.
