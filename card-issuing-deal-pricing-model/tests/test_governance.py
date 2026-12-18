from datetime import date
from decimal import Decimal

import pytest

from deal_pricing.governance import (
    GovernanceAction, Initiative, forecast_impact, governance_cadence,
    governance_report, score_initiative, stakeholder_impact,
)

INIT = Initiative("Regional rate alignment", "NA", Decimal("100000000"),
                  Decimal("50"), Decimal("200000"), Decimal("8"), Decimal("3"))

def test_forecast_impact_math():
    r = forecast_impact(INIT)
    assert r["gross_impact"] == Decimal("500000.00")  # 50bps of $100M
    assert r["net_impact"] == Decimal("300000.00")

def test_forecast_growth_scenario():
    r = forecast_impact(INIT, volume_growth=Decimal("0.10"))
    assert r["volume"] == Decimal("110000000.00")
    assert r["gross_impact"] == Decimal("550000.00")

def test_score_advance_and_hold_on_risk():
    assert score_initiative(INIT)["decision"] == "advance"
    risky = Initiative("Risky", "EU", Decimal("100000000"), Decimal("5"),
                       Decimal("0"), Decimal("9"), Decimal("9"))
    assert score_initiative(risky)["decision"] == "hold"

def test_initiative_validation():
    with pytest.raises(ValueError):
        Initiative("X", "NA", Decimal("-1"), Decimal("1"), Decimal("0"),
                   Decimal("5"), Decimal("5"))
    with pytest.raises(ValueError):
        Initiative("X", "NA", Decimal("1"), Decimal("1"), Decimal("0"),
                   Decimal("11"), Decimal("5"))

def test_stakeholder_impact_review_flag():
    r = stakeholder_impact(INIT, ["Pricing", "Legal", "Risk"])
    assert r["governance_review_required"] is True
    assert r["review_teams"] == ["Legal", "Risk"]
    assert stakeholder_impact(INIT, ["Sales"])["governance_review_required"] is False
    with pytest.raises(ValueError):
        stakeholder_impact(INIT, ["Unknown Team"])

def test_governance_cadence_overdue_ranking():
    actions = [
        GovernanceAction("Audit follow-up", "NA", "Risk", date(2026, 12, 1)),
        GovernanceAction("Regional alignment review", "EU", "Rules", date(2026, 12, 10)),
        GovernanceAction("Done item", "NA", "Legal", date(2026, 11, 1), "done"),
        GovernanceAction("Future item", "APAC", "Finance", date(2027, 1, 15)),
    ]
    r = governance_cadence(actions, date(2026, 12, 18))
    assert [o["days_overdue"] for o in r["overdue"]] == [17, 8]
    assert r["by_region"]["NA"] == {"open": 1, "overdue": 1, "done": 1}

def test_governance_action_validation():
    with pytest.raises(ValueError):
        GovernanceAction("X", "NA", "Nope", date(2026, 12, 1))

def test_report_contains_recommendation_and_overdue():
    text = governance_report(
        [INIT],
        [GovernanceAction("Audit follow-up", "NA", "Risk", date(2026, 12, 1))],
        date(2026, 12, 18))
    assert "recommendation: advance" in text
    assert "17 days overdue" in text
