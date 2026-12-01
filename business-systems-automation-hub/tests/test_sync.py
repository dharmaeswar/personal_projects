"""Tests for the sync engine: flows, idempotency, retry, dead-letter."""

import pytest

from bizhub.observability import Metrics, Tracer
from bizhub.sync import FLOWS, FlowError, SyncEngine
from bizhub.systems import build_registry


def _engine():
    return SyncEngine(build_registry(), tracer=Tracer(), metrics=Metrics())


def test_known_flows_defined():
    assert set(FLOWS) == {"hire_to_provision", "invoice_to_revenue",
                          "employee_update_propagate"}


def test_hire_to_provision_creates_employee():
    engine = _engine()
    result = engine.run_flow("hire_to_provision", "C2001")
    assert result["id"] == "EC2001"
    assert result["name"] == "Jordan Lee"
    assert result["work_email"] == "jordan.lee@example.com"
    assert result["status"] == "active"


def test_invoice_to_revenue_closes_opportunity():
    engine = _engine()
    result = engine.run_flow("invoice_to_revenue", "INV-3001")
    assert result["id"] == "OPPINV-3001"
    assert result["account"] == "ACME Corp"
    assert result["stage"] == "closed-won"


def test_idempotent_second_run_skips_write():
    engine = _engine()
    engine.run_flow("hire_to_provision", "C2001")
    before = engine.registry["workday"].count()
    result = engine.run_flow("hire_to_provision", "C2001")
    assert result["status"] == "duplicate-skipped"
    assert engine.registry["workday"].count() == before


def test_unknown_flow_raises():
    engine = _engine()
    with pytest.raises(FlowError):
        engine.run_flow("no_such_flow", "C2001")


def test_missing_source_goes_to_dead_letter():
    engine = _engine()
    with pytest.raises(FlowError):
        engine.run_flow("hire_to_provision", "C9999")
    assert len(engine.dead_letter) == 1
    assert engine.dead_letter[0]["source_id"] == "C9999"


def test_compliance_denial_blocks_and_audits():
    engine = _engine()
    registry = engine.registry
    # PII leaving Workday for Salesforce must be denied (GDPR minimisation).
    registry["workday"].create({"id": "E1002", "name": "Leak Test",
                                "work_email": "leak@example.com", "job": "Analyst",
                                "status": "active", "ssn": "123-45-6789"})
    with pytest.raises(FlowError, match="compliance denied"):
        engine.run_flow("employee_update_propagate", "E1002")
    assert engine.metrics.get("compliance_denials") == 1
    assert engine.audit[-1]["outcome"] == "denied"


def test_retry_then_dead_letter_on_bad_target():
    engine = _engine()
    # Break the target so every write fails: seed an invoice with a bad amount
    # is impossible (validated), so break via a target adapter that always fails.
    class FailingTarget:
        def search(self, **kwargs):
            return []
        def create(self, record):
            raise ValueError("vendor outage")
        def update(self, record_id, changes):
            raise ValueError("vendor outage")
    engine.registry["salesforce"] = FailingTarget()
    with pytest.raises(FlowError, match="vendor outage"):
        engine.run_flow("invoice_to_revenue", "INV-3001")
    assert engine.metrics.get("sync_retries") == 3
    assert len(engine.dead_letter) == 1


def test_audit_records_success():
    engine = _engine()
    engine.run_flow("hire_to_provision", "C2001")
    assert engine.audit[-1]["outcome"] == "synced"
    assert engine.audit[-1]["target_id"] == "EC2001"
