"""Central configuration for FinSight.

Everything is overridable via environment variables so the project runs
identically on a laptop, in CI, or in Docker.
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Preserve existing source checkouts. Installed wheels may live in a read-only directory.
_DEFAULT_DATA = (PROJECT_ROOT / "data" if (PROJECT_ROOT / "data" / "sample_filings").is_dir()
                 else Path.home() / ".finsight")
DATA_DIR = Path(os.getenv("FINSIGHT_DATA_DIR", _DEFAULT_DATA))
DB_PATH = Path(os.getenv("FINSIGHT_DB", DATA_DIR / "finsight.db"))

# --- LLM ---
# claude-opus-4-8 is the current default Anthropic model.
MODEL = os.getenv("FINSIGHT_MODEL", "claude-opus-4-8")
MAX_ANSWER_TOKENS = int(os.getenv("FINSIGHT_MAX_ANSWER_TOKENS", "16000"))

# --- Retrieval ---
CHUNK_SIZE = int(os.getenv("FINSIGHT_CHUNK_SIZE", "1200"))      # characters
CHUNK_OVERLAP = int(os.getenv("FINSIGHT_CHUNK_OVERLAP", "200"))  # characters
TOP_K = int(os.getenv("FINSIGHT_TOP_K", "5"))
# Weight of dense (embedding) score vs BM25 in hybrid retrieval, when a
# sentence-transformers model is installed. 0 = pure BM25.
DENSE_WEIGHT = float(os.getenv("FINSIGHT_DENSE_WEIGHT", "0.5"))
EMBEDDING_MODEL = os.getenv("FINSIGHT_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
# MMR diversification strength: 1.0 = pure relevance, lower = more diversity.
MMR_LAMBDA = float(os.getenv("FINSIGHT_MMR_LAMBDA", "0.85"))

# --- Streaming ---
TICKS_PER_SECOND = int(os.getenv("FINSIGHT_TICKS_PER_SECOND", "200"))
SYMBOLS = os.getenv("FINSIGHT_SYMBOLS", "ACME,GTECH,NBFC,SBIN").split(",")


def _csv(name: str, default: str) -> list[str]:
    return [s.strip().upper() for s in os.getenv(name, default).split(",") if s.strip()]


# Tick source: "simulator" (default, offline), "coinbase" (live crypto trades,
# no key) or "finnhub" (live US stock trades, needs FINNHUB_API_KEY).
FEED = os.getenv("FINSIGHT_FEED", "simulator").strip().lower()
COINBASE_PRODUCTS = _csv("FINSIGHT_COINBASE_PRODUCTS", "BTC-USD,ETH-USD,SOL-USD,XRP-USD,DOGE-USD")
FINNHUB_SYMBOLS = _csv("FINSIGHT_FINNHUB_SYMBOLS", "AAPL,MSFT,NVDA,TSLA,AMZN")
FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "").strip()

FEED_LABELS = {
    "simulator": "Simulated market data",
    "coinbase": "Live crypto trades from Coinbase",
    "finnhub": "Live US stock trades from Finnhub",
}
if FEED not in FEED_LABELS:
    raise ValueError(f"FINSIGHT_FEED must be one of {sorted(FEED_LABELS)}, got {FEED!r}")


# Live feeds detect on fixed time bars instead of individual trades (see
# stream/bars.py) and ignore bar moves smaller than MIN_MOVE_PCT percent even
# when their z-score is high. The simulator keeps per-tick detection.
_LIVE = FEED != "simulator"
BAR_SECONDS = float(os.getenv("FINSIGHT_BAR_SECONDS", "5" if _LIVE else "0"))
MIN_MOVE_PCT = float(os.getenv("FINSIGHT_MIN_MOVE_PCT", "0.1" if _LIVE else "0"))


def feed_symbols(feed: str | None = None) -> list[str]:
    feed = feed or FEED
    return {"coinbase": COINBASE_PRODUCTS, "finnhub": FINNHUB_SYMBOLS}.get(feed, SYMBOLS)
# Rolling window (number of ticks per symbol) used by anomaly detectors.
ANOMALY_WINDOW = int(os.getenv("FINSIGHT_ANOMALY_WINDOW", "120"))
# z-score thresholds
RETURN_Z_THRESHOLD = float(os.getenv("FINSIGHT_RETURN_Z", "4.0"))
VOLUME_Z_THRESHOLD = float(os.getenv("FINSIGHT_VOLUME_Z", "5.0"))

# Optional Kafka (falls back to in-process queue when unset / unavailable)
KAFKA_BOOTSTRAP = os.getenv("FINSIGHT_KAFKA_BOOTSTRAP", "")
KAFKA_TOPIC = os.getenv("FINSIGHT_KAFKA_TOPIC", "finsight.ticks")

DATA_DIR.mkdir(parents=True, exist_ok=True)
