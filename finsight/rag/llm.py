"""Claude-powered cited Q&A and summarization, with a keyless extractive fallback.

Retrieved chunks are passed as `document` content blocks with citations
enabled, so the API returns real, verifiable citations (cited_text +
document_index) rather than free-text "[source]" strings the model made up.
"""

from dataclasses import dataclass, field

from finsight import config
from finsight.rag.retriever import RetrievedChunk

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
            key = (c.document_index, c.cited_text)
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
        text="".join(parts).strip(), citations=citations, grounded=bool(citations), model=response.model
    )


def _extractive_fallback(query: str, retrieved: list[RetrievedChunk], reason: str) -> GroundedAnswer:
    lines = [
        f"(LLM unavailable — {reason}. Showing top retrieved passages instead.)",
        "",
    ]
    citations = []
    for i, r in enumerate(retrieved, 1):
        excerpt = r.chunk["text"][:400].strip()
        lines.append(f"[{i}] {r.chunk['doc_name']} (score {r.score:.2f}):\n{excerpt}\n")
        citations.append(Citation(index=i, doc_title=r.chunk["doc_name"], cited_text=excerpt[:200]))
    return GroundedAnswer(text="\n".join(lines), citations=citations, grounded=False)


def _run(prompt_text: str, retrieved: list[RetrievedChunk], query: str) -> GroundedAnswer:
    if not retrieved:
        return GroundedAnswer(text="No matching passages found. Check the question or ingest relevant filings.", grounded=False)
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
        answer = _collect(response, retrieved)
        if not answer.citations:
            return _extractive_fallback(query, retrieved, "response had no citations")
        return answer
    except ImportError:
        return _extractive_fallback(query, retrieved, "anthropic SDK not installed")
    except Exception as e:  # auth errors, network, etc. — degrade, don't crash
        msg = str(e).lower()
        if "authentication" in msg or "api_key" in msg or "auth_token" in msg:
            reason = "no API key configured (set ANTHROPIC_API_KEY)"
        else:
            reason = type(e).__name__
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
