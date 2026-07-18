import time

from finsight.stream.anomaly import AnomalyDetector
from finsight.stream.producer import MarketSimulator, Tick


def _tick(symbol="TEST", price=100.0, volume=1000):
    return Tick(symbol=symbol, ts=time.time(), price=price, volume=volume)


def _warm_up(det, n=60, price=100.0, volume=1000, jitter=0.0001):
    import random
    rng = random.Random(7)
    p = price
    for _ in range(n):
        p *= 1 + rng.gauss(0, jitter)
        det.process(_tick(price=p, volume=int(volume * rng.uniform(0.9, 1.1))))
    return p


def test_no_alerts_on_calm_market():
    det = AnomalyDetector(return_z=4.0, volume_z=5.0)
    import random
    rng = random.Random(1)
    p = 100.0
    alerts = []
    for _ in range(500):
        p *= 1 + rng.gauss(0, 0.0001)
        alerts += det.process(_tick(price=p, volume=int(1000 * rng.uniform(0.9, 1.1))))
    assert len(alerts) <= 2  # near-zero false positives on gaussian noise


def test_price_jump_detected():
    det = AnomalyDetector(return_z=4.0)
    p = _warm_up(det)
    alerts = det.process(_tick(price=p * 1.05, volume=1000))  # 5% jump
    assert any(a.kind == "price_spike" for a in alerts)
    spike = next(a for a in alerts if a.kind == "price_spike")
    assert abs(spike.zscore) >= 4.0


def test_volume_spike_detected():
    det = AnomalyDetector(volume_z=4.0)
    _warm_up(det)
    alerts = det.process(_tick(price=100.0, volume=50_000))  # 50x normal volume
    assert any(a.kind == "volume_spike" for a in alerts)


def test_no_alert_before_min_history():
    det = AnomalyDetector(min_history=30)
    alerts = det.process(_tick(price=100.0, volume=99_999))
    assert alerts == []


def test_cooldown_suppresses_alert_storm():
    det = AnomalyDetector(return_z=4.0, cooldown_sec=2.0)
    p = _warm_up(det)
    now = time.time()
    t1 = Tick(symbol="TEST", ts=now, price=p * 1.05, volume=1000)
    t2 = Tick(symbol="TEST", ts=now + 0.5, price=p * 1.10, volume=1000)
    t3 = Tick(symbol="TEST", ts=now + 3.0, price=p * 1.20, volume=1000)
    assert any(a.kind == "price_spike" for a in det.process(t1))
    assert det.process(t2) == []          # within cooldown — suppressed
    assert any(a.kind == "price_spike" for a in det.process(t3))  # after cooldown


def test_severity_scales_with_zscore():
    from finsight.stream.anomaly import _severity
    assert _severity(4.2, 4.0) == "medium"
    assert _severity(-6.5, 4.0) == "high"
    assert _severity(13.0, 4.0) == "critical"


def test_simulator_produces_valid_ticks():
    sim = MarketSimulator(seed=42)
    for _ in range(1000):
        t = sim.next_tick()
        assert t.price > 0
        assert t.volume >= 1
        assert t.symbol in sim.symbols


def test_detector_catches_injected_shocks():
    """End-to-end: run simulator with forced shocks through the detector."""
    sim = MarketSimulator(seed=3, shock_prob=0.02)
    det = AnomalyDetector(return_z=4.0, volume_z=4.0)
    caught = 0
    for _ in range(20_000):
        tick = sim.next_tick()
        if det.process(tick):
            caught += 1
    assert caught > 5  # detector fires on a stream containing injected shocks
