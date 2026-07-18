"""Market tick producer.

Simulates a live tick feed using geometric Brownian motion per symbol, with
occasional injected shocks (price jumps, volume spikes) so the anomaly
detectors have something real to catch. The same Tick schema can be fed from
Kafka instead (see engine.kafka_ticks) — the rest of the pipeline is
transport-agnostic.
"""

import asyncio
import json
import random
import time
from dataclasses import dataclass, asdict

from finsight import config


@dataclass
class Tick:
    symbol: str
    ts: float          # unix seconds
    price: float
    volume: int
    injected: str = ""  # "", "price_jump", "volume_spike" — ground truth for testing

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @staticmethod
    def from_json(raw: str | bytes) -> "Tick":
        return Tick(**json.loads(raw))


class MarketSimulator:
    def __init__(self, symbols: list[str] | None = None, seed: int | None = None,
                 shock_prob: float = 0.002):
        self.rng = random.Random(seed)
        self.symbols = symbols or config.SYMBOLS
        self.prices = {s: self.rng.uniform(100, 2500) for s in self.symbols}
        self.base_volume = {s: self.rng.randint(500, 5000) for s in self.symbols}
        self.shock_prob = shock_prob

    def next_tick(self) -> Tick:
        symbol = self.rng.choice(self.symbols)
        price = self.prices[symbol]
        injected = ""

        # normal micro-move: ~3 bps stdev per tick
        ret = self.rng.gauss(0, 0.0003)
        volume = max(1, int(self.rng.lognormvariate(0, 0.35) * self.base_volume[symbol] / 100))

        roll = self.rng.random()
        if roll < self.shock_prob / 2:
            ret += self.rng.choice([-1, 1]) * self.rng.uniform(0.01, 0.03)  # 1–3% jump
            injected = "price_jump"
        elif roll < self.shock_prob:
            volume *= self.rng.randint(8, 20)
            injected = "volume_spike"

        price *= 1 + ret
        self.prices[symbol] = price
        return Tick(symbol=symbol, ts=time.time(), price=round(price, 2),
                    volume=volume, injected=injected)

    async def stream(self, ticks_per_second: int = config.TICKS_PER_SECOND):
        """Async generator yielding ticks at the configured rate."""
        interval = 1.0 / max(1, ticks_per_second)
        # emit in small bursts so high rates don't drown in sleep() overhead
        burst = max(1, int(ticks_per_second / 50))
        while True:
            for _ in range(burst):
                yield self.next_tick()
            await asyncio.sleep(interval * burst)
