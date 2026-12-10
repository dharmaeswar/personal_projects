"""Tests for the DI STARS reporting-governance layer."""
import pytest

from stars.governance import (
    DIAsset,
    certify,
    compliance_findings,
    governance_summary,
    publish_ready,
    seed_inventory,
)


def test_seed_inventory_shape():
    assets = seed_inventory()
    assert len(assets) == 8
    assert len({a.asset_id for a in assets}) == 8


def test_bad_states_rejected():
    with pytest.raises(ValueError):
        DIAsset("X", "x", "report", "team", certification="approved")
    with pytest.raises(ValueError):
        DIAsset("X", "x", "report", "team", lifecycle="archived")


def test_unowned_and_expired_findings():
    legacy = [a for a in seed_inventory() if a.asset_id == "DI-004"][0]
    findings = compliance_findings(legacy)
    assert "unowned_asset" in findings
    assert "certification_expired" in findings
    assert "refresh_sla_breach" in findings


def test_retired_out_of_scope():
    retired = [a for a in seed_inventory() if a.asset_id == "DI-006"][0]
    assert compliance_findings(retired) == []


def test_uncertified_in_use_flagged():
    adhoc = [a for a in seed_inventory() if a.asset_id == "DI-008"][0]
    assert "uncertified_in_use" in compliance_findings(adhoc)
    assert not publish_ready(adhoc)


def test_publish_ready_requires_all_gates():
    assets = {a.asset_id: a for a in seed_inventory()}
    assert publish_ready(assets["DI-001"])
    # Certified and owned but past refresh SLA -> not publish-ready.
    assert not publish_ready(assets["DI-005"])
    # In review -> not publish-ready.
    assert not publish_ready(assets["DI-003"])


def test_certify_workflow_guards():
    assets = {a.asset_id: a for a in seed_inventory()}
    with pytest.raises(ValueError):
        certify(assets["DI-001"], "reviewer")  # already certified
    with pytest.raises(ValueError):
        certify(assets["DI-008"], "reviewer")  # unowned
    with pytest.raises(ValueError):
        certify(assets["DI-003"], "")  # no reviewer
    certify(assets["DI-003"], "di-governance")
    assert assets["DI-003"].certification == "certified"
    assert publish_ready(assets["DI-003"])


def test_governance_summary_counts():
    summary = governance_summary(seed_inventory())
    assert summary["total_assets"] == 8
    assert summary["in_scope_assets"] == 7
    assert summary["retired_assets"] == 1
    assert summary["unowned_assets"] == ["DI-004", "DI-008"]
    assert summary["certified_assets"] == 4
    assert summary["certification_coverage"] == round(4 / 7, 4)
    # DI-003 (in review, consumed), DI-005 (SLA breach), DI-008 (draft)
    assert summary["publish_blockers"] == ["DI-003", "DI-005", "DI-008"]
    assert "di-governance" in summary["owners"]


def test_summary_deterministic():
    assert governance_summary(seed_inventory()) == governance_summary(
        seed_inventory()
    )
