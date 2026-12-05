"""Sessions and chat, including the PHI interrupt and resume."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import StreamingResponse

from app.agent.graph import TurnOutcome
from app.api.deps import AnyServices, GeminiServices
from app.api.stream import ndjson
from app.memory.session_store import Session, Turn, thread_id
from app.schemas.answer import GroundedAnswer
from app.schemas.api import ChatRequest, InterruptResponse, ResumeRequest, SessionResponse
from app.services import Services

router = APIRouter(prefix="/api", tags=["chat"])


async def _session(services: Services, session_id: str) -> Session:
    session = await services.sessions.get(session_id)
    if session is None:
        raise HTTPException(404, "This session has ended or expired. Start a new one.")
    return session


async def _reply(
    services: Services, session: Session, turn_id: str, mode: str, outcome: TurnOutcome
) -> GroundedAnswer | InterruptResponse:
    if outcome.review is not None:
        session.pending[turn_id] = mode
        return InterruptResponse(turn_id=turn_id, review=outcome.review)
    answer = outcome.answer
    if answer.status != "cancelled":
        documents = sorted({c.doc_name for c in answer.citations})
        await services.sessions.append(session.session_id, Turn(outcome.effective_message, answer.answer, documents))
    return answer


@router.post("/session", response_model=SessionResponse)
async def create_session(services: AnyServices) -> SessionResponse:
    session = await services.sessions.create()
    return SessionResponse(session_id=session.session_id, ttl_minutes=services.settings.session_ttl_minutes)


@router.delete("/session/{session_id}", status_code=204)
async def delete_session(session_id: str, services: AnyServices) -> Response:
    await services.sessions.delete(session_id)
    return Response(status_code=204)


@router.post("/session/{session_id}/end", status_code=204)
async def end_session(session_id: str, services: AnyServices) -> Response:
    """Same as DELETE, for `navigator.sendBeacon`, which can only send POST."""
    await services.sessions.delete(session_id)
    return Response(status_code=204)


async def _chat(services: Services, session: Session, body: ChatRequest) -> GroundedAnswer | InterruptResponse:
    # A new message abandons any PHI question that was never answered.
    for stale in list(session.pending):
        services.runner.delete_thread(thread_id(session.session_id, stale))
        del session.pending[stale]
    turn_id = uuid.uuid4().hex[:12]
    outcome = await services.runner.run(
        thread_id(session.session_id, turn_id),
        body.message,
        session_id=session.session_id,
        history=[t.as_dict() for t in session.turns],
        summary=session.summary,
        mode=body.retrieval_mode,
    )
    return await _reply(services, session, turn_id, body.retrieval_mode, outcome)


def _claim_review(session: Session, turn_id: str) -> str:
    mode = session.pending.pop(turn_id, None)  # popped first, so a decision is applied only once
    if mode is None:
        raise HTTPException(409, "There is no pending review for this turn.")
    return mode


async def _resume(
    services: Services, session: Session, body: ResumeRequest, mode: str
) -> GroundedAnswer | InterruptResponse:
    outcome = await services.runner.resume(thread_id(session.session_id, body.turn_id), body.decision, mode)
    return await _reply(services, session, body.turn_id, mode, outcome)


@router.post("/chat", response_model=GroundedAnswer | InterruptResponse)
async def chat(body: ChatRequest, services: GeminiServices) -> GroundedAnswer | InterruptResponse:
    return await _chat(services, await _session(services, body.session_id), body)


@router.post("/chat/resume", response_model=GroundedAnswer | InterruptResponse)
async def resume(body: ResumeRequest, services: GeminiServices) -> GroundedAnswer | InterruptResponse:
    session = await _session(services, body.session_id)
    return await _resume(services, session, body, _claim_review(session, body.turn_id))


@router.post("/chat/stream")
async def chat_stream(body: ChatRequest, services: GeminiServices) -> StreamingResponse:
    session = await _session(services, body.session_id)  # a bad session is still a plain HTTP error
    return ndjson(lambda: _chat(services, session, body))


@router.post("/chat/resume/stream")
async def resume_stream(body: ResumeRequest, services: GeminiServices) -> StreamingResponse:
    session = await _session(services, body.session_id)
    mode = _claim_review(session, body.turn_id)
    return ndjson(lambda: _resume(services, session, body, mode))
