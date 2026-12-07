"""Bar aggregation and live-feed detection behaviour."""

import asyncio
import random

from finsight.stream.anomaly import AnomalyDetector
from finsight.stream.bars import BarAggregator
from finsight.stream.engine import StreamEngine
from finsight.stream.producer import Tick
from finsight.stream.storage import TickStore


def t(sym, ts, price, vol=10):
    return Tick(symbol=sym, ts=ts, price=price, volume=vol)


def test_bar_closes_on_next_window_per_symbol():
    agg = BarAggregator(5)
    assert agg.add(t("BTC", 100.0, 10)) == []
    assert agg.add(t("BTC", 101.0, 11, 5)) == []
    assert agg.add(t("ETH", 102.0, 50)) == []          # other symbols do not close BTC
    bars = agg.add(t("BTC", 105.2, 12))
    assert len(bars) == 1
    bar = bars[0]
    assert (bar.symbol, bar.ts, bar.price, bar.volume) == ("BTC", 105.0, 11, 15)


def test_out_of_order_trade_does_not_reopen_old_bar():
    agg = BarAggregator(5)
    agg.add(t("BTC", 106.0, 10))
    assert agg.add(t("BTC", 104.0, 9, 3)) == []           # late trade: volume only
    bar = agg.add(t("BTC", 111.0, 12))[0]
    assert bar.price == 10 and bar.volume == 13


def test_min_move_suppresses_tiny_high_z_moves():
    quiet = [t("BTC", i, 100 + (0.0001 if i % 2 else 0)) for i in range(60)]
    wiggle = t("BTC", 61, 100.004)        # huge z-score, only a 0.004% move
    for min_move, expected in ((0.0, 1), (0.1, 0)):
        det = AnomalyDetector(min_move_pct=min_move, cooldown_sec=0)
        for tick in quiet:
            det.process(tick)
        assert len([a for a in det.process(wiggle) if a.kind == "price_spike"]) == expected


def _trades(seed=7, seconds=900, jump_at=700.0, jump=0.02):
    """Bid-ask bounce trades (3/s) with a single real 2% jump."""
    rng = random.Random(seed)
    mid, ts, out = 100.0, 0.0, []
    while ts < seconds:
        ts += rng.expovariate(3)
        mid *= 1 + rng.gauss(0, 0.00005)
        if jump and ts >= jump_at:
            mid *= 1 + jump
            jump = 0
        out.append(t("BTC-USD", ts, round(mid + rng.choice([-0.01, 0.01]), 2), rng.randint(1, 50)))
    return out


def _run(trades, tmp_path, bar_seconds, min_move):
    async def feed():
        for tr in trades:
            yield tr
    engine = StreamEngine(store=TickStore(tmp_path / f"b{bar_seconds}.db"),
                          detector=AnomalyDetector(min_move_pct=min_move),
                          bar_seconds=bar_seconds)
    asyncio.run(engine.run(feed()))
    found = engine.store.recent_anomalies(limit=200)
    engine.store.close()
    return [a for a in found if a["kind"] == "price_spike"]


def test_bars_catch_real_jump_without_bounce_noise(tmp_path):
    trades = _trades()
    spikes = _run(trades, tmp_path, bar_seconds=5, min_move=0.1)
    assert len(spikes) == 1
    assert 700 <= spikes[0]["ts"] <= 710 and spikes[0]["value"] > 1.5
    assert StreamEngine(store=TickStore(tmp_path / "s.db"), bar_seconds=5).stats()["detection"] == "5s bars"
