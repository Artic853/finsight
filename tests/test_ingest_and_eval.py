from pathlib import Path

from finsight.rag.evaluate import evaluate_retriever
from finsight.rag.ingest import ingest_paths
from finsight.rag.retriever import Retriever
from finsight.rag.store import DocumentStore

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "sample_filings"


def _store(tmp_path):
    return DocumentStore(tmp_path / "test.db")


def test_ingest_samples(tmp_path):
    store = _store(tmp_path)
    results = ingest_paths([SAMPLES], store)
    assert len(results) == 4
    assert all(r["chunks"] > 0 for r in results)
    symbols = {r["symbol"] for r in results}
    assert {"ACME", "GTECH", "NBFC", "SBIN"} <= symbols


def test_reingest_replaces_not_duplicates(tmp_path):
    store = _store(tmp_path)
    ingest_paths([SAMPLES], store)
    n1 = len(store.all_chunks())
    ingest_paths([SAMPLES], store)
    assert len(store.all_chunks()) == n1


def test_retrieval_accuracy_on_samples(tmp_path):
    store = _store(tmp_path)
    ingest_paths([SAMPLES], store)
    retriever = Retriever(store.all_chunks(), use_dense=False)
    result = evaluate_retriever(retriever, sample=50)
    assert result.queries > 10
    assert result.recall_at_5 >= 0.8  # BM25 should comfortably clear this


def test_retrieval_finds_the_right_document(tmp_path):
    store = _store(tmp_path)
    ingest_paths([SAMPLES], store)
    retriever = Retriever(store.all_chunks(), use_dense=False)
    top = retriever.retrieve("net interest margin guidance for ACME bank", k=3)
    assert any("acme" in r.chunk["doc_name"].lower() for r in top)
