"""Tests for business-system adapters and compliance gates."""

import pytest

from bizhub import compliance
from bizhub.systems import AdapterError, build_registry


def test_registry_has_four_systems():
    registry = build_registry()
    assert set(registry) == {"workday", "greenhouse", "netsuite", "salesforce"}
    assert registry["workday"].count() == 2
    assert registry["greenhouse"].count() == 2


def test_get_returns_copy():
    registry = build_registry()
    employee = registry["workday"].get("E1001")
    employee["name"] = "Changed"
    assert registry["workday"].get("E1001")["name"] == "Ana Ruiz"


def test_get_missing_raises():
    registry = build_registry()
    with pytest.raises(AdapterError):
        registry["workday"].get("E9999")


def test_create_duplicate_raises():
    registry = build_registry()
    with pytest.raises(AdapterError):
        registry["workday"].create({"id": "E1001", "name": "Dup"})


def test_create_validates_email():
    registry = build_registry()
    with pytest.raises(AdapterError):
        registry["workday"].create({"id": "E1002", "name": "Bad",
                                    "work_email": "not-an-email"})


def test_update_validates_amount():
    registry = build_registry()
    with pytest.raises(AdapterError):
        registry["netsuite"].update("INV-3001", {"amount": -5})


def test_search_filters():
    registry = build_registry()
    assert len(registry["greenhouse"].search(stage="offer")) == 1
    assert len(registry["salesforce"].search(stage="proposal")) == 1


def test_outbox_records_calls():
    registry = build_registry()
    registry["netsuite"].get("INV-3001")
    assert registry["netsuite"].outbox[-1]["action"] == "get"


def test_compliance_allows_clean_sync():
    decision = compliance.evaluate(
        "sync", {"id": "E1", "name": "Ana"},
        {"target_system": "salesforce", "actor": "sync-engine",
         "reason": "sync", "region": "us-east-1"})
    assert decision.allowed
    assert decision.reasons == []


def test_compliance_blocks_pii_export():
    decision = compliance.evaluate(
        "sync", {"id": "E1", "ssn": "123-45-6789"},
        {"target_system": "salesforce", "actor": "sync-engine",
         "reason": "sync", "region": "us-east-1"})
    assert not decision.allowed
    assert any("GDPR" in r for r in decision.reasons)


def test_compliance_blocks_self_approval():
    decision = compliance.evaluate(
        "approve", {"id": "INV-1"},
        {"actor": "ana", "reason": "approve", "region": "us-east-1",
         "approver": "ana", "requester": "ana", "approver_role": "manager"})
    assert not decision.allowed
    assert any("SOX" in r for r in decision.reasons)


def test_compliance_blocks_non_us_region():
    decision = compliance.evaluate(
        "sync", {"id": "E1"},
        {"target_system": "workday", "actor": "sync-engine",
         "reason": "sync", "region": "eu-west-1"})
    assert not decision.allowed
    assert any("FedRAMP" in r for r in decision.reasons)


def test_compliance_requires_actor_and_reason():
    decision = compliance.evaluate("sync", {"id": "E1"}, {})
    assert not decision.allowed
    assert any("SOC 2" in r for r in decision.reasons)
