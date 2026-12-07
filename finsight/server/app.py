"""FastAPI server: live dashboard + JSON API over both pipelines.

Runs the streaming engine as a background task and exposes:
    GET  /                      dashboard
    GET  /api/stats             engine throughput stats
    GET  /api/ticks/{symbol}    recent ticks for charting
    GET  /api/anomalies         recent anomalies
    POST /api/anomalies/{id}/explain   RAG-grounded anomaly explanation
    GET  /api/documents         ingested documents
    POST /api/ask               {"question": ...} -> cited answer
"""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from finsight import config
from finsight.agent import explain_anomaly
from finsight.rag import llm
from finsight.rag.retriever import Retriever
from finsight.rag.store import DocumentStore
from finsight.stream.anomaly import Anomaly
from finsight.stream.engine import StreamEngine

STATIC_DIR = Path(__file__).parent / "static"

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    doc_store = DocumentStore()
    state["doc_store"] = doc_store
    state["retriever"] = Retriever(doc_store.all_chunks())
    engine = StreamEngine()
    state["engine"] = engine
    task = asyncio.create_task(engine.run())
    state["task"] = task
    try:
        yield
    finally:
        engine.stop()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        try:
            engine.store.close()
        finally:
            doc_store.close()
            state.clear()


app = FastAPI(title="FinSight", lifespan=lifespan)


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=2000)


@app.get("/healthz")
async def health():
    task = state.get("task")
    if task is None or task.done():
        raise HTTPException(503, "Stream unavailable")
    return {"status": "ok", "source": config.FEED,
            "chunks": len(state["retriever"].chunks)}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/api/stats")
def stats():
    return {"running": not state["task"].done(), **state["engine"].stats(),
            "symbols": config.feed_symbols(), "source": config.FEED,
            "source_label": config.FEED_LABELS[config.FEED],
            "retrieval_mode": state["retriever"].mode}


@app.get("/api/ticks/{symbol}")
def ticks(symbol: str, limit: int = Query(300, ge=1, le=2000)):
    return state["engine"].store.recent_ticks(symbol.upper(), limit=limit)


@app.get("/api/anomalies")
def anomalies(limit: int = Query(50, ge=1, le=200)):
    return state["engine"].store.recent_anomalies(limit=limit)


@app.post("/api/anomalies/{anomaly_id}/explain")
async def explain(anomaly_id: int):
    row = state["engine"].store.anomaly(anomaly_id)
    if not row:
        raise HTTPException(404, "anomaly not found")
    anomaly = Anomaly(symbol=row["symbol"], ts=row["ts"], kind=row["kind"],
                      value=row["value"], zscore=row["zscore"], price=row["price"],
                      id=row["id"])
    answer = await asyncio.to_thread(explain_anomaly, anomaly, state["retriever"])
    text = llm.format_answer(answer)
    state["engine"].store.set_explanation(anomaly_id, text)
    return {"explanation": text, "grounded": answer.grounded,
            "citations": [asdict(c) for c in answer.citations]}


@app.get("/api/documents")
def documents():
    return state["doc_store"].documents()


@app.post("/api/ask")
async def ask(req: AskRequest):
    retriever: Retriever = state["retriever"]
    retrieved = await asyncio.to_thread(retriever.retrieve, req.question, k=config.TOP_K)
    answer = await asyncio.to_thread(llm.answer_question, req.question, retrieved)
    return {"answer": answer.text, "grounded": answer.grounded,
            "citations": [asdict(c) for c in answer.citations]}
