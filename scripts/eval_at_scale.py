"""Run the retrieval eval on the at-scale corpus and commit the result.

The dashboard shows two accuracy figures: one computed live on the corpus it
is actually serving, and this one — measured over the 50 generated filings
plus the 4 bundled samples, which is too big to regenerate on every boot.
The JSON this writes is the only source for that tile; nothing is hardcoded
in the UI.

Run:  python scripts/eval_at_scale.py
"""

import json
import platform
import subprocess
import sys
import tempfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CORPUS = ROOT / "data" / "generated_corpus"
OUT = ROOT / "data" / "eval_at_scale.json"


def main():
    if not CORPUS.exists():
        print("Generating corpus first...")
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "generate_corpus.py"), "--count", "50"],
            check=True,
        )

    db = Path(tempfile.mkdtemp()) / "eval.db"
    from finsight.rag.evaluate import evaluate_retriever
    from finsight.rag.ingest import ingest_paths
    from finsight.rag.retriever import Retriever
    from finsight.rag.store import DocumentStore

    store = DocumentStore(db)
    ingest_paths([ROOT / "data" / "sample_filings", CORPUS], store)
    chunks = store.all_chunks()
    retriever = Retriever(chunks, use_dense=False)
    result = evaluate_retriever(retriever, sample=200)

    payload = {
        **asdict(result),
        "documents": len(store.documents()),
        "chunks": len(chunks),
        "retrieval_mode": retriever.mode,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "reproduce": (
            "python scripts/generate_corpus.py --count 50 && python scripts/eval_at_scale.py"
        ),
        "source": "scripts/eval_at_scale.py",
    }
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    print(f"\nwrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
