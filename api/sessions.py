"""In-memory session store for Phase 1.

Deliberately non-scalable — will be replaced by Redis + Postgres in Phase 2.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class Message:
    role: str  # "user" | "assistant"
    content: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class Session:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    messages: list[Message] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def create(self) -> Session:
        session = Session()
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def add_message(self, session_id: str, role: str, content: str) -> Message | None:
        session = self.get(session_id)
        if session is None:
            return None
        msg = Message(role=role, content=content)
        session.messages.append(msg)
        return msg

    def get_history(self, session_id: str) -> list[dict[str, str]]:
        """Return message history in Anthropic API format."""
        session = self.get(session_id)
        if session is None:
            return []
        return [{"role": m.role, "content": m.content} for m in session.messages]


store = SessionStore()
