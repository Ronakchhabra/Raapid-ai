"""Answer nodes: schema-enforced generation, validation, repair, and server-side assembly."""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agent import confidence as scoring
from app.agent.deps import AgentDeps
from app.agent.nodes.gather import location
from app.agent.nodes.guard import format_history
from app.agent.state import AgentState
from app.agent.validate import claim_errors, looked_up_codes, markers, validate_draft
from app.retrieval.retriever import RetrievedChunk
from app.schemas.answer import Citation, Claim, Confidence, ImageRef, LLMDraft, SuggestedCode
from app.skills import load_skill

SNIPPET_CHARS = 700
NO_ANSWER = "A verifiable answer could not be produced from the documents. Please have a person review the sources."
REFUSAL = "I can't answer this from the ingested documents."


def _safe(text: str) -> str:
    """Stop document text from closing the delimiter that marks it as data."""
    return text.replace("</document", "< /document").replace("</tool_result", "< /tool_result")


def _attribute(value: str) -> str:
    return value.replace('"', "'").replace(">", "/").replace("<", "")


def build_request(state: AgentState) -> str:
    parts = []
    if context := format_history(state.get("summary", ""), state.get("history", [])):
        parts.append(f"CONVERSATION SO FAR (for understanding only, not evidence)\n{context}")
    parts.append(f"QUESTION\n{state['effective_message']}")
    if state["standalone_query"] != state["effective_message"]:
        parts.append(f"Standalone form of the question: {state['standalone_query']}")
    documents = []
    for label, chunk in state["retrieved"].items():
        where = _attribute(location(chunk))
        low = f' ocr_confidence="{chunk["ocr_confidence"]}"' if chunk.get("ocr_confidence") else ""
        documents.append(
            f'<document id="{label}" source="{_attribute(chunk["doc_name"])}" location="{where}" '
            f'type="{chunk["modality"]}"{low}>\n{_safe(chunk["text"])}\n</document>'
        )
    parts.append("CONTEXT\n" + "\n".join(documents))
    if state.get("tool_data"):
        results = [
            f'<tool_result tool="{t["tool"]}">\n{_safe(json.dumps(t["data"]))}\n</tool_result>'
            for t in state["tool_data"]
        ]
        parts.append("TOOL RESULTS\n" + "\n".join(results))
    return "\n\n".join(parts)


def _messages(state: AgentState) -> list:
    return [
        SystemMessage(load_skill(f"answer-{state['prompt_version']}").instructions),
        HumanMessage(build_request(state)),
    ]


def _draft_update(parsed: LLMDraft | None, raw: str, error: str | None) -> dict:
    return {
        "draft": parsed.model_dump() if parsed else None,
        "raw_draft": raw,
        "validation_errors": [f"The reply did not match the schema. {error}"] if error else [],
    }


def make_generate(deps: AgentDeps):
    async def generate(state: AgentState) -> dict:
        return _draft_update(*await deps.structured(LLMDraft, _messages(state)))

    return generate


def _chunks(state: AgentState) -> dict[str, RetrievedChunk]:
    return {label: RetrievedChunk(**c) for label, c in state["retrieved"].items()}


def validate(state: AgentState) -> dict:
    if state["draft"] is None:
        return {}  # the parse error is already recorded
    return {"validation_errors": validate_draft(LLMDraft(**state["draft"]), _chunks(state), state.get("tool_data", []))}


def make_repair(deps: AgentDeps):
    async def repair(state: AgentState) -> dict:
        errors = "\n".join(f"- {e}" for e in state["validation_errors"])
        messages = [
            *_messages(state),
            AIMessage(state.get("raw_draft") or "(empty reply)"),
            HumanMessage(f"{load_skill('repair-answer').instructions}\n{errors}"),
        ]
        update = _draft_update(*await deps.structured(LLMDraft, messages))
        return {**update, "repair_attempts": state.get("repair_attempts", 0) + 1}

    return repair


def make_after_validate(deps: AgentDeps):
    def after_validate(state: AgentState) -> str:
        retry = state["validation_errors"] and state.get("repair_attempts", 0) < deps.settings.max_repair_attempts
        return "repair" if retry else "finalize"

    return after_validate


def _citation(label: str, chunk: RetrievedChunk) -> Citation:
    return Citation(
        id=label,
        chunk_id=chunk.chunk_id,
        doc_id=chunk.doc_id,
        doc_name=chunk.doc_name,
        page=chunk.page,
        sheet=chunk.sheet,
        section=chunk.section,
        modality=chunk.modality,
        snippet=chunk.text[:SNIPPET_CHARS],
        image_url=chunk.image_url,
    )


def _result(state: AgentState, **fields) -> dict:
    return {"result": {"tool_calls": state.get("tool_calls", []), "phi": state["phi"], **fields}}


def finalize(state: AgentState) -> dict:
    """The server, not the model, assembles citations, images, codes, confidence and review flags."""
    chunks = _chunks(state)
    draft = LLMDraft(**state["draft"]) if state["draft"] else None
    unresolved = bool(state["validation_errors"])
    claims: list[Claim] = draft.claims if draft else []
    verified = [c for c in claims if not claim_errors(c, chunks)]
    dropped = len(claims) - len(verified)
    codes = looked_up_codes(state.get("tool_data", []))

    if unresolved:
        # Keep only what was verified; the model's free text may contain the unsupported part.
        status = "needs_review"
        answer = "\n".join(f"- {c.statement} {''.join(f'[{i}]' for i in c.citation_ids)}" for c in verified)
        answer = answer or NO_ANSWER
    else:
        status, answer = draft.status, draft.answer_markdown
    refused = status == "refused"
    if refused:
        verified = []

    cited = markers(answer) + [i for c in verified for i in c.citation_ids]
    citations = [_citation(label, chunks[label]) for label in dict.fromkeys(cited) if label in chunks]
    suggested = [
        SuggestedCode(
            code=code,
            description=codes[code],
            evidence_citation_ids=sorted({i for c in verified if code in c.statement for i in c.citation_ids}),
        )
        for code in dict.fromkeys(draft.suggested_codes if draft and not refused else [])
        if code in codes
    ]
    statuses = [r["status"] for r in state.get("tool_calls", [])]
    top = max((c.rerank_score if c.rerank_score is not None else 0.5 for c in chunks.values()), default=0.0)
    confidence = scoring.compute(
        top, len(claims), len(claims) - dropped, draft.self_confidence if draft else "low", statuses
    )
    if unresolved:
        confidence = Confidence(
            score=min(confidence.score, 0.4), level="low", reasons=[*confidence.reasons, "validation failed"]
        )
    reasons = scoring.review_reasons(
        confidence,
        dropped,
        unresolved,
        state["phi"]["action"],
        any(chunks[c.id].ocr_confidence == "low" for c in citations),
        bool(suggested),
        any(s != "ok" for s in statuses),
    )
    images = [ImageRef(citation_id=c.id, image_url=c.image_url, caption=c.snippet) for c in citations if c.image_url]
    return _result(
        state,
        status=status,
        answer=answer,
        claims=[c.model_dump() for c in verified],
        citations=[c.model_dump() for c in citations],
        images=[i.model_dump() for i in images],
        suggested_codes=[s.model_dump() for s in suggested],
        confidence=confidence.model_dump(),
        missing_information=draft.missing_information if draft else [],
        refusal_reason=draft.refusal_reason if draft and refused else None,
        needs_human_review=bool(reasons),
        review_reasons=reasons,
    )


def refuse(state: AgentState) -> dict:
    """No passage cleared the relevance threshold, so no answer is generated at all."""
    failed = any(r["status"] != "ok" for r in state.get("tool_calls", []))
    reasons = ["no supporting evidence was found"] + (["a tool call failed"] if failed else [])
    return _result(
        state,
        status="refused",
        answer=REFUSAL,
        confidence=Confidence(score=0.0, level="low", reasons=reasons).model_dump(),
        missing_information=[f"No passage in the ingested documents supports: {state['standalone_query']}"],
        refusal_reason="No relevant passage was found in the ingested documents.",
        needs_human_review=True,
        review_reasons=reasons,
    )
