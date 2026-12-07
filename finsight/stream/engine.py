"""Streaming engine: ticks -> anomaly detection -> storage -> alerts.

Transport-agnostic: consumes any async iterator of Ticks. By default that is
the in-process MarketSimulator; pass a Kafka consumer (kafka_ticks) to run on
real streaming infrastructure with zero changes to detection/storage.
"""

import asyncio
import time
from typing import AsyncIterator, Awaitable, Callable

from finsight import config
from finsight.stream.anomaly import Anomaly, AnomalyDetector
from finsight.stream.bars import BarAggregator
from finsight.stream.producer import MarketSimulator, Tick
from finsight.stream.storage import TickStore

AlertCallback = Callable[[Anomaly], Awaitable[None] | None]


async def kafka_ticks(bootstrap: str = config.KAFKA_BOOTSTRAP,
                      topic: str = config.KAFKA_TOPIC) -> AsyncIterator[Tick]:
    """Consume ticks from Kafka/Redpanda (requires aiokafka + a running broker)."""
    from aiokafka import AIOKafkaConsumer  # type: ignore

    consumer = AIOKafkaConsumer(topic, bootstrap_servers=bootstrap)
    await consumer.start()
    try:
        async for msg in consumer:
            yield Tick.from_json(msg.value)
    finally:
        await consumer.stop()


def default_ticks(feed: str | None = None) -> AsyncIterator[Tick]:
    """The tick source selected by FINSIGHT_FEED (simulator unless configured)."""
    feed = feed or config.FEED
    if feed == "coinbase":
        from finsight.stream.live import coinbase_ticks
        return coinbase_ticks()
    if feed == "finnhub":
        from finsight.stream.live import finnhub_ticks
        return finnhub_ticks()
    return MarketSimulator().stream()


class StreamEngine:
    def __init__(self, store: TickStore | None = None,
                 detector: AnomalyDetector | None = None,
                 on_anomaly: AlertCallback | None = None,
                 bar_seconds: float | None = None):
        self.store = store or TickStore()
        self.detector = detector or AnomalyDetector()
        self.on_anomaly = on_anomaly
        bar_seconds = config.BAR_SECONDS if bar_seconds is None else bar_seconds
        # Trades are still stored one by one for the chart; detection runs on bars.
        self.bars = BarAggregator(bar_seconds) if bar_seconds > 0 else None
        self.ticks_processed = 0
        self.anomalies_found = 0
        self.started_at: float | None = None
        self.last_tick_at: float | None = None
        self._stop = asyncio.Event()

    @property
    def throughput(self) -> float:
        if not self.started_at:
            return 0.0
        elapsed = time.time() - self.started_at
        return self.ticks_processed / elapsed if elapsed > 0 else 0.0

    def stop(self):
        self._stop.set()

    async def run(self, ticks: AsyncIterator[Tick] | None = None,
                  duration: float | None = None):
        if ticks is None:
            ticks = default_ticks()
        self.started_at = time.time()
        deadline = self.started_at + duration if duration else None

        async for tick in ticks:
            if self._stop.is_set() or (deadline and time.time() > deadline):
                break
            self.ticks_processed += 1
            self.last_tick_at = time.time()
            self.store.add_tick(tick)
            observations = self.bars.add(tick) if self.bars else [tick]
            for anomaly in (a for obs in observations for a in self.detector.process(obs)):
                self.anomalies_found += 1
                self.store.add_anomaly(anomaly)
                if self.on_anomaly:
                    result = self.on_anomaly(anomaly)
                    if asyncio.iscoroutine(result):
                        await result

        self.store.flush()

    def stats(self) -> dict:
        return {
            "ticks_processed": self.ticks_processed,
            "anomalies_found": self.anomalies_found,
            "throughput_per_sec": round(self.throughput, 1),
            "uptime_sec": round(time.time() - self.started_at, 1) if self.started_at else 0,
            "last_tick_age_sec": (round(time.time() - self.last_tick_at, 1)
                                  if self.last_tick_at else None),
            "detection": f"{self.bars.seconds:g}s bars" if self.bars else "per tick",
        }
