"""Document ingestion: PDF / TXT / MD -> chunks -> SQLite."""

from pathlib import Path

from finsight.rag.chunking import chunk_text
from finsight.rag.store import DocumentStore


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise RuntimeError("pypdf is required for PDF ingestion: pip install pypdf") from e
        reader = PdfReader(str(path))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    if suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="replace")
    raise ValueError(f"Unsupported file type: {suffix} ({path.name})")


def infer_symbol(text: str, name: str) -> str:
    """Best-effort symbol tag: first 'Ticker: XYZ' line found, else ''."""
    for line in text.splitlines()[:40]:
        line = line.strip()
        if line.lower().startswith("ticker:"):
            return line.split(":", 1)[1].strip().upper()
    return ""


def ingest_file(path: str | Path, store: DocumentStore) -> dict:
    path = Path(path)
    text = extract_text(path)
    if not text.strip():
        raise ValueError(f"No extractable text in {path.name}")
    chunks = chunk_text(text)
    symbol = infer_symbol(text, path.stem)
    doc_id = store.add_document(path.name, chunks, path=str(path), symbol=symbol)
    return {"doc_id": doc_id, "name": path.name, "chunks": len(chunks), "symbol": symbol}


def ingest_paths(paths: list[str | Path], store: DocumentStore) -> list[dict]:
    results = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            for f in sorted(p.iterdir()):
                if f.suffix.lower() in (".pdf", ".txt", ".md"):
                    results.append(ingest_file(f, store))
        else:
            results.append(ingest_file(p, store))
    return results
