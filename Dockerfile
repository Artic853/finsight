FROM python:3.12-slim

WORKDIR /app
ENV FINSIGHT_DATA_DIR=/data PYTHONDONTWRITEBYTECODE=1
RUN useradd --create-home --uid 10001 finsight && mkdir /data && chown finsight /data

COPY pyproject.toml README.md ./
COPY finsight/ finsight/
RUN pip install --no-cache-dir .

COPY data/sample_filings/ data/sample_filings/
COPY scripts/ scripts/

USER finsight
# ingest bundled samples at build time so the dashboard has content on first run
RUN python -m finsight.cli ingest data/sample_filings

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=3).close()"]
CMD ["python", "-m", "finsight.cli", "serve", "--host", "0.0.0.0", "--port", "8000"]
