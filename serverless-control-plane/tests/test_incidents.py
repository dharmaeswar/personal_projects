"""Tests for on-call incident triage."""
from control_plane.incidents import raise_incident, triage_severity
from control_plane.models import DemandSample


def test_sev1_on_high_error_rate():
    assert triage_severity(0.15, 0) == "SEV1"


def test_sev1_on_repeated_failed_reconciles():
    assert triage_severity(0.0, 3) == "SEV1"


def test_sev2_on_moderate_errors():
    assert triage_severity(0.05, 0) == "SEV2"
    assert triage_severity(0.0, 1) == "SEV2"


def test_sev3_on_healthy_signals():
    assert triage_severity(0.0, 0) == "SEV3"


def test_no_incident_when_healthy():
    sample = DemandSample(project_name="demo", requests_per_second=10,
                          error_rate=0.0)
    assert raise_incident(sample) is None


def test_incident_carries_severity_and_cause():
    sample = DemandSample(project_name="demo", requests_per_second=10,
                          error_rate=0.12)
    incident = raise_incident(sample, failed_reconciles=2)
    assert incident is not None
    assert incident.severity == "SEV1"
    assert "demo" in incident.title
    assert "2 failed reconciles" in incident.title
