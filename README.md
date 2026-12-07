# FinSight

**LLM-powered financial research + real-time market anomaly detection, in one platform.**

Use the included synthetic filings and simulator to test both pipelines locally.

1. **RAG research pipeline** — ingest earnings reports and central-bank policy statements (PDF/TXT/MD), chunk them, retrieve with hybrid BM25 + dense embeddings, and get **citation-grounded** answers and summaries from Claude. Citations come from the Anthropic citations API (real quoted spans, not model-invented references).
2. **Streaming market pipeline** — a tick feed (simulator by default, Kafka/Redpanda pluggable) flowing through online rolling z-score anomaly detection into SQLite, with live alerts.
3. **The bridge** — when the stream flags an anomaly (volume spike on ACME), an agent retrieves that company's filings and generates a cited hypothesis of what fundamentals to check.

Plus: a **retrieval-accuracy eval harness** (recall@k / MRR over synthetic queries), a **live web dashboard** (FastAPI), a CLI, and a test suite.

```
                 ┌──────────────────────────┐        ┌──────────────────────────┐
  PDF / TXT ────▶│  Ingest → Chunk → SQLite │        │  Tick feed (sim / Kafka) │
                 └────────────┬─────────────┘        └────────────┬─────────────┘
                              ▼                                   ▼
                 ┌──────────────────────────┐        ┌──────────────────────────┐
                 │ Hybrid retriever          │        │ Rolling z-score detectors│
                 │ (BM25 + dense, eval'd)    │        │ (price return, volume)   │
                 └────────────┬─────────────┘        └────────────┬─────────────┘
                              ▼                                   ▼
                 ┌──────────────────────────┐        ┌──────────────────────────┐
                 │ Claude: cited Q&A,        │◀───────│ Anomaly alerts + storage │
                 │ summaries, explanations   │ explain└──────────────────────────┘
                 └──────────────────────────┘
                              ▼
                    CLI · FastAPI dashboard
```

> A structured walkthrough of the engineering decisions and measured outcomes is in [PROJECT_SUMMARY.md](PROJECT_SUMMARY.md).

## Quick start

Use Python 3.11+ in a fresh virtual environment. From a new terminal run

```bash
git clone https://github.com/Artic853/finsight.git
cd finsight
python -m pip install ".[dev]"
python -m finsight.cli ingest data/sample_filings
python -m finsight.cli serve
```

Open [the dashboard](http://127.0.0.1:8000) and ask **What was ACME's net interest margin?** With no API key the service returns excerpts. An alert searches only filings tagged with its symbol. In BM25 mode a query with no matching terms returns no passages. Dense retrieval uses similarity and can still return weak matches. Restart after ingesting documents to refresh the index.

**Local operation.** Check [stream health](http://127.0.0.1:8000/healthz) for a running simulator and indexed chunk count. A stopped task returns 503. The simulator writes continuously. Monitor disk usage and use a dedicated `FINSIGHT_DATA_DIR` when you need persistent storage. An installed wheel defaults to `~/.finsight`. A source checkout uses its data folder.

**Container demo.** Run `docker build -t finsight .` then `docker run --rm -p 127.0.0.1:8000:8000 finsight`. The image includes sample filings. This is a single-user research demo without authentication, quota enforcement or automatic data retention. Keep it on localhost. Setting `ANTHROPIC_API_KEY` enables external requests that may send excerpts to a provider and incur charges.

### CLI

```bash
python -m finsight.cli ingest data/sample_filings      # or your own PDFs
python -m finsight.cli eval                            # recall@1/3/5 + MRR
python -m finsight.cli ask "What was ACME's NIM and guidance?"
python -m finsight.cli summarize rbi_policy_statement_jun2026.txt
python -m finsight.cli stream --seconds 20             # live anomaly alerts
python -m finsight.cli serve                           # dashboard at :8000
```

### Dashboard

`python -m finsight.cli serve` → http://127.0.0.1:8000 — live price chart, throughput stats, anomaly feed with one-click RAG-grounded explanations, and a Q&A box over your ingested filings.

## Features

| Area | What's implemented |
|---|---|
| Ingestion | PDF (pypdf), TXT, MD; paragraph-aware chunking with overlap; idempotent re-ingest |
| Retrieval | BM25 implemented from scratch; optional dense embeddings (sentence-transformers) blended into a hybrid score; MMR diversification of top-k |
| Grounding | Claude citations API — answers carry `[n]` markers mapped to exact quoted spans |
| Evaluation | Synthetic-query harness measuring recall@1/3/5 and MRR — the number behind "X% retrieval accuracy" |
| Streaming | Async engine, ~thousands of ticks/s; transport-agnostic (simulator or Kafka via `--kafka`) |
| Anomaly detection | O(1)-per-tick rolling z-scores on returns and log-volume; severity levels (medium/high/critical); per-symbol cooldown so one shock = one alert; injected-shock ground truth for testing |
| Agentic bridge | Anomaly → filing retrieval → cited "what to investigate" explanation |
| Resilience | No API key? Everything still runs — answers degrade to scored extractive passages |
| Corpus generator | `scripts/generate_corpus.py` creates 50+ varied synthetic filings (TXT + real PDFs) across 4 sectors for at-scale evaluation |
| Packaging & CI | `pyproject.toml` (pip-installable, `finsight` console script), Dockerfile, GitHub Actions matrix CI (tests + retrieval eval) |

## Kafka mode (optional)

```bash
pip install aiokafka
# run Redpanda locally:
docker run -p 9092:9092 redpandadata/redpanda redpanda start --smp 1
set FINSIGHT_KAFKA_BOOTSTRAP=localhost:9092
python -m finsight.cli stream --kafka
```

Any producer publishing the `Tick` JSON schema to `finsight.ticks` works.

## Measured results (this machine, Windows 11 / Python 3.12)

- **Throughput**: `python -m finsight.cli bench` → **~50–62k ticks/sec** through detection + storage (200k ticks, WAL-mode SQLite, batched writes)
- **Retrieval accuracy at scale**: on a 54-document corpus (50 generated + 4 samples), BM25 + MMR scores **recall@1 70.5% / recall@3 86.9% / recall@5 95.1%, MRR 0.80** over 61 synthetic queries (`python scripts/generate_corpus.py && python -m finsight.cli ingest data/generated_corpus && python -m finsight.cli eval`)
- **Tests**: run `python -m pytest -q` (CI runs them on Ubuntu + Windows, Python 3.11/3.12)

## Tests

```bash
pytest
```

Covers chunking invariants (no content lost, overlap), BM25 ranking, anomaly detection (true-positive on injected shocks, near-zero false positives on Gaussian noise), ingestion idempotency, and a retrieval-accuracy floor (recall@5 ≥ 80% on the sample corpus).

## Configuration

Everything is env-driven — see [.env.example](.env.example). Notable knobs: chunk size/overlap, top-k, dense/BM25 blend weight, tick rate, z-score thresholds, symbols, Kafka bootstrap.

## Project layout

```
finsight/
  rag/        chunking, ingestion, SQLite store, hybrid retriever, LLM grounding, eval
  stream/     tick producer (sim + Kafka), rolling z-score detectors, async engine, storage
  agent.py    anomaly → filing-context explanation bridge
  server/     FastAPI app + live dashboard
  cli.py      ingest / ask / summarize / eval / stream / serve
data/sample_filings/   synthetic earnings + policy statements (tagged with tickers)
tests/                 pytest suite
scripts/demo.py        end-to-end walkthrough
```
