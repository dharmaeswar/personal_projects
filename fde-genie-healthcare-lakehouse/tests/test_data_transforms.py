"""Tests for seeded data generation and transforms."""

from fde_lakehouse.data import generate
from fde_lakehouse.transforms import (bronze_to_silver, silver_to_gold,
                                      reconcile, quarantine_reason)


def _data():
    return generate()


def test_counts():
    agents, brokers, commissions, distribution = _data()
    assert len(agents) == 40
    assert len(brokers) == 12
    assert len(commissions) == 245  # 240 clean + 5 planted defects
    assert len(distribution) == 72  # 12 months x 6 regions


def test_planted_defects_present():
    _, _, commissions, _ = _data()
    ids = [c["commission_id"] for c in commissions]
    assert ids.count("C00001") == 2  # duplicate
    assert any(c["premium"] < 0 for c in commissions)
    assert any(c["agent_id"] == "A999" for c in commissions)
    assert any(c["paid_date"] > "2026-12-31" for c in commissions)
    assert any(c["commission_rate"] > 0.20 for c in commissions)


def test_quarantine_reasons():
    assert quarantine_reason({"premium": -1, "commission_rate": 0.05,
                              "paid_date": "2026-01-01",
                              "policy_type": "Medicaid"}) == "negative_premium"
    assert quarantine_reason({"premium": 100, "commission_rate": 0.85,
                              "paid_date": "2026-01-01",
                              "policy_type": "Medicaid"}) == "commission_rate_out_of_range"
    assert quarantine_reason({"premium": 100, "commission_rate": 0.05,
                              "paid_date": "2027-01-01",
                              "policy_type": "Medicaid"}) == "paid_date_in_future"
    assert quarantine_reason({"premium": 100, "commission_rate": 0.05,
                              "paid_date": "2026-01-01",
                              "policy_type": "Medicaid"}) is None


def test_bronze_to_silver_splits():
    agents, _, commissions, _ = _data()
    clean, quarantined = bronze_to_silver(
        commissions, {a["agent_id"] for a in agents})
    assert len(clean) == 240
    assert len(quarantined) == 5
    reasons = sorted(q["quarantine_reason"] for q in quarantined)
    assert reasons == ["commission_rate_out_of_range", "duplicate_commission_id",
                       "negative_premium", "paid_date_in_future",
                       "unknown_agent_id"]


def test_gold_aggregates_reconcile():
    agents, _, commissions, distribution = _data()
    clean, _ = bronze_to_silver(commissions, {a["agent_id"] for a in agents})
    gold = silver_to_gold(clean, distribution)
    assert len(gold["by_broker"]) == 12
    assert len(gold["by_month"]) == 12
    assert len(gold["by_region"]) == 6
    by_month_total = round(sum(r["total_commission"] for r in gold["by_month"]), 2)
    by_broker_total = round(sum(r["total_commission"] for r in gold["by_broker"]), 2)
    assert by_month_total == by_broker_total
    assert by_month_total == round(sum(r["commission_amount"] for r in clean), 2)
    for r in gold["by_region"]:
        assert 0.5 < r["attainment"] < 1.5


def test_reconcile_passes():
    assert reconcile(245, 240, 5)["pass"] is True
    assert reconcile(245, 240, 4)["pass"] is False
