FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY finsight/ finsight/
RUN pip install --no-cache-dir .

COPY data/sample_filings/ data/sample_filings/
COPY scripts/ scripts/

# ingest bundled samples at build time so the dashboard has content on first run
RUN python -m finsight.cli ingest data/sample_filings

EXPOSE 8000
CMD ["python", "-m", "finsight.cli", "serve", "--host", "0.0.0.0", "--port", "8000"]
