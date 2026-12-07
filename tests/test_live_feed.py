"""Live feed parsing and engine wiring, with no network access."""

import asyncio
import json

import pytest

from finsight import config
from finsight.stream import live
from finsight.stream.engine import StreamEngine
from finsight.stream.storage import TickStore


def test_parse_coinbase_match():
    msg = {"type": "match", "trade_id": 1, "product_id": "btc-usd", "price": "97123.45",
           "size": "0.0021", "side": "buy", "time": "2026-12-07T07:52:11.250000Z"}
    tick = live.parse_coinbase(json.dumps(msg))
    assert tick.symbol == "BTC-USD"
    assert tick.price == pytest.approx(97123.45)
    assert tick.volume == round(97123.45 * 0.0021)   # notional USD
    assert tick.ts == pytest.approx(1796629931.25)
    assert tick.injected == ""


@pytest.mark.parametrize("kind", ["subscriptions", "last_match", "heartbeat", "error"])
def test_parse_coinbase_ignores_non_trades(kind):
    assert live.parse_coinbase(json.dumps({"type": kind, "message": "x"})) is None


def test_parse_coinbase_tiny_trade_has_positive_volume():
    msg = {"type": "match", "product_id": "DOGE-USD", "price": "0.1", "size": "1",
           "time": "2026-12-07T07:52:11Z"}
    assert live.parse_coinbase(json.dumps(msg)).volume == 1


def test_parse_finnhub_batch_and_ping():
    msg = {"type": "trade", "data": [
        {"s": "AAPL", "p": 251.3, "t": 1796629931250, "v": 100},
        {"s": "msft", "p": 512.0, "t": 1796629931300, "v": 0.5},
    ]}
    ticks = live.parse_finnhub(json.dumps(msg))
    assert [t.symbol for t in ticks] == ["AAPL", "MSFT"]
    assert ticks[0].ts == pytest.approx(1796629931.25)
    assert ticks[1].volume == 1
    assert live.parse_finnhub('{"type":"ping"}') == []


def test_finnhub_requires_key(monkeypatch):
    monkeypatch.setattr(config, "FINNHUB_API_KEY", "")
    with pytest.raises(RuntimeError):
        live.finnhub_ticks(["AAPL"])


def test_feed_symbols():
    assert config.feed_symbols("coinbase") == config.COINBASE_PRODUCTS
    assert config.feed_symbols("finnhub") == config.FINNHUB_SYMBOLS
    assert config.feed_symbols("simulator") == config.SYMBOLS


def test_engine_tracks_last_trade(tmp_path):
    raw = [json.dumps({"type": "match", "product_id": "ETH-USD", "price": str(3000 + i),
                       "size": "0.5", "time": "2026-12-07T07:52:11Z"}) for i in range(5)]

    async def feed():
        for r in raw:
            yield live.parse_coinbase(r)

    engine = StreamEngine(store=TickStore(tmp_path / "t.db"))
    assert engine.stats()["last_tick_age_sec"] is None
    asyncio.run(engine.run(feed()))
    assert engine.ticks_processed == 5
    assert engine.stats()["last_tick_age_sec"] is not None
    assert [t["price"] for t in engine.store.recent_ticks("ETH-USD")][-1] == 3004
    engine.store.close()


def test_parse_recorded_coinbase_session():
    """Messages captured from wss://ws-feed.exchange.coinbase.com on 2026-12-07."""
    from pathlib import Path
    lines = (Path(__file__).parent / "fixtures" / "coinbase_matches.jsonl").read_text().splitlines()
    ticks = [t for t in map(live.parse_coinbase, lines) if t]
    assert [t.symbol for t in ticks] == ["BTC-USD", "ETH-USD", "ETH-USD"]   # last_match skipped
    assert ticks[0].price == 47888.2 and ticks[0].volume == 1
    assert ticks[2].volume == round(1488.82 * 0.32621204)
