"""Hybrid retrieval: BM25 (implemented from scratch) + optional dense embeddings.

BM25 keeps the project dependency-light and fully offline. If
sentence-transformers is installed, dense cosine scores are blended in
(weight configurable via FINSIGHT_DENSE_WEIGHT) for hybrid retrieval.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

from finsight import config

_TOKEN_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS = frozenset(
    """a an and are as at be by for from has have in is it its of on or that the
    this to was were will with we our their""".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


@dataclass
class RetrievedChunk:
    chunk: dict          # row from DocumentStore.all_chunks()
    score: float


class BM25:
    """Okapi BM25 over a list of token lists."""

    def __init__(self, corpus_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_freqs = [Counter(toks) for toks in corpus_tokens]
        self.doc_lens = [len(toks) for toks in corpus_tokens]
        self.avg_len = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 0.0
        df: Counter = Counter()
        for freqs in self.doc_freqs:
            df.update(freqs.keys())
        n = len(corpus_tokens)
        self.idf = {
            term: math.log(1 + (n - dfi + 0.5) / (dfi + 0.5)) for term, dfi in df.items()
        }

    def scores(self, query_tokens: list[str]) -> list[float]:
        out = []
        for freqs, dl in zip(self.doc_freqs, self.doc_lens):
            s = 0.0
            for term in query_tokens:
                if term not in freqs:
                    continue
                tf = freqs[term]
                denom = tf + self.k1 * (1 - self.b + self.b * dl / (self.avg_len or 1))
                s += self.idf.get(term, 0.0) * tf * (self.k1 + 1) / denom
            out.append(s)
        return out


def _try_dense_encoder():
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore

        return SentenceTransformer(config.EMBEDDING_MODEL)
    except Exception:
        return None


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class Retriever:
    """Builds an in-memory index over the chunk corpus.

    Rebuild after ingesting new documents (cheap: BM25 build is O(corpus)).
    """

    def __init__(self, chunks: list[dict], use_dense: bool = True):
        self.chunks = chunks
        self.bm25 = BM25([tokenize(c["text"]) for c in chunks])
        self.encoder = _try_dense_encoder() if use_dense else None
        self.embeddings = None
        if self.encoder is not None and chunks:
            self.embeddings = self.encoder.encode(
                [c["text"] for c in chunks], normalize_embeddings=True
            )

    @property
    def mode(self) -> str:
        return "hybrid (BM25 + dense)" if self.embeddings is not None else "BM25"

    def retrieve(self, query: str, k: int = config.TOP_K,
                 mmr_lambda: float = config.MMR_LAMBDA, *,
                 symbol: str | None = None) -> list[RetrievedChunk]:
        """Score with BM25 (+dense if available), then MMR-diversify the top-k.

        MMR (maximal marginal relevance) penalises candidates that are highly
        similar to already-selected chunks, so the context window isn't wasted
        on near-duplicates from templated filings.
        """
        tokens = tokenize(query)
        if not tokens or k <= 0:
            return []
        # Scope *before* top-k, even if another company dominates the index.
        allowed = [i for i, c in enumerate(self.chunks)
                   if symbol is None or c.get("symbol") == symbol]
        if not allowed:
            return []
        raw = self.bm25.scores(tokens)
        best_score = max(raw[i] for i in allowed)
        lexical = [s / best_score if best_score else 0.0 for s in raw]
        if self.embeddings is not None:
            q = self.encoder.encode([query], normalize_embeddings=True)[0]
            dense = [max(0.0, float(q @ e)) for e in self.embeddings]
            w = config.DENSE_WEIGHT
            combined = [(1 - w) * l + w * d for l, d in zip(lexical, dense)]
        else:
            combined = lexical

        # MMR over a candidate pool larger than k
        pool = sorted((i for i in allowed if combined[i] > 0),
                      key=combined.__getitem__, reverse=True)[:k * 4]
        token_sets = {i: set(tokenize(self.chunks[i]["text"])) for i in pool}
        selected: list[int] = []
        while pool and len(selected) < k:
            best, best_val = None, -1e18
            for i in pool:
                redundancy = max(
                    (_jaccard(token_sets[i], token_sets[j]) for j in selected), default=0.0
                )
                val = mmr_lambda * combined[i] - (1 - mmr_lambda) * redundancy
                if val > best_val:
                    best, best_val = i, val
            selected.append(best)
            pool.remove(best)
        return [RetrievedChunk(chunk=self.chunks[i], score=combined[i]) for i in selected]
