"""Tests for the SRE layer: SLOs, burn-rate alerts, incidents, resilience."""

import pytest

from bizhub.observability import Metrics, Tracer
from bizhub.sre import (
    ChangeGate,
    IncidentTracker,
    IntegrationSLO,
    ResilienceCheck,
    classify_severity,
    evaluate_burn_rate,
    reliability_dashboard,
)
from bizhub.sync import SyncEngine
from bizhub.systems import build_registry


def _slo(target=0.99, window=100):
    return IntegrationSLO("hire_to_provision", target=target, window_runs=window)


def test_slo_availability_and_budget():
    slo = _slo()
    for _ in range(98):
        slo.record(True, latency_ms=120)
    slo.record(False, latency_ms=900)
    slo.record(False, latency_ms=850)
    assert slo.total == 100
    assert slo.failures == 2
    assert slo.availability == 0.98
    # Allowed failures at 99% over 100 runs = 1; 2 failures exhausts it.
    assert slo.error_budget_total == 1.0
    assert slo.error_budget_remaining == -1.0
    assert slo.budget_exhausted is True


def test_slo_healthy_when_inside_budget():
    slo = _slo(target=0.95, window=100)
    for _ in range(99):
        slo.record(True, latency_ms=100)
    slo.record(False, latency_ms=400)
    assert slo.availability == 0.99
    assert slo.budget_exhausted is False
    assert slo.p95_latency_ms == 100


def test_slo_empty_has_no_availability():
    slo = _slo()
    assert slo.availability is None
    assert slo.p95_latency_ms is None


def test_slo_rejects_unknown_flow():
    with pytest.raises(ValueError):
        IntegrationSLO("no_such_flow")


def test_burn_rate_fast_burn_pages():
    slo = _slo(target=0.99)
    # 20% errors in the last hour vs 1% allowed = 20x burn.
    result = evaluate_burn_rate(slo, recent_failures=2, recent_total=10,
                                window_hours=1)
    assert result["burn_rate"] == 20.0
    assert result["action"] == "page"


def test_burn_rate_slow_burn_tickets():
    slo = _slo(target=0.99)
    # 5% errors over 6 hours vs 1% allowed = 5x burn -> ticket, not page.
    result = evaluate_burn_rate(slo, recent_failures=3, recent_total=60,
                                window_hours=6)
    assert result["burn_rate"] == 5.0
    assert result["action"] == "ticket"


def test_burn_rate_inside_budget_is_quiet():
    slo = _slo(target=0.99)
    result = evaluate_burn_rate(slo, recent_failures=0, recent_total=50,
                                window_hours=1)
    assert result["burn_rate"] == 0.0
    assert result["action"] == "none"


def test_severity_classification():
    assert classify_severity(2, 10) == "SEV1"
    assert classify_severity(0, 5, data_loss=True) == "SEV1"
    assert classify_severity(1, 5) == "SEV2"
    assert classify_severity(0, 500) == "SEV2"
    assert classify_severity(0, 3) == "SEV3"


def test_incident_lifecycle():
    tracker = IncidentTracker()
    incident = tracker.open("Workday sync down", "sync outage",
                            systems_down=1, records_affected=50)
    assert incident.severity == "SEV2"
    assert incident.status == "detected"
    assert incident.sla_minutes == 120
    assert len(incident.runbook) == 5
    incident.acknowledge("on-call")
    assert incident.status == "triaged"
    incident.mitigate()
    incident.resolve()
    incident.close()
    assert incident.status == "closed"
    assert tracker.open_incidents() == []


def test_incident_invalid_transitions_rejected():
    tracker = IncidentTracker()
    incident = tracker.open("Dupes in Salesforce", "duplicate delivery",
                            records_affected=2)
    with pytest.raises(ValueError):
        incident.resolve()
    with pytest.raises(ValueError):
        incident.close()


def test_sla_breach_with_fake_clock():
    now = [1000.0]
    tracker = IncidentTracker(clock=lambda: now[0])
    incident = tracker.open("Auth failing", "auth failure", systems_down=1)
    assert incident.sla_breached() is False
    now[0] = 1000.0 + 121 * 60  # past the 120-minute SEV2 SLA
    assert incident.sla_breached() is True
    assert tracker.sla_breached() == [incident]


def test_resilience_checks_all_pass():
    engine = SyncEngine(build_registry(), tracer=Tracer(), metrics=Metrics())
    check = ResilienceCheck(engine, engine.registry)
    results = check.run_all()
    assert len(results) == 4
    for result in results:
        assert result["passed"] is True, result
    assert engine.metrics.get("dead_lettered") == 2  # two missing-source parks


def test_change_gate_blocks_unreviewed_change():
    result = ChangeGate.evaluate({
        "config_reviewed": False,
        "rollback_plan": {"previous_version": "1.4", "steps": ["revert"]},
        "canary_stages": [5, 25, 50, 100],
        "error_budget_remaining": 3.0,
        "open_sev1": 0,
    })
    assert result["allowed"] is False
    assert "config diff has not been reviewed" in result["reasons"]


def test_change_gate_blocks_bad_canary_and_exhausted_budget():
    result = ChangeGate.evaluate({
        "config_reviewed": True,
        "rollback_plan": {"previous_version": "1.4", "steps": ["revert"]},
        "canary_stages": [25, 100],  # starts above 5%
        "error_budget_remaining": 0,
        "open_sev1": 1,
    })
    assert result["allowed"] is False
    assert len(result["reasons"]) == 3


def test_change_gate_allows_good_change():
    result = ChangeGate.evaluate({
        "config_reviewed": True,
        "rollback_plan": {"previous_version": "1.4",
                          "steps": ["revert config", "replay DLQ"]},
        "canary_stages": [5, 25, 50, 100],
        "error_budget_remaining": 2.5,
        "open_sev1": 0,
    })
    assert result["allowed"] is True
    assert result["reasons"] == []


def test_dashboard_rollup():
    slo = _slo()
    slo.record(True, latency_ms=110)
    tracker = IncidentTracker()
    tracker.open("Stale titles", "stale data", records_affected=4)
    metrics = Metrics()
    metrics.inc("sync_runs", 5)
    metrics.inc("sync_success", 5)
    dashboard = reliability_dashboard([slo], tracker, metrics)
    assert dashboard["open_incidents"] == 1
    assert dashboard["open_by_severity"] == {"SEV1": 0, "SEV2": 0, "SEV3": 1}
    assert dashboard["slos"][0]["availability"] == 1.0
    assert dashboard["sync_runs"] == 5
