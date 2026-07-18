"""End-to-end demo: ingest -> eval -> ask -> stream -> explain.

Run from the project root:  python scripts/demo.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from finsight import config
from finsight.agent import explain_anomaly
from finsight.rag import llm
from finsight.rag.evaluate import evaluate_retriever
from finsight.rag.ingest import ingest_paths
from finsight.rag.retriever import Retriever
from finsight.rag.store import DocumentStore
from finsight.stream.engine import StreamEngine


def main():
    print("=" * 70)
    print("FinSight demo")
    print("=" * 70)

    # 1. Ingest
    print("\n[1/5] Ingesting sample filings...")
    store = DocumentStore()
    for r in ingest_paths([config.PROJECT_ROOT / "data" / "sample_filings"], store):
        print(f"      {r['name']} [{r['symbol']}]: {r['chunks']} chunks")

    # 2. Build retriever + eval
    retriever = Retriever(store.all_chunks())
    print(f"\n[2/5] Retrieval mode: {retriever.mode}")
    ev = evaluate_retriever(retriever, sample=100)
    print(f"      retrieval accuracy over {ev.queries} synthetic queries: "
          f"recall@1={ev.recall_at_1:.0%}  recall@3={ev.recall_at_3:.0%}  "
          f"recall@5={ev.recall_at_5:.0%}  MRR={ev.mrr:.3f}")

    # 3. Cited Q&A
    question = "What net interest margin did ACME Bank report and what is its guidance?"
    print(f"\n[3/5] Q&A: {question}")
    answer = llm.answer_question(question, retriever.retrieve(question))
    print("      " + llm.format_answer(answer).replace("\n", "\n      "))

    # 4. Streaming + anomaly detection
    print("\n[4/5] Streaming ticks for 10s with live anomaly detection...")
    caught = []

    def alert(a):
        caught.append(a)
        print(f"      ALERT {a.kind:<13} {a.symbol:<6} z={a.zscore:>6.2f} price={a.price}")

    engine = StreamEngine(on_anomaly=alert)
    asyncio.run(engine.run(duration=10))
    s = engine.stats()
    print(f"      processed {s['ticks_processed']} ticks "
          f"({s['throughput_per_sec']}/s), {s['anomalies_found']} anomalies")

    # 5. Anomaly explanation (RAG-grounded)
    if caught:
        a = caught[-1]
        print(f"\n[5/5] Explaining {a.kind} on {a.symbol} using filing context...")
        expl = explain_anomaly(a, retriever)
        print("      " + llm.format_answer(expl).replace("\n", "\n      "))
    else:
        print("\n[5/5] No anomalies this run (they're random) — rerun to see explanations.")

    print("\nDone. Try the dashboard next:  python -m finsight.cli serve")


if __name__ == "__main__":
    main()
