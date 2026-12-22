import pytest

from mlops.telemetry_triage import (
    TelemetryTriage, TelemetryWindow, severity_for,
)


def window(service, latency=200.0, errors=0.01, restarts=0, failures=0.02):
    return TelemetryWindow(service, {
        "p95_latency_ms": latency, "error_rate": errors,
        "pod_restarts": restarts, "order_failure_rate": failures,
    })


def triage_with_baseline():
    triage = TelemetryTriage()
    triage.ingest_baseline(
        [window("orders", latency=190 + i * 5, errors=0.01)
         for i in range(6)]
        + [window("billing", latency=150 + i * 4) for i in range(6)])
    return triage


def test_healthy_window_is_ok():
    finding = triage_with_baseline().triage([window("orders", latency=205)])[0]
    assert finding.severity == "OK"


def test_latency_spike_ranks_first_with_cause():
    findings = triage_with_baseline().triage(
        [window("billing", latency=160), window("orders", latency=900)])
    assert findings[0].service == "orders"
    assert findings[0].worst_metric == "p95_latency_ms"
    assert "latency" in findings[0].likely_cause
    assert findings[0].severity == "P1"


def test_error_rate_spike_cause():
    finding = triage_with_baseline().triage(
        [window("orders", errors=0.40)])[0]
    assert finding.worst_metric == "error_rate"
    assert "dependency" in finding.likely_cause


def test_pod_restarts_cause():
    triage = TelemetryTriage()
    triage.ingest_baseline([window("orders", restarts=r)
                            for r in (0, 1, 0, 1, 0, 1)])
    finding = triage.triage([window("orders", restarts=25)])[0]
    assert finding.worst_metric == "pod_restarts"
    assert "crash-looping" in finding.likely_cause


def test_no_baseline_scores_zero():
    finding = TelemetryTriage().triage([window("new-svc", latency=5000)])[0]
    assert finding.score == 0.0 and finding.severity == "OK"


def test_dashboard_counts_and_attention_list():
    dash = triage_with_baseline().dashboard(
        [window("orders", latency=900), window("billing", latency=155)])
    assert dash["services"] == 2
    assert dash["severity_counts"]["P1"] == 1
    assert dash["needs_attention"] == ["orders"]
    assert dash["findings"][0]["service"] == "orders"


def test_missing_metric_rejected():
    with pytest.raises(ValueError):
        TelemetryWindow("orders", {"p95_latency_ms": 1}).validate()


def test_negative_and_nan_rejected():
    with pytest.raises(ValueError):
        window("orders", errors=-0.1).validate()
    with pytest.raises(ValueError):
        window("orders", latency=float("nan")).validate()


def test_severity_bands():
    assert severity_for(4.0) == "P1"
    assert severity_for(2.5) == "P2"
    assert severity_for(1.5) == "P3"
    assert severity_for(1.49) == "OK"
