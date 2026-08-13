"""Central configuration for FinSight.

Everything is overridable via environment variables so the project runs
identically on a laptop, in CI, or in Docker.
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("FINSIGHT_DATA_DIR", PROJECT_ROOT / "data"))
DB_PATH = Path(os.getenv("FINSIGHT_DB", DATA_DIR / "finsight.db"))

# --- LLM ---
# claude-opus-4-8 is the current default Anthropic model.
MODEL = os.getenv("FINSIGHT_MODEL", "claude-opus-4-8")
MAX_ANSWER_TOKENS = int(os.getenv("FINSIGHT_MAX_ANSWER_TOKENS", "16000"))

# Per-visitor cap on LLM-backed requests, so a public deployment that *does*
# have an API key cannot be drained by one visitor. Only applies when a key is
# configured; over the cap, requests degrade to the extractive path.
LLM_RATE_LIMIT = int(os.getenv("FINSIGHT_LLM_RATE_LIMIT", "8"))
LLM_RATE_WINDOW_SEC = int(os.getenv("FINSIGHT_LLM_RATE_WINDOW_SEC", "3600"))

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
# Rolling window (number of ticks per symbol) used by anomaly detectors.
ANOMALY_WINDOW = int(os.getenv("FINSIGHT_ANOMALY_WINDOW", "120"))
# z-score thresholds
RETURN_Z_THRESHOLD = float(os.getenv("FINSIGHT_RETURN_Z", "4.0"))
VOLUME_Z_THRESHOLD = float(os.getenv("FINSIGHT_VOLUME_Z", "5.0"))

# Optional Kafka (falls back to in-process queue when unset / unavailable)
KAFKA_BOOTSTRAP = os.getenv("FINSIGHT_KAFKA_BOOTSTRAP", "")
KAFKA_TOPIC = os.getenv("FINSIGHT_KAFKA_TOPIC", "finsight.ticks")

DATA_DIR.mkdir(parents=True, exist_ok=True)
