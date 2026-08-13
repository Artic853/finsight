"""FastAPI server: live dashboard + JSON API over both pipelines.

Runs the streaming engine as a background task and exposes:
    GET  /                      dashboard
    GET  /healthz               liveness probe
    GET  /api/meta              answer mode, corpus, eval + throughput numbers
    GET  /api/stats             engine throughput stats
    GET  /api/ticks/{symbol}    recent ticks for charting
    GET  /api/anomalies         recent anomalies
    POST /api/anomalies/{id}/explain   RAG-grounded anomaly explanation
    GET  /api/documents         ingested documents
    POST /api/ask               {"question": ...} -> cited answer
    /api/usage/*                real visitor + feature-use counters

The app is designed to boot with no secrets: with no ANTHROPIC_API_KEY it
serves extractive, still-cited answers and says so in /api/meta.
"""

import asyncio
import json
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from finsight import config
from finsight.agent import explain_anomaly
from finsight.rag import llm
from finsight.rag.evaluate import evaluate_retriever
from finsight.rag.ingest import ingest_paths
from finsight.rag.retriever import Retriever
from finsight.rag.store import DocumentStore
from finsight.server.usage import EventIn, record_event
from finsight.stream.anomaly import Anomaly
from finsight.stream.bench import host_label, measure_throughput
from finsight.stream.engine import StreamEngine
from finsight.server.usage import router as usage_router

STATIC_DIR = Path(__file__).parent / "static"
SAMPLE_FILINGS = config.PROJECT_ROOT / "data" / "sample_filings"
AT_SCALE_RESULTS = config.PROJECT_ROOT / "data" / "eval_at_scale.json"
REPO_URL = "https://github.com/Artic853/finsight"

# Questions a visitor can click instead of staring at an empty box. They are
# answerable from the bundled sample filings.
EXAMPLE_QUESTIONS = [
    "What net interest margin did ACME Bank report and what is its guidance?",
    "What did the RBI say about the repo rate and inflation projection?",
    "How did GTech's cloud revenue and margins perform?",
    "Which asset-quality risks did SBIN flag for FY2025?",
]

# Ticks used for the boot-time throughput measurement. Large enough to be
# representative, small enough not to hold up the first page view.
BENCH_TICKS = 100_000

state: dict = {}


def _bootstrap_corpus(doc_store: DocumentStore) -> dict:
    """Ingest the bundled sample filings if the store is empty.

    A visitor landing on the page must be able to ask a question immediately,
    so first boot on a fresh disk (the Render free tier case) self-seeds.
    """
    docs = doc_store.documents()
    if docs:
        return {"auto_ingested": False, "documents": len(docs)}
    if not SAMPLE_FILINGS.exists():
        return {"auto_ingested": False, "documents": 0}
    ingest_paths([SAMPLE_FILINGS], doc_store)
    return {"auto_ingested": True, "documents": len(doc_store.documents())}


def _load_at_scale() -> dict | None:
    if AT_SCALE_RESULTS.exists():
        try:
            return json.loads(AT_SCALE_RESULTS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None


def _measure_throughput_async():
    """Measure real pipeline capacity on *this* host, off the event loop."""

    def run():
        try:
            state["throughput"] = {**measure_throughput(BENCH_TICKS), "status": "ready"}
        except Exception as e:  # never let a benchmark break the demo
            state["throughput"] = {"status": "failed", "error": type(e).__name__}

    threading.Thread(target=run, daemon=True, name="finsight-bench").start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    doc_store = DocumentStore()
    state["corpus_meta"] = _bootstrap_corpus(doc_store)
    state["doc_store"] = doc_store
    chunks = doc_store.all_chunks()
    retriever = Retriever(chunks)
    state["retriever"] = retriever
    state["corpus_meta"]["chunks"] = len(chunks)

    # Retrieval accuracy of the corpus actually being served, computed here and
    # now — not copied from a README.
    ev = evaluate_retriever(retriever, sample=200)
    state["eval_live"] = asdict(ev)
    state["eval_at_scale"] = _load_at_scale()

    state["throughput"] = {"status": "measuring", "host": host_label()}
    _measure_throughput_async()

    engine = StreamEngine()
    state["engine"] = engine
    task = asyncio.create_task(engine.run())
    yield
    engine.stop()
    task.cancel()
    engine.store.close()


app = FastAPI(title="FinSight", lifespan=lifespan)
app.include_router(usage_router)


class AskRequest(BaseModel):
    question: str


# --- per-visitor LLM budget -------------------------------------------------

_rate_lock = threading.Lock()
_rate_hits: dict[str, deque] = defaultdict(deque)


def _visitor_key(request: Request) -> str:
    vid = request.headers.get("x-visitor-id")
    if vid:
        return vid[:64]
    return request.client.host if request.client else "unknown"


def _take_llm_token(key: str) -> bool:
    """True if this visitor may make an LLM call now (always True keyless)."""
    if config.LLM_RATE_LIMIT <= 0:
        return True
    now = time.time()
    with _rate_lock:
        hits = _rate_hits[key]
        while hits and now - hits[0] > config.LLM_RATE_WINDOW_SEC:
            hits.popleft()
        if len(hits) >= config.LLM_RATE_LIMIT:
            return False
        hits.append(now)
        return True


def _rate_limit_reason() -> str:
    minutes = config.LLM_RATE_WINDOW_SEC // 60
    calls = "call" if config.LLM_RATE_LIMIT == 1 else "calls"
    return (
        f"per-visitor limit of {config.LLM_RATE_LIMIT} Claude {calls} per "
        f"{minutes} minutes reached on this public demo"
    )


def _log_event(name: str, request: Request):
    try:
        record_event(EventIn(name=name, visitor_id=request.headers.get("x-visitor-id")))
    except Exception:
        pass  # the counter is a nicety; never fail a request over it


# --- routes -----------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/healthz")
def healthz():
    return {"status": "ok", "ticks_processed": state.get("engine").ticks_processed
            if state.get("engine") else 0}


@app.get("/api/meta")
def meta():
    avail = llm.availability()
    return {
        "repo": REPO_URL,
        "answer_mode": avail,
        "rate_limit": {
            "applies": avail["enabled"] and config.LLM_RATE_LIMIT > 0,
            "calls": config.LLM_RATE_LIMIT,
            "window_sec": config.LLM_RATE_WINDOW_SEC,
        },
        "retrieval_mode": state["retriever"].mode,
        "corpus": {**state["corpus_meta"], "top_k": config.TOP_K},
        "eval": {
            "live": state["eval_live"],
            "at_scale": state["eval_at_scale"],
        },
        "throughput": state["throughput"],
        "stream": {
            "simulated": True,
            "target_ticks_per_sec": config.TICKS_PER_SECOND,
            "symbols": config.SYMBOLS,
            "return_z_threshold": config.RETURN_Z_THRESHOLD,
            "volume_z_threshold": config.VOLUME_Z_THRESHOLD,
        },
        "examples": EXAMPLE_QUESTIONS,
    }


@app.get("/api/stats")
def stats():
    return {**state["engine"].stats(), "symbols": config.SYMBOLS,
            "retrieval_mode": state["retriever"].mode}


@app.get("/api/ticks/{symbol}")
def ticks(symbol: str, limit: int = 300):
    return state["engine"].store.recent_ticks(symbol.upper(), limit=limit)


@app.get("/api/anomalies")
def anomalies(limit: int = 50):
    return state["engine"].store.recent_anomalies(limit=limit)


@app.post("/api/anomalies/{anomaly_id}/explain")
async def explain(anomaly_id: int, request: Request):
    row = state["engine"].store.anomaly(anomaly_id)
    if not row:
        raise HTTPException(404, "anomaly not found")
    anomaly = Anomaly(symbol=row["symbol"], ts=row["ts"], kind=row["kind"],
                      value=row["value"], zscore=row["zscore"], price=row["price"],
                      id=row["id"])
    retriever: Retriever = state["retriever"]
    if llm.availability()["enabled"] and not _take_llm_token(_visitor_key(request)):
        query = f"{anomaly.symbol} {anomaly.kind.replace('_', ' ')} guidance risks results"
        answer = llm.extractive_answer(
            query, retriever.retrieve(query, k=config.TOP_K), _rate_limit_reason()
        )
    else:
        answer = await asyncio.to_thread(explain_anomaly, anomaly, retriever)
    text = llm.format_answer(answer)
    state["engine"].store.set_explanation(anomaly_id, text)
    _log_event("anomaly_explained", request)
    return {"explanation": answer.text, "formatted": text, "grounded": answer.grounded,
            "citations": [asdict(c) for c in answer.citations]}


@app.get("/api/documents")
def documents():
    return state["doc_store"].documents()


@app.post("/api/ask")
async def ask(req: AskRequest, request: Request):
    question = req.question.strip()[:500]
    if not question:
        raise HTTPException(400, "question is empty")
    retriever: Retriever = state["retriever"]
    retrieved = retriever.retrieve(question, k=config.TOP_K)
    if llm.availability()["enabled"] and not _take_llm_token(_visitor_key(request)):
        answer = llm.extractive_answer(question, retrieved, _rate_limit_reason())
    else:
        answer = await asyncio.to_thread(llm.answer_question, question, retrieved)
    _log_event("question_asked", request)
    return {
        "answer": answer.text,
        "grounded": answer.grounded,
        "model": answer.model,
        "citations": [asdict(c) for c in answer.citations],
        "sources": [
            {"doc_name": r.chunk["doc_name"], "seq": r.chunk["seq"] + 1,
             "score": round(r.score, 3)}
            for r in retrieved
        ],
    }
