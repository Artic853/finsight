from fastapi.testclient import TestClient

from finsight.rag.store import DocumentStore
from finsight.server import app as web
from finsight.stream.engine import StreamEngine
from finsight.stream.storage import TickStore


def test_dashboard_lifecycle(tmp_path, monkeypatch):
    db = tmp_path / "test.db"
    monkeypatch.setattr(web, "DocumentStore", lambda: DocumentStore(db))
    monkeypatch.setattr(web, "StreamEngine", lambda: StreamEngine(store=TickStore(db)))
    monkeypatch.setattr("finsight.rag.retriever._try_dense_encoder", lambda: None)
    with TestClient(web.app) as client:
        assert client.get("/healthz").json()["chunks"] == 0
        assert "FinSight" in client.get("/").text
        for url in ("/api/ticks/ACME?limit=-1", "/api/anomalies?limit=201"):
            assert client.get(url).status_code == 422
        for q in (" ", "a" * 2001):
            assert client.post("/api/ask", json={"question": q}).status_code == 422
        assert client.post("/api/ask", json={"question": "test"}).json()["citations"] == []
        assert client.post("/api/anomalies/123/explain").status_code == 404
    assert not web.state
