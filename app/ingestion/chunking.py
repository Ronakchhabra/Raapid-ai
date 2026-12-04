"""Hybrid chunking (spec 6.4): structure -> semantic breakpoints -> sentence overlap -> contextual header."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import tiktoken

from app.config import Settings
from app.ingestion.elements import Element, ElementType

SentenceEmbedder = Callable[[list[str]], list[np.ndarray]]
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])|\n+")
_WINDOW = 2  # sentences on each side when measuring the distance across a candidate breakpoint
_ATOMIC = (ElementType.TABLE, ElementType.IMAGE)


@lru_cache
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_encoding().encode(text, disallowed_special=()))


@dataclass
class Chunk:
    display_text: str
    embed_text: str  # display text prefixed with the contextual header
    doc_id: str
    doc_name: str
    file_type: str
    modality: str  # text | table | image | ocr | notes
    chunk_index: int
    token_count: int
    page: int | None
    sheet: str | None
    section_path: list[str]
    image_path: str | None
    ocr_confidence: str | None


def split_sentences(text: str, max_tokens: int) -> list[str]:
    out: list[str] = []
    for sentence in (s.strip() for s in _SENTENCE_END.split(text) if s and s.strip()):
        if count_tokens(sentence) <= max_tokens:
            out.append(sentence)
            continue
        current: list[str] = []  # a run-on with no punctuation: cut on word boundaries
        for word in sentence.split():
            if current and count_tokens(" ".join([*current, word])) > max_tokens:
                out.append(" ".join(current))
                current = []
            current.append(word)
        if current:
            out.append(" ".join(current))
    return out


def _breakpoints(sentences: list[str], embed: SentenceEmbedder, percentile: float) -> set[int]:
    """Indices i where a semantic break falls before sentence i."""
    if len(sentences) < 3:
        return set()
    vectors = np.array(embed(sentences), dtype=float)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    distances = []
    for i in range(1, len(sentences)):
        left = vectors[max(0, i - _WINDOW) : i].mean(axis=0)
        right = vectors[i : i + _WINDOW].mean(axis=0)
        distances.append(1 - float(left @ right / (np.linalg.norm(left) * np.linalg.norm(right))))
    threshold = np.percentile(distances, percentile)
    return {i for i, d in enumerate(distances, start=1) if d >= threshold}


def semantic_split(text: str, embed: SentenceEmbedder, settings: Settings) -> list[list[str]]:
    limit = settings.chunk_max_tokens - settings.chunk_overlap_tokens  # leaves room for the overlap
    sentences = split_sentences(text, limit)
    breaks = _breakpoints(sentences, embed, settings.semantic_breakpoint_pctl)
    groups: list[list[str]] = [[]]
    size = 0
    for i, sentence in enumerate(sentences):
        tokens = count_tokens(sentence)
        at_break = (i in breaks or size >= settings.chunk_target_tokens) and size >= settings.chunk_min_tokens
        if groups[-1] and (at_break or size + tokens > limit):
            groups.append([])
            size = 0
        groups[-1].append(sentence)
        size += tokens
    # A short tail joins its neighbour when the pair still fits.
    if len(groups) > 1 and count_tokens(" ".join(groups[-1])) < settings.chunk_min_tokens:
        if count_tokens(" ".join(groups[-2] + groups[-1])) <= limit:
            groups[-2:] = [groups[-2] + groups[-1]]
    return groups


def overlap_tail(sentences: list[str], budget: int) -> list[str]:
    tail: list[str] = []
    for sentence in reversed(sentences):
        if count_tokens(" ".join([sentence, *tail])) > budget:
            break
        tail.insert(0, sentence)
    return tail


def split_table(markdown: str, max_tokens: int) -> list[str]:
    """Split an oversized markdown table into row groups, repeating the header on each."""
    if count_tokens(markdown) <= max_tokens:
        return [markdown]
    lines = markdown.splitlines()
    header, rows = lines[:2], lines[2:]
    parts: list[list[str]] = [[]]
    for row in rows:
        if parts[-1] and count_tokens("\n".join(header + parts[-1] + [row])) > max_tokens:
            parts.append([])
        parts[-1].append(row)
    return ["\n".join(header + part) for part in parts if part]


def contextual_header(element: Element) -> str:
    parts = [element.doc_name]
    if element.section_path:
        parts.append(" > ".join(element.section_path))
    if element.page:
        parts.append(f"{'slide' if element.file_type == 'pptx' else 'p.'} {element.page}")
    return f"[{' | '.join(parts)}]"


def _sections(elements: list[Element]) -> list[list[Element]]:
    """Structure pass: tables and images stand alone; adjacent text of one section is grouped."""
    groups: list[list[Element]] = []
    previous = None
    for element in elements:
        if element.type == ElementType.HEADING:
            previous = None
            continue
        key = (element.type, element.page, element.sheet, tuple(element.section_path))
        if element.type not in _ATOMIC and key == previous:
            groups[-1].append(element)
        else:
            groups.append([element])
        previous = None if element.type in _ATOMIC else key
    return groups


def chunk_elements(elements: list[Element], embed: SentenceEmbedder, settings: Settings) -> list[Chunk]:
    chunks: list[Chunk] = []

    def emit(first: Element, text: str) -> None:
        chunks.append(
            Chunk(
                display_text=text,
                embed_text=f"{contextual_header(first)}\n{text}",
                doc_id=first.doc_id,
                doc_name=first.doc_name,
                file_type=first.file_type,
                modality=first.type.value,
                chunk_index=len(chunks),
                token_count=count_tokens(text),
                page=first.page,
                sheet=first.sheet,
                section_path=first.section_path,
                image_path=first.image_path,
                ocr_confidence=first.meta.get("ocr_confidence"),
            )
        )

    for group in _sections(elements):
        first = group[0]
        text = "\n".join(e.text for e in group).strip()
        if not text:
            continue
        if first.type == ElementType.TABLE:
            for part in split_table(text, settings.chunk_max_tokens):
                emit(first, part)
        elif first.type == ElementType.IMAGE or count_tokens(text) <= settings.chunk_target_tokens:
            emit(first, text)
        else:
            previous: list[str] = []  # overlap never crosses a section: reset for every group
            for sentences in semantic_split(text, embed, settings):
                emit(first, " ".join(overlap_tail(previous, settings.chunk_overlap_tokens) + sentences))
                previous = sentences
    return chunks
