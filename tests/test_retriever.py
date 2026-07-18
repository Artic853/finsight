from finsight.rag.retriever import BM25, Retriever, tokenize


def _chunks(texts):
    return [
        {"id": i, "doc_id": 1, "seq": i, "text": t, "doc_name": "doc.txt", "symbol": ""}
        for i, t in enumerate(texts)
    ]


def test_tokenize_strips_stopwords():
    assert "the" not in tokenize("the quick brown fox")
    assert tokenize("Net Interest Margin 4.12%") == ["net", "interest", "margin", "4", "12"]


def test_bm25_ranks_relevant_doc_first():
    corpus = [
        "net interest margin was 4.12 percent this quarter",
        "the weather in mumbai was pleasant and sunny",
        "loan growth accelerated in retail mortgages",
    ]
    bm25 = BM25([tokenize(t) for t in corpus])
    scores = bm25.scores(tokenize("what was the net interest margin"))
    assert scores.index(max(scores)) == 0


def test_retriever_returns_top_k(monkeypatch):
    monkeypatch.setattr("finsight.rag.retriever._try_dense_encoder", lambda: None)
    r = Retriever(_chunks([
        "capital adequacy ratio stood at 17.4 percent under basel three",
        "gross npa improved to 1.12 percent of advances",
        "quarterly dividend of fifty five cents declared",
        "cloud revenue grew twelve percent year over year",
    ]))
    results = r.retrieve("capital adequacy basel", k=2)
    assert len(results) == 2
    assert results[0].chunk["id"] == 0
    assert results[0].score >= results[1].score


def test_empty_corpus():
    import finsight.rag.retriever as mod
    orig = mod._try_dense_encoder
    mod._try_dense_encoder = lambda: None
    try:
        r = Retriever([])
        assert r.retrieve("anything") == []
    finally:
        mod._try_dense_encoder = orig
