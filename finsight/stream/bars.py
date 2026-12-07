"""Time-bar aggregation for live trade feeds.

Real trades arrive irregularly and most consecutive trades print at the same
price or one tick apart (bid-ask bounce). Z-scoring trade-to-trade returns on
such a stream flags meaningless 0.01% wiggles, because the rolling standard
deviation collapses towards zero. Aggregating trades into fixed time bars per
symbol (close price, summed volume) gives the detector returns over a
comparable horizon, which is how intraday surveillance normally works.

A bar closes when the first trade of a later bar arrives for the same symbol,
so a closed bar is emitted with at most one bar of latency and never mixes
trades from two windows.
"""

import math
from dataclasses import dataclass

from finsight.stream.producer import Tick


@dataclass
class _OpenBar:
    start: float
    close: float
    volume: int
    trades: int


class BarAggregator:
    def __init__(self, seconds: float):
        if seconds <= 0:
            raise ValueError("bar length must be positive")
        self.seconds = seconds
        self._open: dict[str, _OpenBar] = {}

    def _bucket(self, ts: float) -> float:
        return math.floor(ts / self.seconds) * self.seconds

    def add(self, tick: Tick) -> list[Tick]:
        """Add a trade; return the bar it closed, if any, as a Tick."""
        start = self._bucket(tick.ts)
        bar = self._open.get(tick.symbol)
        closed: list[Tick] = []
        if bar is not None and start > bar.start:
            closed.append(self._to_tick(tick.symbol, bar))
            bar = None
        if bar is None:
            self._open[tick.symbol] = _OpenBar(start, tick.price, tick.volume, 1)
        elif start == bar.start:
            bar.close = tick.price
            bar.volume += tick.volume
            bar.trades += 1
        # a trade older than the open bar (out-of-order delivery) only updates volume
        else:
            bar.volume += tick.volume
            bar.trades += 1
        return closed

    def _to_tick(self, symbol: str, bar: _OpenBar) -> Tick:
        return Tick(symbol=symbol, ts=bar.start + self.seconds, price=bar.close, volume=bar.volume)
