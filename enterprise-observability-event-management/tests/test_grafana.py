"""Tests for the Grafana dashboard / Prometheus alert-rule generators."""
import json

import pytest

from observability.grafana import (
    KNOWN_METRICS,
    build_alert_rules,
    build_dashboard,
    validate_dashboard,
)

SERVICES = ["gateway", "checkout-api", "payments-api"]


def test_dashboard_is_json_serialisable_and_valid():
    dash = build_dashboard(SERVICES)
    json.dumps(dash)  # must not raise
    assert validate_dashboard(dash) == []
    assert dash["uid"] == "service-reliability-slo"
    assert len(dash["panels"]) == 5


def test_dashboard_targets_scope_to_services():
    dash = build_dashboard(SERVICES)
    for panel in dash["panels"]:
        expr = panel["targets"][0]["expr"]
        assert 'service=~"gateway|checkout-api|payments-api"' in expr
        assert expr.split("{")[0] in KNOWN_METRICS


def test_dashboard_rejects_empty_services_and_bad_slo():
    with pytest.raises(ValueError):
        build_dashboard([])
    with pytest.raises(ValueError):
        build_dashboard(SERVICES, slo_target_pct=100)


def test_validate_catches_unknown_metric_and_overlap():
    dash = build_dashboard(SERVICES)
    dash["panels"][0]["targets"][0]["expr"] = "made_up_metric_total"
    dash["panels"][1]["gridPos"] = dict(dash["panels"][0]["gridPos"])
    problems = validate_dashboard(dash)
    assert any("unknown metric" in p for p in problems)
    assert any("overlap" in p for p in problems)


def test_alert_rules_page_fast_ticket_slow():
    rules = build_alert_rules()["groups"][0]["rules"]
    by_name = {r["alert"]: r for r in rules}
    assert by_name["ErrorBudgetFastBurn"]["labels"]["severity"] == "page"
    assert "14.4" in by_name["ErrorBudgetFastBurn"]["expr"]
    assert by_name["ErrorBudgetSlowBurn"]["labels"]["severity"] == "ticket"
    assert by_name["ErrorBudgetExhausted"]["for"] == "0m"
    for rule in rules:
        assert rule["annotations"]["runbook"]


def test_alert_rules_reject_inverted_thresholds():
    with pytest.raises(ValueError):
        build_alert_rules(fast_burn=2.0, slow_burn=6.0)
