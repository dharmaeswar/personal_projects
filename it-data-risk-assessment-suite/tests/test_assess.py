import pytest

from risk_assessment.assess import (Assessment, assess_domain, rate_score,
                                    validate_assessment)


def test_rate_score_bands():
    assert rate_score(1) == "Low"
    assert rate_score(4) == "Low"
    assert rate_score(5) == "Moderate"
    assert rate_score(9) == "Moderate"
    assert rate_score(10) == "High"
    assert rate_score(15) == "High"
    assert rate_score(16) == "Critical"
    assert rate_score(25) == "Critical"
    with pytest.raises(ValueError):
        rate_score(0)
    with pytest.raises(ValueError):
        rate_score(26)


def test_residual_score_uses_effectiveness_discount():
    risk = Assessment("cyber security", "Unpatched service", 4, 5,
                      "Largely Effective")
    assert risk.inherent_score == 20
    assert risk.residual_score == 7.0
    assert risk.rating == "Moderate"


def test_effective_controls_drop_rating_to_low():
    risk = Assessment("change management", "Bad change", 3, 3, "Effective")
    assert risk.residual_score == 1.4  # 9 * 0.15, float-rounded
    assert risk.rating == "Low"


def test_ineffective_controls_keep_inherent_score():
    risk = Assessment("data quality", "Bad data", 4, 4, "Ineffective")
    assert risk.residual_score == 16.0
    assert risk.rating == "Critical"


def test_validate_assessment_catches_bad_scales():
    risk = Assessment("cyber security", "Bad row", 6, 0, "Mostly Fine")
    problems = validate_assessment(risk)
    assert len(problems) == 3
    assert validate_assessment(
        Assessment("cyber security", "Good row", 3, 3, "Effective")) == []


def test_assess_domain_sorts_by_residual_and_skips_bad_rows():
    risks = [
        Assessment("cyber security", "Low risk", 2, 2, "Effective"),
        Assessment("cyber security", "High risk", 5, 5, "Ineffective"),
        Assessment("cyber security", "Bad row", 9, 9, "Effective"),
    ]
    assessed, skipped = assess_domain("cyber security", risks)
    assert [r.risk_name for r in assessed] == ["High risk", "Low risk"]
    assert len(skipped) == 1
    assert skipped[0][0].risk_name == "Bad row"
