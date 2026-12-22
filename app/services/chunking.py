"""Sentence-aware text chunking with overlap. Chunks never span pages, so page numbers
attached to a chunk are always accurate."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .extraction import Segment

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")


@dataclass
class Chunk:
    index: int
    page: int | None
    text: str


def _units(paragraph: str, size: int) -> list[str]:
    """Split a paragraph into sentence-sized units no longer than `size`."""
    out: list[str] = []
    for sentence in _SENTENCE.split(paragraph):
        sentence = sentence.strip()
        while len(sentence) > size:
            cut = sentence.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            out.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            out.append(sentence)
    return out


def _join(units: list[tuple[str, bool]]) -> str:
    """Join units with a space, or a blank line where a new paragraph starts."""
    parts: list[str] = []
    for i, (text, new_para) in enumerate(units):
        if i:
            parts.append("\n\n" if new_para else " ")
        parts.append(text)
    return "".join(parts)


def chunk_text(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    if size < 100:
        raise ValueError("chunk size too small")
    overlap = max(0, min(overlap, size // 2))
    units: list[tuple[str, bool]] = []
    for paragraph in re.split(r"\n{2,}", text):
        paragraph = paragraph.strip()
        if paragraph:
            for k, u in enumerate(_units(paragraph, size)):
                units.append((u, k == 0))
    chunks: list[str] = []
    current: list[tuple[str, bool]] = []
    for unit in units:
        if current and len(_join(current + [unit])) > size:
            chunks.append(_join(current))
            carry: list[tuple[str, bool]] = []
            for prev in reversed(current):  # trailing sentences become the overlap
                if len(_join([prev] + carry)) > overlap:
                    break
                carry.insert(0, prev)
            current = carry
            while current and len(_join(current + [unit])) > size:
                current.pop(0)
        current.append(unit)
    if current:
        tail = _join(current)
        if not chunks or tail != chunks[-1]:
            chunks.append(tail)
    return chunks


def chunk_segments(segments: list[Segment], size: int, overlap: int) -> list[Chunk]:
    result: list[Chunk] = []
    for seg in segments:
        for text in chunk_text(seg.text, size, overlap):
            if len(text.strip()) >= 20 or len(segments) == 1:
                result.append(Chunk(len(result), seg.page, text))
    return result
