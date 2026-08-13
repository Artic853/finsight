"""Throughput measurement for the streaming pipeline.

Runs ticks through detection + persistence as fast as the host allows (no
rate limiting) and reports ticks/sec. The number is only meaningful next to
the hardware it was measured on, so `host_label()` is reported with it.
"""

import platform
import tempfile
import time
from pathlib import Path

from finsight.stream.anomaly import AnomalyDetector
from finsight.stream.producer import MarketSimulator
from finsight.stream.storage import TickStore


def host_label() -> str:
    try:
        cores = len(__import__("os").sched_getaffinity(0))
    except (AttributeError, OSError):
        cores = __import__("os").cpu_count() or 0
    return (
        f"{platform.system()} {platform.machine()}, {cores} vCPU, "
        f"Python {platform.python_version()}"
    )


def measure_throughput(ticks: int = 200_000, db_path: str | Path | None = None) -> dict:
    """Push `ticks` synthetic ticks through detection + SQLite; return metrics."""
    tmp = None
    if db_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        db_path = tmp.name

    sim = MarketSimulator(seed=1)
    det = AnomalyDetector()
    store = TickStore(db_path)
    t0 = time.perf_counter()
    anomalies = 0
    for _ in range(ticks):
        tick = sim.next_tick()
        store.add_tick(tick, flush_every=5000)
        anomalies += len(det.process(tick))
    store.flush()
    elapsed = time.perf_counter() - t0
    store.close()

    if tmp is not None:
        for suffix in ("", "-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)

    return {
        "ticks": ticks,
        "elapsed_sec": round(elapsed, 3),
        "ticks_per_sec": round(ticks / elapsed) if elapsed else 0,
        "anomalies": anomalies,
        "host": host_label(),
    }
