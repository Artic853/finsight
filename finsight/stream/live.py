"""Live market data feeds.

Two real-time trade feeds that yield the same Tick schema as the simulator, so
anomaly detection, storage and the dashboard work unchanged:

* ``coinbase`` - public Coinbase Exchange ``matches`` channel. No API key,
  trades 24/7. Volume is the trade's notional value in quote currency
  (price x size, rounded to a whole number) because crypto sizes are
  fractional.
* ``finnhub``  - Finnhub trades WebSocket for US stocks. Needs a free API key
  in ``FINNHUB_API_KEY``; trades only arrive while the US market is open.
  Volume is the share count.

Both reconnect with exponential backoff, so a dropped connection pauses the
stream instead of ending it.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import AsyncIterator, Callable, Iterable

from finsight import config
from finsight.stream.producer import Tick

log = logging.getLogger(__name__)

COINBASE_URL = "wss://ws-feed.exchange.coinbase.com"
FINNHUB_URL = "wss://ws.finnhub.io"


# --- message parsing (pure functions, unit tested) -------------------------

def _iso_to_unix(ts: str) -> float:
    # Coinbase sends e.g. "2026-12-07T07:52:11.123456Z"; fromisoformat in 3.11+
    # accepts the trailing Z.
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def parse_coinbase(raw: str | bytes) -> Tick | None:
    """Turn one Coinbase feed message into a Tick, or None if it is not a trade."""
    msg = json.loads(raw)
    if msg.get("type") != "match":   # skip subscriptions, last_match, heartbeats, errors
        if msg.get("type") == "error":
            log.warning("coinbase feed error: %s", msg.get("message") or msg)
        return None
    price = float(msg["price"])
    size = float(msg["size"])
    return Tick(symbol=msg["product_id"].upper(), ts=_iso_to_unix(msg["time"]),
                price=round(price, 8), volume=max(1, round(price * size)))


def parse_finnhub(raw: str | bytes) -> list[Tick]:
    """Turn one Finnhub message into zero or more Ticks (it batches trades)."""
    msg = json.loads(raw)
    if msg.get("type") != "trade":   # ping, error, subscription acks
        if msg.get("type") == "error":
            log.warning("finnhub feed error: %s", msg.get("msg") or msg)
        return []
    return [Tick(symbol=str(t["s"]).upper(), ts=t["t"] / 1000.0, price=float(t["p"]),
                 volume=max(1, round(float(t.get("v") or 0))))
            for t in msg.get("data") or []]


# --- connection loop --------------------------------------------------------

async def _reconnecting(url: str, subscribe_msgs: Iterable[str],
                        parse: Callable[[str | bytes], list[Tick]],
                        max_backoff: float = 60.0) -> AsyncIterator[Tick]:
    import websockets  # imported lazily so the simulator path has no extra dependency

    backoff = 1.0
    while True:
        try:
            async with websockets.connect(url, ping_interval=20, ping_timeout=20,
                                          max_size=2**20) as ws:
                for m in subscribe_msgs:
                    await ws.send(m)
                log.info("live feed connected: %s", url.split("?")[0])
                backoff = 1.0
                async for raw in ws:
                    for tick in parse(raw):
                        yield tick
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # network errors, server closes, bad frames
            log.warning("live feed disconnected (%s); retrying in %.0fs", exc, backoff)
        await asyncio.sleep(backoff)
        backoff = min(max_backoff, backoff * 2)


def coinbase_ticks(products: list[str] | None = None) -> AsyncIterator[Tick]:
    products = products or config.COINBASE_PRODUCTS
    sub = json.dumps({"type": "subscribe", "product_ids": products, "channels": ["matches"]})

    def parse(raw):
        tick = parse_coinbase(raw)
        return [tick] if tick else []

    return _reconnecting(COINBASE_URL, [sub], parse)


def finnhub_ticks(symbols: list[str] | None = None, token: str | None = None) -> AsyncIterator[Tick]:
    symbols = symbols or config.FINNHUB_SYMBOLS
    token = token or config.FINNHUB_API_KEY
    if not token:
        raise RuntimeError("FINSIGHT_FEED=finnhub needs FINNHUB_API_KEY")
    subs = [json.dumps({"type": "subscribe", "symbol": s}) for s in symbols]
    return _reconnecting(f"{FINNHUB_URL}?token={token}", subs, parse_finnhub)
