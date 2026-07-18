"""Retrieval-accuracy evaluation harness.

Generates synthetic queries from the corpus itself (a distinctive sentence per
chunk) and measures whether the retriever returns the source chunk in its
top-k results — recall@k. This yields the measurable number behind
"achieved X% retrieval accuracy" without needing labeled data or an LLM.
"""

import random
import re
from dataclasses import dataclass

from finsight.rag.retriever import Retriever, tokenize

_SENT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass
class EvalResult:
    queries: int
    recall_at_1: float
    recall_at_3: float
    recall_at_5: float
    mrr: float


def _query_for_chunk(text: str, rng: random.Random) -> str | None:
    """Pick a mid-length sentence and drop some words to simulate a real query."""
    sentences = [s.strip() for s in _SENT_RE.split(text) if 60 <= len(s.strip()) <= 300]
    if not sentences:
        return None
    sent = rng.choice(sentences)
    words = tokenize(sent)
    if len(words) < 6:
        return None
    keep = max(5, int(len(words) * 0.6))
    return " ".join(rng.sample(words, keep))


def evaluate_retriever(retriever: Retriever, sample: int = 100, seed: int = 42) -> EvalResult:
    rng = random.Random(seed)
    chunks = retriever.chunks
    if not chunks:
        return EvalResult(0, 0.0, 0.0, 0.0, 0.0)

    indices = list(range(len(chunks)))
    rng.shuffle(indices)

    hits1 = hits3 = hits5 = 0
    rr_sum = 0.0
    n = 0
    for i in indices:
        if n >= sample:
            break
        query = _query_for_chunk(chunks[i]["text"], rng)
        if query is None:
            continue
        n += 1
        results = retriever.retrieve(query, k=5)
        target_id = chunks[i]["id"]
        rank = next(
            (pos + 1 for pos, r in enumerate(results) if r.chunk["id"] == target_id), None
        )
        if rank is not None:
            rr_sum += 1.0 / rank
            hits5 += 1
            if rank <= 3:
                hits3 += 1
            if rank == 1:
                hits1 += 1

    if n == 0:
        return EvalResult(0, 0.0, 0.0, 0.0, 0.0)
    return EvalResult(
        queries=n,
        recall_at_1=hits1 / n,
        recall_at_3=hits3 / n,
        recall_at_5=hits5 / n,
        mrr=rr_sum / n,
    )
