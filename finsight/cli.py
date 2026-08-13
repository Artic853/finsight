"""FinSight command-line interface.

Usage:
    python -m finsight.cli ingest data/sample_filings
    python -m finsight.cli ask "What was ACME's net interest margin?"
    python -m finsight.cli summarize acme_bank_q1_fy2026.txt
    python -m finsight.cli eval
    python -m finsight.cli stream --seconds 20
    python -m finsight.cli serve
"""

import argparse
import asyncio
import os

from finsight import config


def _build_retriever():
    from finsight.rag.retriever import Retriever
    from finsight.rag.store import DocumentStore

    store = DocumentStore()
    return Retriever(store.all_chunks())


def cmd_ingest(args):
    from finsight.rag.ingest import ingest_paths
    from finsight.rag.store import DocumentStore

    store = DocumentStore()
    for r in ingest_paths(args.paths, store):
        tag = f" [{r['symbol']}]" if r["symbol"] else ""
        print(f"  ingested {r['name']}{tag}: {r['chunks']} chunks")


def cmd_ask(args):
    from finsight.rag import llm

    retriever = _build_retriever()
    print(f"(retrieval mode: {retriever.mode})\n")
    retrieved = retriever.retrieve(args.question, k=config.TOP_K)
    print(llm.format_answer(llm.answer_question(args.question, retrieved)))


def cmd_summarize(args):
    from finsight.rag import llm
    from finsight.rag.retriever import RetrievedChunk
    from finsight.rag.store import DocumentStore

    store = DocumentStore()
    chunks = store.chunks_for_document(args.document)
    if not chunks:
        names = ", ".join(d["name"] for d in store.documents()) or "(none)"
        print(f"Document not found. Ingested documents: {names}")
        return
    retrieved = [RetrievedChunk(chunk=c, score=1.0) for c in chunks[:12]]
    print(llm.format_answer(llm.summarize(args.document, retrieved)))


def cmd_eval(args):
    from finsight.rag.evaluate import evaluate_retriever

    retriever = _build_retriever()
    print(f"Evaluating retrieval ({retriever.mode}) on {args.sample} synthetic queries...")
    r = evaluate_retriever(retriever, sample=args.sample)
    print(f"  queries:   {r.queries}")
    print(f"  recall@1:  {r.recall_at_1:.1%}")
    print(f"  recall@3:  {r.recall_at_3:.1%}")
    print(f"  recall@5:  {r.recall_at_5:.1%}")
    print(f"  MRR:       {r.mrr:.3f}")


def cmd_stream(args):
    from finsight.stream.engine import StreamEngine, kafka_ticks

    def alert(anomaly):
        print(
            f"  ALERT {anomaly.kind:<13} {anomaly.symbol:<6} "
            f"z={anomaly.zscore:>6.2f}  value={anomaly.value:<12} price={anomaly.price}"
        )

    engine = StreamEngine(on_anomaly=alert)
    ticks = kafka_ticks() if args.kafka else None
    source = f"Kafka ({config.KAFKA_BOOTSTRAP})" if args.kafka else "simulator"
    print(f"Streaming from {source} for {args.seconds}s at ~{config.TICKS_PER_SECOND} ticks/s...")
    asyncio.run(engine.run(ticks=ticks, duration=args.seconds))
    s = engine.stats()
    print(
        f"\nProcessed {s['ticks_processed']} ticks in {s['uptime_sec']}s "
        f"({s['throughput_per_sec']} ticks/s), {s['anomalies_found']} anomalies flagged."
    )


def cmd_bench(args):
    """Measure pipeline capacity: ticks/sec through detection + storage, unthrottled."""
    from finsight.stream.bench import measure_throughput

    n = args.ticks
    print(f"Benchmarking {n:,} ticks through detection + storage...")
    r = measure_throughput(n, db_path=config.DATA_DIR / "bench.db")
    print(f"  {n:,} ticks in {r['elapsed_sec']:.2f}s  ->  {r['ticks_per_sec']:,} ticks/sec")
    print(f"  {r['anomalies']} anomalies flagged")
    print(f"  host: {r['host']}")


def cmd_serve(args):
    import uvicorn

    uvicorn.run("finsight.server.app:app", host=args.host, port=args.port, reload=False)


def main():
    p = argparse.ArgumentParser(prog="finsight", description="FinSight CLI")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("ingest", help="Ingest PDF/TXT/MD filings")
    sp.add_argument("paths", nargs="+")
    sp.set_defaults(func=cmd_ingest)

    sp = sub.add_parser("ask", help="Ask a cited question over ingested filings")
    sp.add_argument("question")
    sp.set_defaults(func=cmd_ask)

    sp = sub.add_parser("summarize", help="Summarize an ingested document by name")
    sp.add_argument("document")
    sp.set_defaults(func=cmd_summarize)

    sp = sub.add_parser("eval", help="Measure retrieval accuracy (recall@k, MRR)")
    sp.add_argument("--sample", type=int, default=100)
    sp.set_defaults(func=cmd_eval)

    sp = sub.add_parser("stream", help="Run the streaming pipeline")
    sp.add_argument("--seconds", type=float, default=15)
    sp.add_argument("--kafka", action="store_true", help="consume from Kafka instead of simulator")
    sp.set_defaults(func=cmd_stream)

    sp = sub.add_parser("bench", help="Measure max pipeline throughput (ticks/sec)")
    sp.add_argument("--ticks", type=int, default=200_000)
    sp.set_defaults(func=cmd_bench)

    sp = sub.add_parser("serve", help="Run the web dashboard")
    # HOST/PORT env defaults so `serve` works unchanged on Render/Fly, which
    # inject $PORT and expect the process to bind 0.0.0.0.
    sp.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    sp.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    sp.set_defaults(func=cmd_serve)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
