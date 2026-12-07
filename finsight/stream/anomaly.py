"""Online anomaly detection over the tick stream.

Per symbol, maintains rolling windows of returns and volumes and flags ticks
whose z-score exceeds configured thresholds. O(1) per tick via incremental
sum/sum-of-squares maintenance — suitable for high-throughput streams.
"""

import math
from collections import deque
from dataclasses import dataclass

from finsight import config
from finsight.stream.producer import Tick


@dataclass
class Anomaly:
    symbol: str
    ts: float
    kind: str        # "price_spike" | "volume_spike"
    value: float     # the offending return (%) or volume
    zscore: float
    price: float
    severity: str = "medium"   # medium | high | critical
    id: int | None = None
    explanation: str = ""


def _severity(z: float, threshold: float) -> str:
    ratio = abs(z) / threshold
    if ratio >= 3.0:
        return "critical"
    if ratio >= 1.5:
        return "high"
    return "medium"


class _RollingWindow:
    """Fixed-size window with O(1) mean/std updates."""

    def __init__(self, size: int):
        self.size = size
        self.buf: deque[float] = deque()
        self.total = 0.0
        self.total_sq = 0.0

    def push(self, x: float):
        self.buf.append(x)
        self.total += x
        self.total_sq += x * x
        if len(self.buf) > self.size:
            old = self.buf.popleft()
            self.total -= old
            self.total_sq -= old * old

    def __len__(self):
        return len(self.buf)

    def mean(self) -> float:
        return self.total / len(self.buf) if self.buf else 0.0

    def std(self) -> float:
        n = len(self.buf)
        if n < 2:
            return 0.0
        var = max(0.0, self.total_sq / n - (self.total / n) ** 2)
        return math.sqrt(var)

    def zscore(self, x: float) -> float:
        s = self.std()
        return (x - self.mean()) / s if s > 1e-12 else 0.0


class AnomalyDetector:
    def __init__(self, window: int = config.ANOMALY_WINDOW,
                 return_z: float = config.RETURN_Z_THRESHOLD,
                 volume_z: float = config.VOLUME_Z_THRESHOLD,
                 min_history: int = 30,
                 cooldown_sec: float = 2.0,
                 min_move_pct: float = config.MIN_MOVE_PCT):
        self.window = window
        self.return_z = return_z
        self.volume_z = volume_z
        self.min_history = min_history
        # A single shock produces a burst of correlated alerts as the window
        # absorbs it (the spike, then the reversion). Suppress repeats of the
        # same (symbol, kind) within the cooldown so one event = one alert.
        self.cooldown_sec = cooldown_sec
        # Ignore statistically unusual but economically tiny moves.
        self.min_move = min_move_pct / 100
        self._last_alert: dict[tuple[str, str], float] = {}
        self.last_price: dict[str, float] = {}
        self.returns: dict[str, _RollingWindow] = {}
        self.volumes: dict[str, _RollingWindow] = {}

    def _cooled(self, symbol: str, kind: str, ts: float) -> bool:
        last = self._last_alert.get((symbol, kind))
        if last is not None and ts - last < self.cooldown_sec:
            return False
        self._last_alert[(symbol, kind)] = ts
        return True

    def _windows(self, symbol: str) -> tuple[_RollingWindow, _RollingWindow]:
        if symbol not in self.returns:
            self.returns[symbol] = _RollingWindow(self.window)
            self.volumes[symbol] = _RollingWindow(self.window)
        return self.returns[symbol], self.volumes[symbol]

    def process(self, tick: Tick) -> list[Anomaly]:
        rw, vw = self._windows(tick.symbol)
        anomalies: list[Anomaly] = []

        prev = self.last_price.get(tick.symbol)
        self.last_price[tick.symbol] = tick.price

        if prev is not None and prev > 0:
            ret = (tick.price - prev) / prev
            if len(rw) >= self.min_history:
                z = rw.zscore(ret)
                if (abs(z) >= self.return_z and abs(ret) >= self.min_move
                        and self._cooled(tick.symbol, "price_spike", tick.ts)):
                    anomalies.append(Anomaly(
                        symbol=tick.symbol, ts=tick.ts, kind="price_spike",
                        value=round(ret * 100, 4), zscore=round(z, 2), price=tick.price,
                        severity=_severity(z, self.return_z),
                    ))
            rw.push(ret)

        log_vol = math.log1p(tick.volume)
        if len(vw) >= self.min_history:
            z = vw.zscore(log_vol)
            if z >= self.volume_z and self._cooled(tick.symbol, "volume_spike", tick.ts):
                anomalies.append(Anomaly(
                    symbol=tick.symbol, ts=tick.ts, kind="volume_spike",
                    value=float(tick.volume), zscore=round(z, 2), price=tick.price,
                    severity=_severity(z, self.volume_z),
                ))
        vw.push(log_vol)

        return anomalies
