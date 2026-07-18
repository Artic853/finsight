"""Anomaly-explanation agent: the bridge between the two pipelines.

When the stream flags an anomaly (e.g. a volume spike in ACME), this agent
retrieves relevant passages from ingested filings for that company and asks
the LLM for a short, cited hypothesis about what fundamentals could relate to
the move. Falls back to raw retrieved excerpts when no API key is available.
"""

from finsight import config
from finsight.rag import llm
from finsight.rag.retriever import Retriever
from finsight.stream.anomaly import Anomaly


def _query_for(anomaly: Anomaly) -> str:
    direction = "surge" if anomaly.value >= 0 else "drop"
    if anomaly.kind == "volume_spike":
        return f"{anomaly.symbol} trading volume outlook guidance risks results"
    return f"{anomaly.symbol} earnings results guidance risk factors {direction}"


def explain_anomaly(anomaly: Anomaly, retriever: Retriever) -> llm.GroundedAnswer:
    retrieved = retriever.retrieve(_query_for(anomaly), k=config.TOP_K)
    # prefer chunks tagged with the anomaly's symbol when available
    tagged = [r for r in retrieved if r.chunk.get("symbol") == anomaly.symbol]
    if tagged:
        retrieved = tagged + [r for r in retrieved if r not in tagged]
        retrieved = retrieved[: config.TOP_K]

    detail = (
        f"{anomaly.kind.replace('_', ' ')} on {anomaly.symbol}: "
        f"value={anomaly.value}, z-score={anomaly.zscore}, price={anomaly.price}"
    )
    prompt = (
        f"A live market monitor flagged this anomaly: {detail}. "
        "Based only on the filing excerpts above, list 2-3 plausible fundamental "
        "factors an analyst should check (guidance, results, risks mentioned in the "
        "filings). Do not claim a causal link — frame as hypotheses to investigate."
    )
    return llm._run(prompt, retrieved, prompt)
