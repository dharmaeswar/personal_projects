"""Tests for the Prometheus exposition formatter (observability/prometheus.py)."""
from observability.prometheus import render_capacity_metrics, render_slo_metrics


def test_slo_metrics_exposition_shape():
    text = render_slo_metrics("payments-api", 98.75, 0.05, 2.4)
    assert "# HELP service_availability_ratio" in text
    assert "# TYPE service_availability_ratio gauge" in text
    assert 'service_availability_ratio{service="payments-api"} 0.9875' in text
    assert 'service_error_budget_remaining_ratio{service="payments-api"} 0.0005' in text
    assert 'service_error_budget_burn_rate{service="payments-api"} 2.4' in text


def test_capacity_metrics_with_forecast():
    text = render_capacity_metrics("auth-service", "cpu_pct", 72.0, 13.0, 25.0)
    assert 'service_resource_utilization_ratio{service="auth-service",resource="cpu_pct"} 0.72' in text
    assert 'service_days_to_saturation{service="auth-service",resource="cpu_pct"} 25.0' in text


def test_capacity_metrics_without_trend_uses_minus_one():
    text = render_capacity_metrics("gateway", "cpu_pct", 40.0, 45.0, None)
    assert "service_days_to_saturation" in text
    assert "-1.0" in text


def test_no_uppercase_or_spaces_in_metric_names():
    text = render_slo_metrics("search-api", 99.9, 0.1, 0.5)
    for line in text.splitlines():
        if line and not line.startswith("#"):
            name = line.split("{")[0]
            assert name == name.lower().replace(" ", "")
            assert " " not in name
