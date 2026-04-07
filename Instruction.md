# Scalable AI Agent Chat App — Implementation Plan

## Goal

Build an AI agent with a chat interface capable of serving **10,000+ concurrent users**, using the Anthropic API for the LLM and open-source components for everything else. Auth and monitoring are excluded from this demo scope.

---

## Architecture Overview

```
                          ┌──────────────┐
                          │   Clients    │
                          │  (Browser)   │
                          └──────┬───────┘
                                 │ WebSocket + HTTP
                          ┌──────▼───────┐
                          │    Nginx     │
                          │ Load Balancer│
                          └──────┬───────┘
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                   │
       ┌──────▼──────┐   ┌──────▼──────┐   ┌───────▼─────┐
       │  FastAPI #1  │   │  FastAPI #2  │   │  FastAPI #N  │
       │  (Uvicorn)   │   │  (Uvicorn)   │   │  (Uvicorn)   │
       └──────┬───────┘   └──────┬───────┘   └───────┬──────┘
              │                  │                    │
              └──────────────────┼────────────────────┘
                                 │
                    ┌────────────┼────────────┐
                    │            │             │
             ┌──────▼──┐  ┌─────▼────┐  ┌────▼─────┐
             │  Redis   │  │ Postgres │  │ Message  │
             │ (Cache/  │  │ (Persist)│  │  Queue   │
             │ Sessions)│  │          │  │ (Redis   │
             └──────────┘  └──────────┘  │ Streams) │
                                         └────┬─────┘
                                              │
                                     ┌────────▼────────┐
                                     │  Worker Pool     │
                                     │  (LLM Calls to   │
                                     │  Anthropic API)  │
                                     └─────────────────┘
```

---

## 1. Real-Time Communication: WebSockets

### Why not plain HTTP?

A chat app needs to push tokens to the client as the LLM generates them. With HTTP, the client either polls repeatedly (wasteful) or holds a long-lived request open (awkward). WebSockets give you a persistent bidirectional channel — the server can push each token the moment it arrives.

### Implementation

- FastAPI has native WebSocket support via `@app.websocket("/ws/chat/{session_id}")`.
- Each connection is lightweight — Uvicorn can hold tens of thousands of idle WebSocket connections on a single process thanks to the async event loop.
- Use a **heartbeat/ping-pong** mechanism to detect and clean up dead connections.

### Key Design Decision

Use WebSockets for the **chat stream** and regular HTTP endpoints for everything else (session creation, history retrieval, health checks). Don't tunnel everything through WebSockets.

---

## 2. Concurrency: Async I/O from Top to Bottom

### The Core Idea

An AI chat request spends 95%+ of its time *waiting* — waiting for the LLM API, waiting for the database, waiting for Redis. Async programming lets one process handle thousands of these waiting requests simultaneously by switching between them at every `await` point.

### Tech Stack

| Layer | Library | Why |
|---|---|---|
| Web framework | **FastAPI** + **Uvicorn** | Native async, WebSocket support, high performance |
| LLM client | **anthropic** (async client) | `AsyncAnthropic` for non-blocking API calls |
| Database | **asyncpg** (via SQLAlchemy async) | Async Postgres driver, connection pooling built in |
| Cache | **redis.asyncio** | Async Redis client |
| HTTP client | **httpx** | For any external API calls |

### Critical Rule

**Every I/O call must be async.** One synchronous `requests.get()` buried in your code will block the entire event loop and kill your throughput. Use `asyncpg` not `psycopg2`, `redis.asyncio` not `redis`, `httpx` not `requests`.

---

## 3. The Message Queue: Taming the LLM Bottleneck

### The Problem

Anthropic's API has rate limits (requests per minute, tokens per minute). If 10,000 users send messages simultaneously, you can't fire 10,000 API calls at once — you'll get rate-limited and most requests will fail.

### The Solution: Decouple Ingestion from Processing

```
User sends message → API server puts it on a queue → Worker picks it up → Calls Anthropic → Streams response back
```

### Implementation with Redis Streams

Redis Streams is the simplest option that doesn't add a new dependency (you already need Redis for caching). It gives you:

- **Consumer groups** — multiple workers can pull from the same stream without duplicating work.
- **Acknowledgment** — if a worker crashes mid-processing, the message can be re-delivered.
- **Backpressure** — if the queue grows too long, you can reject new messages with a "busy" signal instead of crashing.

### Worker Pool

Run a separate pool of **worker processes** whose only job is to pull messages off the queue, call the Anthropic API, and push response tokens back through a Redis Pub/Sub channel that the API server forwards to the client's WebSocket.

```
┌─────────┐    Redis Stream     ┌──────────┐    Anthropic API
│ API      │ ──── enqueue ────► │ Worker   │ ──── stream ────►
│ Server   │                    │ Process  │
│          │ ◄── pubsub ─────  │          │ ◄── tokens ──────
└─────────┘    Redis Pub/Sub    └──────────┘
     │
     │ WebSocket
     ▼
   Client
```

---

## 4. Statelessness: External State for Everything

### The Rule

The FastAPI server processes hold **zero** user state in memory. Any server instance can handle any user's request.

### State Storage Strategy

| Data | Store | TTL | Reason |
|---|---|---|---|
| Active session metadata | **Redis** (hash) | 30 min sliding | Fast lookup, auto-expire idle sessions |
| Conversation history | **PostgreSQL** | Permanent | Durable, queryable, supports the agent's context window |
| LLM context window cache | **Redis** (string) | 10 min | Avoid re-fetching/re-building the prompt on every message |
| Rate limit counters | **Redis** (sorted set) | 1 min window | Sliding window rate limiting per user |

### Database Schema (Postgres)

```sql
CREATE TABLE sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ DEFAULT now(),
    metadata JSONB DEFAULT '{}'
);

CREATE TABLE messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID REFERENCES sessions(id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,  -- 'user' | 'assistant'
    content TEXT NOT NULL,
    token_count INT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_messages_session ON messages(session_id, created_at);
```

---

## 5. Horizontal Scaling

### Containerization

Each component runs in a Docker container. Docker Compose orchestrates the demo; in production, this maps to Kubernetes.

```yaml
# docker-compose.yml (simplified)
services:
  nginx:
    image: nginx:alpine
    ports: ["80:80"]
    depends_on: [api]

  api:
    build: ./api
    deploy:
      replicas: 4          # 4 instances behind the load balancer
    environment:
      - REDIS_URL=redis://redis:6379
      - DATABASE_URL=postgresql+asyncpg://...

  worker:
    build: ./worker
    deploy:
      replicas: 3          # 3 LLM workers
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - REDIS_URL=redis://redis:6379

  redis:
    image: redis:7-alpine

  postgres:
    image: postgres:16-alpine
```

### Nginx Load Balancing

```nginx
upstream api_servers {
    least_conn;                    # Route to least busy server
    server api:8000;               # Docker resolves to all replicas
}

map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 80;

    location /ws/ {
        proxy_pass http://api_servers;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
    }

    location / {
        proxy_pass http://api_servers;
    }
}
```

### What "Horizontal" Means Concretely

- Need more chat capacity? Increase `api` replicas.
- LLM calls backing up? Increase `worker` replicas.
- Redis bottleneck? Switch to Redis Cluster.
- Postgres bottleneck? Add read replicas.

Each layer scales independently because they're decoupled by the message queue.

---

## 6. Streaming: Token-by-Token Delivery

### Why It Matters

A Claude response can take 5-15 seconds to fully generate. Without streaming, the user stares at a blank screen. With streaming, they see words appearing in real time — perceived latency drops to under 500ms.

### The Flow

1. Worker calls `client.messages.stream()` on the Anthropic API.
2. As each `content_block_delta` event arrives, the worker publishes the token to a Redis Pub/Sub channel keyed to the session ID.
3. The API server (which holds the user's WebSocket) subscribes to that channel and forwards each token to the client.
4. The client appends tokens to the UI in real time.

```python
# Worker (simplified)
async with anthropic_client.messages.stream(
    model="claude-sonnet-4-20250514",
    max_tokens=1024,
    messages=conversation_history,
) as stream:
    async for text in stream.text_stream:
        await redis.publish(f"session:{session_id}:stream", text)
    # After stream completes, save full response to Postgres
```

---

## 7. Rate Limiting and Backpressure

### Inbound (Per-User)

Use a **sliding window** rate limiter in Redis. Example: max 20 messages per minute per session. This prevents a single user from consuming disproportionate resources.

### Outbound (Anthropic API)

The worker pool self-regulates using a **semaphore** — e.g., max 50 concurrent Anthropic API calls across all workers. When the semaphore is full, workers wait for a slot. This keeps you within API rate limits without hard failures.

### Backpressure Signal

If the Redis Stream queue exceeds a threshold (say 1,000 pending messages), the API server returns a `429 Too Many Requests` or sends a WebSocket message telling the client to retry in N seconds. This is better than accepting the message and silently dropping it.

---

## 8. Project Structure

```
scalable-ai-agent/
├── docker-compose.yml
├── nginx/
│   └── nginx.conf
├── api/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                 # FastAPI app, WebSocket handlers
│   ├── routes/
│   │   ├── chat.py             # POST /sessions, GET /sessions/{id}/history
│   │   └── health.py           # GET /health
│   ├── services/
│   │   ├── session.py          # Session CRUD (Redis + Postgres)
│   │   ├── queue.py            # Enqueue messages to Redis Stream
│   │   └── stream_relay.py     # Subscribe to Pub/Sub, relay to WebSocket
│   ├── models/
│   │   └── schemas.py          # Pydantic models
│   └── db/
│       ├── postgres.py         # Async engine + session factory
│       └── redis.py            # Redis connection pool
├── worker/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                 # Worker entry point
│   ├── consumer.py             # Read from Redis Stream
│   ├── llm.py                  # Anthropic API calls with streaming
│   └── context.py              # Build message history from Postgres
└── shared/
    ├── config.py               # Env vars, constants
    └── models.py               # Shared data models
```

---

## 9. Implementation Order

Build and test each layer before moving to the next. Each phase produces a working (if limited) app.

### Phase 1 — Single-server chat (Day 1)

- FastAPI app with a single `/ws/chat` WebSocket endpoint.
- Direct (no queue) async call to Anthropic with streaming.
- In-memory session store (deliberately non-scalable — we'll fix it).
- Goal: working chat that streams responses.

### Phase 2 — Externalize state (Day 2)

- Add Redis for session metadata and context caching.
- Add Postgres for message persistence.
- Replace in-memory store. App is now stateless.
- Goal: can restart the server without losing conversations.

### Phase 3 — Message queue + workers (Day 3)

- Introduce Redis Streams between the API server and LLM calls.
- Move Anthropic API calls to a separate worker process.
- Use Redis Pub/Sub to relay streamed tokens back to the API server.
- Goal: API server and LLM processing are decoupled.

### Phase 4 — Scale out (Day 4)

- Dockerize all components.
- Write `docker-compose.yml` with multiple API and worker replicas.
- Configure Nginx as a load balancer with WebSocket support.
- Add per-user rate limiting and queue backpressure.
- Goal: demonstrate horizontal scaling with `docker compose up --scale api=4 --scale worker=3`.

### Phase 5 — Polish for demo (Day 5)

- Simple React frontend with streaming chat UI.
- Health check endpoint for Nginx upstream monitoring.
- Basic load test with `locust` or `k6` to show it handles 10k connections.
- Goal: a demo you can show in an interview with real metrics.

---

## Key Dependencies

```txt
# api/requirements.txt
fastapi==0.115.*
uvicorn[standard]==0.34.*
anthropic==0.52.*
asyncpg==0.30.*
sqlalchemy[asyncio]==2.0.*
redis[hiredis]==5.2.*
pydantic==2.10.*
httpx==0.28.*

# worker/requirements.txt
anthropic==0.52.*
asyncpg==0.30.*
redis[hiredis]==5.2.*
sqlalchemy[asyncio]==2.0.*
```

---

## Summary: Why This Architecture Scales

| Challenge | Solution |
|---|---|
| 10k simultaneous connections | Async I/O (FastAPI/Uvicorn) + WebSockets |
| Server crash loses user data | Stateless servers + Redis/Postgres |
| LLM API rate limits | Message queue buffers requests, workers self-regulate |
| Single server maxes out | Horizontal scaling: add more API/worker replicas |
| User waits 10s for response | Token streaming via Pub/Sub + WebSocket |
| One user spams the system | Per-user rate limiting + queue backpressure |
