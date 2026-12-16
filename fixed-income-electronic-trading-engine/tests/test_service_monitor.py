import pytest

from fi_trading.service_monitor import Heartbeat, ServiceMonitor, seeded_demo


def test_ok_heartbeat():
    m = ServiceMonitor()
    assert m.ingest(Heartbeat("pricing", 1, 0, 10.0)) == "OK"
    assert m.summary(0)["services"]["pricing"]["heartbeats"] == 1


def test_sequence_gap_counted_and_alerted():
    m = ServiceMonitor()
    m.ingest(Heartbeat("pricing", 1, 0, 10.0))
    assert m.ingest(Heartbeat("pricing", 4, 1000, 10.0)) == "SEQUENCE_GAP"
    s = m.summary(1000)
    assert s["services"]["pricing"]["gaps"] == 2
    assert s["alerts"][0]["kind"] == "SEQUENCE_GAP"


def test_duplicate_detected():
    m = ServiceMonitor()
    m.ingest(Heartbeat("orders", 3, 0, 5.0))
    assert m.ingest(Heartbeat("orders", 3, 100, 5.0)) == "DUPLICATE"
    assert m.summary(100)["services"]["orders"]["duplicates"] == 1


def test_out_of_order_does_not_rewind_state():
    m = ServiceMonitor()
    m.ingest(Heartbeat("orders", 5, 0, 5.0))
    assert m.ingest(Heartbeat("orders", 4, 100, 5.0)) == "OUT_OF_ORDER"
    svc = m.summary(100)["services"]["orders"]
    assert svc["last_sequence"] == 5
    assert svc["out_of_order"] == 1


def test_latency_alert():
    m = ServiceMonitor(latency_alert_ms=100.0)
    assert m.ingest(Heartbeat("risk", 1, 0, 150.0)) == "LATENCY"
    assert m.summary(0)["alerts"][0]["kind"] == "LATENCY"


def test_stale_services():
    m = ServiceMonitor(stale_after_ms=1000)
    m.ingest(Heartbeat("pricing", 1, 0, 5.0))
    m.ingest(Heartbeat("orders", 1, 5000, 5.0))
    assert m.stale_services(5000) == ["pricing"]
    assert m.summary(5000)["services"]["pricing"]["stale"] is True


def test_latency_percentiles():
    m = ServiceMonitor()
    for i, lat in enumerate([10.0, 20.0, 30.0, 40.0], start=1):
        m.ingest(Heartbeat("pricing", i, i * 100, lat))
    svc = m.summary(1000)["services"]["pricing"]
    assert svc["latency_p50_ms"] == 30.0
    assert svc["latency_p95_ms"] == 40.0


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        ServiceMonitor(stale_after_ms=0)
    m = ServiceMonitor()
    with pytest.raises(ValueError):
        m.ingest(Heartbeat("pricing", -1, 0, 5.0))


def test_seeded_demo():
    result = seeded_demo()
    assert result["services"]["pricing"]["gaps"] == 1
    assert result["services"]["orders"]["duplicates"] == 1
    assert result["services"]["risk"]["stale"] is True
    kinds = {a["kind"] for a in result["alerts"]}
    assert {"SEQUENCE_GAP", "LATENCY", "DUPLICATE"} <= kinds
