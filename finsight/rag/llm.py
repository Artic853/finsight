"""Claude-powered cited Q&A and summarization, with a keyless extractive fallback.

Retrieved chunks are passed as `document` content blocks with citations
enabled, so the API returns real, verifiable citations (cited_text +
document_index) rather than free-text "[source]" strings the model made up.
"""

import os
import re
from dataclasses import dataclass, field

from finsight import config
from finsight.rag.retriever import RetrievedChunk, tokenize

SYSTEM_PROMPT = (
    "You are a financial research analyst. Answer strictly from the provided "
    "filing excerpts. If the excerpts do not contain the answer, say so plainly. "
    "Be precise with figures, periods, and units. Keep answers concise."
)


@dataclass
class Citation:
    index: int          # 1-based marker used in the answer text
    doc_title: str
    cited_text: str


@dataclass
class GroundedAnswer:
    text: str
    citations: list[Citation] = field(default_factory=list)
    grounded: bool = True   # False => extractive fallback (no LLM)
    model: str = ""


def _client():
    import anthropic

    return anthropic.Anthropic()


def _document_blocks(retrieved: list[RetrievedChunk]) -> list[dict]:
    blocks = []
    for r in retrieved:
        title = f"{r.chunk['doc_name']} — chunk {r.chunk['seq'] + 1}"
        blocks.append(
            {
                "type": "document",
                "source": {"type": "text", "media_type": "text/plain", "data": r.chunk["text"]},
                "title": title,
                "citations": {"enabled": True},
            }
        )
    return blocks


def _collect(response, retrieved: list[RetrievedChunk]) -> GroundedAnswer:
    """Flatten cited text blocks into answer text with [n] markers."""
    parts: list[str] = []
    citations: list[Citation] = []
    seen: dict[tuple, int] = {}
    for block in response.content:
        if block.type != "text":
            continue
        parts.append(block.text)
        for c in getattr(block, "citations", None) or []:
            key = (c.document_index, c.cited_text[:80])
            if key not in seen:
                seen[key] = len(citations) + 1
                title = (
                    c.document_title
                    or f"{retrieved[c.document_index].chunk['doc_name']}"
                )
                citations.append(
                    Citation(index=seen[key], doc_title=title, cited_text=c.cited_text.strip())
                )
            parts.append(f"[{seen[key]}]")
    return GroundedAnswer(
        text="".join(parts).strip(), citations=citations, grounded=True, model=response.model
    )


_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _best_span(query: str, text: str, max_sentences: int = 2) -> str:
    """Pick the sentences of `text` that overlap the query most.

    This keeps the keyless path genuinely useful: instead of dumping the first
    400 characters of a chunk, it quotes the part of the filing that actually
    matches the question. The returned string is verbatim from the filing, so
    it is a real quoted span the UI can show beside the [n] marker.
    """
    def clean(s: str) -> str:
        return " ".join(s.split())

    q = set(tokenize(query))
    sentences = [clean(s) for s in _SENT_SPLIT_RE.split(text) if len(s.strip()) > 40]
    if not sentences:
        return clean(text[:400])
    scored = []
    for i, s in enumerate(sentences):
        toks = set(tokenize(s))
        overlap = len(q & toks) / (len(toks) ** 0.5 or 1)
        scored.append((overlap, i, s))
    top = sorted(scored, reverse=True)[:max_sentences]
    if not top or top[0][0] == 0:
        chosen = list(enumerate(sentences[:max_sentences]))
    else:
        chosen = [(i, s) for _, i, s in sorted(top, key=lambda x: x[1])]
    # Join with an ellipsis when the quoted sentences are not adjacent, so the
    # span never implies text that runs together in the filing when it doesn't.
    out = chosen[0][1]
    for (prev_i, _), (i, s) in zip(chosen, chosen[1:]):
        out += (" " if i == prev_i + 1 else " … ") + s
    return out[:600]


def _extractive_fallback(query: str, retrieved: list[RetrievedChunk], reason: str) -> GroundedAnswer:
    """Keyless answer: the highest-scoring verbatim passages, each cited."""
    lines = [
        f"Extractive answer — {reason}. "
        "No text is generated below; every line is quoted verbatim from the "
        "retrieved filings, ranked by retrieval score.",
        "",
    ]
    citations = []
    for i, r in enumerate(retrieved, 1):
        span = _best_span(query, r.chunk["text"])
        lines.append(f"{span} [{i}]")
        lines.append("")
        citations.append(
            Citation(
                index=i,
                doc_title=f"{r.chunk['doc_name']} — chunk {r.chunk['seq'] + 1}",
                cited_text=span,
            )
        )
    return GroundedAnswer(text="\n".join(lines).strip(), citations=citations, grounded=False)


def availability() -> dict:
    """Whether Claude-grounded answering is possible on this host (no API call)."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return {
            "enabled": False,
            "mode": "extractive",
            "reason": "no API key configured on this host",
            "model": "",
        }
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return {
            "enabled": False,
            "mode": "extractive",
            "reason": "anthropic SDK not installed",
            "model": "",
        }
    return {"enabled": True, "mode": "claude", "reason": "", "model": config.MODEL}


def _run(prompt_text: str, retrieved: list[RetrievedChunk], query: str) -> GroundedAnswer:
    if not retrieved:
        return GroundedAnswer(text="No documents ingested yet — nothing to answer from.", grounded=False)
    avail = availability()
    if not avail["enabled"]:
        # Short-circuit: no point building a client we know cannot authenticate.
        return _extractive_fallback(query, retrieved, avail["reason"])
    try:
        client = _client()
        content = _document_blocks(retrieved) + [{"type": "text", "text": prompt_text}]
        with client.messages.stream(
            model=config.MODEL,
            max_tokens=config.MAX_ANSWER_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": content}],
        ) as stream:
            response = stream.get_final_message()
        if response.stop_reason == "refusal":
            return _extractive_fallback(query, retrieved, "request was declined")
        return _collect(response, retrieved)
    except ImportError:
        return _extractive_fallback(query, retrieved, "anthropic SDK not installed")
    except Exception as e:  # auth errors, network, etc. — degrade, don't crash
        msg = str(e).lower()
        if "authentication" in msg or "api_key" in msg or "auth_token" in msg:
            reason = "Anthropic authentication failed (check ANTHROPIC_API_KEY)"
        else:
            reason = type(e).__name__
        return _extractive_fallback(query, retrieved, reason)


def extractive_answer(query: str, retrieved: list[RetrievedChunk], reason: str) -> GroundedAnswer:
    """Public entry point for the keyless path (also used when rate-limited)."""
    if not retrieved:
        return GroundedAnswer(text="No documents ingested yet — nothing to answer from.",
                              grounded=False)
    return _extractive_fallback(query, retrieved, reason)


def answer_question(query: str, retrieved: list[RetrievedChunk]) -> GroundedAnswer:
    return _run(f"Question: {query}", retrieved, query)


def summarize(doc_name: str, retrieved: list[RetrievedChunk]) -> GroundedAnswer:
    prompt = (
        f"Write an executive summary of '{doc_name}' from the excerpts above. "
        "Cover: headline results, key drivers, risks/guidance. Use short bullet points."
    )
    return _run(prompt, retrieved, prompt)


def format_answer(ans: GroundedAnswer) -> str:
    out = [ans.text]
    if ans.citations:
        out.append("\nSources:")
        for c in ans.citations:
            quote = c.cited_text[:160] + ("…" if len(c.cited_text) > 160 else "")
            out.append(f'  [{c.index}] {c.doc_title}: "{quote}"')
    return "\n".join(out)
