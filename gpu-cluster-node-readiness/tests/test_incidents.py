"""Tests for the incident lifecycle (cluster_readiness.incidents)."""

import pytest

from cluster_readiness import (
    Incident,
    IncidentQueue,
    open_incident_from_check,
)
from cluster_readiness.checks import FAIL, CheckResult


def failing_check() -> CheckResult:
    return CheckResult("node-readiness:gpu-node-06", FAIL, "node is down")


def test_open_incident_from_check_carries_check_detail():
    incident = open_incident_from_check(
        failing_check(), reporter="researcher-1", severity="critical",
        incident_id="INC-001",
    )
    assert incident.status == "open"
    assert incident.severity == "critical"
    assert incident.node == "gpu-node-06"
    assert incident.check_name == "node-readiness:gpu-node-06"
    assert "node is down" in incident.title


def test_legal_transition_path_open_to_closed():
    incident = Incident("INC-001", "node down", "researcher-1")
    incident.transition("triaging", step=1)
    incident.transition("diagnosing", step=2)
    incident.resolve(step=3, root_cause="power supply failed")
    assert incident.status == "resolved"
    assert incident.root_cause == "power supply failed"
    incident.transition("closed", step=4)
    assert incident.status == "closed"
    assert len(incident.history) == 4


def test_illegal_transition_raises():
    incident = Incident("INC-001", "node down", "researcher-1")
    with pytest.raises(ValueError):
        incident.transition("resolved", step=1)


def test_closed_incident_cannot_reopen():
    incident = Incident("INC-001", "node down", "researcher-1")
    incident.transition("triaging", step=1)
    incident.transition("diagnosing", step=2)
    incident.resolve(step=3, root_cause="bad cable")
    incident.transition("closed", step=4)
    with pytest.raises(ValueError):
        incident.transition("triaging", step=5)


def test_resolve_requires_root_cause():
    incident = Incident("INC-001", "node down", "researcher-1")
    incident.transition("triaging", step=1)
    incident.transition("diagnosing", step=2)
    with pytest.raises(ValueError):
        incident.resolve(step=3, root_cause="   ")


def test_escalation_path():
    incident = Incident("INC-001", "vendor part needed", "researcher-1")
    incident.transition("triaging", step=1)
    incident.transition("escalated", step=2, note="needs vendor")
    assert incident.status == "escalated"
    incident.transition("diagnosing", step=3)
    incident.resolve(step=4, root_cause="faulty NIC replaced by vendor")
    assert incident.status == "resolved"


def test_bad_severity_rejected():
    with pytest.raises(ValueError):
        Incident("INC-001", "x", "r", severity="urgent")


def test_queue_failing_checks_open_incidents():
    queue = IncidentQueue()
    results = [
        CheckResult("node-readiness:gpu-node-06", FAIL, "node is down"),
        CheckResult("scheduler-health", FAIL, "scheduler unresponsive"),
        CheckResult("node-readiness:gpu-node-05", "warn", "disk nearly full"),
    ]
    created = queue.failing_checks_to_incidents(results, reporter="on-call")
    assert len(created) == 2  # warnings do not open incidents
    assert created[0].severity == "critical"  # down node
    assert created[1].severity == "high"
    assert len(queue.open_incidents) == 2


def test_queue_skips_duplicate_open_incident():
    queue = IncidentQueue()
    results = [failing_check()]
    queue.failing_checks_to_incidents(results, reporter="on-call")
    created = queue.failing_checks_to_incidents(results, reporter="on-call")
    assert created == []
    assert len(queue.incidents) == 1


def test_queue_reopens_after_resolution():
    queue = IncidentQueue()
    results = [failing_check()]
    queue.failing_checks_to_incidents(results, reporter="on-call")
    incident = queue.incidents[0]
    incident.transition("triaging", step=1)
    incident.transition("diagnosing", step=2)
    incident.resolve(step=3, root_cause="rebooted")
    created = queue.failing_checks_to_incidents(results, reporter="on-call")
    assert len(created) == 1  # same check failing again is a new report


def test_duplicate_incident_id_rejected():
    queue = IncidentQueue()
    queue.add(Incident("INC-001", "a", "r"))
    with pytest.raises(ValueError):
        queue.add(Incident("INC-001", "b", "r"))


def test_oldest_unacknowledged():
    queue = IncidentQueue()
    first = Incident("INC-001", "a", "r")
    second = Incident("INC-002", "b", "r")
    queue.add(first)
    queue.add(second)
    assert queue.oldest_unacknowledged() is first
    first.transition("triaging", step=1)
    assert queue.oldest_unacknowledged() is second


def test_ack_breaches_after_sla():
    queue = IncidentQueue()
    queue.add(Incident("INC-001@step-1", "a", "r"))
    queue.add(Incident("INC-002@step-4", "b", "r"))
    breaches = queue.ack_breaches(current_step=5)
    assert [i.id for i in breaches] == ["INC-001@step-1"]


def test_by_severity_filters_open_only():
    queue = IncidentQueue()
    critical = Incident("INC-001", "a", "r", severity="critical")
    medium = Incident("INC-002", "b", "r", severity="medium")
    queue.add(critical)
    queue.add(medium)
    assert queue.by_severity("critical") == [critical]
    critical.transition("triaging", step=1)
    critical.transition("diagnosing", step=2)
    critical.resolve(step=3, root_cause="fixed")
    assert queue.by_severity("critical") == []
