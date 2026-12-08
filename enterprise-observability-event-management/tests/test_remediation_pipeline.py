"""Tests for auto-remediation decisions and the end-to-end pipeline."""
from observability.aiops import Anomaly
from observability.pipeline import run
from observability.processing import Incident
from observability.remediation import PLAYBOOKS, decide


def _incident(root, services, severity="CRITICAL"):
    return Incident("INC-001", root, services, severity, 100, 110,
                    len(services), "payments", "test incident")


def test_high_confidence_multi_service_incident_fires():
    decision = decide([_incident("payments-api", ["checkout-api", "payments-api"])], [])
    assert len(decision.fired) == 1
    assert decision.fired[0].action == PLAYBOOKS["payments-api"]
    assert decision.fired[0].confidence == "high"


def test_single_service_major_incident_is_skipped():
    decision = decide([_incident("auth-service", ["auth-service"], "MAJOR")], [])
    assert decision.fired == []
    assert len(decision.skipped) == 1
    assert "low confidence" in decision.skipped[0]["reason"]


def test_strong_anomaly_alone_can_fire_remediation():
    anomaly = Anomaly(130, "payments-api", "latency_ms", 1200.0, 6.5, 120.0)
    decision = decide([_incident("payments-api", ["payments-api"], "MAJOR")], [anomaly])
    assert len(decision.fired) == 1


def test_pipeline_run_is_deterministic():
    first = run(seed=42)
    second = run(seed=42)
    assert first == second


def test_pipeline_run_finds_planted_incidents_and_remediation():
    result = run(seed=42)
    assert result["events_total"] > 0
    assert result["raw_alerts"] > result["after_suppression"]
    assert result["noise_reduction_pct"] > 50.0
    assert len(result["incidents"]) >= 1
    assert result["anomalies_detected"] > 0
    assert len(result["remediation_fired"]) >= 1
    assert "payments-api" in result["slo"]
    assert result["slo"]["payments-api"]["budget_exhausted"] is True
    assert result["slo"]["gateway"]["budget_exhausted"] is False
