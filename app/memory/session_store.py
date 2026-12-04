"""In-process session memory: a sliding window plus a rolling summary, with TTL expiry. Nothing is persisted."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.config import Settings
from app.ingestion.chunking import count_tokens

log = logging.getLogger(__name__)
SWEEP_INTERVAL_S = 60

# (current summary, turn that fell out of the window) -> new summary
Summarizer = Callable[[str, "Turn"], Awaitable[str]]


@dataclass
class Turn:
    user: str
    assistant: str
    documents: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"user": self.user, "assistant": self.assistant, "documents": self.documents}


@dataclass
class Session:
    session_id: str
    created_at: float
    last_seen: float
    turns: list[Turn] = field(default_factory=list)
    summary: str = ""
    pending: dict[str, str] = field(default_factory=dict)  # turn id -> retrieval mode, awaiting a PHI decision


def thread_id(session_id: str, turn_id: str) -> str:
    return f"{session_id}:{turn_id}"


def cap_tokens(text: str, limit: int) -> str:
    words = text.split()
    while words and count_tokens(" ".join(words)) > limit:
        words = words[: int(len(words) * 0.9)]
    return " ".join(words)


class SessionStore:
    def __init__(
        self,
        settings: Settings,
        summarizer: Summarizer,
        on_delete_thread: Callable[[str], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings, self.summarizer, self.on_delete_thread, self.clock = (
            settings,
            summarizer,
            on_delete_thread,
            clock,
        )
        self._sessions: dict[str, Session] = {}
        self._lock = asyncio.Lock()

    async def create(self) -> Session:
        async with self._lock:
            now = self.clock()
            session = Session(uuid.uuid4().hex, now, now)
            self._sessions[session.session_id] = session
            return session

    async def get(self, session_id: str) -> Session | None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                session.last_seen = self.clock()
            return session

    async def append(self, session_id: str, turn: Turn) -> None:
        session = await self.get(session_id)
        if session is None:
            return
        session.turns.append(turn)
        while len(session.turns) > self.settings.memory_window_turns:
            oldest = session.turns.pop(0)
            try:
                summary = await self.summarizer(session.summary, oldest)
            except Exception:
                log.warning("summary update failed; keeping a plain digest", exc_info=True)
                summary = f"{session.summary} Earlier question: {oldest.user}"
            session.summary = cap_tokens(summary, self.settings.memory_summary_max_tokens)

    async def delete(self, session_id: str) -> bool:
        async with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            return False
        for turn_id in session.pending:
            self.on_delete_thread(thread_id(session_id, turn_id))
        return True

    async def sweep(self) -> int:
        cutoff = self.clock() - self.settings.session_ttl_minutes * 60
        async with self._lock:
            expired = [s.session_id for s in self._sessions.values() if s.last_seen < cutoff]
        for session_id in expired:
            await self.delete(session_id)
        return len(expired)

    async def run_sweeper(self) -> None:
        while True:
            await asyncio.sleep(SWEEP_INTERVAL_S)
            if removed := await self.sweep():
                log.info("expired sessions removed", extra={"sessions": removed})
