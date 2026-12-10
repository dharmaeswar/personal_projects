"""Tests for the champion/challenger promotion gate."""

from compliance_model_risk.promotion import promotion_gate

GOOD = dict(champion_auc=0.85, challenger_auc=0.86, di_ratio=0.92,
            equal_opportunity_gap=0.04, psi=0.08, calibration_error=0.02)


def test_promote_when_all_evidence_passes():
    d = promotion_gate(**GOOD)
    assert d.decision == "PROMOTE"
    assert len(d.reasons) == 5


def test_reject_on_disparate_impact_breach():
    d = promotion_gate(**{**GOOD, "di_ratio": 0.61})
    assert d.decision == "REJECT"
    assert any("four-fifths" in r for r in d.reasons)


def test_di_exactly_at_floor_passes():
    d = promotion_gate(**{**GOOD, "di_ratio": 0.80})
    assert d.decision == "PROMOTE"


def test_reject_on_material_auc_loss():
    d = promotion_gate(**{**GOOD, "challenger_auc": 0.82})
    assert d.decision == "REJECT"


def test_hold_on_marginal_auc_loss():
    d = promotion_gate(**{**GOOD, "challenger_auc": 0.84})
    assert d.decision == "HOLD"


def test_hold_when_fairness_evidence_missing():
    d = promotion_gate(champion_auc=0.85, challenger_auc=0.86,
                       di_ratio=0.92)
    assert d.decision == "HOLD"
    assert any("not evidenced" in r for r in d.reasons)


def test_hold_on_wide_equal_opportunity_gap():
    d = promotion_gate(**{**GOOD, "equal_opportunity_gap": 0.18})
    assert d.decision == "HOLD"


def test_hold_on_major_population_shift():
    d = promotion_gate(**{**GOOD, "psi": 0.31})
    assert d.decision == "HOLD"


def test_hold_on_poor_calibration():
    d = promotion_gate(**{**GOOD, "calibration_error": 0.09})
    assert d.decision == "HOLD"


def test_reject_outranks_hold_and_render_names_decision():
    d = promotion_gate(**{**GOOD, "di_ratio": 0.50, "psi": 0.40})
    assert d.decision == "REJECT"
    assert d.render().startswith("Promotion gate: REJECT")
