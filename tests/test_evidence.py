"""Keyless regression suite. Run with python -m unittest discover -s tests -p test_evidence.py."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from finsight.agent import explain_anomaly
from finsight.rag import llm
from finsight.rag.retriever import Retriever


def corpus():
    return [{"symbol": s, "text": "earnings guidance " + s, "doc_name": s, "seq": i}
            for i, s in enumerate(["OTHER"] * 25 + ["ACME"])]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.index = Retriever(corpus(), use_dense=False)

    def test_no_match(self):
        for q in ("the and", "  ", "unknownterm"):
            self.assertEqual([], self.index.retrieve(q))

    def test_scope_first(self):
        hits = self.index.retrieve("earnings", k=1, symbol="ACME")
        self.assertEqual(["ACME"], [h.chunk["symbol"] for h in hits])
        self.assertGreater(hits[0].score, 0)

    def test_unknown_issuer_never_reaches_model(self):
        anomaly = SimpleNamespace(symbol="VOID", kind="price_spike", value=1)
        with patch.object(llm, "_run") as run:
            result = explain_anomaly(anomaly, self.index)
            run.assert_not_called()
            self.assertFalse(result.grounded)
            self.assertFalse(result.citations)

    def test_no_uncited_grounding(self):
        response = SimpleNamespace(content=[SimpleNamespace(type="text", text="guess")], model="test")
        self.assertFalse(llm._collect(response, []).grounded)

    def test_top_k_and_ties(self):
        self.assertEqual(3, len(self.index.retrieve("earnings", k=3)))
        self.assertEqual([], self.index.retrieve("earnings", k=0))
