Proof of Concept building a scalable chat app from scratch.  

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