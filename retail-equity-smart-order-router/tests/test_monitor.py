from router.monitor import Monitor


def test_fill_rate_tracks_orders():
    m = Monitor()
    m.record_route(filled_qty=100, ordered_qty=100, venue="NYSE", latency_ms=0.5)
    m.record_route(filled_qty=0, ordered_qty=100, venue="NYSE", latency_ms=0.5)
    assert m.fill_rate == 0.5


def test_low_fill_rate_alerts():
    m = Monitor()
    m.record_route(filled_qty=10, ordered_qty=100, venue="NYSE", latency_ms=0.5)
    assert any(a.metric == "fill_rate" for a in m.alerts)


def test_rejects_alert_at_threshold():
    m = Monitor(reject_warn=2)
    m.record_reject("fat_finger")
    assert not m.alerts
    m.record_reject("notional")
    assert any(a.metric == "rejects" for a in m.alerts)


def test_latency_p95_alert():
    m = Monitor(latency_warn_ms=1.0)
    for _ in range(10):
        m.record_route(100, 100, "NYSE", 0.5)
    m.record_route(100, 100, "NYSE", 5.0)
    m.check_latency()
    assert any(a.metric == "latency" and a.severity == "CRITICAL" for a in m.alerts)


def test_stale_quotes_alert():
    m = Monitor(stale_warn=2)
    m.record_stale(3)
    assert any(a.metric == "stale_quotes" for a in m.alerts)


def test_summary_counts():
    m = Monitor()
    m.record_route(100, 100, "NYSE", 0.5)
    s = m.summary()
    assert s["orders_seen"] == 1 and s["fill_rate"] == 1.0
