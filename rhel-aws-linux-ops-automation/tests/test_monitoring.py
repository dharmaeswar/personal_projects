import pytest

from rhel_ops.monitoring import (
    MetricSample, AlertRule, evaluate_health, summarize,
)


def test_healthy_sample_no_alerts():
    sample = MetricSample("h-1", 42.0, 61.0, 55.0)
    alerts, healthy = evaluate_health(sample)
    assert healthy and alerts == []


def test_cpu_over_threshold_alerts():
    sample = MetricSample("h-1", 91.0, 61.0, 55.0)
    alerts, healthy = evaluate_health(sample)
    assert not healthy
    assert len(alerts) == 1
    assert alerts[0].metric == "cpu_percent"
    assert alerts[0].value == 91.0 and alerts[0].threshold == 85.0


def test_threshold_boundary_fires():
    sample = MetricSample("h-1", 85.0, 61.0, 55.0)
    alerts, _ = evaluate_health(sample)
    assert any(a.metric == "cpu_percent" for a in alerts)


def test_service_down_alerts_and_unhealthy():
    sample = MetricSample("h-1", 30.0, 40.0, 50.0,
                          services_down=["sshd"])
    alerts, healthy = evaluate_health(sample)
    assert not healthy
    assert any(a.metric == "service:sshd" for a in alerts)


def test_multiple_metrics_alert_together():
    sample = MetricSample("h-1", 95.0, 95.0, 95.0)
    alerts, healthy = evaluate_health(sample)
    assert not healthy and len(alerts) == 3


def test_custom_rule_threshold():
    sample = MetricSample("h-1", 70.0, 40.0, 50.0)
    alerts, healthy = evaluate_health(
        sample, [AlertRule("cpu_percent", 60.0, "medium")])
    assert not healthy
    assert alerts[0].severity == "medium"


def test_out_of_range_metric_rejected():
    with pytest.raises(ValueError, match="must be 0-100"):
        MetricSample("h-1", 101.0, 40.0, 50.0)


def test_summary_counts():
    samples = [MetricSample(f"h-{i}", 40.0, 50.0, 50.0)
               for i in range(1, 6)]
    samples.append(MetricSample("h-6", 99.0, 50.0, 50.0))
    result = summarize(samples)
    assert result["hosts"] == 6
    assert result["healthy"] == 5
    assert result["unhealthy"] == 1
    assert len(result["alerts"]) == 1
