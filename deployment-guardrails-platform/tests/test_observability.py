"""Tests for SLO tracking and Prometheus-format export: SLI math,
budget remaining, alerting, and the text rendering."""

from __future__ import annotations

import pytest

from deployment_guardrails.observability import (
    SLIObservation,
    export_prometheus_text,
    slo_alert,
    slo_compliance,
)


def obs(service: str = "checkout-api", good: int = 9990, total: int = 10000, slo: float = 0.999) -> SLIObservation:
    return SLIObservation(service=service, good_events=good, total_events=total, slo_target=slo)


def test_ratio_is_good_over_total() -> None:
    assert obs(good=9990, total=10000).ratio == 0.999


def test_no_events_meets_slo_by_definition() -> None:
    assert obs(good=0, total=0).ratio == 1.0
    assert slo_compliance(obs(good=0, total=0))["meets_slo"] is True


def test_budget_remaining_full_when_no_errors() -> None:
    result = slo_compliance(obs(good=10000, total=10000))
    assert result["error_budget_remaining_pct"] == 100.0
    assert result["meets_slo"] is True


def test_budget_remaining_zero_when_ratio_equals_target() -> None:
    result = slo_compliance(obs(good=9990, total=10000))
    assert result["error_budget_remaining_pct"] == 0.0
    assert result["meets_slo"] is True


def test_budget_remaining_negative_when_slo_missed() -> None:
    result = slo_compliance(obs(good=9980, total=10000))
    assert result["error_budget_remaining_pct"] == -100.0
    assert result["meets_slo"] is False


def test_bad_slo_target_is_rejected() -> None:
    with pytest.raises(ValueError, match="slo_target"):
        slo_compliance(obs(slo=1.0))


def test_good_events_above_total_is_rejected() -> None:
    with pytest.raises(ValueError, match="good_events"):
        slo_compliance(obs(good=10001, total=10000))


def test_no_alert_when_slo_is_met() -> None:
    assert slo_alert(obs()) is None


def test_missed_slo_raises_a_ticket() -> None:
    alert = slo_alert(obs(good=9980, total=10000))
    assert alert is not None
    assert alert["severity"] == "ticket"
    assert "checkout-api" in alert["detail"]


def test_deep_breach_pages() -> None:
    # Error rate 5x the allowed 0.1%: budget -400% remaining -> page.
    alert = slo_alert(obs(good=9950, total=10000))
    assert alert is not None
    assert alert["severity"] == "page"


def test_prometheus_export_has_gauges_for_each_service() -> None:
    text = export_prometheus_text([obs(), obs(service="search-api", good=9995, total=10000)])
    assert "# TYPE konnect_sli_ratio gauge" in text
    assert 'konnect_sli_ratio{service="checkout-api"} 0.999' in text
    assert 'konnect_sli_ratio{service="search-api"} 0.9995' in text
    assert 'konnect_slo_target{service="checkout-api"} 0.999' in text
