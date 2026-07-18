"""Paragraph-aware text chunking.

Splits a document into overlapping chunks that respect paragraph boundaries
where possible, so retrieved chunks read as coherent passages rather than
mid-sentence fragments.
"""

from dataclasses import dataclass

from finsight import config


@dataclass
class Chunk:
    doc_id: int
    seq: int
    text: str
    chunk_id: int | None = None  # assigned by the store on insert


def _split_paragraphs(text: str) -> list[str]:
    paras = [p.strip() for p in text.replace("\r\n", "\n").split("\n\n")]
    return [p for p in paras if p]


def chunk_text(
    text: str,
    doc_id: int = 0,
    chunk_size: int = config.CHUNK_SIZE,
    overlap: int = config.CHUNK_OVERLAP,
) -> list[Chunk]:
    """Greedily pack paragraphs into chunks of ~chunk_size characters.

    Oversized paragraphs are hard-split with `overlap` characters of carryover
    so no content is lost at boundaries.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    pieces: list[str] = []
    for para in _split_paragraphs(text):
        if len(para) <= chunk_size:
            pieces.append(para)
        else:
            start = 0
            while start < len(para):
                pieces.append(para[start : start + chunk_size])
                if start + chunk_size >= len(para):
                    break
                start += chunk_size - overlap

    chunks: list[Chunk] = []
    current: list[str] = []
    current_len = 0
    for piece in pieces:
        if current and current_len + len(piece) + 2 > chunk_size:
            chunks.append(Chunk(doc_id=doc_id, seq=len(chunks), text="\n\n".join(current)))
            current, current_len = [], 0
        current.append(piece)
        current_len += len(piece) + 2
    if current:
        chunks.append(Chunk(doc_id=doc_id, seq=len(chunks), text="\n\n".join(current)))
    return chunks
