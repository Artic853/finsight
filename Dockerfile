FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    USAGE_DB=/app/usage.db

COPY pyproject.toml README.md ./
COPY finsight/ finsight/
RUN pip install --no-cache-dir .

COPY data/sample_filings/ data/sample_filings/
COPY data/eval_at_scale.json data/eval_at_scale.json
COPY scripts/ scripts/

# Ingest bundled samples at build time so the first request is fast. The server
# also self-ingests on boot if the store is empty, so a fresh volume still works.
RUN python -m finsight.cli ingest data/sample_filings

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz').read()"

# Shell form so $PORT (injected by Render/Fly) is expanded at runtime.
CMD python -m finsight.cli serve --host 0.0.0.0 --port ${PORT:-8000}
