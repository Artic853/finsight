# Deploying FinSight

FinSight is designed to run **with no secrets at all**. A deployment with no
`ANTHROPIC_API_KEY` boots, self-ingests the bundled filings, streams simulated
ticks, detects anomalies, and answers questions from the corpus — it just uses
the extractive answer path instead of Claude. Everything on the dashboard says
which mode it is in.

## One click (Render, free tier)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Artic853/finsight)

Click-path:

1. Open <https://render.com/deploy?repo=https://github.com/Artic853/finsight>.
2. Sign in to Render (GitHub auth is fine) — you land on **Blueprint → Create**.
3. Render reads [`render.yaml`](render.yaml) and shows one web service, `finsight`,
   on the **Free** plan. Give the blueprint a name.
4. `ANTHROPIC_API_KEY` is declared with `sync: false`, so Render prompts for it.
   **Leave it blank** for the keyless demo, or paste a key to enable Claude.
5. **Apply** → first build takes ~2 minutes (`pip install -r requirements.txt`).
6. Render probes `/healthz`; when it returns 200 the service goes live at
   `https://<name>.onrender.com`.

Free instances spin down after ~15 minutes idle; the next request cold-starts in
roughly 30 seconds.

## Environment variables

| Variable | Default | Effect |
|---|---|---|
| `ANTHROPIC_API_KEY` | unset | Unset → extractive answers. Set → Claude answers with citations-API spans. |
| `PORT` | `8000` | Injected by Render/Fly; `finsight serve` binds `0.0.0.0:$PORT`. |
| `USAGE_DB` | `./usage.db` | SQLite file for the real visitor/event counters. |
| `FINSIGHT_DB` | `./data/finsight.db` | SQLite file for documents, chunks, ticks, anomalies. |
| `FINSIGHT_LLM_RATE_LIMIT` | `8` | Claude calls allowed per visitor per window; over the cap requests degrade to extractive. `0` disables the cap. |
| `FINSIGHT_LLM_RATE_WINDOW_SEC` | `3600` | Length of that window. |
| `FINSIGHT_MODEL` | `claude-opus-4-8` | Model used when a key is set. |
| `FINSIGHT_TICKS_PER_SECOND` | `200` | Simulated feed rate (the chart's data rate, not pipeline capacity). |

Everything else in [.env.example](.env.example) still applies.

## What degrades without `ANTHROPIC_API_KEY`

| Feature | With key | Without key |
|---|---|---|
| Q&A over filings | Claude answer, `[n]` markers mapped to spans returned by the Anthropic citations API | Top-k retrieved passages, quoted **verbatim**, each carrying an `[n]` marker and the exact span. No text is generated. |
| Anomaly explanation | Claude hypothesis grounded in that symbol's filings | The same retrieved filing passages for that symbol, quoted and cited |
| Everything else — ingestion, BM25/hybrid retrieval, MMR, the eval harness, the tick stream, z-score anomaly detection, the visitor counter, all charts | unchanged | unchanged |

The dashboard header shows **Claude-grounded answers** or **Extractive fallback
· no API key**, and the answer itself repeats the reason. Nothing silently
pretends to be an LLM answer.

## Ephemeral disk (say it out loud)

Render's free plan has no persistent disk. `usage.db` and `finsight.db` live in
`/tmp` and are wiped on every deploy and every spin-down, so:

- the visitor counter restarts at **0** — it is never seeded or offset;
- ticks/anomalies restart empty and the server re-ingests
  `data/sample_filings` automatically on boot;
- the retrieval-accuracy tiles are recomputed on boot (demo corpus) and read
  from `data/eval_at_scale.json`, which is committed, so they survive restarts.

Attach a Render disk (paid) and point `USAGE_DB`/`FINSIGHT_DB` at it if you want
the counters to persist.

## Docker (any host)

```bash
docker build -t finsight .
docker run -p 8000:8000 finsight                       # keyless demo
docker run -p 8000:8000 -e ANTHROPIC_API_KEY=sk-ant-… finsight
docker run -p 10000:10000 -e PORT=10000 finsight       # honours $PORT
```

The image ingests `data/sample_filings` at build time and ships no secrets.
`HEALTHCHECK` hits `/healthz`.

## Local

```bash
pip install -r requirements.txt
python -m finsight.cli serve            # http://127.0.0.1:8000
HOST=0.0.0.0 PORT=9000 python -m finsight.cli serve
```

## Endpoints worth knowing

| Route | Purpose |
|---|---|
| `GET /healthz` | Liveness probe → `{"status":"ok",…}` |
| `GET /api/meta` | Answer mode, corpus size, eval numbers, measured throughput |
| `POST /api/ask` | `{"question": "…"}` → answer + citations |
| `POST /api/anomalies/{id}/explain` | Filing-grounded anomaly explanation |
| `GET /api/usage` | Real visitor + feature-use counts |
